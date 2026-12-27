"""Measure how well an album knows faces, compared with the names of the photo library. Prints only shares and counts.

    album/.venv/bin/python -B scripts/measure-names.py FOLDER [--web FOLDER] [--quick]

FOLDER is a copy of an album: `album.sqlite3`, the face readings beside it (`album.sqlite3.readings-v2.sqlite3`) and `web/`.
The pictures are not needed. The names of a fifth of the photos are hidden, the album's own code learns from the rest and
names the hidden faces, and that five times, so that each photo is asked once. Days, events, series and copies stay
together: no near-twin of a hidden face is among the known ones.

Nothing in FOLDER is changed. The work happens in a temporary folder inside it that is removed at the end. Names, photo
ids and file names are never printed, also not in an error."""
import argparse
from collections import Counter, defaultdict
from contextlib import closing
from dataclasses import replace
from datetime import date
import json
from pathlib import Path
import secrets
import sqlite3
import sys
import tempfile
import time
from types import SimpleNamespace
from unittest.mock import patch

ALBUM = Path(__file__).resolve().parents[1] / 'album'
sys.path.insert(0, str(ALBUM))

from hosting import library_names, own_adds, people_generation, people_input, shared_edits
from hosting.shared_edits import Admin, Store
from hosting.uploads import UploadStore
from recognition import evaluation, incremental, library_exam, shared_exam
from recognition.calibration import number
from recognition.library_exam import WRONG, needed
from recognition.matcher import Rule
from recognition.plan import execute
from recognition.read import VERSION

ROUNDS = 5
FIRST, EVERYBODY = 'the first exam', 'as if everybody had passed'
CHOSEN = shared_exam.CHOSEN.name     # the exam that the album uses
# Why a photo with a sure name does not go in, in the order in which the album asks. All but the last three stand in
# recognition.plan, those in library_names.choose.
FACE, SCORE, DATE, FEW, KEPT, LOW = (
    'the face is not clear enough for a name by itself', 'sure enough for a suggestion, below the limit for a name by itself',
    'the photo has no certain date', 'fewer than three occasions of this person from the right time',
    'the same, but the library has them and the album compares with 64 examples of a person',
    'not sure enough with the examples from the right time')
CLOSE = 'a child, and the album knows somebody else who may be it too little'
DECIDED, UNBORN, EXAM = ('a decision or an open question about the photo', 'before the birth of somebody on it',
                         'the person has not passed the exam')
REASONS = (FACE, SCORE, DATE, FEW, KEPT, LOW, CLOSE, DECIDED, UNBORN, EXAM)
STEP = dict(score=.02, margin=.02)
AGES = ((3, '0 to 2 years'), (6, '3 to 5 years'), (12, '6 to 11 years'), (16, '12 to 15 years'), (999, '16 and older'))
GAPS = ((8, 'up to a week'), (31, 'up to a month'), (183, 'up to half a year'), (366, 'up to a year'),
        (1096, 'up to 3 years'), (10**6, 'more than 3 years'))
UNKNOWN = 'not known'
ALL, CHILD, BORN = 'everybody', 'a child under 16 is on it or named', 'somebody without a birthday is on it or named'
# What an administrator did with a photo that the measurement hides. For the album it is a new photo again.
DECISIONS = ('person_choice', 'person_exclusion', 'person_rejected', 'person_check', 'person_other', 'person_system')


class Stop(Exception):
    """A reason to stop that holds nothing private."""


class Reading:
    """Stands for a picture that the copy does not have: the reading says which version of the file it belongs to."""
    def __init__(self, stamp):
        size, changed = stamp.split('-')
        self.file = SimpleNamespace(st_size=int(size), st_mtime_ns=int(changed))

    def is_file(self): return True
    def is_symlink(self): return False
    def absolute(self): return self
    def stat(self): return self.file


def copy(source, target):
    if not source.is_file():
        raise Stop(f'The folder has no {source.name}')
    with closing(sqlite3.connect(source.resolve().as_uri() + '?mode=ro', uri=True)) as old, closing(sqlite3.connect(target)) as new:
        old.backup(new)
    target.chmod(0o600)


def open_album(web, db):
    if not (web / 'index.html').is_file():
        raise Stop('The web folder of the album is missing. Name it with --web')
    store = Store(web, db)
    store.uploads = UploadStore(web, db, ocr_function=lambda path: {}, start_worker=False)
    store.uploads.edits_store = store
    return Admin(store)


class Ranking(list):
    """The people who come into question for one face. enough(): the library has three occasions of the first one from the
    right time, also when they are not among the examples that the album compares with."""
    enough = None


class Album:
    """The photos with names, as the album's own snapshot gives them, in blocks that never leave each other."""
    def __init__(self, folder, web, work):
        self.db, self.work = work / 'album.sqlite3', work
        self.readings = Path(str(self.db) + '.readings-v2.sqlite3')
        copy(folder / 'album.sqlite3', self.db)
        copy(folder / self.readings.name, self.readings)
        self.admin = open_album(web, self.db)
        with closing(sqlite3.connect(self.readings)) as db:
            stamps = dict(db.execute('SELECT photo,stamp FROM readings WHERE model=?', (VERSION,)))
            self.strong = {p: [face['strong'] for face in json.loads(raw)] for p, raw in
                           db.execute('SELECT photo,faces FROM readings WHERE model=?', (VERSION,))}
        self.unread = 0

        def file_of(photo, size):
            if photo['id'] not in stamps:
                self.unread += 1
                raise LookupError
            return Reading(stamps[photo['id']])
        self.admin.file_of = file_of
        self.source = people_input.snapshot(self.admin)
        self.index = self.admin.album_index()
        self.events = self.admin.store.events()
        data = self.source.data
        self.photos = {p['photo']: p for p in data['photos']}
        self.rule = data['rule']
        self.born = {p['id']: f"adult:{p['adultSince']}" if p['born'] is None and 'adultSince' in p else p['born'] for p in data['people']}
        self.truth = {p: set(photo['names']) for p, photo in self.photos.items()
                      if photo['names'] and not photo.get('suggested')}
        self.unjudged = sum(photo['named'] and not photo['names'] for photo in self.photos.values())
        answered = {s['photo'] for s in data['saved']}
        for answer in data['saved']:
            if answer['is'] and answer['photo'] in self.truth:
                self.truth[answer['photo']].add(answer['is'])
        # Photos without a name and without an answer teach nothing and cannot be judged.
        self.used = self.truth.keys() | answered
        self.block = self.blocks()

    def day(self, photo):
        """The day of a photo, or None."""
        try:
            return date.fromisoformat(str(self.source.calendar[photo].get('date') or '')[:10])
        except ValueError:
            return None

    def child(self, photo, name):
        """Under 16 on this photo, as far as the birthday and the date are known."""
        months = self.age(photo, name)
        return months is not None and months < library_exam.ADULT

    def age(self, photo, name):
        """In months, or None when the birthday or the date is unknown, or when the family only said "grown-up"."""
        taken, born = self.photos[photo].get('month'), self.born[name]
        return taken-born if taken and isinstance(born, int) else None

    def who(self, photo, names):
        return [ALL, *([CHILD] if any(self.child(photo, m) for m in names) else []),
                *([BORN] if any(self.born[m] is None for m in names) else [])]

    def blocks(self):
        def links(p):
            day = self.day(p)
            return [*self.photos[p].get('links', ()), *(['day:' + day.isoformat()] if day else [])]
        ids = {p: number('photo', p) for p in self.used}
        parts = evaluation.split([evaluation.Case(key, key, number('event', self.photos[p]['event']), 1,
                                                  tuple(number('related', x) for x in links(p))) for p, key in ids.items()], seed=1)
        return {p: parts[key].block for p, key in ids.items()}

    def hidden(self, turn):
        """Every photo of the blocks whose turn it is, also those that only an administrator named."""
        return {p for p, b in self.block.items() if number('measure', b) % ROUNDS == turn}

    def input(self, hidden=frozenset(), **limits):
        """The snapshot again, as if the hidden photos had just arrived without names."""
        photos = []
        for p in sorted(self.used):
            photo = self.photos[p]
            if p in hidden:
                day = self.day(p)
                photo = {k: v for k, v in photo.items() if k != 'suggested'}
                photo.update(event=f"pending-{day or ''}", names=[], named=False)
            photos.append(photo)
        data = dict(self.source.data, photos=photos, rule=dict(self.rule, **limits),
                    saved=[s for s in self.source.data['saved'] if s['photo'] not in hidden])
        return replace(self.source, data=data, files={p['photo']: self.source.files[p['photo']] for p in photos})

    def exams(self, **limits):
        """The exam of the album with all names, and the other variants and the first exam on exactly the same input."""
        seen, real = [], shared_exam.examine

        def examine(*given):
            seen.append(given)
            return real(*given)
        with patch.object(shared_exam, 'examine', examine):
            self.learn(self.input(**limits), 'all')
        answers, shared = shared_exam.ask(*seen[0]), {}
        results = {FIRST: library_exam.examine(*seen[0][:6])}
        for variant in shared_exam.VARIANTS:
            results[variant.name], shared[variant.name] = shared_exam.decide(answers, sorted(self.born), variant)
        results[EVERYBODY] = {m: dict(checked=1, passed=True) for m in self.born}
        return SimpleNamespace(results=results, shared=shared, doubtful=len(answers.doubtful))

    def learn(self, source, cache):
        """The album's own planner, started on files as the background reader starts it."""
        given, result = self.work / 'input.json', self.work / 'output.json'
        given.write_text(json.dumps(source.data), encoding='utf-8')
        execute(self.readings, given, result, self.work / f'links-{cache}.sqlite3')
        return json.loads(result.read_text(encoding='utf-8'))

    def learn_with_reasons(self, source, cache):
        """learn, and for each face with a sure suggestion why the planner does not let the album name it by itself, or None.

        The planner asks shared_exam.sure_in_time about each face that is clear and certain enough. Its answers are only noted."""
        asked, fresh = [], []
        sure, unsettled, rank = shared_exam.sure_in_time, shared_exam.unsettled, incremental.Links.rank

        def ranks(links, queries, selected, examples, faces, photos, events, code):
            who = {n: m for m, n in code.items()}
            whole = defaultdict(list)
            for key, m in examples.items():
                whole[m].append((photos[key[0]].get('month', 0), events[photos[key[0]]['event']]))

            def bind(key, items):
                result = Ranking(items)
                if result:
                    m, taken = who[result[0].member], photos[key[0]].get('month', 0)
                    result.enough = lambda: len({b for month, b in whole[m] if b != events[photos[key[0]]['event']]
                                                 and library_exam.near(self.born[m], taken, [month])}) >= 3
                return result
            found = rank(links, queries, selected, examples, faces, photos, events, code)
            return {key: bind(key, items) for key, items in found.items()}

        def watch(ranking, limits, best):
            if not isinstance(ranking, Ranking):    # a question of the exam
                return sure(ranking, limits, best)
            seen = []

            def remember():
                seen.append(best())
                return seen[-1]
            given = sure(ranking, limits, remember)
            fresh.append(bool(given))
            asked.append(None if given else SCORE if not seen else LOW if seen[0] else KEPT if ranking.enough() else FEW)
            return given

        def settle(*given):
            others = unsettled(*given)
            if fresh and fresh.pop() and others:    # about the face that was just sure, not the summary at the end
                asked[-1] = CLOSE
            fresh.clear()
            return others
        with patch.object(shared_exam, 'sure_in_time', watch), patch.object(shared_exam, 'unsettled', settle), \
                patch.object(incremental.Links, 'rank', ranks):
            output = self.learn(source, cache)
        answers, why = iter(asked), {}
        for row in output['faces']:
            said, p = row['suggestion'], row['photo']
            reason = next(answers) if row['eligible'] else SCORE if self.strong[p][row['index']] else FACE
            if said and said['strength'] == 'sure':
                if reason in (FEW, KEPT) and not self.photos[p].get('month'):
                    reason = DATE
                why.setdefault(p, []).append(reason)
        if next(answers, self) is not self:
            raise Stop('The planner asked about other faces than it returned')
        return output, why

    def twice(self):
        """{person: {event: a child under 16, or not known to be one}} where one photo shows this person twice, with a sure name.

        Somebody cannot stand there twice, so the second face is somebody else who looks the same, or a mirror, a collage or a
        picture on the wall. With all photos and all names, as the album sees them, also the photos without any name.
        Returns (that, the same where the library names neither face, {person: events with another clear face beside them})."""
        given, rank = {}, incremental.Links.rank

        def keep(links, queries, selected, examples, faces, photos, events, code):
            ranks = rank(links, queries, selected, examples, faces, photos, events, code)
            given.update(ranks=ranks, selected=selected, examples=examples, faces=faces, photos=photos, events=events, who={n: m for m, n in code.items()})
            return ranks
        with patch.object(incremental.Links, 'rank', keep):
            output = self.learn(self.source, 'whole')
        double, unnamed, beside = defaultdict(dict), defaultdict(dict), defaultdict(set)
        if not given:
            return double, unnamed, beside
        faces, photos, limits = given['faces'], given['photos'], Rule(*(self.rule[k] for k in ('score', 'margin', 'line')))

        def example(key):
            photo = photos[key[0]]
            return dict(vector=faces[key]['vector'], year=photo['year'], month=photo.get('month', 0), block=given['events'][photo['event']])
        compared, found, clear = defaultdict(list), defaultdict(dict), Counter(p for (p, _), face in faces.items() if face['strong'])
        for key in given['selected']:
            compared[given['examples'][key]].append(example(key))
        for row in output['faces']:
            if row['person'] in self.born and row['source'] != 'inside':
                found[row['photo'], row['person']][row['index']] = True
        for key, ranking in given['ranks'].items():
            m = given['who'][ranking[0].member] if ranking and faces[key]['strong'] else None
            if m in self.born and shared_exam.sure_in_time(ranking, limits, lambda: shared_exam.timely(
                    ranking, self.born[m], photos[key[0]].get('month', 0), example(key), compared[m])):
                found[key[0], m].setdefault(key[1], False)

        def apart(p, a, b):
            """Not one face that the reader found twice."""
            a, b = faces[p, a], faces[p, b]
            return any(abs(a[at]-b[at]) > (a[size]+b[size])/4 for at, size in (('x', 'width'), ('y', 'height')))
        for (p, m), at in found.items():
            event, sure = photos[p]['event'], [i for i, library in at.items() if not library]
            if clear[p] > 1:
                beside[m].add(event)
            if any(apart(p, a, b) for a in sure for b in at if a != b):
                double[m][event] = double[m].get(event, False) or self.child(p, m)
                if any(apart(p, a, b) for a in sure for b in sure if a != b):
                    unnamed[m][event] = True
        return double, unnamed, beside

    def goes_in(self, source, output, hidden, results):
        """{exam: {photo: members}} that the album would add by itself, for each exam with its results."""
        waiting = {}
        for p in hidden & self.truth.keys():
            event, photo, _ = self.index[p]
            waiting[p] = event, {k: photo[k] for k in ('id', 'date', 'dateFrom') if k in photo}
        path, added = self.work / 'index.sqlite3', {}
        with closing(sqlite3.connect(path)) as index:
            people_generation.build(index, self.db, self.readings, source, output, secrets.token_hex(16))
            rules = {m: s['auditKey'] for m, s in json.loads(index.execute('SELECT data FROM summary').fetchone()[0]).items()}

            def choose(exam):
                with closing(self.admin.store.connect()) as db:
                    db.execute('BEGIN IMMEDIATE')
                    try:
                        for table in DECISIONS:
                            db.executemany(f'DELETE FROM {table} WHERE photo=?', ((p,) for p in hidden))
                        for table in ('person_audit', 'person_sample'):
                            db.execute(f'DELETE FROM {table}')
                        db.execute('INSERT OR REPLACE INTO settings VALUES(?,?,?)', (own_adds.ANNOUNCED, '[]', ''))
                        for member, result in exam.items():
                            library_names.record(db, member, rules, result)
                        return library_names.choose(db, index, waiting, self.source.birthdays, rules, len(waiting))
                    finally:
                        db.rollback()
            for name, exam in results.items():
                added[name] = {p: {m for _, m in names} for p, (_, names) in choose(exam).items()}
            # Without the last rule: whatever goes in now was held by it.
            with patch.object(shared_edits, 'before_birth', lambda *_: ()):
                unborn = choose(results[EVERYBODY]).keys() - added[EVERYBODY].keys()
        path.unlink()
        self.held = dict.fromkeys(unborn, UNBORN)
        return added

    def reasons(self, why, hidden, added):
        """{exam: {photo: the first reason}} for the photos with a sure name that do not go in. After goes_in."""
        result = {}
        for name, chosen in added.items():
            result[name] = {}
            for p in hidden & self.truth.keys() & why.keys() - chosen.keys():
                if None not in why[p]:      # the face that came furthest counts
                    reason = max(why[p], key=REASONS.index)
                else:
                    reason = EXAM if p in added[EVERYBODY] else self.held.get(p, DECIDED)
                result[name][p] = reason
        return result


def band(value, bands):
    return UNKNOWN if value is None or value < 0 else next(name for limit, name in bands if value < limit)


def outcome(rows, name):
    """What the album says about the only face of a photo with one name: right, wrong, asked, askedOther or none."""
    said = rows[0]['suggestion']
    if not said:
        return 'none'
    if said['strength'] == 'sure':
        return 'right' if said['person'] == name else 'wrong'
    return 'asked' if said['person'] == name else 'askedOther'


class Counts:
    def __init__(self):
        self.one, self.age, self.gap = Counter(), defaultdict(Counter), defaultdict(Counter)
        self.group, self.added, self.held = Counter(), defaultdict(Counter), defaultdict(Counter)
        self.sure, self.inside, self.by = defaultdict(Counter), defaultdict(Counter), defaultdict(Counter)
        self.photos = self.faceless = self.groups = self.unclear = 0

    def named(self, album, output, hidden):
        rows, known = defaultdict(list), defaultdict(list)
        for row in output['faces']:
            rows[row['photo']].append(row)
            if row['person'] and album.day(row['photo']):    # a hidden photo has no person here
                known[row['person']].append(album.day(row['photo']))
        for p in hidden & album.truth.keys():
            truth, faces, day = album.truth[p], rows[p], album.day(p)
            self.photos += 1
            if not faces:
                self.faceless += 1
            elif len(faces) == len(truth) == 1:
                name = next(iter(truth))
                result = outcome(faces, name)
                self.unclear += result == 'none' and not faces[0]['usable']
                months = album.age(p, name)
                age = None if months is None else months//12
                gap = min((abs((day-other).days) for other in known[name]), default=None) if day else None
                given = faces[0].get('sure')
                for who in album.who(p, {name, given} - {None}):
                    self.sure[who].update({'faces': 1, 'right': given == name, 'wrong': given not in (None, name),
                                           'children': given not in (None, name) and album.child(p, name) and album.child(p, given)})
                self.one[result] += 1
                self.age[band(age, AGES)][result] += 1
                self.gap[band(gap, GAPS)][result] += 1
            else:
                self.groups += 1
                said = {s: {r['suggestion']['person'] for r in faces if r['suggestion'] and r['suggestion']['strength'] == s}
                        for s in ('sure', 'ask')}
                self.group.update(names=len(truth), right=len(truth & said['sure']), asked=len(truth & said['ask'] - said['sure']),
                                  none=len(truth - said['sure'] - said['ask']), other=len(said['sure'] - truth))

    def adds(self, album, output, kind, chosen):
        faces = Counter(r['photo'] for r in output['faces'])
        for p, names in chosen.items():
            single = faces[p] == len(album.truth[p]) == 1
            row = {'photos': 1, 'one': single, 'wrongOne': single and not names <= album.truth[p],
                   'otherGroup': not single and not names <= album.truth[p]}
            self.added[kind].update(row)
            if kind == CHOSEN:
                for m in names:
                    self.by[m].update({'photos': 1, 'wrong': m not in album.truth[p]})
            for who in album.who(p, names | album.truth[p]):
                self.inside[kind, who].update(row)


def share(part, whole):
    return f'{part} ({100*part/whole:.1f}%)' if whole else str(part)


def table(head, rows):
    widths = [max(len(str(row[i])) for row in [head, *rows]) for i in range(len(head))]
    for row in [head, *rows]:
        print('  ' + '  '.join(str(v).ljust(w) if not i else str(v).rjust(w) for i, (v, w) in enumerate(zip(row, widths))).rstrip())


def person(result):
    """Why somebody has not passed one of the proposals, in a few words."""
    return {'passed': 'passed', 'confused': 'confused with somebody', 'alone': 'too few other people',
            'few': f"only {result['checked']} of their own", 'shared': 'waits for the shared evidence'}[result['why']]


def numbered(exam):
    """[(number, person)] in the order in which the report lists them."""
    return list(enumerate(sorted(exam, key=lambda m: (-exam[m]['checked'], m)), 1))


def report(album, counts):
    c, one = counts, sum(counts.one.values())
    print(f'{c.photos} photos with names on {len({album.block[p] for p in album.truth})} separate occasions were each hidden once.')
    print(f'Not asked: {album.unjudged} with a name that is nobody of the family or from before the birth, '
          f'{album.unread} without a stored face reading, {c.faceless} on which no face was found.')
    head = ['', 'faces', 'right', 'wrong', 'asked', 'asked about another', 'no answer']

    def line(name, row):
        total = sum(row.values())
        return [name, total, *(share(row[k], total) for k in ('right', 'wrong', 'asked', 'askedOther', 'none'))]
    print('\n1. One face and one name on the photo')
    table(head, [line('all', c.one)])
    print(f'  No answer, because the face is too small or blurred to compare: {share(c.unclear, one)}')
    print('\n   By age on the photo')
    table(head, [line(k, c.age[k]) for k in [*(name for _, name in AGES), UNKNOWN] if c.age[k]])
    print('\n   By time to the nearest known photo of the same person')
    table(head, [line(k, c.gap[k]) for k in [*(name for _, name in GAPS), UNKNOWN] if c.gap[k]])
    print(f'\n2. Several faces or names on the photo ({c.groups} photos)')
    names = c.group['names']
    table(['names of the library', 'given', 'asked', 'no answer'],
          [[names, *(share(c.group[k], names) for k in ('right', 'asked', 'none'))]])
    print(f"  Given, but not among the names of the library: {c.group['other']}. "
          'Some of them can be right: a library does not name everybody.')
    print('\n3. The exam, and what goes into the album by itself. The album uses C')
    rows = []
    for name, exam in c.exams.results.items():
        a, shared = c.added[name], c.exams.shared.get(name)
        rows.append([name, '' if name == EVERYBODY else sum(bool(e and e['passed']) for e in exam.values()),
                     f"{shared['checked']}, {shared['wrong']} wrong, needs {needed(shared['wrong'], WRONG)}" if shared else '',
                     shared['pairs'] if shared else '', share(a['photos'], c.photos), a['one'], share(a['wrongOne'], a['one']),
                     a['photos']-a['one'], share(a['otherGroup'], a['photos']-a['one'])])
    table(['', 'people passed', 'shared occasions', 'confused pairs', 'photos go in', 'one face', 'of these wrong', 'groups',
           'with a name not in the library'], rows)
    print(f'  Photos where the library itself may have the wrong name, to ask the family about: {c.exams.doubtful}')
    print('\n   Photos with a sure name that do not go in, by the first reason')
    shown = [FIRST, CHOSEN, EVERYBODY]
    table(['', *shown], [[reason, *(c.held[name][reason] for name in shown)] for reason in REASONS]
          + [['together', *(sum(c.held[name].values()) for name in shown)]])
    print('  A rule of the import, such as "at least two people", is not part of this measurement.')
    print('\n4. Each person')
    first, now = c.exams.results[FIRST], c.exams.results[CHOSEN]
    for n, m in numbered(now):
        print(f"  Person {n}: {person(now[m])}. Occasions with a sure name: {now[m]['checked']}, {now[m]['wrong']} wrong. "
              f"The first exam: {'passed' if first[m]['passed'] else 'not passed'}")
        print('    ' + '. '.join(f'{v.name[0]}: {person(c.exams.results[v.name][m])}' for v in shared_exam.VARIANTS))
    print('\n   Children, and people without a birthday')
    rows = [[who, c.sure[who]['faces'], *(share(c.sure[who][k], c.sure[who]['faces']) for k in ('right', 'wrong')), c.sure[who]['children'],
             *(c.inside[CHOSEN, who][k] for k in ('photos', 'wrongOne', 'otherGroup'))] for who in (ALL, CHILD, BORN) if c.sure[who]['faces']]
    table(['', 'single faces', 'sure and right', 'sure and wrong', 'both of them children', 'photos go in', 'one face wrong', 'group not in library'], rows)
    print('\n   Surely the same person twice on one photo: events. Somebody else looks like this person, or it is a mirror, a collage or a picture')
    double, unnamed, beside = album.twice()
    rows = [[f'Person {n}', len(beside[m] | double[m].keys()), len(double[m]), sum(double[m].values()), len(unnamed[m]), c.by[m]['photos'], c.by[m]['wrong']]
            for n, m in numbered(now)]
    table(['', 'events with others', 'twice', 'under 16 there', 'no library name on either', 'photos go in with this name', 'name not in the library'], rows)
    for least in (2, 3):
        stop = {m for m in now if len(double[m]) >= least}
        print(f'  A rule "twice in {least} events" would stop {len(stop)} people, '
              f"{sum(bool(now[m]['passed']) for m in stop)} of them passed: {sum(c.by[m]['photos'] for m in stop)} names on photos that go in, "
              f"{sum(c.by[m]['wrong'] for m in stop)} of these names not in the library")


def limits(album):
    base = album.rule['score'], album.rule['margin']
    return [base, *((round(base[0]+s*STEP['score'], 3), round(base[1]+m*STEP['margin'], 3))
                    for s, m in ((-1, 0), (1, 0), (0, -1), (0, 1)))]


def measure(folder, web, quick=False):
    with tempfile.TemporaryDirectory(prefix='.measure-', dir=folder) as work:
        album = Album(folder, web, Path(work))
        if not album.truth:
            raise Stop('No photo with a face reading has a name of the library')
        steps = {}

        def once(score, margin):
            counts = Counts()
            # A fifth fewer names can fail an exam that the album passes. The permission is that of all names,
            # what the album knows about a hidden face comes from the rest alone.
            counts.exams = album.exams(score=score, margin=margin)
            for turn in range(ROUNDS):
                hidden = album.hidden(turn)
                if not hidden & album.truth.keys():
                    continue
                source = album.input(hidden, score=score, margin=margin)
                output, why = album.learn_with_reasons(source, turn)
                counts.named(album, output, hidden)
                added = album.goes_in(source, output, hidden, counts.exams.results)
                for name, chosen in added.items():
                    counts.adds(album, output, name, chosen)
                for name, held in album.reasons(why, hidden, added).items():
                    counts.held[name].update(held.values())
            return counts
        for score, margin in limits(album)[:1 if quick else None]:
            steps[score, margin] = once(score, margin)
        base = next(iter(steps))
        report(album, steps[base])
        if not quick:
            print('\n5. One step more or less. The first line is the rule of today')
            rows = []
            for (score, margin), c in steps.items():
                one, row = sum(c.one.values()), [f'{score:.2f} / {margin:.2f}']
                row += [share(c.one['right'], one), share(c.one['wrong'], one)]
                a = c.added[CHOSEN]
                row += [sum(bool(e['passed']) for e in c.exams.results[CHOSEN].values()), a['photos'], a['wrongOne'], a['otherGroup']]
                rows.append(row)
            table(['limit / margin', 'right', 'wrong', 'passed', 'go in', 'one face wrong', 'group not in library'], rows)
        return steps


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('folder', type=Path, help='a copy of the album folder')
    parser.add_argument('--web', type=Path, help='the web folder, when it is not inside FOLDER')
    parser.add_argument('--quick', action='store_true', help='without the table of other limits')
    args = parser.parse_args()
    start = time.monotonic()
    try:
        measure(args.folder, args.web or args.folder / 'web', args.quick)
    except Stop as error:
        return str(error)
    except Exception as error:
        # A message can hold a path, a name or an id. The place in the code is enough to find the fault.
        at, places = error.__traceback__, []
        while at:
            places.append(f'{Path(at.tb_frame.f_code.co_filename).name}:{at.tb_lineno}')
            at = at.tb_next
        return f"Stopped by {type(error).__name__} at {' > '.join(places)}"
    print(f'\n{time.monotonic()-start:.0f} s')


if __name__ == '__main__':
    sys.exit(main())
