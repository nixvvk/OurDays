"""Numeric screening cache and two independent, local document classifiers."""
from contextlib import closing
from pathlib import Path
import hashlib
import json
import math
import os
import sqlite3

from PIL import Image

try:
    from . import uploads, screening
except ImportError:
    import uploads, screening


FIELDS = ('ocr', 'lines', 'words', 'unique', 'height', 'mrz', 'bank', 'identity', 'billing',
          'travel', 'medical', 'fields', 'dense', 'ratio', 'bar', 'clock', 'marker',
          'paper', 'screen', 'screenshot')
SCALES = dict(lines=12, words=60, unique=25, ratio=2.2, fields=2)


def stamp(*paths):
    h = hashlib.sha256()
    for path in paths:
        if path is None:
            h.update(b'-')
        else:
            stat = path.stat()
            h.update(f'{stat.st_ino}:{stat.st_size}:{stat.st_mtime_ns};'.encode('ascii'))
    return h.hexdigest()


class Cache:
    def __init__(self, database):
        self.path = Path(str(database)+'.screening.sqlite3')
        if self.path.is_symlink():
            raise ValueError('Invalid request')
        with open(self.path, 'ab', opener=lambda path, flags: os.open(path, flags, 0o600)):
            pass
        self.path.chmod(0o600)
        with closing(sqlite3.connect(self.path)) as db:
            db.execute("""CREATE TABLE IF NOT EXISTS photo_score(
                photo TEXT, module TEXT, model TEXT, stamp TEXT, scores TEXT,
                PRIMARY KEY(photo,module)) WITHOUT ROWID""")

    def read(self, photo, module, model, fingerprint):
        with closing(sqlite3.connect(self.path)) as db:
            row = db.execute("""SELECT scores FROM photo_score WHERE photo=? AND module=?
                AND model=? AND stamp=?""", (photo, module, model, fingerprint)).fetchone()
            return json.loads(row[0]) if row else None

    def all(self, module, model, ids=None):
        with closing(sqlite3.connect(self.path)) as db:
            return {k: json.loads(v) for k, v in db.execute(
                'SELECT photo,scores FROM photo_score WHERE module=? AND model=?' +
                ('' if ids is None else ' AND photo IN (SELECT value FROM json_each(?))'),
                (module, model) if ids is None else (module, model, json.dumps(ids)))}

    def write(self, photo, module, model, fingerprint, scores):
        fields = FIELDS if module == 'documents' else screening.FIELDS
        if module not in ('documents', 'nudity') or any(
                k not in fields or type(v) not in (int, float) or not math.isfinite(v)
                for k, v in scores.items()):
            raise ValueError('Invalid request')
        if module == 'nudity' and (set(scores) != set(fields) or not all(0 <= v <= 1 for v in scores.values())):
            raise ValueError('Invalid request')
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute('INSERT OR REPLACE INTO photo_score VALUES(?,?,?,?,?)',
                       (photo, module, model, fingerprint, json.dumps(scores, allow_nan=False)))


def extract(path, original=None, reader=None, vision=None):
    """The OCR subprocess returns text to the parser only. Missing evidence stays absent."""
    with Image.open(path) as im:
        w, h = im.size
    ratio = max(w, h) / min(w, h)
    scores = dict(ocr=int(reader is not None), ratio=ratio,
                  bar=int(h > w and 2.13 <= ratio <= 2.20 and uploads.bottom_bar(path)))
    if original is not None:
        with Image.open(original) as im:
            scores['marker'] = int(uploads.capture_marker(im, ''))
    if reader:
        reader(path, scores)
    if vision:
        values = vision(path)
        scores.update({key: values[key] for key in ('paper', 'screen') if key in values})
    return scores


def features(scores):
    return [1.] + [min(2., max(0., scores.get(k, 0) / SCALES.get(k, 1))) for k in FIELDS]


def logistic(weights, x):
    z = sum(a*b for a, b in zip(weights, x, strict=True))
    return 1/(1+math.exp(-max(-40, min(40, z))))


def fit(answers):
    """Fixed order and a small ridge penalty keep identical replay inputs reproducible."""
    rows = [(features(x), y) for x, y in answers if y in ('ordinary', 'document', 'screenshot')]
    if not rows:
        return {}
    model = {'count': len(rows)}
    for label in ('document', 'screenshot'):
        weights = [0.] * (1+len(FIELDS))
        for _ in range(50):
            gradient = [0.02*v for v in weights]
            for x, y in rows:
                step = (logistic(weights, x) - int(y == label)) / len(rows)
                for i, v in enumerate(x):
                    gradient[i] += step*v
            weights = [a-0.4*b for a, b in zip(weights, gradient)]
        model[label] = weights
    return model


def probabilities(s, model):
    # Both estimates are on [0,1]. These are ranking scores, never audit results.
    page = max(.9 if s.get('dense') or s.get('fields', 0) >= 2 else .02,
               .88 if s.get('paper', 0) >= .5 else 0,
               .24*min(1, s.get('lines', 0)/12) + .23*min(1, s.get('words', 0)/60), s.get('paper', 0))
    capture = max(.95 if s.get('marker') or s.get('screenshot') or s.get('bar') else .02,
                  .32 if s.get('clock') else 0, s.get('screen', 0))
    n = model.get('count', 0)
    if n:
        x = features(s)
        page = (40*page+n*logistic(model['document'], x))/(40+n)
        capture = (40*capture+n*logistic(model['screenshot'], x))/(40+n)
    return (1. if s.get('mrz') or s.get('bank') else page), capture


def verdict(values, rule):
    if values.get('mrz') or values.get('bank'):
        return 'document'
    if values.get('marker'):
        return 'screenshot'
    page, capture = probabilities(values, rule)
    if max(page, capture) >= .80:
        return 'document' if page > capture else 'screenshot'
    return 'question' if max(page, capture) >= .20 else 'clear'
