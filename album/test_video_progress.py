"""What an app and an administrator see while the album works on videos: `processing` of a run and its stage `video`."""
from contextlib import closing
import json
import time
import unittest
from unittest.mock import patch

from hosting import processing, video_copies, video_frames, videos
from test_videos_base import VideoAlbum

LOOK_NEXT, MAKE_NEXT = videos.Videos.look_next, videos.Videos.make_next
RUN = 'ab' * 16


class ProgressTests(VideoAlbum):
    def setUp(self):
        super().setUp()
        # Placing videos is not built yet, so nothing may try it here.
        self.enterContext(patch.object(self.store.dispatch, 'step', return_value=False))

    def video(self, client, status='queued', **details):
        video = self.start(client.encode() * 50, client=client)[1]['video']
        self.state(video, status, **details)
        return video

    def state(self, video, status, **details):
        self.change('UPDATE video_files SET status=?,offset=size,details=? WHERE id=?', status, json.dumps(details), video)

    def queue(self, *clients):
        status, answer = self.ask(f'/api/import/batches/{self.batch}/queue', {**self.manifest(*clients), 'run': RUN})
        self.assertEqual(status, 202, answer)
        self.ask('/api/import/runs/status', {'run': RUN, 'seal': len(clients)})

    @staticmethod
    def manifest(*clients):
        return {'photos': [{'id': client, 'members': [], 'pet': True} for client in clients]}

    def report(self, **more):
        status, answer = self.ask('/api/import/runs/status', {'run': RUN, 'includeProcessing': True, **more})
        self.assertEqual(status, 200, answer)
        stages = answer.get('processing', {}).get('stages', [])
        # What the Mac app demands of each answer.
        self.assertTrue(all(stage['total'] > 0 and 0 <= stage['done'] <= stage['total'] for stage in stages), stages)
        self.assertTrue(answer.get('processing', {}).get('secondsRemaining') is None or answer['processing']['secondsRemaining'] > 0)
        return answer

    def test_a_run_with_videos_reports_while_they_are_checked(self):
        first, second = self.video('v-1', seconds=60), self.video('v-2', seconds=30)
        self.queue('v-1', 'v-2')
        self.assertNotIn('processing', self.ask('/api/import/runs/status', {'run': RUN})[1], 'only for an app that asks')
        said = self.report()
        self.assertEqual((said['state'], said['checked'], said['secondsRemaining']), ('processing', 0, None))
        self.assertEqual(said['processing'], {'state': 'processing', 'secondsRemaining': None,
                                              'stages': [{'module': 'video', 'total': 2, 'done': 0, 'active': False, 'failed': False}]})
        self.state(first, 'processing', seconds=60)
        self.assertTrue(self.report()['processing']['stages'][0]['active'])
        self.state(first, 'similar')
        self.assertEqual(self.report()['processing']['stages'][0]['done'], 1)
        self.state(second, 'ready')
        said = self.report()
        self.assertEqual((said['state'], said['processing']['state'], said['processing']['stages'][0]['done']), ('processing', 'processing', 2),
                         'all is checked, but the batch is not placed yet')
        self.change('UPDATE import_dispatch SET result=?,finished=2', json.dumps({'added': 1, 'alreadyInAlbum': 0, 'waiting': 1, 'failed': 0}))
        said = self.report()
        self.assertEqual((said['state'], said['processing']['state'], said['processing']['stages'][0]['done']), ('complete', 'complete', 2))

    def test_the_time_left_comes_from_the_length_of_the_videos(self):
        first, second = self.video('v-1', seconds=60), self.video('v-2', seconds=30)
        self.queue('v-1', 'v-2')
        rates, left = self.store.processing_rates, lambda: self.report()['processing']['secondsRemaining']
        rates.record('video-copy', 10, 20)              # two seconds for one second of video
        self.assertIsNone(left(), 'nobody has checked a picture yet')
        rates.record('video-frames', 1, 3)
        self.assertEqual(left(), 90 * 2 + 45 * 3)
        self.state(first, 'queued', seconds=60, made=1)
        self.assertEqual(left(), 30 * 2 + 45 * 3)
        self.state(first, 'processing', seconds=60, made=1, look={'times': list(range(40)), 'next': 38, 'found': []})
        self.assertEqual(left(), 30 * 2 + (2 + 15) * 3)
        self.store.videos.postponed[second] = [1, time.monotonic() + 600]
        self.assertIsNone(left(), 'a video that waits for a check has no end')
        self.store.videos.postponed.clear()
        self.state(second, 'queued')
        self.assertIsNone(left(), 'the app did not say how long it is')

    def test_the_run_itself_makes_no_guess_while_videos_are_checked(self):
        for number in range(11):
            self.video(f'v-{number}', 'similar')
        self.video('v-11', seconds=600)
        self.queue(*(f'v-{number}' for number in range(12)))
        self.change('UPDATE import_runs SET started=started-1000')
        said = self.report()
        self.assertEqual((said['checked'], said['secondsRemaining']), (11, None), 'the last one may be the longest')

    def test_photos_of_the_same_run_come_on_top(self):
        self.video('v-1', seconds=60)
        videos_, photos = self.batch, self.new_batch('photo')
        self.queue('v-1')
        with patch.object(self.store, 'process_one', return_value=False), patch.object(processing, 'work', return_value=False):
            self.change("INSERT INTO upload_files(id,batch,client,name,sha,status,payload) VALUES(?,?,'p-1','p.jpg','x','published','{}')", 'a' * 32, photos)
            self.change("INSERT INTO import_dispatch(batch,run,digest,amount,result,finished) SELECT ?,run,'d',1,?,2 FROM import_dispatch WHERE batch=?",
                        photos, json.dumps({'added': 1, 'alreadyInAlbum': 0, 'waiting': 0, 'failed': 0}), videos_)
            with closing(self.store.connect()) as db, db:
                db.execute('BEGIN IMMEDIATE')
                processing.enqueue(db, 'index-new', 'faces', 'x', '1', ['upload-' + 'a' * 32])
            for module, seconds in (('video-copy', 1), ('video-frames', 2)):
                self.store.processing_rates.record(module, 1, seconds)
            said = self.report()['processing']
            self.assertEqual(([stage['module'] for stage in said['stages']], said['secondsRemaining']), (['video', 'faces'], None), 'faces are not measured yet')
            self.store.processing_rates.record('faces', 1, 7)
            self.assertEqual(self.report()['processing']['secondsRemaining'], 60 + 30 * 2 + 7)

    def test_a_run_of_photos_looks_as_before(self):
        self.batch = self.new_batch('photo')
        self.change("INSERT INTO upload_files(id,batch,client,name,sha,status,payload) VALUES(?,?,'p-1','p.jpg','x','queued','{}')", 'a' * 32, self.batch)
        with patch.object(self.store, 'process_one', return_value=False):
            self.queue('p-1')
            self.start(batch=self.new_batch())          # another app sends a video at the same time
            said = self.report()
        self.assertEqual((said['state'], 'processing' in said), ('processing', False))
        self.change("UPDATE upload_files SET status='similar'")
        self.change('UPDATE import_dispatch SET result=?,finished=2', json.dumps({'added': 0, 'alreadyInAlbum': 0, 'waiting': 1, 'failed': 0}))
        self.assertEqual(self.report()['processing']['stages'], [])

    def test_the_administrator_sees_the_stage_and_the_counts(self):
        first, _ = self.video('v-1', seconds=60), self.video('v-2', 'error', code='format')
        progress = lambda: json.loads(self.as_admin('/api/admin/imports/progress')[1])['processing']
        said = progress()
        self.assertEqual(said['stages'], [{'module': 'video', 'total': 2, 'done': 1, 'active': False, 'failed': False}])
        self.assertEqual((said['state'], said['checking'], said['fileErrors'], said['received']), ('processing', 1, 1, 2))
        self.state(first, 'similar')
        said = progress()
        self.assertEqual((said['stages'], said['checking'], said['waitingReview'], said['state']), ([], 0, 1, 'complete'))

    def test_the_work_itself_is_measured(self):
        def make(tools, source, target, *rest):
            for label in ('full', 'preview', 'thumb', 'play'):
                target(label).write_bytes(b'made')
            time.sleep(.02)
            return {'kind': 'mp4', 'seconds': 8.0, 'date': '2026-07-04T20:30:00'}
        video = self.video('v-1', seconds=8)
        self.file(video).write_bytes(b'\0\0\0\x20ftypisom')
        with patch.object(video_copies, 'make', make), patch.object(video_frames, 'picture'), patch.object(video_frames, 'changes', return_value=[]), \
                patch.object(video_frames, 'reasons', side_effect=lambda *args: time.sleep(.02) or []):
            self.assertTrue(MAKE_NEXT(self.store.videos))
            self.assertTrue(LOOK_NEXT(self.store.videos))
        self.assertEqual(self.row(video)['status'], 'ready')
        samples = self.store.processing_rates.samples
        self.assertEqual((samples['video-copy'][0][0], [count for count, _ in samples['video-frames']]), (8.0, [1] * 4))


if __name__ == '__main__':
    unittest.main()
