import unittest
from itertools import combinations
from collections import Counter

from .evaluation import (
    Case, Assignment, MISSED, REVIEW, UNKNOWN,
    split, report, audit_keys, audit, _upper_count,
)


def holdout(n):
    return {i: Assignment("holdout", i, 1 + i % 2) for i in range(1, n + 1)}


class TrialTests(unittest.TestCase):
    def test_connections_chain_across_photos_events_and_duplicate_groups(self):
        rows = [Case(1, 1, 1, 1), Case(2, 1, 2, 1), Case(3, 2, 2, 1, (17,)),
                Case(4, 3, 3, 2, (17, 18)), Case(5, 4, 4, 2, (18,)),
                Case(6, 17, 18, 2)]
        plan = split(rows, 1)
        self.assertEqual(plan, split(reversed(rows), 1))
        self.assertEqual({plan[i].block for i in range(1, 6)}, {1})
        self.assertEqual(len({plan[i].part for i in range(1, 6)}), 1)
        self.assertEqual(plan[6].block, 6)
        with self.assertRaises(ValueError):
            split(rows * 2, 1)
        with self.assertRaises(ValueError):
            split([Case(7, 1, 0, 1)], 1)

    def test_partition_cannot_be_cherry_picked(self):
        rows = [Case(i, i, i, 1) for i in range(1, 101)]
        plan = split(rows, 34)
        self.assertEqual({v.part for v in plan.values()}, {"train", "validation", "holdout"})
        test = {k: 1 for k, v in plan.items() if v.part == "holdout"}
        invalid = [dict(list(test.items())[1:]), {**test, 101: 1}, {**test, min(test): -3}]
        for decisions in invalid:
            with self.assertRaises(ValueError):
                report(plan, "holdout", decisions, {})
        with self.assertRaises(ValueError):
            report(plan, "validation", test, {})
        with self.assertRaises(ValueError):
            report(plan, "holdout", test, {101: 1})
        with self.assertRaises(ValueError):
            report(plan, "holdout", test, {min(test): -1})

    def test_assigned_vs_actual_outsiders_and_abstention(self):
        decisions = {1: 1, 2: 2, 3: 1, 4: REVIEW, 5: UNKNOWN, 6: MISSED, 7: 2}
        truth = {1: 1, 2: 1, 3: 0, 4: 2, 5: 0, 6: 1}
        result = report(holdout(7), "holdout", decisions, truth)
        groups = result["groups"]
        row = groups["all"]
        self.assertEqual(row["auto"], 4)
        self.assertEqual(row["wrong"], 2)
        self.assertEqual(row["unverified_auto"], 1)
        self.assertEqual(row["error_on_verified_auto"], 2/3)
        self.assertEqual(row["false_accept_rate"], 1/2)
        self.assertEqual(row["member_coverage"], 1/4)
        self.assertEqual(row["review"], 1)
        self.assertEqual(row["missed"], 1)
        self.assertEqual(row["unknown"], 1)
        self.assertEqual(result["confusions"], {"0->1": 1, "1->2": 1})
        self.assertEqual(groups["actual/1/era/1"]["member_coverage"], 0)
        self.assertEqual(groups["assigned/1"]["error_on_verified_auto"], 1/2)
        self.assertIsNone(groups["assigned/2/era/2"]["error_on_verified_auto"])

    def test_silence_never_passes(self):
        result = report(holdout(1), "holdout", {1: REVIEW}, {1: 1})["groups"]["all"]
        self.assertIsNone(result["error_on_verified_auto"])
        self.assertEqual(result["member_coverage"], 0)
        with self.assertRaises(ValueError):
            audit(holdout(1), {1: REVIEW}, {}, 0, 13)

    def test_audit_sample_does_not_depend_on_input_order_or_truth(self):
        plan = holdout(500)
        decisions = {k: 1 if k % 2 else REVIEW for k in plan}
        keys = audit_keys(plan, decisions, 20, 72)
        self.assertEqual(len(set(keys)), 20)
        self.assertTrue(all(k % 2 for k in keys))
        self.assertEqual(keys, audit_keys(plan, dict(reversed(list(decisions.items()))), 20, 72))
        with self.assertRaises(ValueError):
            audit(plan, decisions, {k: 1 for k in keys[1:]}, 20, 72)

    def test_uncertainty_and_exact_census(self):
        plan = holdout(10000)
        decisions = {k: 1 for k in plan}
        tiny = audit(plan, decisions, decisions, 20, 1)
        self.assertFalse(tiny["within_one_percent"])
        self.assertEqual(tiny["upper_wrong_95"], 1389)
        larger = audit(plan, decisions, decisions, 300, 1)
        self.assertTrue(larger["within_one_percent"])
        self.assertEqual(larger["upper_wrong_95"], 97)
        truth = {k: int(k > 100) for k in plan}
        self.assertTrue(audit(plan, decisions, truth, 10000, 1)["within_one_percent"])
        truth[101] = 0
        self.assertFalse(audit(plan, decisions, truth, 10000, 1)["within_one_percent"])

    def test_upper_limit_has_at_least_95_percent_coverage_by_enumeration(self):
        for total in range(1, 11):
            for n in range(1, total + 1):
                limits = [_upper_count(total, n, k) for k in range(n + 1)]
                for actual in range(total + 1):
                    observed = Counter(sum(k < actual for k in sample)
                                       for sample in combinations(range(total), n))
                    misses = sum(count for k, count in observed.items() if limits[k] < actual)
                    self.assertLessEqual(misses * 20, sum(observed.values()))


if __name__ == "__main__":
    unittest.main()
