"""Run a staged build with the same home-network and TLS rules as home_album."""
from contextlib import closing
import json
import os
from pathlib import Path
import sys
import threading
import time
from urllib.parse import urlsplit

RELEASE = Path(__file__).resolve().parents[2]
ROOT = RELEASE.parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))
from host import read, write
sys.path.insert(0, str(RELEASE / "album"))
import home_album
import readers


def load(name):
    return read(ROOT / name)


def _stat_key(path):
    for attempt in range(25):
        try:
            info = path.stat()
            return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns
        except PermissionError:
            if os.name != "nt" or attempt == 24:
                raise
            time.sleep(.04)


class CachedJson:
    """Stat-keyed JSON cache so HTTP requests only re-parse control files when changed."""
    def __init__(self, path, *, missing_none=False):
        self.path = path
        self.missing_none = missing_none
        self.lock = threading.Lock()
        self.loaded = False
        self.key = None
        self.value = None

    def __call__(self):
        with self.lock:
            try:
                before = _stat_key(self.path)
            except FileNotFoundError:
                if not self.missing_none:
                    raise
                self.key = None
                self.value = None
                self.loaded = True
                return None
            if self.loaded and before == self.key:
                return self.value
            try:
                value = read(self.path)
                after = _stat_key(self.path)
            except FileNotFoundError:
                if not self.missing_none:
                    raise
                self.key = None
                self.value = None
                self.loaded = True
                return None
            if before == after:
                self.key = before
                self.value = value
                self.loaded = True
            return value


def discard_small_post(handler):
    """Finish a rejected, fixed-size form without waiting on a large upload."""
    length = handler.headers.get("Content-Length", "")
    if (handler.command != "POST" or "Transfer-Encoding" in handler.headers
            or len(length) > 5 or not length.isascii() or not length.isdigit()):
        return
    remaining = int(length)
    if remaining > 65536:
        return
    deadline = time.monotonic() + 1
    try:
        while remaining:
            timeout = deadline - time.monotonic()
            if timeout <= 0:
                return
            handler.connection.settimeout(timeout)
            chunk = handler.rfile.read1(remaining)
            if not chunk:
                return
            remaining -= len(chunk)
    except OSError:
        # A client can stop sending as soon as it sees the rejection.
        return


def first_backup(backup, place):
    """The album is complete without a backup folder, so a disk that has gone since the check does not stop it."""
    folder, *before = place
    try:
        info = Path(folder).stat()
        if [info.st_dev, info.st_ino] != before:
            raise ValueError("The backup disk changed during the installation")
        backup.set_folder(folder)
    except (OSError, ValueError) as error:
        print(f"No backup folder was set: {error}. Choose it in Admin, Backup. "
              "/ Теку для копій не вибрано. Виберіть її в адмінці, «Резервна копія».", file=sys.stderr)


def first_administrator(admin, name, password):
    """The installer asked for the name and the password before the downloads and hands them over on a pipe."""
    from hosting.shared_edits import now
    if admin.accounts.all():
        raise SystemExit("Cannot create the first administrator. See the service recovery guide.")
    with closing(admin.store.connect()) as db, db:
        admin.accounts.insert_account(db, admin.accounts.account_name(name), admin.accounts.new_password(password), now())


def run():
    if sys.argv[1:2] == ["--restore"]:      # before anything is registered: fill the new album from a backup, or leave it empty
        import restore
        raise SystemExit(restore.main(sys.argv[2], load("config.json")["folder"]))
    readers.activate()
    config = load("config.json")
    folder = Path(config.pop("folder"))
    supplied = sys.argv[1:] == ["--setup", "--initial-admin"]
    setup = supplied or sys.argv[1:] == ["--setup"]
    if not setup and not (folder / "album.sqlite3").is_file():
        raise SystemExit("Album data unavailable")
    if not config["https"]:
        config.pop("https")  # also accepts releases before built-in HTTPS
    if setup:
        config["this_computer_only"] = True
    family = folder / "family.json"
    if setup:
        # The installer leaves a copy of the family's file here. Without one a new album starts with built-in settings.
        family = ROOT / "initial.json" if (ROOT / "initial.json").is_file() else None
    server, facts = home_album.build(folder, family, **config)
    try:
        if setup:
            if supplied:
                given = json.load(sys.stdin.buffer)
                first_administrator(server.admin, *given["administrator"])
                if given["backup"]:
                    first_backup(server.backup, given["backup"])
            elif not facts["admins"]:
                name = input("Choose an administrator name: ").strip()
                if not name or not home_album.add_admin(folder / "album.sqlite3", name):
                    raise SystemExit("No administrator created. See the service recovery guide.")
            if config.get("cert_file"):
                print("Certificate expires:", facts["tls"]["expires"])
            elif facts.get("tls"):
                print("Check this public certificate before trusting it:", facts["tls"])
            return
        if not facts["admins"] or (not config["this_computer_only"] and not facts["homeNetwork"]):
            raise SystemExit("Administrator or home network unavailable")
        current = CachedJson(ROOT / "job.json")
        shown = CachedJson(RELEASE / "display.json", missing_none=True)
        base = server.RequestHandlerClass
        paths = {"/", "/api/health", "/api/admin/session", "/api/library", "/tv.html"}

        class Checked(base):
            def display(self):
                return shown()

            def reply(self, status, data, headers=()):
                if status == 200 and urlsplit(self.path).path == "/api/health":
                    info = self.display()
                    if info:
                        data = dict(data, version=info["version"])
                return super().reply(status, data, headers)

            def do_GET(self):
                if urlsplit(self.path).path == "/known-limits.txt" and (info := self.display()):
                    if not self.allowed():
                        return
                    body = info["notes"].encode("utf-8")
                    self.send_response(200)
                    self.send_header("Content-Type", "text/plain; charset=utf-8")
                    self.send_header("Content-Length", str(len(body)))
                    self.send_header("Cache-Control", "no-store")
                    self.send_header("X-Content-Type-Options", "nosniff")
                    self.end_headers()
                    self.wfile.write(body)
                    return
                super().do_GET()

            def allowed(self):
                job = current()
                if job.get("release") == RELEASE.name:
                    if job["mode"] == "active" or (
                            job["mode"] == "test" and self.client_address[0] == "127.0.0.1"
                            and self.command == "GET" and self.path in paths):
                        return super().allowed()
                # Headers and body can arrive in separate TLS records. Linux
                # may reset the connection on close with unread request data.
                self.reply(503, {"error": "Album maintenance"}, [("Connection", "close"), ("Retry-After", "10")])
                discard_small_post(self)
                return False

            def end_headers(self):
                if self.client_address[0] == "127.0.0.1":
                    self.send_header("X-OurDays-Release", RELEASE.name)
                super().end_headers()

        server.RequestHandlerClass = Checked
        server.daemon_threads = False  # let in-flight requests finish before a snapshot
        server.timeout = .25
        server.apps.start()     # only now: its requests go through Checked too
        watching = False
        ready = None
        while (job := current()).get("release") == RELEASE.name:
            if job["mode"] == "test" and job["nonce"] != ready:
                ready = job["nonce"]
                write(ROOT / "ready.json", ready)
            if job["mode"] == "active" and not watching:
                server.backup.watch()
                watching = True
            server.handle_request()
    finally:
        server.server_close()
        server.uploads.close()
        server.backup.stop.set()
        if server.backup.thread:
            server.backup.thread.join()
        while server.backup.lock.locked():
            time.sleep(.2)


if __name__ == "__main__":
    run()
