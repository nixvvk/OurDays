"""Run a Preview 2 upgrade and recovery drill using only isolated generated data."""
import hashlib
import http.client
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import threading
import zipfile

ROOT = Path(__file__).resolve().parents[1]
BASE = 'a39e373f6f7cf208fbf06e2de7394d58f7209788'


def seed(server):
    import io
    import local_album
    from hosting import uploads, shared_edits
    store = server.uploads
    batch = store.create_import({'source': 'test', 'library': 'made-up'})['id']
    photos = []
    for n, day in [(7, '03'), (22, '24')]:
        name = f'sample-{n}'
        date = '2026-05-' + day + 'T10:00:00'
        content = local_album.picture(n, date, (38.1, -29.8))
        hints = uploads.clean_hints(name + '/made-up', date + 'Z')
        store.receive(batch, name, name + '.jpg', io.BytesIO(content), len(content), hints)
        photos.append({'id': name, 'members': ['ivy'], 'pet': False})
    local_album.wait(lambda: not any(f['status'] in ('queued', 'processing')
                                    for f in store.batch(batch)['files']), 'pictures')
    server.admin.import_finish(batch, {'photos': photos})
    with server.store.connect() as con:
        stamp = shared_edits.now()
        con.execute('INSERT INTO admins VALUES(?,?,?,?,?)',
                    ('tester', 'Tester', shared_edits.hash_password('fictional-test-only'), stamp, stamp))
        ids = ['upload-' + r[0] for r in con.execute('SELECT id FROM upload_files ORDER BY client')]
    server.store.review_add([{'kind': 'document', 'photo': p, 'score': .6} for p in ids], 'drill')
    for photo, action in zip(ids, ['keep', 'hide']):
        server.admin.review_decide('document', [photo], action)


def inspect(code, folder, initial):
    # A fresh Python process releases all database handles before copying a stopped album.
    sys.path.insert(0, str(code))
    import home_album
    server, _ = home_album.build(folder, code / 'fixtures/lantern-bay-family.json', port=0,
                                 this_computer_only=True,
                                 document_check=lambda _: {'suspected': False, 'reason': ''})
    worker = threading.Thread(target=server.serve_forever, daemon=True)
    worker.start()
    try:
        if initial:
            seed(server)
        conn = http.client.HTTPConnection('127.0.0.1', server.server_port, timeout=30)
        try:
            for path in ('/api/health', '/api/library', '/', '/admin.html', '/tv.html'):
                conn.request('GET', path)
                response = conn.getresponse()
                body = response.read()
                if response.status != 200 or not body:
                    raise RuntimeError('Unavailable album route')
                if path == '/api/health' and not json.loads(body)['ok']:
                    raise RuntimeError('Unhealthy album')
                if path == '/api/library':
                    library = json.loads(body)
        finally:
            conn.close()
        with server.store.connect() as con:
            if con.execute('pragma integrity_check').fetchall()[0][0] != 'ok':
                raise RuntimeError('Database integrity failed')
            decisions = sorted(tuple(r) for r in con.execute('SELECT photo,state FROM review_items'))
            accounts = [tuple(r) for r in con.execute('SELECT key,hash FROM admins')]
            files = sorted(tuple(r) for r in con.execute('SELECT id,sha,status FROM upload_files'))
            schema = con.execute('pragma user_version').fetchone()[0]
        if (len(files) != 2 or len(accounts) != 1 or sorted(r[1] for r in decisions) != ['hidden', 'kept']
                or library['totalPhotos'] != 1):
            raise RuntimeError('Unexpected fixture state')
        for ident, expected, _ in files:
            if hashlib.sha256(server.uploads.original(ident).read_bytes()).hexdigest() != expected:
                raise RuntimeError('Original changed')
        fingerprint = hashlib.sha256(json.dumps([decisions, accounts, files]).encode()).hexdigest()
        return [schema, library['totalPhotos'], library['totalEvents'], fingerprint]
    finally:
        server.shutdown()
        worker.join()
        server.server_close()
        server.uploads.close()


def run(code, folder, initial=False):
    wrapper = ('import runpy,sys,json,pathlib; '
               'fn=runpy.run_path(sys.argv[1])["inspect"]; '
               'print(json.dumps(fn(pathlib.Path(sys.argv[2]),pathlib.Path(sys.argv[3]),sys.argv[4]=="seed")))')
    result = subprocess.run([sys.executable, '-I', '-B', '-c', wrapper, str(Path(__file__).resolve()),
                             str(code), str(folder), 'seed' if initial else 'check'],
                            capture_output=True, timeout=180, check=True)
    return json.loads(result.stdout)


def drill(root, candidate_code=ROOT / 'album'):
    tag = subprocess.check_output(['git', 'rev-parse', '--verify', 'refs/tags/v0.1.0-preview.2^{commit}'],
                                  cwd=ROOT, text=True).strip()
    if tag != BASE:
        raise RuntimeError('Expected the reviewed public Preview 2 tag')
    bundle = root / 'source.zip'
    subprocess.run(['git', 'archive', '--format=zip', '-o', bundle, tag, 'album'], cwd=ROOT, check=True)
    with zipfile.ZipFile(bundle) as archive:
        archive.extractall(root / 'previous')
    old = root / 'previous' / 'album'
    data, backup = root / 'original', root / 'snapshot'
    before = run(old, data, initial=True)
    shutil.copytree(data, backup)
    candidate = root / 'candidate'
    shutil.copytree(backup, candidate)
    try:
        after = run(candidate_code, candidate)
        if before[1:] != after[1:] or after != run(candidate_code, candidate):
            raise RuntimeError('Upgrade or restart changed album evidence')
    finally:
        # Even a failed startup must leave the pre-upgrade copy usable.
        # Never point the old release at the upgraded database.
        restored = root / 'restored'
        shutil.copytree(backup, restored)
        if run(old, restored) != before:
            raise RuntimeError('The rollback does not match the pre-update album')
        print('Separate rollback matched Preview 2.')
    print(f'Preview 2 → candidate → restart → separate rollback passed. Schema {before[0]} → {after[0]} → {before[0]}.')
    print('Both original hashes, upload IDs, administrator, kept and hidden decisions and visible counts match.')


if __name__ == '__main__':
    with tempfile.TemporaryDirectory() as folder:
        drill(Path(folder))
