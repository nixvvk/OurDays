"""Suggestions for faces in videos, in the album: hosting/video_matching.py. The answers of the recognition worker are invented."""
from contextlib import closing
import json
import sqlite3
from types import SimpleNamespace
import unittest

from hosting import people_generation, video_people as vp
from test_video_face_list import Faces
from test_video_people import vector

TOKEN = 'a' * 32
MONTH = 2026 * 12 + 6             # July, counted from year 0


class Comparing(Faces):
    """A worker that writes down what it was given and says what the test wants."""

    def setUp(self):
        super().setUp()
        self.given, self.says, self.broken, self.during = [], {}, None, lambda: None
        self.sure, self.doubt = {}, []
        self.reader = SimpleNamespace(child=self.child, path=self.root / 'readings', models=self.root / 'models')

    def child(self, module, *args, stopped, **options):
        self.assertEqual((module, args[0], args[2:5]), ('video_match', '--input', ('--faces', self.reader.path, '--output')))
        self.assertFalse(stopped())
        if self.broken:
            raise self.broken
        with closing(sqlite3.connect(args[1])) as db:
            self.given.append({table: db.execute(f'SELECT * FROM {table}').fetchall() for table in ('track', 'photo', 'ask', 'example', 'born', 'away', 'twice')})
        self.during()
        with closing(sqlite3.connect(args[5])) as db, db:
            db.execute('CREATE TABLE suggestion(face,name,score)')
            db.execute('CREATE TABLE candidate(ask,video,face,score)')
            db.execute('CREATE TABLE sure(face,name)')
            db.execute('CREATE TABLE doubt(face,name)')
            db.executemany('INSERT INTO sure VALUES(?,?)', self.sure.items())
            db.executemany('INSERT INTO doubt VALUES(?,?)', self.doubt)
            db.executemany('INSERT INTO suggestion VALUES(?,?,.8)', self.says.items())

    def step(self, wait=False):
        """One turn of the worker, at once or only if it is time."""
        times = self.store.videos.match_after
        if not wait:
            self.store.videos.match_after = [0, 0]
        done = vp.read_next(self.store, self.reader, self.server.admin)
        if not done and self.store.videos.match_after == [0, 0]:
            self.store.videos.match_after = times
        return done

    def photos_with_faces(self, people=None):
        """Three photos in the album and one that is gone, each with a confirmed face, as the photo reader leaves them."""
        self.event('day', [self.photo(n, f'2026-07-0{n}T10:00:00', event='day') for n in range(1, 4)], hiddenPhotos=['day-3'])
        path = people_generation.filename(self.server.admin.store.db, TOKEN)
        with closing(sqlite3.connect(path)) as db, db:
            db.execute('CREATE TABLE face(photo,x,y,w,h,example,strong)')
            db.execute('CREATE TABLE summary(data)')
            db.execute('INSERT INTO summary VALUES(?)', (json.dumps(people or {}),))
            db.executemany('INSERT INTO face VALUES(?,.25,.5,.5,.25,?,1)', [
                ('day-1', self.member), ('day-2', None), ('day-3', self.member), ('gone', self.member), ('day-2', 'nobody')])
        self.change('UPDATE people_generation SET active=?', TOKEN)


class Matching(Comparing):
    def test_a_suggestion_is_shown_and_is_no_name(self):
        self.photos_with_faces()
        video = self.film('v-1', 9, 5)
        first, second = self.faces()
        self.assertIsNone(first['suggested'])
        self.says = {first['id']: self.member}
        self.assertTrue(self.step())
        given, = self.given
        self.assertEqual(given['photo'], [('day-1', .5, .625, self.member, 'day', 2026, MONTH, 1)])
        self.assertEqual(given['track'], [(first['id'], video, None, 2026, vector(1), MONTH, 0), (second['id'], video, None, 2026, vector(2), MONTH, 0)])
        self.assertEqual(given['ask'], [])
        self.assertEqual([(face['id'], face['suggested'], face['member'], face['automatic']) for face in self.faces()],
                         [(first['id'], self.member, None, None), (second['id'], None, None, None)])
        self.assertEqual(self.counts(), (2, 0, 0, 0), 'a suggestion is no answer')
        self.ask_faces(action='teach', face=first['id'], member=self.member)
        self.assertIsNone(self.faces('named')[0]['suggested'])
        self.assertFalse(list(self.root.glob('.face-*')), 'the private files are gone')

    def test_it_runs_again_only_after_a_change(self):
        self.film('v-1', 9, 5)
        first, second = self.faces()
        self.assertTrue(self.step())
        self.assertFalse(self.step())
        for change in (lambda: self.ask_faces(action='teach', face=first['id'], member=self.member),
                       lambda: self.ask_faces(action='teach', face=first['id'], member=''),
                       lambda: self.ask_faces(action='aside', face=first['id']),
                       self.photos_with_faces,
                       lambda: self.film('v-2', 3)):
            change()
            self.assertFalse(self.step(wait=True), 'not at once: more answers may follow')
            self.assertTrue(self.step())
            self.assertFalse(self.step())
        for face in self.faces():
            self.ask_faces(action='aside', face=face['id'])
        self.assertFalse(self.step(), 'no face is left to ask about')

    def test_videos_that_wait_to_be_read_go_first(self):
        self.film('v-1', 9)
        self.assertTrue(self.step())
        batch = self.new_batch(library='unread')
        self.ready('v-2', batch=batch)
        self.finish('v-2', batch=batch, members=[], recognize=True)
        self.ask_faces(action='teach', face=self.faces()[0]['id'], member=self.member)
        self.film('v-3', 9)
        read = []
        self.store.videos.match_after = [0, float('inf')]
        self.reader.child = lambda module, *args, **options: read.append(module) or (_ for _ in ()).throw(InterruptedError)
        self.assertFalse(self.step(wait=True))
        self.store.videos.match_after = [0, 0]              # it is also not put off for ever
        self.assertFalse(self.step(wait=True))
        self.assertEqual(read, ['video_tracks', 'video_match'])

    def test_a_failure_waits_and_a_restart_goes_on(self):
        self.film('v-1', 9)
        face, = self.faces()
        self.broken, self.says = RuntimeError('Face worker unavailable'), {face['id']: self.member}
        with self.assertRaises(RuntimeError):
            self.step()
        self.assertFalse(self.step(wait=True))
        self.broken = InterruptedError()
        self.assertFalse(self.step(), 'a new photo goes first')
        self.restart()
        self.broken = None
        self.assertTrue(self.step(wait=True))
        self.assertEqual(self.faces()[0]['suggested'], self.member)

    def test_nobody_is_suggested_who_cannot_be_in_the_video(self):
        self.film('v-1', 9, 5, 3)
        first, second, third = (face['id'] for face in self.faces())
        self.says = {first: self.member, second: self.other, third: 'nobody'}
        self.change('INSERT INTO person_birthday VALUES(?,?)', self.member, '2026-07-05')       # the video is from the day before
        self.change('INSERT INTO person_birthday VALUES(?,?)', self.other, '2026-07-04')
        self.assertTrue(self.step())
        self.assertEqual([face['suggested'] for face in self.faces()], [None, self.other, None])

    def test_the_worker_hears_who_is_grown_up(self):
        self.film('v-1', 3)
        self.change('INSERT INTO person_grown_up VALUES(?,2009)', self.member)
        self.change('INSERT INTO person_grown_up VALUES(?,2009)', self.other)
        self.change('INSERT INTO person_birthday VALUES(?,?)', self.other, '1980-02-03')
        self.assertTrue(self.step())
        born = dict(self.given[-1]['born'])
        self.assertEqual((born.pop(self.member), born.pop(self.other)), ('adult:2009', 1980 * 12 + 1), 'a birthday counts more')
        self.assertTrue(born)
        self.assertEqual(set(born.values()), {None}, 'nothing is known about the others in the family, and the worker hears that too')

    def test_the_worker_hears_who_was_twice_on_one_photo(self):
        self.film('v-1', 3)
        self.assertTrue(self.step())
        self.photos_with_faces({self.member: dict(exam=dict(passed=True, twice=2)), self.other: dict(exam=dict(passed=True, twice=0)), 'x': {}})
        self.assertTrue(self.step())
        self.assertEqual([given['twice'] for given in self.given], [[], [(self.member,)]])

    def test_all_times_of_one_face_have_to_agree(self):
        video = self.film('v-1')
        with closing(self.store.connect()) as db, db:
            db.executemany('INSERT INTO video_face(video,track,play,vector,crop,question,seen) VALUES(?,?,0,?,?,1,1000)',
                           [(video, track, vector(track), b'x') for track in (1, 2, 3)])
            keys = [key for key, in db.execute('SELECT id FROM video_face ORDER BY id')]
        for said, expected in (({keys[1]: self.member}, self.member), ({keys[0]: self.member, keys[2]: self.other}, None)):
            self.says = said
            self.change('UPDATE video_match SET revision=revision+1')
            self.assertTrue(self.step())
            self.assertEqual([face['suggested'] for face in self.faces()], [expected])

    def test_forgetting_a_person_removes_what_was_found(self):
        self.film('v-1', 9, 5)
        first, second = self.faces()
        self.says = {second['id']: self.member}
        self.ask_faces(action='teach', face=first['id'], member=self.other)
        self.assertTrue(self.step())

        def forget():
            with closing(self.store.connect()) as db, db:
                vp.clear(db, self.member)
        rows = lambda: self.store.connect().execute('SELECT count(*) FROM video_suggestion').fetchone()[0]
        self.assertEqual(rows(), 1)
        forget()
        self.assertEqual(rows(), 0)
        self.film('v-2', 4)
        self.during, self.says = forget, {self.faces()[0]['id']: self.member}
        self.assertFalse(self.step(), 'a late answer is thrown away')
        self.assertEqual(rows(), 0)

    def test_the_questions_for_a_check(self):
        for n in range(1, 4):
            self.film(f'v-{n}', 9)
        faces = [face['id'] for face in self.faces()]
        for face in faces[:2]:
            self.ask_faces(action='teach', face=face, member=self.member)
        self.change("INSERT INTO video_check(id,member,state,total,planned,enabled) VALUES(7,?,'passed',1,1,1)", self.member)
        self.change('INSERT INTO video_example VALUES(7,?)', faces[0])
        self.assertTrue(self.step())
        self.assertEqual((self.given[0]['ask'], self.given[0]['example']), ([(1, self.member, 1), (2, self.member, 0)], [(2, faces[0])]))


if __name__ == '__main__':
    unittest.main()
