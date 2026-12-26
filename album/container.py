"""The start of the album inside its Docker image. The image runs this file; on a computer without Docker use home_album.py.

    python container.py [options of home_album.py]    fetch the readers when they are missing, then start the album
    python container.py --health                      exit code 0 when the album answers (the image's health check)
    python container.py demo                          a made-up family to look at, gone when the container stops

The image holds no recognition models. The first start downloads them into the `readers` volume with the checksums of
setup_readers.py, and a page says that the album is still preparing. The album itself starts only when they work, so no
photo arrives before the privacy check can look at it.

The demo needs no volumes and downloads nothing. It makes a new album of drawn pictures in a temporary folder, the way
local_album.py does on a computer, and has no way to name another folder: it cannot open the album of a family.

compose.yaml passes these settings on, from the file `.env` beside it:
    OURDAYS_HOME_ADDRESS    this computer's address at home, such as 192.168.1.20 (empty: this computer only)
    OURDAYS_PORT            the port, the same inside and outside (empty: 8770)
    OURDAYS_APPS_PORT       the encrypted port for the import apps, the same inside and outside. Without it the album says
                            that compose.yaml does not publish one
    OURDAYS_HTTPS           1 for HTTPS with the album's own certificate, which is kept in the `album` volume
"""
import argparse
import http.client
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import ipaddress
import json
import os
from pathlib import Path
import re
import shutil
import signal
import ssl
import subprocess
import sys
import threading
from urllib.parse import urlsplit

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.append(str(HERE.parent / "scripts"))      # in the image it holds tell_us.py and a list of packages
import home_album
import local_album
import readers
import setup_readers
import tell_us

ALBUM = Path("/data/album")
READERS = Path("/data/readers")
MARKER = "ourdays-readers.json"     # the image links the album's own marker to this file
WAITS = 60, 120, 300, 600           # seconds before the next try; the last one repeats

PAGE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="refresh" content="20"><title>Our Days</title>
<style>body{font:18px/1.5 system-ui,sans-serif;max-width:34em;margin:12vh auto;padding:0 1.2em;color:#222;background:#faf8f5}
@media(prefers-color-scheme:dark){body{color:#eee;background:#1c1b1a}}</style></head>
<body><h1>Our Days</h1>%s</body></html>
"""
PREPARING = ("""<p>The album is still preparing. It downloads its photo readers, about 660 MB and some packages.
This happens at the first start and after some updates, and can take a while. This page opens the album when it is ready.</p>
<p lang="uk">Альбом ще готується. Він завантажує зчитувачі фото: близько 660 МБ і кілька пакетів.
Так буває під час першого запуску та після деяких оновлень і може тривати довго. Коли все буде готово, ця сторінка відкриє альбом.</p>""")
WAITING = ("""<p>The album could not finish preparing. It tries again by itself in a few minutes.
Check the internet connection and the free space on this computer. The container's log says more.</p>
<p lang="uk">Альбом не зміг завершити підготовку. За кілька хвилин він спробує ще раз.
Перевірте з'єднання з інтернетом і вільне місце на цьому комп'ютері. Подробиці є в журналі контейнера.</p>""")


class Page(BaseHTTPRequestHandler):
    """Answers everything with one page and code 503, so that no app takes it for the album."""
    timeout = 30

    def do_GET(self):
        body = (PAGE % self.server.text).encode("utf-8")
        self.send_response(503)
        for name, value in (("Content-Type", "text/html; charset=utf-8"), ("Content-Length", str(len(body))),
                            ("Cache-Control", "no-store"), ("Retry-After", "20"), ("Connection", "close")):
            self.send_header(name, value)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    do_HEAD = do_POST = do_PUT = do_DELETE = do_GET

    def log_message(self, *_):
        pass


def page(port):
    server = ThreadingHTTPServer(("0.0.0.0", port), Page)
    server.daemon_threads = True
    server.text = PREPARING
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


def installed(folder):
    """The readers of an earlier start, or None when there are none, they belong to another version, or they fail."""
    try:
        root = Path(json.loads((folder / MARKER).read_bytes())["directory"])
        key = setup_readers.installation_key(digest for _, _, _, digest, _ in setup_readers.sources())
        if root.parent != folder or root.is_symlink() or not root.name.startswith(key + "-") or not (root / ".complete").is_file():
            return None
    except (OSError, ValueError, TypeError, KeyError):
        return None
    return root if readers.probe(root, "privacy") and readers.probe(root, "faces") else None


def clear(folder, keep=None):
    """Remove what a stopped download left behind and, once new readers work, the ones of earlier versions.
    Only this volume, which can always be filled again. Verified downloads stay for the next try."""
    for left in (folder / "downloads").glob("tmp*"):
        if left.is_file() and not left.is_symlink():
            left.unlink(missing_ok=True)
    shutil.rmtree(folder / "tmp", ignore_errors=True)
    (folder / "tmp").mkdir(mode=0o700, exist_ok=True)
    for old in folder.iterdir() if keep else ():
        if old != keep and old.is_dir() and not old.is_symlink() and re.fullmatch(r"[0-9a-f]{16}-.+", old.name):
            shutil.rmtree(old, ignore_errors=True)


def fetch(folder):
    """One try, in a process of its own: a stop of the container then ends it at any point."""
    child = subprocess.Popen([sys.executable, "-B", str(HERE / "container.py"), "--fetch"])
    try:
        return child.wait() == 0
    finally:
        if child.poll() is None:
            child.terminate()
            child.wait()


def prepare(folder, port, *, pause=None):
    """Return when the readers work. Without them the album does not start."""
    pause = pause or threading.Event().wait
    clear(folder)
    root = installed(folder)
    if root:
        clear(folder, root)
        return
    server = page(port) if port else None
    try:
        tries = 0
        while not (fetch(folder) and (root := installed(folder))):
            wait = WAITS[min(tries, len(WAITS) - 1)]
            tries += 1
            readers.say(f"The readers are not ready. Next try in {wait // 60} min.",
                        f"Зчитувачі не готові. Наступна спроба за {wait // 60} хв.")
            if server:
                server.text = WAITING
            pause(wait)
            if server:
                server.text = PREPARING
            clear(folder)
        clear(folder, root)
    finally:
        if server:
            server.shutdown()
            server.server_close()


def own_network():
    """True when this container uses the network of a Linux computer itself. A container behind published ports has only
    a virtual card, and Docker Desktop runs containers in a computer of its own, which sees no real addresses."""
    machine = os.uname().release.lower()
    return any(Path("/sys/class/net").glob("*/device")) and "linuxkit" not in machine and "microsoft" not in machine


def options(args, env):
    """The options of home_album.py: the ones given, after those that follow from the settings of compose.yaml."""
    kind = "host" if env.get("OURDAYS_NETWORK") == "host" else "published"
    if kind == "host" and not own_network():
        raise SystemExit("compose.linux.yaml is for Docker on a Linux computer. Here the album cannot see who calls it. Use "
                         "compose.yaml alone, with OURDAYS_HOME_ADDRESS. / compose.linux.yaml лише для Docker на комп'ютері "
                         "з Linux. Тут використовуйте тільки compose.yaml і OURDAYS_HOME_ADDRESS.")
    found = ["--container", kind]
    apps = env.get("OURDAYS_APPS_PORT") or ""
    if apps:
        if not apps.isascii() or not apps.isdigit() or not 1024 <= int(apps) <= 65535 or apps == (env.get("OURDAYS_PORT") or str(home_album.PORT)):
            raise SystemExit("OURDAYS_APPS_PORT: a number from 1024 to 65535, not the album's own port. "
                             "/ OURDAYS_APPS_PORT: число від 1024 до 65535, не порт самого альбому.")
        found += ["--apps-port", apps]
    if any(a.split("=")[0] in ("--address", "--proxy-url") for a in args):
        return [*found, *args]
    port, home = env.get("OURDAYS_PORT") or str(home_album.PORT), env.get("OURDAYS_HOME_ADDRESS") or ""
    if not port.isascii() or not port.isdigit() or not 1024 <= int(port) <= 65535:
        raise SystemExit("OURDAYS_PORT: a number from 1024 to 65535. / OURDAYS_PORT: число від 1024 до 65535.")
    if home:
        try:
            good = home_album.home_address(ipaddress.IPv4Address(home))
        except ValueError:
            good = False
        if not good:
            raise SystemExit("OURDAYS_HOME_ADDRESS: the address of this computer at home, such as 192.168.1.20. "
                             "/ OURDAYS_HOME_ADDRESS: адреса цього комп'ютера вдома, наприклад 192.168.1.20.")
    secure = (env.get("OURDAYS_HTTPS") or "0").lower()
    if secure not in ("0", "1"):
        raise SystemExit("OURDAYS_HTTPS: 1 or 0. / OURDAYS_HTTPS: 1 або 0.")
    if home or kind == "published":     # on the computer's own network the album finds the address itself
        found += ["--address", f"{'https' if secure == '1' else 'http'}://{home or 'localhost'}:{port}"]
    return [*found, "--port", port, *(["--https"] if secure == "1" else []), *args]


def welcome(facts, code, kind):
    """What the log says after a start: how to reach the album from outside the container."""
    address, run = facts["address"], "docker compose exec album python home_album.py add-admin NAME --folder /data/album"
    local = urlsplit(address).hostname in ("localhost", "127.0.0.1")
    lines = [f"\n{facts['album']} is running.",
             f"  Open it on {'this computer' if local else 'any device at home'}:  {address}/",
             f"  Admin page:  {address}/admin.html",
             f"  Add photos:  {address}/upload.html, or connect the Our Days app to {address}",
             f"  TV view:     {address}/tv.html"]
    if local:
        lines += ["  For the other devices at home, write OURDAYS_HOME_ADDRESS into the file .env (docs/reference/commands.md)."]
    if facts.get("tls"):
        lines += ["  Certificate for your devices: docker compose cp album:/data/album/https/ca.crt .",
                  f"    SHA-256 fingerprint {facts['tls'].get('fingerprint', '')}",
                  f"    Renew before {facts['tls']['expires']}. Share only ca.crt."]
    elif not local and address.startswith("http://"):
        lines += ["  HTTP is not encrypted. OURDAYS_HTTPS=1 in the file .env turns HTTPS on."]
    lines += [f"  Photos:      {facts['photos']} in {facts['events']} events; {facts['waiting']} waiting on the admin page"]
    if not facts.get("backupSet"):
        lines += ["  Backup:      write /data/backup as the backup folder on the admin page"]
    if facts["documentCheck"] == "off":
        lines += ["  Document check: limited, text recognition is unavailable. Some documents may be missed."]
    if code:
        lines += [f"\n  Setup code:  {code}",
                  "  Open the admin page and enter this code to become the first administrator. The code works once.",
                  f"  A restart makes a new one. Or: {run}\n"]
    elif not facts["admins"]:
        lines += [f"  The admin page is closed until you add an administrator: {run}"]
    if kind == "published" and not local:
        lines += ["In Docker the album cannot be sure that a caller is at home."]
    elif kind == "host":
        lines += ["Only devices on the home network are answered."]
    return "\n".join([*lines, "Never forward this port on your router. Stop with: docker compose down"])


def page_port(args):
    """The port the album will use, or None with HTTPS: a page without its certificate would only show a warning."""
    parser = argparse.ArgumentParser(add_help=False, allow_abbrev=False)
    parser.add_argument("--port", type=int)
    parser.add_argument("--address")
    parser.add_argument("--https", action="store_true")
    known, _ = parser.parse_known_args(args)
    return None if known.https else home_album.listener_port(known.port, known.address, False)


def answers(address):
    """Ask the album the way a browser at home would."""
    url = urlsplit(address)
    port = url.port or (443 if url.scheme == "https" else 80)
    if url.scheme == "https":
        # Only this container is asked, so the certificate proves nothing here.
        context = ssl.create_default_context()
        context.check_hostname = False
        context.verify_mode = ssl.CERT_NONE
        connection = http.client.HTTPSConnection("127.0.0.1", port, timeout=8, context=context)
    else:
        connection = http.client.HTTPConnection("127.0.0.1", port, timeout=8)
    try:
        connection.request("GET", "/api/health", headers={"Host": url.netloc})
        return connection.getresponse().status == 200
    finally:
        connection.close()


def healthy(folder):
    """Whether the album answers at the address it recorded in `folder` when it started, or the demo at its own (None)."""
    try:
        return answers(json.loads((folder / "family.json").read_text(encoding="utf-8"))["server"]["url"] if folder
                       else f"http://localhost:{local_album.PORT}")
    except (OSError, ValueError, KeyError, TypeError, http.client.HTTPException):
        return False


def demo(args):
    """The made-up family. Behind the published port every caller comes from outside the container, so the demo listens on
    all of the container's addresses. It still answers only to the names localhost and 127.0.0.1."""
    if args:
        raise SystemExit("The demo takes no options. / Демо не має параметрів.")
    if any(os.path.ismount(folder) for folder in (ALBUM.parent, ALBUM, READERS)):
        raise SystemExit("The demo shows a made-up family and never opens an album of yours. Start it without volumes: "
                         "docker run --rm -p 127.0.0.1:8770:8770 IMAGE demo / Демо показує вигадану родину й ніколи не "
                         "відкриває ваш альбом. Запустіть його без томів.")
    print("The demo draws its pictures first. This takes a moment. / Демо спершу малює свої фото. Це триває недовго.", flush=True)
    local_album.main([], bind="0.0.0.0")
    print(tell_us.AFTER_DEMO, flush=True)
    return 0


def private_dir(folder):
    """Tighten a mount owned by this container's account (such as a 0755 NAS folder) to 0700 without root."""
    if os.name == "nt":
        return
    try:
        info = folder.stat()
        if not folder.is_symlink() and info.st_uid == os.getuid() and info.st_mode & 0o077:
            os.chmod(folder, 0o700)
    except OSError:
        pass


def main(args):
    if args == ["--health"]:
        return 0 if healthy(ALBUM if os.path.ismount(ALBUM) else None) else 1       # only the demo has no volume
    if args[:1] == ["demo"]:
        return demo(args[1:])
    if args == ["--fetch"]:
        os.environ["HOME"] = str(READERS)
        private_dir(READERS)
        setup_readers.check_platform()
        setup_readers.install(READERS, READERS / MARKER, workers_only=True)
        return 0
    restoring = any(a.split("=")[0] == "--restore" for a in args)       # needs no readers and opens no port
    args = ["--container", "published", *args] if restoring else options(args, os.environ)
    for folder in (ALBUM, READERS):
        # Without a volume the photos would be gone with the container.
        if not os.path.ismount(folder):
            raise SystemExit(f"Mount a volume at {folder}: see compose.yaml. / Під'єднайте том до {folder}: див. compose.yaml.")
        if not os.access(folder, os.W_OK):
            raise SystemExit(f"This container's user (uid {os.getuid()}) cannot write to {folder}. "
                             f"Use a named volume or give uid {os.getuid()} ownership of this folder. "
                             f"/ Користувач контейнера (uid {os.getuid()}) не може писати в {folder}. "
                             f"Використайте іменований том або надайте права uid {os.getuid()}.")
    private_dir(READERS)
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    os.environ["HOME"] = str(READERS)               # arbitrary --user UIDs have no /etc/passwd entry and default to read-only /
    os.environ["TMPDIR"] = str(READERS / "tmp")     # on the disk: /tmp of the container is memory
    if restoring:
        (READERS / "tmp").mkdir(mode=0o700, exist_ok=True)
    else:
        prepare(READERS, page_port(args))
    os.execv(sys.executable, [sys.executable, "-B", str(HERE / "home_album.py"), "--folder", str(ALBUM), *args])


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except (OSError, ValueError, http.client.HTTPException, subprocess.SubprocessError) as error:
        sys.exit(f"The start stopped ({error}). / Запуск зупинено.\n{tell_us.after_failure(error, ['start'], docker=True)}")
