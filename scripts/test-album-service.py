"""Exercise the actual supervisor and HTTP album without registering any OS job."""
from contextlib import closing
import http.client
import io
import json
from pathlib import Path
import plistlib
import shutil
import socket
import ssl
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

from home_service import manager, native
from home_service.erase import erase, inventory
from home_service.host import read, write

ROOT = Path(__file__).resolve().parents[1]
FAMILY = ROOT / "album/fixtures/lantern-bay-family.json"


class ServiceTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve() / "Album test ü"
        self.base.mkdir()
        self.root = self.base / "state"
        self.folder = self.base / "data"
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            self.port = sock.getsockname()[1]
        self.config = dict(folder=str(self.folder), port=self.port, https=False,
                           address=None, this_computer_only=True)

    @unittest.skipIf(sys.platform == "win32", "Native rehearsal uses POSIX pipes")
    def test_native_rehearsal_accounts_for_piped_passwords(self):
        from home_service.rehearse_native import answer_setup
        database = self.base / "blank.sqlite3"
        database.touch()
        # The parent consumes one line, then a different process reads the password twice.
        child = """import subprocess,sys
name = input("Choose an administrator name: ")
sys.exit(subprocess.call([sys.executable, "-B", sys.argv[1], "add-admin", name, "--db", sys.argv[2]]))
"""
        command = [sys.executable, "-B", "-c", child, str(ROOT / "album/hosting/shared_edits.py"), str(database)]
        answer_setup(command, timeout=10)
        with closing(sqlite3.connect(database)) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM admins").fetchone()[0], 1)

    def test_windows_job_read_retries_during_replacement(self):
        from home_service import host
        job = Mock()
        job.read_text.side_effect = [PermissionError(), PermissionError(), '{"mode":"pause"}']
        with patch.object(host, "os") as platform, patch.object(host.time, "sleep") as wait:
            platform.name = "nt"
            self.assertEqual(read(job), {"mode": "pause"})
            self.assertEqual(wait.call_count, 2)
            self.assertEqual(job.read_text.call_count, 3)

    def test_job_read_stops_on_persistent_or_unrelated_errors(self):
        from home_service import host
        with patch.object(host, "os") as platform, patch.object(host.time, "sleep") as wait:
            for system, error, attempts in [("nt", PermissionError, 25), ("posix", PermissionError, 1),
                                            ("nt", FileNotFoundError, 1)]:
                with self.subTest(system=system, error=error):
                    platform.name = system
                    job = Mock()
                    job.read_text.side_effect = error
                    wait.reset_mock()
                    with self.assertRaises(error):
                        read(job)
                    self.assertEqual(job.read_text.call_count, attempts)
                    self.assertEqual(wait.call_count, attempts - 1)
            job = Mock()
            job.read_text.return_value = "{"
            with self.assertRaises(json.JSONDecodeError):
                read(job)
            job.read_text.assert_called_once_with(encoding="utf-8")

    def test_installer_requires_supported_python_before_writing(self):
        with patch.object(manager.sys, "version_info", (3, 11, 0)), patch.object(manager, "stage") as prepare:
            with self.assertRaisesRegex(RuntimeError, "This is Python 3.11. Our Days needs 3.12"):
                manager.install(self.root, self.config, FAMILY, False, prepare, Mock())
        prepare.assert_not_called()
        self.assertFalse(self.root.exists())
        self.assertFalse(self.folder.exists())

    def test_setup_failure_can_be_retried_without_an_album_or_registration(self):
        attempt = Mock(side_effect=RuntimeError("network"))
        register = Mock()
        for _ in range(2):
            with self.assertRaisesRegex(RuntimeError, "network"):
                manager.install(self.root, self.config, FAMILY, False, attempt, register)
            self.assertFalse(self.root.exists())
            self.assertFalse(self.folder.exists())
        register.assert_not_called()

    def test_first_install_still_uses_runtime_staging(self):
        import runpy
        cli = ROOT / "scripts/album-service.py"
        for flags in ([], ["--manual-readers"]):
            with (patch.object(manager, "install", side_effect=StopIteration) as install,
                  patch.object(Path, "home", return_value=self.base),
                  patch.object(sys, "argv", [str(cli), "install", "--family", str(FAMILY),
                                             "--port", str(self.port), *flags]),
                  patch.object(manager.preflight, "runtime"), patch.object(manager.preflight, "readers_fit"), patch("os.umask"),
                  patch("os.geteuid", return_value=1000, create=True),
                  patch.object(sys, "path", sys.path.copy())):
                with self.assertRaises(StopIteration):
                    runpy.run_path(str(cli))["main"]()
                prepare = install.call_args.kwargs["prepare"]
                self.assertIs(prepare.func, manager.stage)
                self.assertEqual(prepare.keywords, {"manual_readers": bool(flags), "readers_folder": None})

    def test_only_hashed_wheels_from_staged_release(self):
        with patch.object(manager.subprocess, "run") as process:
            manager.install_images(Path(sys.executable), self.base)
        command = process.call_args.args[0]
        self.assertIn("--only-binary=:all:", command)
        self.assertIn("--require-hashes", command)
        self.assertEqual(command[-1], str(self.base / "scripts/home_service/requirements.lock"))
        self.assertTrue(process.call_args.kwargs["check"])
        self.assertNotIn("--no-deps", command)

    def test_update_short_of_space_does_not_pause(self):
        self.root.mkdir()
        self.folder.mkdir()
        (self.folder / "photo").write_bytes(b"demo")
        write(self.root / "job.json", {"mode": "active", "release": "first"})
        write(self.root / "config.json", self.config)
        service = manager.Manager(self.root)
        with patch.object(manager, "probe", return_value=(0, 0)), patch.object(
                service, "pause", side_effect=AssertionError("paused")) as pause, patch.object(
                shutil, "disk_usage", return_value=Mock(free=2)):
            with self.assertRaisesRegex(RuntimeError, r"4 bytes.*2 bytes"):
                service.update("second")
        pause.assert_not_called()

    def test_status_explains_runtime_or_latest_private_failure(self):
        import os
        from home_service import host
        self.root = self.base / ".ourdays-service"
        release = self.root / "releases" / "first"
        release.mkdir(parents=True)
        write(self.root / "job.json", {"mode": "active", "release": "first"})
        write(self.root / "config.json", self.config)
        registration = self.root / "registration.json"
        write(registration, {"python": str(self.base / "gone"), "boot": False})
        write(release / "python.json", sys.executable)

        def status():
            env = dict(os.environ, HOME=str(self.base), USERPROFILE=str(self.base))
            result = subprocess.run([sys.executable, "-B", str(ROOT / "scripts/album-service.py"), "status"],
                                    cwd=self.base, capture_output=True, timeout=15, env=env)
            self.assertNotEqual(result.returncode, 0)
            return result.stderr

        self.assertIn(b"Python is missing", status())
        write(registration, {"python":sys.executable,"boot":False})
        write(release / "python.json", str(self.base / "missing"))
        self.assertIn(b"Python is missing", status())
        write(release / "python.json", sys.executable)
        code = "import sys; print('private name'*10000,file=sys.stderr);raise PermissionError('private name')"
        self.assertNotEqual(host.run_child(self.root, [sys.executable, "-c", code]), 0)
        error = self.root / "last-error.txt"
        self.assertLess(error.stat().st_size, 4096)
        if os.name != 'nt': self.assertEqual(error.stat().st_mode & 0o077, 0)
        self.assertNotIn(b"private name", error.read_bytes())
        self.assertIn(b"PermissionError", status())
        self.assertEqual(host.run_child(self.root, [sys.executable, "-c", "pass"]), 0)
        self.assertFalse(error.exists())

    def test_only_the_albums_own_error_lines_are_kept_while_it_runs(self):
        import contextlib
        import io
        import os
        from home_service import host
        sys.path.insert(0, str(ROOT / "album"))
        self.addCleanup(sys.path.remove, str(ROOT / "album"))
        from hosting import error_log
        root = self.base / "service"
        root.mkdir()
        kept = root / "recent-errors.txt"
        # What the album really writes, first and repeated, has the form that the supervisor knows. The error comes
        # from inside the album, so the place does not depend on the folder this test is started from.
        real = io.StringIO()
        with patch.dict(error_log._seen, clear=True), contextlib.redirect_stderr(real), patch.object(
                error_log.time, "monotonic", side_effect=[0, 1, 700]):
            for _ in range(3):
                try:
                    error_log.place("/private/lia.jpg")
                except AttributeError as exc:
                    error_log.report(exc)
        lines = real.getvalue().splitlines()
        self.assertEqual(len(lines), 2)
        for line in lines:
            self.assertRegex(line, r"^Unexpected error: AttributeError at error_log\.py:\d+")
        good = lines + ["Unexpected error: KeyError at unknown place"]
        bad = ["Unexpected error: OSError at /private/lia.jpg:3", "Unexpected error: OSError at uploads.py:12 lia",
               "lia Unexpected error: OSError at uploads.py:12", "Unexpected error: lia at Seaside",
               "Unexpected error: OSError at uploads.py:12 (lia more since the last line)",
               "x" * 2048 + "lia", "PermissionError: /private/lia.jpg", "  File \"/private/lia.py\", line 3"]
        code = "import sys\nfor line in sys.argv[1:]:print(line,file=sys.stderr)"
        self.assertEqual(host.run_child(root, [sys.executable, "-c", code, *bad, *good, *bad]), 0)
        text = kept.read_text(encoding="utf-8")
        self.assertEqual([line.split(" ", 1)[1] for line in text.splitlines()], good)
        for line in text.splitlines():
            self.assertRegex(line, r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ ")
        self.assertNotIn("lia", text)
        if os.name != "nt":
            self.assertEqual(kept.stat().st_mode & 0o077, 0)
        # A restart keeps the lines. Only the newest ones stay.
        code = "import sys\nfor i in range(130):print(f'Unexpected error: OSError at uploads.py:{i}',file=sys.stderr)"
        host.run_child(root, [sys.executable, "-c", code])
        lines = kept.read_text(encoding="utf-8").splitlines()
        self.assertEqual(len(lines), host.KEEP_ERRORS)
        self.assertTrue(lines[0].endswith(":30") and lines[-1].endswith(":129"))
        self.assertLess(kept.stat().st_size, 16384)
        # A file that cannot be written stops neither the album nor its supervisor.
        with patch.object(host.os, "replace", side_effect=OSError):
            self.assertEqual(host.run_child(root, [sys.executable, "-c", code]), 0)

    def test_native_specifications(self):
        command = ["/opt/a path/python", "-I", "-B", "/x/$home%/host.py"]
        parsed = plistlib.loads(native.plist(command))
        self.assertEqual(parsed["ProgramArguments"], command)
        self.assertEqual(parsed["SoftResourceLimits"], {"NumberOfFiles": 10240})
        self.assertNotIn("SoftResourceLimits", plistlib.loads(native.plist(command, limits=False)))
        self.assertEqual(plistlib.loads(native.plist(command, "tester"))["UserName"], "tester")
        self.assertIn('"/x/$$home%%/host.py"', native.unit(command))
        self.assertIn("\nLimitNOFILE=10240\n", native.unit(command))
        self.assertNotIn("LimitNOFILE", native.unit(command, limits=False))
        self.assertIn("\nIPAddressDeny=any\n", native.unit(command))
        self.assertIn("IPAddressAllow=localhost link-local 10.0.0.0/8 172.16.0.0/12 192.168.0.0/16 fc00::/7\n", native.unit(command))
        with self.assertRaises(ValueError):
            native.unit(["bad\npath"])
        with patch.object(native.sys, "platform", "win32"), patch.object(native.subprocess, "check_call") as run:
            native.register(self.root, sys.executable, True)
            self.assertEqual(run.call_args.kwargs["env"]["OURDAYS_BOOT"], "yes")
            self.assertIn("-RunLevel Limited", run.call_args.args[0][-1])
            self.assertNotIn("-Force", run.call_args.args[0][-1])

    def test_native_remove_accepts_current_and_legacy_definitions(self):
        command = [sys.executable, "-I", "-B", str(self.root / "host.py")]
        fake_pwd = Mock(getpwuid=Mock(return_value=Mock(pw_name="tester")))
        agent = self.base / "Library/LaunchAgents" / (native.LABEL + ".plist")
        agent.parent.mkdir(parents=True)
        with (patch.object(native.sys, "platform", "darwin"),
              patch.dict(sys.modules, {"pwd": fake_pwd}),
              patch.object(native.os, "getuid", return_value=501, create=True),
              patch.object(Path, "home", return_value=self.base),
              patch.object(native.subprocess, "check_call") as run):
            for limits in (True, False):
                agent.write_bytes(native.plist(command, limits=limits))
                native.register(self.root, sys.executable, False, remove=True)
                self.assertFalse(agent.exists())
            agent.write_bytes(native.plist([*command, "--unexpected"]))
            with self.assertRaisesRegex(RuntimeError, "Service definition changed"):
                native.register(self.root, sys.executable, False, remove=True)
            self.assertTrue(agent.exists())
            agent.unlink()
            self.assertEqual(run.call_count, 2)

        service_file = self.base / ".config/systemd/user/ourdays.service"
        service_file.parent.mkdir(parents=True)
        with (patch.object(native.sys, "platform", "linux"), patch.object(native, "user_bus", return_value={}),
              patch.object(Path, "home", return_value=self.base),
              patch.object(native.subprocess, "check_call") as run):
            for limits in (True, False):
                service_file.write_bytes(native.unit(command, limits=limits).encode("utf-8"))
                native.register(self.root, sys.executable, False, remove=True)
                self.assertFalse(service_file.exists())
            service_file.write_bytes(native.unit([*command, "--unexpected"]).encode("utf-8"))
            with self.assertRaisesRegex(RuntimeError, "Service definition changed"):
                native.register(self.root, sys.executable, False, remove=True)
            self.assertTrue(service_file.exists())
            service_file.unlink()
            self.assertEqual(run.call_count, 4)

    def test_runner_caches_control_and_display_json_until_stat_changes(self):
        import os
        from home_service import runner
        job_path = self.base / "job.json"
        display_path = self.base / "display.json"
        write(job_path, {"mode": "active", "nonce": "a" * 24, "release": "first"})
        job_cache = runner.CachedJson(job_path)
        display_cache = runner.CachedJson(display_path, missing_none=True)
        with patch.object(runner, "read", wraps=runner.read) as spy:
            for _ in range(5):
                self.assertEqual(job_cache()["mode"], "active")
            self.assertEqual(spy.call_count, 1)
            prior = job_path.stat()
            write(job_path, {"mode": "pause", "nonce": "b" * 24, "release": "first"})
            os.utime(job_path, ns=(prior.st_atime_ns, prior.st_mtime_ns))
            self.assertEqual(job_cache()["mode"], "pause")
            self.assertEqual(job_cache()["nonce"], "b" * 24)
            self.assertEqual(spy.call_count, 2)
            for _ in range(3):
                self.assertEqual(job_cache()["mode"], "pause")
            self.assertEqual(spy.call_count, 2)

            self.assertIsNone(display_cache())
            self.assertIsNone(display_cache())
            self.assertEqual(spy.call_count, 2)
            write(display_path, {"version": "0.0.1-a", "notes": "demo"})
            self.assertEqual(display_cache()["version"], "0.0.1-a")
            self.assertEqual(display_cache()["version"], "0.0.1-a")
            self.assertEqual(spy.call_count, 3)
            prior_display = display_path.stat()
            write(display_path, {"version": "0.0.1-b", "notes": "demo"})
            os.utime(display_path, ns=(prior_display.st_atime_ns, prior_display.st_mtime_ns))
            self.assertEqual(display_cache()["version"], "0.0.1-b")
            self.assertEqual(spy.call_count, 4)
            display_path.unlink()
            self.assertIsNone(display_cache())
            self.assertEqual(spy.call_count, 4)

    def test_refuse_existing_and_unconfirmed_stop(self):
        self.folder.mkdir()
        with self.assertRaises(RuntimeError):
            manager.install(self.root, self.config, FAMILY, False)
        self.root.mkdir()
        write(self.root / "config.json", self.config)
        write(self.root / "stopped.json", "prior-nonce")
        with self.assertRaisesRegex(RuntimeError, "Stop unconfirmed"):
            manager.Manager(self.root, timeout=.1).pause()

    def test_only_version_and_notes_can_change_while_running(self):
        import re
        manager.install(self.root, self.config, FAMILY, False, self.prepare, self.start)
        service = manager.Manager(self.root)
        prior_job = read(service.job)
        active = self.root / "releases/first"
        source = self.root / "releases/candidate"
        shutil.copytree(active, source)
        file = source / "album/hosting/shared_edits.py"
        file.write_bytes(re.sub(rb"(?m)^ALBUM_VERSION='[^']+'", b"ALBUM_VERSION='0.0.1-test.1'", file.read_bytes()))
        notes = source / "album/dist/known-limits.txt"
        notes.write_bytes(b"Fictional test notes")
        self.assertIsNone(manager.metadata.compatible(active, source, False))
        write(active / "reader-mode.json", False)
        self.assertIsNone(manager.metadata.compatible(active, source, True))
        expected = manager.metadata.compatible(active, source, False)
        self.assertEqual(expected["version"], "0.0.1-test.1")
        with patch.object(manager, "extract", return_value=source), patch.object(
                service, "pause", side_effect=AssertionError("paused")), patch.object(
                manager, "prepare_runtime", side_effect=AssertionError("installed")):
            manager.update_checkout(service)
        self.assertEqual(read(service.job), prior_job)
        self.assertEqual(read(active / "display.json"), expected)
        self.assertFalse(source.exists())
        self.assertEqual(manager.probe(dict(self.config, _display=expected), "first"), (1, 1))
        service.stop()
        service.start()
        self.assertEqual(manager.probe(dict(self.config, _display=expected), "first"), (1, 1))
        versions = []
        def reject(info):
            versions.append(info["version"])
            if info != expected:
                raise RuntimeError("unverified")
        with self.assertRaisesRegex(RuntimeError, "unverified"):
            manager.metadata.apply(active, dict(expected, version="0.0.1-test.2"), reject)
        self.assertEqual(versions, ["0.0.1-test.2", "0.0.1-test.1"])
        self.assertEqual(read(active / "display.json"), expected)
        shutil.copytree(active, source)
        for part in ("album/home_album.py", "album/dist/index.html", "scripts/home_service/runner.py",
                     "album/hosting/shared_edits.py"):
            target = source / part
            before = target.read_bytes()
            target.write_bytes(before + b"\n")
            self.assertIsNone(manager.metadata.compatible(active, source, False), part)
            target.write_bytes(before)
        with patch.object(manager, "extract", return_value=source), patch.object(manager.preflight, "runtime"), patch.object(
                manager, "prepare_runtime") as prepare, patch.object(service, "update") as update:
            manager.update_checkout(service, full=True)
            manager.update_checkout(service, proxy_url="https://photos.example.org")
            self.assertEqual(prepare.call_count, 2)
            self.assertEqual(update.call_count, 2)

    def test_warm_media_is_not_authoritative(self):
        import os
        from contextlib import redirect_stdout
        images = self.folder / "uploads/images"
        images.mkdir(parents=True)
        changed = images / "changed.jpg"
        removed = images / "removed.jpg"
        kept = images / "kept.jpg"
        for file in (changed, removed, kept):
            file.write_bytes(b"before")
        dbfile = self.folder / "album.sqlite3"
        with closing(sqlite3.connect(dbfile)) as db:
            db.execute("CREATE TABLE example(title TEXT)")
        cache = self.base / "warm"
        before = self.base / "copy"
        output = io.StringIO()
        with redirect_stdout(output):
            total, media = manager.recovery.plan(self.folder)
            manager.recovery.warm(self.folder, cache, media)
            self.assertFalse((cache / "album.sqlite3").exists())
            old = changed.stat()
            changed.write_bytes(b"latest")
            os.utime(changed, ns=(old.st_atime_ns, old.st_mtime_ns))
            removed.unlink()
            (images / "new.jpg").write_bytes(b"new")
            with closing(sqlite3.connect(dbfile)) as db, db:
                db.execute("INSERT INTO example VALUES('latest')")
            manager.snapshot(self.folder, before, total, cache)
        copied = before / "uploads/images"
        self.assertEqual((copied / "changed.jpg").read_bytes(), b"latest")
        self.assertFalse((copied / "removed.jpg").exists())
        self.assertEqual((copied / "new.jpg").read_bytes(), b"new")
        self.assertEqual((copied / "kept.jpg").read_bytes(), b"before")
        self.assertFalse(os.path.samefile(copied / "kept.jpg", kept))
        with closing(sqlite3.connect(before / "album.sqlite3")) as db:
            self.assertEqual(db.execute("SELECT title FROM example").fetchone(), ("latest",))
        self.assertIn("Online", output.getvalue())
        self.assertIn("Paused", output.getvalue())
        self.assertNotIn("changed.jpg", output.getvalue())
        self.assertNotIn(str(self.folder), output.getvalue())

    def test_cow_plan_requires_mutable_space_only_and_preserves_single_link(self):
        import os
        originals = self.folder / "uploads/originals"
        originals.mkdir(parents=True)
        large = originals / "large.jpg"
        large.write_bytes(b"p" * 262144)
        (self.folder / "album.sqlite3").write_bytes(b"d" * 4096)
        with patch.object(manager.recovery, "can_clone", return_value=True):
            with patch.object(shutil, "disk_usage", return_value=Mock(free=16384)):
                total, media = manager.recovery.plan(self.folder)
                self.assertEqual(total, 266240)
                self.assertEqual(len(media), 1)
            with patch.object(shutil, "disk_usage", return_value=Mock(free=2048)):
                with self.assertRaisesRegex(RuntimeError, r"8192 bytes.*2048 bytes"):
                    manager.recovery.plan(self.folder)
        with patch.multiple(manager.recovery, can_clone=Mock(return_value=False), can_link=Mock(return_value=False)), patch.object(
                shutil, "disk_usage", return_value=Mock(free=16384)):
            with self.assertRaisesRegex(RuntimeError, r"266240 bytes.*16384 bytes"):
                manager.recovery.plan(self.folder)
        cloned = self.base / "cloned.jpg"
        if manager.recovery.clone_file(large, cloned):
            self.assertEqual(cloned.read_bytes(), b"p" * 262144)
            self.assertFalse(os.path.samefile(large, cloned))
            self.assertEqual(large.lstat().st_nlink, 1)
            self.assertEqual(cloned.lstat().st_nlink, 1)
            large.write_bytes(b"updated")
            self.assertEqual(cloned.read_bytes(), b"p" * 262144)

    def test_settled_warm_media_skips_paused_rehash_unless_changed(self):
        import os
        import time
        images = self.folder / "uploads/images"
        images.mkdir(parents=True)
        settled = images / "settled.jpg"
        edited = images / "edited.jpg"
        tampered = images / "tampered.jpg"
        for file in (settled, edited, tampered):
            file.write_bytes(b"before")
        dbfile = self.folder / "album.sqlite3"
        with closing(sqlite3.connect(dbfile)) as db:
            db.execute("CREATE TABLE example(title TEXT)")
        time.sleep(2.1)
        cache = self.base / "warm-noncow"
        before = self.base / "copy-noncow"
        hashed = []
        real_digest = manager.recovery.digest
        real_copy_and_hash = manager.recovery.copy_and_hash
        copied_count = [0]

        def copy_then_settle(src, dst):
            result = real_copy_and_hash(src, dst)
            copied_count[0] += 1
            if copied_count[0] == 3:
                # Let staged files settle before warm()'s verification pass, as in a multi-second library copy.
                time.sleep(2.1)
            return result

        def record_digest(path):
            hashed.append(Path(path))
            return real_digest(path)

        with patch.object(manager.recovery, "clone_file", return_value=False):
            total, media = manager.recovery.plan(self.folder)
            with patch.object(manager.recovery, "copy_and_hash", side_effect=copy_then_settle):
                manager.recovery.warm(self.folder, cache, media)
            old = edited.stat()
            edited.write_bytes(b"latest")
            os.utime(edited, ns=(old.st_atime_ns, old.st_mtime_ns))
            staged_tampered = cache / "uploads/images/tampered.jpg"
            old_staged = staged_tampered.stat()
            staged_tampered.write_bytes(b"corrup")
            os.utime(staged_tampered, ns=(old_staged.st_atime_ns, old_staged.st_mtime_ns))
            with patch.object(manager.recovery, "digest", side_effect=record_digest):
                manager.snapshot(self.folder, before, total, cache)
        hashed_names = {p.name for p in hashed}
        self.assertNotIn("settled.jpg", hashed_names)
        self.assertIn("edited.jpg", hashed_names)
        self.assertIn("tampered.jpg", hashed_names)
        copied = before / "uploads/images"
        self.assertEqual((copied / "settled.jpg").read_bytes(), b"before")
        self.assertFalse(os.path.samefile(copied / "settled.jpg", settled))
        self.assertEqual((copied / "settled.jpg").lstat().st_nlink, 1)
        self.assertEqual((copied / "edited.jpg").read_bytes(), b"latest")
        self.assertEqual((copied / "tampered.jpg").read_bytes(), b"before")

    def test_corrupt_warm_or_post_warm_staged_media_is_recopied_and_verified(self):
        import os
        images = self.folder / "uploads/images"
        images.mkdir(parents=True)
        bad_warm = images / "bad-warm.jpg"
        post_warm = images / "post-warm.jpg"
        for file in (bad_warm, post_warm):
            file.write_bytes(b"before")
        dbfile = self.folder / "album.sqlite3"
        with closing(sqlite3.connect(dbfile)) as db:
            db.execute("CREATE TABLE example(title TEXT)")
        cache = self.base / "warm-corrupt"
        before = self.base / "copy-corrupt"
        real_copy_and_hash = manager.recovery.copy_and_hash

        def flaky_warm_copy(src, dst):
            digest_bytes = real_copy_and_hash(src, dst)
            if Path(src).name == "bad-warm.jpg":
                Path(dst).write_bytes(b"bad")
            return digest_bytes

        hashed = []
        real_digest = manager.recovery.digest

        def record_digest(path):
            hashed.append(Path(path))
            return real_digest(path)

        with patch.object(manager.recovery, "clone_file", return_value=False):
            total, media = manager.recovery.plan(self.folder)
            with patch.object(manager.recovery, "copy_and_hash", side_effect=flaky_warm_copy):
                manager.recovery.warm(self.folder, cache, media)
            # warm() must reject and unlink a staged file whose read-back digest mismatched.
            self.assertFalse((cache / "uploads/images/bad-warm.jpg").exists())
            staged = cache / "uploads/images/post-warm.jpg"
            self.assertTrue(staged.is_file())
            # Corrupt staged bytes immediately after warm-up, preserving size and mtime.
            prior = staged.stat()
            staged.write_bytes(b"corrup")
            os.utime(staged, ns=(prior.st_atime_ns, prior.st_mtime_ns))
            with patch.object(manager.recovery, "digest", side_effect=record_digest):
                manager.snapshot(self.folder, before, total, cache)
        copied = before / "uploads/images"
        self.assertEqual((copied / "bad-warm.jpg").read_bytes(), b"before")
        self.assertEqual((copied / "post-warm.jpg").read_bytes(), b"before")
        self.assertIn(copied / "bad-warm.jpg", hashed)
        self.assertIn(copied / "post-warm.jpg", hashed)

    def test_coarse_clock_creation_tick_tamper_with_delayed_stop_is_recopied(self):
        import os
        images = self.folder / "uploads/images"
        images.mkdir(parents=True)
        photo = images / "photo.jpg"
        photo.write_bytes(b"before")
        dbfile = self.folder / "album.sqlite3"
        with closing(sqlite3.connect(dbfile)) as db:
            db.execute("CREATE TABLE example(title TEXT)")
        cache = self.base / "warm-coarse"
        before = self.base / "copy-coarse"
        clock = [10_000_000_000]
        real_ctime = manager.recovery.change_time_ns

        def coarse_ctime(path, info):
            if cache in Path(path).parents:
                return (clock[0] // 1_000_000_000) * 1_000_000_000
            return real_ctime(path, info)

        hashed = []
        real_digest = manager.recovery.digest

        def record_digest(path):
            hashed.append(Path(path))
            return real_digest(path)

        with (patch.object(manager.recovery, "clone_file", return_value=False),
              patch.object(manager.recovery, "change_time_ns", side_effect=coarse_ctime),
              patch.object(manager.recovery.time, "time_ns", side_effect=lambda: clock[0])):
            total, media = manager.recovery.plan(self.folder)
            clock[0] = 10_200_000_000
            manager.recovery.warm(self.folder, cache, media)
            # Corrupt staged bytes during the same coarse creation tick (10s), preserving size and mtime.
            staged = cache / "uploads/images/photo.jpg"
            prior = staged.stat()
            clock[0] = 10_800_000_000
            staged.write_bytes(b"corrup")
            os.utime(staged, ns=(prior.st_atime_ns, prior.st_mtime_ns))
            # Delay stop well past _SETTLE_NS before snapshotting.
            clock[0] = 20_000_000_000
            with patch.object(manager.recovery, "digest", side_effect=record_digest):
                manager.snapshot(self.folder, before, total, cache)
        copied = before / "uploads/images/photo.jpg"
        self.assertEqual(copied.read_bytes(), b"before")
        self.assertIn(copied, hashed)

    def test_proxy_update_responds_while_copying_then_resumes(self):
        self.config["proxy_url"] = "https://photos.example.org"
        manager.install(self.root, self.config, FAMILY, False, self.prepare, self.start)
        self.release("second")
        service = manager.Manager(self.root)
        real_snapshot = manager.snapshot
        real_warm = manager.recovery.warm
        def during_warm(*args):
            self.assertEqual(manager.probe(self.config, "first"), (1, 1))
            real_warm(*args)
        def during_copy(*args):
            for path in ("/api/admin/imports/progress", "/uploads/example.jpg"):
                with closing(http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)) as client:
                    client.request("GET", path)
                    with client.getresponse() as result:
                        self.assertEqual(result.status, 503)
                        self.assertEqual(result.getheader("Retry-After"), "10")
                        self.assertEqual(result.getheader("Cache-Control"), "no-store")
                        self.assertEqual(json.loads(result.read()), {"error": "Album maintenance"})
            real_snapshot(*args)
        with patch.object(manager.recovery, "warm", side_effect=during_warm), patch.object(
                manager, "snapshot", side_effect=during_copy):
            service.update("second")
        self.assertEqual(manager.probe(self.config, "second"), (1, 1))
        with patch.object(manager.recovery, "warm", side_effect=OSError("no space")):
            with self.assertRaisesRegex(OSError, "no space"):
                service.update("first")
        self.assertEqual(manager.probe(self.config, "second"), (1, 1))
        self.assertFalse(list(self.base.glob(".ourdays-recovery-*")))

    def test_refuse_mount_before_touching_data(self):
        self.folder.mkdir()
        with patch.object(manager.os.path, "ismount", return_value=True):
            with self.assertRaisesRegex(RuntimeError, "nested mounts"):
                manager.snapshot(self.folder, self.base / "copy")

    def test_reject_bad_database(self):
        self.folder.mkdir()
        (self.folder / "album.sqlite3").write_bytes(b"not SQLite")
        with self.assertRaises(sqlite3.DatabaseError):
            manager.snapshot(self.folder, self.base / "copy")

    def test_maintenance_discards_only_the_declared_small_body(self):
        from home_service.runner import discard_small_post
        handler = Mock(command="POST", headers={"Content-Length": "2"}, rfile=io.BytesIO(b"{}extra"))
        discard_small_post(handler)
        self.assertEqual(handler.rfile.read(), b"extra")
        handler = Mock(command="POST", headers={"Content-Length": "65536"})
        handler.rfile.read1.side_effect = [b"a", b"b", b""]
        discard_small_post(handler)
        self.assertEqual(handler.rfile.read1.call_count, 3)
        for headers in ({}, {"Content-Length": "bad"}, {"Content-Length": "-1"},
                        {"Content-Length": "65537"}, {"Content-Length": "9" * 5000},
                        {"Transfer-Encoding": "chunked", "Content-Length": "2"}):
            with self.subTest(headers=headers):
                handler = Mock(command="POST", headers=headers)
                discard_small_post(handler)
                handler.rfile.read1.assert_not_called()

    def test_maintenance_discard_has_a_total_deadline(self):
        from home_service.runner import discard_small_post
        handler = Mock(command="POST", headers={"Content-Length": "3"})
        handler.rfile.read1.return_value = b"x"
        with patch("home_service.runner.time.monotonic", side_effect=[0, 0, 2]):
            discard_small_post(handler)
        handler.rfile.read1.assert_called_once_with(3)
        handler.rfile.read1.side_effect = TimeoutError
        discard_small_post(handler)

    def retired(self):
        manager.install(self.root, self.config, FAMILY, False, self.prepare, self.start)
        service = manager.Manager(self.root)
        with self.assertRaisesRegex(RuntimeError, "remove"):
            erase(service)
        service.pause()
        service.request("exit")
        return service

    def test_retire_keeps_backups_unless_named_and_bound_to_this_album(self):
        drive = self.base / "storage"
        drive.mkdir()
        target = drive / "album-backup"
        other = drive / "family-notes"
        other.write_bytes(b"untouched")
        service = self.retired()
        self.assertEqual(len(list((target / "uploads/originals").iterdir())), 2)
        cache = self.folder / "album.sqlite3.screening.sqlite3"
        self.assertIn(cache, inventory(service, None)[0])
        readings = self.folder / "album.sqlite3.readings-v2.sqlite3"
        import sqlite3
        from contextlib import closing
        with closing(sqlite3.connect(readings)) as db:
            db.execute('CREATE TABLE readings(photo,stamp,model,faces,width,height)')
        history = self.folder / "recognition-history"
        history.mkdir()
        self.assertIn(history, inventory(service, None)[1])
        history.rmdir()
        self.assertIn(readings, inventory(service, None)[0])
        for ext in ('-journal', '-shm', '-wal'):
            sidecar = readings.with_name(readings.name + ext)
            sidecar.touch()
            self.assertIn(sidecar, inventory(service, None)[0])
            sidecar.unlink()
        orphan = self.folder / "album.sqlite3.readings-v2.links.sqlite3-wal"
        orphan.touch()
        with self.assertRaises(RuntimeError):
            inventory(service, None)
        orphan.unlink()
        with closing(sqlite3.connect(readings)) as db:
            db.execute('CREATE TABLE other_data(id)')
        with self.assertRaises(RuntimeError):
            inventory(service, None)
        readings.unlink()
        kept = self.folder / "album.sqlite3.sign-ins.sqlite3"
        with closing(sqlite3.connect(kept)) as db:
            db.execute('CREATE TABLE sign_in(digest,account,proof,started,ends)')
        self.assertIn(kept, inventory(service, None)[0])
        port = self.folder / "album.sqlite3.apps-port.pem"
        port.write_text("invented", encoding="ascii")
        self.assertIn(port, inventory(service, None)[0])
        copy = self.base / "scores"
        cache.rename(copy)
        self.assertNotIn(cache, inventory(service, None)[0])
        cache.write_bytes(b"other data")
        with self.assertRaises(RuntimeError):
            inventory(service, None)
        cache.unlink()
        cache.mkdir()
        with self.assertRaises(RuntimeError):
            inventory(service, None)
        cache.rmdir()
        copy.rename(cache)
        for suffix in ("-wal", "-shm", "-journal"):
            companion = cache.with_name(cache.name + suffix)
            companion.touch()
            self.assertIn(companion, inventory(service, None)[0])
        self.assertNotIn(target, inventory(service, None)[0])
        with self.assertRaises(RuntimeError):
            inventory(service, self.base)
        mark = target / "ALBUM-BACKUP.json"
        original = mark.read_bytes()
        mark.write_bytes(b"another album")
        with self.assertRaises(RuntimeError):
            inventory(service, drive)
        mark.write_bytes(original)
        with patch("builtins.input", return_value="ERASE") as confirm:
            self.assertTrue(erase(service, drive))
        confirm.assert_called_once()
        self.assertFalse(target.exists())
        self.assertEqual(other.read_bytes(), b"untouched")
        self.assertEqual(list(self.folder.iterdir()), [])

    def test_retire_with_legacy_windows_output(self):
        service = self.retired()
        folder = self.base / "Альбом"
        self.folder.rename(folder)
        self.folder = folder
        self.config["folder"] = str(folder)
        write(self.root / "config.json", self.config)
        service = manager.Manager(self.root)
        buffer = io.BytesIO()
        output = io.TextIOWrapper(buffer, encoding="cp1252", errors="strict", write_through=True)
        with patch("sys.stdout", output), patch("sys.stdin", io.StringIO("no\n")):
            self.assertFalse(erase(service))
        message = buffer.getvalue().decode("cp1252")
        self.assertIn("Permanently remove", message)
        self.assertIn("album.sqlite3", message)
        self.assertIn(ascii(str(folder / "album.sqlite3")), message)
        self.assertEqual(message.count("Type ERASE to confirm"), 1)
        self.assertTrue((self.folder / "album.sqlite3").is_file())

    def test_retire_cancel_links_changes_and_certificates(self):
        service = self.retired()
        ca = self.folder / "https/ca.crt"
        ca.parent.mkdir()
        ca.write_bytes(b"untouched")
        files = self.folder / "uploads/originals"
        with patch("builtins.input", return_value="no"):
            self.assertFalse(erase(service))
        self.assertEqual(len(list(files.iterdir())), 2)
        def changed(prompt):
            (files / "new").write_bytes(b"later")
            return "ERASE"
        with patch("builtins.input", side_effect=changed), self.assertRaises(RuntimeError):
            erase(service)
        self.assertEqual(len(list(files.iterdir())), 3)
        (files / "new").unlink()
        if sys.platform != "win32":
            link = files / "external"
            link.symlink_to(ca)
            with self.assertRaises(RuntimeError):
                inventory(service, None)
            link.unlink()
        with patch("builtins.input", return_value="ERASE"):
            self.assertTrue(erase(service))
        self.assertEqual(list(self.folder.iterdir()), [ca.parent])
        self.assertEqual(ca.read_bytes(), b"untouched")
        self.assertTrue((self.root / "config.json").is_file())

    def test_retire_allows_empty_initial_members_before_and_after_settings_member(self):
        empty_family = self.base / "empty-family.json"
        write(empty_family, dict(read(FAMILY), members=[]))

        manager.install(self.root, self.config, empty_family, False, self.prepare_empty, self.start)
        service = manager.Manager(self.root)
        service.pause()
        service.request("exit")
        saved_family = read(self.folder / "family.json")
        self.assertEqual(saved_family["members"], [])
        self.assertIn(self.folder / "family.json", inventory(service, None)[0])
        for invalid in ({"site": {}, "members": "wrong"}, {"members": []}, []):
            write(self.folder / "family.json", invalid)
            with self.assertRaises(RuntimeError):
                inventory(service, None)
        write(self.folder / "family.json", saved_family)
        members_value = json.dumps([{"id": "ivy", "group": "family", "name": {"en": "Ivy"}, "aliases": ["Ivy"]}])
        with closing(sqlite3.connect(self.folder / "album.sqlite3")) as db, db:
            db.execute("INSERT OR REPLACE INTO settings(key, value, updated_at) VALUES('members', ?, '2026-05-01T00:00:00Z')",
                       (members_value,))
        self.assertEqual(read(self.folder / "family.json")["members"], [])
        with patch("builtins.input", return_value="ERASE"):
            self.assertTrue(erase(service))
        self.assertEqual(list(self.folder.iterdir()), [])

    def test_install_without_a_settings_file_makes_a_new_album(self):
        with self.assertRaisesRegex(RuntimeError, "--family"):
            manager.install(self.root, self.config, self.base / "gone.json", False, self.prepare_empty, self.start)
        self.assertFalse(self.root.exists() or self.folder.exists())
        manager.install(self.root, self.config, None, False, self.prepare_empty, self.start)
        self.assertFalse((self.root / "initial.json").exists())
        kept = read(self.folder / "family.json")
        self.assertEqual((kept["members"], kept["homes"], kept["site"]["title"]["en"]), ([], [], "Our Days"))
        # The next start reads the album's own file, as for every installed album.
        service = manager.Manager(self.root)
        service.pause()
        service.activate("first")
        self.assertEqual(read(self.folder / "family.json"), kept)

    def test_install_uses_the_checkouts_settings_file_only_when_it_exists(self):
        import runpy
        cli = ROOT / "scripts/album-service.py"
        checkout = self.base / "checkout"
        config = checkout / "album/config/family.json"
        config.parent.mkdir(parents=True)
        named = self.base / "gone.json"

        def chosen(*flags):
            with (patch.object(manager, "install", side_effect=StopIteration) as install,
                  patch.object(Path, "home", return_value=self.base),
                  patch.object(sys, "argv", [str(cli), "install", "--port", str(self.port), *flags]),
                  patch.object(manager.preflight, "runtime"), patch.object(manager.preflight, "readers_fit"), patch("os.umask"),
                  patch("os.geteuid", return_value=1000, create=True),
                  patch.object(sys, "path", sys.path.copy())):
                main = runpy.run_path(str(cli))["main"]
                main.__globals__["SOURCE"] = checkout
                main.__globals__["listener"] = lambda args, parser: self.config
                with self.assertRaises(StopIteration):
                    main()
            return install.call_args.args[2]

        self.assertIsNone(chosen())
        self.assertEqual(chosen("--family", str(named)), named)
        write(config, read(FAMILY))
        self.assertEqual(chosen(), config)

    def test_retire_with_wal_sidecars_and_uncheckpointed_backup_proof(self):
        import hashlib
        service = self.retired()
        drive = self.base / "wal-backup-drive"
        target = drive / "album-backup"
        (target / "database").mkdir(parents=True)
        mark = target / "ALBUM-BACKUP.json"
        mark.write_text('{"ok": true, "wal": 1}', encoding="utf-8")
        proof = hashlib.sha256(mark.read_bytes()).hexdigest()
        db_file = self.folder / "album.sqlite3"
        # Write stale proof into main DB file, then switch to WAL with autocheckpoint=0 and keep a live connection
        # open while writing the real proof into album.sqlite3-wal so immutable=1 on the main file would see stale data.
        with closing(sqlite3.connect(db_file)) as setup_db:
            setup_db.execute("PRAGMA journal_mode=WAL")
            with setup_db:
                setup_db.execute(
                    "INSERT OR REPLACE INTO settings(key, value, updated_at) VALUES('backup.folder', ?, '2026-05-01T00:00:00Z')",
                    (json.dumps(str(drive)),))
                setup_db.execute(
                    "INSERT OR REPLACE INTO settings(key, value, updated_at) VALUES('backup.last', ?, '2026-05-01T00:00:00Z')",
                    (json.dumps({"ok": True, "drillProof": "0" * 64}),))
            setup_db.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        holder = sqlite3.connect(db_file)
        try:
            holder.execute("PRAGMA wal_autocheckpoint=0")
            with holder:
                holder.execute(
                    "INSERT OR REPLACE INTO settings(key, value, updated_at) VALUES('backup.last', ?, '2026-05-02T00:00:00Z')",
                    (json.dumps({"ok": True, "drillProof": proof}),))
            wal_file = self.folder / "album.sqlite3-wal"
            shm_file = self.folder / "album.sqlite3-shm"
            self.assertTrue(wal_file.is_file())
            self.assertGreater(wal_file.stat().st_size, 0)
            saved_main = db_file.read_bytes()
            saved_wal = wal_file.read_bytes()
            saved_shm = shm_file.read_bytes() if shm_file.is_file() else b"shm"
        finally:
            holder.close()
        # Restore the uncheckpointed main + -wal + -shm snapshot (as left by a crashed/killed process) with all handles closed.
        db_file.write_bytes(saved_main)
        wal_file.write_bytes(saved_wal)
        shm_file.write_bytes(saved_shm)
        with closing(sqlite3.connect(db_file.as_uri() + "?mode=ro&immutable=1", uri=True)) as imm:
            raw_imm = imm.execute("SELECT value FROM settings WHERE key='backup.last'").fetchone()[0]
            self.assertEqual(json.loads(raw_imm)["drillProof"], "0" * 64)
        items, _ = inventory(service, drive)
        self.assertIn(wal_file, items)
        self.assertIn(shm_file, items)
        with patch("builtins.input", return_value="ERASE"):
            self.assertTrue(erase(service, drive))
        self.assertFalse(target.exists())
        self.assertEqual(list(self.folder.iterdir()), [])

    def release(self, name):
        target = self.root / "releases" / name
        album = target / "album"
        album.mkdir(parents=True)
        for part in ("dist", "locales"):
            shutil.copytree(ROOT / "album" / part, album / part)
        for part in ("", "hosting"):
            (album / part).mkdir(exist_ok=True)
            for path in (ROOT / "album" / part).glob("*.py"):
                shutil.copyfile(path, album / part / path.name)
        (album / "config").mkdir()
        example = ROOT / "album/config/family.example.json"
        shutil.copyfile(example, album / "config" / example.name)
        scripts = target / "scripts/home_service"
        scripts.mkdir(parents=True)
        for name in ("runner.py", "host.py"):
            shutil.copyfile(ROOT / "scripts/home_service" / name, scripts / name)
        write(target / "python.json", sys.executable)
        return target

    def prepare(self, root, https):
        release = self.release("first")
        # Use the same fictional account, two uploads and one hide as the upgrade drill.
        shutil.copyfile(ROOT / "scripts/rehearse-update.py", release / "scripts/seed.py")
        with (release / "album/home_album.py").open("a", encoding="utf-8") as file:
            file.write("""
original = build
def build(*args, **kwargs):
    import runpy
    kwargs['document_check'] = lambda p: {'suspected':False, 'reason':''}
    server, facts = original(*args, **kwargs)
    if not facts['admins']:
        runpy.run_path(str(ROOT.parent / 'scripts/seed.py'))['seed'](server)
        facts['admins'] = ['Tester']
        from pathlib import Path
        destination = Path(server.store.db).parent.parent / 'storage'
        if destination.is_dir():
            server.backup.set_folder(str(destination))
            if not server.backup.run()['ok']:
                raise RuntimeError("Backup failed")
    return server, facts
""")
        return release

    def prepare_empty(self, root, https):
        release = self.release("first")
        with (release / "album/home_album.py").open("a", encoding="utf-8") as file:
            file.write("""
original = build
def build(*args, **kwargs):
    from hosting import shared_edits
    kwargs['document_check'] = lambda p: {'suspected': False, 'reason': ''}
    server, facts = original(*args, **kwargs)
    if not facts['admins']:
        stamp = shared_edits.now()
        with server.store.connect() as con:
            con.execute('INSERT INTO admins VALUES(?,?,?,?,?)',
                        ('tester', 'Tester', shared_edits.hash_password('fictional-test-only'), stamp, stamp))
        facts['admins'] = ['Tester']
    return server, facts
""")
        return release

    def start(self, root, python, boot):
        proc = subprocess.Popen([sys.executable, "-I", "-B", str(root / "host.py")])
        def stop():
            if proc.poll() is None:
                write(root / "job.json", {"mode": "exit"})
                try:
                    proc.wait(timeout=15)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait()
                    self.fail("Supervisor failed to exit")
        self.addCleanup(stop)

    @unittest.skipIf(sys.version_info < (3, 12), "Standalone service requires 3.12")
    @unittest.skipUnless((ROOT / "album/home_tls.py").is_file() and shutil.which("openssl"),
                         "Requires the optional built-in HTTPS module and OpenSSL")
    def test_verified_https_rollback(self):
        self.config["https"] = True
        self.exercise()

    @unittest.skipIf(sys.version_info < (3, 12), "Standalone service requires 3.12")
    def test_healthy_update_then_failed_upgrade(self):
        self.exercise()

    def test_failed_background_work_is_separate_from_readiness(self):
        import os
        self.root = self.base / ".ourdays-service"
        manager.install(self.root, self.config, FAMILY, False, self.prepare, self.start)
        def run(*args):
            return subprocess.run([sys.executable, "-B", str(ROOT / "scripts" / args[0]), *args[1:]],
                                  env=dict(os.environ, HOME=str(self.base), USERPROFILE=str(self.base),
                                           PYTHONIOENCODING="ascii"), capture_output=True, timeout=40)
        commands = [("album-service.py", "status"), ("check-install.py", f"http://127.0.0.1:{self.port}")]
        with closing(sqlite3.connect(self.folder / "album.sqlite3")) as db, db:
            db.execute("""INSERT INTO processing_job(kind,module,retry,version,digest,state,total,attempts)
                          VALUES('covers','covers','fictional-retry','1','private-digest','failed',1,3)""")
        self.assertEqual(manager.probe(self.config, "first"), (1, 1))
        for command in commands:
            result = run(*command)
            self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
            self.assertIn(b"Retry failed jobs", result.stdout + result.stderr)
            self.assertNotIn(b"private-digest", result.stdout + result.stderr)
        with closing(sqlite3.connect(self.folder / "album.sqlite3")) as db, db:
            db.execute("DELETE FROM processing_job WHERE retry='fictional-retry'")
        for command in commands:
            result = run(*command)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_existing_loopback_migrates_with_rollback(self):
        manager.install(self.root, self.config, FAMILY, False, self.prepare, self.start)
        service = manager.Manager(self.root)
        prior_job = read(self.root / "registration.json")
        proxy = "https://photos.example.org"
        def forwarded():
            with closing(http.client.HTTPConnection("127.0.0.1", self.port, timeout=8)) as conn:
                conn.request("GET", "/api/import/info", headers={"Host": "photos.example.org",
                             "X-Forwarded-Proto": "https", "X-Forwarded-For": "10.1.1.2"})
                with conn.getresponse() as result:
                    return result.status, result.read()
        status, body = forwarded()
        self.assertEqual(status, 403)
        self.assertIn(b"--proxy-url", body)
        bad = self.release("broken") / "album/home_album.py"
        with bad.open("a", encoding="utf-8") as file:
            file.write("\nraise RuntimeError('simulated activation failure')\n")
        with self.assertRaisesRegex(RuntimeError, "Previous album restored"):
            service.update("broken", proxy_url=proxy)
        self.assertEqual(read(self.root / "config.json"), self.config)
        self.assertEqual(manager.probe(self.config, "first"), (1, 1))
        self.release("second")
        service.update("second", proxy_url=proxy)
        self.assertEqual(forwarded()[0], 200)
        self.assertEqual(read(self.folder / "family.json")["server"]["url"], proxy)
        self.assertEqual(read(self.root / "registration.json"), prior_job)
        self.assertEqual(manager.probe(manager.Manager(self.root).config, "second"), (1, 1))

    def test_proxy_health_restart_and_rollback(self):
        self.config["proxy_url"] = "https://pictures.example.org:9443"
        self.exercise()
        self.assertEqual(read(self.folder / "family.json")["server"]["url"], self.config["proxy_url"])

    @unittest.skipUnless(shutil.which("openssl"), "Needs a test certificate")
    def test_own_certificate_without_external_dns_or_key_copy(self):
        sys.path.insert(0, str(ROOT / "album"))
        self.addCleanup(sys.path.pop, 0)
        import home_tls
        certs = self.base / "separate"
        certs.mkdir(mode=0o700)
        name = "photos.example.org"
        home_tls.generate(certs, name)
        cert, key = certs / "server.crt", certs / "server.key"
        home_tls.own_context(cert, key, name, self.folder)
        for wrong in [(cert, key, "other.example.org"), (cert, cert, name), (cert, certs / "missing", name)]:
            with self.assertRaises(ValueError):
                home_tls.own_context(*wrong, self.folder)
        with self.assertRaises(ValueError):
            home_tls.own_context(cert, key, name, self.base)
        self.config.update(address=f"https://{name}:{self.port}", https=True,
                           cert_file=str(cert), key_file=str(key))
        manager.install(self.root, self.config, FAMILY, False, self.prepare, self.start)
        service = manager.Manager(self.root)
        self.assertEqual(manager.probe(self.config, "first"), (1, 1))
        service.stop()
        home_tls.generate(certs, name)
        service.start()
        self.assertEqual(manager.probe(self.config, "first"), (1, 1))
        self.assertFalse((self.folder / "https").exists())
        self.assertFalse(list(self.folder.rglob("*.key")))

    @unittest.skipIf(sys.platform == "win32", "Windows has a rule of its own for a port in use")
    def test_a_port_that_was_just_left_is_free_and_a_used_one_is_not(self):
        import runpy
        check = runpy.run_path(str(ROOT / "scripts/album-service.py"))["check_port"]
        for owner in ("127.0.0.1", "0.0.0.0"):
            with self.subTest(owner=owner), socket.socket() as server:
                server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                server.bind((owner, 0))
                server.listen()
                port = server.getsockname()[1]
                for host in ("127.0.0.1", "0.0.0.0"):
                    with self.assertRaises(OSError):
                        check(host, port)
                while server_side := self.waiting(server):
                    server_side.close()
                with socket.create_connection(("127.0.0.1", port)) as browser:
                    side, _ = server.accept()
                    side.close()                # the side that closes first keeps the port for a minute
                    browser.recv(1)
                server.close()
                for host in ("127.0.0.1", "0.0.0.0"):
                    check(host, port)

    @staticmethod
    def waiting(server):
        """A connection that the check of the port made, or None."""
        server.settimeout(.2)
        try:
            return server.accept()[0]
        except TimeoutError:
            return None
        finally:
            server.settimeout(None)

    def test_unusable_key_is_an_option_error_before_installation(self):
        import contextlib, runpy
        sys.path.insert(0, str(ROOT / "album"))
        self.addCleanup(sys.path.pop, 0)
        import home_album
        cli = runpy.run_path(str(ROOT / "scripts/album-service.py"))
        args = ["album-service.py", "install", "--https", "--lan", "--address",
                "https://pictures.example.org:8770", "--cert-file", str(self.base / "missing.pem"),
                "--key-file", str(self.base / "missing.key")]
        out = io.StringIO()
        with patch.object(home_album, "network_address", return_value="10.0.0.8"), \
                patch.object(sys, "argv", args), patch("os.umask"), contextlib.redirect_stderr(out), \
                patch.object(manager.preflight, "readers_fit"):
            with self.assertRaises(SystemExit):
                cli["main"]()
        self.assertIn("PEM files", out.getvalue())

    def test_https_443_explains_both_choices_before_installation(self):
        result = subprocess.run([sys.executable, ROOT / "scripts/album-service.py", "install", "--manual-readers",
                                 "--lan", "--https", "--address", "https://photos.example.org"],
                                capture_output=True, timeout=15)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn(b"--proxy-url", result.stderr)
        self.assertIn(b":8770", result.stderr)

    def exercise(self):
        manager.install(self.root, self.config, FAMILY, False, self.prepare, self.start)
        # Use the same startup budget as the installed service. The index
        # may be prepared for up to 180 seconds before HTTP is available.
        service = manager.Manager(self.root)
        self.assertEqual(service.active(), "first")
        self.assertEqual(manager.probe(self.config, "first"), (1, 1))
        originals = self.folder / "uploads/originals"
        def saved():
            return {p.name: p.read_bytes() for p in originals.rglob("*") if p.is_file()}
        before = saved()
        self.assertEqual(len(before), 2)
        service.stop()
        with self.assertRaises(RuntimeError):
            service.active()
        previous = read(self.root / "ready.json")
        service.start()
        self.assertNotEqual(read(self.root / "ready.json"), previous)
        self.assertEqual(service.active(), "first")
        with self.assertRaisesRegex(RuntimeError, "Unexpected service"):
            manager.probe(self.config, "wrong")
        service.request("test", "first")
        address = ("127.0.0.1", self.port)
        if self.config["https"]:
            ca = self.folder / "https/ca.crt"
            trusted = ssl.create_default_context(cafile=str(ca))
            conn = http.client.HTTPSConnection(*address, context=trusted, timeout=5)
        else:
            conn = http.client.HTTPConnection(*address, timeout=5)
        with closing(conn) as client:
            client.request("POST", "/api/admin/login", b"{}")
            with client.getresponse() as result:
                self.assertEqual(result.status, 503)
                self.assertEqual(result.getheader("Connection"), "close")
                self.assertEqual(result.getheader("Retry-After"), "10")
                self.assertEqual(json.loads(result.read()), {"error": "Album maintenance"})
        service.request("active", "first")
        self.release("second")
        service.update("second")
        self.assertEqual(service.active(), "second")
        marker = self.folder / "private.txt"
        marker.write_bytes(b"saved")
        bad = self.release("broken") / "album/home_album.py"
        with bad.open("a", encoding="utf-8") as file:
            file.write('''
def build(folder, *a, **k):
    (folder / "private.txt").write_bytes(b"changed")
    (folder / "album.sqlite3").write_bytes(b"simulated broken migration")
    raise RuntimeError("failed after a write")
''')
        with self.assertRaisesRegex(RuntimeError, "restored and checked"):
            service.update("broken")
        self.assertEqual(service.active(), "second")
        self.assertEqual(marker.read_bytes(), b"saved")
        manager.check_db(self.folder)
        self.assertEqual(manager.probe(self.config, "second"), (1, 1))
        self.assertEqual(saved(), before)
        self.assertFalse(list(self.base.glob(".ourdays-recovery-*")))
        with patch.object(manager, "snapshot", side_effect=OSError("disk full")):
            with self.assertRaisesRegex(OSError, "disk full"):
                service.update("broken")
        self.assertEqual(service.active(), "second")
        self.assertEqual(marker.read_bytes(), b"saved")


if __name__ == "__main__":
    import skips
    unittest.main(testRunner=skips.Strict)
