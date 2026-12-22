"""A made-up album that takes videos, for test_videos.py and test_video_copies.py."""
from contextlib import closing
import hashlib
import http.client
import json
from pathlib import Path
import random
import socket
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

from hosting import videos
from hosting.shared_edits import serve

NOT_A_DOCUMENT = lambda path: {'suspected': False, 'reason': ''}
PIECE = 40_000
VIDEO = random.Random(5).randbytes(3 * PIECE + 1234)


class VideoAlbum(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.root = self.base / 'album'
        self.web = self.root / 'web'
        (self.web / 'assets').mkdir(parents=True)
        (self.web / 'index.html').write_text('<html data-album-url="/assets/manifest.json">', encoding='utf-8')
        (self.web / 'assets/manifest.json').write_text(json.dumps({'schema': 2, 'years': []}), encoding='utf-8')
        # These tests send random bytes, so nothing here may ask FFmpeg about them. See test_video_copies.py.
        self.enterContext(patch.object(videos.Videos, 'make_next', lambda self: False))
        self.enterContext(patch.object(videos.Videos, 'tools', staticmethod(lambda: {'state': 'ready'})))
        self.server = None
        self.addCleanup(self.stop)
        self.open_album()
        self.batch = self.new_batch()

    def open_album(self):
        self.server = serve(self.web, self.root / 'album.sqlite3', 0, hosts={'127.0.0.1'}, uploads=True)
        self.store = self.server.uploads
        self.store.available, self.store.ocr_function = True, NOT_A_DOCUMENT
        self.store.videos.enabled = True
        self.thread = threading.Thread(target=self.server.serve_forever, args=(.02,), daemon=True)
        self.thread.start()
        self.until(lambda: self.store.index_ready)      # finish and the queue refuse before that

    def stop(self):
        if self.server:
            self.server.shutdown()
            self.thread.join(timeout=10)
            self.server.server_close()
            self.store.close()
            self.server = None

    def restart(self):
        self.stop()
        self.open_album()

    def ask(self, path, payload=None, headers=None, method=None):
        with closing(http.client.HTTPConnection('127.0.0.1', self.server.server_port, timeout=20)) as connection:
            body = payload if isinstance(payload, bytes) or payload is None else json.dumps(payload).encode()
            connection.request(method or ('GET' if payload is None else 'POST'), path, body,
                               headers or ({} if payload is None else {'Content-Type': 'application/json'}))
            answer = connection.getresponse()
            return answer.status, json.loads(answer.read())

    def new_batch(self, media='video', library='LIB-1'):
        status, answer = self.ask('/api/import/batches', {'source': 'apple-photos', 'library': library, 'media': media})
        self.assertEqual(status, 201, answer)
        return answer['id']

    def start(self, content=VIDEO, batch=None, **more):
        said = {'client': 'v-1', 'name': 'clip.mov', 'size': len(content), 'sha256': hashlib.sha256(content).hexdigest(), **more}
        return self.ask(f'/api/import/batches/{batch or self.batch}/videos', said)

    def piece(self, video, first, content=VIDEO, length=PIECE, batch=None, said=None):
        part = content[first:first + length]
        return self.ask(f'/api/import/batches/{batch or self.batch}/videos/{video}/bytes', part, {
            'Content-Type': 'application/octet-stream',
            'Content-Range': f'bytes {first}-{first + len(part) - 1}/{len(content)}' if said is None else said})

    def cancel(self, video):
        return self.ask(f'/api/import/batches/{self.batch}/videos/{video}/cancel', {})

    def send(self, video, content=VIDEO, first=0, batch=None):
        while first < len(content):
            status, answer = self.piece(video, first, content, batch=batch)
            self.assertEqual(status, 202, answer)
            first = answer['offset']
        self.assertEqual(answer, {'state': 'received', 'offset': len(content)})

    def half_a_piece(self, video, first=0):
        """A connection that sends a part of a piece and then nothing more. The caller closes it."""
        connection = socket.create_connection(('127.0.0.1', self.server.server_port), timeout=20)
        self.addCleanup(connection.close)
        head = (f'POST /api/import/batches/{self.batch}/videos/{video}/bytes HTTP/1.1\r\nHost: 127.0.0.1\r\n'
                f'Content-Type: application/octet-stream\r\nContent-Length: {PIECE}\r\n'
                f'Content-Range: bytes {first}-{first + PIECE - 1}/{len(VIDEO)}\r\n\r\n')
        self.enterContext(patch.object(videos, 'BLOCK', 1000))
        connection.sendall(head.encode() + b'\0' * (PIECE // 2))       # wrong bytes: none of them may stay
        self.until(lambda: video in self.store.videos.turns and self.file(video).stat().st_size > first)
        return connection

    def until(self, ready, seconds=10):
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            if ready():
                return
            time.sleep(.01)
        self.fail('It did not happen in time')

    def file(self, video):
        return self.root / f'uploads/raw/{video}.video.part'

    def row(self, video):
        with closing(self.store.connect()) as db:
            return db.execute('SELECT * FROM video_files WHERE id=?', (video,)).fetchone()

    def change(self, sql, *values):
        with closing(self.store.connect()) as db, db:
            db.execute(sql, values)

    def refused(self, answer, code, status=400):
        self.assertEqual((answer[0], answer[1].get('code')), (status, code), answer)
        self.assertTrue(answer[1]['error'])

    def listed(self, batch=None):
        status, answer = self.ask(f'/api/uploads/batches/{batch or self.batch}')
        self.assertEqual(status, 200, answer)
        return {item.pop('id'): item for item in answer['files']}
