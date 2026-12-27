"""Tests for scripts/count-documents.py: folder mode, album-copy mode, and strict privacy of output."""
import importlib.util
import io
import json
from pathlib import Path
import tempfile
import unittest
from contextlib import redirect_stdout

from PIL import Image, PngImagePlugin

SCRIPT = Path(__file__).resolve().parent / "count-documents.py"


def load_module():
    spec = importlib.util.spec_from_file_location("count_documents", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class CountDocumentsTests(unittest.TestCase):
    def test_folder_counts_and_prints_no_paths_or_names(self):
        mod = load_module()
        with tempfile.TemporaryDirectory(prefix="SecretFamilyFolder_") as td:
            root = Path(td)
            # Clear ordinary photo
            Image.new("RGB", (600, 450), (120, 160, 140)).save(root / "UniquePrivateChildName.jpg", "JPEG")
            # Screenshot with PNG Description marker
            png = PngImagePlugin.PngInfo()
            png.add_text("Description", "Screenshot")
            Image.new("RGB", (400, 860), (20, 20, 30)).save(root / "PrivateBankScreen.png", "PNG", pnginfo=png)
            # Unreadable file
            (root / "CorruptSecretFile.jpg").write_bytes(b"not a real jpeg")

            summary = mod.measure(
                root,
                use_vision=True,
                use_ocr=False,
                workers=1,
                vision_fn=lambda _: {"paper": 0.05, "screen": 0.02},
            )
            self.assertEqual(summary["source"], "folder")
            self.assertEqual(summary["checked"], 2)
            self.assertEqual(summary["unreadable"], 1)
            self.assertEqual(summary["verdicts"]["screenshot"], 1)
            self.assertEqual(summary["verdicts"]["clear"], 1)
            self.assertEqual(summary["reasons"]["screenshot:marker"], 1)

            text = mod.format_report(summary)
            raw_json = json.dumps(summary)
            for forbidden in ("SecretFamilyFolder_", "UniquePrivateChildName", "PrivateBankScreen", "CorruptSecretFile", td):
                self.assertNotIn(forbidden, text)
                self.assertNotIn(forbidden, raw_json)

    def test_album_copy_mode_uses_full_images_and_original_markers(self):
        mod = load_module()
        with tempfile.TemporaryDirectory() as td:
            album = Path(td)
            (album / "album.sqlite3").write_bytes(b"")
            imgs = album / "uploads" / "images"
            origs = album / "uploads" / "originals"
            imgs.mkdir(parents=True)
            origs.mkdir(parents=True)

            Image.new("RGB", (600, 450), (80, 100, 120)).save(imgs / "abc-full.jpg", "JPEG")
            Image.new("RGB", (600, 450), (240, 240, 240)).save(imgs / "def-full.jpg", "JPEG")
            png = PngImagePlugin.PngInfo()
            png.add_text("Description", "Screenshot")
            Image.new("RGB", (400, 860), (15, 15, 15)).save(origs / "abc.png", "PNG", pnginfo=png)

            scores = iter([{"paper": 0.05, "screen": 0.05}, {"paper": 0.90, "screen": 0.01}])
            summary = mod.measure(album, use_vision=True, use_ocr=False, workers=1, vision_fn=lambda _: next(scores))
            self.assertEqual(summary["source"], "album_copy")
            self.assertEqual(summary["checked"], 2)
            self.assertEqual(summary["verdicts"]["screenshot"], 1)
            self.assertEqual(summary["verdicts"]["document"], 1)
            self.assertEqual(summary["reasons"]["screenshot:marker"], 1)
            self.assertEqual(summary["reasons"]["document:paper"], 1)

    def test_cli_json_and_text_output(self):
        mod = load_module()
        with tempfile.TemporaryDirectory() as td:
            Image.new("RGB", (500, 400), (100, 100, 100)).save(Path(td) / "sample.jpg", "JPEG")
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = mod.main([td, "--no-vision", "--no-ocr", "--json"])
            self.assertEqual(rc, 0)
            data = json.loads(buf.getvalue())
            self.assertEqual(data["checked"], 1)
            self.assertEqual(data["verdicts"]["clear"], 1)


if __name__ == "__main__":
    unittest.main()
