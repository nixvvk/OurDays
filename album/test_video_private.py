"""How many private pictures hold a video, and the second look at videos that an older rule held."""
import json
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from hosting import screening, video_private
from test_video_frames import CALM, StateTests as _States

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

if __name__ == '__main__':
    unittest.main()
