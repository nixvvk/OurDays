"""Run a staged build with the same home-network and TLS rules as home_album."""
from pathlib import Path
import sys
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
    setup = sys.argv[1:] == ["--setup"]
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
            if not facts["admins"]:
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
            def display(self):
                try:
                    return read(RELEASE / "display.json")
                except FileNotFoundError:
                    return None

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
