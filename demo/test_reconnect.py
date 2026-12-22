"""J10 against real contract 2 on a disposable loopback album. No personal inputs."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
import hashlib
import http.client
import json
from pathlib import Path
import ssl
import sys
import tempfile
import threading
import unittest

ALBUM = Path(__file__).resolve().parents[1] / 'album'
sys.path.insert(0, str(ALBUM))
import home_album
import home_tls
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
def fictional(https=False):
    with tempfile.TemporaryDirectory() as root:
        server, facts = local_album.build(root, empty=True, port=0, document_check=lambda _: {'suspected': False})
        context = None
        if https:
            server.home_tls = home_tls.prepare(Path(root), '127.0.0.1')[0]
            server.RequestHandlerClass = home_album.home_handler(server.RequestHandlerClass)
            context = ssl.create_default_context(cafile=str(Path(root) / 'https' / 'ca.crt'))
        meter = Meter()
        meter.instrument(server)
        thread = threading.Thread(target=server.serve_forever, args=(.02,))
        thread.start()
        try:
            yield server, meter, facts, context
        finally:
            server.shutdown()
            server.server_close()
            server.uploads.close()
            thread.join()


def call(server, path, value=None, headers=None, context=None, cookie=''):
    scheme = 'https' if context is not None else 'http'
    port = server.server_address[1]
    con = (http.client.HTTPSConnection('127.0.0.1', port, context=context, timeout=30)
           if context is not None else http.client.HTTPConnection('127.0.0.1', port, timeout=30))
    try:
        hdrs = dict(headers or {})
        if value is not None and 'Content-Type' not in hdrs:
            value = json.dumps(value).encode('utf-8')
            hdrs['Content-Type'] = 'application/json'
        if context is not None:
            hdrs.setdefault('Origin', f'{scheme}://127.0.0.1:{port}')
        if cookie:
            hdrs['Cookie'] = cookie
        con.request('GET' if value is None else 'POST', '/api/' + path, value, hdrs)
        response = con.getresponse()
        data = json.loads(response.read().decode('utf-8'))
        set_cookie = response.getheader('Set-Cookie') or ''
        if response.status not in (200, 201, 202):
            raise AssertionError((path, response.status, data))
        return (data, set_cookie.split(';', 1)[0]) if context is not None else data
    finally:
        con.close()


def stage(server, library, pictures, context=None):
    res = call(server, 'import/batches', {'source': 'apple-photos', 'library': library}, context=context)
    batch = (res[0] if context is not None else res)['id']
    for asset, image in pictures.items():
        call(server, f'uploads/batches/{batch}/files', image, {
            'Content-Type': 'application/octet-stream', 'X-Upload-Id': asset,
            'X-File-Name': asset + '.jpg', 'X-Source-Id': asset, 'X-Source-Rev': REV}, context=context)
    def settled():
        rows = server.uploads.batch(batch)['files']
        return all(f['status'] not in ('queued', 'processing') for f in rows)
    local_album.wait(settled, 'synthetic image checks', seconds=30)
    return batch


def finish(server, batch, ids, context=None):
    info_res = call(server, 'import/info', context=context)
    member = (info_res[0] if context is not None else info_res)['members'][0]['id']
    res = call(server, f'import/batches/{batch}/finish',
               {'photos': [{'id': key, 'members': [member], 'pet': False} for key in ids]}, context=context)
    return res[0] if context is not None else res


def drawing(seed):
    return photo_at(seed, f'2023-06-{seed % 27 + 1:02d}T12:00:00')


def source_files():
    return {f'R{n:02}': drawing(n) for n in range(1, 7)} | {
        'R07': drawing(7), 'R08': drawing(8), 'R09': drawing(9), 'R10': drawing(10),
        'R11': drawing(50), 'R12': frame(drawing(2)), 'R13': None}


class Reconnect(unittest.TestCase):
    def test_new_computer(self):
        with fictional(https=True) as (server, meter, facts, context):
            source = source_files()
            original = {f'R{n:02}': drawing(n) for n in range(1, 7)}
            original.update({f'A{n}': drawing(n) for n in range(11, 25)})
            first = stage(server, 'initial', original, context=context)
            self.assertEqual(finish(server, first, original, context=context)['added'], 20)
            server.uploads.ocr_function = lambda _: {'suspected': True, 'reason': 'Test document'}
            protected = stage(server, 'initial', {'R07': source['R07']}, context=context)
            self.assertEqual(finish(server, protected, ['R07'], context=context)['waiting'], 1)
            self.assertEqual(meter.images, 21)
            self.assertEqual(meter.received, sum(map(len, original.values())) + len(source['R07']))
            self.assertEqual(call(server, 'library', context=context)[0]['totalPhotos'], 20)
            start = meter.images, meter.received, meter.metadata
            # Fictional local flags. An offline item still has an ID and revision.
            flags = {'R08': 'device hold', 'R09': 'keep out', 'R10': 'hidden'}
            candidates = [key for key in source if key not in flags]
            request = [{'id': key, 'rev': REV} for key in candidates]
            self.assertEqual((len(source), len(request)), (13, 10))
            for library, expected in [('replacement', []), ('initial', [f'R{n:02}' for n in range(1, 8)])]:
                reply, _ = call(server, 'import/known', {'source': 'apple-photos', 'library': library, 'photos': request}, context=context)
                self.assertEqual(reply['known'], expected)
            self.assertEqual((meter.images - start[0], meter.received - start[1], meter.metadata - start[2]), (0, 0, 2))
            self.assertEqual(call(server, 'library', context=context)[0]['totalPhotos'], 20)
            print('Observed · 13 candidates, 3 local exclusions, 2 metadata calls, 0 image calls, 0 image bytes.')
            print('Observed · 0 records for a new library ID, 7 for the original ID including a hold, 20 visible.')

            info, _ = call(server, 'import/info', context=context)
            if 'updateModes' not in info:
                print('Not available in this build · matching by bytes, adding Pip on R04 and R05, Undo, new-file offer.')
                return

            self.assertEqual(info['updateModes'], ['names', 'exact'])
            _, cookie = call(server, 'admin/login', {'name': facts['admin'], 'password': facts['password']}, context=context)
            self.assertTrue(cookie)
            first_member = info['members'][0]['id']
            pet = {'ref': 'pet-pip', 'kind': 'pet', 'name': 'Pip'}
            photos = []
            for key in candidates:
                row = {'id': key, 'rev': REV, 'members': [first_member, 'pet-pip'] if key in ('R04', 'R05') else [first_member]}
                if source[key] is not None:
                    row['sha'] = hashlib.sha256(source[key]).hexdigest()
                photos.append(row)
            scope = {'albumId': info['albumId'], 'generation': info['generation']}
            preview, _ = call(server, 'admin/import/update/preview', {
                **scope,
                'catalogRevision': info['catalogRevision'],
                'source': 'apple-photos',
                'library': 'replacement',
                'newMembers': [pet],
                'photos': photos,
            }, context=context, cookie=cookie)
            results = preview['results']
            self.assertEqual(len(results), 10)
            by_key = {key: results[i] for i, key in enumerate(candidates)}
            for key in ('R01', 'R02', 'R03', 'R04', 'R05', 'R06'):
                self.assertEqual(by_key[key]['status'], 'add', (key, by_key[key]))
                self.assertTrue(by_key[key]['link'], (key, by_key[key]))
            for key in ('R07', 'R11', 'R12', 'R13'):
                self.assertEqual(by_key[key]['status'], 'unverified', (key, by_key[key]))
            self.assertEqual((meter.images - start[0], meter.received - start[1]), (0, 0))
            print('Observed · B2 preview on direct HTTPS: 6 matches (links + Pip on R04/R05), 4 unverified, 0 image calls, 0 image bytes.')

            if info.get('update') == 1:
                refs = [r['ref'] for r in results if 'ref' in r]
                apply_body = {**scope, 'token': preview['token'], 'refs': refs, 'operation': 'j10-op-1'}
                receipt, _ = call(server, 'admin/import/update/apply', apply_body, context=context, cookie=cookie)
                self.assertEqual((receipt['names'], receipt['links'], receipt['photos']), (2, 6, 6))
                # Retry returns identical receipt without duplicating work.
                retry_receipt, _ = call(server, 'admin/import/update/apply', apply_body, context=context, cookie=cookie)
                self.assertEqual(retry_receipt, receipt)
                history, _ = call(server, 'admin/import/update/history', scope, context=context, cookie=cookie)
                self.assertEqual(len(history['operations']), 1)
                undone, _ = call(server, 'admin/import/update/undo', {**scope, 'operation': 'j10-op-1'}, context=context, cookie=cookie)
                self.assertEqual((undone['names'], undone['links'], undone['undone']), (2, 6, True))
                self.assertEqual((meter.images - start[0], meter.received - start[1]), (0, 0))
                self.assertEqual(call(server, 'library', context=context)[0]['totalPhotos'], 20)
                print('Observed · B3 apply, retry, history, and undo passed with 0 image calls and 0 image bytes.')

    def test_concurrent_finish(self):
        with fictional() as (server, meter, _, _):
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
