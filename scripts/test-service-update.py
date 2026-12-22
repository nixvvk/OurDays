"""The rollback copy of a full update on a disk that cannot clone files: originals and videos take no second space."""
from contextlib import closing
import errno
import importlib.util
import io
import os
from pathlib import Path
import shutil
import sqlite3
import sys
import time
import unittest
from contextlib import redirect_stdout
from unittest.mock import Mock, patch

from home_service import manager

ROOT = Path(__file__).resolve().parents[1]
recovery = manager.recovery
spec = importlib.util.spec_from_file_location("service_tests", ROOT / "scripts/test-album-service.py")
service_tests = importlib.util.module_from_spec(spec)
spec.loader.exec_module(service_tests)
LARGE, VIDEO, POSTER = "uploads/originals/a.mov", "uploads/video/a.mp4", "uploads/images/a-full.jpg"


class UpdateSpace(unittest.TestCase):
    setUp, release, prepare, start = (getattr(service_tests.ServiceTests, name) for name in ("setUp", "release", "prepare", "start"))

    def album(self):
        """No disk of a test may clone, or the links would never be used on a Mac."""
        self.enterContext(patch.object(recovery, "clone_file", return_value=False))
        self.enterContext(redirect_stdout(io.StringIO()))
        for name, size in ((LARGE, 300_000), (VIDEO, 200_000), (POSTER, 1000)):
            (self.folder / name).parent.mkdir(parents=True, exist_ok=True)
            (self.folder / name).write_bytes(name.encode() * (size // len(name)))
        self.large = sum((self.folder / name).stat().st_size for name in (LARGE, VIDEO))

    def small_album(self):
        self.folder.mkdir()
        self.album()
        with closing(sqlite3.connect(self.folder / "album.sqlite3")) as db:
            db.execute("CREATE TABLE example(title TEXT)")

    def copied(self):
        total, media = recovery.plan(self.folder)
        recovery.warm(self.folder, self.base / "cache", media)
        self.copy = self.base / "copy"
        return manager.snapshot(self.folder, self.copy, total, self.base / "cache")

    def same(self, name):
        return os.path.samefile(self.folder / name, self.copy / name)

    def test_large_files_need_no_space_and_the_rest_is_a_real_copy(self):
        self.small_album()
        total = sum(path.stat().st_size for path in self.folder.rglob("*") if path.is_file())
        with patch.object(shutil, "disk_usage", return_value=Mock(free=total - self.large)):
            _, media = recovery.plan(self.folder)
        self.assertEqual([relative.as_posix() for relative, _ in media], [POSTER], "nothing else waits for the online copy")
        with patch.object(shutil, "disk_usage", return_value=Mock(free=total - self.large - 1)):
            with self.assertRaisesRegex(RuntimeError, f"{total - self.large} bytes"):
                recovery.plan(self.folder)
        self.assertEqual({relative.as_posix() for relative in self.copied()}, {LARGE, VIDEO})
        self.assertEqual([self.same(name) for name in (LARGE, VIDEO, POSTER, "album.sqlite3")], [True, True, False, False])
        self.assertEqual(list(self.base.glob(".ourdays-probe-*")), [])

    def test_a_deleted_or_replaced_file_stays_in_the_copy_and_a_changed_one_is_noticed(self):
        self.small_album()
        linked = self.copied()
        before = {name: (self.copy / name).read_bytes() for name in (LARGE, VIDEO)}
        (self.folder / LARGE).unlink()
        (self.base / "new").write_bytes(b"another file")
        os.replace(self.base / "new", self.folder / VIDEO)
        self.assertEqual({name: (self.copy / name).read_bytes() for name in before}, before)
        self.assertEqual(recovery.changed_links(self.copy, linked), 0)
        with (self.copy / LARGE).open("r+b") as file:
            file.write(b"written into")
        later = time.time_ns() + 10_000_000_000         # some disks keep whole seconds
        os.utime(self.copy / LARGE, ns=(later, later))
        self.assertEqual(recovery.changed_links(self.copy, linked), 1)
        (self.copy / VIDEO).unlink()
        self.assertEqual(recovery.changed_links(self.copy, linked), 2)
        self.assertEqual(recovery.changed_links(self.copy, None), 0)

    def test_a_disk_without_links_gets_a_full_copy(self):
        self.small_album()
        total = sum(path.stat().st_size for path in self.folder.rglob("*") if path.is_file())
        with patch.object(recovery.os, "link", side_effect=OSError(errno.EPERM, "not here")):
            with patch.object(shutil, "disk_usage", return_value=Mock(free=total - 1)):
                with self.assertRaisesRegex(RuntimeError, f"{total} bytes"):
                    recovery.plan(self.folder)
            self.assertEqual(self.copied(), {})
        self.assertEqual([self.same(name) for name in (LARGE, VIDEO, POSTER)], [False] * 3)
        self.assertEqual((self.copy / LARGE).read_bytes(), (self.folder / LARGE).read_bytes())

    def test_a_video_that_is_being_made_does_not_stop_the_plan(self):
        self.small_album()
        work = self.folder / "uploads/video/.work-a"
        work.mkdir()
        listed = os.walk

        def vanishing(folder, **more):
            for parent, folders, names in listed(folder, **more):
                if Path(parent) == work.parent:         # listed already, and gone before the next look
                    shutil.rmtree(work)
                yield parent, folders, names

        with patch.object(recovery.os, "walk", vanishing):
            recovery.plan(self.folder)
        self.assertFalse(work.exists())

    def update(self, damage):
        """A real album, then an update that fails after `damage`, a line of Python with `folder`."""
        manager.install(self.root, self.config, service_tests.FAMILY, False, self.prepare, self.start)
        self.album()
        service = manager.Manager(self.root)
        broken = self.release("broken") / "album/home_album.py"
        with broken.open("a", encoding="utf-8") as file:
            file.write(f"\ndef build(folder, *a, **k):\n    {damage}\n    raise RuntimeError('failed')\n")
        with self.assertRaises(RuntimeError) as failure:
            service.update("broken")
        self.assertEqual(service.active(), "first")
        self.assertEqual(manager.probe(self.config, "first"), (1, 1))
        self.assertEqual(list(self.base.glob(".ourdays-recovery-*")), [])
        for name in (LARGE, VIDEO):
            self.assertEqual((self.folder / name).stat().st_nlink, 1, "no second name is left")
        return str(failure.exception)

    @unittest.skipIf(sys.version_info < (3, 12), "Standalone service requires 3.12")
    def test_a_failed_update_gives_back_what_it_deleted(self):
        before = {}
        real = manager.snapshot

        def remember(folder, *args):
            before.update({name: (folder / name).read_bytes() for name in (LARGE, VIDEO, POSTER)})
            return real(folder, *args)

        with patch.object(manager, "snapshot", side_effect=remember):
            said = self.update(f"(folder / '{LARGE}').unlink(); (folder / '{VIDEO}').unlink()")
        self.assertIn("restored and checked", said)
        self.assertEqual({name: (self.folder / name).read_bytes() for name in before}, before)

    @unittest.skipIf(sys.version_info < (3, 12), "Standalone service requires 3.12")
    def test_a_failed_update_that_wrote_into_an_original_says_so(self):
        said = self.update(f"(folder / '{LARGE}').write_bytes(b'broken')")
        self.assertIn("changed 1 originals or videos", said)
        self.assertIn("оригінали або відео: 1", said)
        self.assertEqual((self.folder / LARGE).read_bytes(), b"broken")


if __name__ == "__main__":
    unittest.main()
