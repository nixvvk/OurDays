"""Follow the restore table in docs/flows/backup-and-restore.md against a made-up backup."""
import http.client
import io
import json
import re
import shutil
import tempfile
import threading
import time
import unittest
from contextlib import closing
from pathlib import Path
from PIL import Image

import home_album
import test_pages_once  # the pages are built once in each process
import restore_check
from hosting import highlights
from hosting.shared_edits import archive_fold, opened

ROOT = Path(__file__).resolve().parent.parent
GUIDE = ROOT / 'docs' / 'flows' / 'backup-and-restore.md'
FAMILY = home_album.ROOT / 'config' / 'family.example.json'


def make_jpeg(color):
    buf = io.BytesIO()
    Image.new('RGB', (320, 240), color).save(buf, 'JPEG', quality=90)
    return buf.getvalue()


def parse_restore_table(markdown):
    """Parse the '| In the backup | In the new album folder |' table under '## Restore for real'."""
    section = markdown.split('## Restore for real', 1)[1]
    section = section.split('\n## ', 1)[0]
    rows = []
    in_table = False
    for line in section.splitlines():
        stripped = line.strip()
        if not stripped.startswith('|'):
            if in_table:
                break
            continue
        cells = [c.strip() for c in stripped.strip('|').split('|')]
        if len(cells) < 2:
            continue
        if cells[0] == 'In the backup':
            in_table = True
            continue
        if not in_table or set(cells[0].replace(' ', '')) <= {'-'}:
            continue
        rows.append((cells[0], cells[1]))
    return rows


def row_pairs(rows):
    """Expand table rows into explicit copy instructions without any hardcoded fallback."""
    steps = []
    for src_cell, dst_cell in rows:
        srcs = re.findall(r'`([^`]+)`', src_cell)
        dsts = re.findall(r'`([^`]+)`', dst_cell)
        if not srcs:
            continue
        if srcs == ['private/family.json']:
            steps.append(('family', srcs[0], None))
        elif len(srcs) == 1 and srcs[0].startswith('database/'):
            steps.append(('database', srcs[0], dsts[0] if dsts else 'album.sqlite3'))
        elif len(srcs) == len(dsts):
            for s, d in zip(srcs, dsts):
                steps.append(('tree', s, d))
        else:
            raise AssertionError(f'Unrecognised restore table row: {src_cell!r} -> {dst_cell!r}')
    return steps


class RestoreGuideTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='ourdays-restore-guide-')
        self.base = Path(self.tmp.name)
        self.servers = []

    def tearDown(self):
        while self.servers:
            self.stop(*self.servers.pop())
        self.tmp.cleanup()

    def stop(self, server, thread):
        server.shutdown()
        thread.join(timeout=10)
        server.server_close()
        server.uploads.close()

    def launch(self, folder, family, catalog=None):
        server, facts = home_album.build(
            folder,
            family,
            port=0,
            this_computer_only=True,
            catalog=catalog,
            document_check=lambda p: {'suspected': False, 'reason': ''},
        )
        thread = threading.Thread(target=server.serve_forever, args=(.02,), daemon=True)
        thread.start()
        self.servers.append((server, thread))
        return server, facts

    def get(self, server, path):
        with closing(http.client.HTTPConnection('127.0.0.1', server.server_port, timeout=15)) as conn:
            conn.request('GET', path)
            resp = conn.getresponse()
            return resp.status, resp.read()

    def build_backup(self, label, folded=False):
        """Create a made-up album with first-archive files + an uploaded photo, back it up, then erase the original."""
        orig = self.base / f'{label}-orig'
        drive = self.base / f'{label}-drive'
        drive.mkdir()
        # Initialize the original album, then add a non-default first-archive catalog and media image.
        server, _ = self.launch(orig, FAMILY)
        self.stop(*self.servers.pop())
        web = orig / 'web'
        (web / 'assets' / 'manifest.json').unlink(missing_ok=True)
        archive_photo = make_jpeg((190, 120, 80))
        (web / 'media' / 'archive-1.jpg').write_bytes(archive_photo)
        (web / 'assets' / 'year-2025.json').write_text(
            json.dumps({
                'events': [{
                    'id': 'arch-2025',
                    'title': 'Autumn walk',
                    'place': 'Porto',
                    'start': '2025-10-12',
                    'end': '2025-10-12',
                    'kind': 'day',
                    'cover': 'arch-1',
                    'photos': [{
                        'id': 'arch-1',
                        'date': '2025-10-12T10:00:00',
                        'src': '/media/archive-1.jpg',
                        'preview': '/media/archive-1.jpg',
                        'thumb': '/media/archive-1.jpg',
                        'width': 320,
                        'height': 240,
                        'people': ['Anna'],
                        'country': 'Portugal',
                        'place': 'Porto',
                    }],
                }]
            }),
            encoding='utf-8',
        )
        (web / 'assets' / 'book.json').write_text(
            json.dumps({'schema': 2, 'years': [{'year': '2025', 'url': '/assets/year-2025.json'}]}),
            encoding='utf-8',
        )
        orig_db = orig / 'album.sqlite3'
        server, _ = self.launch(orig, FAMILY, catalog='/assets/book.json')
        # Add one uploaded photo so uploads/images and uploads/originals are both populated.
        batch = server.uploads.create({'title': 'Spring lunch', 'place': 'Braga', 'kind': 'day'})['id']
        raw = make_jpeg((80, 150, 210))
        fid = server.uploads.receive(batch, 'u1', 'spring.jpg', io.BytesIO(raw), len(raw))['id']
        for _ in range(80):
            view = server.uploads.sender_view(batch)
            if view['files'] and view['files'][0]['status'] not in ('queued', 'processing'):
                break
            time.sleep(0.05)
        server.uploads.publish(batch, {'photos': [{'id': fid, 'members': ['ben'], 'date': '2026-04-05'}]})
        track = server.uploads.root / 'music' / '1234567890abcdef.mp3'
        track.parent.mkdir(exist_ok=True)
        track.write_bytes(b'fictional music')
        with closing(server.store.connect()) as con, con:
            highlights.migrate(con)
            con.execute('INSERT INTO music_track VALUES(?,?,?,?,?,?,?)',
                        (track.stem, 'Song', '', 3, track.stat().st_size, 'mp3', 1))
            con.execute("INSERT INTO person_birthday VALUES('anna', '1990')")
            con.execute("INSERT INTO admins VALUES('parent', 'parent', 'hash-placeholder', '2026-04-05', '2026-04-05')")
            con.execute("INSERT INTO person_choice VALUES(1, 'arch-1', 'anna', '', 1, '', '2026-04-05', '')")
            con.execute("INSERT INTO photo_stacks(id, event, cover, alternate, batch) VALUES('st-1', 'arch-2025', 'arch-1', 'arch-2', 'b1')")
        if folded:
            self.stop(*self.servers.pop())
            report = archive_fold(web, orig_db, apply=True)
            self.assertTrue(report['applied'], report)
            (web / 'assets' / 'book.json').unlink()
            (web / 'assets' / 'year-2025.json').unlink()
            server, _ = self.launch(orig, FAMILY)
        server.backup.set_folder(str(drive))
        result = server.backup.run()
        self.assertTrue(result['ok'], result)
        before = restore_check.totals(orig_db, server.server_port)
        self.assertEqual(
            [before[k] for k in ('stacks', 'answers', 'administrators', 'birthdays', 'totalPhotos', 'totalEvents')],
            [1, 1, 1, 1, 2, 2],
        )
        self.stop(*self.servers.pop())
        # Erase the original installation completely so restore runs with no original available.
        shutil.rmtree(orig)
        return drive / 'album-backup', before, fid

    def restore_using_guide(self, backup_root, rows, label, expected_counts, uploaded_id=None, check_restart=False, expect_archive_media=True):
        record = json.loads((backup_root / 'ALBUM-BACKUP.json').read_text(encoding='utf-8'))
        archive = record['archive']
        restored = self.base / f'{label}-restored'
        restored.mkdir()
        private_cfg = self.base / f'{label}-private' / 'family.json'
        family_copied = False
        for kind, src, dst in row_pairs(rows):
            if kind == 'database':
                db_src = backup_root / 'database' / record['database']
                if not db_src.is_file():
                    raise FileNotFoundError(f'Required backup database missing: {db_src}')
                shutil.copyfile(db_src, restored / dst)
            elif kind == 'family':
                fam_src = backup_root / src
                if not fam_src.is_file():
                    raise FileNotFoundError(f'Required private family file missing: {fam_src}')
                private_cfg.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(fam_src, private_cfg)
                family_copied = True
            elif kind == 'tree':
                source_tree = backup_root / src
                if not source_tree.is_dir():
                    if src == 'site/assets' and archive['mode'] == 'files':
                        raise FileNotFoundError('Required files-mode site/assets folder missing from backup')
                    continue
                shutil.copytree(source_tree, restored / dst, dirs_exist_ok=True)
        # Disconnect backup settings in the restored copy if the database was copied.
        db_path = restored / 'album.sqlite3'
        if db_path.is_file():
            with opened(db_path) as con, con:
                con.execute("DELETE FROM settings WHERE key LIKE 'backup.%'")
        catalog = archive['path'] if archive['mode'] == 'files' else None
        family_arg = private_cfg if family_copied else (self.base / f'{label}-missing-family.json')
        server, _ = self.launch(restored, family_arg, catalog=catalog)
        try:
            after = restore_check.totals(db_path, server.server_port)
            self.assertEqual(after, expected_counts)
            if expect_archive_media:
                # First-archive photo (site/media -> web/media) must be served.
                status, body = self.get(server, '/media/archive-1.jpg')
                self.assertEqual(status, 200, 'archive media photo missing after restore')
                self.assertTrue(body.startswith(b'\xff\xd8'))
            if uploaded_id:
                track = server.uploads.root / 'music' / '1234567890abcdef.mp3'
                self.assertTrue(track.is_file(), 'music missing after restore')
                self.assertEqual(track.read_bytes(), b'fictional music')
                # Uploaded display photo (uploads/images) and kept original (uploads/originals) must both exist.
                status, body = self.get(server, f'/api/upload-media/{uploaded_id}/full')
                self.assertEqual(status, 200, 'uploaded display image missing after restore')
                self.assertTrue(body.startswith(b'\xff\xd8'))
                self.assertIsNotNone(server.uploads.original(uploaded_id), 'uploaded original missing after restore')
                status, body = self.get(server, f'/api/download/photo/upload-{uploaded_id}')
                self.assertEqual(status, 200, 'uploaded print download failed after restore')
        finally:
            self.stop(*self.servers.pop())
        if check_restart:
            # Restarting without --catalog must keep the files-mode catalog choice.
            server, _ = self.launch(restored, family_arg)
            try:
                self.assertEqual(restore_check.totals(db_path, server.server_port), expected_counts)
            finally:
                self.stop(*self.servers.pop())

    def test_restore_follows_guide_in_files_and_database_modes(self):
        rows = parse_restore_table(GUIDE.read_text(encoding='utf-8'))
        self.assertEqual(len(rows), 4, f'Expected 4 rows in restore table, got {rows}')
        backup_files, counts_files, fid_files = self.build_backup('files', folded=False)
        self.restore_using_guide(backup_files, rows, 'files', counts_files, fid_files, check_restart=True)
        backup_db, counts_db, fid_db = self.build_backup('db', folded=True)
        self.assertFalse((backup_db / 'site' / 'assets').exists())
        self.restore_using_guide(backup_db, rows, 'db', counts_db, fid_db)

    def test_restore_brand_new_home_album_without_site_media(self):
        rows = parse_restore_table(GUIDE.read_text(encoding='utf-8'))
        orig = self.base / 'fresh-orig'
        drive = self.base / 'fresh-drive'
        drive.mkdir()
        server, _ = self.launch(orig, FAMILY)
        server.backup.set_folder(str(drive))
        self.assertTrue(server.backup.run()['ok'])
        before = restore_check.totals(orig / 'album.sqlite3', server.server_port)
        self.stop(*self.servers.pop())
        shutil.rmtree(orig)
        backup_root = drive / 'album-backup'
        self.assertFalse((backup_root / 'site' / 'media').exists())
        self.restore_using_guide(backup_root, rows, 'fresh', before, uploaded_id=None, expect_archive_media=False)

    def test_missing_required_folder_in_backup_fails(self):
        rows = parse_restore_table(GUIDE.read_text(encoding='utf-8'))
        backup_files, counts_files, fid_files = self.build_backup('missing-req', folded=False)
        shutil.rmtree(backup_files / 'site' / 'assets')
        with self.assertRaises(FileNotFoundError):
            self.restore_using_guide(backup_files, rows, 'missing-req', counts_files, fid_files)

    def test_removing_any_row_or_either_site_folder_from_guide_fails(self):
        guide_text = GUIDE.read_text(encoding='utf-8')
        rows = parse_restore_table(guide_text)
        backup_root, counts, fid = self.build_backup('omit', folded=False)
        # Removing each full row one by one must fail.
        for idx, dropped in enumerate(rows):
            with self.subTest(dropped_row=dropped[0]):
                reduced = rows[:idx] + rows[idx + 1:]
                with self.assertRaises((AssertionError, SystemExit, OSError, ValueError)):
                    self.restore_using_guide(backup_root, reduced, f'omit-row-{idx}', counts, fid)
        # Removing either site folder individually (site/assets or site/media) must also fail.
        for omitted_site, kept_src, kept_dst in (
            ('site/assets', '`site/media`', '`web/media`'),
            ('site/media', '`site/assets`', '`web/assets`'),
        ):
            with self.subTest(omitted_site=omitted_site):
                modified = [
                    (kept_src, kept_dst) if 'site/assets' in src else (src, dst)
                    for src, dst in rows
                ]
                with self.assertRaises((AssertionError, SystemExit, OSError, ValueError)):
                    self.restore_using_guide(backup_root, modified, f'omit-{omitted_site.replace("/", "-")}', counts, fid)


if __name__ == '__main__':
    unittest.main()
