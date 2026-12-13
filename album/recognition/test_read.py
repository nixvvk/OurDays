import contextlib
import io
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

try:
    from .read import run, models
except ModuleNotFoundError as e:
    if e.name != 'numpy':
        raise
    raise unittest.SkipTest('optional recognition dependencies')


class ReaderTests(unittest.TestCase):
    def test_selective_rebuild_and_privacy(self):
        with tempfile.TemporaryDirectory() as d:
            base = Path(d)
            source, db, photo = base / 'list', base / 'faces', base / 'private.jpg'
            photo.write_bytes(b'fake')
            reads = []
            def fake(path, weights):
                reads.append(path)
                return [{'test': 1}]
            def check(keys, only=False, reader=fake):
                source.write_text(''.join(json.dumps(dict(photo=k, path=str(photo), stamp=s)) + '\n'
                                          for k, s in keys), encoding='utf-8')
                out = io.StringIO()
                with contextlib.redirect_stdout(out):
                    code = run(db, source, (), only=only, reader=reader)
                self.assertNotIn('private', out.getvalue())
                self.assertTrue(all(type(v) is int for v in json.loads(out.getvalue()).values()))
                return code
            entries = [('a', '1'), ('b', '2')]
            self.assertEqual(check(entries), 0)
            self.assertEqual(check(entries), 0)
            self.assertEqual(len(reads), 2)
            self.assertEqual(check([('a', '3')], True), 0)
            self.assertEqual(len(reads), 3)
            with contextlib.closing(sqlite3.connect(db)) as c:
                self.assertEqual(c.execute('SELECT photo,stamp FROM readings').fetchall(), [('a', '3')])
            self.assertEqual(check([('a', '4')], reader=lambda *a: 1/0), 3)
            self.assertEqual(check([('a', '4')]), 0)
            self.assertEqual(len(reads), 4)
            with self.assertRaises(ValueError):
                check(entries * 2, True)
            (base / 'face_detection_yunet_2023mar.onnx').write_bytes(b'wrong')
            with self.assertRaises(ValueError):
                models(base)
