"""Numeric screening cache and two independent, local document classifiers."""
from contextlib import closing
from pathlib import Path
import hashlib
import json
import math
import os
import re
import sqlite3
import stat
import threading
import unicodedata

from PIL import Image

try:
    from . import uploads, screening
except ImportError:
    import uploads, screening


FIELDS = ('ocr', 'lines', 'words', 'unique', 'height', 'mrz', 'bank', 'identity', 'billing',
          'travel', 'medical', 'fields', 'dense', 'ratio', 'bar', 'clock', 'marker',
          'paper', 'screen', 'screenshot')
# Extra evidence stored beside FIELDS without changing the 21-weight learned rule layout.
EXTRA_FIELDS = ('id_card', 'id_checked', 'words_all', 'digits', 'id_terms', 'id_general')
STORED_FIELDS = FIELDS + EXTRA_FIELDS
SCALES = dict(lines=12, words=60, unique=25, ratio=2.2, fields=2)

# Single source of truth for document and screenshot limits (proposed B2* numbers; pending owner approval).
# Change any limit on one line here; screening.py, uploads.py and video_frames.py defer to this module.
ID_CARD_HOLD = .80        # Separate CLIP identity/card head hold cutoff.
PAPER_HOLD = .98          # High-confidence CLIP paper hold without needing OCR text.
PAPER_ID_HOLD = .90       # CLIP paper cutoff paired with ID_CARD_PAPER_HOLD.
ID_CARD_PAPER_HOLD = .60  # CLIP identity/card cutoff paired with PAPER_ID_HOLD.
PAPER_MID = .40           # Middle CLIP paper band where a second OCR sign (mid_ocr_match) holds.
SCREEN_HOLD = .93         # CLIP screenshot hold without clock/bar/marker.
SCREEN_CLOCK_HOLD = .50   # CLIP screenshot hold when a top phone clock is also read.
SCREEN_TEXT_HOLD = .40    # CLIP screenshot hold when SCREEN_TEXT_WORDS OCR tokens are also read.
SCREEN_TEXT_WORDS = 30    # All-token OCR words paired with SCREEN_TEXT_HOLD.
MID_OCR_WORDS = 18        # Generic OCR words (with MID_OCR_LINES) in the middle paper band.
MID_OCR_LINES = 3         # Generic OCR lines (with MID_OCR_WORDS) in the middle paper band.
MID_OCR_DIGIT_WORDS = 6   # All-token OCR words paired with a single structured digit group.
HOLD_CUTOFF = .80         # Combined probability cutoff for a document/screenshot hold.
QUESTION_CUTOFF = .20     # Combined probability cutoff for a training question.
# Previous starter limits, kept for cached scores recorded before the ID head existed.
LEGACY_PAPER_HOLD = .50
LEGACY_SCREEN_HOLD = .80

def _norm_text(text):
    """Strip combining marks and casefold, used identically for patterns and OCR text."""
    text = text.replace('\u2019', "'")
    return ''.join(c for c in unicodedata.normalize('NFKD', text) if not unicodedata.combining(c)).casefold()


def _compile_terms(terms):
    parts = sorted((re.escape(_norm_text(term)).replace(r'\ ', r'\s+') for term in terms), key=len, reverse=True)
    return re.compile(r'(?<!\w)(?:' + '|'.join(parts) + r')(?!\w)')


# Specific document/ID names and field labels: one hit suffices in the middle paper band.
ID_SPECIFIC_TERMS = (
    # English
    'passport', 'driving licence', 'driving license', 'driver licence', 'driver license',
    "driver's licence", "driver's license", 'identity card', 'id card', 'residence permit',
    'surname', 'forenames', 'given name', 'given names', 'date of birth', 'date of issue',
    'valid thru', 'valid until', 'expires end', 'document no', 'personal no', 'record no',
    'member id', 'health insurance',
    # Portuguese (matched both with diacritics and with eng-only Tesseract stripping them)
    'passaporte', 'cartão de cidadão', 'bilhete de identidade', 'carta de condução',
    'título de residência', 'apelidos', 'nome próprio', 'nomes próprios', 'data de nascimento',
    'válido até', 'número de identificação', 'contribuinte', 'niss',
    'carteira de identidade', 'carteira nacional',
    # Ukrainian (Cyrillic and Latin/bilingual fields printed on UA IDs, passports and licences)
    'паспорт', 'посвідчення', 'посвідка', 'прізвище', 'по батькові',
    'дата народження', 'громадянство', 'дійсний до', 'орган видачі',
    'унікальний номер', 'ідентифікаційний',
    'pasport', 'posvidchennya', 'prizvyshche', 'gromadyanstvo', 'diysnyy do',
    # German, French, Polish, Spanish, Italian, Dutch
    'passeport', 'reisepass', 'paszport', 'pasaporte', 'passaporto',
    'identitätskarte', 'identiteitskaart', 'personalausweis', 'ausweis',
    'dowód osobisty', 'documento nacional', 'führerschein', 'permis de conduire', 'rijbewijs',
    'vorname', 'vornamen', 'nachname', 'prénoms', 'nazwisko', 'imiona', 'apellidos', 'cognome',
    'geburtsdatum', 'date de naissance', 'data urodzenia', 'data di nascita',
    'geboortedatum', 'fecha nac', 'staatsangehörigkeit', 'obywatelstwo', 'cittadinanza',
    'nationalité', 'nacionalidad', 'nationaliteit', 'gültig bis', 'ważności', 'scadenza',
)

# General country, state or generic words that also appear on signs, monuments or T-shirts:
# count only together with a second OCR sign (a structured digit group).
ID_GENERAL_TERMS = (
    'ukraine', 'ukraina', 'україна', 'united kingdom', 'european union',
    'republic', 'république', 'bundesrepublik', 'rzeczpospolita', 'repubblica',
    'koninkrijk', 'reino de', 'república portuguesa', 'república federativa',
    'identity', 'identidade', 'identité', 'identità', 'identität',
    'driving', 'driver', 'licence', 'license', 'dob', 'nationality', 'nacionalidade',
    'expiry', 'expiration', 'validade', 'validez', 'validité', 'gültig', 'geldig',
    'cardholder', 'specimen', 'muster', 'wzór', 'зразок', 'fac-simile',
    'dowód', 'osobisty', 'permis', 'conduire', 'naissance', 'urodzenia', 'nascita',
    "ім'я", 'водія', 'apelido',
)

_ID_SPECIFIC_RE = _compile_terms(ID_SPECIFIC_TERMS)
_ID_GENERAL_RE = _compile_terms(ID_GENERAL_TERMS)

_DIGIT_GROUPS_RE = re.compile(
    r'(?:'
    r'\b\d{4}\s+\d{4}\s+\d{4}\s+\d{4}\b|'
    r'\b\d{4}-\d{2}-\d{2}\b|'
    r'\b\d{2}[./-]\d{2}[./-]\d{2,4}\b|'
    r'\b[a-z]{1,3}[- ]?\d{5,}\b|'
    r'\b\d{5,}\b|'
    r'\b(?:0[1-9]|1[0-2])/\d{2}\b'
    r')', re.I)


def mid_ocr_signals(tokens):
    """Language-resilient secondary OCR cues (all-word count, digit groups, specific & general ID terms)."""
    words_all = sum(1 for t in tokens if len(re.sub(r'\W', '', t)) >= 2)
    norm = _norm_text(' '.join(tokens))
    digits = len(_DIGIT_GROUPS_RE.findall(norm))
    id_terms = len({m.group(0) for m in _ID_SPECIFIC_RE.finditer(norm)})
    id_general = len({m.group(0) for m in _ID_GENERAL_RE.finditer(norm)})
    return words_all, digits, id_terms, id_general


def mid_ocr_features(tokens):
    words_all, digits, id_terms, id_general = mid_ocr_signals(tokens)
    return dict(words_all=words_all, digits=digits, id_terms=id_terms, id_general=id_general)


def stamps(*paths):
    """The mark of these files, and the mark that versions up to Preview 5 saved for them.

    The old mark also held the number of the disk. A system may number its disks anew at each start, and then no saved
    score fitted its photo any more."""
    now, former = hashlib.sha256(b'2'), hashlib.sha256()
    for path in paths:
        if path is None:
            now.update(b'-')
            former.update(b'-')
        else:
            info = path.stat()
            text = f'{info.st_ino}:{info.st_ctime_ns}:{info.st_size}:{info.st_mtime_ns};'
            now.update(text.encode('ascii'))
            former.update(f'{info.st_dev}:{text}'.encode('ascii'))
    return now.hexdigest(), former.hexdigest()


def stamp(*paths):
    return stamps(*paths)[0]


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

    def read(self, photo, module, model, *marks):
        row = self._use(lambda db: db.execute("""SELECT scores FROM photo_score WHERE photo=? AND module=?
                AND model=? AND stamp IN (SELECT value FROM json_each(?))""",
                (photo, module, model, json.dumps(marks))).fetchone())
        return json.loads(row[0]) if row and not self._purged(photo) else None

    def _renew(self, module, model, old):
        """Save today's mark where the old one still fits, so that a new disk number no longer matters."""
        try:
            self._use(lambda db: db.executemany(
                'UPDATE photo_score SET stamp=? WHERE photo=? AND module=? AND model=? AND stamp=?',
                [(now, photo, module, model, former) for photo, now, former in old]))
        except (sqlite3.Error, OSError):
            pass    # the scores are good, and the next reading tries again

    def all(self, module, model, ids=None, *, current=None, classify=None):
        """The scores that still belong to their photo. `current` gives the stamps() of a photo, or None."""
        current = current or self.current
        if current is None:
            raise ValueError('Missing source stamp check')
        rows = self._use(lambda db: db.execute(
            'SELECT photo,stamp,scores FROM photo_score WHERE module=? AND model=?' +
            ('' if ids is None else ' AND photo IN (SELECT value FROM json_each(?))'),
            (module,model) if ids is None else (module,model,json.dumps(ids))).fetchall())
        # No SQLite cursor or cache lock during file system reads.
        purged = self._purged() if rows else set()
        old = []

        def fits(photo, mark):
            marks = current(photo)
            if marks and mark == marks[1]:
                old.append((photo, *marks))
            return bool(marks) and mark in marks
        if classify is not None:
            # Dashboard refreshes must not walk the whole photo drive. Only
            # discard records early. Every result still needs a fresh stamp.
            likely = ((p,mark,classify(p,json.loads(raw))) for p,mark,raw in rows if p not in purged)
            result = {p:kind for p,mark,kind in likely if kind and fits(p,mark)}
        else:
            result = {p:json.loads(raw) for p,mark,raw in rows if p not in purged and fits(p,mark)}
        if old:
            self._renew(module, model, old)
        return result

    def erase(self, photo):
        self._use(lambda db: db.execute('DELETE FROM photo_score WHERE photo=?',(photo,)))

    def write(self, photo, module, model, fingerprint, scores):
        fields = STORED_FIELDS if module == 'documents' else screening.STORED_FIELDS
        if module not in ('documents', 'nudity') or any(
                k not in fields or type(v) not in (int, float) or not math.isfinite(v)
                for k, v in scores.items()):
            raise ValueError('Invalid request')
        if module == 'nudity' and (not set(screening.FIELDS).issubset(scores)
                                   or not all(0 <= v <= 1 for v in scores.values())):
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
        for name in ('paper', 'screen', 'id_card'):
            if name in values and values[name] is not None:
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


def mid_ocr_match(s):
    """Second OCR sign required in the middle CLIP paper band (PAPER_MID..PAPER_HOLD)."""
    return (s.get('id_terms', 0) >= 1
            or (s.get('id_general', 0) >= 1 and s.get('digits', 0) >= 1)
            or s.get('digits', 0) >= 2
            or (s.get('digits', 0) >= 1 and s.get('words_all', 0) >= MID_OCR_DIGIT_WORDS)
            or (s.get('words', 0) >= MID_OCR_WORDS and s.get('lines', 0) >= MID_OCR_LINES))


def visual_verdict(scores, *, id_card=None):
    """Visual-only fallback verdict owned here so screening.py holds no duplicate thresholds."""
    paper, screen = scores['paper'], scores['screen']
    if id_card is not None:
        if screen >= max(SCREEN_HOLD, paper):
            return 'screenshot'
        if (id_card >= ID_CARD_HOLD or paper >= PAPER_HOLD
                or (paper >= PAPER_ID_HOLD and id_card >= ID_CARD_PAPER_HOLD)):
            return 'document'
        return 'clear'
    if screen >= max(LEGACY_SCREEN_HOLD, paper):
        return 'screenshot'
    return 'document' if paper >= LEGACY_PAPER_HOLD else 'clear'


def probabilities(s, model):
    paper = s.get('paper', 0)
    screen = s.get('screen', 0)
    floor = .95 if s.get('marker') or s.get('screenshot') or s.get('bar') else .02
    if 'id_card' in s:
        # B2* starter rule: high paper, dedicated ID head, paper+ID pair, or middle paper band with a second OCR sign.
        id_score = s['id_card']
        paper_hit = (id_score >= ID_CARD_HOLD or paper >= PAPER_HOLD
                     or (paper >= PAPER_ID_HOLD and id_score >= ID_CARD_PAPER_HOLD)
                     or (paper >= PAPER_MID and mid_ocr_match(s)))
        page = max(.9 if s.get('dense') or s.get('fields', 0) >= 2 else .02,
                   .14 if s.get('ocr') == 0 else 0,
                   .88 if paper_hit else 0,
                   .24*min(1, s.get('lines', 0)/12) + .23*min(1, s.get('words', 0)/60),
                   max(paper, id_score) if paper_hit else min(max(paper, id_score), HOLD_CUTOFF - .01))
        screen_hit = (screen >= SCREEN_HOLD
                      or (bool(s.get('clock')) and screen >= SCREEN_CLOCK_HOLD)
                      or (screen >= SCREEN_TEXT_HOLD and s.get('words_all', 0) >= SCREEN_TEXT_WORDS))
        capture = max(floor,
                      .88 if screen_hit else 0,
                      .32 if s.get('clock') else 0,
                      screen if screen_hit else min(screen, HOLD_CUTOFF - .01))
    else:
        # Saved scores without the ID head keep their previous starter decision.
        page = max(.9 if s.get('dense') or s.get('fields', 0) >= 2 else .02,
                   .14 if s.get('ocr') == 0 else 0,
                   .88 if paper >= LEGACY_PAPER_HOLD else 0,
                   .24*min(1, s.get('lines', 0)/12) + .23*min(1, s.get('words', 0)/60), paper)
        if ((not model or model.get('starter') == 2) and s.get('ocr') == 1 and 'paper' in s
                and page < HOLD_CUTOFF and logistic(_PAGE_START, features(s)) >= .5):
            page = HOLD_CUTOFF
        capture = max(floor, .32 if s.get('clock') else 0, screen)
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
    if max(page, capture) >= HOLD_CUTOFF:
        return 'document' if page > capture else 'screenshot'
    return 'question' if max(page, capture) >= QUESTION_CUTOFF else 'clear'
