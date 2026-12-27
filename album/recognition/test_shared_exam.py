"""The proposals for a shared exam, with invented vectors only."""
import unittest
try:
    import numpy as np
except ModuleNotFoundError:
    raise unittest.SkipTest('optional recognition dependencies')

from .matcher import Rule
from .shared_exam import VARIANTS, ask, decide
from .test_library_exam import MAY, UNIT, mix

LIMITS = Rule(.68, .10, .40)
A, B, C, D = VARIANTS


class SharedExamTests(unittest.TestCase):
    def setUp(self):
        self.photos, self.faces, self.labels, self.members = {}, {}, {}, set()

    def add(self, names, *vectors, event=None, **more):
        p = str(len(self.photos))
        self.photos[p] = dict(year=2020, month=MAY, event=event or 'e'+p, names=sorted(names), **more)
        self.faces.update({(p, i): dict(strong=True, vector=v) for i, v in enumerate(vectors)})
        if len(names) == len(vectors) == 1:
            self.labels[p, 0] = (names, 'single')
        self.members |= set(names)
        return p

    def family(self, *sizes):
        for i, (name, amount) in enumerate(zip('abcdef', sizes)):
            for _ in range(amount):
                self.add(name, UNIT[i])

    def result(self, variant, born=None):
        self.answers = ask(self.photos, self.faces, self.labels, sorted(self.members), LIMITS, born or {})
        result, self.shared = decide(self.answers, sorted(self.members), variant)
        return {m: r['why'] for m, r in result.items()}

    def test_a_family_shares_its_evidence(self):
        self.family(70, 50, 30, 9)
        self.assertEqual(self.result(A), dict(a='passed', b='passed', c='passed', d='few'))
        self.assertEqual((self.shared['checked'], self.shared['wrong'], self.shared['pairs']), (159, 0, 0))
        self.assertEqual(self.result(D)['c'], 'passed')
        self.setUp()
        self.family(70, 48, 30)
        self.assertEqual(self.result(A), dict(a='shared', b='shared', c='shared'))
        self.setUp()
        self.family(160, 40, 15)
        self.assertEqual((self.result(C)['c'], self.result(D)['c']), ('passed', 'few'))

    def test_wrong_names_cannot_show_without_other_people(self):
        self.family(200, 30)
        self.assertEqual(self.result(C), dict(a='alone', b='alone'))

    def test_many_photos_of_one_occasion_are_one(self):
        self.family(60, 60, 20)
        for _ in range(30):
            self.add('a', UNIT[0], event='party')
        self.assertEqual((self.result(A)['a'], self.shared['checked']), ('shared', 141))

    def test_a_confused_pair_stops_both_and_nobody_else(self):
        self.family(80, 80, 80, 80, 80)
        for n in range(4):      # Ben, and more like Anna. Still a little like himself
            self.add('b', (.74*UNIT[0] + .15*UNIT[1] + (1-.74**2-.15**2)**.5*UNIT[90+n]).astype(np.float32))
        self.assertEqual(self.result(C), dict(a='confused', b='confused', c='passed', d='passed', e='passed'))
        self.assertEqual((self.shared['checked'], self.shared['wrong'], self.shared['pairs']), (240, 0, 1))

    def test_one_wrong_name_stops_the_pair_and_still_counts_for_all(self):
        self.family(60, 60, 60)
        self.add('b', mix(0, 1, .85))
        self.assertEqual(self.result(B), dict(a='confused', b='confused', c='shared'))
        self.assertEqual((self.shared['checked'], self.shared['wrong']), (181, 1))

    def test_in_a_large_library_one_wrong_name_is_no_confusion(self):
        self.family(100, 100, 100)
        self.add('b', mix(0, 1, .85))        # one of 201 names of these two
        self.assertEqual(self.result(B), dict(a='confused', b='confused', c='passed'))
        self.assertEqual(self.result(C), dict(a='passed', b='passed', c='passed'))
        self.setUp()
        self.family(20, 20, 200)
        self.add('b', mix(0, 1, .85))        # one of 41
        self.assertEqual(self.result(C), dict(a='confused', b='confused', c='passed'))
        self.assertEqual((self.shared['checked'], self.shared['wrong']), (241, 1))

    def test_one_wrong_label_does_not_stop_two_people(self):
        self.family(20, 20, 200)
        p = self.add('b', UNIT[0])
        self.assertEqual(self.result(B), dict(a='confused', b='confused', c='passed'))
        self.assertEqual(self.result(C), dict(a='passed', b='passed', c='passed'))
        self.assertEqual((self.shared['checked'], self.shared['wrong'], self.answers.doubtful), (241, 1, {(p, 0): ('b', 'a')}))
        self.add('b', UNIT[0])
        self.assertEqual(self.result(C), dict(a='confused', b='confused', c='passed'))

    def test_a_label_is_only_doubted_when_good_examples_of_that_person_exist(self):
        # Leo is a baby on one photo and nine on all others: that he looks different proves nothing.
        self.family(20, 80, 20)
        self.family(0, 0, 0, 80, 80)
        born = dict(c=MAY-9*12, a=0, b=0)
        self.add('c', UNIT[0])
        self.photos[str(len(self.photos)-1)].update(year=2011, month=MAY-9*12+3)
        self.assertEqual({m for m, why in self.result(C, born).items() if why == 'confused'}, {'a', 'c'})
        self.assertEqual(self.answers.doubtful, {})

    def test_two_people_who_look_alike_without_the_right_one_known(self):
        self.family(60, 0, 60)
        for _ in range(30):
            self.add('b', mix(1, 0, .80))    # with Ben known he is named rightly, without him he would be Anna
        for _ in range(20):
            self.add('d', UNIT[9])
        self.assertEqual(self.result(A)['b'], 'passed')
        self.assertEqual(self.result(A)['a'], 'passed')
        self.add('b', mix(1, 0, .70))
        self.assertEqual(self.result(A)['b'], 'passed')     # once is no pattern
        self.setUp()
        self.family(60, 0, 60)
        for _ in range(60):
            self.add('b', mix(1, 0, .70))
        self.assertEqual(self.result(A), dict(a='confused', b='confused', c='passed'))

    def test_groups_count_when_the_names_leave_no_doubt(self):
        self.family(40, 40, 40)
        for _ in range(20):
            self.add('ab', UNIT[0], UNIT[1])
        self.assertEqual((self.result(A)['a'], self.shared['checked']), ('shared', 120))
        self.assertEqual((self.result(B)['a'], self.shared['checked']), ('passed', 160))

    def test_groups_that_prove_nothing(self):
        self.family(20, 20, 20)
        for names, vectors in (('ab', (UNIT[0], UNIT[1], UNIT[60])),        # a face more than names
                               ('ab', (UNIT[0], UNIT[60])),                  # one of the two is not recognised
                               ('abc', (UNIT[0], UNIT[1], UNIT[2])),         # a wrong name could only be one of these
                               ('ab', (UNIT[0], UNIT[0])),                   # one person twice
                               ('ab', (UNIT[2], UNIT[2]))):
            self.add(names, *vectors)
        self.add('ab', UNIT[0], UNIT[1], suggested=True)
        self.result(B)
        self.assertEqual((self.shared['checked'], self.shared['wrong']), (60, 0))

    def test_a_wrong_name_on_a_group(self):
        self.family(80, 80, 80)
        self.add('ab', UNIT[0], mix(2, 1, .85))      # Ben, taken for Cleo
        self.assertEqual(self.result(A), dict(a='passed', b='passed', c='passed'))
        self.assertEqual(self.result(B), dict(a='passed', b='confused', c='confused'))
        self.assertEqual(self.shared['wrong'], 1)
