"""What the automatic start checks before it downloads anything. Fake downloads, fake registration, a fictional family."""
from contextlib import closing
import hashlib
import http.client
import importlib.util
import io
import json
import os
from pathlib import Path
import secrets
import shutil
import socket
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from home_service import manager, native, preflight
from home_service.host import read, write

FAMILY = ROOT / "album/fixtures/lantern-bay-family.json"
SECRET = "made-up password 1"


def terminal(text):
    stream = io.StringIO(text)
    stream.isatty = lambda: True
    return stream


class Case(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        self.root, self.folder = self.base / ".ourdays-service", self.base / "OurDaysAlbum"
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            self.port = sock.getsockname()[1]
        self.config = dict(folder=str(self.folder), port=self.port, https=False, address=None, this_computer_only=True)
        self.download = Mock(side_effect=AssertionError("downloaded"))
        self.registered = Mock(side_effect=AssertionError("registered"))

    def install(self, administrator=("Mum", True), stdin=SECRET + "\n", family=FAMILY, boot=False, backup=None):
        with patch.object(sys, "stdin", io.StringIO(stdin) if isinstance(stdin, str) else stdin), \
                patch.object(sys, "stderr", io.StringIO()) as self.shown:
            manager.install(self.root, self.config, family, boot, self.download, self.registered,
                            administrator=administrator, backup_folder=backup)

    def nothing_happened(self):
        self.download.assert_not_called()
        self.registered.assert_not_called()
        self.assertFalse(self.root.exists() or self.folder.exists())

    def service_helper(self):
        """The fake release and the fake registration of the other service suite."""
        spec = importlib.util.spec_from_file_location("service_tests", ROOT / "scripts/test-album-service.py")
        helpers = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(helpers)
        helper = helpers.ServiceTests()
        helper.root, helper.base = self.root, self.base
        self.addCleanup(helper.doCleanups)
        return helper

    def command(self, *arguments):
        """Run scripts/album-service.py in this process with an empty home folder. Returns the fake `install`."""
        import runpy
        cli = ROOT / "scripts/album-service.py"
        with patch.object(manager, "install") as install, patch.object(Path, "home", return_value=self.base), \
                patch.object(sys, "argv", [str(cli), *map(str, arguments)]), patch("os.umask"), \
                patch("os.geteuid", return_value=1000, create=True), patch.object(sys, "path", sys.path.copy()), \
                patch.object(sys, "stderr", io.StringIO()) as self.shown, patch.object(sys, "stdout", io.StringIO()), \
                patch.object(manager, "Manager", side_effect=StopIteration):
            try:
                runpy.run_path(str(cli))["main"]()
            except StopIteration:
                pass
        return install


class SetupChecks(Case):
    def test_no_service_registration_stops_before_the_questions_and_the_download(self):
        with patch.object(native, "check", side_effect=RuntimeError("Enable lingering")), \
                patch.object(preflight, "administrator") as asked:
            with self.assertRaisesRegex(RuntimeError, "lingering"):
                self.install(boot=True)
            asked.assert_not_called()
        self.nothing_happened()

    def test_a_broken_family_file_stops_before_the_download(self):
        broken = self.base / "family.json"
        broken.write_text('{"members": 3}', encoding="utf-8")
        with patch.object(native, "check") as check, self.assertRaises(ValueError):
            self.install(family=broken)
        check.assert_not_called()
        self.nothing_happened()

    def test_a_wrong_backup_folder_stops_before_the_questions_and_the_download(self):
        disk, taken, inside = self.base / "disk", self.base / "taken", self.base / "outer/album-backup/album"
        disk.mkdir()
        (taken / "album-backup").mkdir(parents=True)
        (taken / "album-backup/photo").write_bytes(b"kept")
        inside.mkdir(parents=True)
        cases = [(self.base / "unplugged", "connect the disk"), (taken, "already holds"),
                 (ROOT / "album", "outside the album"), (preflight.ALBUM.parent, "outside the album")]
        link = self.base / "link"
        try:
            link.symlink_to(disk, target_is_directory=True)
            cases.append((link, "not a link"))
        except OSError:
            pass        # Windows accounts without that right
        with patch.object(native, "check") as check, patch.object(preflight, "administrator") as asked:
            for folder, message in cases:
                with self.subTest(folder=folder), self.assertRaisesRegex(ValueError, message):
                    self.install(backup=folder)
            with patch.object(preflight.tempfile, "NamedTemporaryFile", side_effect=PermissionError), \
                    self.assertRaisesRegex(ValueError, "cannot write"):
                self.install(backup=disk)
            check.assert_not_called()
            asked.assert_not_called()
        with self.assertRaisesRegex(ValueError, "outside the album"):
            preflight.backup_folder(self.base / "outer", inside)
        self.nothing_happened()
        self.assertEqual((taken / "album-backup/photo").read_bytes(), b"kept")
        self.assertEqual(list(disk.iterdir()), [])
        with patch.object(sys, "stderr", io.StringIO()) as shown:
            self.assertEqual(preflight.backup_folder(disk, self.folder)[0], str(disk))
        self.assertIn("own disk", shown.getvalue())

    def test_a_backup_disk_that_changed_meanwhile_does_not_stop_the_album(self):
        sys.path.insert(0, str(ROOT / "scripts/home_service"))
        self.addCleanup(sys.path.remove, str(ROOT / "scripts/home_service"))
        import runner
        disk, backup = self.base / "disk", Mock()
        disk.mkdir()
        with patch.object(sys, "stderr", io.StringIO()) as shown:
            place = preflight.backup_folder(disk)
            runner.first_backup(backup, place)
            backup.set_folder.assert_called_once_with(str(disk))
            self.assertEqual(shown.getvalue(), "")
            runner.first_backup(backup, [place[0], place[1], place[2] + 1])
            disk.rmdir()
            runner.first_backup(backup, place)
        self.assertEqual(backup.set_folder.call_count, 1)
        self.assertEqual(shown.getvalue().count("No backup folder was set"), 2)

    def test_wrong_administrator_input_stops_before_the_download(self):
        with patch.object(native, "check"):
            for who, typed, message in [
                    (("Mum", True), "short\n", "10 characters"), (("Mum", True), "", "was given"),
                    (("<b>", True), SECRET + "\n", "Administrator name"), ((None, True), SECRET + "\n", "--admin NAME"),
                    (("Mum", True), terminal(SECRET + "\n"), "--password-stdin"), (("Mum", True), None, "--admin NAME"),
                    ((None, False), f"Mum\n{SECRET}\nanother password\n", "differ"), ((None, False), "Mum\n", "was given")]:
                with self.subTest(who=who, message=message), self.assertRaisesRegex(ValueError, message) as stopped:
                    self.install(who, typed)
                self.assertNotIn(SECRET, str(stopped.exception) + self.shown.getvalue())
        self.nothing_happened()

    def test_a_person_at_the_terminal_gets_three_tries_and_a_hidden_password(self):
        with patch.object(sys, "stdin", terminal("_\nMum\nMum\n")), patch.object(sys, "stderr", io.StringIO()), \
                patch.object(sys, "stdout", io.StringIO()), \
                patch.object(preflight.getpass, "getpass", side_effect=[SECRET, "different", SECRET, SECRET]):
            self.assertEqual(preflight.administrator(), ("Mum", SECRET))
        def visible(prompt):
            preflight.warnings.warn("Can not control echo", preflight.getpass.GetPassWarning)
        with patch.object(sys, "stdin", terminal("Mum\n")), patch.object(sys, "stdout", io.StringIO()), \
                patch.object(preflight.getpass, "getpass", side_effect=visible):
            with self.assertRaisesRegex(ValueError, "Cannot hide"):
                preflight.administrator()

    def test_reservations_on_one_disk_are_added_up(self):
        with patch.object(shutil, "disk_usage", return_value=Mock(free=150 * 1024 ** 2)):
            preflight.capacity((self.root, 100))
            with self.assertRaisesRegex(RuntimeError, "200 MiB"):
                preflight.capacity((self.root, 100), (self.folder, 100))
            with patch.object(preflight, "readers_fit"), self.assertRaisesRegex(RuntimeError, "4096 MiB"):
                preflight.runtime(self.root, False)
        blocked = self.base / "file"
        blocked.write_text("x", encoding="utf-8")
        with self.assertRaisesRegex(RuntimeError, "writable"):
            preflight.capacity((blocked / "album", 1))

    def test_the_command_checks_the_computer_the_disk_and_the_port_first(self):
        arguments = ("install", "--family", FAMILY, "--port", self.port, "--admin", "Mum", "--password-stdin",
                     "--backup-folder", self.base)
        with patch.object(preflight, "readers_fit", side_effect=ValueError("no packages for this computer")):
            with self.assertRaisesRegex(ValueError, "no packages"):
                self.command(*arguments)
        with patch.object(preflight, "readers_fit"), patch.object(shutil, "disk_usage", return_value=Mock(free=2 ** 30)):
            with self.assertRaisesRegex(RuntimeError, "4224 MiB"):
                self.command(*arguments)
            install = self.command(*arguments, "--manual-readers")
        self.assertEqual(install.call_args.kwargs["administrator"], ("Mum", True))
        self.assertEqual(install.call_args.kwargs["backup_folder"], self.base)
        with socket.socket() as busy:
            busy.bind(("127.0.0.1", self.port))
            busy.listen()
            with patch.object(preflight, "readers_fit"), self.assertRaises(SystemExit):
                self.command(*arguments)
            self.assertIn("free --port", self.shown.getvalue())
        self.assertFalse(self.root.exists())

    def test_readers_only_downloads_without_a_service(self):
        cache = self.base / "readers"
        with patch.object(preflight, "readers_fit") as fits, patch.object(preflight, "capacity"), \
                patch.object(subprocess, "run") as run:
            install = self.command("readers-only", "--readers-folder", cache)
        fits.assert_called_once_with(False)
        self.assertEqual(run.call_args.args[0][-2:], ["--download-only", cache])
        self.assertEqual(run.call_count, 1)
        install.assert_not_called()
        self.assertFalse(self.root.exists())
        with patch.object(preflight, "readers_fit"), self.assertRaises(SystemExit):     # an installation from a folder nobody filled
            self.command("install", "--readers-folder", cache)
        self.assertIn("readers-only", self.shown.getvalue())

    def test_an_update_that_does_not_fit_keeps_the_running_release(self):
        candidate = self.root / "releases/new"
        (self.root / "releases/old").mkdir(parents=True)
        candidate.mkdir()
        self.folder.mkdir()
        service = Mock(root=self.root, config=self.config, folder=self.folder)
        service.active.return_value = "old"
        with patch.object(manager, "extract", return_value=candidate), patch.object(manager, "prepare_runtime") as prepare, \
                patch.object(manager.metadata, "compatible", return_value=None), \
                patch.object(preflight, "runtime", side_effect=RuntimeError("Free at least")):
            with self.assertRaisesRegex(RuntimeError, "Free at least"):
                manager.update_checkout(service)
        prepare.assert_not_called()
        service.update.assert_not_called()
        self.assertFalse(candidate.exists())

    def test_the_password_reaches_only_the_album_and_as_a_hash(self):
        """A failed download first, then the same command again: the second one makes the album and its administrator."""
        helper = self.service_helper()
        with patch.object(native, "check"):
            self.download.side_effect = OSError("network")
            with self.assertRaisesRegex(OSError, "network"):
                self.install()
            self.assertFalse(self.root.exists() or self.folder.exists())

            def staged(root, https):
                release = helper.release("first")
                with (release / "album/home_album.py").open("a", encoding="utf-8") as file:
                    file.write("\noriginal = build\ndef build(*args, **kwargs):\n"
                               "    kwargs['document_check'] = lambda p: {'suspected': False, 'reason': ''}\n"
                               "    return original(*args, **kwargs)\n")
                return release
            self.download.side_effect = staged
            self.registered.side_effect = helper.start
            disk = self.base / "disk"
            disk.mkdir()
            with patch.object(manager.subprocess, "run", wraps=subprocess.run) as runs:
                self.install(backup=disk)
            for call in runs.call_args_list:
                self.assertNotIn(SECRET, str(call.args) + str(call.kwargs.get("env")))
        for path in self.root.glob("*.json"):
            self.assertNotIn(SECRET.encode(), path.read_bytes())
        with closing(sqlite3.connect(self.folder / "album.sqlite3")) as db:
            (name, stored), = db.execute("SELECT name,hash FROM admins")
            self.assertEqual(name, "Mum")
            self.assertRegex(stored, r"^pbkdf2_sha256\$")
            self.assertEqual(db.execute("SELECT value FROM settings WHERE key='setup.finished'").fetchone(), ("true",))
            chosen, = db.execute("SELECT value FROM settings WHERE key='backup.folder'").fetchone()
            self.assertEqual(json.loads(chosen), str(disk))
        self.assertTrue((disk / "album-backup/ALBUM-BACKUP.json").is_file())
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=20)
        with closing(connection):
            connection.request("POST", "/api/admin/login", json.dumps({"name": "Mum", "password": SECRET}),
                               {"Content-Type": "application/json"})
            self.assertEqual(connection.getresponse().status, 200)
        with patch.object(native, "check"), self.assertRaisesRegex(RuntimeError, "already installed.*service.py update"):
            self.install()      # a repeated setup never touches the album that is there

    def test_a_folder_that_exists_says_how_to_go_on(self):
        self.folder.mkdir()
        with self.assertRaisesRegex(RuntimeError, "already exists.*--folder NEW-FOLDER"):
            self.install()
        kept = self.folder / "album.sqlite3"
        kept.write_bytes(b"an album from a manual start")
        with self.assertRaisesRegex(RuntimeError, "already an album.*--restore BACKUP --folder NEW-FOLDER"):
            self.install()
        self.assertEqual(kept.read_bytes(), b"an album from a manual start")
        self.assertFalse(self.root.exists())

    def test_the_checks_match_the_albums_own_rules(self):
        sys.path.insert(0, str(ROOT / "album"))
        self.addCleanup(sys.path.remove, str(ROOT / "album"))
        from hosting.accounts import Accounts
        for name in ("Mum", " Mum  Two ", "Бабуся", "O'Neil-1.", "", "_x", "<b>", "x" * 31, "a,b"):
            for password in (SECRET, "short", "x" * 1001):
                def answer(function):
                    try:
                        return function()
                    except ValueError:
                        return None
                with patch.object(sys, "stdin", io.StringIO(password + "\n")):
                    ours = answer(lambda: preflight.administrator(name or " ", True)[0])
                theirs = answer(lambda: Accounts.new_password(password) and Accounts.account_name(name))
                self.assertEqual(ours, theirs, (name, len(password)))

    def test_registration_is_checked_without_registering(self):
        with patch.object(native.sys, "platform", "win32"), patch.object(native.subprocess, "check_call") as run:
            native.check(self.root, True)
            self.assertEqual(run.call_args.kwargs["env"]["OURDAYS_ACTION"], "check")
        fake_pwd = Mock(getpwuid=Mock(return_value=Mock(pw_name="tester")))
        with patch.object(native.sys, "platform", "darwin"), patch.dict(sys.modules, {"pwd": fake_pwd}), \
                patch.object(native.os, "getuid", return_value=501, create=True), \
                patch.object(Path, "home", return_value=self.base), patch.object(native.subprocess, "check_call") as run:
            native.check(self.root, False)
            self.assertEqual(run.call_args.args[0], ["/bin/launchctl", "print", "gui/501"])
            self.assertFalse((self.base / "Library").exists())
            run.side_effect = subprocess.CalledProcessError(125, "launchctl")
            with self.assertRaisesRegex(RuntimeError, "not signed in"):
                native.check(self.root, False)
            run.side_effect = None
            agent = self.base / "Library/LaunchAgents" / (native.LABEL + ".plist")
            agent.parent.mkdir(parents=True)
            agent.write_bytes(b"another album")
            with self.assertRaisesRegex(RuntimeError, "already exists"):
                native.check(self.root, False)
        with patch.object(native.sys, "platform", "linux"), patch.object(Path, "home", return_value=self.base), \
                patch.object(native.os, "getuid", return_value=1001, create=True), \
                patch.object(native.subprocess, "check_call") as run, \
                patch.object(native.subprocess, "check_output", return_value=b"no") as state:
            with self.assertRaisesRegex(RuntimeError, "lingering"):
                native.check(self.root, True)
            with patch.object(Path, "is_socket", return_value=False), self.assertRaisesRegex(RuntimeError, "No service manager"):
                native.check(self.root, False)
            state.return_value = b"not-found\n"
            with patch.object(Path, "is_socket", return_value=True):
                native.check(self.root, False)
            self.assertIn("/run/user/1001/bus", state.call_args.kwargs["env"]["DBUS_SESSION_BUS_ADDRESS"].replace(os.sep, "/"))
            run.assert_not_called()
            self.assertFalse((self.base / ".config").exists())


class RestoreChecks(Case):
    """`install --restore`, with the made-up backup of album/test_restore_guide.py."""

    def setUp(self):
        super().setUp()
        self.addCleanup(setattr, sys, "path", sys.path.copy())
        sys.path.insert(0, str(ROOT / "album"))
        import test_restore_guide
        maker = test_restore_guide.RestoreGuideTests()
        maker.setUp()
        try:
            backup, self.counts, _ = maker.build_backup("made-up")
            self.backup = self.base / "disk/album-backup"
            shutil.copytree(backup, self.backup)
        finally:
            maker.tearDown()

    def put_back(self, found):
        with patch.object(native, "check"), patch.object(sys, "stdout", io.StringIO()) as self.said:
            manager.install(self.root, self.config, None, False, self.download, self.registered,
                            administrator=(None, False), restore=found)

    def look(self):
        with patch.object(sys, "stdout", io.StringIO()):
            return preflight.backup_to_restore(self.backup.parent, self.config)

    def change(self, **more):
        path = self.backup / "ALBUM-BACKUP.json"
        path.write_text(json.dumps(json.loads(path.read_text(encoding="utf-8")) | more), encoding="utf-8")

    def test_the_backup_comes_back_as_a_running_service_after_failed_tries(self):
        helper = self.service_helper()
        found = self.look()
        self.assertEqual(found["totals"], (2, 2))
        self.download.side_effect = OSError("network")
        with self.assertRaisesRegex(OSError, "network"):
            self.put_back(found)
        self.assertFalse(self.root.exists() or self.folder.exists())

        self.download.side_effect = lambda root, https: helper.release("first")
        photo = next((self.backup / "uploads/originals").iterdir())
        whole = photo.read_bytes()
        photo.write_bytes(whole[:-1])       # damaged after the look at it
        with self.assertRaisesRegex(RuntimeError, "no service was registered"):
            self.put_back(found)
        self.registered.assert_not_called()
        self.assertFalse(self.root.exists() or self.folder.exists())
        photo.write_bytes(whole)

        # What a restore leaves that was cut off with the computer. It must not stop the next one.
        (self.folder / ".restoring").mkdir(parents=True)
        (self.folder / ".restoring/restore.lock").touch()
        self.registered.side_effect = helper.start
        with patch.object(preflight, "administrator") as asked:
            self.put_back(self.look())
        asked.assert_not_called()
        self.assertEqual(read(self.root / "job.json")["mode"], "active")
        self.assertEqual(manager.probe(self.config, "first"), (2, 2))
        family = json.loads((self.folder / "family.json").read_text(encoding="utf-8"))
        saved = json.loads((self.backup / "private/family.json").read_text(encoding="utf-8"))
        self.assertEqual(family["members"], saved["members"])
        self.assertEqual(family["server"]["url"], f"http://127.0.0.1:{self.port}")
        with closing(sqlite3.connect(self.folder / "album.sqlite3")) as db:
            self.assertEqual(db.execute("SELECT name FROM admins").fetchall(), [("parent",)])
            self.assertIsNone(db.execute("SELECT value FROM settings WHERE key='backup.folder' AND value!='null'").fetchone())
        with self.assertRaisesRegex(ValueError, "is not empty"):
            self.look()     # never over an album that is there

    def test_an_album_that_does_not_start_is_never_replaced_by_an_empty_one(self):
        helper = self.service_helper()
        self.download.side_effect = lambda root, https: helper.release("first")
        self.registered.side_effect = RuntimeError("refused by the system")
        with patch.object(manager.recovery, "say") as said, self.assertRaisesRegex(RuntimeError, "refused by the system"):
            self.put_back(self.look())
        self.assertIn("is restored in", said.call_args.args[0])
        self.assertEqual(read(self.root / "job.json")["mode"], "pause")
        with closing(sqlite3.connect(self.folder / "album.sqlite3")) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM admins").fetchone(), (1,))

    def test_ctrl_c_waits_until_the_album_folder_is_empty_again(self):
        self.download.side_effect = lambda root, https: self.service_helper().release("first")
        child = Mock()
        child.wait.side_effect = [KeyboardInterrupt, 130]
        with patch.object(manager.subprocess, "Popen", return_value=child), self.assertRaises(KeyboardInterrupt):
            self.put_back(self.look())
        self.assertEqual(child.wait.call_count, 2)
        child.kill.assert_not_called()
        self.registered.assert_not_called()
        self.assertFalse(self.root.exists())

    def test_an_unfinished_installation_is_named(self):
        found = self.look()
        self.root.mkdir()
        with self.assertRaisesRegex(RuntimeError, "did not finish"):
            self.put_back(found)
        self.download.assert_not_called()

    def test_the_command_checks_the_backup_before_anything_is_downloaded(self):
        arguments = ("install", "--port", self.port, "--restore", self.backup.parent)
        with patch.object(preflight, "readers_fit"):
            install = self.command(*arguments)
            self.assertIsNone(install.call_args.args[2], "the settings of the backup, not a file of this computer")
            self.assertEqual(install.call_args.kwargs["restore"]["folder"], str(self.backup))
            with patch.object(preflight, "backup_to_restore", return_value={"mib": 10_000}), \
                    patch.object(shutil, "disk_usage", return_value=Mock(free=2 ** 33)), \
                    self.assertRaisesRegex(RuntimeError, "14224 MiB"):
                self.command(*arguments)
            for wrong in (("--admin", "Mum"), ("--family", FAMILY), ("--backup-folder", self.base)):
                with self.subTest(wrong), self.assertRaises(SystemExit):
                    self.command(*arguments, *wrong)
                self.assertIn("from the backup", self.shown.getvalue())
            with self.assertRaisesRegex(ValueError, "No backup folder was named"):
                self.command(*arguments[:-1], "")
        with patch.object(preflight, "readers_fit", side_effect=ValueError("no packages")), \
                patch.object(preflight, "backup_to_restore") as looked, self.assertRaisesRegex(ValueError, "no packages"):
            self.command(*arguments)
        looked.assert_not_called()

    def test_a_backup_that_cannot_come_back_is_refused_at_once(self):
        mark = json.loads((self.backup / "ALBUM-BACKUP.json").read_text(encoding="utf-8"))
        before = sorted(self.backup.rglob("*"))
        self.look()
        self.assertEqual(sorted(self.backup.rglob("*")), before, "SQLite left no file in the backup")
        self.change(files=mark["files"] + 1)
        with self.assertRaisesRegex(ValueError, "count or size"):
            self.look()
        self.change(**mark | {"counts": mark["counts"] | {"administrators": 0}})
        with self.assertRaisesRegex(ValueError, "no administrator"):
            self.look()
        self.change(**mark)
        database, family = self.backup / "database" / mark["database"], self.backup / "private/family.json"
        settings = json.loads(family.read_text(encoding="utf-8"))
        settings["server"]["url"] = "https://photos.example.org"
        family.write_text(json.dumps(settings), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "digest"):
            self.look()
        self.change(familySHA256=hashlib.sha256(family.read_bytes()).hexdigest())
        with self.assertRaisesRegex(ValueError, "HTTPS at https://photos.example.org"):
            self.look()
        self.config["proxy_url"] = "https://photos.example.org"
        self.look()
        with closing(sqlite3.connect(database)) as db:
            db.execute("PRAGMA user_version=999")
        self.change(databaseSHA256=hashlib.sha256(database.read_bytes()).hexdigest())
        with self.assertRaisesRegex(ValueError, "newer database version 999"):
            self.look()
        self.nothing_happened()


if __name__ == "__main__":
    import skips
    unittest.main(testRunner=skips.Strict)
