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
        "Ubuntu/Debian: sudo apt install tesseract-ocr tesseract-ocr-eng. "
        "Fedora: sudo dnf install tesseract tesseract-langpack-eng. "
        "macOS: brew install tesseract. Windows: install Tesseract and add it to PATH.",
        "Немає розпізнавання тексту. Встановіть Tesseract з англійською мовою, "
        "додайте його до PATH і повторіть налаштування.")


PARTS = {
    "ffprobe": ("ffprobe", "ffprobe"),
    "h264-decode": ("reading H.264 video", "читання відео H.264"),
    "h264-encode": ("making H.264 video", "створення відео H.264"),
    "hevc-decode": ("reading HEVC video from phones", "читання відео HEVC з телефонів"),
    "aac-encode": ("making AAC sound", "створення звуку AAC"),
    "zscale": ("zscale", "zscale"),
    "tonemap": ("tonemap", "tonemap"),
}


def video():
    """Say what the ffmpeg of this computer can do. Return the path to record, or None when none runs.
    Optional: without it the album installs and works for photos."""
    # Here and not at the top: the face self-test runs this file isolated, without the album's folder on its path.
    from hosting import ffmpeg_tools
    result = ffmpeg_tools.choose()
    video_guidance(result)
    return None if "ffmpeg" in result["missing"] else result["ffmpeg"]


def video_guidance(result):
    missing = result["missing"]
    english, ukrainian = (", ".join(PARTS[m][n] for m in missing if m in PARTS) for n in (0, 1))
    if result["state"] == "ready":
        say("Video: ffmpeg is ready.", "Відео: ffmpeg готовий.")
    elif result["state"] == "no-hdr":
        say(f"Video: ffmpeg works, but this build cannot turn HDR video into normal colours (missing: {english}).",
            f"Відео: ffmpeg працює, але ця збірка не перетворює HDR-відео на звичайні кольори (бракує: {ukrainian}).")
    elif not result["ffmpeg"]:
        say("Video: ffmpeg was not found. The album works for photos. Highlight videos and adding music need ffmpeg.",
            "Відео: ffmpeg не знайдено. Альбом працює для фото. Для відео з добірок і додавання музики потрібен ffmpeg.")
    elif "ffmpeg" in missing:
        say("Video: ffmpeg is installed but does not run. The album works for photos. Install ffmpeg again.",
            "Відео: ffmpeg встановлено, але він не запускається. Альбом працює для фото. Встановіть ffmpeg ще раз.")
    else:
        say(f"Video: this ffmpeg is not enough for family videos (missing: {english}). The album works for photos.",
            f"Відео: цього ffmpeg замало для сімейних відео (бракує: {ukrainian}). Альбом працює для фото.")
    if result["h264Encoders"]:
        offered, works = ", ".join(result["h264Encoders"]), ", ".join(result["h264Works"])
        say(f"H.264 encoders in this build: {offered}. Working here: {works or 'none'}.",
            f"Кодувальники H.264 у цій збірці: {offered}. Працюють тут: {works or 'жоден'}.")
    if "ffmpeg" not in missing and "libx264" not in result["h264Works"]:
        say("Saving highlights as videos needs the libx264 encoder, which does not work in this build.",
            "Щоб зберігати добірки як відео, потрібен кодувальник libx264, а в цій збірці він не працює.")
    if missing:
        say("To get everything, install this ffmpeg and run setup again.",
            "Щоб мати все, встановіть такий ffmpeg і повторіть налаштування.",
            " macOS: brew install ffmpeg-full. Ubuntu/Debian: sudo apt install ffmpeg. "
            "Fedora: enable RPM Fusion and run sudo dnf install ffmpeg (ffmpeg-free lacks HEVC and libx264). "
            "Windows: winget install Gyan.FFmpeg.")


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
    os.environ.pop("OURDAYS_FFMPEG", None)
    root = None
    try:
        config = json.loads(marker.read_bytes())
        path = Path(config["directory"])
        if path.is_absolute() and "\x00" not in str(path) and not path.is_symlink():
            root = path
            if config.get("ocr") and Path(config["ocr"]).is_absolute() and "\x00" not in config["ocr"]:
                os.environ["OURDAYS_TESSERACT"] = config["ocr"]
                os.environ["OURDAYS_OCR_STATE"] = "configured"
            if config.get("ffmpeg") and Path(config["ffmpeg"]).is_absolute() and "\x00" not in config["ffmpeg"]:
                os.environ["OURDAYS_FFMPEG"] = config["ffmpeg"]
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
