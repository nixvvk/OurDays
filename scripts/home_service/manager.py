"""Stage an immutable release, then switch only after local probes pass."""
from contextlib import closing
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

from .cutoff import exclusive
from .host import read, write
from . import cutoff, maintenance, metadata, native, preflight, recovery, terminal

SOURCE = Path(__file__).resolve().parents[2]


def check_python():
    if sys.implementation.name != "cpython":
        raise RuntimeError("The service installer needs CPython, the usual Python from python.org / Потрібен CPython, звичайний Python із python.org")
    if sys.version_info < (3, 12):
        preflight.album_modules()
        import python_version
        raise RuntimeError(python_version.wrong_python())


def install_images(python, release):
    lock = release / "scripts/home_service/requirements.lock"
    subprocess.run([str(python), "-I", "-m", "pip", "install", "--only-binary=:all:",
                    "--require-hashes", "-r", str(lock)], check=True)


def extract(root, https):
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
    return release


def stage(root, https, *, manual_readers=False, readers_folder=None):
    return prepare_runtime(extract(root, https), manual_readers, readers_folder)


def prepare_runtime(release, manual_readers, readers_folder=None):
    env = release / "runtime"
    venv.EnvBuilder(with_pip=True).create(env)
    python = env / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    if manual_readers:
        install_images(python, release)
    else:
        offline = ["--readers-folder", readers_folder] if readers_folder else []
        subprocess.run([python, "-I", "-B", release / "album/setup_readers.py", *offline], check=True)
    write(release / "python.json", str(python))
    write(release / "reader-mode.json", manual_readers)
    return release


def check_db(folder):
    uri = (folder / "album.sqlite3").as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True)) as db:
        if db.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
            raise RuntimeError("Album database failed integrity check")


def snapshot(folder, target, total=0, cache=None):
    """Only on a stopped album. No links to outside data or mounted subtrees. Returns what `recovery.changed_links` needs."""
    linked = recovery.stopped_copy(folder, target, total, cache)
    recovery.say("Paused · Checking the saved database / Пауза · Перевірка збереженої бази")
    check_db(target)
    return linked


def probe(config, release, *, diagnostics=None):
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
    display = config.get("_display")
    if display and (health.get("version") != display["version"] or
                    get("/known-limits.txt") != display["notes"].encode("utf-8")):
        raise RuntimeError("The live release information did not match")
    if (health.get("service") != "family-album-edits" or not health.get("ok")
            or not health.get("uploads") or not health.get("version") or "schema" not in health
            or not get("/api/admin/session").get("configured")):
        raise RuntimeError("Service or administrator unavailable")
    for path in ("/", "/tv.html"):
        if b"<html" not in get(path).lower():
            raise RuntimeError("Missing web page")
    if diagnostics is not None:
        diagnostics["processingFailed"] = health.get("processingFailed")
    catalog = get("/api/library")
    return catalog["totalPhotos"], catalog["totalEvents"]


def update_checkout(manager, *, manual_readers=False, readers_folder=None, proxy_url=None, full=False):
    """Stage trusted Git content before deciding whether runtime work is needed."""
    prior = manager.active()
    recovery.say("Online · Comparing releases / Альбом працює · Порівняння версій")
    candidate = extract(manager.root, manager.config["https"])
    active = manager.root / "releases" / prior
    if proxy_url is None and not full:
        info = metadata.compatible(active, candidate, manual_readers)
        if info:
            probe(manager.config, prior)
            def verify(expected):
                probe(dict(manager.config, _display=expected), prior)
            try:
                metadata.apply(active, info, verify)
            finally:
                shutil.rmtree(candidate)
            return
    try:
        # Asked again right before the copy. Here it saves a long download that could not be used.
        needed, free = recovery.survey(manager.folder)[2:]
        recovery.say(f"Space for the temporary copy of the album: {needed / 1e9:.1f} GB. Free: {free / 1e9:.1f} GB. "
                     f"/ Місце для тимчасової копії альбому: {needed / 1e9:.1f} ГБ. Вільно: {free / 1e9:.1f} ГБ.")
        recovery.fits(needed, free)
        preflight.runtime(manager.root, manual_readers, (manager.folder.parent, needed // 1024 ** 2 + 1))
        recovery.say("Online · Preparing runtime / Альбом працює · Підготовка середовища")
    except BaseException:
        shutil.rmtree(candidate)
        raise
    prepare_runtime(candidate, manual_readers, readers_folder)
    manager.update(candidate.name, proxy_url=proxy_url)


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

    def note(self, step, **facts):
        cutoff.note(self.root, step, **facts)

    def pause_or_return(self, release):
        """Until the pause is confirmed nothing has changed. The request to stop may have reached the service already."""
        self.note("pausing", prior=release)
        try:
            self.pause()
        except BaseException:
            terminal.settle()
            try:
                self.activate(release)
                self.note(None)
            except (OSError, RuntimeError):
                recovery.say("The album did not answer again. Run status. / Альбом ще не відповідає. Виконайте status.")
            raise

    def activate(self, release, expected=None):
        job = self.request("test", release)
        deadline = time.monotonic() + self.timeout
        next_notice = time.monotonic() + 10
        failure = self.root / "failure.json"
        ready = self.root / "ready.json"
        while time.monotonic() < deadline:
            if time.monotonic() >= next_notice:
                elapsed = int(time.monotonic() - (deadline - self.timeout))
                recovery.say(f"Waiting for service / Очікування запуску · {elapsed} s")
                next_notice = time.monotonic() + 10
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
        self.pause_or_return(release)
        terminal.settle()
        write(self.root / "resume.json", {"release": release, "job": read(self.job)})
        self.note(None)

    def start(self):
        saved = read(self.root / "resume.json")
        if saved["job"] != read(self.job) or saved["job"]["mode"] != "pause":
            raise RuntimeError("Resume marker does not match the stopped service")
        self.note("starting", prior=saved["release"])
        try:
            self.activate(saved["release"])
        except BaseException:
            terminal.settle()
            if read(self.job)["mode"] != "active":
                self.pause()
                write(self.root / "resume.json", dict(saved, job=read(self.job)))
            self.note(None)
            raise
        (self.root / "resume.json").unlink()
        self.note(None)

    def update(self, candidate, *, proxy_url=None):
        prior = self.active()
        original = self.config
        if proxy_url is not None and (original["https"] or not original["this_computer_only"]):
            raise ValueError("A local HTTP backend is required")
        if prior == candidate:
            raise ValueError("A separate release is required")
        probe(self.config, prior)
        total, media = recovery.plan(self.folder)
        scratch = Path(tempfile.mkdtemp(prefix=".ourdays-recovery-", dir=self.folder.parent))
        self.note("online", prior=prior, candidate=candidate, scratch=scratch.name, config=original)
        try:
            recovery.warm(self.folder, scratch / "media-cache", media)
            recovery.to_disk()          # now, while the album answers, so that less is left for the pause
            expected = probe(self.config, prior)
            recovery.say("Pausing · Draining requests / Зупинка · Очікування завершення запитів")
            started = time.monotonic()
            self.pause_or_return(prior)
        except BaseException:
            terminal.settle()
            answers = read(self.job)["mode"] == "active"
            if answers:
                self.note("tidying")
            shutil.rmtree(scratch)
            if answers:
                self.note(None)
            raise
        try:
            with maintenance.local_pause(original):
                linked = snapshot(self.folder, scratch / "before", total, scratch / "media-cache")
                cutoff.keep_linked(scratch, linked)
                copy = recovery.measure(scratch / "before")
                recovery.say("Paused · Writing the copy to the disk / Пауза · Запис копії на диск")
                # Files that share their blocks with the album are not complete on the disk when their folder is.
                recovery.to_disk(None if recovery.can_clone(self.folder, media) else scratch / "before")
                # From here on the album itself may be changed, and the copy is what counts.
                self.note("testing", copy=copy)
                shutil.rmtree(scratch / "media-cache", ignore_errors=True)
        except BaseException:
            terminal.settle()
            recovery.say("Copy failed · Restarting previous version / Помилка копіювання · Запуск попередньої версії")
            self.note("pausing")
            try:
                self.activate(prior)
                self.note("tidying")
            finally:
                shutil.rmtree(scratch)
            self.note(None)
            raise
        try:
            if proxy_url is not None:
                self.config = dict(original, proxy_url=proxy_url, address=None)
                write(self.root / "config.json", self.config)
            recovery.say("Paused · Starting and verifying update / Пауза · Запуск і перевірка оновлення")
            self.activate(candidate, expected)
        except BaseException as error:
            terminal.settle()
            # Never overwrite edits made after activation, even on Ctrl+C.
            if read(self.job)["mode"] == "active":
                if not isinstance(error, KeyboardInterrupt):
                    raise
                recovery.say("Too late to stop: the new version already runs. / Запізно зупиняти: нова версія вже працює.")
                return self.tidy(scratch, started)
            self.pause()
            if proxy_url is not None:
                write(self.root / "config.json", original)
                self.config = original
            recovery.say("Restoring previous album / Відновлення попереднього альбому")
            changed = recovery.changed_links(scratch / "before", linked)
            self.note("swapping")
            cutoff.swap(self.folder, scratch, None)         # this copy was checked a moment ago
            self.activate(prior)
            self.note("tidying")
            shutil.rmtree(scratch)
            self.note(None)
            if changed:
                raise RuntimeError(
                    f"Update failed. The previous album is back, but the update changed {changed} originals or videos. "
                    f"Restore them from your backup. / Оновлення не вдалося. Попередній альбом повернуто, але оновлення "
                    f"змінило оригінали або відео: {changed}. Відновіть їх із резервної копії.") from error
            if isinstance(error, KeyboardInterrupt):
                raise
            raise RuntimeError("Update failed. Previous album restored and checked.") from error
        self.tidy(scratch, started)

    def tidy(self, scratch, started):
        terminal.settle()
        self.note("tidying")
        recovery.say(f"Online · Pause / Альбом працює · Пауза {time.monotonic()-started:.1f} s")
        # The temporary snapshot can contain private originals. Do not retain
        # old copies outside the album's normal deletion and backup policy.
        shutil.rmtree(scratch)
        self.note(None)


def restored(root, config, release, backup):
    """Fill the new album from its backup. Nothing is registered yet, so a failure leaves no service behind."""
    write(root / "config.json", config)
    child = subprocess.Popen([read(release / "python.json"), "-I", "-B",
                              str(release / "scripts/home_service/runner.py"), "--restore", backup["folder"]])
    try:
        code = child.wait()
    except BaseException:
        terminal.pass_on(child)
        child.wait()        # Ctrl+C reaches it too. Let it empty the album folder, however large the copy is.
        raise
    if code:
        raise RuntimeError("Nothing was restored and no service was registered. Correct the problem and repeat the same command "
                           "/ Нічого не відновлено, службу не зареєстровано. Усуньте причину й повторіть ту саму команду")


def install(root, config, family, boot, prepare=stage, register=native.register, *, administrator=None,
            backup_folder=None, restore=None):
    """`administrator` is (name, password from standard input) as the command line gives them. Everything that can stop
    an installation is asked before `prepare` downloads anything. None leaves the question to the staged release.
    `restore` is the answer of preflight.backup_to_restore: settings and administrators then come from that backup."""
    check_python()
    folder = Path(config["folder"])
    if root.exists() and not (root / "job.json").exists():
        raise RuntimeError(f"An installation that did not finish is in {root}. When none is running, rename that folder and "
                           "repeat the command / Тут незавершене встановлення. Якщо воно вже не триває, перейменуйте цю теку "
                           "й повторіть команду")
    if root.exists():
        raise RuntimeError(f"Our Days is already installed for this account, in {root}. To bring it up to date run "
                           "scripts/album-service.py update / Наш альбом уже встановлено в цьому обліковому записі. "
                           "Щоб оновити його, запустіть scripts/album-service.py update")
    # After a restore that was cut off the folder may be there: preflight.backup_to_restore has looked inside.
    if folder.exists() and restore is None:
        if (folder / "album.sqlite3").is_file():
            raise RuntimeError(f"There is already an album in {folder}. To go on with it: make a backup in Admin → Backup, stop "
                               "that album and repeat this command with --restore BACKUP --folder NEW-FOLDER. For a new, empty "
                               f"album use only --folder NEW-FOLDER / У {folder} вже є альбом. Щоб продовжити з ним, зробіть резервну "
                               "копію на сторінці адміністратора, зупиніть той альбом і повторіть команду з --restore КОПІЯ --folder "
                               "НОВА-ТЕКА. Для нового порожнього альбому досить --folder НОВА-ТЕКА")
        raise RuntimeError(f"{folder} already exists. Choose a new folder with --folder NEW-FOLDER / {folder} вже існує. "
                           "Виберіть нову теку: --folder НОВА-ТЕКА")
    if root in folder.parents or folder in root.parents or root == folder or SOURCE in folder.parents or folder == SOURCE:
        raise RuntimeError("Use a new private album folder outside the checkout")
    if family is not None and not family.is_file():
        raise RuntimeError(f"{family}: not found. Check --family, or leave it out to start without a settings file")
    backup = None
    if restore is not None:
        native.check(root, boot)
        administrator = None
    elif administrator is not None:
        if family is not None:
            preflight.family_file(family)
        if backup_folder is not None:
            backup = preflight.backup_folder(backup_folder, folder, root)
        native.check(root, boot)
        administrator = preflight.administrator(*administrator)
    root.mkdir(mode=0o700)
    ready = False
    try:
        with exclusive(root, "install"):
            cutoff.note(root, "installing", folder=str(folder))
            try:
                release = prepare(root, config["https"])
                if restore is not None:
                    restored(root, config, release, restore)
                ready = True
                finish(root, config, family, boot, release, register, administrator, backup, restore)
            finally:
                cutoff.note(root, None)     # an error has its own way back in the guide
    except BaseException:
        # Nothing has been registered or written into the album yet. Move a
        # failed stage aside so the exact same install command is safe to repeat.
        if not ready:
            root.rename(root.with_name(root.name + "-unfinished-" + secrets.token_hex(5)))
        elif restore is not None:
            recovery.say(f"The album is restored in {folder}, but its automatic start is not ready. See docs/Home-service.md, "
                         "Restore a backup. / Альбом відновлено, але автоматичний запуск не готовий.")
        raise


def finish(root, config, family, boot, release, register, administrator, backup, restore):
    """The release is ready: make or open the album with it, then register and start the service."""
    write(root / "config.json", config)
    write(root / "registration.json", {"python": sys._base_executable, "boot": boot})
    shutil.copyfile(release / "scripts/home_service/host.py", root / "host.py")
    setup = root / "initial.json"
    if family is not None:
        shutil.copyfile(family, setup)
    try:
        command = [read(release / "python.json"), "-I", "-B",
                   str(release / "scripts/home_service/runner.py"), "--setup"]
        if administrator is None:
            subprocess.run(command, check=True)
        else:
            # On a private pipe: never in the command line, the environment or a file.
            subprocess.run([*command, "--initial-admin"], check=True,
                           input=json.dumps({"administrator": administrator, "backup": backup}).encode("ascii"))
    finally:
        setup.unlink(missing_ok=True)
    manager = Manager(root)
    manager.request("pause")
    register(root, sys._base_executable, boot)
    try:
        manager.activate(release.name, restore and restore["totals"])
    except BaseException:
        if read(manager.job)["mode"] != "active":
            manager.request("pause")
        raise
