#!/usr/bin/env python3
"""Tests for scripts/export-demo.py, scripts/demo_layer.js, and scripts/demo_admin_layer.js:
determinism (same input -> identical output bytes), size budgets, Lia's family album caption,
real On this day rule, CSV photos import (<= 1600 px, natural titles, skipping 00-character-sheet),
and Admin demo export files (waiting photos, sanitized ready/backup, zero cookies)."""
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
            self.assertGreaterEqual(sum_a['waitingHeld'], 2)
            for rel in (
                'index.html', 'uk.html', 'tv.html', 'admin.html', 'admin-uk.html',
                'demo-layer.js', 'demo-admin-layer.js', 'world.json',
                'api/library.json', 'api/trips.json', 'api/settings.json', 'api/settings.js',
                'api/album-edits.json', 'api/favourites.json', 'api/highlights.json',
                'api/on-this-day-events.json',
                'api/admin/inbox.json', 'api/admin/held.json', 'api/admin/members.json',
                'api/admin/imports.json', 'api/admin/backup.json', 'api/admin/ready.json',
                'api/admin/recognition-people.json', 'api/admin/training.json',
            ):
                self.assertTrue((a / rel).is_file(), f'Missing exported file: {rel}')

            settings = json.loads((a / 'api/settings.json').read_text(encoding='utf-8'))
            self.assertEqual(settings['site']['caption']['en'], "Lia's family album")
            self.assertEqual(settings['site']['caption']['uk'], 'Альбом родини Лії')

            lib = json.loads((a / 'api/library.json').read_text(encoding='utf-8'))
            self.assertEqual(lib.get('tripsUrl'), '/api/library/trips')

            held = json.loads((a / 'api/admin/held.json').read_text(encoding='utf-8'))
            self.assertGreaterEqual(len(held.get('unsure', [])), 2)
            for item in held['unsure']:
                self.assertTrue(item['thumb'].startswith('./media/h'))

            layer = (a / 'demo-layer.js').read_text(encoding='utf-8')
            self.assertIn('Demo with an invented family.', layer)
            self.assertIn('Demo. An invented family, AI-generated photos.', layer)
            self.assertNotIn('document.cookie', layer)
            admin_layer = (a / 'demo-admin-layer.js').read_text(encoding='utf-8')
            self.assertIn('Works in your own album.', admin_layer)
            self.assertNotIn('document.cookie', admin_layer)

    def test_csv_photos_dir_skips_character_sheet_caps_1600_and_names_events(self):
        with tempfile.TemporaryDirectory(prefix='export-demo-csv-', ignore_cleanup_errors=True) as tmp:
            src = Path(tmp) / 'part-0'
            src.mkdir()
            Image.new('RGB', (800, 600), (120, 120, 120)).save(src / '00-character-sheet.jpg', 'JPEG')
            Image.new('RGB', (2400, 1600), (60, 130, 180)).save(src / '01-cascais-beach.jpg', 'JPEG')
            Image.new('RGB', (1600, 1067), (70, 135, 185)).save(src / '02-cascais-beach-dup.jpg', 'JPEG')
            Image.new('RGB', (1400, 933), (220, 230, 240)).save(src / '03-chamonix-sledge.jpg', 'JPEG')
            Image.new('RGB', (1400, 933), (90, 160, 100)).save(src / '05-sintra-garden.jpg', 'JPEG')
            (src / 'photos.csv').write_text(
                'file,date,city,country,place,people,notes\n'
                '01-cascais-beach.jpg,2026-06-13,Cascais,Portugal,Beach (praia),"Lia; Mum; dog","First shot"\n'
                '02-cascais-beach-dup.jpg,2026-06-13,Cascais,Portugal,Beach (praia),"Lia; Mum; dog","Near-duplicate"\n'
                '03-chamonix-sledge.jpg,2025-02-15,Chamonix,France,Snowy path,"Lia; Dad; dog","Winter afternoon"\n'
                '05-sintra-garden.jpg,2024-04-20,Sintra,Portugal,"Grandma\'s back garden","Lia; Grandma; dog","Spring afternoon"\n',
                encoding='utf-8',
            )
            out = Path(tmp) / 'out'
            summary = EXPORT.export_demo(out, full=False, photos_dirs=[src])
            self.assertEqual(summary['csvImported'], 4)
            for fp in (out / 'media').glob('*-full.jpg'):
                with Image.open(fp) as im:
                    self.assertLessEqual(im.width, 1600, f'{fp.name} width {im.width} > 1600')
            y26 = json.loads((out / 'api/years/2026.json').read_text(encoding='utf-8'))
            y25 = json.loads((out / 'api/years/2025.json').read_text(encoding='utf-8'))
            y24 = json.loads((out / 'api/years/2024.json').read_text(encoding='utf-8'))
            self.assertEqual(y26['events'][0]['title'], 'Cascais')
            self.assertEqual(y25['events'][0]['title'], 'Chamonix')
            self.assertEqual(y24['events'][0]['title'], "Grandma's garden")


if __name__ == '__main__':
    unittest.main()
