"""The exam on the names of a photo library, with invented vectors only."""
import io
import json
import unittest
from unittest.mock import patch
try:
    import numpy as np
except ModuleNotFoundError:
    raise unittest.SkipTest('optional recognition dependencies')

import test_admin
from . import library_exam, shared_exam
from .library_exam import OTHERS, WRONG, near, upper, within
from .matcher import Rule
from .plan import plan

LIMITS = Rule(.68, .10, .40)
MAY = 2020*12+4
UNIT = np.eye(128, dtype=np.float32)


def examine(photos, faces, labels, members, limits, born=None):
    return library_exam.examine(photos, faces, labels, members, limits, born or {})


def mix(a, b, cosine):
    return (cosine*UNIT[a] + (1-cosine**2)**.5*UNIT[b]).astype(np.float32)


def library(*people, per_event=1):
    """people: (name, vector, number of photos)."""
    photos, faces, labels = {}, {}, {}
    for name, vector, amount in people:
        for n in range(amount):
            p = f'{len(photos)}'
            photos[p] = dict(year=2020, month=MAY, event=f'{name}-{n//per_event}')
            faces[p, 0] = dict(strong=True, vector=vector)
            labels[p, 0] = (name, 'single')
    return photos, faces, labels, sorted({p[0] for p in people})


class ExamTests(unittest.TestCase):
    def test_limits_are_exact(self):
        for n, wrong, limit, expected in ((148, 0, WRONG, False), (149, 0, WRONG, True), (235, 1, WRONG, False),
                                          (236, 1, WRONG, True), (597, 0, OTHERS, False), (598, 0, OTHERS, True),
                                          (0, 0, WRONG, False), (50_000, 900, WRONG, True), (50_000, 990, WRONG, False)):
            self.assertIs(within(n, wrong, limit), expected, (n, wrong))
            if n:
                self.assertEqual(upper(n, wrong) <= limit, expected)
        self.assertIsNone(upper(0, 0))
        self.assertEqual(upper(3, 3), 1.0)

    def test_pass_and_too_few(self):
        data = library(*((m, UNIT[i], 220) for i, m in enumerate('abcd')), ('few', UNIT[9], 100))
        result = examine(*data, LIMITS)
        for m in 'abcd':
            self.assertEqual({k: result[m][k] for k in ('checked', 'wrong', 'others', 'mistaken')},
                             dict(checked=220, wrong=0, others=760, mistaken=0))
            self.assertTrue(result[m]['passed'])
        self.assertEqual((result['few']['enough'], result['few']['passed']), (False, False))
        self.assertEqual(result, examine(*data, LIMITS))

    def test_one_other_person_is_not_enough_however_many_occasions(self):
        for sizes, people, enough in (((620, 620), 1, False), ((620, 310, 310), 2, False),
                                      ((620, 300, 300, 19), 2, False), ((620, 300, 300, 20), 3, True)):
            result = examine(*library(*((m, UNIT[i], n) for i, (m, n) in enumerate(zip('abcd', sizes)))), LIMITS)['a']
            self.assertEqual((result['otherPeople'], result['enough'], result['passed']), (people, enough, enough), sizes)

    def test_other_people_need_enough_occasions(self):
        result = examine(*library(('a', UNIT[0], 400), ('b', UNIT[1], 400)), LIMITS)
        self.assertEqual((result['a']['checked'], result['a']['others'], result['a']['enough']), (400, 400, False))

    def test_many_photos_of_one_occasion_are_one_case(self):
        result = examine(*library(*((m, UNIT[i], 220) for i, m in enumerate('abcd')), per_event=11), LIMITS)
        self.assertEqual((result['a']['checked'], result['a']['others'], result['a']['enough']), (20, 60, False))

    def test_wrong_name_counts_for_the_person_who_was_named(self):
        photos, faces, labels, members = library(*((m, UNIT[i], 250) for i, m in enumerate('abcd')))
        for p in [p for p, _ in labels if labels[p, 0][0] == 'a'][:8]:
            faces[p, 0] = dict(strong=True, vector=UNIT[1])
        result = examine(photos, faces, labels, members, LIMITS)
        self.assertEqual((result['b']['wrong'], result['b']['passed']), (8, False))
        self.assertEqual((result['a']['wrong'], result['a']['passed']), (0, True))

    def test_stranger_like_a_sibling_fails_without_any_wrong_family_name(self):
        result = examine(*library(('a', UNIT[0], 250), ('b', UNIT[1], 250), ('c', UNIT[2], 250), ('d', mix(2, 3, .8), 250)), LIMITS)
        for m in 'cd':
            self.assertEqual((result[m]['wrong'], result[m]['mistaken'], result[m]['passed']), (0, 250, False))
        self.assertTrue(result['a']['passed'])

    def test_weak_undated_and_other_labels_are_no_questions(self):
        photos, faces, labels, members = library(*((m, UNIT[i], 220) for i, m in enumerate('abcd')))
        mine = [k for k in labels if labels[k][0] == 'a']
        photos[mine[0][0]]['year'] = 0
        faces[mine[1]]['strong'] = False
        labels[mine[2]] = ('a', 'parent')
        self.assertEqual(examine(photos, faces, labels, members, LIMITS)['a']['checked'], 217)


    def test_examples_for_a_child_are_from_about_the_same_age(self):
        born = 2020*12
        for months, example, expected in ((24, 12, True), (24, 11, False), (24, 36, True), (24, 37, False),   # two years old
                                          (4, 1, True), (4, 0, False), (120, 96, True), (120, 95, False),
                                          (191, 100, False), (192, 0, True), (-1, 0, False)):                # 16 is grown up
            self.assertIs(near(born, born+months, [born+months, born+example]), expected, (months, example))
        self.assertFalse(near(born, 0, [born]))
        self.assertFalse(near(born, born+24, [born+24, 0]))
        for example, expected in ((12, True), (13, False)):                                                  # no birthday
            self.assertIs(near(None, 5000, [5000-example]), expected)

    def test_a_child_is_examined_by_the_same_rule(self):
        photos, faces, labels, members = library(*((m, UNIT[i], 220) for i, m in enumerate('abcd')))
        for n, p in enumerate(p for p, _ in labels if labels[p, 0][0] == 'a'):
            photos[p]['month'] = MAY-12*(n % 11)     # a face that never changed, over ten years
        grown, child = (examine(photos, faces, labels, members, LIMITS, dict(a=MAY-months))['a'] for months in (400, 125))
        self.assertEqual((grown['checked'], grown['passed']), (220, True))
        self.assertLess(child['checked'], 149)
        self.assertFalse(child['enough'])


class PlannedExamTests(unittest.TestCase):
    def planned(self, suggested=(), baby=False, like=None, saved=(), recent=None, family=None, named=0, pairs=()):
        people = [dict(id=m, kind='member', **({'adultSince': int(born[6:])} if isinstance(born, str) else {'born': born}))
                  for m, born in (family or dict.fromkeys('abcd')).items()]
        if baby:
            people[0]['born'] = MAY-24    # Mia, two years old. A new baby looks like her first photos.
        photos, readings = [], {}
        for n in range(880):
            m = 'abcd'[n % 4]
            item = dict(photo=str(n), year=2020, month=MAY, names=[m], named=True, event='e'+str(n))
            if n in suggested:
                item['suggested'] = True
            photos.append(item)
            readings[str(n)] = [self.face((like or {}).get(n, UNIT[n % 4]))]
            if baby and m == 'a' and n % 8:
                item.update(month=MAY-24, year=2018)
                readings[str(n)] = [self.face(UNIT[70])]
            if recent is not None and m == 'a':
                # Anna without a birthday: her best examples are over three years old. `recent` others are from this month,
                # all among the 64 photos of her that the album compares with.
                old = str(n) not in sorted(map(str, range(0, 880, 4)))[:recent]
                item.update(month=MAY-40*old, year=2020-3*old)
                readings[str(n)] = [self.face(UNIT[0] if old else mix(0, 60, .95))]
        for n in range(named):
            photos.append(dict(photo=f'eva{n}', year=2020, month=MAY, names=['e'], named=True, event=f'eva{n}'))
            readings[f'eva{n}'] = [self.face(UNIT[90])]
        for key, vectors in dict(one=[UNIT[0]], group=[UNIT[1], UNIT[50]], close=[mix(2, 60, .69)], twice=[UNIT[3], UNIT[3]],
                                 new=[mix(70, 71, .9)]).items():
            photos.append(dict(photo=key, year=2020, month=MAY, names=[], named=False, event='pending-2020-01-01'))
            readings[key] = [self.face(v, .2+.4*i) for i, v in enumerate(vectors)]
        for n, pair in enumerate(pairs):        # two faces like Anna on one photo
            pair = dict(dict(event=f'pair{n}', names=[], links=[], x=(.2, .6)), **pair)
            photos.append(dict(photo=f'pair{n}', year=2020, month=MAY, named=bool(pair['names']), **{k: pair[k] for k in ('event', 'names', 'links')}))
            readings[f'pair{n}'] = [self.face(UNIT[0], x) for x in pair['x']]
        rule = dict(version='test', score=.68, margin=.10, line=.40, calibrate=True)
        return plan(dict(interface=2, rule=rule, people=people, photos=photos, saved=list(saved), hints=[]), readings,
                    dict.fromkeys(readings, (400, 300)))

    @staticmethod
    def face(vector, x=.5):
        return dict(x=x, y=.5, size=.2, width=.2, height=.2, strong=True, usable=True, vector=vector)

    def test_summary_and_sure_faces(self):
        result = self.planned()
        self.assertTrue(result['people']['a']['exam']['passed'])
        self.assertEqual(result['people']['a']['exam']['checked'], 220)
        sure = {(r['photo'], r['index']): r['sure'] for r in result['faces'] if r.get('sure')}
        # The unknown second face stays unnamed. One person twice on a photo is a contradiction.
        self.assertEqual(sure, {('one', 0): 'a', ('group', 0): 'b', ('close', 0): 'c'})
        self.assertEqual(result['names'], [])

    def test_old_examples_do_not_hold_a_name_back_when_three_from_the_right_time_agree(self):
        for recent, sure in ((40, 'a'), (3, 'a'), (2, None), (0, None)):
            result = self.planned(recent=recent)
            self.assertTrue(result['people']['a']['exam']['passed'])
            row = next(r for r in result['faces'] if r['photo'] == 'one')
            self.assertEqual((row['suggestion'], row.get('sure')), (dict(person='a', strength='sure'), sure), recent)

    def test_a_child_waits_while_somebody_of_about_that_age_is_hardly_known(self):
        born = dict(a=MAY-60, b=1980*12, c=1980*12, d=1980*12)
        for eva, others in (((MAY-30, 0), ['e']), ((MAY-30, 9), ['e']), ((MAY-30, 10), []), ((MAY-60-48, 0), []), ((1980*12, 0), []),
                            ((None, 0), ['e']), ((None, 10), []), (('adult:2000', 0), [])):
            with self.subTest(eva=eva):
                result = self.planned(family=dict(born, e=eva[0]), named=eva[1])
                rows = {r['photo']: r for r in result['faces'] if not r['photo'].isdigit()}
                self.assertEqual(rows['one'].get('sure'), None if others else 'a')
                self.assertEqual(rows['one']['suggestion'], dict(person='a', strength='sure'))      # a question
                self.assertEqual(rows['close']['sure'], 'c')        # an adult has nothing to do with it
                exam = result['people']['a']['exam']
                self.assertEqual((exam['passed'], exam['unknown'], exam['unknownAge']), (True, others, others if eva[0] is None else []))
                self.assertEqual(result['people']['c']['exam']['unknown'], [])

    def test_one_person_twice_on_photos_of_two_events_is_somebody_else_too(self):
        def answer(photo, x, who=None, no=(), nobody=False):
            return {'id': f'{photo}{x}', 'photo': photo, 'x': x, 'y': .5, 'size': .2, 'width': 400, 'height': 300, 'nobody': nobody, 'is_not': list(no), 'is': who}
        for pairs, saved, found in (
                ([{}], (), 0), ([{}, {}], (), 2), ([{}, {}, {}], (), 3),
                ([dict(event='day')]*4, (), 0),                                     # a mirror and a picture on the wall at one event
                ([dict(links=['copy'])]*4, (), 0),                                  # one collage, saved on several days
                ([dict(x=(.5, .52))]*4, (), 0),                                     # one face that was found twice
                ([dict(names=['a'])]*2, (), 2),
                ([{}, {}], [answer('pair0', .2, 'a')], 2),                          # the other face is still open
                ([{}, {}], [answer('pair0', .2, 'a'), answer('pair0', .6, nobody=True)], 0),    # a mirror that somebody set aside
                ([{}, {}], [answer('pair0', .6, no=['a'])], 0)):                    # somebody says that this is not Anna
            with self.subTest(pairs=pairs, saved=saved):
                result = self.planned(pairs=pairs, saved=saved)
                rows = {r['photo']: r for r in result['faces'] if not r['photo'].isdigit()}
                self.assertEqual(rows['one'].get('sure'), None if found else 'a')
                self.assertEqual(rows['one']['suggestion'], dict(person='a', strength='sure'))      # a question
                self.assertEqual(rows['close']['sure'], 'c')
                self.assertEqual({m: s['exam']['twice'] for m, s in result['people'].items()}, dict(a=found, b=0, c=0, d=0))
                self.assertTrue(result['people']['a']['exam']['passed'])

    def test_a_new_baby_does_not_get_the_name_of_the_older_child(self):
        result = self.planned(baby=True)
        self.assertTrue(result['people']['a']['exam']['passed'])
        rows = {r['photo']: r for r in result['faces'] if not r['photo'].isdigit()}
        self.assertEqual(rows['one']['sure'], 'a')
        self.assertEqual(rows['new']['suggestion'], dict(person='a', strength='sure'))    # a question, no name
        self.assertNotIn('sure', rows['new'])

    def test_a_name_of_the_library_that_looks_like_a_mistake(self):
        answer = dict(id='s', photo='1', x=.5, y=.5, size=.2, width=400, height=300, nobody=False, is_not=[], **{'is': None})
        asked, no, yes = (self.planned(like={1: UNIT[0]}, saved=saved) for saved in (
            (), [dict(answer, is_not=['b'])], [dict(answer, **{'is': 'b'})]))      # Ben by name, Anna by the face
        self.assertEqual(asked['doubts'], [dict(photo='1', index=0, person='b', other='a')])
        exam = lambda result: [result['people']['a']['exam'][k] for k in ('checked', 'wrong', 'passed')]
        self.assertEqual(exam(asked), [221, 1, True])       # one such name stops nobody
        self.assertEqual((exam(no), no['doubts']), ([220, 0, True], []))
        self.assertEqual((exam(yes), yes['doubts']), ([221, 1, True], []))       # a mistake of the album stays one
        self.assertEqual(self.planned()['doubts'], [])

    def test_a_name_from_a_suggestion_neither_teaches_nor_tests(self):
        mine = set(range(0, 400, 4))
        result = self.planned(suggested=mine)
        self.assertEqual(result['people']['a']['exam']['checked'], 120)
        self.assertEqual(result['people']['a']['examples'], 120)
        rows = [r for r in result['faces'] if r['photo'].isdigit() and int(r['photo']) in mine]
        self.assertFalse([r for r in rows if r['person'] or r['reference'] or r.get('sure')])
        # The album must not ask again about a name that the photo has.
        self.assertFalse([c for c in result['cards'] if c['kind'] == 'match' and any(p.isdigit() for p, _ in c['faces'])])


class WholeWayTests(test_admin.AdminBase):
    uploads = True

    def test_from_the_import_to_a_named_photo_in_the_album(self):
        """The real planner, index, permission and placement. Only the limits are wide, for a small library."""
        from hosting import auto_name, people_generation as gen, people_input, people_live, screening
        from hosting.people_worker import Reader, VERSION
        from hosting.shared_edits import opened
        from test_uploads import photo_at
        store, admin, drawn = self.server.uploads, self.server.admin, {}
        store.available = True
        self.login()

        class Screen:
            def check(self, path):
                return screening.admission(dict.fromkeys(screening.FIELDS, 0.0))

            def close(self):
                pass

        store.screening = Screen()
        store.ocr_function = lambda path: dict(suspected=False, reason='')

        def send(rows):
            batch = store.create_import(dict(source='photo-folder', library='Box'))['id']
            keys, manifest = [], []
            for i, (member, vectors) in enumerate(rows):
                n = len(drawn)+1
                data = photo_at(n*9, f'{2018+n//12}-{n%12+1:02d}-10T12:00:00')
                keys.append('upload-'+store.receive(batch, str(i), 'test.jpg', io.BytesIO(data), len(data))['id'])
                test_admin.checked(store, batch)
                manifest.append(dict(id=str(i), members=[member] if member else [], recognize=not member))
                drawn[keys[-1]] = vectors
            store.import_finish(batch, dict(photos=manifest))
            return keys

        named = send([(m, [UNIT[i]]) for m, i in (('anna', 0), ('ben', 1)) for _ in range(6)])
        self.assertTrue(set(named) <= admin.album_index().keys())
        waiting = send([('', [UNIT[0]]), ('', [UNIT[0], UNIT[1]]), ('', [UNIT[1], UNIT[7]]), ('', [UNIT[8]])])
        with opened(admin.store.db) as db:
            # Ben is a child: only his library photos from about that time count for the waiting ones.
            db.executemany('INSERT INTO person_birthday VALUES(?,?)', [('anna', '1980-01-01'), ('ben', '2012-01-01')])
            # Nobody else in the family can be a child on these photos, else the album would ask about Ben.
            db.executemany('INSERT INTO person_grown_up VALUES(?,1990)', [
                (m['id'],) for m in admin.store.site_settings()['members'] if m['id'] not in ('anna', 'ben') and m.get('kind') != 'pet'])
            db.commit()
        reader = Reader(admin.store.db, self.root/'python', self.root/'models')
        live = people_live.Live(admin, reader)
        source = people_input.snapshot(admin, include_pending=True)
        readings = {}
        for key in source.files:
            readings[key] = [dict(x=.25+.5*i, y=.5, width=.2, height=.2, size=.2, usable=True, strong=True, vector=v)
                             for i, v in enumerate(drawn.get(key, []))]
        reader.save([(key, stamp, VERSION, json.dumps([dict(f, vector=f['vector'].astype('<f4').tobytes().hex()) for f in readings[key]]),
                      480, 320) for key, (_, stamp) in source.files.items()])
        # Ids are new in every run. With so few occasions chance can put nearly all of one person into one round, and then
        # nobody is left to learn from. Here the rounds take turns.
        turns, real = iter(range(10**6)), shared_exam.number
        with patch.multiple(shared_exam, WRONG=.7, OWN=1, OTHERS=1, CHOSEN=shared_exam.Variant('small', True, True, 1),
                            number=lambda kind, value: next(turns) if kind == 'exam' else real(kind, value)):
            result = plan(source.data, readings, dict.fromkeys(readings, (480, 320)))
        self.assertTrue(result['people']['anna']['exam']['passed'] and result['people']['ben']['exam']['passed'])
        with opened(admin.store.db) as db:
            generation = gen.prepare(admin.store.db, reader.path, source, result, gen.revision(db))
            db.execute("INSERT INTO settings VALUES('people.announced','[]','')")
            auto_name.prepare(admin.store, generation)(db)
            # This fixture ran the face planner directly for the whole import. Finish its queued work too.
            db.execute("""UPDATE processing_job SET state='done',cursor=total
                          WHERE kind='index-new' AND module='faces' AND state='queued'""")
            db.commit()
            gen.activate(admin.people)
            db.execute('UPDATE people_generation SET ready=revision')
            db.commit()
            with admin.import_review_lock:
                self.assertTrue(live.place_imports(db, gen.revision(db), generation.token))
            rows = sorted(tuple(r) for r in db.execute('SELECT photo,member FROM person_system'))
        self.assertEqual(rows, sorted([(waiting[0], 'anna'), (waiting[1], 'anna'), (waiting[1], 'ben'), (waiting[2], 'ben')]))
        # A stranger beside Ben does not hold the photo back. The photo with only a stranger waits.
        self.assertEqual(set(waiting) & admin.album_index().keys(), set(waiting[:3]))


if __name__ == '__main__':
    unittest.main()
