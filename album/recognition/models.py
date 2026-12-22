"""Verify local model weights. Network access requires an explicit --fetch."""
import argparse
import hashlib
import os
import ssl
import tempfile
import urllib.request
from pathlib import Path

from .pins import YUNET, SFACE

MODELS = (
    ("face_detection_yunet", "face_detection_yunet_2023mar.onnx", "233 kB", "MIT", YUNET, 300_000),
    ("face_recognition_sface", "face_recognition_sface_2021dec.onnx", "38.7 MB", "Apache-2.0", SFACE, 40_000_000),
)


def https_context():
    """Checks every certificate. A Python that has no certificate list of its own gets the one of its pip: Python from
    python.org has none on a Mac until somebody opens its "Install Certificates.command"."""
    context = ssl.create_default_context()
    folder = ssl.get_default_verify_paths().capath      # OpenSSL reads this one only when it needs a certificate
    if not context.cert_store_stats()["x509"] and not (folder and os.listdir(folder)):
        try:
            from pip._vendor import certifi
            context.load_verify_locations(cafile=certifi.where())
        except (ImportError, OSError):
            pass                                        # the download then fails, and the setup says what to do
    return context


def check(folder, fetch=False):
    for repo, filename, size, license_id, expected, limit in MODELS:
        url = f"https://huggingface.co/opencv/{repo}/resolve/main/{filename}"
        print(filename, size, license_id, url, expected, flush=True)
    for repo, filename, size, license_id, expected, limit in MODELS:
        path = folder / filename
        if path.is_symlink():
            raise ValueError
        if path.exists():
            if path.stat().st_size > limit or hashlib.sha256(path.read_bytes()).hexdigest() != expected:
                raise ValueError
            continue
        if not fetch:
            raise FileNotFoundError
        folder.mkdir(parents=True, mode=0o700, exist_ok=True)
        url = f"https://huggingface.co/opencv/{repo}/resolve/main/{filename}"
        with urllib.request.urlopen(url, timeout=90, context=https_context()) as response:
            if not response.geturl().startswith("https://"):
                raise ValueError
            binary = response.read(limit + 1)
        if len(binary) > limit or hashlib.sha256(binary).hexdigest() != expected:
            raise ValueError
        with tempfile.NamedTemporaryFile(dir=folder, delete=False) as tmp:
            name = Path(tmp.name)
            try:
                tmp.write(binary)
                tmp.close()
                os.link(name, path)
            finally:
                name.unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--models", required=True, type=Path)
    parser.add_argument("--fetch", action="store_true")
    args = parser.parse_args()
    try:
        check(args.models, args.fetch)
    except (OSError, ValueError):
        print("Model unavailable or checksum mismatch. Existing files are unchanged.")
        return 2
    print("Both checksums verified.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
