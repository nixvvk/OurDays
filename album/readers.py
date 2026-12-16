"""Reader settings for one album runtime. No network or package manager here."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

HERE = Path(__file__).resolve().parent
MARKER = Path(sys.prefix) / "ourdays-readers.json"
PYTHON = "Scripts/python.exe" if os.name == "nt" else "bin/python"


def say(english, ukrainian, suffix=""):
    """Keep progress readable on legacy Windows pipes without changing the caller's stream."""
    try:
        print(f"{english} / {ukrainian}{suffix}", flush=True)
    except UnicodeEncodeError:
        print((english + suffix).encode("ascii", "backslashreplace").decode("ascii"), flush=True)


def ocr():
    exe = shutil.which("tesseract")
    if not exe:
        return None
    try:
        result = subprocess.check_output([exe, "--list-langs"], timeout=8, stderr=subprocess.STDOUT)
        if b"eng" in result.split():
            return str(Path(exe).resolve())
    except (OSError, subprocess.SubprocessError):
        pass
    return None


def guidance():
    say("OCR unavailable. Install Tesseract with English and run setup again. "
        "Ubuntu: sudo apt install tesseract-ocr tesseract-ocr-eng. "
        "macOS: brew install tesseract. Windows: install Tesseract and add it to PATH.",
        "Немає розпізнавання тексту. Встановіть Tesseract з англійською мовою, "
        "додайте його до PATH і повторіть налаштування.")


OFFLINE = {"HF_HUB_OFFLINE": "1", "HF_HUB_DISABLE_TELEMETRY": "1", "DO_NOT_TRACK": "1"}


def probe(root, kind):
    """Run small synthetic inferences using the actual worker interpreter."""
    try:
        if kind == "privacy":
            script = root / "privacy_worker.py"
            if script.is_symlink() or script.read_bytes() != (HERE / script.name).read_bytes():
                return False
            args = [script, "--self-test", root / "clip"]
        else:
            args = [HERE / "readers.py", "--test-faces", root / "face"]
        return subprocess.run([root / "venv" / PYTHON, "-I", "-B", *args],
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                              env={**os.environ, **OFFLINE}, timeout=75).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def activate(marker=MARKER):
    """Called before opening the album. Preserve unconfigured legacy installations."""
    if not marker.exists():
        return
    os.environ.update(OFFLINE)
    os.environ["OURDAYS_OCR_STATE"] = "missing"
    os.environ.pop("OURDAYS_TESSERACT", None)
    root = None
    try:
        config = json.loads(marker.read_bytes())
        path = Path(config["directory"])
        if path.is_absolute() and "\x00" not in str(path) and not path.is_symlink():
            root = path
            if config.get("ocr") and Path(config["ocr"]).is_absolute() and "\x00" not in config["ocr"]:
                os.environ["OURDAYS_TESSERACT"] = config["ocr"]
                os.environ["OURDAYS_OCR_STATE"] = "configured"
    except (OSError, ValueError, TypeError, KeyError):
        pass
    if os.environ["OURDAYS_OCR_STATE"] == "missing":
        guidance()
    for key in ("OURDAYS_FACE_PYTHON", "OURDAYS_FACE_MODELS", "OURDAYS_PRIVACY_DIR"):
        os.environ.pop(key, None)
    os.environ["OURDAYS_FACE_STATE"] = "failed"
    if root and probe(root, "faces"):
        os.environ["OURDAYS_FACE_STATE"] = "ready"
        os.environ["OURDAYS_FACE_PYTHON"] = str(root / "venv" / PYTHON)
        os.environ["OURDAYS_FACE_MODELS"] = str(root / "face")
    else:
        say("Face reader not ready. Rerun setup.", "Зчитувач облич не готовий. Повторіть налаштування.")
    # Once requested, a missing or broken screening worker must hold uploads.
    if root and probe(root, "privacy"):
        os.environ["OURDAYS_PRIVACY_DIR"] = str(root)
        os.environ["OURDAYS_PRIVACY_STATE"] = "ready"
    else:
        os.environ["OURDAYS_PRIVACY_STATE"] = "failed"
        say("Privacy check not ready. Rerun setup.", "Перевірка приватності не готова. Повторіть налаштування.")


if __name__ == "__main__" and sys.argv[1:2] == ["--test-faces"]:
    sys.path.insert(0, str(HERE))
    from recognition.read import load_model, models
    import numpy as np
    reader = load_model(models(Path(sys.argv[2])))
    reader.extract(np.zeros((320, 320, 3), dtype=np.uint8))
    if reader.encoder.feature(np.zeros((112, 112, 3), dtype=np.uint8)).size != 128:
        raise SystemExit(1)
