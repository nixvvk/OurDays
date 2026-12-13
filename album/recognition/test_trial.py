import unittest
from random import Random

try:
    import numpy as np
except ModuleNotFoundError:
    raise unittest.SkipTest("Optional NumPy is absent")

from .trial import Picture, run
from .opencv import Face


def fixture(n):
    rng = Random(839)
    for i in range(1, n + 1):
        m = i % 2
        face = Face((20, 20, 80, 80), .99, 22, 60, np.eye(2)[m])
        yield Picture(i, i, 2000, rng.getrandbits(64).to_bytes(8, "big"), (face,), m + 1)


class TrialTests(unittest.TestCase):
    def test_artificial_end_to_end_and_order_independence(self):
        pictures = list(fixture(1000))
        result = run(pictures, seed=5, error_percent=1)
        self.assertEqual(result["status"], "proxy_only")
        self.assertEqual(result["holdout"]["correct"], result["partition_sizes"]["holdout"])
        self.assertEqual(result["holdout"]["impostors"], 0)
        self.assertEqual(result["partition_blocks"], result["partition_sizes"])
        self.assertEqual(result["reference_blocks"], result["references"])
        self.assertEqual(result["holdout"]["blocks"]["correct"], result["partition_blocks"]["holdout"])
        self.assertEqual(run(reversed(pictures), seed=5, error_percent=1), result)

    def test_keep_bridges_even_without_a_label(self):
        a, b, c = fixture(3)
        rows = [Picture(1, 1, 2000, a.digest, a.faces, 1, (4,)),
                Picture(2, 2, 2000, b.digest, (), links=(4,)),
                Picture(3, 2, 2000, c.digest, c.faces, 2)]
        result = run(rows, seed=4, error_percent=1)
        self.assertEqual(result["largest_block"], 3)
        self.assertEqual(result["status"], "insufficient_references")

    def test_stop_before_scoring_for_large_clusters_and_small_samples(self):
        rows = [Picture(i, i, 2001, b'abcdefgh', ()) for i in range(1, 10)]
        self.assertEqual(run(rows, seed=3, error_percent=1)["status"], "inspect_copy_links")
        self.assertEqual(run(fixture(60), seed=3, error_percent=1)["status"], "no_validation_rule")
        with self.assertRaises(ValueError):
            run([Picture(1, 1, 2000, b'abcdefgh', (), links=(0,))], seed=2, error_percent=1)
