"""Measure how well an album knows faces, compared with the names of the photo library. Prints only shares and counts.

    album/.venv/bin/python -B scripts/measure-names.py FOLDER [--web FOLDER] [--quick] [--right-time]

FOLDER is a copy of an album: `album.sqlite3`, the face readings beside it (`album.sqlite3.readings-v2.sqlite3`) and `web/`.
The pictures are not needed. The names of a fifth of the photos are hidden, the album's own code learns from the rest and
names the hidden faces, and that five times, so that each photo is asked once. Days, events, series and copies stay
together: no near-twin of a hidden face is among the known ones.

--right-time measures one more proposal: the three examples that decide on a sure name are picked only from the right time.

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

from hosting import face_audit, library_names, own_adds, people_generation, people_input, shared_edits
from hosting.shared_edits import Admin, Store
from hosting.uploads import UploadStore
from recognition import evaluation, incremental, library_exam, shared_exam
from recognition.calibration import number
from recognition.library_exam import EACH, OTHERS, PEOPLE, WRONG, within
from recognition.plan import execute
from recognition.read import VERSION

ROUNDS = 5
TODAY, EVERYBODY = 'today', 'as if everybody had passed'
BEST = shared_exam.VARIANTS[2].name     # the one that the table of other limits shows beside today's
library_exam_today = library_exam.examine
# Why a photo with a sure name does not go in, in the order in which the album asks. The first four stand in
# recognition.plan, the others in library_names.choose.
FACE, SCORE, DATE, YEAR, GROWN, FEW, KEPT, LOW = (
    'the face is not clear enough for a name by itself', 'sure enough for a suggestion, below the limit for a name by itself',
    'the photo has no certain date', 'no birthday, and one of the three best examples is over a year away or undated',
    'a child, and one of the three best examples is from another age or undated',
    'fewer than three occasions of this person from the right time',
    'the same, but the library has them and the album compares with 64 examples of a person',
    'not sure enough with the examples from the right time')
DECIDED, UNBORN, ALONE_YEAR, ALONE_CHILD, EXAM = (
    'a decision or an open question about the photo', 'before the birth of somebody on it',
    'no birthday, and no photo of them alone from that year', 'a child, and no photo of them alone within two years',
    'the person has not passed the exam')
REASONS = (FACE, SCORE, DATE, YEAR, GROWN, FEW, KEPT, LOW, DECIDED, UNBORN, ALONE_YEAR, ALONE_CHILD, EXAM)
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
    """The people who come into question for one face, with what the rule of the right time needs."""
    best = enough = None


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
        self.unread, self.right_time = 0, False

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
        self.born = {p['id']: p['born'] for p in data['people']}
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
        taken, born = self.photos[photo].get('month'), self.born[name]
        return bool(taken) and born is not None and taken-born < library_exam.ADULT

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
        """The album with all names: its exam of today, and the proposals of shared_exam on exactly the same input."""
        seen = []

        def examine(*given):
            seen.append(given)
            return library_exam_today(*given)
        with patch.object(library_exam, 'examine', examine):
            output = self.learn(self.input(**limits), 'all')
        results, shared = {TODAY: {m: s.get('exam') for m, s in output['people'].items()}}, {}
        answers = shared_exam.ask(*seen[0], {(s['photo'], m) for s in self.source.data['saved'] for m in s['is_not']},
                                  right_time=self.right_time)
        for variant in shared_exam.VARIANTS:
            results[variant.name], shared[variant.name] = shared_exam.decide(answers, sorted(self.born), variant)
        results[EVERYBODY] = {m: dict(checked=1, enough=True, passed=True) for m in self.born}
        return SimpleNamespace(results=results, shared=shared, doubtful=len(answers.doubtful))

    def learn(self, source, cache):
        """The album's own planner, started on files as the background reader starts it."""
        given, result = self.work / 'input.json', self.work / 'output.json'
        given.write_text(json.dumps(source.data), encoding='utf-8')
        execute(self.readings, given, result, self.work / f'links-{cache}.sqlite3')
        return json.loads(result.read_text(encoding='utf-8'))

    def learn_with_reasons(self, source, cache):
        """learn, and for each face with a sure suggestion why the planner does not let the album name it by itself, or None.

        The planner asks library_exam.sure about each face that is clear and certain enough. Its answers are only noted."""
        asked, sure, examine, rank = [], library_exam.sure, library_exam.examine, incremental.Links.rank

        def ranks(links, queries, selected, examples, faces, photos, events, code):
            """The rankings as they are. Each can also say what the examples from the right time say about its first person."""
            who = {n: m for m, n in code.items()}
            compared, whole = defaultdict(list), defaultdict(list)

            def example(key):
                photo = photos[key[0]]
                return dict(vector=faces[key]['vector'], year=photo['year'], month=photo.get('month', 0), block=events[photo['event']])
            for key in selected:
                compared[examples[key]].append(example(key))
            for key, m in examples.items():
                whole[m].append((photos[key[0]].get('month', 0), events[photos[key[0]]['event']]))

            def bind(key, items):
                result = Ranking(items)
                if result:
                    m, taken = who[result[0].member], photos[key[0]].get('month', 0)
                    result.best = lambda: shared_exam.timely(result, self.born[m], taken, example(key), compared[m])
                    result.enough = lambda: len({b for month, b in whole[m] if b != events[photos[key[0]]['event']]
                                                 and library_exam.near(self.born[m], taken, [month])}) >= 3
                return result
            found = rank(links, queries, selected, examples, faces, photos, events, code)
            return {key: bind(key, items) for key, items in found.items()}

        def in_time(ranking, limits):
            seen = []

            def best():
                seen.append(ranking.best())
                return seen[-1]
            given = shared_exam.sure_in_time(ranking, limits, best)
            asked.append(None if given else SCORE if not seen else LOW if seen[0] else KEPT if ranking.enough() else FEW)
            return given

        def watch(ranking, limits, fits):
            if self.right_time and isinstance(ranking, Ranking):    # the exam of today asks with plain lists
                return in_time(ranking, limits)
            seen = []

            def remember(member, used):
                seen.append(fits(member, used))
                return seen[-1]
            given = sure(ranking, limits, remember)
            asked.append(None if given else 'age' if seen == [False] else SCORE)
            return given

        def exam(*given):
            result = examine(*given)
            asked.clear()       # the exam asks the same function about its own questions
            return result
        with patch.object(library_exam, 'sure', watch), patch.object(library_exam, 'examine', exam), \
                patch.object(incremental.Links, 'rank', ranks):
            output = self.learn(source, cache)
        answers, why = iter(asked), {}
        for row in output['faces']:
            said, p = row['suggestion'], row['photo']
            reason = next(answers) if row['eligible'] else SCORE if self.strong[p][row['index']] else FACE
            if said and said['strength'] == 'sure':
                if reason in ('age', FEW, KEPT) and not self.photos[p].get('month'):
                    reason = DATE
                elif reason == 'age':
                    reason = YEAR if self.born[said['person']] is None else GROWN
                why.setdefault(p, []).append(reason)
        if next(answers, self) is not self:
            raise Stop('The planner asked about other faces than it returned')
        return output, why

    def goes_in(self, source, output, hidden, results):
        """{exam: {photo: members}} that the album would add by itself, for each exam with its results."""
        waiting = {}
        for p in hidden & self.truth.keys():
            event, photo, _ = self.index[p]
            waiting[p] = event, {k: photo[k] for k in ('id', 'date', 'dateFrom') if k in photo}
        rest = SimpleNamespace(site_settings=self.admin.store.site_settings, events=lambda: [
            {**e, 'photos': [p for p in e.get('photos', ()) if p['id'] not in hidden]} for e in self.events])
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
                        return library_names.choose(db, index, waiting, rest, self.source.birthdays, rules, len(waiting))
                    finally:
                        db.rollback()
            for name, exam in results.items():
                added[name] = {p: {m for _, m in names} for p, (_, names) in choose(exam).items()}
            # Without the last rule, and then without the last two: whatever goes in now was held by the rule left out.
            everybody = added[EVERYBODY]
            with patch.object(face_audit, 'eligible_age', lambda *_: True):
                young = {p: names for p, (_, names) in choose(results[EVERYBODY]).items() if p not in everybody}
                with patch.object(shared_edits, 'before_birth', lambda *_: ()):
                    unborn = choose(results[EVERYBODY]).keys() - everybody.keys() - young.keys()
        path.unlink()
        self.held = dict.fromkeys(unborn, UNBORN)
        for p, names in young.items():
            item = waiting[p][1]
            self.held[p] = (DATE if not item.get('date') or item.get('dateFrom') in library_names.GUESSED else
                            ALONE_YEAR if any(not self.source.birthdays.get(m) for _, m in names) else ALONE_CHILD)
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
        self.sure, self.inside = defaultdict(Counter), defaultdict(Counter)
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
                taken, born = album.photos[p].get('month'), album.born[name]
                age = (taken-born)//12 if taken and born is not None else None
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
            for who in album.who(p, names | album.truth[p]):
                self.inside[kind, who].update(row)


def share(part, whole):
    return f'{part} ({100*part/whole:.1f}%)' if whole else str(part)


def table(head, rows):
    widths = [max(len(str(row[i])) for row in [head, *rows]) for i in range(len(head))]
    for row in [head, *rows]:
        print('  ' + '  '.join(str(v).ljust(w) if not i else str(v).rjust(w) for i, (v, w) in enumerate(zip(row, widths))).rstrip())


def needed(wrong, limit):
    """The smallest number of cases that passes with so many wrong ones."""
    low, high = wrong, 1
    while not within(high, wrong, limit):
        low, high = high, high*2
    while high-low > 1:
        middle = (low+high)//2
        low, high = (low, middle) if within(middle, wrong, limit) else (middle, high)
    return high


def missing(exam):
    """Which numbers of an exam are not reached yet."""
    result = []
    for count, wrong, limit, what in ((exam['checked'], exam['wrong'], WRONG, 'occasions with a sure name'),
                                      (exam['others'], exam['mistaken'], OTHERS, 'occasions of other people')):
        if not within(count, wrong, limit):
            result.append(f'{what}: {count} with {wrong} wrong, needs {needed(wrong, limit)}')
    if exam['otherPeople'] < PEOPLE:
        result.append(f"other people with {EACH} occasions: {exam['otherPeople']}, needs {PEOPLE}")
    return result


def person(result):
    """Why somebody has not passed one of the proposals, in a few words."""
    return {'passed': 'passed', 'confused': 'confused with somebody', 'alone': 'too few other people',
            'few': f"only {result['checked']} of their own", 'shared': 'waits for the shared evidence'}[result['why']]


def numbered(today):
    """[(number, person)] in the order in which the report lists them."""
    return list(enumerate(sorted((m for m in today if today[m]), key=lambda m: (-today[m]['checked'], -today[m]['others'])), 1))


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
    print('\n3. The exam of today and the proposals, and what goes into the album by itself')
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
    shown = [TODAY, BEST, EVERYBODY]
    table(['', *shown], [[reason, *(c.held[name][reason] for name in shown)] for reason in REASONS]
          + [['together', *(sum(c.held[name].values()) for name in shown)]])
    print('  A rule of the import, such as "at least two people", is not part of this measurement.')
    print('\n4. Each person')
    today = c.exams.results[TODAY]
    for n, m in numbered(today):
        exam = today[m]
        print(f'  Person {n}, today: ' + ('passed' if exam['passed'] else 'no clear face with this name alone' if not exam['others'] else
                                          'not passed. ' + '; '.join(missing(exam))))
        if exam['others']:
            print('    ' + '. '.join(f'{v.name[0]}: {person(c.exams.results[v.name][m])}'
                                     for v in shared_exam.VARIANTS))


def compare(old, new):
    """The rule of the right time beside the rule of today, on the same photos."""
    print('\n6. Examples only from the right time, beside the rule of today')
    print('   A name by itself, before the exam, on photos with one face and one name')
    both = (('today', old), ('right time', new))
    groups = [who for who in (ALL, CHILD, BORN) if any(c.sure[who]['faces'] or c.inside[EVERYBODY, who]['photos'] for _, c in both)]
    table(['', '', 'faces', 'right', 'wrong', 'both of them children'],
          [[who, rule, c.sure[who]['faces'], *(share(c.sure[who][k], c.sure[who]['faces']) for k in ('right', 'wrong')),
            c.sure[who]['children']] for who in groups for rule, c in both])
    for name in (BEST, EVERYBODY):
        print('\n   What goes in, ' + (f'with exam {name}' if name == BEST else name))
        rows = []
        for who in groups:
            for rule, c in both:
                a, passed = c.inside[name, who], sum(bool(e['passed']) for e in c.exams.results[name].values())
                rows.append([who, rule, passed if name == BEST and who == ALL else '', a['photos'], a['one'], share(a['wrongOne'], a['one']),
                             a['photos']-a['one'], share(a['otherGroup'], a['photos']-a['one'])])
        table(['', '', 'people passed', 'photos', 'one face', 'of these wrong', 'groups', 'with a name not in the library'], rows)
    shared = new.exams.shared[BEST]
    print(f"  Shared occasions of exam C with this rule: {shared['checked']}, {shared['wrong']} wrong, "
          f"needs {needed(shared['wrong'], WRONG)}. Confused pairs: {shared['pairs']}")
    today = old.exams.results[TODAY]
    for n, m in numbered(today):
        if today[m]['others']:
            print(f'  Person {n} with exam C: {person(old.exams.results[BEST][m])}. '
                  f'With the right time: {person(new.exams.results[BEST][m])}')
    print('\n   Photos with a sure name that do not go in with this rule, by the first reason')
    shown = [BEST, EVERYBODY]
    table(['', *shown], [[reason, *(new.held[name][reason] for name in shown)] for reason in REASONS if new.held[EVERYBODY][reason] or new.held[BEST][reason]])


def limits(album):
    base = album.rule['score'], album.rule['margin']
    return [base, *((round(base[0]+s*STEP['score'], 3), round(base[1]+m*STEP['margin'], 3))
                    for s, m in ((-1, 0), (1, 0), (0, -1), (0, 1)))]


def measure(folder, web, quick=False, right_time=False):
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
                for name in (TODAY, BEST):
                    a = c.added[name]
                    row += [sum(bool(e and e['passed']) for e in c.exams.results[name].values()), a['photos'], a['wrongOne'], a['otherGroup']]
                rows.append(row)
            table(['limit / margin', 'right', 'wrong', *(f'{name[:5].rstrip()}{text}' for name in ('today', 'C') for text in (
                ': passed', ': go in', ': one face wrong', ': group not in library'))], rows)
        if right_time:
            album.right_time = True
            steps['right time'] = once(*base)
            compare(steps[base], steps['right time'])
        return steps


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('folder', type=Path, help='a copy of the album folder')
    parser.add_argument('--web', type=Path, help='the web folder, when it is not inside FOLDER')
    parser.add_argument('--quick', action='store_true', help='without the table of other limits')
    parser.add_argument('--right-time', action='store_true', help='also with examples only from the right time')
    args = parser.parse_args()
    start = time.monotonic()
    try:
        measure(args.folder, args.web or args.folder / 'web', args.quick, args.right_time)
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
