"""Unit tests for scripts/measure-weak-host.py and scripts/weak_host_parts.py helpers (no Docker needed)."""
import importlib.util
from pathlib import Path
import tempfile
import unittest

SCRIPT = Path(__file__).resolve().parent / "measure-weak-host.py"
SPEC = importlib.util.spec_from_file_location("measure_weak_host", SCRIPT)
MOD = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MOD)


class MeasureWeakHostTests(unittest.TestCase):
    def test_cgroup_parsers_and_host_reader(self):
        self.assertEqual(MOD.parse_cgroup_int("1073741824\n"), 1073741824)
        self.assertIsNone(MOD.parse_cgroup_int("max"))
        self.assertIsNone(MOD.parse_cgroup_int(""))
        events = MOD.parse_key_values("low 0\nhigh 3\nmax 1\noom 1\noom_kill 2\n")
        self.assertEqual(events["oom_kill"], 2)
        self.assertEqual(events["high"], 3)
        cpu = MOD.parse_key_values("usage_usec 1234567\nuser_usec 900000\nsystem_usec 334567\n")
        self.assertEqual(cpu["usage_usec"], 1234567)

        with tempfile.TemporaryDirectory() as td:
            cg = Path(td)
            (cg / "memory.current").write_text("524288000\n", encoding="utf-8")
            (cg / "memory.peak").write_text("734003200\n", encoding="utf-8")
            (cg / "memory.events").write_text("oom_kill 0\n", encoding="utf-8")
            (cg / "cpu.stat").write_text("usage_usec 987654\n", encoding="utf-8")
            raw = MOD.bench_parts.read_host_cgroup(cg)
            self.assertEqual(MOD.parse_cgroup_int(raw["current"]), 524288000)
            self.assertEqual(MOD.parse_cgroup_int(raw["peak"]), 734003200)
            self.assertEqual(MOD.parse_key_values(raw["cpu"])["usage_usec"], 987654)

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

    def test_markdown_report_covers_all_four_parts_and_alerts(self):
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
            {
                "part": 2, "memory": "2g", "cpus": "1",
                "photos_reread_s": 95.0, "videos_reread_s": 42.0, "all_done_s": 110.5,
                "peak_memory_mb": 1350.0, "oom_kills": 0, "container_oom_killed": False,
                "browse": {"count": 120, "errors": 0, "median_ms": 5.0, "p95_ms": 20.0, "max_ms": 88.0},
            },
            {
                "part": 3, "memory": "2g", "cpus": "1",
                "idle_minutes": 30, "elapsed_s": 1800.0, "cpu_seconds": 62.5, "cpu_pct_one_core": 3.47,
                "memory_start_mb": 420.0, "memory_end_mb": 425.0, "memory_max_mb": 430.0,
                "memory_growth_mb": 5.0, "oom_kills": 0, "quiet": False,
            },
            {
                "part": "4a", "memory": "2g", "cpus": "1",
                "all_done_s": 290.0, "peak_memory_mb": 1280.0, "oom_kills": 0, "container_oom_killed": False,
                "lost": True, "duplicated": False,
                "browse": {"count": 150, "errors": 0, "median_ms": 5.0, "p95_ms": 22.0, "max_ms": 95.0},
            },
            {
                "part": "4b", "memory": "2g", "cpus": "1",
                "all_done_s": 140.0, "peak_memory_mb": 1310.0, "oom_kills": 0, "container_oom_killed": False,
                "lost": False, "duplicated": True,
                "browse": {"count": 90, "errors": 0, "median_ms": 4.0, "p95_ms": 19.0, "max_ms": 75.0},
            },
        ]
        md = MOD.format_markdown(sample, "deadbeef")
        self.assertIn("Part 1 — First import", md)
        self.assertIn("Part 2 — Upgrade second reading", md)
        self.assertIn("Part 3 — Quiet evening", md)
        self.assertIn("Part 4 — Restart in the middle", md)
        self.assertIn("1210.4 MB", md)
        self.assertIn("73.2s for 100 photos", md)
        self.assertIn("## Alerts", md)
        self.assertIn("OOM kill observed", md)
        self.assertIn("Browse responsiveness degraded", md)
        self.assertIn("Album did not become quiet", md)
        self.assertIn("Items lost or failed after mid-run restart", md)
        self.assertIn("Duplicate photos or videos created after mid-run restart", md)

    def test_upgrade_prep_and_integrity_scripts_on_sqlite(self):
        import json, sqlite3, subprocess, sys
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            db_path = root / "album.sqlite3"
            score_path = root / "album.sqlite3.screening.sqlite3"
            with sqlite3.connect(db_path) as con:
                con.executescript("""
                    CREATE TABLE upload_files(id TEXT PRIMARY KEY, batch TEXT, sha TEXT, name TEXT, orig TEXT, status TEXT, payload TEXT);
                    CREATE TABLE upload_events(id TEXT PRIMARY KEY, payload TEXT);
                    CREATE TABLE video_files(id TEXT PRIMARY KEY, sha256 TEXT, status TEXT, details TEXT);
                    CREATE TABLE video_read(video TEXT PRIMARY KEY, faces INTEGER, version INTEGER);
                    CREATE TABLE training_round(id INTEGER PRIMARY KEY);
                    CREATE TABLE training_question(id INTEGER PRIMARY KEY);
                    CREATE TABLE training_receipt(admin TEXT, retry TEXT);
                """)
                con.execute("INSERT INTO upload_files VALUES('f1','b','s1','a.jpg','o1','similar','{\"privacy\":\"clear\"}')")
                con.execute("INSERT INTO upload_files VALUES('f2','b','s2','b.jpg','o2','similar','{\"privacy\":\"clear\"}')")
                con.execute("INSERT INTO upload_events VALUES('e1','{\"photos\":[{\"id\":\"upload-f1\"},{\"id\":\"upload-f2\"}]}')")
                con.execute("INSERT INTO video_files VALUES('v1','vs1','document','{}')")
                con.execute("INSERT INTO video_read VALUES('v1',1,2)")
            with sqlite3.connect(score_path) as scon:
                scon.execute("CREATE TABLE photo_score(photo TEXT, module TEXT, model TEXT, stamp TEXT, scores TEXT, PRIMARY KEY(photo,module))")
                scon.execute("INSERT INTO photo_score VALUES('upload-f1','documents','m','st','{\"paper\":0.5,\"id_card\":0.1}')")
                scon.execute("INSERT INTO photo_score VALUES('upload-f2','nudity','m','st','{\"context\":0.5,\"outdoor\":0.1,\"scene_v3\":0.2}')")

            prep_code = MOD.bench_parts.UPGRADE_PREP_SCRIPT.replace("/data/album", str(root))
            res = subprocess.run([sys.executable, "-c", prep_code, json.dumps(["f1", "f2"])], check=True, capture_output=True, text=True)
            out = json.loads(res.stdout)
            self.assertEqual(out, {"doc_waiting": 1, "priv_waiting": 1, "stripped_scores": 2})

            with sqlite3.connect(db_path) as con:
                self.assertEqual(con.execute("SELECT version FROM video_read WHERE video='v1'").fetchone()[0], 0)
                self.assertEqual(dict(con.execute("SELECT id, status FROM upload_files")), {"f1": "document", "f2": "similar"})
            with sqlite3.connect(score_path) as scon:
                d1 = json.loads(scon.execute("SELECT scores FROM photo_score WHERE photo='upload-f1'").fetchone()[0])
                d2 = json.loads(scon.execute("SELECT scores FROM photo_score WHERE photo='upload-f2'").fetchone()[0])
                self.assertNotIn("id_card", d1)
                self.assertNotIn("outdoor", d2)
                self.assertNotIn("scene_v3", d2)

            probe_code = MOD.bench_parts.INTEGRITY_PROBE.replace("/data/album", str(root))
            pres = subprocess.run([sys.executable, "-c", probe_code], check=True, capture_output=True, text=True)
            info = json.loads(pres.stdout)
            self.assertEqual(info["upload_total"], 2)
            self.assertEqual(info["duplicate_upload_files"], 0)
            self.assertEqual(info["duplicate_album_photos"], 0)
            self.assertEqual(info["duplicate_videos"], 0)
            self.assertEqual(info["video_read_v2"], 0)

    def test_workflow_is_manual_dispatch_only_and_read_only(self):
        root = Path(__file__).resolve().parents[1]
        self.assertFalse((root / ".github/weak-host-run.txt").exists())
        raw = (root / ".github/workflows/weak-host.yml").read_text(encoding="utf-8")
        wf = "\n".join(line for line in raw.splitlines() if not line.lstrip().startswith("#"))
        on_section = wf.split("permissions:", 1)[0]
        self.assertIn("workflow_dispatch:", on_section)
        for forbidden in ("push:", "pull_request:", "schedule:", "release:"):
            self.assertNotIn(forbidden, on_section)
        self.assertIn("contents: read", wf)
        self.assertNotIn(": write", wf)
        self.assertIn("runs-on: ubuntu-latest", wf)


if __name__ == "__main__":
    unittest.main()
