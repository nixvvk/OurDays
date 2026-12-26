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

from hosting import import_look, people_look, people_worker, processing, screening, uploads, video_copies, video_frames, video_people, videos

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


class LowMemoryHelperTests(unittest.TestCase):
    def test_memory_limit_uses_smallest_cgroup_and_ram(self):
        with tempfile.TemporaryDirectory() as tmp:
            cg = Path(tmp) / 'memory.max'
            cg.write_text(str(1024 ** 3), encoding='ascii')
            real_path = processing.Path

            def fake_path(value):
                if value == '/sys/fs/cgroup/memory.max':
                    return cg
                if value == '/sys/fs/cgroup/memory/memory.limit_in_bytes':
                    return Path(tmp) / 'missing'
                return real_path(value)

            with patch.object(processing, 'Path', fake_path), patch.object(processing.os, 'sysconf', lambda k: 4 * 1024 * 1024 if k == 'SC_PHYS_PAGES' else 4096, create=True):
                self.assertEqual(processing.memory_limit(), 1024 ** 3)
                self.assertTrue(processing.low_memory())
            cg.write_text('max\n', encoding='ascii')
            with patch.object(processing, 'Path', fake_path), patch.object(processing.os, 'sysconf', lambda k: 1024 * 1024 if k == 'SC_PHYS_PAGES' else 4096, create=True):
                self.assertEqual(processing.memory_limit(), 4 * 1024 ** 3)
                self.assertFalse(processing.low_memory())

    def test_faces_job_closes_idle_screening_only_on_low_memory(self):
        import sqlite3
        with contextlib.closing(sqlite3.connect(':memory:', isolation_level=None, check_same_thread=False)) as db:
            db.execute("CREATE TABLE settings(key TEXT PRIMARY KEY, value TEXT)")
            db.execute("CREATE TABLE admin_purged(photo TEXT PRIMARY KEY)")
            processing.migrate(db)
            db.execute("ALTER TABLE processing_job ADD COLUMN resume_after REAL NOT NULL DEFAULT 0")
            db.execute("ALTER TABLE processing_job ADD COLUMN revision_retries INTEGER NOT NULL DEFAULT 0")
            db.execute('BEGIN')
            processing.enqueue(db, 'index-new', 'faces', 'r1', '1', ['upload-a'])
            db.execute('COMMIT')
            closed = []
            gate = SimpleNamespace(close=lambda: closed.append('closed'))
            slot = threading.Lock()
            seen = []

            def face_handler(part):
                seen.append(('faces', list(closed)))
                return lambda _: None

            with patch.object(processing, 'low_memory', return_value=True):
                self.assertTrue(processing.work(db, {'faces': face_handler}, model_slot=slot, screening=gate))
            self.assertEqual(seen, [('faces', ['closed'])])

            closed.clear()
            seen.clear()
            db.execute('BEGIN')
            processing.enqueue(db, 'index-new', 'faces', 'r2', '2', ['upload-b'])
            db.execute('COMMIT')
            with patch.object(processing, 'low_memory', return_value=False):
                self.assertTrue(processing.work(db, {'faces': face_handler}, model_slot=slot, screening=gate))
            self.assertEqual(seen, [('faces', [])])

    def test_video_make_serializes_and_closes_screening_on_low_memory(self):
        import json, sqlite3
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            db_path = root / 'album.sqlite3'
            with contextlib.closing(sqlite3.connect(db_path)) as db, db:
                db.execute('CREATE TABLE video_files(id TEXT PRIMARY KEY, batch TEXT, client TEXT, name TEXT, size INTEGER, sha256 TEXT, status TEXT, details TEXT)')
                db.execute('CREATE TABLE upload_hints(file TEXT PRIMARY KEY, lat REAL, lon REAL)')
                db.execute('CREATE TABLE upload_files(id TEXT PRIMARY KEY, status TEXT)')
                db.execute("INSERT INTO video_files VALUES('v1','b1','c1','clip.mp4',100,'abc','queued',?)",
                           (json.dumps({'seconds': 60}),))
            (root / 'uploads' / 'raw').mkdir(parents=True)
            (root / 'uploads' / 'originals').mkdir(parents=True)
            (root / 'uploads' / 'video').mkdir(parents=True)
            (root / 'uploads' / 'raw' / 'v1.video').write_bytes(b'0' * 16)

            events = []
            gate = SimpleNamespace(close=lambda: events.append('close'))
            slot = threading.Lock()
            store = SimpleNamespace(
                root=root / 'uploads',
                stop=threading.Event(),
                model_slot=slot,
                screening=gate,
                unlink_deleted_files=lambda: contextlib.nullcontext(),
                processing_rates=SimpleNamespace(record=lambda *a: None),
                connect=lambda: self._row_db(db_path),
            )
            mgr = videos.Videos(store)
            mgr.tools = lambda: {'state': 'ready', 'ffmpeg': 'ffmpeg'}
            mgr.known_copy = lambda db, row: (False, {})
            mgr.lost_copy = lambda db, row: False
            mgr.keep_original = lambda ident: None

            def fake_make(*args, **kwargs):
                events.append(('make', slot.locked()))
                return {'seconds': 60, 'width': 1920, 'height': 1080}

            def make_with(memory):
                events.clear()
                with contextlib.closing(sqlite3.connect(db_path)) as db, db:
                    db.execute("UPDATE video_files SET status='queued',details=?", (json.dumps({'seconds': 60}),))
                with patch.object(processing, 'memory_limit', return_value=memory), patch.object(video_copies, 'make', fake_make):
                    self.assertTrue(mgr.make_next())
                self.assertFalse(slot.locked())
                return list(events)

            gb = 1024 ** 3
            self.assertEqual(make_with(gb), ['close', ('make', True)])
            # With 2 GB the check of new photos fits beside the copy, which can take hours. They must not wait for it.
            self.assertEqual(make_with(2 * gb), ['close', ('make', False)])
            self.assertEqual(make_with(4 * gb), [('make', False)])

    def test_video_people_and_import_look_close_screening_on_low_memory(self):
        closed = []
        gate = SimpleNamespace(close=lambda: closed.append('closed'))
        store = SimpleNamespace(screening=gate)
        with patch.object(processing, 'low_memory', return_value=True):
            processing.release_screening(store)
        self.assertEqual(closed, ['closed'])
        closed.clear()
        with patch.object(processing, 'low_memory', return_value=False):
            processing.release_screening(store)
        self.assertEqual(closed, [])

    @staticmethod
    def _row_db(path):
        import sqlite3
        con = sqlite3.connect(path)
        con.row_factory = sqlite3.Row
        return con


if __name__ == '__main__':
    unittest.main()
