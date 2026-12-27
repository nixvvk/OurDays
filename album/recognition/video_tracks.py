"""Private video tracks for the offline reader. Never changes the photo index."""

from dataclasses import dataclass, field
import math
from pathlib import Path

import cv2
import numpy as np

from .opencv import Extractor


def samples(path, stopped):
    """Sample the local, upright playback copy twice a second, including its first frame."""
    path = Path(path)
    if not path.is_file():
        raise ValueError("Missing video copy")
    capture = cv2.VideoCapture(str(path.resolve()))
    try:
        count = int(capture.get(cv2.CAP_PROP_FRAME_COUNT))
        fps = capture.get(cv2.CAP_PROP_FPS)
        if not capture.isOpened() or count < 1 or not math.isfinite(fps) or fps <= 0:
            raise ValueError("Cannot read video timing")
        due = 0
        previous = -1
        for index in range(count):
            if stopped():
                raise InterruptedError
            if not capture.grab():
                raise ValueError("Incomplete video")
            stamp = round(capture.get(cv2.CAP_PROP_POS_MSEC))
            if stamp <= previous:
                stamp = max(previous + 1, round(1000 * index / fps))
            previous = stamp
            if stamp < due:
                continue
            ok, image = capture.retrieve()
            if not ok:
                raise ValueError("Cannot read frame")
            yield stamp, image
            due = (stamp // 500 + 1) * 500
    finally:
        capture.release()


def crop(image, box):
    x, y, w, h = box
    height, width = image.shape[:2]
    region = image[max(0, int(y - h / 5)):min(height, math.ceil(y + h * 1.2)),
                   max(0, int(x - w / 5)):min(width, math.ceil(x + w * 1.2))]
    if not region.size:
        raise ValueError("Empty face")
    scale = 192 / max(region.shape[:2])
    if scale < 1:
        region = cv2.resize(region, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
    ok, jpeg = cv2.imencode('.jpg', region, [cv2.IMWRITE_JPEG_QUALITY, 88])
    if not ok:
        raise ValueError("Cannot save crop")
    return jpeg.tobytes()


@dataclass
class Track:
    start: int
    end: int = -1
    best: int = -1
    quality: float = 0
    box: tuple = field(default=(), repr=False)
    vector: np.ndarray = field(default=None, repr=False)
    crop: bytes = field(default=b'', repr=False)
    strong: bool = False                # the kept face is good enough for an automatic name

    def update(self, ms, image, face):
        self.end = ms
        self.box = face.box
        score = face.confidence * face.eye_distance * math.sqrt(min(face.sharpness, 250))
        if score > self.quality:
            self.best = ms
            self.quality = score
            self.vector = face.vector.copy()
            self.crop = crop(image, face.box)
            self.strong = face.usable(reference=True)

    def match(self, face):
        x, y, w, h = self.box
        a, b, u, v = face.box
        distance = math.hypot(x + w / 2 - a - u / 2, y + h / 2 - b - v / 2) / max(w, u)
        similarity = float(self.vector @ face.vector)
        # A local association only. This threshold never assigns a person's name.
        if distance <= 1.5 and similarity >= .5 and .5 <= w / u <= 2:
            return similarity - .1 * distance
        return None


def tracks(frames, reader: Extractor):
    """Keep only active tracks in memory. Allow one missed sample."""
    active = []
    for ms, image in frames:
        for track in active:
            if ms - track.end > 1000:
                yield track
        active = [t for t in active if ms - t.end <= 1000]
        _, faces = reader.extract(image)
        faces = [f for f in faces if f.usable()]
        edges = []
        for i, track in enumerate(active):
            for j, face in enumerate(faces):
                score = track.match(face)
                if score is not None:
                    edges.append((-score, i, j))
        used = set()
        for _, i, j in sorted(edges):
            if j not in used and active[i].end < ms:
                active[i].update(ms, image, faces[j])
                used.add(j)
        for j, face in enumerate(faces):
            if j not in used:
                new = Track(ms)
                new.update(ms, image, face)
                active.append(new)
    yield from active


class Questions:
    """Group only within a single clip. Require direct agreement with every earlier appearance."""
    def __init__(self):
        self.groups = {}

    def add(self, key, start, end, vector):
        matches = []
        for first, group in self.groups.items():
            if all((end < a or b < start) and float(vector @ other) >= .78 for a, b, other in group):
                matches.append(first)
        # Keep ambiguous tracks separate. Bound the work on long crowded clips.
        if len(matches) == 1:
            first = matches[0]
            self.groups[first].append((start, end, vector))
            return first
        self.groups[key] = [(start, end, vector)]
        if len(self.groups) > 256:
            del self.groups[next(iter(self.groups))]
        return key


def index_video(db, video, path, reader: Extractor, *, stopped=lambda: False):
    """Replace one video's tracks in a private worker database after a complete read."""
    db.execute("""CREATE TABLE IF NOT EXISTS video_tracks(
        video TEXT NOT NULL, track INTEGER NOT NULL,
        start_ms INTEGER NOT NULL, end_ms INTEGER NOT NULL, play_ms INTEGER NOT NULL,
        vector BLOB NOT NULL, crop BLOB NOT NULL, PRIMARY KEY(video,track))""")
    if 'question' not in {row[1] for row in db.execute('PRAGMA table_info(video_tracks)')}:
        db.execute('ALTER TABLE video_tracks ADD COLUMN question INTEGER')
        db.execute('ALTER TABLE video_tracks ADD COLUMN strong INTEGER NOT NULL DEFAULT 0')
    questions = Questions()
    db.execute('SAVEPOINT read_video')
    try:
        db.execute('DELETE FROM video_tracks WHERE video=?', (video,))
        count = 0
        for count, item in enumerate(tracks(samples(path, stopped), reader), 1):
            question = questions.add(count, item.start, item.end, item.vector)
            db.execute('INSERT INTO video_tracks VALUES(?,?,?,?,?,?,?,?,?)',
                       (video, count, item.start, item.end, item.best,
                        item.vector.astype('<f4').tobytes(), item.crop, question, int(item.strong)))
        if stopped():
            raise InterruptedError
    except BaseException:
        db.execute('ROLLBACK TO read_video')
        raise
    finally:
        db.execute('RELEASE read_video')
    return count

def run(source, target, weights):
    """Build a new private result. Never open an existing album or photo database."""
    from contextlib import closing
    import os
    import sqlite3

    reader = Extractor(*weights)
    os.close(os.open(target, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600))
    try:
        with closing(sqlite3.connect(target)) as db:
            return index_video(db, source.stem, source, reader)
    except BaseException:
        target.unlink(missing_ok=True)
        raise


def main():
    import argparse
    from .read import models

    parser = argparse.ArgumentParser(description=__doc__)
    for key in ('copy', 'models', 'output'):
        parser.add_argument('--' + key, type=Path, required=True)
    args = parser.parse_args()
    try:
        weights = models(args.models)
    except (OSError, ValueError):
        return 2
    try:
        print(run(args.copy, args.output, weights))
        return 0
    except (Exception, KeyboardInterrupt):
        return 3


if __name__ == '__main__':
    raise SystemExit(main())
