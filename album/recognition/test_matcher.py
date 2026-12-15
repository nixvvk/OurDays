import unittest
try:
    import numpy
except ModuleNotFoundError:
    raise unittest.SkipTest("Optional NumPy is absent")


from .benchmark import Probe, choose, count
from .matcher import Evidence, Gallery, Rule, decide, resolve_photo


class Matching(unittest.TestCase):
    def setUp(self):
        self.gallery = Gallery(
            [[1, 0], [1, 0], [2, 0], [3, 0], [0, 1], [.8, .2]],
            members=[1, 1, 1, 1, 2, 1], cases=[5, 6, 7, 8, 9, 10],
            blocks=[1, 1, 2, 3, 3, 4], years=[2000, 2000, 2001, 2002, 2000, 2020])
        self.rule = Rule(.55, .1)

    def test_multiple_independent_references_and_temporal_preference(self):
        old, recent = self.gallery.rank([[10, 0], [1, 0]], blocks=[10, 11], years=[2000, 2020])
        self.assertEqual(old[0].examples, (5, 7, 8))
        self.assertEqual(recent[0].examples[0], 10)
        self.assertEqual(decide(old, self.rule, good=True), 1)
        self.assertEqual(decide(old, self.rule, good=False), -1)
        self.assertEqual(decide(old, self.rule, good=True, rejected=[1]), -1)

    def test_undated_photo_has_no_year_penalty(self):
        for years in ([1],[2024]):
            gallery=Gallery([[1,0]],members=[1],cases=[1],blocks=[1],years=years)
            estimate,=gallery.rank([[1,0]],blocks=[2],years=[2024 if years==[1] else 1])
            self.assertAlmostEqual(estimate[0].score,1.)

    def test_same_block_is_excluded_and_sparse_votes_need_review(self):
        same, sparse = self.gallery.rank([[1, 0], [0, 1]], blocks=[1, 10], years=[2000, 2000])
        self.assertFalse(set(same[0].examples).intersection({5, 6}))
        self.assertEqual(decide(sparse, self.rule, good=True), -1)
        self.assertEqual(resolve_photo([1, 1, 2, 0, -1]), [-1, -1, 2, 0, -1])

    def test_no_guess_on_tie_or_low_similarity(self):
        close = [Evidence(1, .7, (1, 2, 3)), Evidence(2, .68, (4, 5, 6))]
        self.assertEqual(decide(close, self.rule, good=True), -1)
        self.assertEqual(decide([Evidence(3, .15, (9,))], self.rule, good=True), 0)
        self.assertEqual(decide([], self.rule, good=True), 0)

    def test_invalid_queries(self):
        for sample in ([0, 0], [1], [float('nan'), 1], [float('inf'), 1]):
            with self.assertRaises(ValueError):
                list(self.gallery.rank([sample], blocks=[10], years=[2001]))
        with self.assertRaises(ValueError):
            Rule(.3, 0)

    def test_threshold_search_abstains_when_no_candidate_meets_both_constraints(self):
        match = Evidence(1, .8, (1, 2, 3))
        other = Evidence(2, .73, (4, 5, 6))
        good = Probe(1, (match,), True)
        bad = Probe(2, (match,), True)
        self.assertIsNone(choose([good] * 99, error_percent=1))
        self.assertIsNone(choose([bad] * 110, error_percent=1))
        stress = Probe(1, (match, other), True)
        # A threshold above the old grid of .70 now rejects this runner-up.
        self.assertEqual(choose([stress] * 110, error_percent=1).score, .80)
        strong = Probe(1, (Evidence(1, .95, (1, 2, 3)), Evidence(2, .83, (4, 5, 6))), True)
        self.assertIsNone(choose([strong] * 110, error_percent=1))
        mixed = [good] * 100 + [bad]
        self.assertIsNone(choose(mixed, error_percent=.5))
        rule = choose(mixed, error_percent=1)
        self.assertEqual(count(mixed, rule)['wrong'], 1)

    def test_repeated_frames_count_once_per_block_per_outcome(self):
        rank = (Evidence(1, .85, (1, 2, 3)),)
        rows = [Probe(1, rank, True, 7)] * 12 + [Probe(2, rank, True, 8)]
        scores = count(rows, Rule(.8, .03))
        self.assertEqual(scores["correct"], 12)
        self.assertEqual(scores["blocks"], dict(total=2, correct=1, wrong=1, review=0, unknown=0, impostors=1))
