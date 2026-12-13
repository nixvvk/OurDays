"""Synthetic dry run using only positions from the built-in drawn demo."""
import argparse
import json
from pathlib import Path
import numpy as np
from .plan import plan


def make(rows):
    rng = np.random.default_rng(815)
    names = sorted({f["person"] for r in rows for f in r["faces"]})
    basis = np.eye(128, dtype=np.float32)
    vectors = {m: basis[i] for i, m in enumerate(names)}
    photos, hints, readings = [], [], {}
    for row in rows:
        photo = row["photo"]
        named = photo in ("week-1", "week-2", "week-3", "trip-1", "trip-3", "trip-4", "trip-5")
        labels = []
        readings[photo] = []
        for pos in row["faces"]:
            m = pos["person"]
            v = vectors[m] + rng.normal(0, .009, 128)
            if photo == "week-4":
                v = .52 * v + .85 * basis[-1]
            clear = photo != "jump-3"
            point = {k: pos[k] for k in ("x", "y", "size", "width", "height")}
            readings[photo].append(dict(point, usable=clear, strong=clear,
                                          vector=(v / np.linalg.norm(v)).astype(np.float32)))
            if named:
                hints.append(dict(point, person=m, photo=photo))
                labels.append(m)
        photos.append(dict(photo=photo, event=row["event"], year=2026, named=named, names=labels))
    data = dict(interface=1, photos=photos, answers=[], hints=hints,
                people=[dict(id=m, kind='member', automatic=False) for m in names],
                rule=dict(version="stand-in", score=.75, margin=.1, line=.4))
    return data, readings


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("geometry", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    rows = json.loads(args.geometry.read_text(encoding="utf-8"))
    outcome = plan(*make(rows))
    with args.output.open("x", encoding="utf-8") as f:
        json.dump(outcome, f, sort_keys=True)


if __name__ == "__main__":
    main()
