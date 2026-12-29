"""Offline unit tests for scripts/measure-private-scenes.py (no model downloads required)."""
import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import unittest

import numpy as np

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "album"))
import privacy_worker as pw  # noqa: E402


def _load_script():
    path = REPO / "scripts" / "measure-private-scenes.py"
    spec = importlib.util.spec_from_file_location("measure_private_scenes", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class MeasurePrivateScenesTests(unittest.TestCase):
    def setUp(self):
        self.mod = _load_script()

    def test_variants_are_well_formed_and_disjoint(self):
        self.assertGreaterEqual(len(self.mod.VARIANTS), 5)
        for name, (pos, neg) in self.mod.VARIANTS.items():
            self.assertTrue(pos, name)
            self.assertTrue(neg, name)
            self.assertEqual(len(pos), len(set(pos)), f"duplicate positive in {name}")
            self.assertEqual(len(neg), len(set(neg)), f"duplicate negative in {name}")
            self.assertFalse(set(pos) & set(neg), f"overlap between private and ordinary in {name}")

    def test_f32_table_round_trip_with_privacy_worker_verifier(self):
        rng = np.random.default_rng(7)
        with tempfile.TemporaryDirectory() as td:
            tdir = Path(td)
            for name in self.mod.VARIANTS:
                labels, pos_count = self.mod.variant_labels(name)
                raw = rng.normal(size=(len(labels), pw.PROMPT_EMBEDDING_DIM)).astype(np.float32)
                raw /= np.linalg.norm(raw, axis=1, keepdims=True)
                dest = tdir / self.mod.table_filename(name)
                pw.write_table(dest, raw, labels)
                # Must pass the pinned ODCLIP01 header, size, and unit-norm verification.
                loaded = self.mod.load_variant_tables(clip_dir=tdir, tables_dir=tdir, names=[name])
                table, count = loaded[name]
                self.assertEqual(count, pos_count)
                self.assertEqual(table.shape, (len(labels), pw.PROMPT_EMBEDDING_DIM))
                self.assertTrue(np.allclose(table, raw, atol=1e-6))

    def test_softmax_and_privacy_safe_report_contain_no_filenames(self):
        # 4 synthetic photos: 2 clearly ordinary, 1 false-positive on baseline only, 1 true positive on both.
        context = np.array([0.05, 0.10, 0.65, 0.85], dtype=np.float32)
        exposed = np.array([False, False, False, False], dtype=bool)
        n_ctx = len(pw.SENSITIVE) + len(pw.BACKGROUND)
        ctx_probs = np.full((4, n_ctx), 1.0 / n_ctx, dtype=np.float32)
        ctx_cos = np.full((4, n_ctx), 0.20, dtype=np.float32)
        v_scores = {
            name: np.array([0.02, 0.03, 0.12, 0.88], dtype=np.float32)
            for name in self.mod.VARIANTS
        }
        report = self.mod.summarize_scores(context, exposed, ctx_probs, ctx_cos, v_scores)
        report.update(source_kind="folder", files_found=4, skipped=0, regions_checked=True)
        self.assertEqual(report["baseline"]["context_ge_0_40_all"], 2)
        self.assertEqual(report["variants"]["v1_broad_sensitive"]["thresholds"]["0.40"]["paired_all"], 1)
        rendered = self.mod.format_report(report)
        self.assertIn("Baseline context >= 0.40", rendered)
        self.assertNotIn("secret_family_name", rendered)
        # JSON round-trip must succeed cleanly.
        parsed = json.loads(json.dumps(report))
        self.assertEqual(parsed["scored"], 4)

    def test_collect_images_supports_folder_and_album_copy(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "beach").mkdir()
            (root / "beach" / "a.jpg").write_bytes(b"x")
            kind, files = self.mod.collect_images(root)
            self.assertEqual(kind, "folder")
            self.assertEqual(len(files), 1)

            album = Path(td) / "album_copy"
            (album / "media").mkdir(parents=True)
            (album / "uploads" / "images").mkdir(parents=True)
            (album / "media" / "p1-full.jpg").write_bytes(b"x")
            (album / "media" / "p1-thumb.jpg").write_bytes(b"x")
            (album / "uploads" / "images" / "u1-full.jpg").write_bytes(b"x")
            (album / "uploads" / "images" / "u1-card.jpg").write_bytes(b"x")
            kind2, files2 = self.mod.collect_images(album)
            self.assertEqual(kind2, "album")
            self.assertEqual(sorted(p.name for p in files2), ["p1-full.jpg", "u1-full.jpg"])


if __name__ == "__main__":
    unittest.main()
