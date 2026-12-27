#!/usr/bin/env python3
"""Measure the album's document and screenshot check on a photo folder or an album copy.

    python3 scripts/count-documents.py /path/to/folder-or-album-copy
    python3 scripts/count-documents.py /path/to/folder --readers ~/.ourdays-readers/<env>
    python3 scripts/count-documents.py /path/to/folder --json

Reads images locally, changes nothing, sends nothing, and prints ONLY aggregate counts per
verdict and deciding reason. Never prints file paths, filenames, folder names, dates or OCR text.
"""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import time

from PIL import Image, ImageOps

ROOT = Path(__file__).resolve().parents[1]
ALBUM = ROOT / "album"
sys.path.insert(0, str(ALBUM))
sys.path.insert(0, str(ALBUM / "hosting"))

import readers
from hosting import document_scores, screening, uploads

FORMATS = {".jpg", ".jpeg", ".png", ".heic", ".heif", ".webp"}


def discover_screening(explicit=None):
    """Find a local privacy_worker.py, its Python and its CLIP model directory without network calls."""
    candidates = []
    if explicit:
        base = Path(explicit).expanduser().resolve()
        candidates.extend([base, base / "privacy"])
    else:
        marker = Path(sys.prefix) / "ourdays-readers.json"
        if marker.is_file() and not marker.is_symlink():
            try:
                info = json.loads(marker.read_text(encoding="utf-8"))
                env_dir = Path(info["directory"])
                candidates.extend([env_dir, env_dir / "privacy"])
            except (OSError, KeyError, ValueError):
                pass
        home_readers = Path.home() / ".ourdays-readers"
        if home_readers.is_dir() and not home_readers.is_symlink():
            dirs = sorted(
                (p for p in home_readers.iterdir() if p.is_dir() and not p.is_symlink() and p.name != "downloads"),
                key=lambda p: p.stat().st_mtime,
                reverse=True,
            )
            for d in dirs:
                candidates.extend([d, d / "privacy"])

    py_rel = "Scripts/python.exe" if os.name == "nt" else "bin/python"
    for cand in candidates:
        if not cand.is_dir() or cand.is_symlink():
            continue
        clip = cand / "clip"
        if not (clip / "vision_model.onnx").is_file():
            continue
        worker = cand / "privacy_worker.py"
        if not worker.is_file():
            worker = ALBUM / "privacy_worker.py"
        py = None
        for p in (cand / "venv" / py_rel, cand / py_rel, Path(sys.executable)):
            if p.is_file():
                py = p
                break
        if py and worker.is_file():
            return py, worker, clip
    return None


class LocalVision:
    """Persistent local privacy_worker.py --scores-v1 subprocess. Offline only."""

    def __init__(self, py, worker, clip_dir):
        env = {**os.environ, **readers.OFFLINE, "ORT_DISABLE_TELEMETRY": "1"}
        self.proc = subprocess.Popen(
            [str(py), "-I", "-B", str(worker), "--scores-v1", str(clip_dir)],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            env=env,
        )

    def score(self, jpeg_bytes):
        req = os.urandom(16)
        self.proc.stdin.write(struct.pack("!I", len(jpeg_bytes)) + req + jpeg_bytes)
        self.proc.stdin.flush()
        raw = self.proc.stdout.readline()
        if not raw:
            raise RuntimeError("Screening worker exited unexpectedly")
        values, id_card = screening.decode(raw, req, include_id=True)
        return {**values, **({"id_card": id_card} if id_card is not None else {})}

    def close(self):
        if self.proc.poll() is None:
            try:
                self.proc.stdin.close()
            except OSError:
                pass
            try:
                self.proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self.proc.kill()


def is_album_copy(target):
    return (target / "album.sqlite3").is_file() or (target / "uploads" / "images").is_dir()


def collect_targets(target):
    """Return (kind, list of (full_path, original_path_or_None)) without following symlinks."""
    if is_album_copy(target):
        pairs = []
        img_dir = target / "uploads" / "images"
        orig_dir = target / "uploads" / "originals"
        originals = {}
        if orig_dir.is_dir() and not orig_dir.is_symlink():
            for p in orig_dir.iterdir():
                if not p.is_symlink() and p.is_file():
                    originals[p.stem] = p
        if img_dir.is_dir() and not img_dir.is_symlink():
            for p in sorted(img_dir.iterdir()):
                if not p.is_symlink() and p.is_file() and p.name.endswith("-full.jpg"):
                    ident = p.name[:-9]
                    pairs.append((p, originals.get(ident)))
        return "album_copy", pairs

    files = []
    for root, dirs, names in os.walk(target, followlinks=False):
        dirs[:] = sorted(d for d in dirs if not d.startswith(".") and not (Path(root) / d).is_symlink())
        for name in sorted(names):
            p = Path(root) / name
            if p.is_symlink() or not p.is_file():
                continue
            if p.suffix.lower() in FORMATS:
                files.append((p, p))
    return "folder", files


def classify_reason(features, page, capture, verdict):
    """Return (primary_reason, list_of_all_fired_triggers) using only document_scores rules."""
    page_trigs = []
    if features.get("mrz"):
        page_trigs.append("mrz")
    if features.get("bank"):
        page_trigs.append("bank")
    if features.get("identity"):
        page_trigs.append("identity")
    if features.get("dense"):
        page_trigs.append("dense")
    if features.get("fields", 0) >= 2:
        groups = [g for g in ("billing", "travel", "medical") if features.get(g)]
        page_trigs.append("fields:" + "+".join(groups) if groups else "fields")

    paper = features.get("paper", 0.0)
    screen = features.get("screen", 0.0)

    # Support both current starter rule and proposed B2* constants if present on document_scores
    if "id_card" in features and hasattr(document_scores, "ID_CARD_HOLD"):
        if features["id_card"] >= document_scores.ID_CARD_HOLD:
            page_trigs.append("id_card")
        if paper >= document_scores.PAPER_HOLD:
            page_trigs.append("paper_high")
        elif (hasattr(document_scores, "PAPER_ID_HOLD") and hasattr(document_scores, "ID_CARD_PAPER_HOLD")
              and paper >= document_scores.PAPER_ID_HOLD
              and features["id_card"] >= document_scores.ID_CARD_PAPER_HOLD):
            page_trigs.append("paper+id_card")
        elif paper >= document_scores.PAPER_MID and document_scores.mid_ocr_match(features):
            page_trigs.append("paper_mid+ocr")
    else:
        if paper >= 0.50:
            page_trigs.append("paper")
        base_page = max(
            0.9 if features.get("dense") or features.get("fields", 0) >= 2 else 0.02,
            0.14 if features.get("ocr") == 0 else 0,
            0.88 if paper >= 0.50 else 0,
            0.24 * min(1, features.get("lines", 0) / 12) + 0.23 * min(1, features.get("words", 0) / 60),
            paper,
        )
        if (features.get("ocr") == 1 and "paper" in features and base_page < 0.80
                and document_scores.logistic(document_scores._PAGE_START, document_scores.features(features)) >= 0.5):
            page_trigs.append("page_start")

    cap_trigs = []
    if features.get("marker"):
        cap_trigs.append("marker")
    if features.get("bar"):
        cap_trigs.append("bar")
    if features.get("screenshot"):
        cap_trigs.append("screenshot")
    screen_cut = getattr(document_scores, "SCREEN_HOLD", 0.80) if "id_card" in features else 0.80
    if screen >= screen_cut:
        cap_trigs.append("screen")
    clock_cut = getattr(document_scores, "SCREEN_CLOCK_HOLD", None)
    if "id_card" in features and clock_cut is not None and features.get("clock") and screen >= clock_cut:
        cap_trigs.append("clock+screen")
    text_cut = getattr(document_scores, "SCREEN_TEXT_HOLD", None)
    text_words = getattr(document_scores, "SCREEN_TEXT_WORDS", None)
    if ("id_card" in features and text_cut is not None and text_words is not None
            and screen >= text_cut and features.get("words_all", 0) >= text_words):
        cap_trigs.append("screen+text")

    if verdict == "document":
        primary = page_trigs[0] if page_trigs else "page_other"
        return f"document:{primary}", page_trigs + cap_trigs
    if verdict == "screenshot":
        primary = cap_trigs[0] if cap_trigs else "capture_other"
        return f"screenshot:{primary}", cap_trigs + page_trigs
    if verdict == "question":
        if page >= capture:
            if features.get("id_card", 0.0) >= 0.20:
                return "question:id_card", []
            if paper >= 0.20:
                return "question:paper", []
            return "question:ocr_text", []
        if features.get("clock"):
            return "question:clock", []
        if screen >= 0.20:
            return "question:screen", []
        return "question:other", []
    return "clear", []


def prepare_and_ocr(item, tmp_dir, use_ocr, is_album):
    """Prepare display-sized JPEG (matching uploads.py) and run local OCR + geometry checks."""
    idx, (src_path, orig_path) = item
    try:
        marker = False
        if orig_path is not None and orig_path.is_file():
            with Image.open(orig_path) as orig:
                marker = bool(uploads.capture_marker(orig, orig_path.name))
        if is_album:
            full_path = src_path
            with Image.open(full_path) as im:
                w, h = im.size
            full_bytes = full_path.read_bytes()
            cleanup = False
        else:
            with Image.open(src_path) as orig:
                if getattr(orig, "n_frames", 1) > 1 and orig.format not in ("HEIF", "MPO"):
                    return None
                if orig.format == "MPO":
                    orig.seek(0)
                profile = orig.info.get("icc_profile")
                im = ImageOps.exif_transpose(orig).convert("RGB")
                im.load()
            im = uploads.screen_rgb(im, profile)
            w, h = im.size
            resized = im.copy()
            resized.thumbnail((2000, 2000), Image.Resampling.LANCZOS)
            clean = Image.new("RGB", resized.size)
            clean.paste(resized)
            full_path = tmp_dir / f"img_{idx:06d}.jpg"
            clean.save(full_path, "JPEG", quality=84, optimize=True, exif=b"", icc_profile=None)
            full_bytes = full_path.read_bytes()
            cleanup = True

        ratio = max(w, h) / max(1, min(w, h))
        features = {
            "marker": int(marker),
            "ocr": int(bool(use_ocr) and not marker),
            "ratio": ratio,
            "bar": int(h > w and 2.13 <= ratio <= 2.20 and uploads.bottom_bar(full_path)),
        }
        if use_ocr and not marker:
            uploads.ocr(full_path, "eng", features=features)
        if cleanup:
            full_path.unlink(missing_ok=True)
        return features, full_bytes
    except Exception:
        return None


def measure(target, *, readers_dir=None, use_vision=True, use_ocr=True, workers=4, vision_fn=None, rule="proposed"):
    target = Path(target).expanduser().resolve()
    if not target.is_dir():
        raise ValueError("Target must be an existing directory")
    kind, items = collect_targets(target)
    ocr_exe = readers.ocr() if use_ocr else None
    ocr_active = bool(ocr_exe)

    vision = None
    if vision_fn is None and use_vision:
        found = discover_screening(readers_dir)
        if found:
            vision = LocalVision(*found)
            vision_fn = vision.score

    verdicts = Counter()
    reasons = Counter()
    triggers = Counter()
    unreadable = 0
    checked = 0
    saw_id_head = False
    t0 = time.monotonic()

    try:
        with tempfile.TemporaryDirectory(prefix="ourdays-count-") as td:
            td_path = Path(td)
            is_alb = kind == "album_copy"
            work = ((i, pair) for i, pair in enumerate(items, 1))
            with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
                for res in pool.map(lambda it: prepare_and_ocr(it, td_path, ocr_active, is_alb), work):
                    if res is None:
                        unreadable += 1
                        continue
                    features, full_bytes = res
                    if vision_fn is not None:
                        try:
                            vscores = vision_fn(full_bytes)
                            for key in ("paper", "screen", "id_card"):
                                if key in vscores and vscores[key] is not None:
                                    if key == "id_card" and rule == "legacy":
                                        continue
                                    features[key] = float(vscores[key])
                                    if key == "id_card":
                                        saw_id_head = True
                        except Exception:
                            pass
                    page, capture = document_scores.probabilities(features, {})
                    verdict = document_scores.verdict(features, {})
                    primary, all_trigs = classify_reason(features, page, capture, verdict)
                    verdicts[verdict] += 1
                    reasons[primary] += 1
                    for t in all_trigs:
                        triggers[t] += 1
                    checked += 1
    finally:
        if vision is not None:
            vision.close()

    return {
        "source": kind,
        "ocr": ocr_active,
        "vision": vision_fn is not None,
        "idHead": saw_id_head,
        "checked": checked,
        "unreadable": unreadable,
        "seconds": round(time.monotonic() - t0, 2),
        "verdicts": {k: verdicts.get(k, 0) for k in ("document", "screenshot", "question", "clear")},
        "reasons": dict(sorted(reasons.items(), key=lambda kv: (-kv[1], kv[0]))),
        "triggers": dict(sorted(triggers.items(), key=lambda kv: (-kv[1], kv[0]))),
    }


def format_report(summary):
    total = summary["checked"]
    lines = [
        f"Source: {summary['source']} | Checked: {total} | Unreadable: {summary['unreadable']} | Time: {summary['seconds']}s",
        f"Readers: OCR={'on' if summary['ocr'] else 'off'}, CLIP={'on' if summary['vision'] else 'off'}, ID head={'on' if summary['idHead'] else 'off'}",
        "",
        "Verdicts:",
    ]
    for k in ("document", "screenshot", "question", "clear"):
        n = summary["verdicts"][k]
        pct = (100.0 * n / total) if total else 0.0
        lines.append(f"  {k:12s} {n:6d}  ({pct:5.1f}%)")
    lines.append("")
    lines.append("Deciding reasons:")
    for k, n in summary["reasons"].items():
        pct = (100.0 * n / total) if total else 0.0
        lines.append(f"  {k:28s} {n:6d}  ({pct:5.1f}%)")
    if summary["triggers"]:
        lines.append("")
        lines.append("All triggers on held photos (a photo can match more than one):")
        for k, n in summary["triggers"].items():
            lines.append(f"  {k:28s} {n:6d}")
    return "\n".join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Count document/screenshot check verdicts by reason on a photo folder or album copy. Prints counts only."
    )
    parser.add_argument("target", help="Folder of photos or copy of an album folder (never modified)")
    parser.add_argument("--readers", help="Path to reader environment or privacy folder (optional)")
    parser.add_argument("--no-vision", action="store_true", help="Skip CLIP visual screening")
    parser.add_argument("--no-ocr", action="store_true", help="Skip Tesseract OCR")
    parser.add_argument("--workers", type=int, default=4, help="Parallel OCR workers (default: 4)")
    parser.add_argument("--rule", choices=("proposed", "legacy"), default="proposed",
                        help="Rule to measure: proposed (B2*, default) or legacy (previous starter limits)")
    parser.add_argument("--json", action="store_true", help="Print aggregate counts as JSON")
    args = parser.parse_args(argv)
    summary = measure(
        args.target,
        readers_dir=args.readers,
        use_vision=not args.no_vision,
        use_ocr=not args.no_ocr,
        workers=args.workers,
        rule=args.rule,
    )
    if args.json:
        print(json.dumps(summary, indent=2, sort_keys=False))
    else:
        print(format_report(summary))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
