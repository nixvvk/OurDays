"""Check that the album reads the made-up scans' EXIF dates and keeps every scan distinct.

End-to-end scan import assertions (every scan arrives and none lands in the scan year)
wait for the album service's undated-photo and scan-import support."""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
ALBUM = ROOT / 'album'
sys.path.insert(0, str(ALBUM))

from hosting import uploads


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


if __name__ == '__main__':
    unittest.main()
