"""Standard server setup. Only the installer contacts package and model hosts."""
import argparse
import hashlib
import http.client
import json
import os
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


def asset(cache, name, limit, digest, url):
    """Reuse complete verified assets only. An interrupted file never becomes a model."""
    path = cache / digest
    if path.is_file() and not path.is_symlink() and path.stat().st_size <= limit:
        try:
            verify_file(path, path.stat().st_size, digest)
            return path
        except ValueError:
            pass
    readers.say("Downloading", "Завантаження", f" {name}")
    deadline = time.monotonic() + 1800
    fetch = urllib.request.build_opener(SecureRedirect())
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
    finally:
        if "temp" in locals():
            temp.unlink(missing_ok=True)


def packages(python, lock, cache):
    wheels = cache / hashlib.sha256(lock.read_bytes()).hexdigest()
    wheels.mkdir(exist_ok=True, mode=0o700)
    pip = [python, "-I", "-m", "pip", "--isolated", "--disable-pip-version-check", "--no-input"]
    args = ["--only-binary=:all:", "--require-hashes", "-r", lock]
    # Try the local wheel set before asking PyPI. Both paths verify every hash.
    cmd = [*pip, "install", "--no-index", "--find-links", wheels, *args]
    if any(wheels.iterdir()) and subprocess.run(cmd, stdout=subprocess.DEVNULL,
                                               stderr=subprocess.DEVNULL).returncode == 0:
        return
    subprocess.run([*pip, "download", "--index-url", "https://pypi.org/simple", "--dest", wheels,
                    *args], check=True)
    subprocess.run(cmd, check=True)


def install(base, marker, *, workers_only=False, manual=False):
    base.mkdir(mode=0o700, parents=True, exist_ok=True)
    if base.is_symlink() or (os.name != "nt" and (base.stat().st_uid != os.getuid()
                                                or base.stat().st_mode & 0o077)):
        raise ValueError("Use a private reader directory owned by this account")
    cache = base / "downloads"
    cache.mkdir(mode=0o700, exist_ok=True)
    if not workers_only:
        packages(sys.executable, BASE, cache)
    if manual:
        readers.say("Manual readers. No model downloads.", "Моделі не завантажено.")
        return
    readers.say("Local readers, about 660 MB plus Python wheels. See THIRD-PARTY-NOTICES.md. "
        "NudeNet 3.4.2 terms unclear (MIT / AGPL-3).",
        "Локальні моделі, приблизно 660 МБ. Умови NudeNet неясні.")
    binary = readers.ocr()
    if not binary:
        readers.guidance()
    ffmpeg = readers.video()
    if not ffmpeg:
        readers.video_guidance()
    files = [(group, name, asset(cache, name, limit, digest, url))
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
            clip_sources = {name: src for group, name, src in files if group == "clip"}
            for group, name, src in files:
                if group == "clip" and name in ("text_model.onnx", "tokenizer.json"):
                    continue
                folder = root / group
                folder.mkdir(exist_ok=True)
                shutil.copyfile(src, folder / name)
            shutil.copyfile(HERE / "privacy_worker.py", root / "privacy_worker.py")
            venv.EnvBuilder(with_pip=True).create(root / "venv")
            packages(root / "venv" / readers.PYTHON, LOCK, cache)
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
    args = parser.parse_args()
    if sys.prefix == sys.base_prefix or sys.version_info < (3, 12):
        raise SystemExit("Run in a Python 3.12+ virtual environment / Потрібне віртуальне середовище Python 3.12+")
    try:
        install(Path.home() / ".ourdays-readers", readers.MARKER,
                workers_only=args.workers_only, manual=args.manual_readers)
    except (OSError, ValueError, http.client.HTTPException, subprocess.SubprocessError) as error:
        raise SystemExit(f"Reader setup stopped ({error}). Check network, free space and Python wheels "
                         "(try CPython 3.12). Repeat setup to reuse verified files. "
                         "Налаштування зупинено. Перевірте мережу та місце на диску і повторіть команду.") from None


if __name__ == "__main__":
    main()
