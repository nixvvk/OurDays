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
from .video_match import Faces, candidates, execute, suggest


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


class Files(unittest.TestCase):
    def test_the_private_files(self):
        with tempfile.TemporaryDirectory() as folder:
            source, readings, output = (Path(folder) / name for name in ('list', 'readings', 'new'))
            with closing(sqlite3.connect(source)) as db, db:
                db.execute('CREATE TABLE track(id INTEGER PRIMARY KEY,video TEXT,name TEXT,year INTEGER,vector BLOB)')
                db.execute('CREATE TABLE photo(photo TEXT,x REAL,y REAL,name TEXT,event TEXT,year INTEGER)')
                db.execute('CREATE TABLE ask(id INTEGER PRIMARY KEY,person TEXT,whole INTEGER)')
                db.execute('CREATE TABLE example(ask INTEGER,face INTEGER)')
                db.executemany('INSERT INTO track VALUES(?,?,?,2020,?)', [(n, f'v{n}', 'lia' if n < 3 else None, LIA.tobytes()) for n in range(1, 5)])
                db.executemany('INSERT INTO photo VALUES(?,.5,.25,?,?,2020)', [(f'p{n}', 'lia', f'event-{n}') for n in range(3)])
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
                self.assertEqual(db.execute('SELECT ask,video,face FROM candidate').fetchall(), [(1, 'v3', 3), (1, 'v4', 4)])
            with self.assertRaises(FileExistsError):
                execute(source, readings, output)


if __name__ == '__main__':
    unittest.main()
