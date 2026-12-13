import contextlib
import hashlib
import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

try:
    from . import models
except ModuleNotFoundError as e:
    if e.name != 'numpy':
        raise
    raise unittest.SkipTest("optional recognition dependencies")


class ModelTests(unittest.TestCase):
    def test_explicit_download_pins_and_preserves_existing_files(self):
        digest = hashlib.sha256(b'fake').hexdigest()
        info = [('sample', 'model.onnx', '4 B', 'test', digest, 4)]
        with tempfile.TemporaryDirectory() as tmp, patch.object(models, "MODELS", info), \
                patch.object(models.urllib.request, 'urlopen') as fetch, contextlib.redirect_stdout(io.StringIO()):
            folder = Path(tmp)
            with self.assertRaises(FileNotFoundError):
                models.check(folder)
            fetch.assert_not_called()
            response = fetch.return_value.__enter__.return_value
            response.geturl.return_value = 'https://example.invalid'
            response.read.return_value = b'wrong'
            with self.assertRaises(ValueError):
                models.check(folder, True)
            self.assertEqual(list(folder.iterdir()), [])
            response.read.return_value = b'fake'
            models.check(folder, True)
            models.check(folder, True)
            self.assertEqual(fetch.call_count, 2)
            path = folder / 'model.onnx'
            path.write_bytes(b'old')
            with self.assertRaises(ValueError):
                models.check(folder, True)
            self.assertEqual(path.read_bytes(), b'old')
