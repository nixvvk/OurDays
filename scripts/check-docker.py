"""Try an album in Docker the way a family uses it, with made-up photos only. Needs Docker, Compose and Git.

    python3 scripts/check-docker.py

It starts the previous version, adds photos, makes a backup, updates to this commit, and restores the backup into a new,
empty album. It also starts an album from docker/compose.yaml alone, as a person without Git does, updates it by writing
another version into that file, and looks at the demo. Everything it makes has its own names and is removed at the end. It
never touches the album of a family, and it downloads no image of Our Days: the ready image is the one built here.
"""
import argparse
import base64
import contextlib
import http.client
import io
import json
import os
import re
import secrets
import shutil
import socket
import ssl
import subprocess
import sys
import tarfile
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MEMBER = "anna"                             # of config/family.example.json, the made-up family
KEPT = ("backup", "family.json", "check.yaml")      # what an update of the code leaves alone
SHORT = ROOT / "docker/compose.yaml"          # the file for the ready image
READY = re.compile(r"(?m)^(    image: )(ghcr\.io/nixvvk/ourdays):(\S+)$")
START, WORK = 1200, 300                     # seconds: the first start downloads the readers

# Runs in the container, which has Pillow. Prints {name: picture}. The days are far apart, so they are separate events.
PICTURES = """
import base64, json, sys
from PIL import Image, ImageDraw
sys.path.insert(0, '.')
import local_album
found = {}
for number, day in enumerate(('2021-05-02', '2022-06-12', '2023-07-22')):
    for shot in range(2):
        image = Image.new('RGB', (1200, 900), (90 + 50 * number, 140, 200 - 40 * number))
        draw = ImageDraw.Draw(image)
        for step in range(9):
            x = 60 + 120 * step
            draw.ellipse((x, 100 + 60 * ((step * (number + 2) + 3 * shot) % 9), x + 90, 700), fill=(20 * step, 60 + 70 * shot, 90 * number))
        found[f'{day}-{shot}.jpg'] = base64.b64encode(local_album.jpeg(image, f'{day}T1{shot}:20:00', None)).decode()
print(json.dumps(found))
"""

# Runs in the container. Prints {path: digest} of every stored picture and original.
STORED = """
import hashlib, json
from pathlib import Path
root = Path('/data/album/uploads')
print(json.dumps({p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
                  for part in ('images', 'originals') for p in (root / part).rglob('*') if p.is_file()}))
"""

class Failed(Exception):
    pass


def expect(right, message):
    if not right:
        raise Failed(message)


def say(text):
    print(f"[{time.strftime('%H:%M:%S')}] {text}", flush=True)


def run(command, *, data=None, folder=None, limit=1800, quiet=True):
    done = subprocess.run([str(part) for part in command], input=data, cwd=folder, timeout=limit,
                          stdout=subprocess.PIPE if quiet else None, stderr=subprocess.PIPE if quiet else None)
    if done.returncode:
        detail = (done.stderr or b"").decode("utf-8", "replace")[-2000:]
        raise Failed(f"{' '.join(str(part) for part in command)[:200]}: exit code {done.returncode}\n{detail}")
    return (done.stdout or b"").decode("utf-8")


def git(*args):
    return run(["git", "-C", ROOT, *args]).strip()


def previous():
    """The newest release before this commit that has an image, otherwise the commit before. In a pull request that is
    the branch it goes into."""
    for tag in git("tag", "--merged", "HEAD^1", "--sort=-creatordate").split():
        if git("ls-tree", "--name-only", tag, "Dockerfile"):
            return tag
    return "HEAD^1"


def outward_address():
    """This computer's address in its own network. Sends nothing."""
    with contextlib.closing(socket.socket(socket.AF_INET, socket.SOCK_DGRAM)) as probe:
        probe.connect(("192.0.2.1", 9))
        return probe.getsockname()[0]


class Album:
    """One folder with compose.yaml, as a family has it, and the album that Compose starts there."""

    def __init__(self, folder, project, port, family=None, image=None):
        self.folder, self.project, self.port, self.family = folder, project, port, family
        self.image, self.prebuilt = image or project, bool(image)
        self.host, self.cookie, self.extra, self.tls = "localhost", None, [], None
        folder.mkdir()
        (folder / "backup").mkdir()
        (folder / "backup").chmod(0o777)     # on Linux the album's user 1000 is not the user of this check
        if family:
            (folder / "family.json").write_text(family, encoding="utf-8")
        self.settings()

    def settings(self):
        """What this check adds to compose.yaml: an image name of its own and the family's settings."""
        lines = ["services:", "  album:", f"    image: {self.image}"]
        if self.family:                      # as the comment in compose.yaml says
            lines += ["    volumes:", "      - ./family.json:/opt/ourdays/album/config/family.json:ro"]
        (self.folder / "check.yaml").write_text("\n".join(lines) + "\n", encoding="utf-8")

    def code(self, ref):
        """Put the files of one version into the folder, as an update by Git does."""
        expect(git("ls-tree", "--name-only", ref, "Dockerfile"), f"{ref} has no Dockerfile. Choose another --previous.")
        for old in self.folder.iterdir():
            if old.name not in KEPT:
                shutil.rmtree(old) if old.is_dir() else old.unlink()
        files = subprocess.run(["git", "-C", str(ROOT), "archive", ref], check=True, stdout=subprocess.PIPE).stdout
        with tarfile.open(fileobj=io.BytesIO(files)) as archive:
            archive.extractall(self.folder, filter="data")

    def compose(self, *args, **more):
        files = [part for name in ("compose.yaml", *self.extra, "check.yaml") for part in ("-f", self.folder / name)]
        return run(["docker", "compose", "-p", self.project, *files, *args], folder=self.folder, **more)

    def python(self, *args, **more):
        return self.compose("exec", "-T", "album", "python", *args, **more)

    def ask(self, path, payload=None, *, source=None, host=None):
        """(status, body) of one request, as a browser on this computer sends it."""
        name = f"{host or self.host}:{self.port}"
        headers = {"Host": name, **({"Cookie": self.cookie} if self.cookie else {})}
        if payload is not None:
            headers |= {"Origin": f"{'https' if self.tls else 'http'}://{name}", "Content-Type": "application/json"}
        options = {"timeout": 60, "source_address": (source, 0) if source else None}
        connection = (http.client.HTTPSConnection(host or self.host, self.port, context=self.tls, **options) if self.tls
                      else http.client.HTTPConnection(host or self.host, self.port, **options))
        with contextlib.closing(connection):
            connection.request("GET" if payload is None else "POST", path, headers=headers,
                               body=None if payload is None else json.dumps(payload).encode())
            answer = connection.getresponse()
            body = answer.read()
            given = answer.headers.get_all("Set-Cookie")
            if given:                                    # keep every cookie by its name, as a browser does
                jar = dict(part.split("=", 1) for part in (self.cookie or "").split("; ") if part)
                jar.update(line.split(";")[0].split("=", 1) for line in given)
                self.cookie = "; ".join(f"{name}={value}" for name, value in jar.items() if value)
            return answer.status, body

    def get(self, path, payload=None):
        status, body = self.ask(path, payload)
        expect(status == 200, f"{path} answered {status}: {body[:300].decode('utf-8', 'replace')}")
        return json.loads(body)

    def state(self):
        return json.loads(self.compose("ps", "-a", "--format", "json", "album").splitlines()[0])

    def healthy(self):
        """Wait until Docker's own health check of the image says so."""
        begun = time.monotonic()
        while (health := self.state()["Health"]) != "healthy":
            expect(health == "starting" and time.monotonic() - begun < WORK, f"Docker calls the album \"{health}\"")
            time.sleep(2)

    def trust(self):
        """HTTPS from now on, with the certificate a family fetches for its devices."""
        self.compose("cp", "album:/data/album/https/ca.crt", self.folder / "ca.crt")
        self.tls = ssl.create_default_context(cafile=self.folder / "ca.crt")

    def start(self, *options):
        """`docker compose up`, then wait. Until the album is open, only the page "still preparing" may answer."""
        begun = time.monotonic()
        flags = ("--no-build", "--pull", "never") if self.prebuilt else options
        self.compose("up", "-d", *flags, quiet=False)
        waited = False
        while time.monotonic() - begun < START:
            with contextlib.suppress(OSError, http.client.HTTPException):
                status, body = self.ask("/api/health")
                if status == 200:
                    say(f"The album is open after {time.monotonic() - begun:.0f} s"
                        + (", with the page \"still preparing\" before." if waited else "."))
                    return json.loads(body)
                expect(status == 503, f"Before the start was done the album answered {status}")
                waited = True
            state = self.state()["State"]
            expect(state not in ("exited", "dead", "restarting"), f"The container is {state}")
            time.sleep(2)
        raise Failed("The album did not open in time")

    def sign_up(self, name, password):
        found = re.findall(r"Setup code:[ \t]+([^\r\n]+)", self.compose("logs", "--no-color", "album"))
        expect(found, "The log shows no setup code")
        self.get("/api/admin/setup", {"code": found[-1], "name": name, "password": password})
        cookie = self.cookie
        status, _ = self.ask("/api/admin/setup", {"code": found[-1], "name": "Second", "password": password})
        expect(status != 200, "The setup code worked twice")
        self.cookie = cookie

    def readers(self):
        points = {point["id"]: point["state"] for point in self.get("/api/admin/ready")["points"]}
        for name in ("documents", "privacy", "faces"):
            expect(points.get(name) == "done", f"The reader \"{name}\" is {points.get(name)}")

    def name_the_family(self):
        """One person, as the welcome page of a new album saves it."""
        now = self.get("/api/admin/members")
        members = [{key: value for key, value in one.items() if key not in ("use", "counts", "linked")} for one in now["members"]]
        members.append({"id": MEMBER, "name": {"en": MEMBER.title()}, "aliases": [], "group": "family"})
        self.get("/api/admin/members", {"members": members, "revision": now["revision"]})

    def add_photos(self, work):
        photos = work / "photos" / MEMBER
        photos.mkdir(parents=True)
        made = json.loads(self.python("-c", PICTURES))
        for name, picture in made.items():
            (photos / name).write_bytes(base64.b64decode(picture))
        tool, state = ROOT / "album/hosting/agent_upload.py", work / "upload.json"
        run([sys.executable, "-B", tool, "upload", photos.parent, "--server", f"http://localhost:{self.port}", "--state", state],
            limit=WORK * 2)
        plans = [path for path in work.glob("family-upload-plan-*.json") if not path.name.endswith(".result.json")]
        expect(plans, "The upload made no plan")
        for path in plans:
            plan = json.loads(path.read_text(encoding="utf-8"))
            expect(len(plan["photos"]) == len(made), f"{len(plan['photos'])} of {len(made)} photos passed the checks")
            path.write_text(json.dumps(plan | {"approved": True}), encoding="utf-8")
            run([sys.executable, "-B", tool, "publish", path])
        return len(made)

    def events(self):
        """Every event the album shows, as its pages read them: year by year."""
        return [event for year in self.get("/api/library")["years"] for event in self.get(year["url"])["events"]]

    def hide_one(self):
        event = self.events()[0]
        photo = event["photos"][0]
        expect(self.ask(photo["src"])[0] == 200, "A photo of the album does not open")
        self.get("/api/admin/events/" + event["id"], {"hiddenPhotos": [photo["id"]], "revision": event.get("revision", 0)})
        return photo

    def backup(self):
        """Back up into the folder `backup`, then rehearse a restore from it with the album's own check."""
        before = (self.get("/api/admin/backup").get("last") or {}).get("at")
        self.get("/api/admin/backup", {"folder": "/data/backup"})
        with contextlib.suppress(Failed):       # choosing the folder can start the first backup by itself
            self.get("/api/admin/backup/run", {})
        begun = time.monotonic()
        while time.monotonic() - begun < WORK:
            now = self.get("/api/admin/backup")
            last = now.get("last") or {}
            if not now["running"] and last.get("at") not in (None, before):
                expect(last.get("ok"), f"The backup failed: {last}")
                break
            time.sleep(1)
        else:
            raise Failed("The backup did not finish in time")
        self.python("restore_check.py", "--backup", "/data/backup/album-backup", "--scratch", "/data/readers/tmp",
                    "--report-dir", "/data/album")
        points = {point["id"]: point["state"] for point in self.get("/api/admin/ready")["points"]}
        expect(points["restoreCheck"] == "done", f"The admin page does not know about the restore check: {points}")

    def facts(self):
        """What must be the same after an update and after a restore."""
        shown = {event["id"]: sorted(photo["id"] for photo in event["photos"]) for event in self.events()}
        return {"photos": self.get("/api/library")["totalPhotos"], "events": shown, "files": json.loads(self.python("-c", STORED)),
                "hidden": self.get("/api/admin/hidden")["years"]}

    def closed(self, photo):
        """A hidden photo must not open for anybody who is not signed in."""
        cookie, self.cookie = self.cookie, None
        expect(self.ask(photo["src"])[0] == 404, "The hidden photo still opens")
        self.cookie = cookie

    def remove(self):
        """Only the containers, volumes and network of this check: the project name is its own."""
        # On Linux the copies belong to the album's user, so only a container can remove them.
        with contextlib.suppress(Failed):
            run(["docker", "run", "--rm", "--network", "none", "-v", f"{self.folder / 'backup'}:/old", "--entrypoint", "sh", self.image,
                 "-c", "rm -rf /old/*"])
        self.compose("down", "-v", "--remove-orphans", "--timeout", "20")


class Ready(Album):
    """The folder of a person without Git: docker/compose.yaml, the folder `backup`, and nothing else."""

    def __init__(self, folder, project, port, version):
        super().__init__(folder, project, port, image="none yet")
        self.version(version)

    def settings(self):
        pass                                # no second file

    def version(self, name):
        """Write another version into the file, as an update and going back do."""
        text, count = READY.subn(rf"\g<1>\g<2>:{name}", SHORT.read_text(encoding="utf-8"))
        expect(count == 1, "docker/compose.yaml does not name the ready image once")
        (self.folder / "compose.yaml").write_text(text, encoding="utf-8")
        self.image = ready(name)

    def compose(self, *args, **more):
        return run(["docker", "compose", "-p", self.project, *args], folder=self.folder, **more)


def ready(version):
    """The full name of the ready image, from the file that people copy."""
    return READY.search(SHORT.read_text(encoding="utf-8"))[2] + ":" + version


def give_readers(name, album):
    """The readers are not part of a backup. A copy saves another download; the first album has tried that."""
    album.compose("create", *(("--no-build", "--pull", "never") if album.prebuilt else ()))
    run(["docker", "run", "--rm", "--network", "none", "-v", f"{name}_readers:/old:ro", "-v", f"{album.project}_readers:/data/readers",
         "--entrypoint", "cp", album.image, "-a", "/old/.", "/data/readers/"])


def look_at_the_demo(image, name, port):
    """`docker run … demo`: a made-up family, closed to strange names, and no way into a real album."""
    def ask(path, host="localhost"):
        with contextlib.closing(http.client.HTTPConnection("127.0.0.1", port, timeout=60)) as connection:
            connection.request("GET", path, headers={"Host": f"{host}:{port}"})
            answer = connection.getresponse()
            return answer.status, answer.read()

    begun = time.monotonic()
    run(["docker", "run", "-d", "--rm", "--pull", "never", "--name", name, "-p", f"127.0.0.1:{port}:8770", image, "demo"])
    try:
        while True:
            with contextlib.suppress(OSError, http.client.HTTPException):
                if ask("/api/health")[0] == 200:
                    break
            expect(time.monotonic() - begun < WORK, "The demo did not open in time")
            time.sleep(1)
        say(f"The demo is open after {time.monotonic() - begun:.0f} s.")
        expect(json.loads(ask("/api/library")[1])["totalPhotos"] > 20, "The demo shows too few photos")
        for page in ("/", "/tv.html", "/admin.html"):
            expect(ask(page)[0] == 200, f"The demo has no page {page}")
        expect(ask("/api/admin/settings")[0] == 401, "The admin page of the demo opens without a password")
        expect(ask("/", outward_address())[0] == 403, "The demo answers to another name than localhost")
        run(["docker", "exec", name, "python", "container.py", "--health"])
    finally:
        with contextlib.suppress(Failed):
            run(["docker", "stop", "--timeout", "20", name])
    for folder in ("/data/album", "/data"):
        try:
            run(["docker", "run", "--rm", "--pull", "never", "--network", "none", "-v", f"{name}:{folder}", image, "demo"], limit=60)
        except Failed as refused:
            expect("never opens an album" in str(refused), f"The demo with a volume: {refused}")
        else:
            raise Failed("The demo started with a volume")
        finally:
            run(["docker", "volume", "rm", "-f", name])


def same(before, after, when):
    for name in before:
        expect(before[name] == after[name], f"{when}: \"{name}\" is not what it was before")


def ready_versions(name):
    return name + "-1", name + "-2"


def journey(work, name, port, old, linux, outside, made, image=None, keep_image=None):
    first = Album(work / "old home", name, port, (ROOT / "album/config/family.example.json").read_text(encoding="utf-8"), image=image)
    made.append(first)
    if image:
        say(f"1. A new album with the ready image ({image})")
        first.code("HEAD")
        first.start()
    else:
        say(f"1. A new album with the previous version ({old}, {git('rev-parse', '--short', old)})")
        first.code(old)
        first.start("--build")
    # The two versions of the ready image: the previous one and this commit. With --image both are the given one.
    versions = ready_versions(name)
    run(["docker", "tag", first.image, ready(versions[0])])
    person, password = "Mum", secrets.token_urlsafe(18)
    first.sign_up(person, password)
    first.readers()
    say("2. Photos")
    count = first.add_photos(work)
    hidden = first.hide_one()
    facts = first.facts()
    expect(facts["photos"] == count - 1 and len(facts["events"]) == 3, f"{facts['photos']} photos in {len(facts['events'])} events")
    expect(hidden["id"] not in json.dumps(facts["events"]), "The hidden photo is still in the album")
    first.closed(hidden)
    say("3. A backup, and the album's own restore check")
    first.backup()

    if not image:
        say(f"4. The update to this commit ({git('rev-parse', '--short', 'HEAD')})")
        first.code("HEAD")
        version = first.start("--build")
        same(facts, first.facts(), "After the update")
        first.closed(hidden)
        first.readers()
        say(f"Version {version['version']}, database {version['schema']}: all photos are there, and the sign-in still works.")
        say("5. A backup with the new version")
        first.backup()
        if keep_image:
            run(["docker", "tag", first.image, keep_image])
    run(["docker", "tag", first.image, ready(versions[1])])

    say("6. The same album, moved to the ready image: docker/compose.yaml alone, in a folder of its own")
    first.compose("down")
    moved = Ready(work / "ready", name, port, versions[1])
    (moved.folder / ".env").write_text(f"OURDAYS_BACKUP={first.folder / 'backup'}\n", encoding="utf-8")
    moved.cookie = first.cookie
    moved.start()
    same(facts, moved.facts(), "With the ready image")
    moved.closed(hidden)
    moved.readers()
    moved.backup()
    moved.compose("down")

    say("7. A new album from docker/compose.yaml alone, and its update to another version")
    fresh = Ready(work / "no-git", name + "-ready", port, versions[0])
    made.append(fresh)
    give_readers(name, fresh)
    before = fresh.start()
    fresh.sign_up(person, password)
    fresh.name_the_family()
    (work / "fresh").mkdir()
    fresh.add_photos(work / "fresh")
    kept = fresh.hide_one()
    shown = fresh.facts()
    expect(shown["photos"] == count - 1, f"{shown['photos']} photos in the new album")
    fresh.backup()
    fresh.compose("stop")
    fresh.version(versions[1])
    after = fresh.start()
    same(shown, fresh.facts(), "After the update of the ready image")
    fresh.closed(kept)
    if before["schema"] == after["schema"]:
        fresh.version(versions[0])
        fresh.start()
        same(shown, fresh.facts(), "After going back")
        say("The same photos after the update, and after going back to the version before.")
    else:
        say("The same photos after the update. The database is newer now, so the version before cannot open it.")
    fresh.remove()                          # its copy of the readers needs 2 GB

    say("8. The demo")
    look_at_the_demo(ready(versions[1]), name + "-demo", port)

    say("9. The restore into a new, empty album")
    second = Album(work / "new-computer", name + "-new", port, image=image)
    made.append(second)
    second.code("HEAD")
    if not image:
        run(["docker", "tag", name, second.project])
    give_readers(name, second)
    # The disk with the backup, now connected to the new computer: one line in .env, as a family writes it.
    (second.folder / ".env").write_text(f"OURDAYS_BACKUP={first.folder / 'backup'}\n", encoding="utf-8")
    restore = ("run", "--rm", "-T", "album", "--restore", "/data/backup")
    said = second.compose(*restore)
    expect(f"Restored: {facts['photos']} photos in 3 events" in said, f"The restore said: {said}")
    second.start()
    second.cookie = first.cookie
    expect(second.ask("/api/admin/hidden")[0] == 401, "A sign-in from before the restore still works")
    second.cookie = None
    second.get("/api/admin/login", {"name": person, "password": password})
    same(facts, second.facts(), "After the restore")
    second.closed(hidden)
    second.readers()
    say("All photos are there, the hidden one is still hidden, and the old password works.")

    second.compose("down")
    try:
        second.compose(*restore)
    except Failed as refused:
        expect("exit code 1" in str(refused), f"A second restore: {refused}")
    else:
        raise Failed("A second restore did not stop at the album that is there")
    second.start()
    same(facts, second.facts(), "After a second restore was refused")
    second.backup()

    say(f"10. Another port ({port + 1})")
    second.port = port + 1
    os.environ["OURDAYS_PORT"] = str(second.port)
    second.start()
    second.healthy()
    same(facts, second.facts(), "On another port")

    if linux:
        say("11. The network of a Linux computer (compose.linux.yaml)")
        second.compose("down")
        second.extra, second.host = ["compose.linux.yaml"], outward_address()
        second.start()
        same(facts, second.facts(), "On the computer's own network")
        if outside:
            status, _ = second.ask("/api/health", source=outside)
            expect(status == 403, f"A caller with a public address got {status}, not 403")
            say("A caller with a public address is refused.")
        second.compose("down")
        second.extra, second.host = [], "localhost"

    say("12. HTTPS")                         # the last step, because an album keeps it
    os.environ["OURDAYS_HTTPS"] = "1"
    second.compose("up", "-d", *(("--no-build", "--pull", "never") if second.prebuilt else ()), quiet=False)
    second.healthy()
    second.trust()
    second.cookie = None
    second.get("/api/admin/login", {"name": person, "password": password})
    same(facts, second.facts(), "With HTTPS")
    second.closed(hidden)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--previous", metavar="REF", help="the version to update from (default: the newest release with an image, "
                                                          "otherwise the commit before)")
    parser.add_argument("--image", metavar="TAG", help="test an already-built local image tag directly without rebuilding")
    parser.add_argument("--keep-image", metavar="TAG", help="tag the built HEAD image with TAG and keep it for inspection")
    parser.add_argument("--port", type=int, default=8770, help="only 8770 (the default) is without a file .env")
    parser.add_argument("--linux", action="store_true", help="also try compose.linux.yaml; only for Docker on a Linux computer")
    parser.add_argument("--outside", metavar="ADDRESS", help="with --linux: a public address of this computer, whose call must be refused")
    args = parser.parse_args()
    if args.outside and not args.linux:
        parser.error("--outside needs --linux")
    if args.image and args.keep_image:
        parser.error("--keep-image cannot be combined with --image")
    # The settings of a family's own .env must not reach this album.
    for name in [name for name in os.environ if name.startswith(("OURDAYS_", "COMPOSE_"))]:
        del os.environ[name]
    os.environ["OURDAYS_PORT"] = str(args.port)
    for port in (args.port, args.port + 1):
        with contextlib.closing(socket.socket()) as probe:
            if not probe.connect_ex(("127.0.0.1", port)):
                parser.error(f"Port {port} is in use. Choose another with --port.")
    old = None if args.image else (args.previous or previous())
    name, made, begun = "ourdays-check-" + secrets.token_hex(3), [], time.monotonic()
    # Docker on a Mac sees the home folder, but not always the system's temporary folder.
    (ROOT / "build").mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="check-docker-", dir=ROOT / "build", ignore_cleanup_errors=True) as folder:
        try:
            journey(Path(folder), name, args.port, old, args.linux, args.outside, made, image=args.image,
                    keep_image=args.keep_image)
        except (Failed, OSError, ValueError, KeyError, subprocess.SubprocessError, http.client.HTTPException) as error:
            for album in made:
                with contextlib.suppress(Exception):
                    print(f"--- log of {album.project}\n" + re.sub(r"(Setup code:[ \t]+)[^\r\n]+", r"\1…", album.compose("logs", "--no-color", "--tail", "60")))
            print(f"FAILED: {error if isinstance(error, Failed) else repr(error)}", file=sys.stderr)
            return 1
        finally:
            for album in made:
                with contextlib.suppress(Exception):
                    album.remove()
            for album in made:
                if not album.prebuilt:
                    with contextlib.suppress(Exception):
                        run(["docker", "image", "rm", "-f", album.project])
            for version in ready_versions(name):
                with contextlib.suppress(Exception):
                    run(["docker", "image", "rm", ready(version)])
    say(f"Everything worked. {time.monotonic() - begun:.0f} s")
    return 0


if __name__ == "__main__":
    sys.exit(main())
