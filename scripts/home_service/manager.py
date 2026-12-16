"""Stage an immutable release, then switch only after local probes pass."""
from contextlib import closing, contextmanager
import hashlib
import http.client
import json
import os
from pathlib import Path
import secrets
import shutil
import sqlite3
from urllib.parse import urlsplit
import ssl
import subprocess
import sys
import tempfile
import time
import venv
import zipfile

from .host import read, write
from . import native

SOURCE = Path(__file__).resolve().parents[2]


@contextmanager
def exclusive(root):
    lock = root / "maintenance.lock"
    lock.mkdir()
    try:
        yield
    finally:
        lock.rmdir()


def check_python():
    if sys.version_info < (3, 12) or sys.implementation.name != "cpython":
        raise RuntimeError("The service installer needs CPython 3.12 or newer / Потрібен CPython 3.12 або новіший")


def install_images(python, release):
    lock = release / "scripts/home_service/requirements.lock"
    subprocess.run([str(python), "-I", "-m", "pip", "install", "--only-binary=:all:",
                    "--require-hashes", "-r", str(lock)], check=True)


def stage(root, https, *, manual_readers=False, readers_folder=None):
    check_python()
    def git(*args):
        return subprocess.check_output(["git", "-C", str(SOURCE), *args])
    revision = git("rev-parse", "--verify", "HEAD").decode("ascii").strip()
    if git("status", "--porcelain", "--untracked-files=no", "--", "album", "scripts"):
        raise RuntimeError("Review or save local changes before installing")
    release = root / "releases" / (revision[:12] + "-" + secrets.token_hex(4))
    release.mkdir(parents=True)
    package = release / "source.zip"
    git("archive", "--format=zip", "-o", str(package), revision, "album", "scripts/home_service")
    with zipfile.ZipFile(package) as archive:
        archive.extractall(release)
    package.unlink()
    if https and not (release / "album/home_tls.py").is_file():
        raise RuntimeError("Choose a reviewed version that includes built-in HTTPS")
    env = release / "runtime"
    venv.EnvBuilder(with_pip=True).create(env)
    python = env / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    if manual_readers:
        install_images(python, release)
    else:
        offline = ["--readers-folder", readers_folder] if readers_folder else []
        subprocess.run([python, "-I", "-B", release / "album/setup_readers.py", *offline], check=True)
    write(release / "python.json", str(python))
    return release


def check_db(folder):
    uri = (folder / "album.sqlite3").as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True)) as db:
        if db.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
            raise RuntimeError("Album database failed integrity check")


def check_space(folder):
    """Estimate the stopped copy on the album disk before asking clients to wait."""
    def fail(error):
        raise error
    size = 0
    for parent, directories, files in os.walk(folder, onerror=fail):
        subfolders = set(directories)
        for name in [*directories, *files]:
            path = Path(parent) / name
            if (path.is_symlink() or getattr(path.lstat(), "st_file_attributes", 0) & 1024
                    or name in subfolders and os.path.ismount(path)):
                raise RuntimeError("Use a local album folder without links or nested mounts")
            if name not in subfolders:
                size += path.stat().st_size
    free = shutil.disk_usage(folder.parent).free
    if free < size:
        raise RuntimeError(f"Recovery needs {size} bytes, only {free} bytes free. "
                           f"Для відновлення потрібно {size} байтів, вільно {free} байтів.")


def snapshot(folder, target):
    """Only on a stopped album. No links to outside data or mounted subtrees."""
    def inspect(path):
        if (path.is_symlink() or (getattr(path.lstat(), "st_file_attributes", 0) & 1024)
                or os.path.ismount(path) or not (path.is_dir() or path.is_file())):
            raise RuntimeError("Use a local album folder without links or nested mounts")

    def verify(path, names):
        for name in names:
            inspect(Path(path) / name)
        return []

    def digest(path):
        value = hashlib.sha256()
        with open(path, "rb") as stream:
            for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                value.update(chunk)
        return value.digest()

    def copy(src, dst):
        shutil.copy2(src, dst)
        if digest(src) != digest(dst):
            raise RuntimeError("Rollback copy failed verification")
        return dst

    inspect(folder)
    shutil.copytree(folder, target, ignore=verify, copy_function=copy)
    check_db(target)


def probe(config, release):
    folder = Path(config["folder"])
    args = ("127.0.0.1", config["port"])
    headers = {}
    if config.get("proxy_url"):
        headers = {"Host": urlsplit(config["proxy_url"]).netloc, "X-Forwarded-For": "127.0.0.1",
                   "X-Forwarded-Proto": "https"}
    if config.get("cert_file"):
        url = urlsplit(config["address"])
        headers["Host"] = url.netloc
        tls = ssl.create_default_context(cafile=config["cert_file"])
        tls.verify_flags |= ssl.VERIFY_X509_PARTIAL_CHAIN
    elif config["https"]:
        tls = ssl.create_default_context(cafile=str(folder / "https/ca.crt"))

    def get(path):
        conn = http.client.HTTPConnection(*args, timeout=6)
        with closing(conn):
            if config["https"]:
                # Always dial loopback, even for an external name. Validate the real TLS name.
                conn.connect()
                conn.sock = tls.wrap_socket(conn.sock, server_hostname=url.hostname if config.get("cert_file") else args[0])
            conn.request("GET", path, headers=headers)
            with conn.getresponse() as result:
                if result.status != 200 or result.getheader("X-OurDays-Release") != release:
                    raise RuntimeError("Unexpected service or HTTP status")
                body = result.read()
                if not body:
                    raise RuntimeError("Empty response")
                return json.loads(body) if path.startswith("/api/") else body
    health = get("/api/health")
    if (health.get("service") != "family-album-edits" or not health.get("ok")
            or not health.get("uploads") or not health.get("version") or "schema" not in health
            or not get("/api/admin/session").get("configured")):
        raise RuntimeError("Service or administrator unavailable")
    for path in ("/", "/tv.html"):
        if b"<html" not in get(path).lower():
            raise RuntimeError("Missing web page")
    catalog = get("/api/library")
    return catalog["totalPhotos"], catalog["totalEvents"]


class Manager:
    def __init__(self, root, timeout=420):
        self.root = root
        self.timeout = timeout
        self.job = root / "job.json"
        self.config = read(root / "config.json")
        self.folder = Path(self.config["folder"])

    def request(self, mode, release=None):
        job = dict(mode=mode, nonce=secrets.token_hex(12))
        if release:
            job["release"] = release
        write(self.job, job)
        return job

    def pause(self):
        stop = self.request("pause")
        deadline = time.monotonic() + self.timeout
        ack = self.root / "stopped.json"
        while time.monotonic() < deadline:
            if ack.exists() and read(ack) == stop["nonce"]:
                return
            time.sleep(.25)
        raise RuntimeError("Stop unconfirmed. Keep all data in place and check the service.")

    def activate(self, release, expected=None):
        job = self.request("test", release)
        deadline = time.monotonic() + self.timeout
        failure = self.root / "failure.json"
        ready = self.root / "ready.json"
        while time.monotonic() < deadline:
            if failure.exists() and read(failure)["nonce"] == job["nonce"]:
                raise RuntimeError("Staged service could not start")
            # The socket can be bound long before index loading finishes.
            # Do not fill its backlog or mistake a prior process for the new one.
            if not ready.exists() or read(ready) != job["nonce"]:
                time.sleep(.25)
                continue
            try:
                totals = probe(self.config, release)
            except (OSError, http.client.HTTPException):
                time.sleep(.4)
                continue
            if expected is not None and totals != expected:
                raise RuntimeError("Album counts changed")
            self.request("active", release)
            return
        raise RuntimeError("No verified health response")

    def active(self):
        job = read(self.job)
        if job["mode"] != "active":
            raise RuntimeError("Service not active. See the recovery guide.")
        return job["release"]

    def stop(self):
        release = self.active()
        self.pause()
        write(self.root / "resume.json", {"release": release, "job": read(self.job)})

    def start(self):
        saved = read(self.root / "resume.json")
        if saved["job"] != read(self.job) or saved["job"]["mode"] != "pause":
            raise RuntimeError("Resume marker does not match the stopped service")
        try:
            self.activate(saved["release"])
        except BaseException:
            if read(self.job)["mode"] != "active":
                self.pause()
                write(self.root / "resume.json", dict(saved, job=read(self.job)))
            raise
        (self.root / "resume.json").unlink()

    def update(self, candidate, *, proxy_url=None):
        prior = self.active()
        original = self.config
        if proxy_url is not None and (original["https"] or not original["this_computer_only"]):
            raise ValueError("A local HTTP backend is required")
        if prior == candidate:
            raise ValueError("A separate release is required")
        expected = probe(self.config, prior)
        check_space(self.folder)
        self.pause()
        scratch = None
        try:
            scratch = Path(tempfile.mkdtemp(prefix=".ourdays-recovery-", dir=self.folder.parent))
            snapshot(self.folder, scratch / "before")
        except BaseException:
            self.activate(prior)
            if scratch:
                shutil.rmtree(scratch)
            raise
        try:
            if proxy_url is not None:
                self.config = dict(original, proxy_url=proxy_url, address=None)
                write(self.root / "config.json", self.config)
            self.activate(candidate, expected)
        except BaseException as error:
            # Never overwrite edits made after activation, even on Ctrl+C.
            if read(self.job)["mode"] == "active":
                raise
            self.pause()
            if proxy_url is not None:
                write(self.root / "config.json", original)
                self.config = original
            self.folder.rename(scratch / "failed")
            (scratch / "before").rename(self.folder)
            self.activate(prior)
            shutil.rmtree(scratch)
            raise RuntimeError("Update failed. Previous album restored and checked.") from error
        # The temporary snapshot can contain private originals. Do not retain
        # old copies outside the album's normal deletion and backup policy.
        shutil.rmtree(scratch)


def capacity(*reservations):
    # Combine reservations when the private album and service are on one disk.
    totals = {}
    for folder, mib in reservations:
        parent = next((p for p in (folder, *folder.parents) if p.exists()), None)
        if not parent or not parent.is_dir() or not os.access(parent, os.W_OK):
            raise RuntimeError("Choose a writable folder / Виберіть доступну для запису теку")
        disk = parent.stat().st_dev
        totals[disk] = totals.get(disk, 0) + mib
        if shutil.disk_usage(parent).free < totals[disk] * 1024**2:
            raise RuntimeError(f"Allow at least {totals[disk]} MiB free on the disk for {folder} "
                               "/ Звільніть місце на диску")


def backup_target(folder, root, album):
    if folder is None:
        return None
    from hosting.shared_edits import BACKUP_FOLDER
    path = folder.expanduser().resolve(strict=True)
    if not path.is_dir() or len(str(path)) > 500 or any(ord(c)<32 or ord(c)==127 for c in str(path)):
        raise ValueError("Choose an existing backup folder / Виберіть наявну теку для копій")
    target = path / BACKUP_FOLDER
    for private in (root,album,SOURCE,Path.home()/".ourdays-readers"):
        private = private.resolve()
        if path.is_relative_to(private) or private.is_relative_to(target):
            raise ValueError("Choose a backup folder outside the installation and the album")
    if target.is_symlink() or (target.exists() and (not target.is_dir() or any(target.iterdir()))):
        raise ValueError("This backup belongs to another album. Choose a new folder")
    with tempfile.NamedTemporaryFile(dir=target if target.exists() else path) as probe:
        probe.write(b"ok")
    identity = path.stat()
    return str(path),identity.st_dev,identity.st_ino


def initial_admin(name, password_stdin):
    import re
    from hosting.shared_edits import administrator_passwords, hash_password
    try:
        if password_stdin and (not name or sys.stdin is None or sys.stdin.isatty()):
            raise ValueError("Use --admin NAME and pipe a password from a secret manager to --password-stdin")
        name = " ".join((name if name is not None else input("Choose an administrator name: ")).split())
        if not re.fullmatch(r"[^\W_][\w .'-]{0,29}", name):
            raise ValueError("Choose a valid administrator name (1–30 characters) / Перевірте ім’я адміністратора")
        if password_stdin:
            first = second = input()
        else:
            import getpass, warnings
            with warnings.catch_warnings():
                warnings.simplefilter("error", getpass.GetPassWarning)
                try:
                    first, second = administrator_passwords()
                except getpass.GetPassWarning:
                    raise ValueError("Cannot hide the password. Use a terminal or a private pipe.") from None
        if first != second or not 10 <= len(first) <= 1000:
            raise ValueError("Choose matching passwords of 10–1000 characters / Перевірте пароль")
        return name, hash_password(first)
    except (EOFError, UnicodeError):
        raise ValueError("Could not read the administrator details / Перевірте облікові дані") from None


def install(root, config, family, boot, prepare=stage, register=native.register, *,
            administrator=None, instance="", backup_folder=None):
    check_python()
    folder = Path(config["folder"])
    if (root.exists() or folder.exists() or root in folder.parents or folder in root.parents
            or root == folder or SOURCE in folder.parents or folder == SOURCE):
        raise RuntimeError("Use a new private album folder outside the checkout")
    if not family.is_file():
        raise RuntimeError("Prepare family.json first (album/SETUP.md)")
    native.instance_suffix(instance)
    options = {"instance": instance} if instance else {}
    if administrator is not None:
        from album_config import load
        load(family)
        backup = backup_target(backup_folder,root,folder)
        native.preflight(root, boot, instance)
        administrator = initial_admin(*administrator)
    root.mkdir(mode=0o700)
    # Nothing has been registered or written into the album yet. Move a
    # failed stage aside so the exact same install command is safe to repeat.
    try:
        release = prepare(root, config["https"])
    except BaseException:
        root.rename(root.with_name(root.name + "-unfinished-" + secrets.token_hex(5)))
        raise
    with exclusive(root):
        write(root / "config.json", config)
        write(root / "registration.json", {"python": sys._base_executable, "boot": boot, **options})
        shutil.copyfile(release / "scripts/home_service/host.py", root / "host.py")
        setup = root / "initial.json"
        shutil.copyfile(family, setup)
        try:
            command = [read(release / "python.json"), "-I", "-B",
                       str(release / "scripts/home_service/runner.py"), "--setup"]
            if administrator is None:
                subprocess.run(command, check=True)
            else:
                subprocess.run([*command, "--initial-admin"], check=True,
                               input=json.dumps([administrator,backup]).encode("ascii"))
        finally:
            setup.unlink()
        manager = Manager(root)
        manager.request("pause")
        register(root, sys._base_executable, boot, **options)
        try:
            manager.activate(release.name)
        except BaseException:
            if read(manager.job)["mode"] != "active":
                manager.request("pause")
            raise
