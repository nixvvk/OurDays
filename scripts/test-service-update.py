"""The rollback copy of a full update on a disk that cannot clone files: originals and videos take no second space."""
from contextlib import closing
import errno
import importlib.util
import io
import os
from pathlib import Path
import shutil
import signal
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest
from contextlib import redirect_stdout
from unittest.mock import Mock, patch

from home_service import cutoff, manager, terminal

ROOT = Path(__file__).resolve().parents[1]
recovery = manager.recovery
spec = importlib.util.spec_from_file_location("service_tests", ROOT / "scripts/test-album-service.py")
service_tests = importlib.util.module_from_spec(spec)
spec.loader.exec_module(service_tests)
LARGE, VIDEO, POSTER = "uploads/originals/a.mov", "uploads/video/a.mp4", "uploads/images/a-full.jpg"


@unittest.skipIf(os.name == "nt", "closing the window ends the command on Windows")
class ClosedTerminal(unittest.TestCase):
    """A command in a terminal of its own, with a program that it started and that writes to the same terminal."""
    WORK = """
import fcntl, pathlib, subprocess, sys, termios, time
fcntl.ioctl(0, termios.TIOCSCTTY, 0)
sys.path.insert(0, sys.argv[1])
from home_service import cutoff, manager, terminal
root = pathlib.Path(sys.argv[2])
def wait(name):
    print("at", name, flush=True)
    while not (root / name).exists():
        time.sleep(.02)
with terminal.steady():
    with manager.exclusive(root), terminal.remembered(root):
        try:
            wait("work")
        except KeyboardInterrupt:
            print("going back", flush=True)
            wait("back")
            raise
        subprocess.run([sys.executable, "-c", "print('a program speaks', flush=True)"], check=True)
        print("the end", flush=True)
"""

    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.screen, inside = os.openpty()
        self.work = subprocess.Popen([sys.executable, "-B", "-c", self.WORK, str(ROOT / "scripts"), str(self.root)],
                                     stdin=inside, stdout=inside, stderr=inside, start_new_session=True)
        os.close(inside)
        self.addCleanup(self.work.wait)
        self.addCleanup(self.work.kill)
        self.until(b"at work")

    def until(self, words):
        said = b""
        while words not in said:
            said += os.read(self.screen, 100)

    def close(self):
        os.close(self.screen)
        time.sleep(.3)
        self.assertIsNone(self.work.poll())

    def ended(self, state, *said):
        self.work.wait(20)
        self.assertFalse((self.root / "maintenance.lock").exists())
        self.assertIn(state, terminal.last_update(self.root))
        log = (self.root / terminal.LOG).read_text(encoding="utf-8")
        for words in said:
            self.assertIn(words, log)

    def test_the_work_goes_on_when_the_terminal_closes(self):
        self.close()
        (self.root / "work").touch()
        self.ended("finished", "a program speaks", "the end")
        self.assertEqual(self.work.returncode, 0)

    def test_the_way_back_cannot_be_stopped(self):
        for request in (signal.SIGTERM, signal.SIGINT):
            with self.subTest(request):
                self.work.send_signal(request)
                self.until(b"at back")
                self.work.send_signal(signal.SIGTERM)
                self.work.send_signal(signal.SIGINT)
                self.close()
                (self.root / "back").touch()
                self.ended("stopped", "going back")
            self.doCleanups()
            self.setUp()
        os.close(self.screen)

    def test_a_second_command_leaves_the_log_alone(self):
        with self.assertRaisesRegex(RuntimeError, "still at work"), manager.exclusive(self.root):
            self.fail("two commands at once")
        (self.root / "work").touch()
        self.until(b"the end")
        self.ended("finished", "at work", "the end")
        os.close(self.screen)


@unittest.skipIf(sys.version_info < (3, 12), "Standalone service requires 3.12")
class Interrupted(unittest.TestCase):
    """A request to stop at each step of an update, and more of them on the way back: the release from before answers
    again with every photo, and nothing is left behind."""
    setUp, release, prepare, start = (getattr(service_tests.ServiceTests, name) for name in ("setUp", "release", "prepare", "start"))

    def test_one_version_runs_in_the_end(self):
        self.enterContext(redirect_stdout(io.StringIO()))
        manager.install(self.root, self.config, ROOT / "album/fixtures/lantern-bay-family.json", False, self.prepare, self.start)
        service = manager.Manager(self.root, 60)
        first, request = service.active(), service.request
        totals = manager.probe(self.config, first)
        self.release("next")
        folders = {path.name for path in self.folder.parent.iterdir()}

        def ask(times=1):
            for _ in range(times):
                signal.raise_signal(signal.SIGINT)

        def requested(step):
            """Stop right after the service was told to pause or to start a version, and again at every later step."""
            told = []

            def ordered(mode, release=None):
                job = request(mode, release)
                told.append((mode, release))
                if step in told:
                    ask()
                return job
            return patch.object(service, "request", side_effect=ordered)

        def copying(*args):
            ask()
        steps = {"while the pause begins": requested(("pause", None)), "while the copy is made": patch.object(manager, "snapshot", side_effect=copying),
                 "while the new version starts": requested(("test", "next"))}
        for name, moment in steps.items():
            with self.subTest(name), moment, terminal.signals():
                with self.assertRaises(KeyboardInterrupt):
                    service.update("next")
                self.assertEqual(service.active(), first)
                self.assertEqual(manager.probe(self.config, first), totals)
                self.assertEqual({path.name for path in self.folder.parent.iterdir()}, folders)
        with self.subTest("stop while pausing"), requested(("pause", None)), terminal.signals():
            with self.assertRaises(KeyboardInterrupt):
                service.stop()
            self.assertEqual(manager.probe(self.config, first), totals)
        with self.subTest("when the new version has just answered"), requested(("active", "next")), terminal.signals():
            service.update("next")
            self.assertEqual(manager.probe(self.config, "next"), totals)
            self.assertEqual(service.active(), "next")
            self.assertEqual({path.name for path in self.folder.parent.iterdir()}, folders)


@unittest.skipIf(sys.version_info < (3, 12), "Standalone service requires 3.12")
class CutOff(unittest.TestCase):
    """The command is killed, as by a power cut or a closed window on Windows. `recover` brings the album back."""
    setUp, release, prepare, start = (getattr(service_tests.ServiceTests, name) for name in ("setUp", "release", "prepare", "start"))
    # Runs the command, and at one place it says so and waits to be killed.
    WORK = """
import pathlib, sys, time
sys.path.insert(0, sys.argv[1])
from home_service import cutoff, manager, recovery
root, action, place, count = pathlib.Path(sys.argv[2]), *sys.argv[3:5], int(sys.argv[5])
def here():
    (root / "here").touch()
    time.sleep(600)
def stop_at(owner, name, after=False):
    real, seen = getattr(owner, name), []
    def stopped(*args, **more):
        seen.append(1)
        if len(seen) == count and not after:
            here()
        answer = real(*args, **more)
        if len(seen) == count:
            here()
        return answer
    setattr(owner, name, stopped)
if place == "copying":
    stop_at(recovery, "stopped_copy", True)
elif place == "rename":
    stop_at(pathlib.Path, "rename", True)
elif place == "probe":
    stop_at(manager, "probe")
else:
    real = manager.Manager.note
    def note(self, step, **facts):
        real(self, step, **facts)
        if step == place:
            here()
    manager.Manager.note = note
with cutoff.exclusive(root, action, recovering=action == "recover"):
    service = manager.Manager(root, 60)
    if action == "recover":
        cutoff.recover(service, None)
    else:
        getattr(service, action)(*(["next"] if action == "update" else []))
"""

    def album(self):
        self.enterContext(redirect_stdout(io.StringIO()))
        manager.install(self.root, self.config, service_tests.FAMILY, False, self.prepare, self.start)
        self.service = manager.Manager(self.root, 60)
        self.first, self.totals = self.service.active(), manager.probe(self.config, self.service.active())
        (self.folder / LARGE).parent.mkdir(parents=True, exist_ok=True)
        (self.folder / LARGE).write_bytes(b"a large video")

    def next_release(self, damage=""):
        with (self.release("next") / "album/home_album.py").open("a", encoding="utf-8") as file:
            file.write(damage)

    def killed(self, action, place, count=1):
        (self.root / "here").unlink(missing_ok=True)
        with tempfile.TemporaryFile() as said:
            work = subprocess.Popen([sys.executable, "-B", "-c", self.WORK, str(ROOT / "scripts"), str(self.root), action, place, str(count)],
                                    stdout=said, stderr=said)
            try:
                until = time.monotonic() + 90
                while not (self.root / "here").exists():
                    if work.poll() is not None or time.monotonic() > until:
                        said.seek(0)
                        self.fail(f"{action} did not reach {place}: {said.read().decode(errors='replace')[-2000:]}")
                    time.sleep(.05)
                with self.assertRaisesRegex(RuntimeError, "still at work"), manager.exclusive(self.root, "status"):
                    self.fail("the lock of a living command was taken")
            finally:
                work.kill()
                work.wait()

    def recovered(self, runs):
        with self.assertRaisesRegex(cutoff.CutOff, "album-service.py recover"), manager.exclusive(self.root, "status"):
            self.fail("a command went on after one that was cut off")
        with cutoff.exclusive(self.root, "recover", recovering=True) as cut:
            self.assertTrue(cut)
            cutoff.recover(manager.Manager(self.root, 60), None)
        self.assertEqual(self.service.active(), runs)
        self.assertEqual(manager.probe(self.config, runs), self.totals)
        self.assertEqual((self.folder / LARGE).read_bytes(), b"a large video")
        with cutoff.exclusive(self.root, "recover", recovering=True) as cut:
            self.assertFalse(cut)

    def leftovers(self):
        found = list(self.folder.parent.glob(".ourdays-recovery-*"))
        for folder in found:
            shutil.rmtree(folder)
        return len(found)

    def test_an_update_killed_at_every_step(self):
        self.album()
        # The new version deletes a file and starts, but the update is killed before it is accepted.
        self.next_release(f"\n_build = build\ndef build(folder, *a, **k):\n    from pathlib import Path\n"
                          f"    (Path(folder) / '{LARGE}').unlink(missing_ok=True)\n    return _build(folder, *a, **k)\n")
        # The third look at the album is the first one at the new version, which has deleted the file by then.
        for place, count in (("online", 1), ("pausing", 1), ("copying", 1), ("testing", 1), ("probe", 3)):
            with self.subTest(place):
                self.killed("update", place, count)
                self.assertEqual((self.folder / LARGE).exists(), place != "probe")
                self.recovered(self.first)
                self.assertEqual(self.leftovers(), 1, "the folder is named, not deleted")
                self.assertIn("cut off", terminal.last_update(self.root))

    def test_killed_on_the_way_back_and_then_recover_too(self):
        self.album()
        self.next_release("\ndef build(*a, **k):\n    raise RuntimeError('broken')\n")
        for count in (1, 2):
            with self.subTest(rename=count):
                self.killed("update", "rename", count)
                if count == 1:
                    self.killed("recover", "rename", 1)
                self.recovered(self.first)
                self.leftovers()

    def test_killed_after_the_new_version_answers(self):
        self.album()
        self.next_release()
        self.killed("update", "tidying")
        self.recovered("next")
        self.assertIn("finished", terminal.last_update(self.root))

    def test_stop_killed_in_the_pause(self):
        self.album()
        self.killed("stop", "pausing")
        self.recovered(self.first)

    def test_a_copy_that_is_not_whole_changes_nothing(self):
        self.album()
        self.next_release()
        self.killed("update", "testing")
        scratch, = self.folder.parent.glob(".ourdays-recovery-*")
        (scratch / "before" / LARGE).unlink()
        for _ in range(2):
            with self.assertRaisesRegex(RuntimeError, "not whole"), cutoff.exclusive(self.root, "recover", recovering=True):
                cutoff.recover(manager.Manager(self.root, 60), None)
        self.assertTrue((self.folder / LARGE).exists())
        self.assertTrue((scratch / "before").is_dir())

    # The installation up to one place, with a stand-in for the release.
    INSTALL = """
import json, pathlib, sys, time
sys.path.insert(0, sys.argv[1])
from home_service import manager
root, folder, place = pathlib.Path(sys.argv[2]), pathlib.Path(sys.argv[3]), sys.argv[4]
def here(name):
    if name == place:
        (root / "here").touch()
        time.sleep(600)
def prepare(root, https):
    here("prepare")
    release = root / "releases/first"
    (release / "scripts/home_service").mkdir(parents=True)
    (release / "scripts/home_service/host.py").touch()
    manager.write(release / "python.json", sys.executable)
    return release
def setup(*args, **more):
    folder.mkdir()
    (folder / "album.sqlite3").touch()
    here("setup")
def restored(*args):
    (folder / ".restoring").mkdir(parents=True)
    here("restore")
manager.subprocess.run, manager.restored, manager.native.check = setup, restored, lambda *args: None
manager.install(root, dict(folder=str(folder), port=1, https=False, address=None, this_computer_only=True), None, False,
                prepare, lambda *args, **more: here("register"), restore={} if place == "restore" else None)
"""

    def test_an_installation_killed_at_every_step(self):
        self.root = self.base / ".ourdays-service"      # where the real command looks
        for place, both in (("prepare", False), ("restore", False), ("setup", True), ("register", True)):
            with self.subTest(place):
                work = subprocess.Popen([sys.executable, "-B", "-c", self.INSTALL, str(ROOT / "scripts"), str(self.root), str(self.folder), place])
                try:
                    until = time.monotonic() + 60
                    while not (self.root / "here").exists():
                        self.assertTrue(work.poll() is None and time.monotonic() < until, "the installation did not get there")
                        time.sleep(.05)
                finally:
                    work.kill()
                    work.wait()
                register = Mock()
                if place == "register":     # not with the real command: it would ask the service manager of this computer
                    with self.assertRaisesRegex(RuntimeError, "Give another name") as told, \
                            cutoff.exclusive(self.root, "recover", recovering=True):
                        cutoff.half_installed(self.root, register)
                    said = [str(told.exception)]
                    self.assertTrue(register.call_args.kwargs["remove"] and register.call_args.kwargs["missing_ok"])
                    self.assertEqual(manager.read(self.root / "job.json"), {"mode": "exit"})
                else:
                    said = [self.said("recover"), self.said("recover")]      # the same answer as often as one asks
                    self.assertIn("album-service.py recover", self.said("status"))
                for text in said:
                    self.assertIn(f"  {self.root}\n", text)
                    self.assertEqual(f"  {self.folder}\n" in text, both)
                    self.assertNotIn("FileNotFoundError", text)
                self.root.rename(self.base / f"root-{place}")        # possible, also on Windows
                if self.folder.exists():
                    self.folder.rename(self.base / f"album-{place}")

    def said(self, action):
        home = dict(os.environ, HOME=str(self.base), USERPROFILE=str(self.base), PYTHONUTF8="1")
        done = subprocess.run([sys.executable, "-B", str(ROOT / "scripts/album-service.py"), action], env=home,
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT, encoding="utf-8", timeout=60)
        self.assertEqual(done.returncode, 1, done.stdout)
        return done.stdout

    def test_a_removal_that_was_cut_off_is_finished(self):
        self.album()
        with self.assertRaises(RecursionError), cutoff.exclusive(self.root, "remove"):
            cutoff.note(self.root, "removing")
            raise RecursionError
        register = Mock()
        with cutoff.exclusive(self.root, "recover", recovering=True) as cut:
            self.assertTrue(cut)
            self.assertFalse(cutoff.recover(self.service, register))
        self.assertTrue(register.call_args.kwargs["missing_ok"])

    def test_nothing_registered_is_fine_after_a_cut(self):
        with patch.object(Path, "home", return_value=self.base), patch.object(manager.native.subprocess, "check_call") as run, \
                patch.object(manager.native, "user_bus", return_value={}):
            manager.native.register(self.root, sys.executable, False, remove=True, missing_ok=True)
            if sys.platform == "win32":
                self.assertEqual(run.call_args.kwargs["env"]["OURDAYS_MISSING"], "yes")
            else:
                with self.assertRaises(OSError):
                    manager.native.register(self.root, sys.executable, False, remove=True)

    def test_the_lock_of_an_older_version_is_left_alone(self):
        self.root.mkdir(exist_ok=True)
        (self.root / "maintenance.lock").mkdir()
        for recovering in (False, True):
            with self.assertRaisesRegex(RuntimeError, "older version"), cutoff.exclusive(self.root, "x", recovering=recovering):
                self.fail("nobody knows whether the older command still runs")
        self.assertTrue((self.root / "maintenance.lock").is_dir())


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

    def test_too_little_space_is_said_before_the_download(self):
        self.small_album()
        service, candidate = Mock(root=self.root, folder=self.folder, config={"https": False}), self.base / "candidate"
        service.active.return_value = "first"
        candidate.mkdir()
        said = io.StringIO()
        with patch.object(manager, "extract", return_value=candidate), patch.object(manager, "prepare_runtime") as download, \
                patch.object(recovery.shutil, "disk_usage", return_value=Mock(free=100)), redirect_stdout(said), \
                self.assertRaisesRegex(RuntimeError, "only 100 bytes free"):
            manager.update_checkout(service, full=True)
        download.assert_not_called()
        service.update.assert_not_called()
        self.assertFalse(candidate.exists())
        self.assertIn("Space for the temporary copy", said.getvalue())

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

    @unittest.skipIf(os.name == "nt", "Windows has no user number and no systemd")
    def test_linux_user_bus_works_without_dbus_user_session_and_names_fix_when_missing(self):
        import os
        from home_service import native
        runtime_dir = self.base / "run-user" / "1000"
        private = runtime_dir / "systemd" / "private"
        bus = runtime_dir / "bus"
        with patch.object(native.os, "getuid", return_value=1000), \
                patch.object(native, "Path", side_effect=lambda p: self.base / "run-user" if p == "/run/user" else Path(p)):
            with self.assertRaisesRegex(RuntimeError, r"loginctl enable-linger.*dbus-user-session"):
                native.user_bus()
            with patch.object(Path, "is_socket", autospec=True, side_effect=lambda p: p == private), \
                    patch.dict(os.environ, {"DBUS_SESSION_BUS_ADDRESS": "unix:path=/stale"}):
                env = native.user_bus()
                self.assertEqual(env["XDG_RUNTIME_DIR"], str(runtime_dir))
                self.assertNotIn("DBUS_SESSION_BUS_ADDRESS", env)
            with patch.object(Path, "is_socket", autospec=True, side_effect=lambda p: p == bus):
                env = native.user_bus()
                self.assertEqual(env["XDG_RUNTIME_DIR"], str(runtime_dir))
                self.assertEqual(env["DBUS_SESSION_BUS_ADDRESS"], f"unix:path={bus}")

    def test_preflight_venv_ready_catches_missing_ensurepip_with_exact_apt_command(self):
        from home_service import preflight
        with patch.object(preflight.importlib.util, "find_spec", side_effect=lambda name: None if name == "ensurepip" else object()), \
                patch.object(preflight.sys, "platform", "linux"), \
                patch.object(preflight.shutil, "which", return_value="/usr/bin/apt-get"):
            minor = f"{sys.version_info.major}.{sys.version_info.minor}"
            with self.assertRaisesRegex(RuntimeError, rf"sudo apt install python{minor}-venv"):
                preflight.venv_ready()


if __name__ == "__main__":
    import skips
    unittest.main(testRunner=skips.Strict)
