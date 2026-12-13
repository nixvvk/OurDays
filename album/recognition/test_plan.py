import json
import unittest
try:
    import numpy as np
except ModuleNotFoundError:
    raise unittest.SkipTest('optional recognition dependencies')

from .plan import plan


def example(n):
    people = [dict(id=m, kind='member', automatic=False) for m in ['a', 'b', 'c', 'd']]
    people.append(dict(id='i', kind='ignore'))
    vectors = np.eye(128, dtype=np.float32)
    photos, readings = [], {}
    for i in range(n):
        k = str(i)
        names = [people[i % 4]['id']] if i < 80 else []
        photos.append(dict(photo=k, year=2020, names=names, named=bool(names), event=str(i // 4)))
        readings[k] = [dict(x=.3, y=.4, size=.25, strong=True, usable=True, vector=vectors[i % 5 if i>=80 else i % 4])]
    data = dict(interface=1, rule=dict(score=.72, margin=.1, line=.4, version='test'),
                people=people, photos=photos, answers=[], hints=[])
    return data, readings


class PlanningTests(unittest.TestCase):
    def test_repeated_deterministic_bounded_and_no_automatic_names(self):
        data, readings = example(600)
        result = plan(data, readings)
        self.assertEqual(result, plan(data, readings))
        self.assertEqual(result['names'], [])
        self.assertTrue(result['cards'])
        self.assertTrue(result['unknown'])
        for card in result['cards'] + result['unknown']:
            self.assertLessEqual(len(card['faces']), 24)
            self.assertNotEqual(card.get('person'), 'i')
        self.assertNotIn('vector', json.dumps(result))
        self.assertEqual(result['groups']['80'], 'sure')
        self.assertEqual(result['groups']['84'], 'no_family')

    def test_rejected_face_never_promotes_a_runner_up(self):
        data, readings = example(95)
        data['answers'] = [dict(photo='80', person='a', kind='is_not', at='2020', x=.3, y=.4, size=.25)]
        result = plan(data, readings)
        self.assertIsNone(result['faces'][80]['suggestion'])
        self.assertFalse(any(('80', 0) in c['faces'] for c in result['cards']))
        del readings['80']
        with self.assertRaises(ValueError):
            plan(data, readings)
