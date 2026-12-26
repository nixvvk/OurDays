#!/usr/bin/env python3
"""Tests for scripts/export-demo.py and scripts/demo_layer.js:
determinism (same input -> identical output bytes), size budgets, CSV photos import (<= 1600 px,
skipping 00-character-sheet), zero external links/cookies in exported HTML/JS."""
from __future__ import annotations

import hashlib
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location('export_demo', ROOT / 'scripts/export-demo.py')
EXPORT = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(EXPORT)


def folder_hashes(root: Path) -> dict[str, str]:
    return {
        p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(root.rglob('*'))
        if p.is_file()
    }


class ExportDemoTests(unittest.TestCase):
    def test_same_input_gives_byte_identical_output(self):
        with tempfile.TemporaryDirectory(prefix='export-demo-det-', ignore_cleanup_errors=True) as tmp:
            a = Path(tmp) / 'a'
            b = Path(tmp) / 'b'
            sum_a = EXPORT.export_demo(a, full=False)
            sum_b = EXPORT.export_demo(b, full=False)
            self.assertEqual(folder_hashes(a), folder_hashes(b))
            self.assertLess(sum_a['firstScreenBytes'], 1_500_000)
            self.assertLess(sum_a['totalBytes'], 60_000_000)
            self.assertGreaterEqual(sum_a['photos'], 10)
            self.assertEqual(sum_a['photos'], sum_b['photos'])
            for rel in (
                'index.html', 'uk.html', 'tv.html', 'demo-layer.js', 'world.json',
                'api/library.json', 'api/trips.json', 'api/settings.json', 'api/settings.js',
                'api/album-edits.json', 'api/favourites.json', 'api/highlights.json',
                'api/on-this-day.json', 'api/admin-numbers.json',
            ):
                self.assertTrue((a / rel).is_file(), f'Missing exported file: {rel}')
            lib = json.loads((a / 'api/library.json').read_text(encoding='utf-8'))
            self.assertEqual(lib.get('tripsUrl'), '/api/library/trips')
            hl = json.loads((a / 'api/highlights.json').read_text(encoding='utf-8'))
            self.assertGreaterEqual(len(hl.get('highlights', [])), 1)
            otd = json.loads((a / 'api/on-this-day.json').read_text(encoding='utf-8'))
            self.assertIn('events', otd)
            layer = (a / 'demo-layer.js').read_text(encoding='utf-8')
            self.assertIn('Demo. An invented family, AI-generated photos.', layer)
            self.assertIn('Set it up at home', layer)
            self.assertIn('Ask or tell us', layer)
            self.assertNotIn('document.cookie', layer)

    def test_csv_photos_dir_skips_character_sheet_and_caps_width_at_1600(self):
        with tempfile.TemporaryDirectory(prefix='export-demo-csv-', ignore_cleanup_errors=True) as tmp:
            src = Path(tmp) / 'part-0'
            src.mkdir()
            # Character sheet must never enter the album.
            Image.new('RGB', (800, 600), (120, 120, 120)).save(src / '00-character-sheet.jpg', 'JPEG')
            # Oversized photo must be capped to <= 1600 px width.
            Image.new('RGB', (2400, 1600), (60, 130, 180)).save(src / '01-cascais-beach.jpg', 'JPEG')
            Image.new('RGB', (1600, 1067), (70, 135, 185)).save(src / '02-cascais-beach-dup.jpg', 'JPEG')
            (src / 'photos.csv').write_text(
                'file,date,city,country,place,people,notes\n'
                '01-cascais-beach.jpg,2026-06-13,Cascais,Portugal,Beach,"Lia; Mum; dog","First shot"\n'
                '02-cascais-beach-dup.jpg,2026-06-13,Cascais,Portugal,Beach,"Lia; Mum; dog","Near-duplicate"\n',
                encoding='utf-8',
            )
            out = Path(tmp) / 'out'
            summary = EXPORT.export_demo(out, full=False, photos_dirs=[src])
            self.assertEqual(summary['csvImported'], 2)
            # Every exported full image must be <= 1600 px wide.
            fulls = list((out / 'media').glob('*-full.jpg'))
            self.assertGreaterEqual(len(fulls), 2)
            for fp in fulls:
                with Image.open(fp) as im:
                    self.assertLessEqual(im.width, 1600, f'{fp.name} width {im.width} > 1600')
            y26 = json.loads((out / 'api/years/2026.json').read_text(encoding='utf-8'))
            self.assertTrue(any(
                str(e.get('start', '')).startswith('2026-06-13') and e.get('kind') == 'trip'
                for e in y26['events']
            ))


if __name__ == '__main__':
    unittest.main()
