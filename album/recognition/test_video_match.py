"""Suggestions for faces in videos, and the candidates of a check. Only invented vectors."""
from contextlib import closing
import json
from pathlib import Path
import random
import sqlite3
import tempfile
import unittest

try:
    import numpy as np
except ModuleNotFoundError:
    raise unittest.SkipTest("Optional recognition packages are absent")

from hosting import video_people
from .pins import VERSION
import test_video_rule
from .video_match import Faces, candidates, execute, own, suggest


def unit(*values):
    vector = np.zeros(128, np.float32)
    vector[:len(values)] = values
    return vector / np.linalg.norm(vector)


def faces(*rows):
    """Each row: source, name, vector and maybe the year."""
    return Faces(np.stack([row[2] for row in rows]) if rows else np.zeros((0, 128), np.float32), list(range(1, len(rows) + 1)), [row[0] for row in rows],
                 [row[1] for row in rows], [row[3] if len(row) > 3 else 1 for row in rows])


LIA, MUM = unit(1), unit(0, 1)
PHOTOS = [(f'event-{n}', name, vector) for n in range(3) for name, vector in (('lia', LIA), ('mum', MUM))]


class Suggestions(unittest.TestCase):
    def test_photos_and_videos_together_name_the_nearest_person(self):
        tracks = faces(('v1', None, unit(1, .3)), ('v2', None, unit(.3, 1)), ('v3', None, unit(0, 0, 1)))
        found = suggest(tracks, faces(*PHOTOS))
        self.assertEqual({key: name for key, (name, _) in found.items()}, {1: 'lia', 2: 'mum'})
        few = faces(*PHOTOS[:4])
        self.assertEqual(suggest(tracks, few), {}, 'two events do not agree enough')
        more = faces(('v1', None, unit(1, .3)), ('v9', 'lia', LIA))
        self.assertEqual(suggest(more, few)[1][0], 'lia', 'a video is the third example')

    def test_two_people_who_look_alike_give_no_suggestion(self):
        self.assertEqual(suggest(faces(('v1', None, unit(1, 1))), faces(*PHOTOS)), {})
        near = faces(*PHOTOS, *((f'event-{n}', 'twin', unit(1, .1)) for n in range(3)))
        self.assertEqual(suggest(faces(('v1', None, LIA)), near), {})

    def test_one_event_or_the_same_video_counts_once(self):
        self.assertEqual(suggest(faces(('v1', None, LIA)), faces(*[('event-0', 'lia', LIA)] * 9)), {})
        self.assertEqual(suggest(faces(('v1', None, LIA), *[('v1', 'lia', LIA)] * 5), faces(*PHOTOS[:4])), {})

    def test_a_low_score_needs_a_wider_gap(self):
        self.assertEqual(suggest(faces(('v1', None, unit(.6, 0, .8))), faces(*PHOTOS))[1][0], 'lia')
        self.assertEqual(suggest(faces(('v1', None, unit(.6, .45, .66))), faces(*PHOTOS)), {})
        self.assertEqual(suggest(faces(('v1', None, unit(.45, 0, .89))), faces(*PHOTOS)), {})

    def test_the_examples_come_from_all_years(self):
        child = faces(*((f'event-{n}', 'lia', unit(1, 0, n / 60), 1900 + n) for n in range(120)))
        for old in (0, 119):
            self.assertEqual(suggest(faces(('v1', None, unit(1, 0, old / 60), 1900 + old)), child)[1][0], 'lia')

    def test_nothing_to_compare(self):
        for tracks, photos in ((faces(), faces(*PHOTOS)), (faces(('v1', None, LIA)), faces()), (faces(('v1', 'lia', LIA)), faces(*PHOTOS))):
            self.assertEqual(suggest(tracks, photos), {})


class Candidates(unittest.TestCase):
    def library(self, seed):
        """People as directions, with noise: some of them close to each other. Not every video has a name."""
        draw, rows = np.random.default_rng(seed), []
        people = {name: draw.normal(size=128) for name in 'abc'}
        people['b'] = people['a'] * .5 + people['b'] * .8
        for video in range(60):
            for name in draw.choice(list('abc'), size=draw.integers(1, 4), replace=False):
                vector = people[name] + draw.normal(size=128) * draw.uniform(.2, 1.1)
                rows.append((f'v{video}', str(name) if draw.random() < .3 else None, (vector / np.linalg.norm(vector)).astype(np.float32)))
        return faces(*rows)

    def test_the_answer_is_the_one_of_the_check(self):
        seen = 0
        for seed in range(12):
            tracks = self.library(seed)
            with closing(sqlite3.connect(':memory:')) as db:
                db.execute('CREATE TABLE video_files(id TEXT PRIMARY KEY,status TEXT)')
                video_people.create(db)
                db.executemany('INSERT INTO video_face(id,video,track,play,vector,crop,member) VALUES(?,?,?,0,?,?,?)', (
                    (key, video, key, vector.astype('<f4').tobytes(), b'x', name) for key, video, name, vector in zip(tracks.ids, tracks.sources, tracks.names, tracks.vectors)))
                own = [key for key, name in zip(tracks.ids, tracks.names) if name == 'a']
                some = set(random.Random(seed).sample(own, max(1, len(own) - 2)))
                found = candidates(tracks, {1: ('a', None), 2: ('b', None), 3: ('a', some), 4: ('nobody', None)})
                for key, said in ((1, ('a',)), (2, ('b',)), (3, ('a', some)), (4, ('nobody',))):
                    expected = test_video_rule.candidates(db, *said)
                    self.assertEqual({video: face for video, (_, face) in found[key].items()}, {video: face for video, (_, face) in expected.items()}, (seed, key))
                    for video, (score, _) in expected.items():
                        self.assertAlmostEqual(found[key][video][0], score, places=5)
                    seen += len(expected)
        self.assertGreater(seen, 200, 'the libraries are too easy or too hard')


MONTH = 2020 * 12


def clear(*rows, strong=True, month=MONTH):
    """As `faces`, all clear and from one month. A row can end with its own month."""
    plain = faces(*(row[:3] for row in rows))
    return Faces(plain.vectors, plain.ids, plain.sources, plain.names, [2020] * len(rows), [row[3] if len(row) > 3 else month for row in rows],
                 [strong] * len(rows))


def album(count, *people):
    return clear(*((f'event-{n}', name, vector) for n in range(count) for name, vector in people))


class Sure(unittest.TestCase):
    ADULTS = {'lia': 1980 * 12, 'mum': 1980 * 12}
    KNOWN = album(3, ('lia', LIA), ('mum', MUM))

    def sure(self, vector, photos=None, born=ADULTS, named=(), **more):
        return own(clear(('v1', None, vector), *named, **more), photos or self.KNOWN, born, ())[0].get(1)

    def test_a_clear_face_like_one_person_only(self):
        self.assertEqual(self.sure(unit(1, .3)), 'lia')
        self.assertIsNone(self.sure(unit(1, .3), strong=False), 'a small or blurred face is never sure')
        self.assertIsNone(self.sure(unit(1, .9)), 'two people are close')
        self.assertIsNone(self.sure(unit(.6, 0, .8)), 'only a suggestion')
        self.assertIsNone(self.sure(LIA, album(2, ('lia', LIA))), 'two events are not enough')
        self.assertIsNone(self.sure(LIA, clear(*[('event', 'lia', LIA)] * 9)))

    def test_only_clear_photos_are_examples(self):
        weak = clear(*((f'event-{n}', 'lia', LIA) for n in range(3)), strong=False)
        self.assertIsNone(self.sure(LIA, weak))
        self.assertIsNone(self.sure(LIA, album(3, ('mum', MUM)), named=[(f'v{n}', 'lia', LIA) for n in range(2, 9)]), 'the test was made with photos')

    def test_a_name_from_a_video_speaks_against_another_one(self):
        self.assertIsNone(self.sure(unit(1, 0, .3), named=[('v2', 'kit', unit(1, 0, .4))]))
        self.assertEqual(self.sure(unit(1, 0, .3), named=[('v2', 'lia', unit(1, 0, .4))]), 'lia')

    def test_a_child_needs_examples_from_about_that_time(self):
        born = {'lia': MONTH - 24}
        self.assertEqual(self.sure(LIA, born=born), 'lia')
        self.assertIsNone(self.sure(LIA, born=born, month=MONTH + 36))
        self.assertIsNone(self.sure(LIA, born=born, month=MONTH - 30), 'before the birth')
        self.assertIsNone(self.sure(LIA, born=born, month=0), 'nobody knows when')
        self.assertEqual(self.sure(LIA, month=MONTH + 36), 'lia', 'an adult looks the same')
        self.assertIsNone(self.sure(LIA, born={}, month=MONTH + 13), 'without a birthday it may be a child')
        since = {'lia': f'adult:{MONTH // 12}'}
        self.assertEqual(self.sure(LIA, born=since, month=MONTH + 36), 'lia', 'the family called her grown-up')
        self.assertIsNone(self.sure(LIA, born=since, month=MONTH - 36), 'before the photos that the answer was about')

    def test_the_three_best_examples_come_from_the_right_time(self):
        old = [(f'old-{n}', 'lia', LIA, MONTH - 40) for n in range(5)]
        near = [(f'event-{n}', 'lia', unit(1, .3), MONTH) for n in range(3)]
        self.assertIsNone(self.sure(LIA, clear(*old), {}))
        self.assertIsNone(self.sure(LIA, clear(*old, *near[:2]), {}), 'two are not enough')
        self.assertEqual(self.sure(LIA, clear(*old, *near), {}), 'lia')
        self.assertIsNone(self.sure(LIA, clear(*old, *near), {}, named=[('v2', 'kit', unit(1, .5))]), 'the old ones do not help against Kit')

    def test_a_child_waits_while_a_possible_sister_is_hardly_known(self):
        lia, kit = MONTH - 60, MONTH - 36
        photos = lambda n: clear(*((f'event-{i}', 'lia', LIA) for i in range(3)), *((f'kit-{i}', 'kit', unit(0, 0, 1)) for i in range(n)))
        for more, n, expected in (({'kit': kit}, 0, None), ({'kit': kit}, 9, None), ({'kit': kit}, 10, 'lia'), ({'kit': None}, 0, None),
                                  ({'kit': 'adult:2000'}, 0, 'lia'), ({'kit': MONTH - 120}, 0, 'lia'), ({}, 0, 'lia')):
            self.assertEqual(self.sure(LIA, photos(n), {'lia': lia, **more}), expected, (more, n))

    def test_whoever_was_twice_on_one_photo_gets_no_name(self):
        tracks = clear(('v1', None, LIA), ('v2', None, MUM))
        self.assertEqual(own(tracks, album(9, ('lia', LIA), ('mum', MUM)), self.ADULTS, ('mum',)), ({1: 'lia', 2: 'mum'}, set()))
        # Her face may now be anybody, also somebody who has to be kept out.
        self.assertEqual(own(tracks, album(9, ('lia', LIA), ('mum', MUM)), self.ADULTS, ('mum',), {'lia'}), ({2: 'mum'}, {(1, 'mum')}))

    def doubt(self, vector, count=10, strong=True, away=('mum',)):
        return own(clear(('v1', None, vector), strong=strong), album(count, ('lia', LIA), ('mum', MUM)), self.ADULTS, away)[1]

    def test_who_cannot_be_ruled_out(self):
        self.assertEqual(self.doubt(unit(0, 0, 1)), set(), 'clearly somebody else')
        self.assertEqual(self.doubt(unit(0, .45, .89)), {(1, 'mum')}, 'a little like her')
        self.assertEqual(self.doubt(unit(0, 0, 1), strong=False), {(1, 'mum')}, 'too small to say')
        self.assertEqual(self.doubt(unit(0, 0, 1), count=9), {(1, 'mum')}, 'the album knows her too little')
        self.assertEqual(self.doubt(unit(0, 0, 1), away=('mum', 'nobody')), {(1, 'nobody')})
        self.assertEqual(self.doubt(LIA, count=9), set(), 'it is surely Lia')

    def test_nothing_to_compare(self):
        self.assertEqual(own(clear(('v1', 'lia', LIA)), self.KNOWN, {}, ('mum',)), ({}, set()))
        self.assertEqual(own(clear(('v1', None, LIA)), Faces(np.zeros((0, 128), np.float32), [], [], [], []), {}, ('mum',)), ({}, {(1, 'mum')}))


class Files(unittest.TestCase):
    def test_the_private_files(self):
        with tempfile.TemporaryDirectory() as folder:
            source, readings, output = (Path(folder) / name for name in ('list', 'readings', 'new'))
            with closing(sqlite3.connect(source)) as db, db:
                db.execute('CREATE TABLE track(id INTEGER PRIMARY KEY,video TEXT,name TEXT,year INTEGER,vector BLOB,month INTEGER,strong INTEGER)')
                db.execute('CREATE TABLE photo(photo TEXT,x REAL,y REAL,name TEXT,event TEXT,year INTEGER,month INTEGER,strong INTEGER)')
                db.execute('CREATE TABLE born(name TEXT,month INTEGER)')
                db.execute('CREATE TABLE away(name TEXT)')
                db.execute('CREATE TABLE twice(name TEXT)')
                db.execute("INSERT INTO born VALUES('lia',?)", (1980 * 12,))
                db.execute("INSERT INTO away VALUES('mum')")
                db.execute('CREATE TABLE ask(id INTEGER PRIMARY KEY,person TEXT,whole INTEGER)')
                db.execute('CREATE TABLE example(ask INTEGER,face INTEGER)')
                db.executemany('INSERT INTO track VALUES(?,?,?,2020,?,?,?)', [(n, f'v{n}', 'lia' if n < 3 else None, LIA.tobytes(), 2020 * 12, n < 4) for n in range(1, 5)])
                db.executemany('INSERT INTO photo VALUES(?,.5,.25,?,?,2020,24240,1)', [(f'p{n}', 'lia', f'event-{n}') for n in range(3)])
                db.executemany('INSERT INTO ask VALUES(?,?,?)', [(1, 'lia', 1), (2, 'lia', 0)])
                db.execute('INSERT INTO example VALUES(2,1)')
            with closing(sqlite3.connect(readings)) as db, db:
                db.execute('CREATE TABLE readings(photo TEXT PRIMARY KEY,model TEXT,faces TEXT)')
                for n in range(3):
                    items = [dict(x=.9, y=.25, vector=MUM.tobytes().hex()), dict(x=.5, y=.25, vector=LIA.tobytes().hex())]
                    db.execute('INSERT INTO readings VALUES(?,?,?)', (f'p{n}', VERSION, json.dumps(items)))
            execute(source, readings, output)
            with closing(sqlite3.connect(output)) as db:
                self.assertEqual(db.execute('SELECT face,name FROM suggestion').fetchall(), [(3, 'lia'), (4, 'lia')])
                self.assertEqual(db.execute('SELECT face,name FROM sure').fetchall(), [(3, 'lia')])
                self.assertEqual(db.execute('SELECT face,name FROM doubt').fetchall(), [(4, 'mum')])
                self.assertEqual(db.execute('SELECT ask,video,face FROM candidate').fetchall(), [(1, 'v3', 3), (1, 'v4', 4)])
            with self.assertRaises(FileExistsError):
                execute(source, readings, output)


if __name__ == '__main__':
    unittest.main()
