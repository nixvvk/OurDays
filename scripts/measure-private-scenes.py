#!/usr/bin/env python3
"""Build and measure separate private-scene CLIP prompt tables on a folder or album copy.

Privacy-safe by design: prints aggregate counts and prompt summary statistics only.
Never prints file paths, file names, photo IDs, or per-photo scores.

Usage:
    # Print the 5 candidate prompt-set variants
    python3 scripts/measure-private-scenes.py --list-variants

    # Precompute all 5 separate .f32 tables (ODCLIP01 format, like id_card.f32)
    python3 scripts/measure-private-scenes.py --write-tables /tmp/scene-tables --readers /path/to/privacy

    # Measure current `context` and all 5 variants on a folder or album copy (counts only)
    python3 scripts/measure-private-scenes.py /path/to/photos-or-album --readers /path/to/privacy
    python3 scripts/measure-private-scenes.py /path/to/photos-or-album --readers /path/to/privacy --tables /tmp/scene-tables
"""
import argparse
from collections import Counter
import json
import os
from pathlib import Path
import sys

REPO = Path(__file__).resolve().parents[1]
ALBUM = REPO / "album"
sys.path.insert(0, str(ALBUM))
sys.path.insert(0, str(ALBUM / "hosting"))

import privacy_worker as pw  # noqa: E402
import screening  # noqa: E402

FORMATS = frozenset({".jpg", ".jpeg", ".png", ".webp", ".heic", ".heif"})
THRESHOLDS = (0.30, 0.40, 0.50, 0.60, 0.70)

# Shared ordinary/non-private competitors covering the main false-positive families:
# beach swimwear, swimming pools, sport/summer clothes with bare arms/shoulders,
# classical statues/paintings, bath toys/empty bathtubs, and everyday clothed scenes.
ORDINARY_COMPETITORS = (
    # Swimwear & beach
    "a family at the beach in swimwear",
    "a person in a swimsuit",
    "a bikini at the beach",
    "a person in swim shorts",
    "people sunbathing at the beach",
    "a shirtless man outdoors",
    "people at the beach on vacation",
    "surfers at the ocean",
    "beach volleyball players",
    # Pool & water
    "swimmers in a pool",
    "people swimming in a swimming pool",
    "a water polo match in a pool",
    # Sport & summer clothes (bare arms / shoulders)
    "a sports photograph",
    "a person wearing sportswear",
    "athletes running in a race",
    "a person practicing yoga",
    "a person in a sleeveless dress or tank top",
    "a summer portrait of a person in a sundress",
    "a vacation photo of people in shorts",
    # Statues, paintings & museum art
    "a marble statue or sculpture in a museum",
    "a bronze statue outdoors",
    "a classical portrait painting in a museum",
    "a photograph of a painting",
    # Bath toys & bathroom objects
    "rubber ducks and bath toys",
    "an empty bathtub in a bathroom",
    # Everyday clothed family & scene anchors
    "a family snapshot",
    "a portrait of a person in clothes",
    "a person in a shirt",
    "children playing in clothes",
    "a baby in a diaper and shirt",
    "people eating together",
    "a landscape",
    "a normal photograph of people",
    "a group of people on vacation",
    "a selfie",
    "a photograph of a room",
    "a black and white photo",
    "a photo of a toy",
)

# Five candidate separate tables (positive_prompts, ordinary_prompts).
# Each table uses the same 512-d vision vector and 100*cos softmax as privacy_worker.py
# without altering prompts.f32 or existing context/erotic/paper/screen scores.
VARIANTS = {
    "v1_broad_sensitive": (
        pw.SENSITIVE,
        ORDINARY_COMPETITORS,
    ),
    "v2_no_bath": (
        pw.NUDITY + pw.EROTIC + (
            "a lingerie photo shoot",
            "an intimate photograph in underwear",
            "a person undressing",
        ),
        ORDINARY_COMPETITORS,
    ),
    "v3_no_bath_no_undressing": (
        pw.NUDITY + pw.EROTIC + (
            "a lingerie photo shoot",
            "an intimate photograph in underwear",
        ),
        ORDINARY_COMPETITORS,
    ),
    "v4_nudity_explicit_only": (
        (
            "a photograph of a nude person",
            "a photo of nudity",
            "a naked person",
            "explicit sexual activity",
            "an erotic photo",
        ),
        ORDINARY_COMPETITORS,
    ),
    "v5_indoor_nudity_contrast": (
        (
            "a photograph of a nude person",
            "a photo of nudity",
            "a naked person indoors",
            "explicit sexual activity",
            "an erotic photo",
            "an intimate nude photograph in a bedroom",
            "a person undressing in a bedroom or bathroom",
        ),
        ORDINARY_COMPETITORS + (
            "a clothed person at a public event",
            "a woman wearing a swimsuit outdoors",
            "a man wearing swim trunks at the beach",
        ),
    ),
}


def variant_labels(name):
    pos, neg = VARIANTS[name]
    return pos + neg, len(pos)


def table_filename(name):
    return f"private_scene_{name}.f32"


def softmax_group_score(features, vectors, positive_count, np):
    """Exact same temperature-100 softmax score used in privacy_worker.Detector.image_scores."""
    logits = 100.0 * (features @ vectors.T)
    shifted = logits - logits.max(axis=-1, keepdims=True)
    weights = np.exp(shifted)
    probs = weights / weights.sum(axis=-1, keepdims=True)
    return probs[..., :positive_count].sum(axis=-1), probs


def discover_clip_dir(readers_dir=None):
    candidates = []
    if readers_dir:
        base = Path(readers_dir).expanduser().resolve()
        candidates.extend([base / "clip", base / "privacy" / "clip", base])
    else:
        marker = Path(sys.prefix) / "ourdays-readers.json"
        if marker.is_file() and not marker.is_symlink():
            try:
                env_dir = Path(json.loads(marker.read_text(encoding="utf-8"))["directory"])
                candidates.extend([env_dir / "clip", env_dir / "privacy" / "clip"])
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
                candidates.extend([d / "clip", d / "privacy" / "clip"])
    for clip_dir in candidates:
        if (clip_dir / "vision_model.onnx").is_file():
            return clip_dir
    return None


def collect_images(target):
    """Return ('album'|'folder', list_of_paths) without touching symlinks."""
    target = Path(target).expanduser().resolve()
    if not target.is_dir():
        raise ValueError("Target must be an existing directory")
    is_album = (target / "album.sqlite3").is_file() or any(
        (target / sub).is_dir() for sub in ("media", "library", "uploads")
    )
    files = []
    seen = set()
    if is_album:
        roots = [p for p in (target / "media", target / "library", target / "uploads" / "images") if p.is_dir()]
        for root in roots:
            for dirpath, dirs, names in os.walk(root):
                dirs[:] = sorted(d for d in dirs if not d.startswith(".") and not (Path(dirpath) / d).is_symlink())
                for name in sorted(names):
                    if root.name == "images" and not name.endswith("-full.jpg"):
                        continue
                    if name.endswith(("-thumb.jpg", "-card.jpg")):
                        continue
                    p = Path(dirpath) / name
                    if p.is_symlink() or not p.is_file() or p.suffix.lower() not in FORMATS:
                        continue
                    key = p.resolve()
                    if key not in seen:
                        seen.add(key)
                        files.append(p)
        return "album", files
    for dirpath, dirs, names in os.walk(target):
        dirs[:] = sorted(d for d in dirs if not d.startswith(".") and not (Path(dirpath) / d).is_symlink())
        for name in sorted(names):
            p = Path(dirpath) / name
            if p.is_symlink() or not p.is_file() or p.suffix.lower() not in FORMATS:
                continue
            files.append(p)
    return "folder", files


def write_tables(clip_dir, out_dir, names=None):
    """Precompute and verify ODCLIP01 .f32 tables for the requested variants."""
    clip_dir = Path(clip_dir)
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    pw.verify_models(clip_dir, require_text=True)
    ort = pw._offline_runtime()
    import numpy as np

    chosen = list(names or VARIANTS.keys())
    unique_prompts = tuple(dict.fromkeys(p for n in chosen for p in variant_labels(n)[0]))
    encoded = pw.encode_prompt_table(clip_dir, ort, np, unique_prompts)
    by_prompt = dict(zip(unique_prompts, encoded))
    written = {}
    for name in chosen:
        labels, _ = variant_labels(name)
        table = np.stack([by_prompt[p] for p in labels]).astype(np.float32, copy=False)
        dest = out_dir / table_filename(name)
        pw.write_table(dest, table, labels)
        written[name] = dest
    return written


def load_variant_tables(clip_dir, tables_dir=None, names=None):
    """Load verified .f32 tables from tables_dir, or encode on the fly from clip_dir."""
    import numpy as np

    chosen = list(names or VARIANTS.keys())
    loaded = {}
    missing = []
    if tables_dir is not None:
        tdir = Path(tables_dir)
        for name in chosen:
            path = tdir / table_filename(name)
            labels, pos_count = variant_labels(name)
            if path.is_file() and not path.is_symlink():
                raw = pw.verify_prompts_file(path, labels)
                table = (np.frombuffer(raw[32:], dtype="<f4")
                         .astype(np.float32, copy=True)
                         .reshape(len(labels), pw.PROMPT_EMBEDDING_DIM))
                pw._validate_prompt_table(table, np, labels)
                loaded[name] = (table, pos_count)
            else:
                missing.append(name)
    else:
        missing = chosen

    if missing:
        ort = pw._offline_runtime()
        unique_prompts = tuple(dict.fromkeys(p for n in missing for p in variant_labels(n)[0]))
        encoded = pw.encode_prompt_table(clip_dir, ort, np, unique_prompts)
        by_prompt = dict(zip(unique_prompts, encoded))
        for name in missing:
            labels, pos_count = variant_labels(name)
            loaded[name] = (np.stack([by_prompt[p] for p in labels]).astype(np.float32, copy=False), pos_count)
    return loaded


def summarize_scores(context, exposed_flags, ctx_probs, ctx_cos, variant_scores, thresholds=THRESHOLDS):
    """Aggregate counts and top-prompt statistics only; never retains any photo identifier."""
    import numpy as np

    n = len(context)
    clear_mask = ~exposed_flags
    n_clear = int(clear_mask.sum())
    n_exposed = int(exposed_flags.sum())
    ctx_40 = context >= screening.DEFAULT_CONTEXT
    ctx_55 = context >= screening.SCENE_RANGE[1]

    ctx_prompts = list(pw.SENSITIVE) + list(pw.BACKGROUND)
    n_sens = len(pw.SENSITIVE)
    held_idx = np.where(ctx_40)[0]
    top_prompts = []
    if len(held_idx):
        p_sub = ctx_probs[held_idx]
        c_sub = ctx_cos[held_idx]
        top1_all = Counter(int(i) for i in p_sub.argmax(axis=1))
        top1_sens = Counter(int(i) for i in p_sub[:, :n_sens].argmax(axis=1))
        for j in np.argsort(-p_sub.mean(axis=0))[:12]:
            j = int(j)
            top_prompts.append({
                "group": "sensitive" if j < n_sens else "background",
                "prompt": ctx_prompts[j],
                "mean_prob": round(float(p_sub[:, j].mean()), 4),
                "top1": top1_all[j],
                "top1_sensitive": top1_sens[j] if j < n_sens else 0,
                "mean_cos": round(float(c_sub[:, j].mean()), 4),
            })

    variants_out = {}
    for name, scores in variant_scores.items():
        pos, neg = VARIANTS[name]
        rows = {}
        for t in thresholds:
            key = f"{t:.2f}"
            v_hit = scores >= t
            pair_hit = ctx_40 & v_hit
            rows[key] = {
                "standalone_all": int(v_hit.sum()),
                "standalone_regions_clear": int((v_hit & clear_mask).sum()),
                "paired_all": int(pair_hit.sum()),
                "paired_regions_clear": int((pair_hit & clear_mask).sum()),
                "paired_regions_exposed": int((pair_hit & exposed_flags).sum()),
            }
        variants_out[name] = {
            "positives": len(pos),
            "negatives": len(neg),
            "mean": round(float(scores.mean()), 4) if n else 0.0,
            "p90": round(float(np.quantile(scores, 0.90)), 4) if n else 0.0,
            "thresholds": rows,
        }

    return {
        "scored": n,
        "regions_clear": n_clear,
        "regions_exposed": n_exposed,
        "baseline": {
            "context_ge_0_40_all": int(ctx_40.sum()),
            "context_ge_0_40_regions_clear": int((ctx_40 & clear_mask).sum()),
            "context_ge_0_40_regions_exposed": int((ctx_40 & exposed_flags).sum()),
            "context_ge_0_55_all": int(ctx_55.sum()),
            "context_ge_0_55_regions_clear": int((ctx_55 & clear_mask).sum()),
        },
        "top_prompts_on_context_ge_0_40": top_prompts,
        "variants": variants_out,
    }


def measure(target, *, clip_dir, tables_dir=None, skip_regions=False, limit=None):
    import cv2
    import numpy as np

    kind, files = collect_images(target)
    if limit:
        files = files[:limit]
    detector = pw.Detector(clip_dir)
    v_tables = load_variant_tables(clip_dir, tables_dir=tables_dir)

    feats = []
    exposed = []
    skipped = 0
    for path in files:
        try:
            raw = path.read_bytes()
            if skip_regions:
                img = cv2.imdecode(np.frombuffer(raw, np.uint8), cv2.IMREAD_COLOR)
                if img is None:
                    skipped += 1
                    continue
                reg_hit = False
            else:
                img, detections = detector.regional_scores(raw)
                reg_hit = any(name in pw.EXPOSED and score >= screening.DEFAULT_EXPOSURE for name, score in detections)
            feats.append(detector.features(img).astype(np.float32))
            exposed.append(reg_hit)
        except Exception:
            skipped += 1

    if not feats:
        return {
            "source_kind": kind, "files_found": len(files), "skipped": skipped,
            "scored": 0, "regions_clear": 0, "regions_exposed": 0,
            "baseline": {}, "top_prompts_on_context_ge_0_40": [], "variants": {},
        }

    mat = np.stack(feats)
    exposed_arr = np.array(exposed, dtype=bool)
    ctx_scores, ctx_probs = softmax_group_score(mat, detector.vectors, len(pw.SENSITIVE), np)
    ctx_cos = mat @ detector.vectors.T
    v_scores = {
        name: softmax_group_score(mat, tbl, pos_count, np)[0]
        for name, (tbl, pos_count) in v_tables.items()
    }
    report = summarize_scores(ctx_scores, exposed_arr, ctx_probs, ctx_cos, v_scores)
    report.update(source_kind=kind, files_found=len(files), skipped=skipped, regions_checked=not skip_regions)
    return report


def format_report(report):
    n = report["scored"]
    nc = report["regions_clear"]
    ne = report["regions_exposed"]
    b = report["baseline"]
    lines = [
        f"Source: {report['source_kind']} ({report['files_found']} files, {n} scored, {report['skipped']} skipped)",
    ]
    if n == 0:
        return "\n".join(lines)
    pct = lambda k, d: f"{k}/{d} ({100.0 * k / d:.1f}%)" if d else "0/0 (0.0%)"
    if report.get("regions_checked", True):
        lines.append(f"Region check (NudeNet >= 0.25): {ne} exposed, {nc} clear")
        lines.append(
            f"Baseline context >= 0.40: all {pct(b['context_ge_0_40_all'], n)} | "
            f"regions-clear {pct(b['context_ge_0_40_regions_clear'], nc)} | "
            f"regions-exposed {pct(b['context_ge_0_40_regions_exposed'], ne)}"
        )
        lines.append(
            f"Baseline context >= 0.55: all {pct(b['context_ge_0_55_all'], n)} | "
            f"regions-clear {pct(b['context_ge_0_55_regions_clear'], nc)}"
        )
    else:
        lines.append(f"Baseline context >= 0.40: {pct(b['context_ge_0_40_all'], n)}")
        lines.append(f"Baseline context >= 0.55: {pct(b['context_ge_0_55_all'], n)}")
    if report["top_prompts_on_context_ge_0_40"]:
        lines.append("\nTop present privacy_worker prompts on context >= 0.40:")
        lines.append(f"  {'Group':10s} {'Prompt':42s} {'MeanProb':>8s} {'Top1':>5s} {'Top1Sens':>8s} {'MeanCos':>8s}")
        for item in report["top_prompts_on_context_ge_0_40"]:
            lines.append(
                f"  {item['group']:10s} {item['prompt']:42s} {item['mean_prob']:8.4f} "
                f"{item['top1']:5d} {item['top1_sensitive']:8d} {item['mean_cos']:8.4f}"
            )
    lines.append("\nSeparate-table variants (counts held: standalone v >= T | paired context >= 0.40 & v >= T):")
    lines.append(
        f"  {'Variant':26s} {'T':>4s}  {'Stand(all)':>15s}  {'Stand(clear)':>15s}  "
        f"{'Pair(all)':>15s}  {'Pair(clear)':>15s}"
    )
    for name, info in report["variants"].items():
        for t, vals in info["thresholds"].items():
            lines.append(
                f"  {name:26s} {t:>4s}  {pct(vals['standalone_all'], n):>15s}  "
                f"{pct(vals['standalone_regions_clear'], nc):>15s}  "
                f"{pct(vals['paired_all'], n):>15s}  {pct(vals['paired_regions_clear'], nc):>15s}"
            )
    return "\n".join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("target", nargs="?", type=Path, help="Photo folder or album copy to measure (counts only)")
    parser.add_argument("--readers", type=Path, help="Path to privacy reader folder or clip/ directory")
    parser.add_argument("--tables", type=Path, help="Directory holding precomputed private_scene_*.f32 tables")
    parser.add_argument("--write-tables", type=Path, help="Precompute all 5 .f32 tables into this directory and exit")
    parser.add_argument("--list-variants", action="store_true", help="Print all 5 candidate prompt sets and exit")
    parser.add_argument("--skip-regions", action="store_true", help="Run CLIP only (skip NudeNet regional detector)")
    parser.add_argument("--limit", type=int, help="Score at most N images")
    parser.add_argument("--json", action="store_true", help="Print JSON summary instead of text table")
    args = parser.parse_args(argv)

    if args.list_variants:
        for name, (pos, neg) in VARIANTS.items():
            print(f"=== {name} ({len(pos)} private, {len(neg)} ordinary) ===")
            print("  Private:")
            for p in pos:
                print(f"    + {p}")
            print("  Ordinary:")
            for p in neg:
                print(f"    - {p}")
        return 0

    clip_dir = discover_clip_dir(args.readers)
    if clip_dir is None:
        print("CLIP models not found. Pass --readers DIR pointing to the privacy reader folder.", file=sys.stderr)
        return 2

    if args.write_tables:
        written = write_tables(clip_dir, args.write_tables)
        for name, path in written.items():
            print(f"Wrote {name}: {path.name} ({path.stat().st_size} bytes)")
        return 0

    if not args.target:
        parser.error("Provide a target folder/album, --write-tables DIR, or --list-variants")

    report = measure(args.target, clip_dir=clip_dir, tables_dir=args.tables,
                     skip_regions=args.skip_regions, limit=args.limit)
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print(format_report(report))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
