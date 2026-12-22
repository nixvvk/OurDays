"""Check that the album reads the made-up scans' EXIF dates, keeps every scan distinct,
and imports every scan into its chosen year or Unknown without landing in the scan year."""
from contextlib import contextmanager
import http.client
import json
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
ALBUM = ROOT / 'album'
sys.path.insert(0, str(ALBUM))

import local_album
from hosting import uploads


@contextmanager
def disposable_album():
    with tempfile.TemporaryDirectory(prefix='ourdays-scans-album-') as root:
        server, _ = local_album.build(root, empty=True, port=0, document_check=lambda _: {'suspected': False})
        thread = threading.Thread(target=server.serve_forever, args=(.02,))
        thread.start()
        try:
            yield server
        finally:
            server.shutdown()
            server.server_close()
            server.uploads.close()
            thread.join()


def api_call(server, path, value=None, headers=None):
    con = http.client.HTTPConnection('127.0.0.1', server.server_address[1], timeout=30)
    try:
        if value is not None and headers is None:
            value = json.dumps(value).encode('utf-8')
            headers = {'Content-Type': 'application/json'}
        con.request('GET' if value is None else 'POST', '/api/' + path, value, headers or {})
        response = con.getresponse()
        data = json.loads(response.read().decode('utf-8'))
        if response.status not in (200, 201, 202):
            raise AssertionError((path, response.status, data))
        return data
    finally:
        con.close()


class MadeUpScansTests(unittest.TestCase):
    def test_album_reads_scan_exif_and_separates_every_image(self):
        with tempfile.TemporaryDirectory(prefix='ourdays-scans-py-') as tmp:
            folder = Path(tmp) / 'scans'
            subprocess.run(['node', str(ROOT / 'demo' / 'scans.mjs'), str(folder)], check=True)
            manifest = json.loads((folder / 'scans.json').read_text(encoding='utf-8'))

            self.assertEqual(len(manifest['folders']), 2)
            for sub in manifest['folders']:
                self.assertTrue((folder / sub).is_dir())

            prints = {}
            by_kind = {'scanner': 0, 'none': 0, 'old': 0}
            for item in manifest['photos']:
                path = folder / item['file']
                self.assertTrue(path.is_file(), item['file'])
                with Image.open(path) as im:
                    meta = uploads.metadata(im)
                    prints[item['id']] = uploads.fingerprint(im)
                    self.assertFalse(uploads.capture_marker(im, path.name), item['file'])

                kind = item['dateKind']
                by_kind[kind] += 1
                if kind == 'scanner':
                    expected = item['exifDate'].replace(':', '-', 2).replace(' ', 'T')
                    self.assertEqual(meta['date'], expected)
                    self.assertTrue(meta['date'].startswith(manifest['scanYear'] + '-'))
                elif kind == 'old':
                    expected = item['exifDate'].replace(':', '-', 2).replace(' ', 'T')
                    self.assertEqual(meta['date'], expected)
                    self.assertFalse(meta['date'].startswith(manifest['scanYear'] + '-'))
                else:
                    self.assertEqual(meta['date'], '')

            self.assertGreaterEqual(by_kind['scanner'], 2)
            self.assertGreaterEqual(by_kind['none'], 2)
            self.assertEqual(by_kind['old'], 1)

            ids = list(prints)
            for i, left in enumerate(ids):
                for right in ids[i + 1:]:
                    self.assertIsNone(
                        uploads.similarity(prints[left], prints[right]),
                        f'{left} and {right} should not trigger near-duplicate holds',
                    )

    def test_end_to_end_scan_import_lands_every_photo_outside_scan_year(self):
        with tempfile.TemporaryDirectory(prefix='ourdays-scans-e2e-') as tmp:
            folder = Path(tmp) / 'scans'
            subprocess.run(['node', str(ROOT / 'demo' / 'scans.mjs'), str(folder)], check=True)
            manifest = json.loads((folder / 'scans.json').read_text(encoding='utf-8'))
            with disposable_album() as server:
                info = api_call(server, 'import/info')
                self.assertTrue(info.get('scans'), 'Expected album service to advertise scans: true')
                member_id = next(m['id'] for m in info['members'] if m.get('kind') == 'person')

                batch = api_call(server, 'import/batches', {
                    'source': 'windows-folder',
                    'library': 'made-up-scans',
                    'scans': {'year': None, 'folder': 'loose-prints'},
                })['id']
                for item in manifest['photos']:
                    image_bytes = (folder / item['file']).read_bytes()
                    api_call(server, f'uploads/batches/{batch}/files', image_bytes, {
                        'Content-Type': 'application/octet-stream',
                        'X-Upload-Id': item['id'],
                        'X-File-Name': item['id'] + '.png',
                        'X-Source-Id': item['id'],
                        'X-Source-Rev': '2026-07-11T10:00:00Z',
                    })

                def settled():
                    rows = server.uploads.batch(batch)['files']
                    return all(f['status'] not in ('queued', 'processing') for f in rows)
                local_album.wait(settled, 'scan image checks', seconds=30)

                finish_photos = []
                for item in manifest['photos']:
                    scan_spec = (
                        {'year': 1994, 'folder': 'box-1994'}
                        if item['folder'] == 'box-1994'
                        else {'year': None, 'folder': 'loose-prints'}
                    )
                    finish_photos.append({
                        'id': item['id'],
                        'members': [member_id],
                        'pet': False,
                        'scans': scan_spec,
                    })
                result = api_call(server, f'import/batches/{batch}/finish', {'photos': finish_photos})
                self.assertEqual(result['added'], len(manifest['photos']))
                self.assertEqual(result['waiting'], 0)
                self.assertEqual(result['failed'], 0)

                library = api_call(server, 'library')
                years = [entry['year'] for entry in library['years']]
                self.assertEqual(library['totalPhotos'], len(manifest['photos']))
                self.assertNotIn(manifest['scanYear'], years, 'No scanned photo may land in the scan year')
                self.assertEqual(years, ['1994', 'unknown'])

                year_1994 = api_call(server, 'library/year/1994')['events']
                self.assertEqual(sum(len(e['photos']) for e in year_1994), 3)
                for ev in year_1994:
                    for p in ev['photos']:
                        self.assertEqual(p['date'], '1994')

                unknown_events = api_call(server, 'library/year/unknown')['events']
                self.assertEqual(sum(len(e['photos']) for e in unknown_events), 3)
                for ev in unknown_events:
                    for p in ev['photos']:
                        self.assertEqual(p['date'], '')


if __name__ == '__main__':
    unittest.main()
