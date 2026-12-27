"""How many private pictures hold a video. The second look is in test_video_again.py."""
import unittest

from hosting import screening, video_private
from test_video_frames import CALM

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


if __name__ == '__main__':
    unittest.main()
