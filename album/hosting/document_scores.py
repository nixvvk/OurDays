"""Numeric screening cache and two independent, local document classifiers."""
from contextlib import closing
from pathlib import Path
import hashlib
import json
import math
import os
import sqlite3
import stat
import threading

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
            h.update(f'{stat.st_dev}:{stat.st_ino}:{stat.st_ctime_ns}:{stat.st_size}:{stat.st_mtime_ns};'.encode('ascii'))
    return h.hexdigest()


class Cache:
    """One local scratch database. Never rebuild a busy or read-only file."""
    lock = threading.RLock()

    def __init__(self, database, current=None):
        self.path = Path(str(database)+'.screening.sqlite3')
        self.database = Path(database).resolve().as_uri() + '?mode=ro'
        self.current = current
        self._use(lambda db: None, initialize=True)

    def _use(self, operation, initialize=False):
        with self.lock:
            for attempt in range(2):
                paths = [Path(str(self.path)+ext) for ext in ('','-shm','-wal','-journal')]
                if any(p.is_symlink() for p in paths):
                    raise ValueError('Unsafe cache path')
                if initialize or not self.path.exists():
                    flags = os.O_RDWR | os.O_CREAT | getattr(os,'O_NOFOLLOW',0) | getattr(os,'O_NONBLOCK',0)
                    handle = os.open(self.path, flags, 0o600)
                    try:
                        info = os.fstat(handle)
                        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
                            raise ValueError('Unsafe cache path')
                        if hasattr(os,'fchmod'):
                            os.fchmod(handle,0o600)
                    finally:
                        os.close(handle)
                    initialize = True
                try:
                    with closing(sqlite3.connect(self.path,timeout=1)) as db, db:
                        if initialize:
                            db.execute('PRAGMA journal_mode=WAL')
                            db.execute("""CREATE TABLE IF NOT EXISTS photo_score(
                                photo TEXT, module TEXT, model TEXT, stamp TEXT, scores TEXT,
                                PRIMARY KEY(photo,module)) WITHOUT ROWID""")
                        return operation(db)
                except sqlite3.DatabaseError as exc:
                    code = getattr(exc,'sqlite_errorcode',0) & 255
                    if attempt or code not in (sqlite3.SQLITE_NOTADB,sqlite3.SQLITE_CORRUPT):
                        raise
                    for p in paths:
                        p.unlink(missing_ok=True)
                    initialize = True

    def _purged(self, photo=None):
        # Even an old catalogue and a cache surviving a failed erase cannot
        # override permanent deletion. Check outside the disposable cache lock.
        with closing(sqlite3.connect(self.database, uri=True)) as db:
            if photo is not None:
                return db.execute('SELECT 1 FROM admin_purged WHERE photo=?', (photo,)).fetchone() is not None
            return {p for p, in db.execute('SELECT photo FROM admin_purged')}

    def read(self, photo, module, model, fingerprint):
        row = self._use(lambda db: db.execute("""SELECT scores FROM photo_score WHERE photo=? AND module=?
                AND model=? AND stamp=?""", (photo, module, model, fingerprint)).fetchone())
        return json.loads(row[0]) if row and not self._purged(photo) else None

    def all(self, module, model, ids=None, *, current=None, classify=None):
        current = current or self.current
        if current is None:
            raise ValueError('Missing source stamp check')
        rows = self._use(lambda db: db.execute(
            'SELECT photo,stamp,scores FROM photo_score WHERE module=? AND model=?' +
            ('' if ids is None else ' AND photo IN (SELECT value FROM json_each(?))'),
            (module,model) if ids is None else (module,model,json.dumps(ids))).fetchall())
        # No SQLite cursor or cache lock during file system reads.
        purged = self._purged() if rows else set()
        if classify is not None:
            # Dashboard refreshes must not walk the whole photo drive. Only
            # discard records early. Every result still needs a fresh stamp.
            likely = ((p,mark,classify(p,json.loads(raw))) for p,mark,raw in rows if p not in purged)
            return {p:kind for p,mark,kind in likely if kind and mark == current(p)}
        return {p:json.loads(raw) for p,mark,raw in rows if p not in purged and mark == current(p)}

    def erase(self, photo):
        self._use(lambda db: db.execute('DELETE FROM photo_score WHERE photo=?',(photo,)))

    def write(self, photo, module, model, fingerprint, scores):
        fields = FIELDS if module == 'documents' else screening.FIELDS
        if module not in ('documents', 'nudity') or any(
                k not in fields or type(v) not in (int, float) or not math.isfinite(v)
                for k, v in scores.items()):
            raise ValueError('Invalid request')
        if module == 'nudity' and (set(scores) != set(fields) or not all(0 <= v <= 1 for v in scores.values())):
            raise ValueError('Invalid request')
        def save(db):
            # Replace only this photo. Another worker may be finishing
            # an older pass. Reads always require the requested model.
            db.execute('INSERT OR REPLACE INTO photo_score VALUES(?,?,?,?,?)',
                       (photo, module, model, fingerprint, json.dumps(scores, allow_nan=False)))
        self._use(save)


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
        for name in ('paper','screen'):
            if name in values:
                if type(values[name]) not in (int,float) or not math.isfinite(values[name]):
                    raise ValueError('Invalid score')
                scores[name] = min(1.,max(0.,values[name]))
    return scores


def features(scores):
    return [1.] + [min(2., max(0., scores.get(k, 0) / SCALES.get(k, 1))) for k in FIELDS]


def logistic(weights, x):
    z = sum(a*b for a, b in zip(weights, x, strict=True))
    return 1/(1+math.exp(-max(-40, min(40, z))))


def fit(answers):
    """Check each output separately on the most recent fifth of both classes."""
    data = [(s, y) for s, y in answers if y in ('ordinary', 'document', 'screenshot')]
    model = {}
    for index, label in enumerate(('document', 'screenshot')):
        groups = [[(s, value) for s, y in data if (y == label) == value] for value in (0, 1)]
        if min(map(len, groups)) < 8:
            continue
        train, check = [], []
        for group in groups:
            n = max(1, len(group)//5)
            train.extend((features(s), y) for s, y in group[:-n])
            check.extend(group[-n:])
        weights = [0.] * (1+len(FIELDS))
        for _ in range(50):
            gradient = [0.02*v for v in weights]
            for x, y in train:
                step = (logistic(weights, x) - y) / len(train)
                for i, v in enumerate(x):
                    gradient[i] += step*v
            weights = [a-0.4*b for a, b in zip(weights, gradient)]
        # Evaluate the actual blended score, including evidence floors. Never
        # fit the held-out rows or enable an output on one-sided answers.
        trial = {'count': len(data), label: weights, 'starter': 2}
        def loss(rule):
            return sum((probabilities(s, rule)[index]-y)**2 for s, y in check)
        if loss(trial) <= loss({}):
            model.update(trial)
    return model


def compatible(raw, model):
    """Only apply a complete learned rule trained with these readers."""
    try:
        rule = json.loads(raw)
        if not isinstance(rule, dict) or rule.get('model') != model:
            return {}
        if type(rule.get('count')) is not int or not 1 <= rule['count'] < 2**63:
            return {}
        outputs = {'document', 'screenshot'} & rule.keys()
        if not outputs:
            return {}
        for label in outputs:
            weights = rule[label]
            if (not isinstance(weights, list) or len(weights) != 1+len(FIELDS) or
                    any(type(x) not in (int, float) or not math.isfinite(x) or abs(x) > 1e6
                        for x in weights)):
                return {}
        return rule
    except (ValueError, TypeError, RecursionError, OverflowError):
        return {}


# Nonnegative residual evidence from the grouped document replay. This only
# adds a first-pass hold. Do not reinterpret a saved household classifier.
_PAGE_WEIGHTS = dict(lines=.31, words=.2849, unique=.4845, height=.2782,
                     mrz=.027, bank=.0104, identity=.0097, billing=.0125,
                     fields=.054, dense=.0578, clock=.0079, paper=.8439)
_PAGE_START = (-.5401, *(_PAGE_WEIGHTS.get(k, 0.) for k in FIELDS))


def probabilities(s, model):
    # Missing OCR leaves uncertainty even when the other checks found nothing.
    page = max(.9 if s.get('dense') or s.get('fields', 0) >= 2 else .02,
               .14 if s.get('ocr') == 0 else 0,
               .88 if s.get('paper', 0) >= .5 else 0,
               .24*min(1, s.get('lines', 0)/12) + .23*min(1, s.get('words', 0)/60), s.get('paper', 0))
    # The fit saw both OCR and a visual reading. A missing reader is not a zero.
    if ((not model or model.get('starter') == 2) and s.get('ocr') == 1 and 'paper' in s
            and page < .8 and logistic(_PAGE_START, features(s)) >= .5):
        page = .8
    floor = .95 if s.get('marker') or s.get('screenshot') or s.get('bar') else .02
    capture = max(floor, .32 if s.get('clock') else 0, s.get('screen', 0))
    n = model.get('count', 0)
    def blend(label, starter):
        starter = min(1., starter)
        if not n or label not in model:
            return starter
        return (40*starter+n*logistic(model[label], features(s)))/(40+n)
    return (1. if s.get('mrz') or s.get('bank') or s.get('identity') else blend('document',page),
            max(floor, blend('screenshot',capture)))


def verdict(values, rule):
    if values.get('mrz') or values.get('bank') or values.get('identity'):
        return 'document'
    if values.get('marker'):
        return 'screenshot'
    page, capture = probabilities(values, rule)
    if max(page, capture) >= .80:
        return 'document' if page > capture else 'screenshot'
    return 'question' if max(page, capture) >= .20 else 'clear'
