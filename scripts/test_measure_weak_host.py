"""Unit tests for scripts/measure-weak-host.py helpers (no Docker needed)."""
import importlib.util
from pathlib import Path
import unittest

SCRIPT = Path(__file__).resolve().parent / "measure-weak-host.py"
SPEC = importlib.util.spec_from_file_location("measure_weak_host", SCRIPT)
MOD = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MOD)


class MeasureWeakHostTests(unittest.TestCase):
    def test_cgroup_parsers(self):
        self.assertEqual(MOD.parse_cgroup_int("1073741824\n"), 1073741824)
        self.assertIsNone(MOD.parse_cgroup_int("max"))
        self.assertIsNone(MOD.parse_cgroup_int(""))
        events = MOD.parse_key_values("low 0\nhigh 3\nmax 1\noom 1\noom_kill 2\n")
        self.assertEqual(events["oom_kill"], 2)
        self.assertEqual(events["high"], 3)
        cpu = MOD.parse_key_values("usage_usec 1234567\nuser_usec 900000\nsystem_usec 334567\n")
        self.assertEqual(cpu["usage_usec"], 1234567)

    def test_latency_summary_and_chunking(self):
        self.assertEqual(
            MOD.summarize_latencies([], 3),
            {"count": 0, "errors": 3, "median_ms": None, "p95_ms": None, "max_ms": None},
        )
        summary = MOD.summarize_latencies([10.0, 20.0, 30.0, 40.0, 50.0, 120.0], 1)
        self.assertEqual(summary["count"], 6)
        self.assertEqual(summary["errors"], 1)
        self.assertEqual(summary["median_ms"], 35.0)
        self.assertEqual(summary["p95_ms"], 120.0)
        self.assertEqual(summary["max_ms"], 120.0)
        self.assertEqual(MOD.chunked([1, 2, 3, 4, 5], 2), [[1, 2], [3, 4], [5]])
        with self.assertRaises(ValueError):
            MOD.chunked([1, 2], 0)

    def test_markdown_table_and_alerts(self):
        sample = [
            {
                "part": 1, "memory": "2g", "cpus": "1", "photos": 300, "videos": 10,
                "first_photo_visible_s": 14.2, "photos_settled_s": 185.0,
                "videos_settled_s": 240.5, "all_done_s": 252.1,
                "peak_memory_mb": 1210.4, "oom_kills": 0, "container_oom_killed": False,
                "browse": {"count": 210, "errors": 0, "median_ms": 4.5, "p95_ms": 28.0, "max_ms": 112.0},
            },
            {
                "part": 1, "memory": "1g", "cpus": "1", "photos": 300, "videos": 10,
                "first_photo_visible_s": 18.0, "photos_settled_s": 210.0,
                "videos_settled_s": 320.0, "all_done_s": 340.0,
                "peak_memory_mb": 980.0, "oom_kills": 1, "container_oom_killed": False,
                "browse": {"count": 250, "errors": 0, "median_ms": 8.0, "p95_ms": 64.0, "max_ms": 1240.0},
            },
        ]
        md = MOD.format_markdown(sample, "deadbeef")
        self.assertIn("`2g`, `1 CPU`", md)
        self.assertIn("`1g`, `1 CPU`", md)
        self.assertIn("1210.4 MB", md)
        self.assertIn("73.2s for 100 photos", md)
        self.assertIn("## Alerts", md)
        self.assertIn("OOM kill observed", md)
        self.assertIn("Browse responsiveness degraded", md)


if __name__ == "__main__":
    unittest.main()
