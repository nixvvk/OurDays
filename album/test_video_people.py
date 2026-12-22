"""Private video recognition using only fictional clips and unit vectors."""
from contextlib import closing
import json
import sqlite3
import struct
import unittest
from unittest.mock import patch

from hosting import video_people as vp
from test_videos_base import VideoAlbum

PATH = '/api/admin/people/videos'


def vector(i):
    return struct.pack('<128f', *(float(n == i) for n in range(128)))


class Checks(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(':memory:')
        self.addCleanup(self.db.close)
        self.db.execute('CREATE TABLE video_files(id TEXT PRIMARY KEY,status TEXT)')
        vp.create(self.db)
        for i in range(108):
            key = str(i)
            self.db.execute("INSERT INTO video_files VALUES(?,'similar')", (key,))
            self.db.execute("INSERT INTO video_face(video,track,play,vector,crop,member) VALUES(?,1,500,?,?,?)",
                            (key, vector(1), b'crop', 'a' if i < 2 else None))
        self.pool = vp.candidates(self.db, 'a')

    def test_separate_check_and_consent(self):
        self.assertEqual(len(self.pool), 106)
        self.assertFalse(vp.enabled(self.db, 'a'))
        vp.start(self.db, 'a')
        while item := vp.question(self.db, 'a'):
            vp.answer(self.db, 'a', item, 'yes')
        self.assertFalse(vp.enabled(self.db, 'a'))
        vp.toggle(self.db, 'a', True)
        self.assertTrue(vp.enabled(self.db, 'a'))
        self.assertEqual(vp.automatic(self.db, self.pool['3']), 'a')
        vp.toggle(self.db, 'a', False)
        self.assertIsNone(vp.automatic(self.db, self.pool['3']))
        vp.toggle(self.db, 'a', True)
        self.assertFalse(vp.enabled(self.db, 'b'))
        self.db.execute("UPDATE video_files SET status='deleted' WHERE id='0'")
        self.assertFalse(vp.enabled(self.db, 'a'))
        self.assertIsNone(self.db.execute("SELECT 1 FROM video_face WHERE video='0'").fetchone())

    def test_no_retry_with_same_evidence(self):
        vp.start(self.db, 'a')
        first = vp.question(self.db, 'a')
        vp.answer(self.db, 'a', first, 'no')
        with self.assertRaises((ValueError, FileExistsError)):
            vp.answer(self.db, 'a', first, 'yes')
        with self.assertRaises(FileExistsError):
            vp.toggle(self.db, 'a', True)
        with self.assertRaises(FileExistsError):
            vp.start(self.db, 'a')

    def test_unsure_is_not_a_pass_and_does_not_teach(self):
        vp.start(self.db, 'a')
        vp.answer(self.db, 'a', vp.question(self.db, 'a'), 'unsure')
        while item := vp.question(self.db, 'a'):
            vp.answer(self.db, 'a', item, 'yes')
        with self.assertRaises(FileExistsError):
            vp.toggle(self.db, 'a', True)
        self.assertEqual(self.db.execute('SELECT count(member) FROM video_face').fetchone()[0], 2)

    def test_forget_preserves_other_confirmed_examples(self):
        self.db.execute("UPDATE video_face SET member='b' WHERE video='5'")
        vp.clear(self.db, 'a')
        self.assertEqual(self.db.execute('SELECT member FROM video_face').fetchall(), [('b',)])

    def test_a_face_put_aside_is_no_candidate_and_ends_only_the_checks_it_counts_in(self):
        def aside(key):
            self.db.execute('UPDATE video_face SET aside=1 WHERE id=?', (key,))
            vp.void(self.db, *self.db.execute('SELECT video,track FROM video_face WHERE id=?', (key,)).fetchone())
        def state():
            row = self.db.execute("SELECT state FROM video_check WHERE member='a'").fetchone()
            return row and row[0]
        aside(self.pool['9'])
        self.assertNotIn('9', vp.candidates(self.db, 'a'))
        vp.start(self.db, 'a')
        aside(self.pool['9'])
        self.assertEqual(state(), 'running', 'it is not in this check')
        while item := vp.question(self.db, 'a'):
            vp.answer(self.db, 'a', item, 'yes')
        vp.toggle(self.db, 'a', True)
        spare, = self.db.execute('SELECT face FROM video_draw WHERE answer IS NULL LIMIT 1').fetchone()
        self.assertEqual(vp.automatic(self.db, spare), 'a')
        aside(spare)
        self.assertEqual((state(), vp.automatic(self.db, spare)), ('passed', None))
        aside(self.db.execute('SELECT face FROM video_draw WHERE answer IS NOT NULL LIMIT 1').fetchone()[0])
        self.assertIsNone(state(), 'somebody said yes to a stranger, so the check proves nothing')
        self.assertFalse(self.db.execute('SELECT 1 FROM video_draw').fetchone())

    def test_one_track_per_video_and_ambiguous_match(self):
        self.db.execute("INSERT INTO video_face(video,track,play,vector,crop) VALUES('3',2,800,?,?)", (vector(1), b'x'))
        self.assertEqual(len(vp.candidates(self.db, 'a')), 106)
        self.db.execute("UPDATE video_face SET member='b' WHERE video='4'")
        self.assertFalse(vp.candidates(self.db, 'a'))


class Review(VideoAlbum):
    def test_private_scan_teach_and_minimum(self):
        video = self.start()[1]['video']
        details = dict(privacy='clear', date='2026-07-04T20:30:00', made=1, awaitPeople=True,
                       asked=dict(recognize=True, members=[], pet=False))
        self.change("UPDATE video_files SET status='similar',details=? WHERE id=?", json.dumps(details), video)
        self.change("""UPDATE upload_batches SET published=1,payload=json_set(payload,'$.import.minimumMembers',2)
                       WHERE id=?""", self.batch)
        self.assertEqual(self.fetch(PATH)[0], 401)
        self.assertEqual(self.as_admin(PATH)[0], 200)
        with closing(self.store.connect()) as db, db:
            vp.save(db, video, [(1, 500, vector(0), b'crop', 1), (2, 900, vector(1), b'crop', 2),
                                (3, 5000, vector(0), b'crop', 1)])
        def request(**body):
            code, raw, _ = self.as_admin(PATH, body or None)
            self.assertEqual(code, 200, raw)
            return json.loads(raw)
        data = request()
        self.assertNotIn('vector', str(data))
        one, two = data['faces']
        a, b = data['members'][:2]
        request(action='teach', face=one['id'], member=a)
        with closing(self.store.connect()) as db:
            self.assertEqual(db.execute('SELECT count(*) FROM video_face WHERE member=?', (a,)).fetchone()[0], 2)
        self.assertNotEqual(self.as_admin(PATH, dict(action='place', video=video, names=[a]))[0], 200)
        self.assertTrue(one['needsTwo'])
        self.assertEqual(self.as_admin(PATH, dict(action='place', video=video, names=[a, b]))[0], 409)
        self.assertFalse(request(action='teach', face=two['id'], member=b)['faces'])
        self.assertNotEqual(self.as_admin(PATH, dict(action='place', video=video, names=sorted([a, b])))[0], 200)


    def test_timeout_scales_for_long_video_only(self):
        from hosting.people_worker import Reader
        reader = Reader(self.base / 'db', 'python', self.base)
        with patch('hosting.people_worker.subprocess.Popen') as launch:
            process = launch.return_value.__enter__.return_value
            process.wait.return_value = 0
            reader.child('video_tracks', seconds=7200)
            process.wait.assert_called_with(timeout=14520)
            reader.child('video_tracks', seconds=10)
            process.wait.assert_called_with(timeout=480)
            reader.child('plan')
            process.wait.assert_called_with(timeout=480)
            process.wait.return_value = 3
            with self.assertRaises(RuntimeError):
                reader.child('video_tracks')
            self.assertFalse(reader.failed, 'a bad video is no broken reader')
            with self.assertRaises(RuntimeError):
                reader.child('plan')
            self.assertTrue(reader.failed)

    def test_three_failed_reads_survive_restart_and_scale_with_duration(self):
        from types import SimpleNamespace
        video = self.start()[1]['video']
        details = dict(privacy='clear', made=1, seconds=7200, awaitPeople=True, asked=dict(recognize=True))
        self.change("UPDATE video_files SET status='similar',details=? WHERE id=?", json.dumps(details), video)
        self.change("UPDATE upload_batches SET published=1 WHERE id=?", self.batch)
        attempts = []
        def broken(*args, **kwargs):
            attempts.append(kwargs.get('seconds'))
            raise RuntimeError('Face worker unavailable')
        reader = SimpleNamespace(child=broken, path=self.base / 'reader', models=self.base / 'models')
        for n in range(3):
            with self.assertRaises(RuntimeError):
                vp.read_next(self.store, reader)
            self.assertFalse(vp.read_next(self.store, reader))
            self.change('UPDATE video_read_failure SET retry=0')
            self.restart()
        self.assertFalse(vp.read_next(self.store, reader))
        self.assertEqual(attempts, [7200] * 3)
        data = json.loads(self.as_admin(PATH)[1])
        self.assertEqual((data['unread'], data['failed']), (0, [video]))
        self.change("UPDATE video_files SET status='deleted' WHERE id=?", video)
        self.assertFalse(json.loads(self.as_admin(PATH)[1])['failed'])

    def test_worker_reads_only_clear_waiting_copy_and_forget_blocks_late_results(self):
        from types import SimpleNamespace
        video = self.start()[1]['video']
        details = dict(privacy='hold', made=1, awaitPeople=True, asked=dict(recognize=True))
        self.change("UPDATE video_files SET status='similar',details=? WHERE id=?", json.dumps(details), video)
        self.change("UPDATE upload_batches SET published=1 WHERE id=?", self.batch)
        def child(job, *args, stopped, seconds):
            self.assertFalse(stopped())
            self.assertEqual(job, 'video_tracks')
            self.assertEqual(args[1], self.store.videos.target(video, 'play'))
            with closing(sqlite3.connect(args[-1])) as db, db:
                db.execute('CREATE TABLE video_tracks(video,track,start_ms,end_ms,play_ms,vector,crop,question)')
                db.execute('INSERT INTO video_tracks VALUES(?,1,1000,3000,1750,?,?,1)', (video, vector(1), b'crop'))
        reader = SimpleNamespace(child=child, path=self.base / 'reader', models=self.base / 'models')
        with patch.object(self.store.videos, 'photos_wait', return_value=True) as pending:
            def read():
                vp.read_next(self.store, reader)
                status, raw, _ = self.as_admin(PATH)
                self.assertEqual(status, 200, raw)
                return json.loads(raw)['faces']
            self.assertEqual(read(), [])
            details.update(privacy='clear')
            self.change('UPDATE video_files SET details=? WHERE id=?', json.dumps(details), video)
            self.assertEqual(read(), [])
            pending.return_value = False
            with self.store.model_slot:
                self.assertEqual(read(), [])
            def interrupted(job, *args, stopped, **options):
                pending.return_value = True
                self.assertTrue(stopped())
                raise InterruptedError
            with patch.object(reader, 'child', interrupted):
                self.assertEqual(read(), [])
            pending.return_value = False
            self.assertEqual(read()[0]['at'], 1.75)
            self.assertEqual(self.as_admin(PATH, dict(action='scan'))[0], 400)
            self.assertEqual(len(read()), 1)
            with closing(self.store.connect()) as db, db:
                vp.clear(db, 'a')
            self.assertEqual(read(), [])
            with closing(self.store.connect()) as db, db:
                vp.clear(db)
            with self.assertRaises(FileExistsError):
                vp.scan(self.store, reader, video, 0)
            self.assertEqual(read()[0]['at'], 1.75)
            self.assertEqual(len(read()), 1)
