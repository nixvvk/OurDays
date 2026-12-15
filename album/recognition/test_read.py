import contextlib
import io
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

try:
    import numpy  # the orientation test requires the optional package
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
                return 640, 480, [{'test': 1}]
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
                self.assertEqual(c.execute('SELECT photo,stamp,width,height FROM readings').fetchall(), [('a', '3', 640, 480)])
            self.assertEqual(check([('a', '4')], reader=lambda *a: 1/0), 3)
            self.assertEqual(check([('a', '4')]), 0)
            self.assertEqual(len(reads), 4)
            with self.assertRaises(ValueError):
                check(entries * 2, True)
            (base / 'face_detection_yunet_2023mar.onnx').write_bytes(b'wrong')
            with self.assertRaises(ValueError):
                models(base)

    def test_encoded_jpeg_all_exif_orientations(self):
        import struct
        from types import SimpleNamespace
        from unittest.mock import patch
        import warnings
        # The wheel's bootstrap reads its own configuration without an
        # encoding. Keep strict warnings for all project code and test I/O.
        with warnings.catch_warnings():
            warnings.filterwarnings('ignore', category=EncodingWarning, module=r'^cv2(?:\.|$)')
            import cv2
        import numpy as np
        from .read import WORKER, picture

        # A non-square canvas and asymmetric marker distinguish mirror pairs.
        upright = np.zeros((80, 128, 3), dtype=np.uint8)
        upright[8:24, 80:104] = 255

        def detect(image):
            y, x = np.where(image[:, :, 0] > 128)
            box = (int(x.min()), int(y.min()), int(np.ptp(x)+1), int(np.ptp(y)+1))
            face = SimpleNamespace(box=box, usable=lambda **kwargs: True, vector=np.ones(128))
            return None, [face]

        def jpeg(pixels, mark):
            ok, raw = cv2.imencode('.jpg', np.ascontiguousarray(pixels))
            self.assertTrue(ok)
            exif = (b'Exif\0\0II' + struct.pack('<HIH', 42, 8, 1)
                    + struct.pack('<HHIHHI', 274, 3, 1, mark, 0, 0))
            return b'\xff\xd8\xff\xe1' + struct.pack('>H', len(exif)+2) + exif + raw.tobytes()[2:]

        model = SimpleNamespace(cv=cv2, extract=detect)
        transpose = upright.transpose(1, 0, 2)
        stored = [upright, upright[:, ::-1], upright[::-1, ::-1], upright[::-1],
                  transpose, np.rot90(upright), transpose[::-1, ::-1], np.rot90(upright, -1)]
        with tempfile.TemporaryDirectory() as d, patch.object(WORKER, 'model', model, create=True):
            path = Path(d) / 'marker.jpg'
            for mark, pixels in enumerate(stored, 1):
                with self.subTest(mark=mark):
                    path.write_bytes(jpeg(pixels, mark))
                    width, height, faces = picture(path, ())
                    self.assertEqual((width, height), (128, 80))
                    self.assertEqual(len(faces), 1)
                    self.assertEqual((faces[0]['x'], faces[0]['y'], faces[0]['size']),
                                     (92/128, 16/80, 24/128))
