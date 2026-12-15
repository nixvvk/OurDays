"""On-demand offline detector subprocess. Only aggregate progress goes to stdout."""
import argparse
import concurrent.futures
import contextlib
import json
import os
import sqlite3
from pathlib import Path
from threading import local

from .pins import VERSION

WORKER = local()


def models(folder):
    from .opencv import SFACE, YUNET, _checked
    paths = (folder / "face_detection_yunet_2023mar.onnx",
             folder / "face_recognition_sface_2021dec.onnx")
    for path, digest in zip(paths, (YUNET, SFACE)):
        _checked(path, digest)
    return paths


def load_model(weights):
    if not hasattr(WORKER, "model"):
        from .opencv import Extractor
        WORKER.model = Extractor(*weights)
        WORKER.model.cv.setNumThreads(1)
    return WORKER.model


class FrameError(Exception):
    """The native reader rejected a particular frame after model setup."""


def picture(path, weights):
    model = load_model(weights)
    # Reading bytes first avoids logging private paths from native decoders.
    import numpy as np
    try:
        image = model.cv.imdecode(np.frombuffer(path.read_bytes(), np.uint8), model.cv.IMREAD_COLOR)
        if image is None:
            raise ValueError('Unreadable picture')
        h, w = image.shape[:2]
        _, readings = model.extract(image)
    except model.cv.error as exc:
        raise FrameError from exc
    return w, h, [dict(x=(x + dx / 2) / w, y=(y + dy / 2) / h, size=max(dx, dy) / max(w, h),
                 width=dx / w, height=dy / h, usable=bool(f.usable()), strong=bool(f.usable(reference=True)),
                 vector=f.vector.astype("<f4").tobytes().hex())
            for f in readings for x, y, dx, dy in (f.box,)
            if 0 <= x + dx / 2 <= w and 0 <= y + dy / 2 <= h]


def run(target, source, weights, workers=2, only=False, reader=picture, partial=False):
    if not 1 <= workers <= 4 or target.is_symlink() or partial and (target.exists() or only):
        raise ValueError
    jobs = {}
    with source.open(encoding="utf-8") as lines:
        for line in lines:
            item = json.loads(line)
            key, stamp = item["photo"], item["stamp"]
            path = Path(item["path"])
            if (not isinstance(key, str) or not key or key in jobs or
                    not isinstance(stamp, str) or not stamp or not path.is_absolute()
                    or path.is_symlink() or path.resolve() == target.resolve()):
                raise ValueError
            jobs[key] = (path, stamp)
    with contextlib.closing(sqlite3.connect(target)) as db:
        target.chmod(0o600)
        db.execute("PRAGMA secure_delete=ON")
        # Commit schema changes, deletions and replacements as one generation.
        # Readers must never see a partially upgraded snapshot.
        db.execute("BEGIN IMMEDIATE")
        db.execute("CREATE TABLE IF NOT EXISTS readings(photo TEXT PRIMARY KEY,stamp TEXT,model TEXT,faces TEXT)")
        columns = {row[1] for row in db.execute("PRAGMA table_info(readings)")}
        for column in ("width", "height"):
            if column not in columns:
                db.execute(f"ALTER TABLE readings ADD COLUMN {column} INTEGER")
        known = {k: (s, v) for k, s, v in db.execute("SELECT photo,stamp,model FROM readings")}
        dirty = [k for k, (_, s) in jobs.items() if known.get(k) != (s, VERSION)]
        remove = set(dirty)
        if only:
            remove.update(known.keys() - jobs.keys())
        db.executemany("DELETE FROM readings WHERE photo=?", ((k,) for k in remove))
        counts = {"read": 0, "of": len(dirty), "faces": 0, "failed": 0}

        def one(k):
            path, stamp = jobs[k]
            if partial and reader is picture:
                load_model(weights)  # a failed installation fails the job, not every photo
            try:
                before = path.stat()
                # Bound retries for a native failure on one unchanged picture.
                # Missing models, I/O and process failures still fail the portion.
                for attempt in range(3):
                    try:
                        width, height, values = reader(path, weights)
                        if any(type(n) is not int or n <= 0 for n in (width, height)):
                            raise ValueError
                        break
                    except FrameError:
                        if not partial:
                            raise
                        if attempt < 2:
                            continue
                        width, height, values = None, None, []
                    except ValueError:
                        if not partial:
                            raise
                        width, height, values = None, None, []
                        break
                after = path.stat()
                if (before.st_size, before.st_mtime_ns) != (after.st_size, after.st_mtime_ns):
                    raise ValueError
                return k, stamp, width, height, len(values), json.dumps(values, allow_nan=False)
            except (MemoryError, ImportError):
                raise
            except Exception:
                # A temporary read error or unavailable detector must be retried.
                return None

        with concurrent.futures.ThreadPoolExecutor(workers) as pool:
            for start in range(0, len(dirty), 128):
                for result in pool.map(one, dirty[start:start + 128]):
                    counts["read"] += 1
                    if result is None:
                        if partial:
                            db.rollback()
                            return 3
                        counts["failed"] += 1
                        continue
                    k, stamp, width, height, n, data = result
                    if width is None:
                        counts["failed"] += 1
                    db.execute("INSERT INTO readings(photo,stamp,model,faces,width,height) VALUES(?,?,?,?,?,?)",
                               (k, stamp, VERSION, data, width, height))
                    counts["faces"] += n
                print(json.dumps(counts), flush=True)
        if not dirty:
            print(json.dumps(counts), flush=True)
        if counts["failed"] and not partial:
            db.rollback()
            return 3
        db.commit()
        return 0


def main():
    parser = argparse.ArgumentParser()
    for arg in ("list", "faces", "models"):
        parser.add_argument("--" + arg, type=Path, required=True)
    parser.add_argument("--workers", type=int, default=2)
    parser.add_argument("--partial", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()
    if hasattr(os, "nice"):
        with contextlib.suppress(OSError):
            os.nice(10)
    os.umask(0o077)
    try:
        weights = models(args.models)
    except (OSError, ValueError):
        return 2
    try:
        return run(args.faces, args.list, weights, args.workers, partial=args.partial)
    except (Exception, KeyboardInterrupt):
        return 3


if __name__ == "__main__":
    raise SystemExit(main())
