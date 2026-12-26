"""A connected computer asks whether photos without names show the family (hosting/import_look.py). The face reader is invented."""
import contextlib
import http.client
import json
from pathlib import Path
import socket
import ssl
import subprocess
import sys
import threading
import time
from types import SimpleNamespace
import unittest
from unittest import mock

import test_import_connect
from hosting import import_look, people_look

ROUTE = import_look.ROUTE
COPY = b'\xff\xd8 a private copy \xff\xd9'


class LookTests(test_import_connect.KeyTests):
    def setUp(self):
        super().setUp()
        self.given, self.during = [], lambda: None
        self.learned = {}                                   # {member: number of occasions}
        for name, value in (('faces', lambda admin: {m: [None] * n for m, n in self.learned.items()}), ('ask', self.answer)):
            patcher = mock.patch.object(people_look, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def answer(self, admin, reader, pictures, **options):
        self.during()
        if options['stopped']():
            raise InterruptedError
        self.given.append((pictures, options))
        return ['family', 'unsure', 'no', 'refused', 'no', 'no', 'no', 'no'][:len(pictures)]

    def ready(self):
        """A server with a face reader that knows the first person, and a computer that is connected."""
        server = self.start()
        server.uploads.screening = SimpleNamespace(close=lambda: None)
        server.uploads.processing_handlers['faces'] = SimpleNamespace(reader=object(), uses_model=True)
        self.first, self.second = self.people(server)[:2]
        self.learned = {self.first: 10, self.second: 9}
        self.ident, key = self.joined(server)
        return server, key

    def look(self, server, key, *copies, body=None, raw=None, kind='application/octet-stream', **changes):
        """(status, answer, Retry-After)."""
        scope = self.ask(server, '/api/import/info', admin=False)[1]
        copies = copies or (COPY,)
        head = {'albumId': scope['albumId'], 'generation': scope['generation'], 'members': [self.first], 'keepOut': [], 'minimum': 1,
                'pictures': [{'bytes': len(c), 'date': '2024-05-03', 'guess': False} for c in copies], **changes}
        data = json.dumps(head).encode() + b'\n' + b''.join(copies) if raw is None else raw
        headers = {'Content-Type': kind, **({'Authorization': 'Bearer ' + key} if key else {})}
        connection = http.client.HTTPSConnection('127.0.0.1', server.apps.port, timeout=20, context=ssl._create_unverified_context())
        with contextlib.closing(connection):
            connection.request('POST', ROUTE, data, headers)
            answer = connection.getresponse()
            body, wait = json.loads(answer.read()), answer.headers['Retry-After']
            self.assertEqual(str(body.get('wait')), str(wait))
            return answer.status, body, wait

    def test_a_question_and_what_it_leaves_behind(self):
        server, key = self.ready()
        self.assertEqual(self.call(server, key, ROUTE), (200, {'members': [self.first], 'left': import_look.DAY}))
        self.look(server, key)                              # the first call writes when the computer was used
        tables = [name for name, in self.rows(server, "SELECT name FROM sqlite_master WHERE type='table'")]
        before = {name: self.rows(server, f'SELECT * FROM "{name}"') for name in tables}
        status, answer, _ = self.look(server, key, COPY, COPY + b'2', members=[self.first, self.second], keepOut=[self.second], minimum=2,
                                      pictures=[{'bytes': len(COPY), 'date': None, 'guess': True}, {'bytes': len(COPY) + 1, 'date': '2024-05-03', 'guess': False}])
        self.assertEqual((status, answer), (200, {'answers': ['family', 'unsure'], 'left': import_look.DAY - 3}))
        pictures, options = self.given[-1]
        self.assertEqual(pictures, [(COPY, None, True), (COPY + b'2', '2024-05-03', False)])
        self.assertEqual((options['wanted'], options['keep_out'], options['need']), ([self.first, self.second], [self.second], 2))
        self.assertEqual({name: self.rows(server, f'SELECT * FROM "{name}"') for name in tables}, before)
        for path in self.folder.rglob('*'):
            self.assertFalse(path.is_file() and b'a private copy' in path.read_bytes(), path)

    def test_only_a_connected_computer_may_ask(self):
        server, key = self.ready()
        for wrong, code in ((None, 'key'), ('x', 'key')):
            status, answer, _ = self.look(server, wrong)
            self.assertEqual((status, answer['code']), (401, code))
        self.assertEqual(self.ask(server, ROUTE, apps=True, admin=False)[0], 401)
        self.assertEqual(self.call(server, key, ROUTE, apps=False)[1]['code'], 'encrypted')
        self.code(server, self.second)                      # keeps the port open
        self.ask(server, '/api/admin/import/people/disconnect', {'connection': self.ident})
        self.assertEqual(self.look(server, key)[0], 401)
        self.assertEqual(self.given, [])

    def test_what_is_not_in_the_contract(self):
        server, key = self.ready()
        good = [{'bytes': len(COPY), 'date': None, 'guess': False}]
        for changes in ({'members': []}, {'members': 'anna'}, {'keepOut': [7]}, {'minimum': 3}, {'minimum': True}, {'generation': '0'}, {'more': 1},
                        {'pictures': []}, {'pictures': good * 9}, {'pictures': [{**good[0], 'bytes': len(COPY) + 1}]},
                        {'pictures': [{**good[0], 'bytes': 0}]}, {'pictures': [{**good[0], 'bytes': 1}]}, {'pictures': [{**good[0], 'date': '2024'}]},
                        {'pictures': [{**good[0], 'date': '2024-13-01'}]}, {'pictures': [{**good[0], 'guess': 1}]},
                        {'pictures': [{**good[0], 'place': 'x'}]}, {'keepOut': ['x' * 1000] * 20}):
            with self.subTest(str(changes)[:80]):
                self.assertEqual(self.look(server, key, **changes)[0], 400)
        for raw in (b'{}\n', b'\n', b'x', b'\xff\n', b'x' * 20000 + b'\n'):
            self.assertEqual(self.look(server, key, raw=raw)[0], 400)
        self.assertEqual(self.look(server, key, bytes(people_look.BYTES + 1))[0], 400)
        self.assertEqual(self.look(server, key, kind='application/json')[0], 415)
        for changes in ({'albumId': 'x'}, {'generation': 99}, {'members': ['nobody']}, {'keepOut': ['nobody']}):
            self.assertEqual(self.look(server, key, **changes)[:2], (409, {'refresh': True}))
        self.assertEqual((self.given, self.call(server, key, ROUTE)[1]['left']), ([], import_look.DAY))

    def test_nobody_is_known_yet(self):
        server, key = self.ready()
        self.assertEqual(self.look(server, key, members=[self.second])[1]['code'], 'learning')
        server.store.recognition_block = {'count': 1}
        self.assertEqual(self.look(server, key)[1]['code'], 'learning')
        self.assertEqual(self.call(server, key, ROUTE)[1]['members'], [])
        server.store.recognition_block = None
        server.uploads.processing_handlers['faces'].reader = None
        self.assertEqual((self.look(server, key)[1]['code'], self.call(server, key, ROUTE)[1]['members']), ('learning', []))

    def test_new_photos_go_first(self):
        server, key = self.ready()
        busy = 503, 'busy', str(import_look.SOON)
        kind = lambda answer: (answer[0], answer[1]['code'], answer[2])
        with server.uploads.model_slot:
            self.assertEqual(kind(self.look(server, key)), busy)
        with mock.patch.object(server.uploads.videos, 'photos_wait', return_value=True):
            self.assertEqual(kind(self.look(server, key)), busy)
        arrived = mock.patch.object(server.uploads.videos, 'photos_wait', return_value=True)
        self.addCleanup(mock.patch.stopall)
        self.during = arrived.start                         # while the reader works
        self.assertEqual(kind(self.look(server, key)), busy)
        arrived.stop()
        self.during = lambda: None
        with mock.patch.object(import_look.Looks, 'busy', return_value=True):
            self.assertEqual(kind(self.look(server, key)), busy)
        self.assertEqual((self.given, self.call(server, key, ROUTE)[1]['left']), ([], import_look.DAY), 'such a question does not count')
        self.assertEqual(self.look(server, key)[0], 200)
        self.assertFalse(server.uploads.model_slot.locked())

    def test_short_wait_for_model_slot(self):
        server, key = self.ready()
        busy = 503, 'busy', str(import_look.SOON)
        kind = lambda answer: (answer[0], answer[1]['code'], answer[2])

        # Slot held for 0.3 s (like an idle background check): look waits and answers 200.
        server.uploads.model_slot.acquire()
        def release_soon():
            time.sleep(0.3)
            server.uploads.model_slot.release()
        holder = threading.Thread(target=release_soon, daemon=True)
        holder.start()
        try:
            self.assertEqual(self.look(server, key)[0], 200)
        finally:
            holder.join(timeout=5)
        self.assertFalse(server.uploads.model_slot.locked())

        # Slot stays held past the timeout: look answers 503 busy.
        with server.uploads.model_slot:
            self.assertEqual(kind(self.look(server, key)), busy)

        # New photos arrive while waiting for the slot: busy is checked again and slot is released.
        server.uploads.model_slot.acquire()
        calls = [0]
        orig_busy = server.apps.looks.busy
        def busy_after_wait():
            calls[0] += 1
            return calls[0] > 1 or orig_busy()
        holder2 = threading.Thread(target=release_soon, daemon=True)
        holder2.start()
        try:
            with mock.patch.object(server.apps.looks, 'busy', busy_after_wait):
                self.assertEqual(kind(self.look(server, key)), busy)
        finally:
            holder2.join(timeout=5)
        self.assertFalse(server.uploads.model_slot.locked())
        self.assertEqual(self.call(server, key, ROUTE)[1]['left'], import_look.DAY - 1)

    def test_photos_that_wait_for_a_check(self):
        server, _ = self.ready()
        looks = server.apps.looks
        self.assertFalse(looks.busy())
        with contextlib.closing(server.store.connect()) as db, db:
            db.execute("INSERT INTO processing_job(kind,module,retry,version,digest,total,resume_after) VALUES('run','nudity','x','1','x',1,?)", (time.time() + 900,))
        self.assertFalse(looks.busy(), 'a job that rests for a while holds nobody')
        with contextlib.closing(server.store.connect()) as db, db:
            db.execute('UPDATE processing_job SET resume_after=0')
        self.assertTrue(looks.busy())

    def test_one_question_at_a_time(self):
        server, key = self.ready()
        started, go, first = threading.Event(), threading.Event(), []
        self.during = lambda: (started.set(), go.wait(20))
        thread = threading.Thread(target=lambda: first.append(self.look(server, key)))
        thread.start()
        try:
            self.assertTrue(started.wait(20))
            self.assertEqual(self.look(server, key, COPY + bytes(1_500_000))[1]['code'], 'busy')
        finally:
            go.set()
            thread.join()
        self.assertEqual(first[0][0], 200)

    def test_a_silent_or_slow_computer_does_not_hold_the_turn(self):
        server, key = self.ready()
        _, other = self.joined(server, self.second)
        self.assertEqual((import_look.IDLE_TIMEOUT, import_look.BODY_TIMEOUT), (10, 120))
        ctx = ssl._create_unverified_context()

        # 1) Silent caller: sends headers and goes silent -> cut off after IDLE_TIMEOUT, freeing the turn.
        with mock.patch.object(import_look, 'IDLE_TIMEOUT', 0.3), mock.patch.object(import_look, 'BODY_TIMEOUT', 5.0):
            silent = ctx.wrap_socket(socket.create_connection(('127.0.0.1', server.apps.port), timeout=5))
            self.addCleanup(silent.close)
            silent.sendall(
                f'POST {ROUTE} HTTP/1.1\r\n'
                f'Host: 127.0.0.1:{server.apps.port}\r\n'
                f'Authorization: Bearer {key}\r\n'
                f'Content-Type: application/octet-stream\r\n'
                f'Content-Length: 500\r\n\r\n'.encode('ascii')
            )
            deadline = time.monotonic() + 2.0
            while time.monotonic() < deadline and not server.apps.looks.turn.locked():
                time.sleep(0.02)
            self.assertTrue(server.apps.looks.turn.locked())
            t0 = time.monotonic()
            got_200 = False
            while time.monotonic() - t0 < 2.0:
                status, _, _ = self.look(server, other)
                if status == 200:
                    got_200 = True
                    break
                time.sleep(0.05)
            self.assertTrue(got_200, 'silent caller held import_look turn past IDLE_TIMEOUT')
            silent.close()

        # 2) Slow caller that keeps sending bytes (total longer than IDLE_TIMEOUT, under BODY_TIMEOUT) gets its 200 answer.
        with mock.patch.object(import_look, 'IDLE_TIMEOUT', 0.35), mock.patch.object(import_look, 'BODY_TIMEOUT', 5.0):
            scope = self.ask(server, '/api/import/info', admin=False)[1]
            head = {'albumId': scope['albumId'], 'generation': scope['generation'], 'members': [self.first], 'keepOut': [],
                    'minimum': 1, 'pictures': [{'bytes': len(COPY), 'date': '2024-05-03', 'guess': False}]}
            payload = json.dumps(head).encode() + b'\n' + COPY
            slow = ctx.wrap_socket(socket.create_connection(('127.0.0.1', server.apps.port), timeout=5))
            self.addCleanup(slow.close)
            slow.sendall(
                f'POST {ROUTE} HTTP/1.1\r\n'
                f'Host: 127.0.0.1:{server.apps.port}\r\n'
                f'Authorization: Bearer {key}\r\n'
                f'Content-Type: application/octet-stream\r\n'
                f'Content-Length: {len(payload)}\r\n'
                f'Connection: close\r\n\r\n'.encode('ascii')
            )
            step = max(1, len(payload) // 6)
            for i in range(0, len(payload), step):
                time.sleep(0.12)
                slow.sendall(payload[i:i + step])
            chunks = []
            while part := slow.recv(4096):
                chunks.append(part)
            slow.close()
            raw_resp = b''.join(chunks)
            header_part, _, body_part = raw_resp.partition(b'\r\n\r\n')
            self.assertIn(b' 200 ', header_part)
            self.assertEqual(json.loads(body_part)['answers'], ['family'])

        # 3) Endless trickle past BODY_TIMEOUT is cut off and releases the turn.
        with mock.patch.object(import_look, 'IDLE_TIMEOUT', 0.5), mock.patch.object(import_look, 'BODY_TIMEOUT', 0.4):
            trickler = ctx.wrap_socket(socket.create_connection(('127.0.0.1', server.apps.port), timeout=5))
            self.addCleanup(trickler.close)
            trickler.sendall(
                f'POST {ROUTE} HTTP/1.1\r\n'
                f'Host: 127.0.0.1:{server.apps.port}\r\n'
                f'Authorization: Bearer {key}\r\n'
                f'Content-Type: application/octet-stream\r\n'
                f'Content-Length: 500\r\n\r\n'.encode('ascii')
            )
            stop = threading.Event()
            def trickle():
                for _ in range(30):
                    if stop.wait(0.08):
                        break
                    try:
                        trickler.sendall(b'x')
                    except OSError:
                        break
            sender = threading.Thread(target=trickle, daemon=True)
            sender.start()
            try:
                t1 = time.monotonic()
                got_200 = False
                while time.monotonic() - t1 < 2.0:
                    status, _, _ = self.look(server, other)
                    if status == 200:
                        got_200 = True
                        break
                    time.sleep(0.05)
                self.assertTrue(got_200, 'trickling caller held import_look turn past BODY_TIMEOUT')
            finally:
                stop.set()
                trickler.close()
                sender.join(timeout=2)

    def test_the_limit_of_a_day(self):
        server, key = self.ready()
        with mock.patch.object(import_look, 'DAY', 3):
            self.assertEqual(self.look(server, key, COPY, COPY)[1]['left'], 1)
            status, answer, wait = self.look(server, key, COPY, COPY)
            self.assertEqual((status, answer['code'], len(self.given)), (429, 'limit', 1))
            self.assertTrue(23 * 3600 <= int(wait) <= 24 * 3600 + 1)
            self.assertEqual(self.look(server, key)[0], 200)
            _, other = self.joined(server, self.second)
            self.assertEqual(self.look(server, other)[0], 200, 'each computer has its own')
            clock = time.monotonic()
            with mock.patch.object(import_look.time, 'monotonic', lambda: clock + 24 * 3600):
                self.assertEqual(self.look(server, key, COPY, COPY, COPY)[1]['left'], 0)

    def test_a_reader_that_fails(self):
        server, key = self.ready()

        def broken():
            raise RuntimeError('a private word')
        self.during = broken
        status, answer, wait = self.look(server, key)
        self.assertEqual((status, answer['code'], wait), (503, 'reader', str(import_look.BROKEN)))
        self.assertNotIn('private', json.dumps(answer))
        self.assertEqual(server.apps.looks.left(self.ident), import_look.DAY)

    def test_the_examples_are_looked_up_again_only_after_a_change(self):
        server, key = self.ready()
        with mock.patch.object(people_look, 'faces', side_effect=lambda admin: {self.first: [None] * 10}) as read:
            for _ in range(3):
                self.look(server, key)
            self.assertEqual(read.call_count, 1)
            with contextlib.closing(server.store.connect()) as db, db:
                db.execute("INSERT INTO person_birthday(member,born) VALUES(?,'1985-03-01')", (self.first,))
            self.look(server, key)
            self.assertEqual(read.call_count, 2)

    def test_an_album_without_the_face_reader_starts(self):
        """The reader is an extra: without it there is no recognition folder, neither for the package nor for the single files."""
        album = Path(__file__).resolve().parent
        hide = f"import sys; sys.path[:0] = [{str(album)!r}, {str(album / 'hosting')!r}]; sys.modules['recognition'] = None; "
        for start in ('from hosting import apps_port', "import runpy; runpy.run_path = None; import apps_port"):
            done = subprocess.run([sys.executable, '-B', '-c', hide + start], capture_output=True, text=True, encoding='utf-8', timeout=60)
            self.assertEqual((done.returncode, done.stderr), (0, ''), start)


for name in dir(test_import_connect.KeyTests):
    if name.startswith('test_') and name not in vars(LookTests):
        setattr(LookTests, name, None)          # they run in test_import_connect.py


if __name__ == '__main__':
    unittest.main()
