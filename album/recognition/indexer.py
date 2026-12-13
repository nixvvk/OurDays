"""Private, offline face index. Only the local worker loads OpenCV and NumPy."""
import hashlib
import multiprocessing
import os
import sqlite3
import time
from contextlib import closing
from pathlib import Path

import numpy as np

from .opencv import Extractor

VERSION = "sface-2021dec-yunet-2023mar-v1"
SCHEMA = """
CREATE TABLE IF NOT EXISTS meta(version TEXT PRIMARY KEY, generation TEXT);
CREATE TABLE IF NOT EXISTS image(photo TEXT PRIMARY KEY, stamp TEXT, detections INTEGER);
CREATE TABLE IF NOT EXISTS face(
 id INTEGER PRIMARY KEY, photo TEXT NOT NULL REFERENCES image(photo) ON DELETE CASCADE,
 x REAL, y REAL, w REAL, h REAL, strong INTEGER, vector BLOB, cluster INTEGER);
CREATE INDEX IF NOT EXISTS face_photo ON face(photo);
CREATE TABLE IF NOT EXISTS edge(
 query INTEGER REFERENCES face(id) ON DELETE CASCADE,
 ref INTEGER REFERENCES face(id) ON DELETE CASCADE,
 score REAL NOT NULL, PRIMARY KEY(query,ref)) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS by_ref ON edge(ref);
"""


def stamp(path):
    stat = Path(path).stat()
    return f"{stat.st_size}-{stat.st_mtime_ns}"


def initialize(detector, recognizer):
    global extractor
    extractor = Extractor(detector, recognizer)
    extractor.cv.setNumThreads(1)


def process(job):
    photo, path, version = job
    try:
        # Decode an upright BGR image. Never save a crop or log a path.
        image = extractor.cv.imread(str(path))
        height, width = image.shape[:2]
        _, faces = extractor.extract(image)
        records = []
        for i, face in enumerate(faces):
            if not face.usable():
                continue
            x, y, w, h = face.box
            if not (0 < w <= width and 0 < h <= height and
                    0 <= x + w/2 < width and 0 <= y + h/2 < height):
                continue
            key = f"{VERSION}/{photo}/{version}/{i}/{x:.2f}/{y:.2f}/{w:.2f}/{h:.2f}"
            ident = int(hashlib.sha256(key.encode()).hexdigest()[:15], 16)
            records.append((ident, photo, x/width, y/height, w/width, h/height,
                            int(face.usable(reference=True)), face.vector.astype("<f4").tobytes()))
        if stamp(path) == version:
            return photo, version, len(faces), records
    except Exception:
        pass
    return photo, version, -1, []


def scan(path, images, detector, recognizer, workers=2):
    """Update an offline working file. images maps visible photo IDs to private paths."""
    if not 1 <= workers <= 8:
        raise ValueError("Choose one to eight workers")
    # Validate in the parent first so a model error cannot cause a spawn loop.
    initialize(detector, recognizer)
    start = time.monotonic()
    with closing(sqlite3.connect(path)) as db:
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("PRAGMA secure_delete=ON")
        db.executescript(SCHEMA)
        if db.execute("SELECT 1 FROM meta WHERE version<>?", (VERSION,)).fetchone():
            raise ValueError("Use a new private index for a different model")
        db.execute("INSERT OR REPLACE INTO meta VALUES (?,NULL)", (VERSION,))
        known = dict(db.execute("SELECT photo,stamp FROM image"))
        jobs = []
        for photo, source in images.items():
            current = stamp(source)
            if known.get(photo) != current:
                jobs.append((photo, source, current))
        db.executemany("DELETE FROM image WHERE photo=?",
                       ((k,) for k in known.keys()-images.keys()))
        db.executemany("DELETE FROM image WHERE photo=?", ((j[0],) for j in jobs))
        db.commit()
        bad = 0
        if jobs:
            with multiprocessing.get_context("spawn").Pool(
                    workers, initializer=initialize, initargs=(detector, recognizer)) as pool:
                for i, (photo, version, n, records) in enumerate(
                        pool.imap_unordered(process, jobs, chunksize=4), 1):
                    if n < 0:
                        bad += 1
                    else:
                        db.execute("INSERT INTO image VALUES (?,?,?)", (photo, version, n))
                        db.executemany("INSERT INTO face VALUES (?,?,?,?,?,?,?,?,NULL)", records)
                    if i % 200 == 0 or i == len(jobs):
                        db.commit()
                        print("scanned", i, "of", len(jobs), "errors", bad,
                              "seconds", round(time.monotonic()-start), flush=True)
        if bad:
            raise RuntimeError("Cannot publish an incomplete scan")
        print("indexed photos", db.execute("SELECT count(*) FROM image").fetchone()[0],
              "usable faces", db.execute("SELECT count(*) FROM face").fetchone()[0], flush=True)

def clusters(matrix, photos, events):
    """Bounded complete-link groups. No chains and no repeated picture per card."""
    size = len(photos)
    nearby = []
    for start in range(0, size, 128):
        scores = matrix[start:start+128] @ matrix.T
        for offset, row in enumerate(scores):
            i = start + offset
            row[photos == photos[i]] = -1
            keep = min(36, size)
            top = np.argpartition(row, -keep)[-keep:]
            nearby.append([int(k) for k in top[np.argsort(-row[top], kind="stable")]
                           if row[k] >= .43])
    assigned = set()
    for i in sorted(range(size), key=lambda k: (-len(nearby[k]), k)):
        if i in assigned:
            continue
        group = [i]
        seen = {photos[i]}
        candidates = sorted(nearby[i], key=lambda k: events[k] != events[i])
        for k in candidates:
            if k in assigned or photos[k] in seen:
                continue
            if all(matrix[k] @ matrix[j] >= (.50 if events[j] == events[k] else .56)
                   for j in group):
                group.append(k)
                seen.add(photos[k])
            if len(group) == 12:
                break
        assigned.update(group)
        yield group, [(j, k, float(matrix[j] @ matrix[k])) for j in group for k in nearby[j]]


def link(path, metadata):
    """metadata maps photo IDs to (event number, year, sole human ID or zero).

    Reference anchors require one detection, a single unambiguous human tag
    and a high quality image. Other detections are possible review items.
    """
    from .matcher import Gallery
    with closing(sqlite3.connect(path)) as db:
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("PRAGMA secure_delete=ON")
        if db.execute("SELECT version FROM meta").fetchone() != (VERSION,):
            raise ValueError("Unexpected index format")
        db.executescript("""
        CREATE TABLE IF NOT EXISTS hint(
         query INTEGER REFERENCES face(id) ON DELETE CASCADE,
         ref INTEGER REFERENCES face(id) ON DELETE CASCADE,
         score REAL, gap REAL, PRIMARY KEY(query,ref)) WITHOUT ROWID;
        CREATE INDEX IF NOT EXISTS hint_ref ON hint(ref);
        DELETE FROM hint;
        DELETE FROM edge;
        UPDATE meta SET generation=NULL;
        """)
        db.executemany("DELETE FROM image WHERE photo=?", ((p,) for p in
                       {p for p, in db.execute("SELECT photo FROM image")}-metadata.keys()))
        db.commit()
        raw = db.execute("""SELECT f.id,f.photo,f.vector,f.strong,i.detections
                         FROM face f JOIN image i USING(photo) ORDER BY f.id""").fetchall()
        if not raw:
            raise ValueError("No usable faces")
        matrix = np.frombuffer(b"".join(row[2] for row in raw), dtype="<f4").reshape(len(raw), 128)
        ids = [row[0] for row in raw]
        keys = {k: i for i, k in enumerate(metadata)}
        photos = np.array([keys[row[1]] for row in raw])
        events, years, members = zip(*(metadata[row[1]] for row in raw))
        refs = [i for i, row in enumerate(raw) if row[3] and row[4] == 1 and members[i]]
        if refs:
            gallery = Gallery(matrix[refs], members=[members[i] for i in refs],
                              cases=[ids[i] for i in refs], blocks=[events[i] for i in refs],
                              years=[years[i] for i in refs])
            rankings = gallery.rank(matrix, blocks=events, years=years)
            for i, rank in enumerate(rankings):
                if not rank or rank[0].score < .30 or len(rank[0].examples) < 3:
                    continue
                gap = rank[0].score - (rank[1].score if len(rank) > 1 else 0)
                db.executemany("INSERT INTO hint VALUES(?,?,?,?)",
                               ((ids[i], ref, rank[0].score, gap) for ref in rank[0].examples))
        print("references", len(refs), flush=True)
        for group, links in clusters(matrix, photos, events):
            db.executemany("UPDATE face SET cluster=? WHERE id=?",
                           ((ids[group[0]], ids[j]) for j in group))
            db.executemany("INSERT INTO edge VALUES(?,?,?)",
                           ((ids[j], ids[k], score) for j, k, score in links))
        db.execute("UPDATE meta SET generation=?", (os.urandom(16).hex(),))
        db.commit()
        if db.execute("PRAGMA foreign_key_check").fetchone() or db.execute(
                "PRAGMA integrity_check").fetchone() != ("ok",):
            raise ValueError("Invalid index")
        print("indexed groups", db.execute("SELECT count(DISTINCT cluster) FROM face").fetchone()[0],
              "links", db.execute("SELECT count(*) FROM edge").fetchone()[0], flush=True)
