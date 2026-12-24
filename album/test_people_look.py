"""The album's side of the question whether a photo without names shows the family: hosting/people_look.py. The worker is invented."""
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import sys
import time
import unittest
from unittest.mock import patch

from hosting import people_generation, people_look
from hosting.people_worker import Reader, VERSION
from test_video_face_list import Faces

TOKEN = 'a' * 32
# Writes down nothing. The first byte of a picture says what to answer.
WORKER = '''
import json, sys, time
request = json.loads(sys.stdin.buffer.readline())
for item in request['pictures']:
    data = sys.stdin.buffer.read(item['bytes'])
    word = {b'f': 'family', b'n': 'no', b'?': 'perhaps'}.get(data[:1])
    if data[:1] == b'w':
        time.sleep(60)
    if data[:1] == b'x':
        sys.exit(3)
    if data[:1] == b'd':
        word = 'family' if (item['month'], item['guess']) == (2024 * 12 + 4, True) and request['wanted'] and len(request['examples']) == 10 else 'no'
    if word:
        print(word)
'''


class Look(Faces):
    def setUp(self):
        super().setUp()
        self.admin = self.server.admin
        self.reader = Reader(self.admin.store.db, sys.executable, self.root)
        (self.root / 'worker.py').write_text(WORKER, encoding='utf-8')
        plain = self.reader.command
        self.reader.command = lambda *args: ([sys.executable, '-I', '-B', str(self.root / 'worker.py')], plain(*args)[1])

    def learn(self, occasions, extra=()):
        """Each event has two photos with a clear face of the same person."""
        faces, readings = [], []
        for n in range(1, occasions + 1):
            event = f'day{n}'
            self.event(event, [self.photo(k, f'{2000 + n}-07-0{k}T10:00:00', event=event) for k in (1, 2)])
            for k in (1, 2):
                faces.append((f'{event}-{k}', .25, .5, .5, .25, 1, self.member))
        faces += extra
        with closing(sqlite3.connect(people_generation.filename(self.admin.store.db, TOKEN))) as db, db:
            db.execute('CREATE TABLE face(id INTEGER PRIMARY KEY,photo,x,y,w,h,strong,example)')
            db.executemany('INSERT INTO face(photo,x,y,w,h,strong,example) VALUES(?,?,?,?,?,?,?)', faces)
        for photo in {row[0] for row in faces}:
            readings.append((photo, 'stamp', VERSION, json.dumps([dict(x=.9, y=.9, vector='11'), dict(x=.5, y=.625, vector='22')]), 4, 3))
        self.reader.save(readings)
        self.change('UPDATE people_generation SET active=?', TOKEN)

    def look(self, *pictures, **options):
        return people_look.ask(self.admin, self.reader, [(data, '2024-05-03', True) for data in pictures], **{'wanted': [self.member], **options})

    def test_one_clear_face_of_each_occasion(self):
        self.learn(3, [('day1-1', 0, 0, .1, .1, 1, None), ('day2-1', 0, 0, .1, .1, 0, self.member), ('gone', 0, 0, .1, .1, 1, self.member),
                       ('day1-1', 0, 0, .1, .1, 1, 'nobody')])
        found = people_look.faces(self.admin)
        self.assertEqual(found, {self.member: [(f'day{n}', (2000 + n) * 12 + 6, f'day{n}-1', .5, .625) for n in (1, 2, 3)]})
        self.assertEqual(people_look.examples(self.reader.path, found), [(self.member, f'day{n}', (2000 + n) * 12 + 6, '22') for n in (1, 2, 3)])
        self.assertEqual(people_look.learned(found), set())
        self.admin.store.recognition_block = 'restore'
        self.assertEqual(people_look.faces(self.admin), {}, 'the Forgets of a restored album come first')

    def test_nobody_is_known_well_enough(self):
        with self.assertRaises(LookupError):
            self.look(b'f')
        self.learn(9)
        with self.assertRaises(LookupError):
            self.look(b'f')

    def test_words(self):
        self.learn(10)
        self.assertEqual(self.look(b'f' * 900_000, b'n', b'd'), ['family', 'no', 'family'])
        with self.assertRaises(LookupError):
            self.look(b'f', wanted=['somebody else'])
        for wrong in ((b'x',), (b'f', b'x'), (b'?',), (b'-', b'f')):
            with self.assertRaisesRegex(RuntimeError, '^Face worker unavailable$'):
                self.look(*wrong)
        self.assertFalse(self.reader.failed, 'a picture says nothing about the reader')
        with patch.object(people_look.subprocess, 'Popen', side_effect=AssertionError('started')):
            for wrong, options in (((), {}), ((b'f',) * 9, {}), ((bytes(people_look.BYTES + 1),), {}), ((b'f',), dict(need=3))):
                with self.assertRaises(ValueError):
                    self.look(*wrong, **options)

    def test_it_gives_way(self):
        self.learn(10)
        began, children, start = time.monotonic(), [], people_look.subprocess.Popen

        def remember(*args, **options):
            children.append(start(*args, **options))
            return children[-1]

        with patch.object(people_look.subprocess, 'Popen', remember), self.assertRaises(InterruptedError):
            self.look(b'w' * 900_000, stopped=lambda: time.monotonic() > began + .5)
        self.assertIsNotNone(children[0].returncode, 'the worker is gone')
        self.assertLess(time.monotonic(), began + 30)

    def test_a_child_is_known_at_every_age(self):
        rows = [(n,) for n in range(1000)]
        found = people_look.spread(rows)
        self.assertEqual((len(set(found)), found[0], found[-1]), (64, (0,), (999,)))
        self.assertEqual(people_look.spread(rows[:64]), rows[:64])


if __name__ == '__main__':
    unittest.main()
