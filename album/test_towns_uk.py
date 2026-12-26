"""Tests for Ukrainian town names: gazetteer overrides, old albums without DB update, typed names,
same-name disambiguation, TV/API projections, and static demo export."""
from contextlib import closing
import gzip
import http.client
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import threading
import unittest

ROOT = Path(__file__).resolve().parent
REPO = ROOT.parent
sys.path.insert(0, str(ROOT))

import home_album
from hosting import shared_edits, trip_places

FAMILY = ROOT / 'config' / 'family.example.json'


def _req(port, method, path, body=None, headers=None):
    with closing(http.client.HTTPConnection('127.0.0.1', port, timeout=30)) as conn:
        conn.request(method, path, body=body, headers=headers or {})
        resp = conn.getresponse()
        raw = resp.read()
        return resp.status, json.loads(raw) if raw.startswith((b'{', b'[')) else raw


class TownsUkrainianTests(unittest.TestCase):
    def test_gazetteer_overrides_and_ukrainian_towns(self):
        with gzip.open(ROOT / 'locales' / 'places.json.gz', 'rb') as f:
            data = json.load(f)
        by_cc_en = {(c[4], c[0]): c[1] for c in sorted(data['cities'], key=lambda c: c[6])}
        # Major European cities & spelling fixes (2019 Ukrainian orthography)
        self.assertEqual(by_cc_en[('PT', 'Lisbon')], 'Лісабон')
        self.assertEqual(by_cc_en[('BE', 'Brussels')], 'Брюссель')
        self.assertEqual(by_cc_en[('NL', 'The Hague')], 'Гаага')
        self.assertEqual(by_cc_en[('CH', 'Geneva')], 'Женева')
        self.assertEqual(by_cc_en[('RS', 'Belgrade')], 'Белград')
        self.assertEqual(by_cc_en[('MD', 'Chisinau')], 'Кишинів')
        self.assertEqual(by_cc_en[('DE', 'Frankfurt am Main')], 'Франкфурт-на-Майні')
        self.assertEqual(by_cc_en[('PT', 'Coimbra')], 'Коїмбра')
        # Same-name disambiguation in gazetteer
        self.assertEqual(by_cc_en[('PT', 'Lagos')], 'Лагуш')
        self.assertEqual(by_cc_en[('NG', 'Lagos')], 'Лагос')
        self.assertEqual(by_cc_en[('FR', 'Paris')], 'Париж')
        self.assertEqual(by_cc_en[('US', 'Paris')], 'Перис')
        self.assertEqual(by_cc_en[('AU', 'Sydney')], 'Сідней')
        self.assertEqual(by_cc_en[('CA', 'Sydney')], 'Сідні')
        # Ukrainian cities use Ukrainian names in both English (KMU 55) and Ukrainian
        for en, uk in [
            ('Kyiv', 'Київ'), ('Lviv', 'Львів'), ('Odesa', 'Одеса'),
            ('Zaporizhzhia', 'Запоріжжя'), ('Mykolaiv', 'Миколаїв'), ('Vinnytsia', 'Вінниця'),
            ('Yevpatoriia', 'Євпаторія'), ('Feodosiia', 'Феодосія'), ('Oleksandriia', 'Олександрія'),
            ('Kamianske', 'Кам’янське'), ('Kamianets-Podilskyi', 'Кам’янець-Подільський'),
            ('Novoiavorivsk', 'Новояворівськ'),
            ('Lutsk', 'Луцьк'), ('Sheptytskyi', 'Шептицький'), ('Siverskodonetsk', 'Сіверськодонецьк'),
            ('Chystyakove', 'Чистякове'),
        ]:
            self.assertEqual(by_cc_en[('UA', en)], uk, f'UA/{en}')
        self.assertEqual(by_cc_en[('IS', 'Reykjavík')], 'Рейк’явік')
        # No combining stress marks, non-Cyrillic text, or non-standard apostrophes in any uk field
        for c in data['cities']:
            if c[1]:
                self.assertNotIn('\u0301', c[1])
                self.assertNotIn("'", c[1])
                self.assertNotIn('\u02bc', c[1])
                self.assertTrue(any('\u0400' <= ch <= '\u04ff' for ch in c[1]), c)
        for code, pair in data['regions'].items():
            if pair[1]:
                self.assertNotIn("'", pair[1])
                self.assertNotIn('\u02bc', pair[1])
                self.assertTrue(any('\u0400' <= ch <= '\u04ff' for ch in pair[1]), (code, pair))
        self.assertEqual(data['regions']['UA.15'][1], 'Львівська область')
        self.assertEqual(data['regions']['UA.07'][1], 'Харківська область')

    def test_same_name_towns_and_fallback(self):
        events = [
            {
                'id': 'ev-lagos-pt', 'title': 'Lagos · 1–3 May 2026', 'place': 'Lagos, Portugal',
                'start': '2026-05-01', 'end': '2026-05-03', 'kind': 'trip',
                'photos': [{'id': 'p1', 'lat': 37.10, 'lon': -8.67, 'place': 'Lagos', 'country': 'Portugal'}],
            },
            {
                'id': 'ev-lagos-ng', 'title': 'Lagos · 4–6 May 2026', 'place': 'Lagos, Nigeria',
                'start': '2026-05-04', 'end': '2026-05-06', 'kind': 'trip',
                'photos': [{'id': 'p2', 'lat': 6.45, 'lon': 3.39, 'place': 'Lagos', 'country': 'Nigeria'}],
            },
            {
                'id': 'ev-sydney-au', 'title': 'Sydney · 10–12 May 2026', 'place': 'Sydney, Australia',
                'start': '2026-05-10', 'end': '2026-05-12', 'kind': 'trip',
                'photos': [{'id': 'p3', 'lat': -33.87, 'lon': 151.21, 'place': 'Sydney', 'country': 'Australia'}],
            },
            {
                'id': 'ev-sydney-ca', 'title': 'Sydney · 14–16 May 2026', 'place': 'Sydney, Canada',
                'start': '2026-05-14', 'end': '2026-05-16', 'kind': 'trip',
                'photos': [{'id': 'p4', 'lat': 46.14, 'lon': -60.19, 'place': 'Sydney', 'country': 'Canada'}],
            },
            {
                'id': 'ev-paris-fr', 'title': 'Paris · 20–22 May 2026', 'place': 'Paris, France',
                'start': '2026-05-20', 'end': '2026-05-22', 'kind': 'trip',
                'photos': [{'id': 'p5', 'lat': 48.85, 'lon': 2.35, 'place': 'Paris', 'country': 'France'}],
            },
            {
                'id': 'ev-paris-us', 'title': 'Paris · 24–26 May 2026', 'place': 'Paris, USA',
                'start': '2026-05-24', 'end': '2026-05-26', 'kind': 'trip',
                'photos': [{'id': 'p6', 'lat': 33.66, 'lon': -95.55, 'place': 'Paris', 'country': 'USA'}],
            },
            {
                'id': 'ev-porto-br', 'title': 'Porto · 27–28 May 2026', 'place': 'Porto, Brazil',
                'start': '2026-05-27', 'end': '2026-05-28', 'kind': 'trip',
                'photos': [{'id': 'p7', 'lat': -3.89, 'lon': -42.71, 'place': 'Porto', 'country': 'Brazil'}],
            },
            {
                'id': 'ev-bristol-tn', 'title': 'Bristol · 29–30 May 2026', 'place': 'Bristol, USA',
                'start': '2026-05-29', 'end': '2026-05-30', 'kind': 'trip',
                'photos': [{'id': 'p8', 'lat': 36.60, 'lon': -82.19, 'place': 'Bristol', 'country': 'USA'}],
            },
        ]
        trip_places.localize_events(events)
        by_id = {e['id']: e for e in events}
        self.assertEqual(by_id['ev-lagos-pt']['placeUk'], 'Лагуш, Португалія')
        self.assertEqual(by_id['ev-lagos-pt']['titleUk'], 'Лагуш · 1–3 травня 2026')
        self.assertNotIn('placeUk', by_id['ev-lagos-pt']['photos'][0])  # derived from event placeUk on client
        self.assertEqual(by_id['ev-lagos-ng']['placeUk'], 'Лагос, Нігерія')
        self.assertEqual(by_id['ev-lagos-ng']['titleUk'], 'Лагос · 4–6 травня 2026')
        self.assertEqual(by_id['ev-sydney-au']['placeUk'], 'Сідней, Австралія')
        self.assertEqual(by_id['ev-sydney-ca']['placeUk'], 'Сідні, Канада')
        self.assertEqual(by_id['ev-paris-fr']['placeUk'], 'Париж, Франція')
        self.assertEqual(by_id['ev-paris-fr']['titleUk'], 'Париж · 20–22 травня 2026')
        # Paris, Texas gets its own Ukrainian name "Перис", not "Париж"
        self.assertEqual(by_id['ev-paris-us']['placeUk'], 'Перис, США')
        self.assertEqual(by_id['ev-paris-us']['titleUk'], 'Перис · 24–26 травня 2026')
        # Porto, Brazil must not pick up Portugal's "Порту" from album.tsv
        self.assertEqual(by_id['ev-porto-br'].get('placeUk'), 'Porto, Бразилія')
        self.assertNotIn('Порту', by_id['ev-porto-br'].get('titleUk', ''))
        # Bristol, Tennessee has no uk in GeoNames -> stays English "Bristol", not "Бристоль"
        self.assertEqual(by_id['ev-bristol-tn'].get('placeUk'), 'Bristol, США')
        self.assertNotIn('Бристоль', by_id['ev-bristol-tn'].get('titleUk', ''))

    def test_strict_auto_title_forms_and_unmarked_typed_titles(self):
        lisbon_photo = [{'id': 'p1', 'lat': 38.72, 'lon': -9.14, 'country': 'Portugal'}]
        events = [
            # Unmarked person-typed titles that start with "<Town> · " must stay completely untouched
            {'id': 'typed-grandma', 'title': 'Lisbon · with Grandma', 'place': 'Lisbon, Portugal', 'photos': lisbon_photo},
            {'id': 'typed-may', 'title': 'Lisbon · May be the best day', 'place': 'Lisbon, Portugal', 'photos': lisbon_photo},
            # Every automatic title form the album itself writes
            {'id': 'auto-single', 'title': 'Lisbon · 1 May 2026', 'place': 'Lisbon, Portugal', 'photos': lisbon_photo},
            {'id': 'auto-month', 'title': 'Lisbon · 1–7 May 2026', 'place': 'Lisbon, Portugal', 'photos': lisbon_photo},
            {'id': 'auto-cross-month', 'title': 'Lisbon and surroundings · 30 April — 6 May 2026', 'place': 'Lisbon and surroundings, Portugal', 'photos': lisbon_photo},
            {'id': 'auto-cross-year', 'title': 'Lisbon · 28 December 2025 — 3 January 2026', 'place': 'Lisbon, Portugal', 'photos': lisbon_photo},
            {'id': 'auto-iso', 'title': 'Lisbon · 2026-05-01', 'place': 'Lisbon, Portugal', 'photos': lisbon_photo},
            {'id': 'auto-bare', 'title': 'Lisbon', 'titleSource': 'auto', 'place': 'Lisbon', 'photos': lisbon_photo},
            {'id': 'auto-stale-trip', 'title': 'Lisbon · 9–15 November 2025', 'titleUk': 'Lisbon · 9–15 листопада 2025', 'titleSource': 'auto', 'place': 'Lisbon', 'photos': lisbon_photo},
            {'id': 'auto-stale-weekend', 'title': 'Lisbon for the weekend', 'titleUk': 'Вихідні · Lisbon', 'titleSource': 'auto', 'place': 'Lisbon', 'photos': lisbon_photo},
        ]
        trip_places.localize_events(events)
        by_id = {e['id']: e for e in events}
        for tid in ('typed-grandma', 'typed-may'):
            self.assertNotIn('titleUk', by_id[tid], tid)
            self.assertEqual(by_id[tid].get('titleSource'), 'person', tid)
        self.assertEqual(by_id['auto-single']['titleUk'], 'Лісабон · 1 травня 2026')
        self.assertEqual(by_id['auto-month']['titleUk'], 'Лісабон · 1–7 травня 2026')
        self.assertEqual(by_id['auto-cross-month']['titleUk'], 'Лісабон та околиці · 30 квітня — 6 травня 2026')
        self.assertEqual(by_id['auto-cross-year']['titleUk'], 'Лісабон · 28 грудня 2025 — 3 січня 2026')
        self.assertEqual(by_id['auto-iso']['titleUk'], 'Лісабон · 2026-05-01')
        self.assertEqual(by_id['auto-bare']['titleUk'], 'Лісабон')
        self.assertEqual(by_id['auto-stale-trip']['titleUk'], 'Лісабон · 9–15 листопада 2025')
        self.assertEqual(by_id['auto-stale-weekend']['titleUk'], 'Вихідні · Лісабон')

    def test_unmarked_album_title_forms_match_baseline_on_uk_page(self):
        """Every non-town automatic title form the album has ever written renders identically to
        Locale.content() on release/preview-6; only town titles gain Ukrainian town names, while
        unmarked person-typed titles stay completely literal."""
        lisbon_photo = [{'id': 'p1', 'lat': 38.72, 'lon': -9.14, 'country': 'Portugal'}]
        non_town_forms = [
            ('Family day', 'Сімейний день'),
            ('Family days', 'Сімейні дні'),
            ('Photo shoot', 'Фотосесія'),
            ('New Year', 'Новий рік'),
            ('Christmas', 'Різдво'),
            ('Portugal', 'Португалія'),
            ('5 May 2026', '5 травня 2026'),
            ('1–7 May 2026', '1–7 травня 2026'),
            ('30 April — 6 May 2026', '30 квітня — 6 травня 2026'),
            ('28 December 2025 — 3 January 2026', '28 грудня 2025 — 3 січня 2026'),
            ('May 2026', 'Травень 2026'),
            ('Family day · 5 May 2026', 'Сімейний день · 5 травня 2026'),
            ('Family days · 1–7 May 2026', 'Сімейні дні · 1–7 травня 2026'),
            ('Photo shoot · 5 May 2026', 'Фотосесія · 5 травня 2026'),
            ('Portugal · 1–7 May 2026', 'Португалія · 1–7 травня 2026'),
            ('Italy and France · 1–7 May 2026', 'Італія і Франція · 1–7 травня 2026'),
            ('Photo archive · batch 3', 'Фотоархів · добірка 3'),
        ]
        town_forms = [
            ('Lisbon · 5 May 2026', 'Лісабон · 5 травня 2026'),
            ('Lisbon and surroundings · 1–7 May 2026', 'Лісабон та околиці · 1–7 травня 2026'),
        ]
        typed_forms = [
            ('Lisbon · with Grandma', 'Lisbon · with Grandma'),
            ('Lisbon · May be the best day', 'Lisbon · May be the best day'),
            ('Dinner in Lisbon', 'Dinner in Lisbon'),
        ]
        all_cases = non_town_forms + town_forms + typed_forms
        events = [
            {'id': f'ev-{i}', 'title': raw, 'place': 'Lisbon, Portugal', 'photos': lisbon_photo}
            for i, (raw, _) in enumerate(all_cases)
        ]
        trip_places.localize_events(events)
        # Render every localized event through the real Ukrainian Locale.eventTitle() in Node.
        js = (
            "const fs=require('node:fs'),vm=require('node:vm');"
            "const ctx={window:null,document:{documentElement:{lang:'uk'},querySelector:()=>null},"
            "location:{pathname:'/uk.html',search:'',hash:'',assign(){}},Intl};"
            "ctx.window=ctx;vm.createContext(ctx);"
            "for(const f of ['locale-data.js','locale.js'])vm.runInContext(fs.readFileSync('dist/'+f,'utf8'),ctx);"
            "const events=JSON.parse(fs.readFileSync(0,'utf8'));"
            "console.log(JSON.stringify(events.map(e=>ctx.window.Locale.eventTitle(e))));"
        )
        res = subprocess.run(
            ['node', '-e', js], cwd=ROOT, input=json.dumps(events),
            capture_output=True, encoding='utf-8', check=True,
        )
        rendered = json.loads(res.stdout)
        for (raw, expected), got in zip(all_cases, rendered):
            self.assertEqual(got, expected, f'title={raw!r}')
        # For non-town forms, verify release/preview-6 parity: titleSource was not flipped to person
        for i, (raw, _) in enumerate(non_town_forms):
            self.assertNotEqual(events[i].get('titleSource'), 'person', raw)

    def test_old_album_without_db_update_and_typed_names(self):
        with tempfile.TemporaryDirectory(prefix='ourdays-towns-old-') as tmp:
            base = Path(tmp) / 'album'
            stub = lambda p: {'suspected': False, 'reason': ''}
            server, _ = home_album.build(base, FAMILY, port=0, this_computer_only=True, document_check=stub)
            try:
                pass
            finally:
                server.server_close()
                server.uploads.close()

            # Insert pre-update rows directly into SQLite (no titleSource, no placeSource, no DB migration)
            def photo(pid, day, lat, lon, place='', country='Portugal'):
                return {
                    'id': f'upload-{pid}', 'date': f'{day}T12:00:00', 'lat': lat, 'lon': lon,
                    'place': place, 'country': country, 'width': 800, 'height': 600,
                    'src': f'/api/upload-media/{pid}/full', 'preview': f'/api/upload-media/{pid}/preview',
                    'thumb': f'/api/upload-media/{pid}/thumb', 'people': ['Anna'], 'selections': [],
                }

            old_events = [
                # 1. Pre-update home week (no titleSource, no titleUk) + Cascais photo
                ('ev-home-old', {
                    'id': 'ev-home-old', 'title': 'Lisbon and surroundings · 1–7 May 2026',
                    'place': 'Lisbon and surroundings, Portugal', 'start': '2026-05-01', 'end': '2026-05-07',
                    'kind': 'day', 'cover': 'upload-' + '1' * 32, 'hiddenPhotos': [],
                    'photos': [
                        photo('1' * 32, '2026-05-01', 38.72, -9.14, 'Lisbon and surroundings, Portugal'),
                        photo('2' * 32, '2026-05-03', 38.70, -9.42, 'Cascais, Portugal'),
                    ],
                }),
                # 2. Pre-update automatic trip whose saved titleUk still had English "Lisbon"
                ('ev-trip-stale', {
                    'id': 'ev-trip-stale', 'title': 'Lisbon · 9–15 November 2025',
                    'titleUk': 'Lisbon · 9–15 листопада 2025', 'titleSource': 'auto',
                    'place': 'Lisbon', 'placeSource': 'gazetteer', 'start': '2025-11-09', 'end': '2025-11-15',
                    'kind': 'trip', 'cover': 'upload-' + '3' * 32, 'hiddenPhotos': [],
                    'route': ['Lisbon', 'Cascais'],
                    'photos': [
                        photo('3' * 32, '2025-11-09', 38.72, -9.14, 'Lisbon'),
                        photo('4' * 32, '2025-11-12', 38.70, -9.42, 'Cascais'),
                    ],
                }),
                # 3. Pre-update event whose place was typed in the editor (edits table, no placeSource marker)
                ('ev-edited-old', {
                    'id': 'ev-edited-old', 'title': 'Lisbon · 2–3 June 2026',
                    'place': 'Lisbon', 'start': '2026-06-02', 'end': '2026-06-03',
                    'kind': 'trip', 'cover': 'upload-' + '5' * 32, 'hiddenPhotos': [],
                    'photos': [photo('5' * 32, '2026-06-02', 38.72, -9.14, 'Lisbon')],
                }),
                # 4. Pre-update custom title & custom upload place containing a town word
                ('ev-custom-old', {
                    'id': 'ev-custom-old', 'title': 'Dinner in Lisbon and Porto wine',
                    'place': 'Porto café', 'start': '2026-06-10', 'end': '2026-06-10',
                    'kind': 'day', 'cover': 'upload-' + '6' * 32, 'hiddenPhotos': [],
                    'photos': [photo('6' * 32, '2026-06-10', 38.72, -9.14, 'Porto café')],
                }),
            ]
            with closing(sqlite3.connect(base / 'album.sqlite3')) as con, con:
                con.executemany('INSERT INTO upload_events VALUES(?,?)',
                                [(eid, json.dumps(ev)) for eid, ev in old_events])
                # Pre-update edit row: has "place" and "title" with NO placeSource / titleSource markers
                con.execute('INSERT INTO edits VALUES(?,?,1,?)', (
                    'ev-edited-old',
                    json.dumps({'title': 'Our Lisbon walk', 'place': 'Lisbon'}),
                    '2025-12-01T10:00:00Z',
                ))

            server, _ = home_album.build(base, FAMILY, port=0, this_computer_only=True, document_check=stub)
            th = threading.Thread(target=server.serve_forever, daemon=True)
            th.start()
            try:
                st, y2026 = _req(server.server_port, 'GET', '/api/library/year/2026')
                self.assertEqual(st, 200)
                e26 = {e['id']: e for e in y2026['events']}
                # 1. Old home week works without DB update
                self.assertEqual(e26['ev-home-old']['titleUk'], 'Лісабон та околиці · 1–7 травня 2026')
                self.assertEqual(e26['ev-home-old']['placeUk'], 'Лісабон та околиці, Португалія')
                self.assertEqual(e26['ev-home-old']['photos'][1]['placeUk'], 'Кашкайш, Португалія')
                # 3. Pre-update editor-typed title and place are untouched
                self.assertEqual(e26['ev-edited-old']['title'], 'Our Lisbon walk')
                self.assertEqual(e26['ev-edited-old']['titleSource'], 'person')
                self.assertNotIn('titleUk', e26['ev-edited-old'])
                self.assertNotIn('placeUk', e26['ev-edited-old'])
                # 4. Custom title & upload place containing town words stay literal
                self.assertEqual(e26['ev-custom-old'].get('titleUk', 'Dinner in Lisbon and Porto wine'),
                                 'Dinner in Lisbon and Porto wine')
                self.assertEqual(e26['ev-custom-old'].get('placeUk', 'Porto café'), 'Porto café')

                # 2. Old automatic trip with stale English titleUk + route
                st, y2025 = _req(server.server_port, 'GET', '/api/library/year/2025')
                self.assertEqual(st, 200)
                e25 = {e['id']: e for e in y2025['events']}
                self.assertEqual(e25['ev-trip-stale']['titleUk'], 'Лісабон · 9–15 листопада 2025')
                self.assertEqual(e25['ev-trip-stale']['placeUk'], 'Лісабон')
                self.assertEqual(e25['ev-trip-stale']['routeUk'], ['Лісабон', 'Кашкайш'])

                # 5. New manual place edit marks placeSource='person'
                saved = server.store.save('ev-home-old', {'place': 'Lisbon', 'revision': 0}, admin=True)
                self.assertEqual(saved['placeSource'], 'person')
                self.assertNotIn('placeUk', saved)
            finally:
                server.shutdown()
                server.server_close()
                server.uploads.close()

    def test_demo_export_has_ukrainian_towns(self):
        with tempfile.TemporaryDirectory(prefix='ourdays-towns-demo-') as tmp:
            out = Path(tmp) / 'demo'
            res = subprocess.run(
                [sys.executable, str(REPO / 'scripts' / 'export-demo.py'), '--short', '--out', str(out)],
                capture_output=True, encoding='utf-8', check=False,
            )
            self.assertEqual(res.returncode, 0, res.stderr)
            events = []
            for p in sorted((out / 'api' / 'years').glob('*.json')):
                events.extend(json.loads(p.read_text(encoding='utf-8')).get('events', []))
            self.assertTrue(events)
            lisbon = [e for e in events if 'Lisbon' in e.get('place', '')]
            self.assertTrue(lisbon, events)
            for e in lisbon:
                self.assertIn('Лісабон', e.get('titleUk', ''))
                self.assertEqual(e.get('placeUk'), 'Лісабон та околиці, Португалія')
                self.assertNotIn('Lisbon та околиці', e.get('titleUk', ''))
                self.assertNotIn('Lisbon та околиці', e.get('placeUk', ''))


if __name__ == '__main__':
    unittest.main()
