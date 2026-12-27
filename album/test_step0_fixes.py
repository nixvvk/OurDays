"""Targeted tests for the six Step 0 fresh-install friction fixes."""
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from unittest import mock

from PIL import Image

ALBUM = Path(__file__).resolve().parent
sys.path.insert(0, str(ALBUM))
sys.path.insert(0, str(ALBUM / 'hosting'))

from hosting import agent_upload, trip_places
import setup_readers


class Step0FixesTests(unittest.TestCase):
    def test_place_search_deduplicates_identical_city_and_region_labels(self):
        gaz = trip_places.Gazetteer({
            'cities': [
                ['Lisbon', 'Лісабон', 38.7223, -9.1393, 'PT', '14', 500000],
                ['Springfield', '', 39.7817, -89.6501, 'US', 'IL', 115000],
                ['Springfield', '', 37.2090, -93.2923, 'US', 'MO', 170000],
            ],
            'regions': {'PT.14': ['Lisbon', 'Лісабон'], 'US.IL': ['Illinois', ''], 'US.MO': ['Missouri', '']},
            'islands': [],
        })
        lisbon = trip_places.search('Lisbon', country=lambda lat, lon: 'Portugal', gaz=gaz)
        self.assertEqual(len(lisbon), 1)
        self.assertEqual(lisbon[0]['kind'], 'city')
        # Distinct cities in different regions still both appear.
        sp = trip_places.search('Springfield', country=lambda lat, lon: 'United States', gaz=gaz)
        self.assertEqual(len(sp), 2)

    def test_agent_upload_matches_folder_names_case_insensitively(self):
        class FakeClient:
            url = 'http://127.0.0.1:8779'
            ca_file = None
            def __init__(self):
                self.uploaded = []
            def request(self, path, payload=None, body=None, headers=None):
                if path == '/api/uploads/status':
                    return {'enabled': True, 'maxFileBytes': 40 * 1024 * 1024, 'maxBatch': 300}
                if path == '/api/settings':
                    return {'members': [
                        {'id': 'lia', 'name': {'en': 'Lia', 'uk': 'Лія'}, 'aliases': ['Lia B']},
                        {'id': 'mum', 'name': {'en': 'Mum'}, 'aliases': []},
                    ]}
                if path == '/api/uploads/batches':
                    return {'id': 'batch-1'}
                if path.endswith('/files'):
                    self.uploaded.append(headers['X-File-Name'])
                    return {'id': f'f{len(self.uploaded)}'}
                if path == '/api/uploads/batches/batch-1':
                    return {'published': False, 'files': [{'id': f'f{i+1}', 'status': 'ready', 'date': '2026-05-01'} for i in range(len(self.uploaded))]}
                if path.endswith('/plan'):
                    return {'groups': [], 'unresolved': []}
                raise AssertionError(path)

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            for i, (sub, fname) in enumerate((('Lia', 'a.jpg'), ('MUM', 'b.jpg'), ('Lia B', 'c.jpg'))):
                (root / sub).mkdir()
                Image.new('RGB', (40, 40), (80 + i * 50, 120, 140)).save(root / sub / fname, 'JPEG')
            state = root / 'state.json'
            client = FakeClient()
            buf = io.StringIO()
            with redirect_stdout(buf):
                agent_upload.upload(client, root, state)
            self.assertIn('Unique export files: 3. Without a family folder: 0.', buf.getvalue())
            saved = json.loads(state.read_text(encoding='utf-8'))
            members_seen = sorted(m for j in saved['jobs'] for f in j['files'] for m in f['members'])
            self.assertEqual(members_seen, ['lia', 'lia', 'mum'])

    def test_agent_upload_ignores_ambiguous_folder_names(self):
        class FakeClient:
            url = 'http://127.0.0.1:8779'
            ca_file = None
            def __init__(self):
                self.uploaded = []
            def request(self, path, payload=None, body=None, headers=None):
                if path == '/api/uploads/status':
                    return {'enabled': True, 'maxFileBytes': 40 * 1024 * 1024, 'maxBatch': 300}
                if path == '/api/settings':
                    return {'members': [
                        {'id': 'alex1', 'name': {'en': 'Alex'}, 'aliases': ['Sasha']},
                        {'id': 'alex2', 'name': {'en': 'alex'}, 'aliases': ['sasha', 'alex1']},
                        {'id': 'mum', 'name': {'en': 'Mum'}, 'aliases': ['Mum']},
                    ]}
                if path == '/api/uploads/batches':
                    return {'id': 'batch-1'}
                if path.endswith('/files'):
                    self.uploaded.append(headers['X-File-Name'])
                    return {'id': f'f{len(self.uploaded)}'}
                if path == '/api/uploads/batches/batch-1':
                    return {'published': False, 'files': [{'id': f'f{i+1}', 'status': 'ready', 'date': '2026-05-01'} for i in range(len(self.uploaded))]}
                if path.endswith('/plan'):
                    return {'groups': [], 'unresolved': []}
                raise AssertionError(path)

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            cases = (('Alex', 'a.jpg'), ('Sasha', 'b.jpg'), ('alex1', 'c.jpg'), ('alex2', 'd.jpg'), ('Mum', 'e.jpg'))
            for i, (sub, fname) in enumerate(cases):
                (root / sub).mkdir()
                Image.new('RGB', (40, 40), (40 + i * 40, 120, 140)).save(root / sub / fname, 'JPEG')
            state = root / 'state.json'
            buf = io.StringIO()
            with redirect_stdout(buf):
                agent_upload.upload(FakeClient(), root, state)
            self.assertIn('Unique export files: 2. Without a family folder: 3.', buf.getvalue())
            saved = json.loads(state.read_text(encoding='utf-8'))
            members_seen = sorted(m for j in saved['jobs'] for f in j['files'] for m in f['members'])
            self.assertEqual(members_seen, ['alex2', 'mum'])
            self.assertEqual(sorted(name.replace('\\','/') for name in saved['unlabelled']), ['Alex/a.jpg', 'Sasha/b.jpg', 'alex1/c.jpg'])

    def test_setup_readers_prints_ocr_ready_and_next_command(self):
        with tempfile.TemporaryDirectory() as td:
            base = Path(td) / 'readers'
            marker = Path(td) / 'ourdays-readers.json'
            fake_env = base / ('0' * 16 + '-reuse')
            fake_env.mkdir(parents=True)
            base.chmod(0o700)
            (fake_env / '.complete').touch()
            buf = io.StringIO()
            with mock.patch.object(setup_readers, 'sources', return_value=[]), \
                 mock.patch.object(setup_readers, 'missing_install_bytes', return_value=(0, 0)), \
                 mock.patch.object(setup_readers, 'check_free_space'), \
                 mock.patch.object(setup_readers, 'packages'), \
                 mock.patch.object(setup_readers, 'installation_key', return_value='0' * 16), \
                 mock.patch.object(setup_readers.readers, 'probe', return_value=True), \
                 mock.patch.object(setup_readers.readers, 'ocr', return_value='/usr/bin/tesseract'), \
                 mock.patch.object(setup_readers.readers, 'video', return_value='/usr/bin/ffmpeg'), \
                 redirect_stdout(buf):
                setup_readers.install(base, marker, workers_only=False)
            out = buf.getvalue()
            self.assertIn('OCR: Tesseract (eng) is ready.', out)
            self.assertIn('home_album.py', out)


if __name__ == '__main__':
    unittest.main()
