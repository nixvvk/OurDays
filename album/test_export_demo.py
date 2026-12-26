#!/usr/bin/env python3
"""Tests for scripts/export-demo.py, scripts/demo_recognition.py, scripts/demo_layer.js, and scripts/demo_admin_layer.js:
determinism (same input -> identical output bytes), size budgets, character-sheet-only family names
(Lia, Mum, Dad, Grandma, Grandpa, Dog; zero legacy Anna/Ben/Mia/Leo/Zoe/Smith/Rex leaks), Sort imports
waiting/ folder + known senders + suggested names + documents count + Add/Undo flow, invented
Recognition/Training snapshots, CSV photos & video import (<= 1600 px, real video replacing drawn clip,
no-people & dog-alone photos, photo_focus points, Lisbon home splitting Trips & Moments, natural titles,
skipping 00-character-sheet), #new-album link, and zero cookies."""
from __future__ import annotations

import hashlib
import importlib.util
import json
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import unittest

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location('export_demo', ROOT / 'scripts/export-demo.py')
EXPORT = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(EXPORT)

# Names from the legacy example family (family.example.json) or outside Lia's character sheet.
FORBIDDEN_NAMES_RE = re.compile(
    r'(?<![A-Za-zА-Яа-яІіЇїЄєҐґ])('
    r'Smith|Anna|Ben|Mia|Leo|Zoe|Hanna|Mimi|Rex|'
    r'Сміт|Анна|Ганна|Бен|Бенджамін|Мія|Лео|Зої|Рекс'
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


def make_distinct_jpeg(path: Path, size: tuple[int, int], seed: int) -> None:
    """Create a small visually distinct JPEG so perceptual duplicate checks treat each test shot as unique."""
    im = Image.new('RGB', size, ((seed * 53) % 200 + 30, (seed * 97) % 200 + 30, (seed * 131) % 200 + 30))
    draw = ImageDraw.Draw(im)
    w, h = size
    for i in range(1, 7):
        x0 = ((seed * 37 * i) % (w - 40))
        y0 = ((seed * 61 * i) % (h - 40))
        col = ((seed * 29 * i) % 230 + 20, (seed * 71 * i) % 230 + 20, (seed * 109 * i) % 230 + 20)
        draw.rectangle([x0, y0, min(w - 1, x0 + w // 5), min(h - 1, y0 + h // 5)], fill=col)
    im.save(path, 'JPEG', quality=85)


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
            self.assertFalse(settings['site']['festive'], 'Exported settings.json must not freeze Christmas forever')
            self.assertEqual(settings['site']['design'], 'light')
            self.assertNotIn('data-festive="christmas"', (a / 'index.html').read_text(encoding='utf-8'))
            self.assertEqual(settings['site']['caption']['en'], "Lia's family album")
            self.assertEqual(settings['site']['caption']['uk'], 'Альбом родини Лії')
            self.assertEqual([m['id'] for m in settings['members']], ['lia', 'mum', 'dad', 'grandma', 'grandpa', 'dog'])

            held = json.loads((a / 'api/admin/held.json').read_text(encoding='utf-8'))
            self.assertIsNone(held.get('last'), 'Initial held.json must not show a stale exported last step')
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
            self.assertIn('https://ourdays.dev/#new-album', layer)
            self.assertIn('https://ourdays.dev/uk.html#new-album', layer)
            self.assertNotIn('#downloads', layer)
            self.assertNotIn('document.cookie', layer)
            admin_layer = (a / 'demo-admin-layer.js').read_text(encoding='utf-8')
            self.assertIn('Works in your own album.', admin_layer)
            self.assertIn('Example numbers for this demo. Your own album measures its own.', admin_layer)
            self.assertIn('Числа тут — приклад для демо. Ваш власний альбом вимірює свої.', admin_layer)
            self.assertNotIn('document.cookie', admin_layer)

    def test_csv_photos_dir_and_waiting_folder_and_character_sheet_names(self):
        with tempfile.TemporaryDirectory(prefix='export-demo-csv-', ignore_cleanup_errors=True) as tmp:
            src = Path(tmp) / 'part-1'
            src.mkdir()
            make_distinct_jpeg(src / '00-character-sheet.jpg', (800, 600), 1)
            make_distinct_jpeg(src / '14-cascais-arrival.jpg', (2400, 1600), 2)
            make_distinct_jpeg(src / '15-cascais-beach.jpg', (1600, 1067), 3)
            make_distinct_jpeg(src / '04-chamonix-sledge.jpg', (1400, 933), 4)
            make_distinct_jpeg(src / '01-sintra-garden-planting.jpg', (1400, 933), 5)
            make_distinct_jpeg(src / '12-christmas-grandpa-dog.jpg', (1152, 864), 6)
            make_distinct_jpeg(src / '13-christmas-table-no-people.jpg', (1152, 864), 7)
            make_distinct_jpeg(src / '24-cascais-dog-alone-vertical.jpg', (864, 1152), 8)
            (src / '25-cascais-dog-clip.mp4').write_bytes(b'\x00\x00\x00\x18ftypmp42' + b'\x00' * 128)
            make_distinct_jpeg(src / '26-birthday-cake-family.jpg', (1152, 864), 9)
            make_distinct_jpeg(src / '30-home-homework-kitchen.jpg', (1152, 864), 10)
            make_distinct_jpeg(src / '32-home-sofa-reading.jpg', (1152, 864), 11)
            (src / 'photos.csv').write_text(
                'file,type,date,city,country,place,people,dimensions,bytes,notes\n'
                '14-cascais-arrival.jpg,photo,2026-06-12,Cascais,Portugal,Promenade,"Lia; Mum; Dad; dog",2400x1600,1000,"Arrival"\n'
                '15-cascais-beach.jpg,photo,2026-06-13,Cascais,Portugal,Beach (praia),"Lia; Mum; dog",1600x1067,1000,"Beach"\n'
                '24-cascais-dog-alone-vertical.jpg,photo,2026-06-13,Cascais,Portugal,Beach (praia),dog,864x1152,1000,"Dog alone"\n'
                '25-cascais-dog-clip.mp4,video,2026-06-13,Cascais,Portugal,Beach (praia),dog,480x640,152,"6 s clip"\n'
                '04-chamonix-sledge.jpg,photo,2026-02-14,Chamonix,France,Snowy path,"Lia; Dad; dog",1400x933,1000,"Winter afternoon"\n'
                '26-birthday-cake-family.jpg,photo,2026-10-17,Lisbon,Portugal,Home dining room,"Lia; Mum; Dad; Grandma; Grandpa; dog",1152x864,1000,"Birthday"\n'
                '30-home-homework-kitchen.jpg,photo,2026-11-09,Lisbon,Portugal,Home kitchen,"Lia; Dad",1152x864,1000,"Homework"\n'
                '32-home-sofa-reading.jpg,photo,2026-11-12,Lisbon,Portugal,Home living room,"Lia; Mum",1152x864,1000,"Reading"\n'
                '12-christmas-grandpa-dog.jpg,photo,2025-12-25,Sintra,Portugal,"Grandma\'s living room","Grandpa; dog",1152x864,1000,"Grandpa"\n'
                '13-christmas-table-no-people.jpg,photo,2025-12-25,Sintra,Portugal,"Grandma\'s dining room",,1152x864,1000,"No people"\n'
                '01-sintra-garden-planting.jpg,photo,2024-04-20,Sintra,Portugal,"Grandma\'s back garden","Lia; Grandma; dog",1400x933,1000,"Spring afternoon"\n',
                encoding='utf-8',
            )
            # Sibling waiting/ folder with people photos plus two documents/screenshots.
            wait_dir = Path(tmp) / 'waiting'
            wait_dir.mkdir()
            for idx, name in enumerate(('w01-cafe.jpg', 'w02-park.jpg', 'w03-cafe-receipt.jpg', 'w04-chat-screenshot.jpg'), 21):
                make_distinct_jpeg(wait_dir / name, (1200, 800), idx)
            (wait_dir / 'photos.csv').write_text(
                'file,type,date,sender,people,suggested,notes\n'
                'w01-cafe.jpg,photo,2026-09-10,Mum,"Lia; Mum","Lia; Mum","Waiting 1"\n'
                'w02-park.jpg,photo,2026-09-11,Dad,"Lia; Dad","?","Waiting 2"\n'
                'w03-cafe-receipt.jpg,receipt,2026-09-12,Mum,,,"Coffee receipt"\n'
                'w04-chat-screenshot.jpg,screenshot,2026-09-12,Dad,,,"Phone screenshot"\n',
                encoding='utf-8',
            )

            out = Path(tmp) / 'out'
            summary = EXPORT.export_demo(out, full=False, photos_dirs=[src])
            self.assertEqual(summary['csvImported'], 10)
            self.assertTrue(summary['videoSeeded'])
            self.assertEqual(summary['waitingHeld'], 4)
            assert_only_character_sheet_names(self, out)
            for fp in (out / 'media').glob('*-full.jpg'):
                with Image.open(fp) as im:
                    self.assertLessEqual(im.width, 1600, f'{fp.name} width {im.width} > 1600')

            lib = json.loads((out / 'api/library.json').read_text(encoding='utf-8'))
            self.assertEqual(lib['totalEvents'], 6)
            self.assertEqual(lib['totalTrips'], 2, 'Expected Chamonix and Cascais to be Trips')
            trips_json = json.loads((out / 'api/trips.json').read_text(encoding='utf-8'))
            self.assertEqual(sorted(e['title'] for e in trips_json['events']), ['Cascais', 'Chamonix'])

            y26 = json.loads((out / 'api/years/2026.json').read_text(encoding='utf-8'))
            y25 = json.loads((out / 'api/years/2025.json').read_text(encoding='utf-8'))
            y24 = json.loads((out / 'api/years/2024.json').read_text(encoding='utf-8'))
            self.assertEqual(
                sorted(e['title'] for e in y26['events']),
                ['Cascais', 'Chamonix', "Lia's birthday", 'Lisbon · 9–15 November'],
            )
            bday = next(e for e in y26['events'] if e['title'] == "Lia's birthday")
            self.assertEqual(bday.get('titleUk'), 'День народження Лії')
            self.assertEqual(bday.get('kind'), 'day')
            self.assertTrue(bday['photos'][0].get('focus'))
            home_week = next(e for e in y26['events'] if e['title'] == 'Lisbon · 9–15 November')
            self.assertEqual(home_week.get('titleUk'), 'Лісабон · 9–15 листопада')
            self.assertEqual(home_week.get('kind'), 'day')
            self.assertEqual(len(home_week['photos']), 2)
            self.assertTrue(all(p.get('focus') for p in home_week['photos']))
            members_admin = json.loads((out / 'api/admin/members.json').read_text(encoding='utf-8'))
            lia_admin = next(m for m in members_admin['members'] if m['id'] == 'lia')
            self.assertEqual(lia_admin.get('birthday'), '2018-10-17')
            cascais = next(e for e in y26['events'] if e['title'] == 'Cascais')
            self.assertEqual(cascais.get('kind'), 'trip')
            self.assertEqual(cascais.get('titleUk'), 'Кашкайш')
            vids = [p for p in cascais['photos'] if p.get('media') == 'video']
            self.assertEqual(len(vids), 1)
            self.assertEqual((vids[0]['width'], vids[0]['height']), (480, 640))
            self.assertEqual(vids[0]['people'], ['Dog'])
            for p in cascais['photos']:
                if p.get('media') != 'video':
                    focus = p.get('focus')
                    self.assertIsInstance(focus, list, f'Missing photo_focus on {p["id"]}')
                    self.assertEqual(len(focus), 2)
                    self.assertTrue(0 < focus[0] < 1 and 0 < focus[1] < 1, f'Out-of-range focus {focus}')
            self.assertEqual([e['title'] for e in y25['events']], ['Christmas in Sintra'])
            xmas = y25['events'][0]
            self.assertTrue(any(p.get('people') == [] and p.get('focus') is None for p in xmas['photos']), 'Expected no-people photo to keep empty people list')
            self.assertTrue(any('Grandpa' in (p.get('people') or []) and p.get('focus') for p in xmas['photos']), 'Expected Grandpa photo with focus in Christmas event')
            self.assertEqual(y24['events'][0]['title'], "Grandma's garden")

            held = json.loads((out / 'api/admin/held.json').read_text(encoding='utf-8'))
            self.assertIsNone(held.get('last'), 'Freshly exported held.json must not carry a stale last step')
            self.assertEqual(len(held['unsure']), 4)
            self.assertEqual(held['totals']['document'], 2, 'Documents and screenshots count must start at 2 before any action')
            self.assertTrue(any(u.get('sender', {}).get('id') == 'mum' for u in held['unsure']))
            self.assertTrue(any('lia' in (u.get('names') or {}).get('sure', []) for u in held['unsure']))

    def test_demo_admin_layer_held_add_set_aside_and_undo_in_tab(self):
        node = shutil.which('node')
        if not node:
            self.skipTest('node is not installed')
        admin_layer = ROOT / 'scripts/demo_admin_layer.js'
        harness = r"""
const fs = require('node:fs');
const assert = require('node:assert/strict');
const vm = require('node:vm');

const initialHeld = {
  counts: { unsure: 6, unsureOnly: 6, video: 0, total: 6 },
  totals: { document: 2, match: 0, unmatched: 4 },
  last: null,
  unsure: [
    { id: 'h001', kind: 'photo', document: false, names: { sure: ['lia'] } },
    { id: 'h002', kind: 'photo', document: false, names: { sure: ['dad'] } },
    { id: 'h003', kind: 'photo', document: true },
    { id: 'h004', kind: 'photo', document: false, awaitPeople: true },
    { id: 'h005', kind: 'photo', document: false, names: { sure: ['mum'] } },
    { id: 'h006', kind: 'photo', document: true },
  ],
  videos: [],
};

const apiMap = {
  './api/admin/held.json': initialHeld,
  './api/admin/inbox.json': { counts: { unsure: 6, total: 6, video: 0 }, held: { unsure: 6, total: 6, video: 0 } },
};

const ctx = {
  URL, URLSearchParams, Response, Headers, setTimeout, clearTimeout, console, structuredClone,
  document: {
    readyState: 'loading',
    documentElement: { lang: 'en' },
    addEventListener: () => {},
    getElementById: () => null,
    querySelector: () => null,
    querySelectorAll: () => [],
  },
  location: { origin: 'http://127.0.0.1:8080', pathname: '/admin.html', href: 'http://127.0.0.1:8080/admin.html' },
  fetch: async (url) => {
    const key = String(url);
    for (const [suffix, data] of Object.entries(apiMap)) {
      if (key === suffix || key.endsWith(suffix.slice(1))) {
        return new Response(JSON.stringify(data), { status: 200, headers: { 'Content-Type': 'application/json' } });
      }
    }
    return new Response('{}', { status: 200, headers: { 'Content-Type': 'application/json' } });
  },
};
ctx.window = ctx;
vm.createContext(ctx);
vm.runInContext(fs.readFileSync(process.argv[1], 'utf-8'), ctx);

async function api(path, body) {
  const res = await ctx.fetch(path, body === undefined ? { method: 'GET' } : {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  });
  assert.equal(res.status, 200, `Unexpected status for ${path}`);
  return res.json();
}

(async () => {
  // 1. Fresh tab: 6 waiting, 2 documents, no last step shown.
  let h = await api('/api/admin/held');
  assert.equal(h.unsure.length, 6);
  assert.equal(h.totals.document, 2);
  assert.equal(h.last, null);

  // 2. Add one waiting photo -> 5 waiting, last names the newest step with an undo token.
  const added = await api('/api/admin/held/add', { ids: ['h001'] });
  assert.equal(added.added, 1);
  assert.ok(added.undo);
  h = await api('/api/admin/held');
  assert.equal(h.unsure.length, 5);
  assert.equal(h.totals.document, 2);
  assert.ok(h.last && h.last.batch === added.undo);
  assert.equal(h.last.manual, true);
  assert.equal(h.last.added, 1);

  // 3. Undo that step -> back to 6 waiting, last cleared to null.
  const undone = await api('/api/admin/held/undo', { batch: h.last.batch });
  assert.equal(undone.returned + undone.taken, 1);
  h = await api('/api/admin/held');
  assert.equal(h.unsure.length, 6);
  assert.equal(h.totals.document, 2);
  assert.equal(h.last, null);

  // 4. Set aside one document photo -> 5 waiting, 1 document, last.manual === false -> Undo restores both counts.
  const aside = await api('/api/admin/held/decide', { ids: ['h003'], decision: 'reject' });
  assert.ok(aside.undo);
  h = await api('/api/admin/held');
  assert.equal(h.unsure.length, 5);
  assert.equal(h.totals.document, 1);
  assert.equal(h.last.manual, false);
  assert.equal(h.last.batch, aside.undo);
  const undoneAside = await api('/api/admin/held/undo', { batch: h.last.batch });
  assert.equal(undoneAside.returned + undoneAside.taken, 1);
  h = await api('/api/admin/held');
  assert.equal(h.unsure.length, 6);
  assert.equal(h.totals.document, 2);
  assert.equal(h.last, null);

  // 5. Set aside all waiting photos via ticket -> 0 waiting -> Undo restores all 6.
  const allAside = await api('/api/admin/held/decide', { ticket: 'demo-clear-all' });
  assert.equal(allAside.dismissed, 6);
  h = await api('/api/admin/held');
  assert.equal(h.unsure.length, 0);
  assert.equal(h.totals.document, 0);
  assert.equal(h.last.photos, 6);
  const undoneAll = await api('/api/admin/held/undo', { batch: h.last.batch });
  assert.equal(undoneAll.returned, 6);
  h = await api('/api/admin/held');
  assert.equal(h.unsure.length, 6);
  assert.equal(h.totals.document, 2);
  assert.equal(h.last, null);
})().catch(err => { console.error(err); process.exit(1); });
"""
        done = subprocess.run(
            [node, '-e', harness, str(admin_layer)],
            capture_output=True,
            text=True,
            encoding='utf-8',
        )
        self.assertEqual(done.returncode, 0, f'Node harness failed:\n{done.stdout}\n{done.stderr}')

    def test_prepare_out_dir_refuses_unsafe_targets_and_allows_empty_or_demo_export(self):
        with tempfile.TemporaryDirectory(prefix='export-demo-guard-', ignore_cleanup_errors=True) as tmp:
            base = Path(tmp)
            # 1. Non-empty unrelated folder (like ~/Pictures) is refused and left untouched.
            pictures = base / 'Pictures'
            pictures.mkdir()
            precious = pictures / 'holiday.jpg'
            precious.write_bytes(b'precious')
            with self.assertRaises(ValueError):
                EXPORT._prepare_out_dir(pictures)
            self.assertEqual(precious.read_bytes(), b'precious')

            # 2. Folder with only one marker (missing api/library.json) is also refused.
            partial = base / 'partial'
            partial.mkdir()
            (partial / 'demo-layer.js').write_text('// partial', encoding='utf-8')
            with self.assertRaises(ValueError):
                EXPORT._prepare_out_dir(partial)
            self.assertTrue((partial / 'demo-layer.js').is_file())

            # 3. Symbolic links (both valid and dangling) are refused without touching target.
            target_dir = base / 'target'
            target_dir.mkdir()
            keep_file = target_dir / 'keep.txt'
            keep_file.write_text('safe', encoding='utf-8')
            link_dir = base / 'link-out'
            try:
                link_dir.symlink_to(target_dir, target_is_directory=True)
            except OSError:
                link_dir = None
            if link_dir is not None:
                with self.assertRaises(ValueError):
                    EXPORT._prepare_out_dir(link_dir)
                self.assertEqual(keep_file.read_text(encoding='utf-8'), 'safe')
                dangling = base / 'dangling-link'
                dangling.symlink_to(base / 'does-not-exist', target_is_directory=True)
                with self.assertRaises(ValueError):
                    EXPORT._prepare_out_dir(dangling)

            # 4. Home folder and any folder containing the repository are refused.
            with self.assertRaises(ValueError):
                EXPORT._prepare_out_dir(Path.home())
            with self.assertRaises(ValueError):
                EXPORT._prepare_out_dir(ROOT)
            with self.assertRaises(ValueError):
                EXPORT._prepare_out_dir(ROOT.parent)

            # 5. Empty folder is allowed.
            empty_dir = base / 'empty-out'
            empty_dir.mkdir()
            self.assertEqual(EXPORT._prepare_out_dir(empty_dir), empty_dir.resolve())

            # 6. Existing demo export folder (has demo-layer.js and api/library.json) is replaced cleanly.
            prev_demo = base / 'prev-demo'
            (prev_demo / 'api').mkdir(parents=True)
            (prev_demo / 'demo-layer.js').write_text('// demo', encoding='utf-8')
            (prev_demo / 'api/library.json').write_text('{}', encoding='utf-8')
            (prev_demo / 'stale.txt').write_text('old', encoding='utf-8')
            prepared = EXPORT._prepare_out_dir(prev_demo)
            self.assertEqual(prepared, prev_demo.resolve())
            self.assertFalse((prev_demo / 'stale.txt').exists())

    def test_demo_layer_seasonal_theme_uses_visitor_date_unless_chosen(self):
        node = shutil.which('node')
        if not node:
            self.skipTest('node is not installed')
        demo_layer = ROOT / 'scripts/demo_layer.js'
        harness = r"""
const fs = require('node:fs');
const assert = require('node:assert/strict');
const vm = require('node:vm');

const code = fs.readFileSync(process.argv[1], 'utf-8');

async function runCase(isoDate, savedTheme) {
  const RealDate = Date;
  class FakeDate extends RealDate {
    constructor(...args) {
      if (args.length === 0) super(isoDate);
      else super(...args);
    }
    static now() { return new RealDate(isoDate).getTime(); }
  }
  const storage = new Map();
  if (savedTheme) storage.set('ourdays_demo_design', savedTheme);
  const dataset = {};
  const ctx = {
    Date: FakeDate,
    URL, URLSearchParams, Response, Headers, setTimeout, clearTimeout, console,
    sessionStorage: {
      getItem: k => (storage.has(k) ? storage.get(k) : null),
      setItem: (k, v) => storage.set(k, String(v)),
      removeItem: k => storage.delete(k),
    },
    document: {
      readyState: 'loading',
      documentElement: { lang: 'en', dataset },
      addEventListener: () => {},
      getElementById: () => null,
      querySelector: () => null,
      querySelectorAll: () => [],
    },
    location: { origin: 'http://127.0.0.1:8080', pathname: '/index.html', href: 'http://127.0.0.1:8080/index.html', search: '', hash: '' },
    fetch: async () => new Response(JSON.stringify({ site: { design: 'light', festive: false } }), { status: 200, headers: { 'Content-Type': 'application/json' } }),
  };
  ctx.window = ctx;
  vm.createContext(ctx);
  vm.runInContext(code, ctx);
  const r = await ctx.fetch('/api/settings');
  const data = await r.json();
  return { dataset: { ...dataset }, site: data.site };
}

(async () => {
  // 26 December without visitor choice -> Christmas.
  let res = await runCase('2026-12-26T12:00:00', null);
  assert.equal(res.dataset.design, 'christmas');
  assert.equal(res.dataset.festive, 'christmas');
  assert.equal(res.site.design, 'christmas');
  assert.equal(res.site.festive, true);

  // 6 January without visitor choice -> Christmas.
  res = await runCase('2027-01-06T12:00:00', null);
  assert.equal(res.site.design, 'christmas');
  assert.equal(res.site.festive, true);

  // 15 March without visitor choice -> Light (no garland).
  res = await runCase('2027-03-15T12:00:00', null);
  assert.equal(res.dataset.design, 'light');
  assert.equal(res.dataset.festive, undefined);
  assert.equal(res.site.design, 'light');
  assert.equal(res.site.festive, false);

  // Explicit visitor choice overrides seasonal default in both seasons.
  res = await runCase('2026-12-26T12:00:00', 'light');
  assert.equal(res.site.design, 'light');
  assert.equal(res.site.festive, false);

  res = await runCase('2027-03-15T12:00:00', 'dark');
  assert.equal(res.site.design, 'dark');
  assert.equal(res.site.festive, false);
})().catch(err => { console.error(err); process.exit(1); });
"""
        done = subprocess.run(
            [node, '-e', harness, str(demo_layer)],
            capture_output=True,
            text=True,
            encoding='utf-8',
        )
        self.assertEqual(done.returncode, 0, f'Seasonal theme harness failed:\n{done.stdout}\n{done.stderr}')


if __name__ == '__main__':
    unittest.main()
