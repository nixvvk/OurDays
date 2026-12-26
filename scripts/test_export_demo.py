#!/usr/bin/env python3
"""Tests for scripts/export-demo.py, scripts/demo_recognition.py, scripts/demo_layer.js, and scripts/demo_admin_layer.js:
determinism (same input -> identical output bytes), size budgets, character-sheet-only family names
(zero legacy Anna/Ben/Mia/Leo/Zoe/Smith/Rex/Grandpa leaks), Sort imports waiting/ folder + known senders +
suggested names, invented Recognition/Training snapshots, CSV photos import (<= 1600 px, natural titles,
skipping 00-character-sheet), and zero cookies."""
from __future__ import annotations

import hashlib
import importlib.util
import json
from pathlib import Path
import re
import tempfile
import unittest

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location('export_demo', ROOT / 'scripts/export-demo.py')
EXPORT = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(EXPORT)

# Names from the legacy example family (family.example.json) or outside Lia's character sheet.
FORBIDDEN_NAMES_RE = re.compile(
    r'(?<![A-Za-zА-Яа-яІіЇїЄєҐґ])('
    r'Smith|Anna|Ben|Mia|Leo|Zoe|Hanna|Mimi|Rex|Grandpa|'
    r'Сміт|Анна|Ганна|Бен|Бенджамін|Мія|Лео|Зої|Рекс|Дідусь'
    r')(?![A-Za-zА-Яа-яІіЇїЄєҐґ])',
    re.IGNORECASE,
)


def folder_hashes(root: Path) -> dict[str, str]:
    return {
        p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(root.rglob('*'))
        if p.is_file()
    }


def assert_only_character_sheet_names(tc: unittest.TestCase, out_dir: Path) -> None:
    """Fail if any name outside Lia's character sheet appears in any exported API data or HTML page."""
    targets = list((out_dir / 'api').rglob('*.json')) + [out_dir / 'api/settings.js']
    targets += [out_dir / name for name in ('index.html', 'uk.html', 'tv.html', 'admin.html', 'admin-uk.html')]
    for fp in targets:
        if not fp.is_file():
            continue
        text = fp.read_text(encoding='utf-8')
        hit = FORBIDDEN_NAMES_RE.search(text)
        if hit:
            tc.fail(f'Forbidden out-of-sheet name {hit.group(0)!r} found in {fp.relative_to(out_dir)}')


class ExportDemoTests(unittest.TestCase):
    def test_same_input_gives_byte_identical_output_and_clean_character_sheet(self):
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
            self.assertGreaterEqual(sum_a['waitingPeople'], 2)
            for rel in (
                'index.html', 'uk.html', 'tv.html', 'admin.html', 'admin-uk.html',
                'demo-layer.js', 'demo-admin-layer.js', 'world.json',
                'api/library.json', 'api/trips.json', 'api/settings.json', 'api/settings.js',
                'api/album-edits.json', 'api/favourites.json', 'api/highlights.json',
                'api/on-this-day-events.json',
                'api/admin/inbox.json', 'api/admin/held.json', 'api/admin/members.json',
                'api/admin/imports.json', 'api/admin/backup.json', 'api/admin/ready.json',
                'api/admin/people.json', 'api/admin/recognition-people.json',
                'api/admin/recognition-pets.json', 'api/admin/recognition-data.json',
                'api/admin/auto-name.json', 'api/admin/own-adds.json',
                'api/admin/training.json', 'api/admin/music.json', 'api/admin/activity.json',
            ):
                self.assertTrue((a / rel).is_file(), f'Missing exported file: {rel}')

            assert_only_character_sheet_names(self, a)

            settings = json.loads((a / 'api/settings.json').read_text(encoding='utf-8'))
            example_cfg = json.loads((ROOT / 'album/config/family.example.json').read_text(encoding='utf-8'))
            expected_festive = bool(example_cfg['site'].get('festive'))
            expected_design = example_cfg['site'].get('design') or ('christmas' if expected_festive else 'light')
            self.assertEqual(settings['site']['festive'], expected_festive)
            self.assertEqual(settings['site']['design'], expected_design)
            self.assertEqual(settings['site']['caption']['en'], "Lia's family album")
            self.assertEqual(settings['site']['caption']['uk'], 'Альбом родини Лії')
            self.assertEqual([m['id'] for m in settings['members']], ['lia', 'mum', 'dad', 'grandma', 'dog'])

            held = json.loads((a / 'api/admin/held.json').read_text(encoding='utf-8'))
            self.assertGreaterEqual(len(held.get('unsure', [])), 2)
            for item in held['unsure']:
                self.assertTrue(item['thumb'].startswith('./media/h'))
                self.assertIsInstance(item.get('sender'), dict)
                self.assertTrue(item['sender'].get('id'))
            self.assertTrue(held['unsure'][0].get('names', {}).get('sure'), 'Expected pre-filled suggested names on first waiting card')
            self.assertTrue(held['unsure'][-1].get('awaitPeople'), 'Expected last waiting card to prompt for a person')

            rec_people = json.loads((a / 'api/admin/recognition-people.json').read_text(encoding='utf-8'))
            self.assertEqual(rec_people['scan']['state'], 'done')
            self.assertTrue(rec_people['scan']['finished'])
            self.assertTrue(any(m.get('found', 0) > 0 for m in rec_people['members']))
            self.assertTrue(any(m.get('waiting', 0) > 0 for m in rec_people['members']))
            for m in rec_people['members']:
                audit = m.get('audit') or {}
                self.assertGreaterEqual(audit.get('remaining', 0), audit.get('required', 100), f'{m["id"]} still needs examples')

            rec_data = json.loads((a / 'api/admin/recognition-data.json').read_text(encoding='utf-8'))
            self.assertTrue(rec_data.get('faceMedia'))
            for fid, finfo in rec_data['faceMedia'].items():
                self.assertTrue(finfo['crop'].startswith('./media/face-'), f'Expected cut-out face crop for {fid}')
                crop_path = a / finfo['crop'][2:]
                self.assertTrue(crop_path.is_file(), f'Missing face crop file {crop_path}')
                with Image.open(crop_path) as cim:
                    self.assertEqual(cim.size, (256, 256))

            people_q = json.loads((a / 'api/admin/people.json').read_text(encoding='utf-8'))
            self.assertTrue(people_q['available'])
            self.assertGreaterEqual(people_q['total'], 2)

            training = json.loads((a / 'api/admin/training.json').read_text(encoding='utf-8'))
            self.assertGreaterEqual(len(training.get('modules', [])), 5)
            self.assertTrue(all(m.get('answers', 0) > 0 for m in training['modules']))

            layer = (a / 'demo-layer.js').read_text(encoding='utf-8')
            self.assertIn('See the admin page', layer)
            self.assertIn('Back to the album', layer)
            self.assertNotIn('document.cookie', layer)
            admin_layer = (a / 'demo-admin-layer.js').read_text(encoding='utf-8')
            self.assertIn('Works in your own album.', admin_layer)
            self.assertNotIn('document.cookie', admin_layer)

    def test_csv_photos_dir_and_waiting_folder_and_character_sheet_names(self):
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
            # Sibling waiting/ folder with its own photos.csv.
            wait_dir = Path(tmp) / 'waiting'
            wait_dir.mkdir()
            Image.new('RGB', (1200, 800), (190, 150, 110)).save(wait_dir / 'w1-cafe.jpg', 'JPEG')
            Image.new('RGB', (1200, 800), (110, 165, 195)).save(wait_dir / 'w2-park.jpg', 'JPEG')
            (wait_dir / 'photos.csv').write_text(
                'file,date,city,country,place,people,notes\n'
                'w1-cafe.jpg,2026-09-10,Porto,Portugal,Cafe,"Lia; Mum","Waiting 1"\n'
                'w2-park.jpg,2026-09-11,Porto,Portugal,Park,"Lia; Dad","Waiting 2"\n',
                encoding='utf-8',
            )

            out = Path(tmp) / 'out'
            summary = EXPORT.export_demo(out, full=False, photos_dirs=[src])
            self.assertEqual(summary['csvImported'], 4)
            self.assertEqual(summary['waitingHeld'], 2)
            assert_only_character_sheet_names(self, out)
            for fp in (out / 'media').glob('*-full.jpg'):
                with Image.open(fp) as im:
                    self.assertLessEqual(im.width, 1600, f'{fp.name} width {im.width} > 1600')
            y26 = json.loads((out / 'api/years/2026.json').read_text(encoding='utf-8'))
            y25 = json.loads((out / 'api/years/2025.json').read_text(encoding='utf-8'))
            y24 = json.loads((out / 'api/years/2024.json').read_text(encoding='utf-8'))
            self.assertEqual(y26['events'][0]['title'], 'Cascais')
            self.assertEqual(y25['events'][0]['title'], 'Chamonix')
            self.assertEqual(y24['events'][0]['title'], "Grandma's garden")
            held = json.loads((out / 'api/admin/held.json').read_text(encoding='utf-8'))
            self.assertEqual(len(held['unsure']), 2)
            self.assertEqual(held['unsure'][0]['sender']['id'], 'mum')
            self.assertIn('lia', held['unsure'][0]['names']['sure'])
            self.assertTrue(held['unsure'][-1]['awaitPeople'])


if __name__ == '__main__':
    unittest.main()
