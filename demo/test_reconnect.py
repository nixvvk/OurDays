"""J10 against real contract 2 on a disposable loopback album. No personal inputs."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
import http.client
import json
from pathlib import Path
import sys
import tempfile
import threading
import unittest

ALBUM = Path(__file__).resolve().parents[1] / 'album'
sys.path.insert(0, str(ALBUM))
import local_album
from test_uploads import photo_at
from test_import import frame

REV = '2024-06-02T12:00:00Z'


class Meter:
    """Count bytes as the test server reads them, including retries."""
    def __init__(self):
        self.lock = threading.Lock()
        self.images = self.received = self.metadata = 0

    def instrument(self, server):
        meter = self

        class Counted(server.RequestHandlerClass):
            def do_POST(self):
                is_image = self.path.endswith('/files') or self.headers.get_content_type() != 'application/json'
                with meter.lock:
                    if is_image:
                        meter.images += 1
                    else:
                        meter.metadata += 1
                original = self.rfile

                class Body:
                    def read(self, size):
                        data = original.read(size)
                        with meter.lock:
                            meter.received += len(data)
                        return data

                if is_image:
                    self.rfile = Body()
                try:
                    super().do_POST()
                finally:
                    self.rfile = original
        server.RequestHandlerClass = Counted


@contextmanager
def fictional():
    with tempfile.TemporaryDirectory() as root:
        server, _ = local_album.build(root, empty=True, port=0, document_check=lambda _: {'suspected': False})
        meter = Meter()
        meter.instrument(server)
        thread = threading.Thread(target=server.serve_forever)
        thread.start()
        try:
            yield server, meter
        finally:
            server.shutdown()
            server.server_close()
            server.uploads.close()
            thread.join()


def call(server, path, value=None, headers=None):
    con = http.client.HTTPConnection('127.0.0.1', server.server_address[1], timeout=30)
    try:
        if value is not None and headers is None:
            value = json.dumps(value).encode()
            headers = {'Content-Type': 'application/json'}
        con.request('GET' if value is None else 'POST', '/api/' + path, value, headers or {})
        response = con.getresponse()
        data = json.loads(response.read())
        if response.status not in (200, 201, 202):
            raise AssertionError((path, response.status, data))
        return data
    finally:
        con.close()


def stage(server, library, pictures):
    batch = call(server, 'import/batches', {'source': 'apple-photos', 'library': library})['id']
    for asset, image in pictures.items():
        call(server, f'uploads/batches/{batch}/files', image, {
            'Content-Type': 'application/octet-stream', 'X-Upload-Id': asset,
            'X-File-Name': asset + '.jpg', 'X-Source-Id': asset, 'X-Source-Rev': REV})
    def settled():
        rows = server.uploads.batch(batch)['files']
        return all(f['status'] not in ('queued', 'processing') for f in rows)
    local_album.wait(settled, 'synthetic image checks', seconds=30)
    return batch


def finish(server, batch, ids):
    member = call(server, 'import/info')['members'][0]['id']
    return call(server, f'import/batches/{batch}/finish',
                {'photos': [{'id': key, 'members': [member], 'pet': False} for key in ids]})


def drawing(seed):
    return photo_at(seed, f'2023-06-{seed % 27 + 1:02d}T12:00:00')


def source_files():
    return {f'R{n:02}': drawing(n) for n in range(1, 7)} | {
        'R07': drawing(7), 'R08': drawing(8), 'R09': drawing(9), 'R10': drawing(10),
        'R11': drawing(50), 'R12': frame(drawing(2)), 'R13': None}


class Reconnect(unittest.TestCase):
    def test_new_computer(self):
        with fictional() as (server, meter):
            source = source_files()
            original = {f'R{n:02}': drawing(n) for n in range(1, 7)}
            original.update({f'A{n}': drawing(n) for n in range(11, 25)})
            first = stage(server, 'initial', original)
            self.assertEqual(finish(server, first, original)['added'], 20)
            server.uploads.ocr_function = lambda _: {'suspected': True, 'reason': 'Test document'}
            protected = stage(server, 'initial', {'R07': source['R07']})
            self.assertEqual(finish(server, protected, ['R07'])['waiting'], 1)
            self.assertEqual(meter.images, 21)
            self.assertEqual(meter.received, sum(map(len, original.values())) + len(source['R07']))
            self.assertEqual(call(server, 'library')['totalPhotos'], 20)
            start = meter.images, meter.received, meter.metadata
            # Fictional local flags. An offline item still has an ID and revision.
            flags = {'R08': 'device hold', 'R09': 'keep out', 'R10': 'hidden'}
            request = [{'id': key, 'rev': REV} for key in source if key not in flags]
            self.assertEqual((len(source), len(request)), (13, 10))
            for library, expected in [('replacement', []), ('initial', [f'R{n:02}' for n in range(1, 8)])]:
                reply = call(server, 'import/known', {'source': 'apple-photos', 'library': library, 'photos': request})
                self.assertEqual(reply['known'], expected)
            self.assertEqual((meter.images-start[0], meter.received-start[1], meter.metadata-start[2]), (0, 0, 2))
            self.assertEqual(call(server, 'library')['totalPhotos'], 20)
            print('Observed · 13 candidates, 3 local exclusions, 2 metadata calls, 0 image calls, 0 image bytes.')
            print('Observed · 0 records for a new library ID, 7 for the original ID including a hold, 20 visible.')
            self.assertNotIn('updateModes', call(server, 'import/info'),
                             'Exercise the new compare and apply routes before reporting coverage.')
            print('Not available in this build · matching by bytes, adding Pip on R04 and R05, Undo, new-file offer.')

    def test_concurrent_finish(self):
        with fictional() as (server, meter):
            for turn in (0, 1):
                pair = [stage(server, label, {label: drawing(60 + turn)}) for label in ('left', 'right')]
                # Make both HTTP handlers meet before the real finish lock. Exercise
                # each lock order deterministically, without sleeps or a mock result.
                barrier = threading.Barrier(2, timeout=15)
                done = threading.Event()
                original = server.admin.import_finish

                def ordered(batch, payload):
                    barrier.wait()
                    if batch == pair[turn]:
                        try:
                            return original(batch, payload)
                        finally:
                            done.set()
                    if not done.wait(timeout=15):
                        raise TimeoutError('First finish did not return')
                    return original(batch, payload)

                server.admin.import_finish = ordered
                try:
                    with ThreadPoolExecutor(max_workers=2) as pool:
                        futures = [pool.submit(finish, server, b, [key]) for b, key in zip(pair, ('left', 'right'))]
                        replies = [f.result() for f in futures]
                finally:
                    server.admin.import_finish = original
                counts = [(r['added'], r['alreadyInAlbum'], r['waiting'], r['failed']) for r in replies]
                self.assertEqual(sorted(counts), [(0, 1, 0, 0), (1, 0, 0, 0)])
                for b, key, reply in zip(pair, ('left', 'right'), replies):
                    self.assertEqual(finish(server, b, [key]), reply)
                    hints = [{'id': key, 'rev': REV}]
                    self.assertEqual(call(server, 'import/known', {'source': 'apple-photos', 'library': key,
                                                                  'photos': hints})['known'], [key])
                self.assertEqual(call(server, 'library')['totalPhotos'], turn + 1)
            print('Observed · both finish orders, one photo per pair, two stable receipts.')


if __name__ == '__main__':
    unittest.main()
