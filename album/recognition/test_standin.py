import unittest

try:
    from .standin import make, plan
except ModuleNotFoundError as e:
    if e.name != 'numpy':
        raise
    raise unittest.SkipTest('optional recognition dependencies')


class StandInTests(unittest.TestCase):
    def test_artificial_groups(self):
        rows = [dict(photo=k, event=str(i), faces=[dict(person=m, x=.2, y=.4, size=.1, width=.1, height=.15)])
                for i, (k, m) in enumerate([('week-1','a'), ('week-2','a'), ('trip-1','a'), ('garden','a'),
                                             ('week-4','a'), ('jump-1','b'), ('week-5','b'), ('jump-3','a')])]
        rows.append(dict(photo='paper', event='9', faces=[]))
        expected = plan(*make(rows))
        self.assertEqual(expected, plan(*make(rows)))
        self.assertEqual(set(expected['groups'].values()), {'sure','confirm','no_family','no_people'})
        self.assertTrue(expected['unknown'])
        self.assertTrue(expected['cards'])
        self.assertEqual(expected['names'], [])
