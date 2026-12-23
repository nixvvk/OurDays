"""A slow computer reaches no time limit: a good photo or video must not look broken only because its check takes long.
The numbers come from docs/reference/speed.md, four times the times measured on the slower cores."""
import contextlib
import io
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from hosting import people_worker, screening, uploads, video_copies, video_frames

# A privacy worker that needs a moment to load, and answers each picture. A picture of the byte `s` takes long.
WORKER = '''
import json, sys, time
time.sleep(1)
while size := sys.stdin.buffer.read(4):
    request = sys.stdin.buffer.read(16)
    if sys.stdin.buffer.read(int.from_bytes(size, 'big')) == b's':
        time.sleep(60)
    print(json.dumps({'request': request.hex()}), flush=True)
'''


class TimeLimitTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))

    def allowed(self, module, seconds=0, count=1):
        """How long the album lets one run of the face reader work, by a clock that only moves when it waits."""
        now = [0.0]
        child = SimpleNamespace(poll=lambda: None, kill=lambda: None)
        child.wait = lambda timeout=None: 0 if timeout is None else self.fail_after(child, now, timeout)
        reader = people_worker.Reader(self.root / 'album.sqlite3', sys.executable, self.root)
        clock = SimpleNamespace(monotonic=lambda: now[0], sleep=lambda much: now.__setitem__(0, now[0] + max(much, 1)))
        with patch.object(people_worker, 'time', clock), patch.object(people_worker.subprocess, 'Popen', lambda *_, **__: contextlib.nullcontext(child)):
            with self.assertRaises(RuntimeError):
                reader.child(module, count=count, seconds=seconds, stopped=lambda: False)
        return now[0]

    def fail_after(self, child, now, timeout):
        now[0] += timeout
        raise subprocess.TimeoutExpired('reader', timeout)

    def test_looking_for_faces_in_a_long_video(self):
        for minutes in (1, 20, 180):
            self.assertGreater(self.allowed('video_tracks', seconds=60 * minutes), 2 * 4 * 33 * minutes)     # a crowd takes longer

    def test_a_picture_far_before_the_end_of_a_video(self):
        limits = []

        def run(command, seconds, stop):
            limits.append((float(command[command.index('-ss') + 1]), seconds))
            raise video_copies.Failed('exit')
        with patch.object(video_copies, 'run', run), self.assertRaises(video_copies.Failed):
            video_frames.picture('ffmpeg', 'long.mp4', 3000, self.root / 'out.jpg', threading.Event())
        self.assertEqual([start for start, _ in limits], [3000, 2995, 2940, 0])
        for start, seconds in limits:
            self.assertGreaterEqual(seconds, 300 + 60 * (3000 - start))         # it reads every picture from there on

    def test_the_first_picture_may_wait_for_the_models(self):
        (self.root / 'privacy_worker.py').write_text(WORKER, encoding='utf-8')
        gate = uploads.PrivacyGate(self.root)
        self.addCleanup(gate.close)
        with (patch.object(uploads.PrivacyGate, 'python', Path(sys.executable)), patch.object(uploads, 'PRIVACY_START', 30), patch.object(uploads, 'PRIVACY_SECONDS', .5),
              patch.object(screening, 'decode', lambda raw, request, include_pet=False: raw.decode())):
            self.assertIn('request', gate.exchange(b'one'))                     # longer than one picture may take
            self.assertIn('request', gate.exchange(b'two'))
            self.assertEqual(gate.exchange(b's'), 'unavailable')                # a reader that hangs is still stopped
            self.assertIsNone(gate.child)
            self.assertIn('request', gate.exchange(b'three'))

    def test_a_page_full_of_small_text(self):
        self.assertGreater(uploads.OCR_SECONDS, 4 * 18)
        given = {}

        def run(args, **options):
            given.update(options)
            raise subprocess.TimeoutExpired(args, options['timeout'])
        from PIL import Image
        picture = io.BytesIO()
        Image.new('RGB', (64, 64)).save(picture, 'JPEG')
        (self.root / 'page.jpg').write_bytes(picture.getvalue())
        with patch.object(uploads.subprocess, 'run', run), self.assertRaises(subprocess.TimeoutExpired):
            uploads.ocr(self.root / 'page.jpg', 'eng')
        self.assertEqual(given['timeout'], uploads.OCR_SECONDS)


if __name__ == '__main__':
    unittest.main()
