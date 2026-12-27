"""The shared exam and the rule of the right time, with invented vectors only."""
import unittest
try:
    import numpy as np
except ModuleNotFoundError:
    raise unittest.SkipTest('optional recognition dependencies')

from .matcher import Gallery, Rule
from .shared_exam import CHOSEN, VARIANTS, ask, decide, examine, sure_in_time, timely, unsettled
from .test_library_exam import MAY, UNIT, library, mix
from . import library_exam

LIMITS = Rule(.68, .10, .40)
A, B, C, D = VARIANTS


class UnsettledTests(unittest.TestCase):
    """Leo is born in June 2010 and asked about. Who keeps the album asking, with nine occasions or fewer?"""
    LEO = 2010*12+5

    def asks(self, other, age=5, leo=LEO, occasions=9):
        born = dict(leo=leo, mia=other)
        return unsettled('leo', self.LEO+age*12, {m: b for m, b in born.items() if b is not None}, dict(leo=0, mia=occasions)) == ['mia']

    def test_children_at_most_three_years_apart(self):
        for year, expected in ((2006, False), (2007, True), (2010, True), (2013, True), (2014, False)):
            self.assertIs(self.asks(year*12+11), expected, year)
        self.assertFalse(self.asks(2010*12, occasions=10))
        self.assertFalse(self.asks(2013*12, age=2), 'not born yet')
        self.assertTrue(self.asks(2012*12+11, age=2), 'a year alone counts from its first day')

    def test_on_photos_where_both_are_grown_up_nobody_asks(self):
        self.assertTrue(self.asks(2008*12, age=15))
        self.assertTrue(self.asks(2012*12+5, age=17), 'the other one is still a child')
        self.assertFalse(self.asks(2012*12+5, age=18))

    def test_somebody_without_a_birthday(self):
        self.assertTrue(self.asks(None, age=15))
        self.assertFalse(self.asks(None, age=16), 'Leo is no child any more')
        self.assertFalse(self.asks(None, occasions=10))
        self.assertFalse(self.asks('adult:2010'))
        self.assertTrue(self.asks('adult:2016'), 'before the photos that the answer was about')
        for leo in (None, 'adult:2000'):
            self.assertFalse(self.asks(2010*12, leo=leo), 'nobody knows that Leo is a child')

    def test_a_photo_without_a_day(self):
        self.assertEqual(unsettled('leo', 0, dict(leo=self.LEO, mia=self.LEO), dict(leo=0, mia=0)), [])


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

    def result(self, variant, born=None, **k):
        self.answers = ask(self.photos, self.faces, self.labels, sorted(self.members), LIMITS, born or {}, **k)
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

    def test_the_album_uses_the_third_variant(self):
        self.family(70, 50, 30, 9)
        self.assertEqual(self.result(C), {m: r['why'] for m, r in examine(self.photos, self.faces, self.labels, sorted(self.members), LIMITS, {})[0].items()})
        self.assertIs(CHOSEN, C)

    def test_who_has_the_evidence_of_the_first_exam(self):
        """`proven` says the same as library_exam.examine, on photos of one person each."""
        alike = [(m, UNIT[i], 250) for i, m in enumerate('abc')] + [('d', mix(2, 3, .8), 250)]
        swapped = library(*((m, UNIT[i], 250) for i, m in enumerate('abcd')))
        for n in range(8):
            swapped[1][str(n), 0] = dict(strong=True, vector=UNIT[1])
        for data in (library(*((m, UNIT[i], 220) for i, m in enumerate('abcd')), ('few', UNIT[9], 100)), library(*alike), swapped,
                     library(('a', UNIT[0], 620), ('b', UNIT[1], 310), ('c', UNIT[2], 310)),
                     library(('a', UNIT[0], 620), ('b', UNIT[1], 300), ('c', UNIT[2], 300), ('d', UNIT[3], 19))):
            photos, faces, labels, members = data
            for p, (m, _) in labels.items():
                photos[p[0]]['names'] = [m]
            first = library_exam.examine(photos, faces, labels, members, LIMITS, {})
            self.assertEqual({m: r['proven'] for m, r in examine(photos, faces, labels, members, LIMITS, {})[0].items()},
                             {m: r['passed'] for m, r in first.items()})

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
        result = decide(self.answers, sorted(self.members), C)[0]      # what the page tells the family
        self.assertEqual([result[m]['mixed'] for m in 'abc'], [['b'], ['a'], []])
        self.assertEqual({k: result['c'][k] for k in ('own', 'family', 'familyNeeds')}, dict(own=10, family=240, familyNeeds=149))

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

    def test_an_answer_about_a_doubtful_name(self):
        self.family(20, 20, 200)
        p = self.add('b', UNIT[0])
        self.result(C)
        self.assertEqual((self.answers.doubtful, self.shared['wrong']), ({(p, 0): ('b', 'a')}, 1))
        self.labels[p, 0] = ('b', 'parent')         # Yes: no doubt any more, and still a mistake of the album
        self.result(C)
        self.assertEqual((self.answers.doubtful, self.shared['wrong']), ({}, 1))
        self.assertEqual(set(self.answers.confused), {(False, False, frozenset('ab'))})

    def test_an_answer_about_a_doubtful_name_on_a_group(self):
        self.family(20, 20, 200)
        p = self.add('bc', UNIT[0], UNIT[2])
        self.result(C)
        self.assertEqual((self.answers.doubtful, self.shared['wrong']), ({(p, 0): ('b', 'a')}, 1))
        self.result(C, refused={(p, 'b')})          # No: the names no longer say who is there
        self.assertEqual((self.answers.doubtful, self.shared['checked'], self.shared['wrong']), ({}, 240, 0))

    def test_a_wrong_name_on_a_group(self):
        self.family(80, 80, 80)
        self.add('ab', UNIT[0], mix(2, 1, .85))      # Ben, taken for Cleo
        self.assertEqual(self.result(A), dict(a='passed', b='passed', c='passed'))
        self.assertEqual(self.result(B), dict(a='passed', b='confused', c='confused'))
        self.assertEqual(self.shared['wrong'], 1)


class RightTimeTests(unittest.TestCase):
    """The proposal that the three best examples come only from the right time."""
    def examples(self, *items):
        return [dict(vector=v, year=month//12, month=month, block=n) for n, (v, month) in enumerate(items, 2)]

    def name(self, examples, *others, face=UNIT[0], taken=MAY, born=None):
        """The rule on one face: a person with these examples, and others with one vector each. Compared with all years first."""
        query = dict(vector=face, year=max(1, taken//12), month=taken, block=1)
        people = [examples, *(self.examples(*[(v, MAY-120)]*3) for v in others)]
        rows = [(m, e) for m, items in enumerate(people, 1) for e in items]
        ranking = next(iter(Gallery([e['vector'] for _, e in rows], members=[m for m, _ in rows], cases=list(range(1, 1+len(rows))),
                                    blocks=[e['block']+100*m for m, e in rows], years=[max(1, e['year']) for _, e in rows])
                            .rank([face], blocks=[1], years=[query['year']])))
        asked = []

        def best():
            asked.append(timely(ranking, born, taken, query, people[ranking[0].member-1]))
            return asked[-1]
        self.assertEqual(ranking[0].member, 1)
        given = sure_in_time(ranking, LIMITS, best)
        self.evidence, self.ranking = asked[0] if asked else None, ranking
        return given

    def test_an_old_example_among_the_best_three_no_longer_holds_the_name_back(self):
        good = [(mix(0, 9+n, .9), MAY-n) for n in range(3)]
        for month in (MAY-40, 0):       # from another time, or without a date
            self.assertEqual(self.name(self.examples((UNIT[0], month), *good)), 1)
            self.assertEqual(self.evidence.examples, (1, 2, 3))     # the score is that of the three others
            self.assertLess(self.evidence.score, .91)
        self.assertEqual(self.name(self.examples(*good, (mix(0, 20, .8), MAY-40))), 1)
        self.assertEqual(self.evidence, self.ranking[0])    # nothing changes when the best three are from the right time
        self.assertEqual(self.name(self.examples((UNIT[0], MAY-40), *good[:2])), 0)    # two are not enough
        self.assertIsNone(self.evidence)
        self.assertEqual(self.name(self.examples(*good), taken=0), 0)      # nobody knows what the right time is

    def test_the_examples_from_the_right_time_have_to_be_sure_enough_themselves(self):
        self.assertEqual(self.name(self.examples(*[(UNIT[0], MAY-60)]*3, *[(mix(0, 9, .67), MAY)]*3)), 0)
        self.assertEqual(self.name(self.examples(*[(UNIT[0], MAY-60)]*3, *[(mix(0, 9, .69), MAY)]*3)), 1)

    def test_others_are_compared_with_all_their_years(self):
        # The brother was as old ten years ago as this face is now, and looked nearly the same.
        mine = self.examples(*[(UNIT[0], MAY-60)]*3, *[(mix(0, 9, .85), MAY)]*3)
        self.assertEqual(self.name(mine, mix(0, 8, .75)), 1)
        self.assertEqual(self.name(mine, mix(0, 8, .82)), 0)
        self.assertIsNotNone(self.evidence)

    def test_the_age_says_what_the_right_time_is(self):
        examples = self.examples(*[(UNIT[0], MAY-20)]*3)
        self.assertEqual([self.name(examples, born=born) for born in (None, MAY-36, MAY-10*12, MAY-30*12, MAY+1)], [0, 0, 1, 1, 0])
        self.assertEqual(self.name(self.examples(*[(UNIT[0], 0)]*3), born=MAY-30*12), 1)      # an adult, as today

    def test_the_same_occasion_counts_once(self):
        examples = self.examples(*[(UNIT[0], MAY)]*3)
        examples[1]['block'] = examples[0]['block']
        self.assertEqual(self.name(examples), 0)
        self.assertEqual(self.name(self.examples(*[(UNIT[0], MAY)]*3)), 1)

    def test_the_exam_uses_the_same_rule(self):
        family = SharedExamTests()
        family.setUp()
        family.family(60, 60, 60)
        for _ in range(30):       # every face of Anna looks most like old photos of her
            p = family.add('a', UNIT[0])
            family.photos[p].update(year=2010, month=MAY-120)
        for n, p in enumerate(list(family.photos)[:60]):
            family.faces[p, 0]['vector'] = mix(0, 9+n, .9)
        for right_time, checked in ((False, 150), (True, 210)):
            family.result(C, right_time=right_time)
            self.assertEqual((family.shared['checked'], family.shared['wrong']), (checked, 0))

    def test_a_label_is_doubted_when_examples_from_the_right_time_exist(self):
        family = SharedExamTests()
        family.setUp()
        family.family(60, 60, 60)
        for n in range(4):        # Ben as a child looked a little more like this face
            old = family.add('b', mix(1, 0, .95))
            family.photos[old].update(year=2010, month=MAY-120)
        wrong = family.add('b', UNIT[0])
        for right_time, doubtful in ((False, {}), (True, {(wrong, 0): ('b', 'a')})):
            family.result(C, right_time=right_time)
            self.assertEqual(family.answers.doubtful, doubtful)
