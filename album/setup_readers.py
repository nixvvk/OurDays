"""Standard server setup. Only the installer contacts package and model hosts."""
import argparse
import hashlib
import http.client
import importlib.util
import json
import os
from pathlib import Path
import platform
import shlex
import shutil
import ssl
import subprocess
import sys
import sysconfig
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
import venv

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import readers
from privacy_worker import CLIP_FILES, CLIP_REVISION, verify_file
from recognition.models import MODELS, https_context

LOCK = HERE / "workers.lock"
BASE = HERE.parent / "scripts/home_service/requirements.lock"
PYTHONS = (3, 12), (3, 13), (3, 14)
MIB = 1024 * 1024
BASE_WHEELS_BYTES = 24 * MIB
BASE_INSTALL_BYTES = 64 * MIB
WORKER_WHEELS_BYTES = 140 * MIB
WORKER_ENV_BYTES = 450 * MIB
HEADROOM_BYTES = 64 * MIB


def supported(system, cpu, python, release, bits, free_threaded):
    """Where every pinned package of workers.lock has a wheel. Check this again when a pin changes; ONNX Runtime and
    OpenCV set the limits. The album itself also runs elsewhere, with --manual-readers."""
    if bits != 64 or free_threaded or python not in PYTHONS:
        return False
    if system == "win32":
        return cpu in ("amd64", "x86_64")
    if system == "darwin":
        return release >= (15,) and (cpu == "arm64" or (cpu == "x86_64" and python <= (3, 13)))
    return system == "linux" and cpu in ("x86_64", "aarch64") and release >= (2, 28)


def other_python(versions):
    """The start of a command for the newest of these versions on this computer, or None. Nothing is installed."""
    if sys.platform == "win32":
        try:
            listed = subprocess.run(["py", "--list"], capture_output=True, text=True, encoding="utf-8", errors="replace",
                                    timeout=20).stdout
        except (OSError, subprocess.SubprocessError):
            return None
        tags = {line.split()[0].removeprefix("-V:").removeprefix("-") for line in listed.splitlines() if line.strip()}
        return next((["py", f"-3.{minor}"] for _, minor in reversed(versions)
                     if tags & {f"3.{minor}", f"3.{minor}-64", f"3.{minor}[-64]"}), None)
    return next(([f"python3.{minor}"] for _, minor in reversed(versions) if shutil.which(f"python3.{minor}")), None)


def linux_python_package(versions):
    """Distro install command for a matching Python, only when the system's own packages actually offer it."""
    if not sys.platform.startswith("linux"):
        return None
    english = {**os.environ, "LC_ALL": "C"}     # apt-cache translates the word "Candidate"
    if shutil.which("apt-cache"):
        for _, minor in reversed(versions):
            pkg, venv_pkg = f"python3.{minor}", f"python3.{minor}-venv"
            try:
                out = subprocess.run(["apt-cache", "policy", pkg, venv_pkg], capture_output=True, text=True,
                                     encoding="utf-8", errors="replace", timeout=8, env=english).stdout
            except (OSError, subprocess.SubprocessError):
                return None
            candidates = [line.split(":", 1)[1].strip() for line in out.splitlines() if line.strip().startswith("Candidate:")]
            if len(candidates) == 2 and all(c and c != "(none)" for c in candidates):
                return f"sudo apt install {pkg} {venv_pkg}"
        return None
    if shutil.which("dnf"):
        for _, minor in reversed(versions):
            pkg = f"python3.{minor}"
            try:
                res = subprocess.run(["dnf", "-q", "-C", "list", "--available", pkg], capture_output=True, text=True,
                                     encoding="utf-8", errors="replace", timeout=8, env=english)
            except (OSError, subprocess.SubprocessError):
                return None
            if res.returncode == 0 and any(line.startswith(pkg + ".") or line.startswith(pkg + " ") for line in res.stdout.splitlines()):
                return f"sudo dnf install {pkg}"
        return None
    return None


def wrong_python(versions, *, manual_hint=True):
    """What to do when only the Python version is wrong: the same command, ready to copy, or where to get a Python."""
    names = [f"{major}.{minor}" for major, minor in versions]
    running, last = "{}.{}".format(*sys.version_info), names.pop()
    wanted, needed = (f"{', '.join(names)} {word} {last}" if names else last for word in ("or", "або"))
    english = f"This is Python {running}. The readers need {wanted}."
    ukrainian = f"Це Python {running}. Зчитувачам потрібен {needed}."
    other = other_python(versions)
    if not other:
        if sys.platform.startswith("linux"):
            pkg_cmd = linux_python_package(versions)
            if pkg_cmd:
                english += f" Install it with `{pkg_cmd}` and run this command again with it."
                ukrainian += f" Встановіть його командою `{pkg_cmd}` і повторіть цю команду з ним."
            else:
                span = (f"{versions[0][0]}.{versions[0][1]} to {versions[-1][0]}.{versions[-1][1]}"
                        if len(versions) > 1 else wanted)
                uk_span = (f"{versions[0][0]}.{versions[0][1]}–{versions[-1][0]}.{versions[-1][1]}"
                           if len(versions) > 1 else needed)
                english += f" Install Python {span} with your system's package manager and run this command again with it."
                ukrainian += f" Встановіть Python {uk_span} через менеджер пакетів вашої системи і повторіть цю команду з ним."
        else:
            english += " Install one from https://www.python.org/downloads/ and run this command again with it."
            ukrainian += " Встановіть його з https://www.python.org/downloads/ і повторіть цю команду з ним."
    else:
        quoted = subprocess.list2cmdline if sys.platform == "win32" else shlex.join
        if sys.prefix != sys.base_prefix:
            # The environment belongs to the wrong Python: it has to be made again first.
            command = quoted([*other, "-m", "venv", "--clear", sys.prefix])
            english += " Make the environment again with this command, then repeat the last one:"
            ukrainian += " Створіть середовище заново цією командою, а потім повторіть попередню:"
        else:
            command = quoted([*other, *sys.orig_argv[1:]])
            english += " Run this instead:"
            ukrainian += " Виконайте натомість:"
        ukrainian += f"\n\n    {command}\n"
    if not manual_hint:
        return f"{english}\n{ukrainian}"
    return (f"{english}\n{ukrainian}\nOr add --manual-readers to provide the readers yourself. "
            "/ Або додайте --manual-readers, щоб надати зчитувачі самостійно.")


def check_platform():
    cpu = platform.machine().lower()
    version = ""
    if sys.platform == "linux":
        version = platform.libc_ver()[1] if platform.libc_ver()[0] == "glibc" else ""
    elif sys.platform == "darwin":
        version = platform.mac_ver()[0]
    elif sys.platform == "win32":
        # The interpreter decides which wheels fit, not the processor: x64 Python also runs on ARM.
        cpu = sysconfig.get_platform().lower().removeprefix("win-")
    release = tuple(int(part) for part in version.split(".")[:2] if part.isdigit())
    def fits(python):
        return sys.implementation.name == "cpython" and supported(
            sys.platform, cpu, python, release, sys.maxsize.bit_length() + 1,
            bool(sysconfig.get_config_var("Py_GIL_DISABLED")))
    if not fits(tuple(sys.version_info[:2])):
        others = [python for python in PYTHONS if fits(python)]
        if others:
            raise ValueError(wrong_python(others))
        raise ValueError("The local readers have no packages for this computer or this kind of Python. Use 64-bit CPython 3.12 on a "
                         "system named in SETUP.md, or add --manual-readers. / Для цього комп’ютера або такого Python "
                         "немає пакетів зчитувачів. Скористайтеся 64-бітним CPython 3.12 або додайте --manual-readers.")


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


class Untrusted(ValueError):
    """The certificate of a download was refused. The text says the one thing to do."""

    def __init__(self, url, error, certificates):
        host = urllib.parse.urlsplit(url).hostname
        if error.verify_code in (9, 10):                # not valid yet, or expired
            todo = ("Set the right date and time on this computer, then repeat this command.",
                    "Встановіть на цьому комп’ютері правильну дату й час і повторіть цю команду.")
        elif certificates:
            todo = ("A virus scanner or a company network probably reads the traffic: set SSL_CERT_FILE to its certificate file "
                    "(PEM), then repeat this command.",
                    "Імовірно, трафік читає антивірус або мережа компанії: вкажіть у SSL_CERT_FILE файл її сертифіката (PEM) "
                    "і повторіть цю команду.")
        elif sys.platform == "darwin":
            script = "/Applications/Python {}.{}/Install Certificates.command".format(*sys.version_info)
            todo = (f'Open "{script}", then repeat this command.', f"Відкрийте «{script}» і повторіть цю команду.")
        else:
            todo = ("Install the certificates of this system (often the package ca-certificates), then repeat this command.",
                    "Встановіть сертифікати цієї системи (часто це пакет ca-certificates) і повторіть цю команду.")
        super().__init__(f"The certificate of {host} could not be checked. {todo[0]}\n"
                         f"Не вдалося перевірити сертифікат {host}. {todo[1]}")


class NoSpace(ValueError):
    """Not enough free disk space for the files still missing."""


def verified_asset(cache, limit, digest):
    path = cache / digest
    if path.is_file() and not path.is_symlink() and path.stat().st_size <= limit:
        try:
            verify_file(path, path.stat().st_size, digest)
            return path
        except ValueError:
            pass
    return None


def existing_wheels(cache, lock):
    wheels = cache / hashlib.sha256(lock.read_bytes()).hexdigest()
    if not wheels.is_dir() or wheels.is_symlink():
        return 0
    return sum(p.stat().st_size for p in wheels.glob("*.whl") if p.is_file() and not p.is_symlink())


def check_free_space(*reservations):
    """Each reservation is (folder, bytes_needed). Folders on the same disk are summed; 0-byte needs are skipped."""
    totals = {}
    for folder, need in reservations:
        if need <= 0:
            continue
        parent = next((p for p in (folder, *folder.parents) if p.exists()), None)
        if not parent or not parent.is_dir():
            continue
        disk = parent.stat().st_dev
        totals[disk] = (folder, parent, need + (totals[disk][2] if disk in totals else 0))
    for folder, parent, need in totals.values():
        required = need + HEADROOM_BYTES
        if shutil.disk_usage(parent).free < required:
            mib = (required + MIB - 1) // MIB
            raise NoSpace(f"Free at least {mib} MiB on the disk of {folder}, then repeat this command. "
                          f"/ Звільніть щонайменше {mib} МіБ на диску {folder} і повторіть команду.")


def missing_download_bytes(cache, items):
    need = max(0, BASE_WHEELS_BYTES - existing_wheels(cache, BASE))
    need += max(0, WORKER_WHEELS_BYTES - existing_wheels(cache, LOCK))
    for _, _, limit, digest, _ in items:
        if not verified_asset(cache, limit, digest):
            need += limit
    return need


def missing_install_bytes(base, cache, items, *, workers_only=False, manual=False, offline=False):
    """Bytes still needed on base's disk and sys.prefix's disk, counting only what is not already complete."""
    base_need, prefix_need = 0, 0
    if not workers_only:
        if not offline:
            base_need += max(0, BASE_WHEELS_BYTES - existing_wheels(cache, BASE))
        if not (importlib.util.find_spec("PIL") and importlib.util.find_spec("pillow_heif")):
            prefix_need += BASE_INSTALL_BYTES
    if manual:
        return base_need, prefix_need
    if not offline:
        for _, _, limit, digest, _ in items:
            if not verified_asset(cache, limit, digest):
                base_need += limit
    key = installation_key(digest for _, _, _, digest, _ in items)
    has_env = base.is_dir() and any(
        p.is_dir() and not p.is_symlink() and (p / ".complete").is_file() for p in base.glob(key + "-*")
    )
    if not has_env:
        if not offline:
            base_need += max(0, WORKER_WHEELS_BYTES - existing_wheels(cache, LOCK))
        runtime_models = sum(
            limit for group, name, limit, _, _ in items
            if not (group == "clip" and name in ("text_model.onnx", "tokenizer.json"))
        )
        base_need += WORKER_ENV_BYTES + runtime_models
    return base_need, prefix_need


def asset(cache, name, limit, digest, url, *, offline=False):
    """Reuse complete verified assets only. An interrupted file never becomes a model."""
    found = verified_asset(cache, limit, digest)
    if found is not None:
        return found
    path = cache / digest
    if offline:
        raise ValueError(f"{name} is missing or damaged in the reader folder")
    readers.say("Downloading", "Завантаження", f" {name}")
    deadline = time.monotonic() + 1800
    context = https_context()
    fetch = urllib.request.build_opener(SecureRedirect(), urllib.request.HTTPSHandler(context=context))
    progress_min = 4 * 1024 * 1024
    progress_step = 50 * 1024 * 1024
    try:
        with tempfile.NamedTemporaryFile(dir=cache, delete=False) as out:
            temp = Path(out.name)
            with fetch.open(url, timeout=30) as response:
                if not response.geturl().startswith("https://"):
                    raise ValueError("Insecure model download")
                headers = getattr(response, "headers", None)
                raw_total = headers.get("Content-Length") if headers else None
                expected_total = int(raw_total) if raw_total and raw_total.isdigit() else 0
                if expected_total > limit:
                    raise ValueError(f"{name} exceeds size limit")
                next_quarter = 25
                next_bytes = progress_step
                # A normal read can wait for an entire buffer on a trickling stream.
                while True:
                    chunk = response.read1(1024 * 1024)
                    if time.monotonic() >= deadline:
                        raise TimeoutError(f"{name} download exceeded 30 minutes")
                    if not chunk:
                        break
                    written = out.tell() + len(chunk)
                    if written > limit:
                        raise ValueError(f"{name} exceeds size limit")
                    out.write(chunk)
                    if expected_total >= progress_min:
                        pct = (written * 100) // expected_total
                        if pct >= next_quarter:
                            mb_done = written / (1024 * 1024)
                            mb_all = expected_total / (1024 * 1024)
                            readers.say(
                                "Downloaded", "Завантажено",
                                f" {name}: {min(100, (pct // 25) * 25)}% ({mb_done:.0f}/{mb_all:.0f} MB)",
                            )
                            next_quarter = ((pct // 25) + 1) * 25
                    elif expected_total == 0 and written >= next_bytes:
                        mb_done = written / (1024 * 1024)
                        readers.say("Downloaded", "Завантажено", f" {name}: {mb_done:.0f} MB")
                        next_bytes = ((written // progress_step) + 1) * progress_step
        verify_file(temp, temp.stat().st_size, digest)
        os.replace(temp, path)
        return path
    except urllib.error.URLError as error:
        if isinstance(error.reason, ssl.SSLCertVerificationError):
            raise Untrusted(url, error.reason, context.cert_store_stats()["x509"]) from None
        raise
    finally:
        if "temp" in locals():
            temp.unlink(missing_ok=True)


def packages(python, lock, cache, *, offline=False, download_only=False):
    wheels = cache / hashlib.sha256(lock.read_bytes()).hexdigest()
    if wheels.is_symlink() or (offline and not wheels.is_dir()):
        raise ValueError("The reader folder has no packages for this version of Our Days")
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


def notice():
    readers.say("Local readers: about 660 MB of models plus Python packages to download, about 1.9 GB installed. "
                "See THIRD-PARTY-NOTICES.md. NudeNet 3.4.2 terms unclear (MIT / AGPL-3). "
                "--manual-readers skips them.",
                "Локальні зчитувачі: близько 660 МБ моделей і пакети Python, після встановлення близько 1,9 ГБ. "
                "Умови NudeNet неясні. Пропустити: --manual-readers.")


def download(cache):
    """Fill `cache` for a later installation on the same kind of computer. Installs and activates nothing."""
    items = list(sources())
    need = missing_download_bytes(cache, items)
    check_free_space((cache, need))
    if need > 0:
        notice()
    cache.mkdir(mode=0o700, parents=True, exist_ok=True)
    for lock in (BASE, LOCK):
        packages(sys.executable, lock, cache, download_only=True)
    for _, name, limit, digest, url in items:
        asset(cache, name, limit, digest, url)


def installation_key(digests):
    """Which readers belong to this code and this Python: the first part of their folder's name."""
    return hashlib.sha256(LOCK.read_bytes() + (HERE / "privacy_worker.py").read_bytes()
                          + str(sys.version_info[:2]).encode("ascii") + "".join(digests).encode("ascii")).hexdigest()[:16]


def install(base, marker, *, workers_only=False, manual=False, readers_folder=None):
    base.mkdir(mode=0o700, parents=True, exist_ok=True)
    if base.is_symlink() or (os.name != "nt" and (base.stat().st_uid != os.getuid()
                                                or base.stat().st_mode & 0o077)):
        raise ValueError("Use a private reader directory owned by this account")
    offline = readers_folder is not None
    cache = readers_folder if offline else base / "downloads"
    items = [] if manual else list(sources())
    base_need, prefix_need = missing_install_bytes(
        base, cache, items, workers_only=workers_only, manual=manual, offline=offline
    )
    check_free_space((base, base_need), (Path(sys.prefix), prefix_need))
    if not offline:
        cache.mkdir(mode=0o700, exist_ok=True)
    if not workers_only:
        packages(sys.executable, BASE, cache, offline=offline)
    if manual:
        readers.say("Manual readers. No model downloads.", "Моделі не завантажено.")
        return
    # Do not mutate a running worker during update. Reuse an identical, healthy
    # installation on retries or when only the application code changed.
    key = installation_key(digest for _, _, _, digest, _ in items)
    existing = None
    if base.is_dir():
        for candidate in base.glob(key + "-*"):
            if (candidate.is_dir() and not candidate.is_symlink() and (candidate / ".complete").is_file()
                    and readers.probe(candidate, "privacy") and readers.probe(candidate, "faces")):
                existing = candidate
                break
    will_download = not offline and existing is None and (
        any(not verified_asset(cache, limit, digest) for _, _, limit, digest, _ in items)
        or not existing_wheels(cache, LOCK)
    )
    if will_download:
        notice()
    binary = readers.ocr()
    if not binary:
        readers.guidance()
    ffmpeg = readers.video()
    if existing is not None and not offline:
        root = existing
    else:
        files = [(group, name, asset(cache, name, limit, digest, url, offline=offline))
                 for group, name, limit, digest, url in items]
        root = existing
    if root is None:
        root = Path(tempfile.mkdtemp(prefix=key + "-", dir=base))
        try:
            clip_sources = {name: src for group, name, src in files if group == "clip"}
            for group, name, src in files:
                if group == "clip" and name in ("text_model.onnx", "tokenizer.json"):
                    continue
                folder = root / group
                folder.mkdir(exist_ok=True)
                shutil.copyfile(src, folder / name)
            shutil.copyfile(HERE / "privacy_worker.py", root / "privacy_worker.py")
            venv.EnvBuilder(with_pip=True).create(root / "venv")
            packages(root / "venv" / readers.PYTHON, LOCK, cache, offline=offline)
            if {"text_model.onnx", "vision_model.onnx", "tokenizer.json"}.issubset(clip_sources):
                stage = root / ".clip-stage"
                stage.mkdir(mode=0o700)
                try:
                    for name, src in clip_sources.items():
                        dest = stage / name
                        try:
                            os.link(src, dest)
                        except OSError:
                            shutil.copyfile(src, dest)
                    try:
                        proc = subprocess.run(
                            [root / "venv" / readers.PYTHON, "-I", "-B", root / "privacy_worker.py",
                             "--precompute", root / "clip" / "prompts.f32", stage],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                            env={**os.environ, **readers.OFFLINE}, timeout=120, check=True,
                        )
                    except subprocess.SubprocessError as err:
                        raise ValueError("privacy prompt precompute failed") from err
                    if isinstance(getattr(proc, "returncode", 0), int) and proc.returncode != 0:
                        raise ValueError("privacy prompt precompute failed")
                finally:
                    shutil.rmtree(stage)
            for name in ("faces", "privacy"):
                if not readers.probe(root, name):
                    raise ValueError(f"{name} offline self-test failed")
            (root / ".complete").touch()
        except BaseException:
            shutil.rmtree(root, ignore_errors=True)
            raise
    with tempfile.NamedTemporaryFile(dir=marker.parent, delete=False) as f:
        f.write(json.dumps({"directory": str(root), "ocr": binary, "ffmpeg": ffmpeg}).encode("utf-8"))
    os.replace(f.name, marker)
    readers.say("Offline self-tests passed.", "Локальні перевірки пройдено.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers-only", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--manual-readers", action="store_true", help="Install only image support")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--download-only", type=Path, metavar="DIR", help="only save the verified files in DIR")
    mode.add_argument("--readers-folder", type=Path, metavar="DIR", help="use the files saved in DIR, never download")
    args = parser.parse_args()
    if args.download_only is not None:
        try:
            check_platform()
            download(args.download_only.expanduser().resolve())
        except (Untrusted, NoSpace) as error:
            raise SystemExit(str(error)) from None
        except (OSError, ValueError, http.client.HTTPException, subprocess.SubprocessError) as error:
            raise SystemExit(f"Download stopped ({error}). Repeat with the same folder to keep verified files. "
                             "/ Завантаження зупинено. Повторіть з тією самою текою.") from None
        return
    if sys.prefix == sys.base_prefix:
        raise SystemExit("Run in a Python 3.12+ virtual environment / Потрібне віртуальне середовище Python 3.12+")
    try:
        if not args.manual_readers:
            check_platform()
        elif sys.version_info < (3, 12):
            raise ValueError(wrong_python(PYTHONS, manual_hint=False))
    except ValueError as error:
        raise SystemExit(str(error)) from None
    try:
        install(Path.home() / ".ourdays-readers", readers.MARKER, workers_only=args.workers_only,
                manual=args.manual_readers,
                readers_folder=args.readers_folder.expanduser().resolve() if args.readers_folder else None)
    except (Untrusted, NoSpace) as error:
        raise SystemExit(str(error)) from None
    except (OSError, ValueError, http.client.HTTPException, subprocess.SubprocessError) as error:
        if args.readers_folder:
            raise SystemExit(f"Offline setup stopped ({error}). Fill the folder again with readers-only on the same kind "
                             "of computer and Python version. / Оновіть теку командою readers-only.") from None
        raise SystemExit(f"Reader setup stopped ({error}). Check network, free space and Python wheels "
                         "(try CPython 3.12). Repeat setup to reuse verified files. "
                         "Налаштування зупинено. Перевірте мережу та місце на диску і повторіть команду.") from None


if __name__ == "__main__":
    main()
