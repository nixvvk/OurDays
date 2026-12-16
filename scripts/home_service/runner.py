"""Run a staged build with the same home-network and TLS rules as home_album."""
from pathlib import Path
import sys
import time

RELEASE = Path(__file__).resolve().parents[2]
ROOT = RELEASE.parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))
from host import read, write
sys.path.insert(0, str(RELEASE / "album"))
import home_album
import readers


def load(name):
    return read(ROOT / name)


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


def run():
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
    server, facts = home_album.build(folder, ROOT / "initial.json" if setup else family, **config)
    try:
        if setup:
            if supplied:
                import json
                import re
                from hosting.shared_edits import now, person_key
                (name, stored), backup = json.load(sys.stdin.buffer)
                if facts["admins"] or not re.fullmatch(r"pbkdf2_sha256\$\d+\$[0-9a-f]{32}\$[0-9a-f]{64}", stored):
                    raise SystemExit("Cannot create initial administrator")
                with server.store.connect() as db:
                    moment = now()
                    db.execute("INSERT INTO admins VALUES(?,?,?,?,?)", (person_key(name),name,stored,moment,moment))
                if backup is not None:
                    destination, device, inode = backup
                    identity = Path(destination).stat()
                    if (device,inode) != (identity.st_dev,identity.st_ino):
                        raise SystemExit("The backup disk changed during setup. Reconnect it and check Backup.")
                    # Use exactly the ownership marker and disk checks used by Admin.
                    server.backup.set_folder(destination)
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
        current = lambda: load("job.json")
        base = server.RequestHandlerClass
        paths = {"/", "/api/health", "/api/admin/session", "/api/library", "/tv.html"}

        class Checked(base):
            def allowed(self):
                job = current()
                if job.get("release") == RELEASE.name:
                    if job["mode"] == "active" or (
                            job["mode"] == "test" and self.client_address[0] == "127.0.0.1"
                            and self.command == "GET" and self.path in paths):
                        return super().allowed()
                # Headers and body can arrive in separate TLS records. Linux
                # may reset the connection on close with unread request data.
                self.reply(503, {"error": "Album maintenance"}, [("Connection", "close")])
                discard_small_post(self)
                return False

            def end_headers(self):
                if self.client_address[0] == "127.0.0.1":
                    self.send_header("X-OurDays-Release", RELEASE.name)
                super().end_headers()

        server.RequestHandlerClass = Checked
        server.daemon_threads = False  # let in-flight requests finish before a snapshot
        server.timeout = .25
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
