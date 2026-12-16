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

    def test_unattended_install_preflight_fails_before_downloads(self):
        with patch.object(sys, "path", [str(ROOT / "album"), *sys.path]), \
                patch.object(native, "preflight") as preflight:
            prepare = Mock(side_effect=AssertionError("downloaded"))
            preflight.side_effect = RuntimeError("Enable lingering")
            with self.assertRaisesRegex(RuntimeError, "lingering"):
                manager.install(self.root,self.config,FAMILY,True,prepare,administrator=("Tester",True))
            preflight.side_effect = None
            with patch.object(sys, "stdin", io.StringIO("short\n")), self.assertRaisesRegex(ValueError,"password"):
                manager.install(self.root,self.config,FAMILY,False,prepare,administrator=("Tester",True))
            with patch.object(sys, "stdin", io.StringIO("")), self.assertRaisesRegex(ValueError,"administrator"):
                manager.initial_admin("Tester", True)
            self.assertFalse(self.root.exists())
            prepare.assert_not_called()
        with patch.object(shutil,"disk_usage",return_value=Mock(free=150 * 1024**2)):
            with self.assertRaisesRegex(RuntimeError,"200 MiB"):
                manager.capacity((self.root,100),(self.folder,100))

    def test_first_admin_pipe_named_service_and_per_album_cookie(self):
        import secrets
        secret = secrets.token_hex(18)
        drive = self.base / "storage"
        drive.mkdir()
        def prepare(root, https):
            target = self.release("first")
            with (target / "album/home_album.py").open("a", encoding="utf-8") as file:
                file.write("""
original_build = build
def build(*args, **kwargs):
    kwargs['document_check'] = lambda p: {'suspected':False, 'reason':''}
    return original_build(*args, **kwargs)
""")
            return target
        def register(root, python, boot, **options):
            self.assertEqual(options,{"instance":"garden"})
            self.start(root,python,boot)
        original = subprocess.run
        with patch.object(sys, "path", [str(ROOT / "album"), *sys.path]), \
                patch.object(native, "preflight") as check, patch.object(sys, "stdin", io.StringIO(secret+"\n")), \
                patch.object(manager.subprocess,"run",wraps=original) as runs:
            manager.install(self.root,self.config,FAMILY,False,prepare,register,
                            administrator=("Tester",True),instance="garden",backup_folder=drive)
            check.assert_called_once_with(self.root,False,"garden")
            self.assertNotIn(secret,str(runs.call_args_list))
            from hosting.shared_edits import check_password
        with closing(sqlite3.connect(self.folder / "album.sqlite3")) as db:
            stored, = db.execute("SELECT hash FROM admins WHERE key='tester'").fetchone()
            self.assertTrue(check_password(secret,stored))
            self.assertEqual(json.loads(db.execute("SELECT value FROM settings WHERE key='backup.folder'").fetchone()[0]),str(drive))
            self.assertTrue((drive/"album-backup"/"ALBUM-BACKUP.json").is_file())
        self.assertEqual(read(self.root / "registration.json")["instance"],"garden")
        for path in self.root.glob("*.json"):
            self.assertNotIn(secret.encode(),path.read_bytes())
        connection = http.client.HTTPConnection("127.0.0.1",self.port,timeout=10)
        try:
            connection.request("POST","/api/admin/login",json.dumps(dict(name="Tester",password=secret)),
                {"Origin":f"http://127.0.0.1:{self.port}", "Content-Type":"application/json"})
            response = connection.getresponse()
            self.assertEqual(response.status,200,response.read())
            self.assertRegex(response.getheader("Set-Cookie"),r"^album_admin_[a-f0-9]{20}=")
        finally:
            connection.close()

    def test_os_instance_names_and_linger_checked_without_registration(self):
        for bad in ("../outside", "a b", "a/b", "-x", "A", "a"*25):
            with self.assertRaises(ValueError):
                native.instance_suffix(bad)
        self.assertEqual(native.instance_suffix("garden"),"-garden")
        label = plistlib.loads(native.plist(["python"], suffix="-garden"))["Label"]
        self.assertEqual(label,"dev.ourdays.album-garden")
        with patch.object(native.sys,"platform","win32"),patch.object(native.subprocess,"check_call") as run:
            native.preflight(self.root,False,"garden")
            env = run.call_args.kwargs["env"]
            self.assertEqual((env["OURDAYS_ACTION"],env["OURDAYS_SUFFIX"]),("check","-garden"))
        with patch.object(native.sys,"platform","linux"),patch.object(native.os,"getuid",return_value=1001,create=True), \
                patch.object(native.subprocess,"check_output",return_value=b"no") as state, \
                patch.object(native.subprocess,"check_call") as run,patch.object(native,"user_bus",return_value={"example":"ok"}):
            with self.assertRaisesRegex(RuntimeError,"lingering"):
                native.preflight(self.root, True, "garden")
            state.return_value=b"not-found\n"
            native.preflight(self.root, False, "garden")
            self.assertEqual(state.call_args.args[0][-1],"ourdays-garden.service")
            self.assertEqual(state.call_args.kwargs["env"],{"example":"ok"})
            run.assert_not_called()

    def test_backup_destination_preflight(self):
        drive = self.base / "drive"
        old = drive / "album-backup"
        old.mkdir(parents=True)
        (old/"previous").write_bytes(b"untouched")
        self.folder.mkdir()
        with patch.object(sys, "path", [str(ROOT / "album"), *sys.path]):
            for dest in (drive,self.folder,self.base/"disconnected"):
                with self.assertRaises((ValueError,FileNotFoundError)):
                    manager.backup_target(dest,self.root,self.folder)
        self.assertEqual((old/"previous").read_bytes(),b"untouched")

    def test_busy_port_rejected_before_credentials_or_download(self):
        import os
        with socket.socket() as sock:
            sock.bind(("127.0.0.1",self.port))
            sock.listen()
            env = dict(os.environ, HOME=str(self.base),USERPROFILE=str(self.base))
            result = subprocess.run([sys.executable,"-B",str(ROOT/"scripts/album-service.py"),
                "install","--instance","second","--port",str(self.port),"--family",str(FAMILY)],
                env=env,capture_output=True,stdin=subprocess.DEVNULL,timeout=20)
        self.assertNotEqual(result.returncode,0)
        self.assertIn(b"free --port",result.stderr)
        self.assertFalse((self.base/".ourdays-service-second").exists())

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
            with self.assertRaisesRegex(RuntimeError, "CPython 3.12"):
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

    def test_native_specifications(self):
        command = ["/opt/a path/python", "-I", "-B", "/x/$home%/host.py"]
        self.assertEqual(plistlib.loads(native.plist(command))["ProgramArguments"], command)
        self.assertEqual(plistlib.loads(native.plist(command, "tester"))["UserName"], "tester")
        self.assertIn('"/x/$$home%%/host.py"', native.unit(command))
        self.assertIn("\nIPAddressDeny=any\n", native.unit(command))
        self.assertIn("IPAddressAllow=localhost link-local 10.0.0.0/8 172.16.0.0/12 192.168.0.0/16 fc00::/7\n", native.unit(command))
        with self.assertRaises(ValueError):
            native.unit(["bad\npath"])
        with patch.object(native.sys, "platform", "win32"), patch.object(native.subprocess, "check_call") as run:
            native.register(self.root, sys.executable, True)
            self.assertEqual(run.call_args.kwargs["env"]["OURDAYS_BOOT"], "yes")
            self.assertIn("-RunLevel Limited", run.call_args.args[0][-1])
            self.assertNotIn("-Force", run.call_args.args[0][-1])

    def test_refuse_existing_and_unconfirmed_stop(self):
        self.folder.mkdir()
        with self.assertRaises(RuntimeError):
            manager.install(self.root, self.config, FAMILY, False)
        self.root.mkdir()
        write(self.root / "config.json", self.config)
        write(self.root / "stopped.json", "prior-nonce")
        with self.assertRaisesRegex(RuntimeError, "Stop unconfirmed"):
            manager.Manager(self.root, timeout=.1).pause()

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
                patch.object(sys, "argv", args), patch("os.umask"), contextlib.redirect_stderr(out):
            with self.assertRaises(SystemExit):
                cli["main"]()
        self.assertIn("PEM files", out.getvalue())

    def test_https_443_explains_both_choices_before_installation(self):
        result = subprocess.run([sys.executable, ROOT / "scripts/album-service.py", "install",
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
    unittest.main()
