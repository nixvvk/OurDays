"""A likely copy of a video goes behind the first one: hosting/video_twins.py. The pictures are made-up numbers, and in
one test real clips of the ffmpeg of this computer."""
from contextlib import closing
import json
from pathlib import Path
import tempfile
import threading
import unittest

from hosting import ffmpeg_tools, uploads, video_twins
from test_video_copies import generate, picture
from test_video_places import AWAY, HOME, Placing

TOOLS = ffmpeg_tools.status()


def look(number=0, colour=100):
    """Three pictures of a video. Another number is another scene."""
    return [{'hash': f'{(0xF0F0F0F0F0F0F0F0 >> part) ^ (0xFFFF * number):016x}', 'rgb': bytes([colour] * 768).hex(), 'ratio': 1.7778} for part in range(3)]


def video(**more):
    return {'seconds': 8.0, 'taken': '2026-07-04T20:30:00-05:00', 'prints': look(), **more}


class RuleTests(unittest.TestCase):
    def test_length_start_and_three_pictures_decide(self):
        first = video()
        for more, wanted in (({}, True), ({'seconds': 8.5}, True), ({'seconds': 8.51}, False), ({'seconds': 7.4}, False),
                             ({'taken': '2026-07-05T01:30:02+00:00'}, True), ({'taken': '2026-07-04T20:30:03-05:00'}, False),
                             ({'taken': '2026-07-04T20:30:00-04:00'}, False),
                             ({'prints': look(colour=110)}, True), ({'prints': look(1)}, False), ({'prints': look()[:2] + look(1)[2:]}, False)):
            self.assertEqual(video_twins.same(first, video(**more)), wanted, more)
            self.assertEqual(video_twins.same(video(**more), first), wanted, more)

    def test_a_time_that_is_not_sure_is_no_likely_copy(self):
        for more in ({'dateUncertain': True}, {'taken': None}, {'taken': '2026-07-04T20:30:00'}, {'taken': 'soon'}, {'prints': None}):
            self.assertFalse(video_twins.same(video(), video(**more)), more)
            self.assertFalse(video_twins.same(video(**more), video(**more)), more)

    @unittest.skipUnless(TOOLS.get('ffmpeg') and 'libx264' in TOOLS.get('h264Works', ()), 'needs ffmpeg')
    def test_real_clips(self):
        with tempfile.TemporaryDirectory() as folder:
            folder = Path(folder)

            def seen(name, *source, seconds=4):
                path = generate(folder / name, *source)
                return video(seconds=seconds, prints=video_twins.prints(TOOLS['ffmpeg'], path, seconds, folder / 'frame.jpg', threading.Event()))
            first = seen('first.mp4', *picture('1280x720', 30, 4))
            smaller = seen('smaller.mp4', *picture('1280x720', 30, 4), '-vf', 'scale=640:-2', '-crf', '32')
            other = seen('other.mp4', '-f', 'lavfi', '-i', 'mandelbrot=size=1280x720:rate=30', '-t', '4')
            self.assertTrue(video_twins.same(first, smaller))
            self.assertFalse(video_twins.same(first, other))
            self.assertLess(len(json.dumps(first)), 6000, 'the numbers stay small')


class StackTests(Placing):
    def clip(self, client, batch=None, where=AWAY, **more):
        return self.ready(client, where=where, batch=batch, **{'taken': '2026-07-04T20:30:00-05:00', 'prints': look(), **more})

    def send(self, client, **more):
        """One more import with one video. Returns its id and the answer to finish."""
        batch = self.new_batch()
        ident = self.clip(client, batch, **more)
        return ident, self.finish(client, batch=batch)

    def stacks(self):
        with closing(self.store.connect()) as db:
            return [(row['event'], row['cover'], json.loads(row['members'])) for row in db.execute('SELECT * FROM photo_stacks ORDER BY rowid')]

    def shown(self, event):
        year = json.loads(self.fetch('/api/library/year/2026')[1])
        return next(entry for entry in year['events'] if entry['id'] == event)

    def test_the_later_one_goes_behind_the_first_in_its_event(self):
        self.trip()
        first, answer = self.send('v-1')
        self.added(answer, 1, 0, 0, 0)
        # The second library knows no place, so without its twin this video would not join the trip.
        second, answer = self.send('v-2', where=None, seconds=8.2, taken='2026-07-05T01:30:01+00:00')
        self.added(answer, 1, 0, 0, 0)
        first, second = 'upload-' + first, 'upload-' + second
        self.assertEqual(self.stacks(), [('trip', first, [first, second])])
        self.assertEqual([stack['photos'] for stack in self.shown('trip')['stacks']], [[first, second]])
        self.assertIn(second, [item['id'] for item in self.shown('trip')['photos']], 'nothing is hidden')
        third, answer = self.send('v-3')
        self.assertEqual(self.stacks(), [('trip', first, [first, second, 'upload-' + third])])

    def test_both_in_one_import(self):
        self.trip()
        first, second, other = self.clip('v-1'), self.clip('v-2'), self.clip('v-3', prints=look(1))
        self.added(self.finish('v-1', 'v-2', 'v-3'), 3, 0, 0, 0)
        self.assertEqual(self.stacks(), [('trip', 'upload-' + first, ['upload-' + first, 'upload-' + second])])
        self.assertEqual([event['id'] for event in self.where(other)], ['trip'])

    def test_in_a_new_event_too(self):
        first, second = self.clip('v-1', where=HOME), self.clip('v-2', where=None, day='2026-07-20T09:00:00')
        self.added(self.finish('v-1', 'v-2'), 2, 0, 0, 0)
        self.assertEqual(self.where(first)[0]['id'], self.where(second)[0]['id'])
        self.assertEqual(len(self.stacks()), 1)

    def test_an_uncertain_time_makes_no_stack(self):
        self.trip()
        self.send('v-1')
        video, answer = self.send('v-2', dateUncertain=True)
        self.added(answer, 1, 0, 0, 0)
        self.assertEqual((self.stacks(), [event['id'] for event in self.where(video)]), ([], ['trip']))

    def test_an_administrator_separates_them_and_they_stay_apart(self):
        self.trip()
        first, second = ('upload-' + self.send(client)[0] for client in ('v-1', 'v-2'))
        card, = self.admin('/api/admin/stacks')[1]['stacks']
        self.assertEqual([(item['id'], item['shown'], item['seconds']) for item in sorted(card['photos'], key=lambda item: not item['shown'])],
                         [(first, True, 8.0), (second, False, 8.0)])
        self.assertEqual(self.admin('/api/admin/stacks/cover', {'stack': card['id'], 'photo': second})[0], 200)
        self.assertEqual(self.shown('trip')['stacks'][0]['cover'], second)
        self.assertEqual(self.admin('/api/admin/stacks/decide', {'stack': card['id'], 'action': 'separate'})[0], 200)
        self.assertNotIn('stacks', self.shown('trip'))
        third = 'upload-' + self.send('v-3')[0]
        self.assertEqual([stack['photos'] for stack in self.shown('trip')['stacks']], [[first, third]], 'the two stay apart')
        with closing(self.store.connect()) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM training_answer WHERE module='series'").fetchone()[0], 0, 'photos learn nothing from it')

    def test_the_others_of_a_stack_can_be_hidden(self):
        self.trip()
        first, second = ('upload-' + self.send(client)[0] for client in ('v-1', 'v-2'))
        card, = self.admin('/api/admin/stacks')[1]['stacks']
        self.assertEqual(self.admin('/api/admin/stacks/decide', {'stack': card['id'], 'action': 'hide'})[1]['hidden'], 1)
        ids = [item['id'] for item in self.shown('trip')['photos']]
        self.assertEqual((first in ids, second in ids), (True, False))

    def test_a_copy_of_a_hidden_video_waits_for_an_administrator(self):
        self.trip()
        first, _ = self.send('v-1')
        trip = next(event for event in self.store.events() if event['id'] == 'trip')
        self.change('INSERT OR REPLACE INTO edits VALUES(?,?,?,?)', 'trip', json.dumps({'hiddenPhotos': ['upload-' + first]}), 1, '2026-07-06')
        self.assertTrue(trip)
        second, answer = self.send('v-2')
        self.added(answer, 0, 0, 1, 0)
        card, = self.waiting()['videos']
        self.assertEqual((card['id'], card['likeHidden'], card['private'], self.where(second)), (second, True, False, []))
        step = self.decide('allow', second)[1]['batch']
        self.settled(second, 'published')
        self.assertEqual(([event['id'] for event in self.where(second)], self.stacks()), (['trip'], []))
        self.assertEqual(self.admin('/api/admin/held/undo', {'batch': step})[0], 200)
        self.assertEqual((self.state(second)[0], self.waiting()['videos'][0]['likeHidden']), ('similar', True))

    def test_a_copy_of_a_hidden_video_is_never_added_with_the_others(self):
        self.trip()
        first, _ = self.send('v-1')
        self.change('INSERT OR REPLACE INTO edits VALUES(?,?,?,?)', 'trip', json.dumps({'hiddenPhotos': ['upload-' + first]}), 1, '2026-07-06')
        batch = self.new_batch()
        second = self.clip('v-2', batch)
        self.added(self.finish('v-2', batch=batch, members=[], recognize=True), 0, 0, 1, 0)
        self.assertTrue(self.state(second)[1]['awaitPeople'])
        card, = self.waiting()['videos']
        self.assertEqual((card['id'], card['likeHidden'], card['unnamed']), (second, True, False))

    def test_taking_the_import_back_ends_the_stack(self):
        self.trip()
        self.send('v-1')
        batch = self.new_batch()
        second = self.clip('v-2', batch, status='similar')
        self.finish('v-2', batch=batch)
        step = self.decide('allow', second)[1]['batch']
        self.settled(second, 'published')
        self.assertEqual(len(self.stacks()), 1)
        self.admin('/api/admin/held/undo', {'batch': step})
        self.assertEqual((self.stacks(), self.where(second)), ([], []))


if __name__ == '__main__':
    unittest.main()
