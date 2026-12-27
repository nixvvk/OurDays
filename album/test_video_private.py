"""How many private pictures hold a video, and the second look at videos that an older rule held."""
import json
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from PIL import Image

from hosting import screening, video_frames, video_places, video_private
from test_video_places import HOME, Placing
from test_video_review import PRIVATE
from test_video_frames import CALM, LOOK_NEXT, StateTests as _States

BODY, SCENE = ['private'], ['private', 'scene']


def settled(frames, *whys):
    return video_private.settle([{'at': at, 'why': why} for at, why in enumerate(whys)], frames)


class RuleTests(unittest.TestCase):
    def test_a_part_of_the_body_in_two_pictures_holds(self):
        self.assertEqual(settled(300, BODY), [])
        self.assertEqual([item['why'] for item in settled(300, BODY, BODY)], [['private']] * 2)

    def test_the_scene_alone_needs_half_of_the_pictures(self):
        self.assertEqual(settled(10, *[SCENE] * 4), [])
        self.assertEqual([item['why'] for item in settled(10, *[SCENE] * 5)], [['private']] * 5)
        self.assertEqual(len(settled(10, BODY, *[SCENE] * 4)), 5, 'one part of the body counts with them')

    def test_a_very_short_video(self):
        self.assertEqual(len(settled(1, SCENE)), 1)
        self.assertEqual(settled(2, SCENE), [])
        self.assertEqual(len(settled(2, SCENE, SCENE)), 2)

    def test_other_findings_stay(self):
        self.assertEqual(settled(100, ['document', *SCENE], ['screenshot'], ['unavailable']),
                         [{'at': 0, 'why': ['document']}, {'at': 1, 'why': ['screenshot']}, {'at': 2, 'why': ['unavailable']}])

    def test_the_signs_of_one_picture(self):
        both = {**CALM, 'context': .9, screening.GENITALS[0]: .9}
        self.assertEqual(video_private.signs(CALM), [])
        self.assertEqual(video_private.signs({**CALM, 'context': .9}), SCENE)
        self.assertEqual(video_private.signs(both), BODY)
        self.assertEqual(video_private.signs({**CALM, 'context': .9}, lambda scores: 'hold'), BODY, 'a learned rule decides')
        self.assertIsNone(video_private.signs(CALM, lambda scores: 'unavailable'))

    def test_the_two_scores_for_photos_do_not_count(self):
        wide = {**CALM, 'context': .9, 'outdoor': 0, 'scene_v3': .9, 'scene_checked': 1}
        self.assertEqual(video_private.signs({**wide, 'bare': 0, 'bare_small': 0}), video_private.signs(wide))
        self.assertEqual(video_private.signs({**CALM, 'outdoor': 0, 'scene_v3': 0, 'bare': 1, 'bare_small': 1}), [])


class SecondLookTests(_States):
    """Videos that wait since an older version."""

    def waiting(self, client, status='similar', **details):
        video = self.ready_to_check(client, frames=20, **details)
        self.change('UPDATE video_files SET status=? WHERE id=?', status, video)
        return video

    def setUp(self):
        super().setUp()
        self.store.videos.looked_again = True   # not before a test asks
        self.enterContext(patch.object(self.store, 'screening', SimpleNamespace(check=None, failed=False)))

    def test_only_the_pictures_that_held_it_are_looked_at(self):
        video = self.waiting('v-1', privacy='hold', found=[{'at': 2, 'why': ['private']}, {'at': 6.5, 'why': ['private']}])
        self.answers = {6.5: SCENE}
        self.store.videos.looked_again = False
        self.store.videos.wake.set()
        self.until(lambda: self.row(video)['status'] == 'ready')
        details = self.details(video)
        self.assertEqual((self.looked, details['frames'], details['privacy'], 'found' in details, 'look' in details), ([2, 6.5], 20, 'clear', False, False))
        self.assertEqual(video_private.look_again(self.store), 0, 'once is enough')

    def test_it_stays_held_when_the_new_rule_holds_it(self):
        video = self.waiting('v-1', privacy='hold', found=[{'at': 2, 'why': ['private']}, {'at': 4, 'why': ['private']}])
        self.answers = {2: BODY, 4: BODY}
        self.store.videos.looked_again = False
        self.store.videos.wake.set()
        self.until(lambda: len(self.looked) == 2 and self.row(video)['status'] == 'similar')
        self.assertEqual((self.details(video)['privacy'], len(self.details(video)['found'])), ('hold', 2))

    def test_what_is_left_alone(self):
        found = [{'at': 2, 'why': ['private']}]
        rows = [self.waiting('v-1', privacy='unavailable', found=[*found, {'at': 4, 'why': ['unavailable']}]),
                self.waiting('v-2', privacy='unavailable', found=[{'at': 0, 'why': ['small']}]),
                self.waiting('v-3', privacy='hold', found=found, rule=video_private.RULE),
                self.waiting('v-4', 'published', privacy='hold', found=found), self.waiting('v-5')]
        before = [tuple(self.row(video)) for video in rows]
        self.assertEqual(video_private.look_again(self.store), 0)
        self.assertEqual([tuple(self.row(video)) for video in rows], before)

    def test_nothing_goes_free_while_a_check_is_missing(self):
        video = self.waiting('v-1', privacy='hold', found=[{'at': 2, 'why': ['private']}])
        with patch.object(self.store, 'screening', None):
            self.assertIsNone(video_private.look_again(self.store))
        with patch.dict(self.store.processing_handlers):
            del self.store.processing_handlers['nudity']
            self.assertIsNone(video_private.look_again(self.store))
        self.assertEqual(self.row(video)['status'], 'similar')


for _name in [name for name in dir(_States) if name.startswith('test_')]:
    setattr(SecondLookTests, _name, None)       # they run in their own file
del _States

class ReturningVideos(Placing):
    """Use a finished import with names. A clear second look can put it straight into a family event."""

    def old_video(self, mixed=False):
        video = self.ready(where=HOME, status='similar', frames=20, **PRIVATE)
        (self.root / 'uploads' / 'originals' / (video + '.mp4')).write_bytes(b'v-1' * 50)
        if mixed:
            self.ready('v-2', where=HOME)
            self.added(self.finish('v-1', 'v-2'), 1, 0, 1, 0)
        else:
            self.added(self.finish(), 0, 0, 1, 0)
        self.enterContext(patch.object(self.store, 'screening', SimpleNamespace(check=lambda path: 'clear', failed=False, close=lambda: None)))
        self.enterContext(patch.object(video_frames, 'picture', lambda ff, play, at, out, stop: Image.new('RGB', (480, 320)).save(out)))
        self.enterContext(patch.object(self.store.videos, 'prints', return_value=[]))
        return video

    def remains_private(self, video):
        LOOK_NEXT(self.store.videos)
        video_places.place_next(self.store)
        self.assertEqual(self.where(video), [])
        self.assertEqual(self.fetch(f'/api/upload-media/{video}/play')[0], 404)
        self.assertEqual(self.state(video)[0], 'similar')

    def test_missing_playback_copy_does_not_delete_the_original(self):
        video = self.old_video()
        original = self.root / 'uploads' / 'originals' / (video + '.mp4')
        self.assertEqual(video_private.look_again(self.store), 1)
        self.store.videos.target(video, 'play').unlink()
        LOOK_NEXT(self.store.videos)
        self.assertTrue(original.is_file())
        self.assertEqual(original.read_bytes(), b'v-1' * 50)
        self.assertEqual(self.state(video)[0], 'similar')

    def test_resume_without_screening_does_not_clear_a_video(self):
        video = self.old_video()
        self.assertEqual(video_private.look_again(self.store), 1)
        self.restart()
        self.enterContext(patch.object(self.store, 'screening', None))
        self.enterContext(patch.object(self.store.videos, 'prints', return_value=[]))
        self.remains_private(video)

    def test_copy_replaced_while_waiting_for_a_second_look(self):
        video = self.old_video()
        self.assertEqual(video_private.look_again(self.store), 1)
        self.store.videos.target(video, 'play').write_bytes(b'different video')
        self.remains_private(video)

    def test_hide_between_queuing_and_processing(self):
        video = self.old_video(mixed=True)
        self.assertEqual(video_private.look_again(self.store), 1)
        path = '/api/admin/imports/'
        code, preview = self.admin(path+'preview', dict(batch=self.batch))
        self.assertEqual((code, preview.get('count')), (200, 1), preview)
        self.assertEqual(self.admin(path+'hide', dict(batch=self.batch, ticket=preview['ticket']))[0], 200)
        self.remains_private(video)

    def test_undo_still_counts_after_the_next_start(self):
        video = self.old_video()
        self.decide('allow', video, privacyChecked=True)
        self.settled(video, 'published')
        last = self.waiting()['last']
        self.assertEqual(self.admin('/api/admin/held/undo', {'batch': last['step']})[0], 200)
        self.assertFalse(self.where(video))
        self.restart()
        reader = SimpleNamespace(check=lambda path: 'clear', failed=False, close=lambda: None)
        self.enterContext(patch.object(self.store, 'screening', reader))
        self.enterContext(patch.object(self.store.videos, 'prints', return_value=[]))
        video_private.look_again(self.store)
        self.remains_private(video)

    def test_copy_changes_just_before_the_event_is_written(self):
        video = self.old_video()
        self.assertEqual(video_private.look_again(self.store), 1)
        group = self.store.auto_groups

        def changed(*args, **kwargs):
            result = group(*args, **kwargs)
            self.store.videos.target(video, 'play').write_bytes(b'new copy')
            return result

        with patch.object(self.store, 'auto_groups', changed):
            self.remains_private(video)


if __name__ == '__main__':
    unittest.main()
