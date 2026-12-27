"""Unit tests for scripts/rehearse-update.py and .github/workflows/rehearse-update.yml."""
import importlib.util
import re
import tempfile
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("rehearse_update", ROOT / "scripts/rehearse-update.py")
MOD = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MOD)


class RehearseUpdateTests(unittest.TestCase):
    def test_the_file_loads_without_the_modules_of_linux(self):
        code = ("import runpy, sys\n"
                "sys.modules.update(dict.fromkeys(('pwd', 'grp', 'fcntl', 'resource')))\n"
                f"assert callable(runpy.run_path({str(ROOT / 'scripts/rehearse-update.py')!r})['seed'])")
        subprocess.run([sys.executable, "-B", "-c", code], check=True)

    def test_hash_tree_and_dir_bytes(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "a.txt").write_bytes(b"hello")
            sub = root / "sub"
            sub.mkdir()
            (sub / "b.txt").write_bytes(b"world!")
            self.assertEqual(MOD.dir_bytes(root), 11)
            self.assertEqual(MOD.dir_bytes(root / "missing"), 0)
            hashes = MOD.hash_tree(root)
            self.assertEqual(sorted(hashes.keys()), ["a.txt", "sub/b.txt"])

    def test_rehearse_reader_tables_builds_new_clip_tables_on_update(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            old_code = root / "old_album"
            old_code.mkdir()
            (old_code / "privacy_worker.py").write_bytes(b"# older privacy_worker without bare tables\n")
            tables = MOD.rehearse_reader_tables(root, old_code, ROOT / "album")
            self.assertEqual(
                tables,
                ["bare.f32", "bare_small.f32", "id_card.f32", "outdoor.f32", "pets.f32", "private_scene.f32", "prompts.f32"],
            )

    def test_workflow_is_manual_only_and_read_only(self):
        raw = (ROOT / ".github/workflows/rehearse-update.yml").read_text(encoding="utf-8")
        wf = "\n".join(line for line in raw.splitlines() if not line.lstrip().startswith("#"))
        on_section = wf.split("permissions:", 1)[0]
        self.assertIn("workflow_dispatch:", on_section)
        for forbidden in ("push:", "pull_request:", "schedule:", "release:"):
            self.assertNotIn(forbidden, on_section)
        self.assertIn("contents: read", wf)
        self.assertNotIn(": write", wf)
        self.assertRegex(wf, r"timeout-minutes:\s*(?:[1-9]|10)\b")


if __name__ == "__main__":
    unittest.main()
