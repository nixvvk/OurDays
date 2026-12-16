"""Standard server setup. Only the installer contacts package and model hosts."""
import argparse
import hashlib
import http.client
import json
import os
import platform
import sysconfig
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
import venv

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import readers
from privacy_worker import CLIP_FILES, CLIP_REVISION, verify_file
from recognition.models import MODELS

LOCK = HERE / "workers.lock"
BASE = HERE.parent / "scripts/home_service/requirements.lock"


def sources():
    for name, size, digest in CLIP_FILES:
        path = ("onnx/" if name.endswith(".onnx") else "") + name
        yield "clip", name, size, digest, (
            f"https://huggingface.co/Xenova/clip-vit-base-patch32/resolve/{CLIP_REVISION}/{path}")
    for repo, name, _, _, digest, limit in MODELS:
        yield "face", name, limit, digest, f"https://huggingface.co/opencv/{repo}/resolve/main/{name}"


class SecureRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not newurl.startswith("https://"):
            raise ValueError("Insecure model redirect")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def asset(cache, name, limit, digest, url, *, offline=False):
    """Reuse complete verified assets only. An interrupted file never becomes a model."""
    path = cache / digest
    if path.is_file() and not path.is_symlink() and path.stat().st_size <= limit:
        try:
            verify_file(path, path.stat().st_size, digest)
            return path
        except ValueError:
            pass
    if offline:
        raise ValueError(f"Missing or damaged offline reader file: {name}")
    readers.say("Downloading", "Завантаження", f" {name}")
    deadline = time.monotonic() + 1800
    fetch = urllib.request.build_opener(SecureRedirect())
    try:
        with tempfile.NamedTemporaryFile(dir=cache, delete=False) as out:
            temp = Path(out.name)
            with fetch.open(url, timeout=30) as response:
                if not response.geturl().startswith("https://"):
                    raise ValueError("Insecure model download")
                # A normal read can wait for an entire buffer on a trickling stream.
                while True:
                    chunk = response.read1(1024 * 1024)
                    if time.monotonic() >= deadline:
                        raise TimeoutError(f"{name} download exceeded 30 minutes")
                    if not chunk:
                        break
                    if out.tell() + len(chunk) > limit:
                        raise ValueError(f"{name} exceeds size limit")
                    out.write(chunk)
        verify_file(temp, temp.stat().st_size, digest)
        os.replace(temp, path)
        return path
    finally:
        if "temp" in locals():
            temp.unlink(missing_ok=True)


def packages(python, lock, cache, *, offline=False, download_only=False):
    wheels = cache / hashlib.sha256(lock.read_bytes()).hexdigest()
    if wheels.is_symlink() or (offline and not wheels.is_dir()):
        raise ValueError("Missing or unsafe wheel folder")
    if not offline:
        wheels.mkdir(exist_ok=True, mode=0o700)
    pip = [python, "-I", "-m", "pip", "--isolated", "--disable-pip-version-check", "--no-input"]
    args = ["--only-binary=:all:", "--require-hashes", "-r", lock]
    # Try the local wheel set before asking PyPI. Both paths verify every hash.
    cmd = [*pip, "install", "--no-index", "--find-links", wheels, *args]
    if offline:
        subprocess.run(cmd, check=True)
        return
    if not download_only and any(wheels.iterdir()) and subprocess.run(cmd, stdout=subprocess.DEVNULL,
                                               stderr=subprocess.DEVNULL).returncode == 0:
        return
    subprocess.run([*pip, "download", "--index-url", "https://pypi.org/simple", "--dest", wheels,
                    *args], check=True)
    if not download_only:
        subprocess.run(cmd, check=True)


def supported(system, cpu, python, release, bits, free_threaded):
    # Intersection of the pinned binary wheel tags in workers.lock.
    if bits != 64 or free_threaded or python not in ((3,12),(3,13),(3,14)):
        return False
    if system == "win32":
        return cpu in ("amd64","x86_64")
    if system == "darwin":
        return release >= (15,) and (cpu == "arm64" or (cpu == "x86_64" and python <= (3,13)))
    return system == "linux" and cpu in ("x86_64","aarch64") and release >= (2,28)


def check_platform():
    cpu = platform.machine().lower()
    version = ""
    if sys.platform == "linux":
        try:
            version = os.confstr("CS_GNU_LIBC_VERSION").split()[-1]
        except (AttributeError, OSError, ValueError, IndexError):
            pass
    elif sys.platform == "darwin":
        version = platform.mac_ver()[0]
    elif sys.platform == "win32":
        cpu = sysconfig.get_platform().lower().removeprefix("win-")
    numbers = tuple(int(v) for v in version.split(".")[:2] if v.isdigit())
    if sys.implementation.name != "cpython" or not supported(
            sys.platform,cpu,sys.version_info[:2],numbers,sys.maxsize.bit_length()+1,
            sysconfig.get_config_var("Py_GIL_DISABLED")):
        raise ValueError("No compatible pinned reader wheels. Use Python 3.12 for the readers, or --manual-readers. "
                         "See SETUP.md for supported computers. / Для зчитувачів виберіть Python 3.12 "
                         "на сумісній системі або --manual-readers.")


def notice():
    readers.say("Local readers, download about 660 MB of models plus Python wheels, about 1.9 GB installed. "
                "NudeNet 3.4.2 has conflicting licence "
                "information (MIT / AGPL-3). Review THIRD-PARTY-NOTICES.md before use. "
                "Use --manual-readers to skip automatic model downloads.",
                "Завантаження моделей — близько 660 МБ плюс пакети Python. Після встановлення — близько 1,9 ГБ. Дані про ліцензію NudeNet 3.4.2 суперечливі "
                "(MIT / AGPL-3). Див. THIRD-PARTY-NOTICES.md. Пропустити — --manual-readers.")
    sys.stdout.flush()
    sys.stderr.flush()


def download(cache):
    notice()
    cache.mkdir(mode=0o700, parents=True, exist_ok=True)
    if cache.is_symlink():
        raise ValueError("Choose a local folder")
    for lock in (BASE, LOCK):
        packages(sys.executable, lock, cache, download_only=True)
    for _, name, limit, digest, url in sources():
        asset(cache, name, limit, digest, url)


def install(base, marker, *, workers_only=False, manual=False, readers_folder=None):
    if not manual:
        notice()
    base.mkdir(mode=0o700, parents=True, exist_ok=True)
    if base.is_symlink() or (os.name != "nt" and (base.stat().st_uid != os.getuid()
                                                or base.stat().st_mode & 0o077)):
        raise ValueError("Use a private reader directory owned by this account")
    offline = readers_folder is not None
    cache = readers_folder if offline else base / "downloads"
    if not offline:
        cache.mkdir(mode=0o700, exist_ok=True)
    if cache.is_symlink() or not cache.is_dir():
        raise ValueError("Choose a reader cache from readers-only")
    if not workers_only:
        packages(sys.executable, BASE, cache, offline=offline)
    if manual:
        readers.say("Manual readers. No model downloads.", "Моделі не завантажено.")
        return
    binary = readers.ocr()
    if not binary:
        readers.guidance()
    files = [(group, name, asset(cache, name, limit, digest, url, offline=offline))
             for group, name, limit, digest, url in sources()]
    # Do not mutate a running worker during update. Reuse an identical, healthy
    # installation on retries or when only the application code changed.
    key = hashlib.sha256(LOCK.read_bytes() + (HERE / "privacy_worker.py").read_bytes()
                         + str(sys.version_info[:2]).encode("ascii")
                         + "".join(p.name for _, _, p in files).encode("ascii")).hexdigest()[:16]
    for root in base.glob(key + "-*"):
        if (root.is_dir() and not root.is_symlink() and (root / ".complete").is_file()
                and readers.probe(root, "privacy") and readers.probe(root, "faces")):
            break
    else:
        root = Path(tempfile.mkdtemp(prefix=key + "-", dir=base))
        try:
            for group, name, src in files:
                folder = root / group
                folder.mkdir(exist_ok=True)
                shutil.copyfile(src, folder / name)
            shutil.copyfile(HERE / "privacy_worker.py", root / "privacy_worker.py")
            venv.EnvBuilder(with_pip=True).create(root / "venv")
            packages(root / "venv" / readers.PYTHON, LOCK, cache, offline=offline)
            for name in ("faces", "privacy"):
                if not readers.probe(root, name):
                    raise ValueError(f"{name} offline self-test failed")
            (root / ".complete").touch()
        except BaseException:
            shutil.rmtree(root, ignore_errors=True)
            raise
    with tempfile.NamedTemporaryFile(dir=marker.parent, delete=False) as f:
        f.write(json.dumps({"directory": str(root), "ocr": binary}).encode("utf-8"))
    os.replace(f.name, marker)
    readers.say("Offline self-tests passed.", "Локальні перевірки пройдено.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers-only", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--manual-readers", action="store_true", help="Install only image support")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--download-only", type=Path)
    mode.add_argument("--readers-folder", type=Path, help="Local wheel and reader files, never download")
    args = parser.parse_args()
    if args.download_only is not None and sys.version_info >= (3, 12):
        try:
            check_platform()
            download(args.download_only.expanduser().resolve())
        except (OSError, ValueError, http.client.HTTPException, subprocess.SubprocessError) as error:
            raise SystemExit(f"Download failed. Retry with the same folder. {error}") from None
        return
    if sys.prefix == sys.base_prefix or sys.version_info < (3, 12):
        raise SystemExit("Run in a Python 3.12+ virtual environment / Потрібне віртуальне середовище Python 3.12+")
    if not args.manual_readers:
        try:
            check_platform()
        except ValueError as error:
            raise SystemExit(str(error)) from None
    try:
        install(Path.home() / ".ourdays-readers", readers.MARKER,
                workers_only=args.workers_only, manual=args.manual_readers, readers_folder=args.readers_folder)
    except (OSError, ValueError, http.client.HTTPException, subprocess.SubprocessError) as error:
        if args.readers_folder:
            raise SystemExit(f"Offline setup stopped ({error}). Refresh the cache using readers-only for "
                             "the same OS, CPU and Python version. / Оновіть локальну копію зчитувачів.") from None
        raise SystemExit(f"Reader setup stopped ({error}). Check network, free space and Python wheels "
                         "(try CPython 3.12). Repeat setup to reuse verified files. "
                         "Налаштування зупинено. Перевірте мережу та місце на диску і повторіть команду.") from None


if __name__ == "__main__":
    main()
