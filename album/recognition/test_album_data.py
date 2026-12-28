"""Verify standalone album_data, build_index, and prepare_checks match hosting on invented albums."""
import ast
from contextlib import closing
import io
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest

from . import album_data, build_index

RECOG_DIR = Path(__file__).resolve().parent


def _import_hosting():
    try:
        from hosting import home_rules, shared_edits
        from hosting.shared_edits import Admin, Store
        from hosting.uploads import UploadStore
    except ModuleNotFoundError as exc:
        raise unittest.SkipTest(f'optional hosting dependencies absent: {exc}')
    return home_rules, shared_edits, Admin, Store, UploadStore


def _make_jpeg(path, color):
    path.parent.mkdir(parents=True, exist_ok=True)
    # Minimal valid JPEG marker bytes (only file presence is inspected by collect_album).
    path.write_bytes(b'\xff\xd8\xff\xe0\x00\x10JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00' + bytes(color) + b'\xff\xd9')


def _build_invented_album(root, Admin, Store, UploadStore):
    web = root / 'web'
    web.mkdir()
    db_path = root / 'album.sqlite3'
    (web / 'index.html').write_text(
        '<!doctype html><html data-album-url="/assets/index.json"><body></body></html>',
        encoding='utf-8',
    )
    family = {
        'site': {
            'title': {'en': 'Test Album'},
            'caption': {'en': 'Invented'},
            'uploadNote': {'en': ''},
            'oldPhotosTitle': {'en': ''},
            'festive': False,
            'design': 'light',
            'languages': ['en', 'uk'],
            'sourceLanguage': 'en',
        },
        'members': [
            {'id': 'anna', 'name': {'en': 'Anna', 'uk': 'Анна'}, 'aliases': ['Anna', 'Mum']},
            {'id': 'ben', 'name': {'en': 'Ben', 'uk': 'Бен'}, 'aliases': ['Ben']},
            {'id': 'rex', 'kind': 'pet', 'name': {'en': 'Rex'}, 'aliases': ['Rex']},
        ],
        'homes': [],
        'grouping': {'awayKm': 60, 'bridgeKm': 300, 'weeklyHomeGroups': True},
    }
    (web / 'family-settings.json').write_text(json.dumps(family), encoding='utf-8')
    for name, color in (
        ('p1.jpg', (120, 40, 40)),
        ('p2.jpg', (40, 120, 40)),
        ('p3.jpg', (40, 40, 120)),
        ('p4.jpg', (120, 120, 40)),
        ('p5.jpg', (120, 40, 120)),
        ('p6.jpg', (40, 120, 120)),
        ('p7.jpg', (90, 90, 90)),
    ):
        _make_jpeg(web / 'media' / name, color)

    year_2021 = {
        'events': [
            {
                'id': 'ev-2021-a',
                'title': 'Spring walk',
                'start': '2021-05-01',
                'end': '2021-05-02',
                'cover': 'p1',
                'hiddenPhotos': [],
                'photos': [
                    {'id': 'p1', 'src': '/media/p1.jpg', 'date': '2021-05-01T10:00:00', 'people': ['Anna']},
                    {'id': 'p2', 'src': '/media/p2.jpg', 'date': '2021-05-01T11:00:00', 'people': ['Anna', 'Ben']},
                    {'id': 'p3', 'src': '/media/p3.jpg', 'date': '2021-05-01T12:00:00', 'people': ['Rex']},
                    {'id': 'p4', 'src': '/media/p4.jpg', 'date': '2021-05-02T09:00:00', 'people': ['Ben']},
                    {'id': 'p5', 'src': '/media/p5.jpg', 'date': '2021-05-02T10:00:00', 'people': ['Ben']},
                    {'id': 'p6', 'src': '/media/p6.jpg', 'date': '2021-05-02T11:00:00', 'people': ['Anna']},
                ],
            },
            {
                'id': 'ev-2021-del',
                'title': 'Removed day',
                'start': '2021-06-01',
                'end': '2021-06-01',
                'cover': 'p7',
                'hiddenPhotos': [],
                'photos': [
                    {'id': 'p7', 'src': '/media/p7.jpg', 'date': '2021-06-01T10:00:00', 'people': ['Anna']},
                ],
            },
        ]
    }
    manifest = {'years': [{'year': '2021', 'url': '/assets/2021.json'}], 'eventRedirects': {}}
    (web / 'assets').mkdir(parents=True, exist_ok=True)
    (web / 'assets' / 'index.json').write_text(json.dumps(manifest), encoding='utf-8')
    (web / 'assets' / '2021.json').write_text(json.dumps(year_2021), encoding='utf-8')

    store = Store(web, db_path)
    uploads = UploadStore(web, db_path, start_worker=False)
    uploads.edits_store = store
    store.uploads = uploads
    admin = Admin(store)

    # Create a published upload media file + upload_events row.
    up_id = 'a' * 32
    _make_jpeg(db_path.parent / 'uploads' / 'images' / f'{up_id}-full.jpg', (200, 150, 80))
    up_event = {
        'id': 'ev-2022-up',
        'title': 'Uploaded picnic',
        'start': '2022-07-10',
        'end': '2022-07-10',
        'cover': 'upload-' + up_id,
        'hiddenPhotos': [],
        'photos': [
            {
                'id': 'upload-' + up_id,
                'src': f'/api/upload-media/{up_id}/full',
                'date': '2022-07-10T14:00:00',
                'people': ['Mum'],
            }
        ],
    }
    with closing(store.connect()) as con, con:
        con.execute('INSERT INTO upload_events(id,payload) VALUES(?,?)', (up_event['id'], json.dumps(up_event)))
        # Hide p4 via edits, delete ev-2021-del via edits, hold p5 via photo_hold, purge p6 via admin_purged.
        con.execute(
            'INSERT INTO edits(id,payload,revision,updated_at) VALUES(?,?,1,?)',
            ('ev-2021-a', json.dumps({'hiddenPhotos': ['p4']}), '2026-01-01T00:00:00Z'),
        )
        con.execute(
            'INSERT INTO edits(id,payload,revision,updated_at) VALUES(?,?,1,?)',
            ('ev-2021-del', json.dumps({'deleted': True}), '2026-01-01T00:00:00Z'),
        )
        con.execute(
            "INSERT INTO photo_hold(photo,reason,source,at,released) VALUES('p5','manual','editor','2026-01-01T00:00:00Z',NULL)"
        )
        con.execute("INSERT INTO admin_purged(photo,event,kind,at) VALUES('p6','ev-2021-a','manual','2026-01-01T00:00:00Z')")
        # Repartition p2 onto a new date/event via photo_dates.
        con.execute(
            "INSERT INTO photo_dates(source,photo,target,day) VALUES('ev-2021-a','p2','dated-split-1','2023-08-15')"
        )
        # Override members in settings (adding Mia, keeping Anna/Ben/Rex).
        updated_members = family['members'] + [
            {'id': 'mia', 'name': {'en': 'Mia'}, 'aliases': ['Mia']},
        ]
        con.execute(
            "INSERT OR REPLACE INTO settings(key,value,updated_at) VALUES('members',?,?)",
            (json.dumps(updated_members), '2026-01-01T00:00:00Z'),
        )
    return web, db_path, store, admin


class AlbumDataParityTests(unittest.TestCase):
    def test_no_non_test_recognition_file_imports_hosting(self):
        offenders = []
        for path in sorted(RECOG_DIR.glob('*.py')):
            if path.name.startswith('test_'):
                continue
            tree = ast.parse(path.read_text(encoding='utf-8'), filename=str(path))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        if alias.name == 'hosting' or alias.name.startswith('hosting.'):
                            offenders.append((path.name, alias.name))
                elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                    if node.module == 'hosting' or node.module.startswith('hosting.'):
                        offenders.append((path.name, node.module))
        self.assertEqual(offenders, [])

    def test_collect_album_and_fingerprint_match_hosting_unfolded_and_folded(self):
        _, shared_edits, Admin, Store, UploadStore = _import_hosting()
        with tempfile.TemporaryDirectory() as tmp:
            web, db_path, store, admin = _build_invented_album(Path(tmp).resolve(), Admin, Store, UploadStore)
            try:
                expected_images, expected_info = build_index.collect(admin)
                actual_images, actual_info = build_index.collect_album(db_path, web)
                self.assertEqual(actual_images, expected_images)
                self.assertEqual(actual_info, expected_info)
                self.assertEqual(
                    set(actual_images),
                    {'p1', 'p2', 'p3', 'upload-' + 'a' * 32},
                )
                # p1 -> Anna (1), p2 -> Anna+Ben (0, multi-tag), p3 -> Rex pet (0), upload -> Mum/Anna (1)
                self.assertEqual(actual_info['p1'][1:], (2021, 1))
                self.assertEqual(actual_info['p2'][1:], (2023, 0))
                self.assertEqual(actual_info['p3'][1:], (2021, 0))
                self.assertEqual(actual_info['upload-' + 'a' * 32][1:], (2022, 1))
                self.assertEqual(album_data.fingerprint(db_path, web), admin.fingerprint())

                # Fold archive into DB and confirm parity still holds identically.
                shared_edits.archive_fold(web, db_path, apply=True)
                store2 = Store(web, db_path)
                store2.uploads = UploadStore(web, db_path, start_worker=False)
                store2.uploads.edits_store = store2
                admin2 = Admin(store2)
                self.assertEqual(build_index.collect_album(db_path, web), build_index.collect(admin2))
                self.assertEqual(album_data.fingerprint(db_path, web), admin2.fingerprint())

                # Mutating edits changes fingerprint identically.
                before_fp = album_data.fingerprint(db_path, web)
                with closing(store2.connect()) as con, con:
                    con.execute(
                        "UPDATE edits SET revision=2, updated_at='2026-01-02T00:00:00Z' WHERE id='ev-2021-a'"
                    )
                self.assertNotEqual(album_data.fingerprint(db_path, web), before_fp)
                self.assertEqual(album_data.fingerprint(db_path, web), admin2.fingerprint())
            finally:
                store.uploads.close()

    def test_helper_parity_with_hosting(self):
        home_rules, shared_edits, Admin, Store, UploadStore = _import_hosting()
        with tempfile.TemporaryDirectory() as tmp:
            web, db_path, store, _ = _build_invented_album(Path(tmp).resolve(), Admin, Store, UploadStore)
            try:
                self.assertEqual(
                    album_data.primary_name({'uk': 'Анна'}, 'en'),
                    home_rules.primary_name({'uk': 'Анна'}, 'en'),
                )
                self.assertEqual(
                    album_data.primary_name({'en': 'Anna', 'uk': 'Анна'}, 'en', 'uk'),
                    home_rules.primary_name({'en': 'Anna', 'uk': 'Анна'}, 'en', 'uk'),
                )
                for sample in ('  Anna ', 'Анна', 'Cafe\u0301'):
                    self.assertEqual(album_data.person_key(sample), shared_edits.person_key(sample))
                birthdays = {'mia': '2020-05-10', 'leo': '2018'}
                for photo in (
                    {'date': '2019-01-01T12:00:00'},
                    {'date': '2020-05-10T00:00:00'},
                    {'date': '2017'},
                    {'date': '2017-01-01', 'dateFrom': 'estimated'},
                    {'date': 'bad'},
                ):
                    self.assertEqual(
                        album_data.before_birth(photo, birthdays),
                        shared_edits.before_birth(photo, birthdays),
                    )
                self.assertEqual(album_data.family_file(web), shared_edits.family_file(web))
                with closing(sqlite3.connect(db_path)) as con:
                    k1 = album_data.archive_key(web, con)
                    k2 = shared_edits.archive_key(web, con)
                    self.assertEqual(k1, k2)
                    self.assertEqual(album_data.archive_load(web, con, k1), shared_edits.archive_load(web, con, k2))
            finally:
                store.uploads.close()

    def test_prepare_checks_metadata_on_invented_album(self):
        try:
            import numpy  # noqa: F401
        except ModuleNotFoundError:
            self.skipTest('optional recognition dependencies absent')
        _, _, Admin, Store, UploadStore = _import_hosting()
        from . import prepare_checks

        with tempfile.TemporaryDirectory() as tmp:
            web, db_path, store, _ = _build_invented_album(Path(tmp).resolve(), Admin, Store, UploadStore)
            try:
                with closing(store.connect()) as con, con:
                    con.execute("INSERT OR REPLACE INTO person_birthday(member,born) VALUES('ben','2022-01-01')")
                with closing(sqlite3.connect(db_path)) as con:
                    people, photos, tables = prepare_checks.metadata(con, web)
                self.assertEqual(set(people), {'anna', 'ben', 'mia'})
                self.assertNotIn('rex', people)
                self.assertEqual(set(photos), {'p1', 'p2', 'p3', 'p5', 'upload-' + 'a' * 32})
                self.assertIn('ben', photos['p2']['ineligible'])
                self.assertEqual(photos['p1']['names'], ['anna'])
                self.assertEqual(photos['upload-' + 'a' * 32]['names'], ['anna'])
                self.assertIn('upload_events', tables)
            finally:
                store.uploads.close()
