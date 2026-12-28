#!/usr/bin/env python3
"""Rehearse an album upgrade and recovery drill using only isolated generated data.

    album/.venv/bin/python scripts/rehearse-update.py                  # local Preview 2 -> HEAD drill
    sudo python3 -B scripts/rehearse-update.py --service --from v0.1.0-preview.5   # real Linux service drill
"""
import argparse
import base64
import contextlib
import hashlib
import http.client
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import socket
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
import urllib.parse
import zipfile

ROOT = Path(__file__).resolve().parents[1]
BASE = 'a39e373f6f7cf208fbf06e2de7394d58f7209788'
DRILL_USER = 'ourdays-update-drill'

# Runs inside the staged release Python (which has Pillow) to synthesize 4 distinct JPEGs on 3 far-apart dates.
MAKE_PHOTOS = """
import base64, json, sys
from PIL import Image, ImageDraw
sys.path.insert(0, sys.argv[1])
import local_album
out = {}
specs = [
    ('2022-04-10-a.jpg', '2022-04-10T10:15:00', (80, 145, 205), 0),
    ('2022-04-10-b.jpg', '2022-04-10T11:30:00', (110, 170, 180), 1),
    ('2023-07-15-a.jpg', '2023-07-15T14:20:00', (185, 130, 95), 2),
    ('2024-10-20-a.jpg', '2024-10-20T09:05:00', (120, 165, 115), 3),
]
for name, stamp, bg, seed in specs:
    img = Image.new('RGB', (1200, 900), bg)
    draw = ImageDraw.Draw(img)
    for k in range(8):
        x = 70 + 130 * k
        y = 110 + 70 * ((k * (seed + 2) + seed * 3) % 8)
        draw.ellipse((x, y, x + 95, y + 190), fill=(30 * k, 70 + 35 * seed, 210 - 20 * k))
    out[name] = {'date': stamp, 'bytes': base64.b64encode(local_album.jpeg(img, stamp, None)).decode()}
print(json.dumps(out))
"""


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


def rehearse_reader_tables(root, old_code, candidate_code=ROOT / 'album'):
    """Prove an album that already has readers gets all new CLIP tables on update without re-downloading models."""
    import importlib.util
    import struct
    from types import SimpleNamespace
    from unittest.mock import patch

    def load_mod(name, path):
        spec = importlib.util.spec_from_file_location(name, path)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod

    added = [str(candidate_code), str(candidate_code / 'hosting')]
    for entry in reversed(added):
        if entry not in sys.path:
            sys.path.insert(0, entry)
    setup = load_mod('_rehearse_setup_readers', candidate_code / 'setup_readers.py')
    worker = load_mod('_rehearse_privacy_worker', candidate_code / 'privacy_worker.py')
    screening = load_mod('_rehearse_screening', candidate_code / 'hosting/screening.py')

    area = root / 'reader-update'
    base = area / 'readers'
    base.mkdir(mode=0o700, parents=True, exist_ok=True)
    cache = base / 'downloads'
    cache.mkdir(mode=0o700, exist_ok=True)
    marker = area / 'ourdays-readers.json'

    fixtures = []
    for group, name in (
        ('clip', 'text_model.onnx'),
        ('clip', 'vision_model.onnx'),
        ('clip', 'tokenizer.json'),
        ('face', 'yunet.onnx'),
    ):
        payload = f'rehearsal-{group}-{name}'.encode('utf-8')
        digest = hashlib.sha256(payload).hexdigest()
        (cache / digest).write_bytes(payload)
        fixtures.append((group, name, len(payload), digest, f'https://example.invalid/{name}'))

    digests = [row[3] for row in fixtures]
    old_worker_path = old_code / 'privacy_worker.py'
    old_worker_bytes = (
        old_worker_path.read_bytes()
        if old_worker_path.is_file()
        else b'# pre-update privacy_worker without bare/bare_small tables\n'
    )
    old_key = hashlib.sha256(
        setup.LOCK.read_bytes() + old_worker_bytes
        + str(sys.version_info[:2]).encode('ascii') + ''.join(digests).encode('ascii')
    ).hexdigest()[:16]
    new_key = setup.installation_key(digests)
    if new_key == old_key:
        raise RuntimeError('Reader update rehearsal expected a new installation key when privacy_worker.py changed')

    old_root = base / f'{old_key}-before'
    (old_root / 'clip').mkdir(parents=True)
    (old_root / 'privacy_worker.py').write_bytes(old_worker_bytes)
    (old_root / 'clip/vision_model.onnx').write_bytes(b'rehearsal-clip-vision_model.onnx')
    (old_root / 'clip/prompts.f32').write_bytes(worker.PROMPT_HEADER + b'\0' * (worker.PROMPTS_SIZE - 32))
    (old_root / '.complete').touch()
    marker.write_text(json.dumps({'directory': str(old_root), 'ocr': None, 'ffmpeg': None}), encoding='utf-8')

    old_gate = SimpleNamespace(root=old_root, id_head=None, scene_head=None, bare_head=None)
    if screening.has_scene_head(old_gate) or screening.has_bare_head(old_gate):
        raise RuntimeError('Pre-update reader unexpectedly reported new CLIP tables')

    class _UnitTable:
        def __init__(self, count):
            self._bytes = (struct.pack('<f', 1.0) + b'\0' * ((worker.PROMPT_EMBEDDING_DIM - 1) * 4)) * count

        def astype(self, *_args, **_kwargs):
            return self

        def tobytes(self):
            return self._bytes

    def fake_precompute(cmd, **kwargs):
        idx = cmd.index('--precompute')
        dest = Path(cmd[idx + 1])
        stage = Path(cmd[idx + 2])
        with patch.object(worker, 'verify_models'), \
                patch.object(worker, '_offline_runtime', return_value=None), \
                patch.object(worker, 'encode_prompt_table',
                             side_effect=lambda _m, _o, _n, labels=None: _UnitTable(len(labels or worker.UNIQUE_PROMPTS))), \
                patch.dict(sys.modules, {'numpy': SimpleNamespace()}):
            worker.precompute_prompts(stage, dest)
        return SimpleNamespace(returncode=0)

    expected_tables = ('prompts.f32', *(name for name, _ in worker.OPTIONAL_TABLES))
    with patch.object(setup, 'sources', return_value=fixtures), \
            patch.object(setup, 'packages'), \
            patch.object(setup, 'notice'), \
            patch.object(setup.venv.EnvBuilder, 'create'), \
            patch.object(setup.urllib.request, 'build_opener', side_effect=AssertionError('unexpected download')), \
            patch.object(setup.subprocess, 'run', side_effect=fake_precompute), \
            patch.object(setup.readers, 'probe', return_value=True), \
            patch.object(setup.readers, 'ocr', return_value=None), \
            patch.object(setup.readers, 'video', return_value=None), \
            patch.object(setup.readers, 'guidance'):
        setup.install(base, marker, workers_only=True)

    new_root = Path(json.loads(marker.read_text(encoding='utf-8'))['directory'])
    if new_root == old_root or not new_root.name.startswith(new_key + '-'):
        raise RuntimeError('Reader update did not switch to a fresh reader folder')
    if not (new_root / '.complete').is_file() or (new_root / '.clip-stage').exists():
        raise RuntimeError('Updated reader folder is incomplete or left staging behind')
    clip_files = sorted(p.name for p in (new_root / 'clip').iterdir())
    if clip_files != sorted(['vision_model.onnx', *expected_tables]):
        raise RuntimeError(f'Updated reader CLIP files mismatch: {clip_files}')
    worker.verify_prompts_file(new_root / 'clip/prompts.f32')
    for name, labels in worker.OPTIONAL_TABLES:
        worker.verify_prompts_file(new_root / 'clip' / name, labels)
    new_gate = SimpleNamespace(root=new_root, id_head=None, scene_head=None, bare_head=None)
    if not (screening.has_id_head(new_gate) and screening.has_scene_head(new_gate) and screening.has_bare_head(new_gate)):
        raise RuntimeError('Updated reader gate did not detect all new CLIP heads')
    if not (old_root / '.complete').is_file():
        raise RuntimeError('Previous reader folder was modified during update')
    return sorted(expected_tables)


def drill(root, candidate_code=ROOT / 'album', from_tag='v0.1.0-preview.2'):
    tag = subprocess.check_output(['git', 'rev-parse', '--verify', f'refs/tags/{from_tag}^{{commit}}'],
                                  cwd=ROOT, text=True).strip()
    if from_tag == 'v0.1.0-preview.2' and tag != BASE:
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
        print(f'Separate rollback matched {from_tag}.')
    tables = rehearse_reader_tables(root, old, candidate_code)
    print(f'{from_tag} -> candidate -> restart -> separate rollback passed. Schema {before[0]} -> {after[0]} -> {before[0]}.')
    print('Both original hashes, upload IDs, administrator, kept and hidden decisions and visible counts match.')
    print(f'Reader update built all {len(tables)} CLIP prompt tables ({", ".join(tables)}) without re-downloading cached models.')


# --- Real-service Linux rehearsal (--service --from TAG) -----------------------------------------------------------

def say(msg):
    print(f'[{time.strftime("%H:%M:%S")}] {msg}', flush=True)


def expect(ok, msg):
    if not ok:
        raise RuntimeError(msg)


def dir_bytes(path):
    if not path.exists():
        return 0
    total = 0
    for root, _, files in os.walk(path, followlinks=False):
        for name in files:
            p = Path(root) / name
            if not p.is_symlink():
                with contextlib.suppress(OSError):
                    total += p.stat().st_size
    return total


def fmt_mib(num_bytes):
    return f'{num_bytes / (1024 * 1024):.1f} MiB ({num_bytes:,} bytes)'


def hash_tree(folder):
    if not folder.exists():
        return {}
    return {
        p.relative_to(folder).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(folder.rglob('*'))
        if p.is_file() and not p.is_symlink()
    }


def db_schema(db_path):
    with contextlib.closing(sqlite3.connect(f'file:{db_path}?mode=ro', uri=True)) as con:
        return con.execute('PRAGMA user_version').fetchone()[0]


def run_as_user(user, home, cmd, *, cwd=None, stdin_text=None, extra_env=None, timeout=300, check=True):
    env = {
        'HOME': str(home),
        'USER': user,
        'LOGNAME': user,
        'PATH': '/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin',
        'LANG': 'C.UTF-8',
        **(extra_env or {}),
    }
    full = ['sudo', '-u', user, 'env', '-i', *(f'{k}={v}' for k, v in env.items()), *cmd]
    res = subprocess.run(full, cwd=cwd, input=stdin_text, text=True, capture_output=True, timeout=timeout)
    if check and res.returncode != 0:
        raise RuntimeError(f'Command as {user} failed ({res.returncode}): {" ".join(cmd)}\nSTDOUT:\n{res.stdout}\nSTDERR:\n{res.stderr}')
    return res


def check_old_release_opens(user, home, python, release, folder, port, password, wanted):
    """Start the old release on a copy of the updated album and compare what it shows. `timeout` ends it."""
    old = subprocess.Popen(
        ['sudo', '-u', user, 'env', '-i', f'HOME={home}', f'USER={user}', 'PATH=/usr/bin:/bin', 'LANG=C.UTF-8', 'timeout', '45',
         python, '-B', str(release / 'album/home_album.py'), '--folder', str(folder), '--port', str(port), '--this-computer-only'],
        cwd=home, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        client, deadline = AlbumClient(port), time.monotonic() + 30
        while True:
            try:
                client.json('/api/admin/login', {'name': 'Demo', 'password': password})
                break
            except Exception:
                expect(old.poll() is None and time.monotonic() < deadline, 'The old release did not open the updated album')
                time.sleep(0.5)
        shown = client.snapshot(folder)
        for key in ('totalPhotos', 'totalEvents', 'favourites', 'hidden', 'originals', 'images'):
            expect(shown[key] == wanted[key], f'The old release shows another {key}: {shown[key]} != {wanted[key]}')
    finally:
        old.wait(timeout=60)


class AlbumClient:
    """Minimal loopback HTTP client with a browser-style multi-cookie jar."""

    def __init__(self, port):
        self.port = port
        self.cookies = {}

    def cookie_header(self):
        return '; '.join(f'{k}={v}' for k, v in self.cookies.items() if v)

    def raw(self, path, *, method=None, body=None, headers=None, send_cookies=True, timeout=30):
        hdrs = {'Host': f'127.0.0.1:{self.port}', **(headers or {})}
        if send_cookies and self.cookies:
            hdrs['Cookie'] = self.cookie_header()
        if isinstance(body, (dict, list)):
            body = json.dumps(body).encode('utf-8')
            hdrs.setdefault('Content-Type', 'application/json')
        if body is not None:
            hdrs.setdefault('Origin', f'http://127.0.0.1:{self.port}')
        conn = http.client.HTTPConnection('127.0.0.1', self.port, timeout=timeout)
        with contextlib.closing(conn):
            conn.request(method or ('GET' if body is None else 'POST'), path, body=body, headers=hdrs)
            resp = conn.getresponse()
            data = resp.read()
            if send_cookies:
                for line in resp.headers.get_all('Set-Cookie') or []:
                    k, v = line.split(';', 1)[0].split('=', 1)
                    if v:
                        self.cookies[k] = v
                    else:
                        self.cookies.pop(k, None)
            return resp.status, data, resp.headers

    def json(self, path, payload=None, *, expected=(200,), **kw):
        status, data, _ = self.raw(path, body=payload, **kw)
        expect(status in expected, f'{path} returned {status}: {data[:400].decode("utf-8", "replace")}')
        return json.loads(data)

    def all_events(self):
        lib = self.json('/api/library')
        events = []
        for yr in lib['years']:
            events.extend(self.json(yr['url'])['events'])
        return lib, events

    def snapshot(self, album_dir):
        lib, events = self.all_events()
        ev_summary = [
            {
                'id': ev['id'],
                'title': ev.get('title', ''),
                'photos': [
                    {'id': p['id'], 'people': sorted(p.get('people') or []), 'media': p.get('media', 'photo')}
                    for p in ev.get('photos', [])
                ],
            }
            for ev in sorted(events, key=lambda e: e['id'])
        ]
        favs = self.json('/api/favourites')
        hidden = self.json('/api/admin/hidden')['years']
        return {
            'totalPhotos': lib['totalPhotos'],
            'totalEvents': lib['totalEvents'],
            'events': ev_summary,
            'favourites': favs,
            'hidden': hidden,
            'originals': hash_tree(album_dir / 'uploads/originals'),
            'images': hash_tree(album_dir / 'uploads/images'),
        }


def probe_downtime(port, stop_event, stats):
    """Poll /api/health every 100 ms while `album-service.py update` runs."""
    first_down = None
    last_down = None
    down_polls = 0
    saw_503 = 0
    saw_refused = 0
    while not stop_event.is_set():
        now = time.monotonic()
        ok = False
        try:
            conn = http.client.HTTPConnection('127.0.0.1', port, timeout=1.0)
            with contextlib.closing(conn):
                conn.request('GET', '/api/health')
                status = conn.getresponse().status
                if status == 200:
                    ok = True
                elif status == 503:
                    saw_503 += 1
        except (OSError, http.client.HTTPException):
            saw_refused += 1
        if not ok:
            if first_down is None:
                first_down = now
            last_down = now
            down_polls += 1
        elif first_down is not None and stats.get('recovered_at') is None:
            stats['recovered_at'] = now
        time.sleep(0.1)
    stats.update(
        first_down=first_down,
        last_down=last_down,
        down_polls=down_polls,
        saw_503=saw_503,
        saw_refused=saw_refused,
    )


def run_service_drill(from_tag):
    """Run the 5-step real Linux album-service.py update and rollback rehearsal."""
    expect(sys.platform.startswith('linux') and os.geteuid() == 0, 'Run --service as root (sudo) on Linux')
    import pwd      # Windows has no such module, and its tests use seed() of this file
    expect(shutil.which('ffmpeg') is None, 'FFmpeg must not be installed before Step 3 (remove it first)')

    target_sha = subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=ROOT, text=True).strip()
    old_sha = subprocess.check_output(['git', 'rev-parse', '--verify', f'refs/tags/{from_tag}^{{commit}}'], cwd=ROOT, text=True).strip()
    say(f'Rehearsing real service update: {from_tag} ({old_sha[:8]}) -> HEAD ({target_sha[:8]})')

    user = DRILL_USER
    subprocess.run(['userdel', '-r', user], capture_output=True)
    subprocess.run(['useradd', '-m', '-s', '/bin/bash', user], check=True)
    info = pwd.getpwnam(user)
    home = Path(info.pw_dir)
    checkout = home / 'OurDays'
    album_dir = home / 'OurDaysAlbum'
    service_dir = home / '.ourdays-service'
    readers_dir = home / '.ourdays-readers'
    backup_dir = home / 'OurDaysBackup'
    password = 'made-up-update-drill-' + secrets.token_hex(6)

    with contextlib.closing(socket.socket()) as sock:
        sock.bind(('127.0.0.1', 0))
        port = sock.getsockname()[1]

    cli = ['/usr/bin/python3', '-B', str(checkout / 'scripts/album-service.py')]
    client = AlbumClient(port)

    try:
        # Prepare headless user checkout + linger
        subprocess.run(['git', 'clone', '--no-hardlinks', str(ROOT), str(checkout)], check=True, stdout=subprocess.DEVNULL)
        subprocess.run(['git', '-C', str(checkout), 'config', 'user.name', 'Drill'], check=True)
        subprocess.run(['git', '-C', str(checkout), 'config', 'user.email', 'drill-local'], check=True)
        subprocess.run(['chown', '-R', f'{user}:{user}', str(checkout)], check=True)
        subprocess.run(['loginctl', 'enable-linger', user], check=True)
        bus = Path(f'/run/user/{info.pw_uid}/bus')
        deadline = time.monotonic() + 20
        while time.monotonic() < deadline and not bus.is_socket():
            time.sleep(0.25)
        expect(bus.is_socket(), f'User service manager socket {bus} did not appear')

        # --- STEP 1: Install from_tag, add photos + edits + backup ---
        say(f'=== Step 1: Install {from_tag} with --boot --manual-readers on port {port} ===')
        run_as_user(user, home, ['git', 'checkout', '--detach', from_tag], cwd=checkout)
        run_as_user(
            user, home,
            [*cli, 'install', '--boot', '--manual-readers', '--port', str(port), '--admin', 'Demo', '--password-stdin',
             '--family', str(checkout / 'album/fixtures/lantern-bay-family.json')],
            cwd=checkout, stdin_text=password + '\n', timeout=300,
        )
        run_as_user(user, home, [*cli, 'status'], cwd=checkout, timeout=30)
        old_release = json.loads((service_dir / 'job.json').read_text(encoding='utf-8'))['release']
        old_python = json.loads((service_dir / 'releases' / old_release / 'python.json').read_text(encoding='utf-8'))
        schema_before = db_schema(album_dir / 'album.sqlite3')
        say(f'Installed {from_tag} (release {old_release}, schema {schema_before})')

        # Sign in on the older release and keep cookie jar across update
        client.json('/api/admin/login', {'name': 'Demo', 'password': password})
        cookie_44 = dict(client.cookies)
        say(f'Signed in on {from_tag}; cookies set: {sorted(cookie_44.keys())}')

        # Synthesize 4 distinct JPEGs using staged Pillow Python and upload them
        raw_photos = json.loads(subprocess.check_output(
            [old_python, '-B', '-c', MAKE_PHOTOS, str(checkout / 'album')], text=True,
        ))
        batch_id = client.json('/api/import/batches', {'source': 'rehearsal', 'library': 'drill'}, expected=(201,))['id']
        finish_photos = []
        for idx, (fname, spec) in enumerate(sorted(raw_photos.items())):
            content = base64.b64decode(spec['bytes'])
            cid = f'p-{idx}'
            client.json(
                f'/api/uploads/batches/{batch_id}/files',
                content,
                headers={
                    'Content-Type': 'application/octet-stream',
                    'X-Upload-Id': cid,
                    'X-File-Name': urllib.parse.quote(fname),
                },
                expected=(200, 202),
            )
            finish_photos.append({'id': cid, 'members': ['ivy'], 'pet': False})
        deadline = time.monotonic() + 60
        while time.monotonic() < deadline:
            files = client.json(f'/api/uploads/batches/{batch_id}')['files']
            if all(f['status'] not in ('queued', 'processing') for f in files):
                break
            time.sleep(0.5)
        expect(all(f['status'] == 'ready' for f in files), f'Not all photos ready: {files}')
        fin = client.json(f'/api/import/batches/{batch_id}/finish', {'photos': finish_photos})
        expect(fin['added'] == 4, f'Expected 4 photos added, got {fin}')

        # Family edits: hide one, heart one, change title, name a person
        lib, events = client.all_events()
        events = sorted(events, key=lambda e: e['start'])
        expect(len(events) == 3 and lib['totalPhotos'] == 4, f'Expected 4 photos in 3 events, got {lib["totalPhotos"]} in {len(events)}')

        # 1a. Hide first photo in event 0 (which has 2 photos)
        ev0 = events[0]
        hidden_photo = ev0['photos'][0]
        client.json(f'/api/admin/events/{ev0["id"]}', {'revision': ev0.get('revision', 0), 'hiddenPhotos': [hidden_photo['id']]})
        status_hidden, _, _ = client.raw(hidden_photo['src'], send_cookies=False)
        expect(status_hidden == 404, f'Hidden photo still returned {status_hidden} unauthenticated')

        # 1b. Heart the remaining photo in event 0
        hearted_photo = ev0['photos'][1]
        client.json('/api/favourites', {'photo': hearted_photo['id'], 'on': True})

        # 1c. Change title of event 1
        ev1 = events[1]
        client.json(f'/api/admin/events/{ev1["id"]}', {'revision': ev1.get('revision', 0), 'title': 'Summer Lighthouse'})

        # 1d. Name a second person ("kit") on the photo in event 2
        ev2 = events[2]
        named_photo = ev2['photos'][0]
        raw_upload_id = named_photo['id'].removeprefix('upload-')
        people_res = client.json('/api/uploads/people', {'photos': [{'id': raw_upload_id, 'members': ['kit']}]})
        expect(people_res.get('changed') == 1, f'Naming person failed: {people_res}')

        # 1e. Backup to another folder
        backup_dir.mkdir(mode=0o700)
        os.chown(backup_dir, info.pw_uid, info.pw_gid)
        client.json('/api/admin/backup', {'folder': str(backup_dir)})
        with contextlib.suppress(RuntimeError):
            client.json('/api/admin/backup/run', {}, expected=(200, 202))
        deadline = time.monotonic() + 120
        while time.monotonic() < deadline:
            bstat = client.json('/api/admin/backup')
            last = bstat.get('last') or {}
            if not bstat.get('running') and last.get('at'):
                expect(last.get('ok'), f'Pre-update backup failed: {last}')
                break
            time.sleep(0.5)
        else:
            raise RuntimeError('Pre-update backup did not finish in time')

        before_state = client.snapshot(album_dir)
        expect(before_state['totalPhotos'] == 3 and before_state['totalEvents'] == 3, f'Unexpected state: {before_state}')
        expect(hearted_photo['id'] in before_state['favourites']['photos'], 'Heart missing before update')
        expect(any(e['title'] == 'Summer Lighthouse' for e in before_state['events']), 'Title missing before update')
        named_entry = next(p for e in before_state['events'] for p in e['photos'] if p['id'] == named_photo['id'])
        expect(named_entry['people'] == ['Ivy', 'Kit'], f'Expected [Ivy, Kit], got {named_entry}')
        space_before_svc = dir_bytes(service_dir)
        space_before_rdr = dir_bytes(readers_dir)
        space_before_alb = dir_bytes(album_dir)
        say(f'Step 1 complete: 3 visible photos (+1 hidden) in 3 events, heart, title, person, backup verified. '
            f'Space: service={fmt_mib(space_before_svc)}, readers={fmt_mib(space_before_rdr)}, album={fmt_mib(space_before_alb)}')

        # --- STEP 2: Update to HEAD via git switch + album-service.py update ---
        say('=== Step 2: Update with git switch + album-service.py update ===')
        run_as_user(user, home, ['git', 'switch', '-c', 'preview-5-candidate', target_sha], cwd=checkout)
        stop_probe = threading.Event()
        probe_stats = {}
        prober = threading.Thread(target=probe_downtime, args=(port, stop_probe, probe_stats), daemon=True)
        prober.start()
        upd_start = time.monotonic()
        try:
            upd_res = run_as_user(user, home, [*cli, 'update'], cwd=checkout, timeout=900)
        finally:
            stop_probe.set()
            prober.join(timeout=5)
        upd_total = time.monotonic() - upd_start
        for line in (upd_res.stdout + '\n' + upd_res.stderr).splitlines():
            if line.strip():
                say(f'  [update] {line}')

        ext_down = (
            (probe_stats['recovered_at'] - probe_stats['first_down'])
            if probe_stats.get('first_down') and probe_stats.get('recovered_at')
            else ((probe_stats['last_down'] - probe_stats['first_down']) if probe_stats.get('first_down') else 0.0)
        )
        space_after_svc = dir_bytes(service_dir)
        space_after_rdr = dir_bytes(readers_dir)
        space_after_alb = dir_bytes(album_dir)
        schema_after = db_schema(album_dir / 'album.sqlite3')
        say(f'Update finished in {upd_total:.1f} s; external unanswered window={ext_down:.2f} s '
            f'(503s={probe_stats.get("saw_503", 0)}, refused={probe_stats.get("saw_refused", 0)}); schema {schema_before} -> {schema_after}')
        say(f'Space after update: service={fmt_mib(space_after_svc)} (+{fmt_mib(space_after_svc - space_before_svc)}), '
            f'readers={fmt_mib(space_after_rdr)} (+{fmt_mib(space_after_rdr - space_before_rdr)}), '
            f'album={fmt_mib(space_after_alb)}')

        run_as_user(user, home, [*cli, 'status'], cwd=checkout, timeout=30)

        # When readers are installed (non-manual), confirm the updated release points at a reader with all new CLIP tables.
        new_release = json.loads((service_dir / 'job.json').read_text(encoding='utf-8'))['release']
        new_marker = service_dir / 'releases' / new_release / 'runtime/ourdays-readers.json'
        if new_marker.is_file():
            active_reader = Path(json.loads(new_marker.read_text(encoding='utf-8'))['directory'])
            expected = ('prompts.f32', 'pets.f32', 'id_card.f32', 'outdoor.f32',
                        'private_scene.f32', 'bare.f32', 'bare_small.f32')
            missing_tables = [t for t in expected if not (active_reader / 'clip' / t).is_file()]
            expect(not missing_tables, f'Updated reader missing CLIP tables: {missing_tables}')
            say(f'Confirmed updated reader has all {len(expected)} CLIP prompt tables.')

        # Administrator must STILL be signed in with the cookie of the older release!
        sess = client.json('/api/admin/session')
        expect(sess.get('authenticated') is True and sess.get('name') == 'Demo',
               f'Administrator lost sign-in across update: {sess}')
        say(f'The sign-in of {from_tag} survived the update.')

        # Pages and TV page open
        for route in ('/', '/admin.html', '/tv.html', '/upload.html', '/api/health'):
            st, body, _ = client.raw(route)
            expect(st == 200 and len(body) > 0, f'{route} returned {st} after update')

        # Every photo, original, heart, title, person name, and hidden photo must match
        after_state = client.snapshot(album_dir)
        for key in ('totalPhotos', 'totalEvents', 'events', 'favourites', 'hidden', 'originals', 'images'):
            expect(after_state[key] == before_state[key], f'After update mismatch in {key}: {after_state[key]} != {before_state[key]}')
        st_h, _, _ = client.raw(hidden_photo['src'], send_cookies=False)
        expect(st_h == 404, f'Hidden photo opened unauthenticated after update ({st_h})')
        say('Step 2 complete: all data, originals, heart, title, person name, hidden photo and admin session intact.')

        # --- STEP 3: Videos after update (Off without FFmpeg -> install FFmpeg -> restart -> send & play film) ---
        say('=== Step 3: Videos without FFmpeg -> install FFmpeg -> restart -> upload & play ===')
        ready_before = client.json('/api/admin/ready')['points']
        say(f'Readiness before FFmpeg: {json.dumps(ready_before)}')
        vid_pt_before = next((p for p in ready_before if p['id'] == 'videos'), None)
        expect(vid_pt_before is not None and vid_pt_before.get('state') == 'off' and 'FFmpeg' in (vid_pt_before.get('reason') or ''),
               f'Expected videos=off with FFmpeg reason, got {vid_pt_before}')

        say('Installing FFmpeg via apt-get...')
        subprocess.run(['apt-get', 'update'], check=True, stdout=subprocess.DEVNULL)
        subprocess.run(['apt-get', 'install', '-y', 'ffmpeg'], check=True, stdout=subprocess.DEVNULL)

        # Restart the service via album-service.py stop + start (tests whether restart alone picks up FFmpeg!)
        run_as_user(user, home, [*cli, 'stop'], cwd=checkout, timeout=60)
        run_as_user(user, home, [*cli, 'start'], cwd=checkout, timeout=60)
        run_as_user(user, home, [*cli, 'status'], cwd=checkout, timeout=30)

        ready_after = client.json('/api/admin/ready')['points']
        say(f'Readiness after FFmpeg + restart (no extra update): {json.dumps(ready_after)}')
        vid_pt_after = next((p for p in ready_after if p['id'] == 'videos'), None)
        expect(vid_pt_after is not None and vid_pt_after.get('state') == 'done',
               f'Expected videos=done after installing FFmpeg and restarting, got {vid_pt_after}')

        # Generate a real 2-second invented MP4 clip and upload via v2 video import API
        with tempfile.TemporaryDirectory(prefix='ourdays-film-') as film_tmp:
            clip_path = Path(film_tmp) / 'seaside-clip.mp4'
            subprocess.run([
                'ffmpeg', '-v', 'error', '-y',
                '-f', 'lavfi', '-i', 'gradients=size=640x360:speed=0.01:c0=0x6f8fa8:c1=0x8fa87f:rate=24',
                '-f', 'lavfi', '-i', 'sine=frequency=440',
                '-t', '2', '-c:v', 'libx264', '-pix_fmt', 'yuv420p', '-c:a', 'aac',
                '-movflags', '+faststart', str(clip_path),
            ], check=True)
            clip_bytes = clip_path.read_bytes()
        vbatch = client.json('/api/import/batches', {'source': 'rehearsal', 'library': 'drill', 'media': 'video'}, expected=(201,))['id']
        vstart = client.json(f'/api/import/batches/{vbatch}/videos', {
            'client': 'clip-1', 'name': 'seaside-clip.mp4', 'size': len(clip_bytes),
            'sha256': hashlib.sha256(clip_bytes).hexdigest(),
            'taken': '2025-06-15T14:00:00Z', 'seconds': 2.0,
        }, expected=(201,))
        vid = vstart['video']
        client.json(
            f'/api/import/batches/{vbatch}/videos/{vid}/bytes',
            clip_bytes,
            headers={
                'Content-Type': 'application/octet-stream',
                'Content-Range': f'bytes 0-{len(clip_bytes) - 1}/{len(clip_bytes)}',
            },
            expected=(202,),
        )
        deadline = time.monotonic() + 180
        while time.monotonic() < deadline:
            vfiles = client.json(f'/api/uploads/batches/{vbatch}')['files']
            if vfiles and vfiles[0]['status'] not in ('receiving', 'received', 'queued', 'processing'):
                break
            time.sleep(1.0)
        expect(vfiles and vfiles[0]['status'] == 'ready', f'Uploaded video did not become ready: {vfiles}')
        vfin = client.json(f'/api/import/batches/{vbatch}/finish', {'photos': [{'id': 'clip-1', 'members': ['ivy'], 'pet': False}]})
        expect(vfin['added'] == 1, f'Expected 1 video added, got {vfin}')

        _, p5_events = client.all_events()
        vid_items = [p for e in p5_events for p in e['photos'] if p.get('media') == 'video']
        expect(len(vid_items) == 1, f'Expected 1 playable video in library, got {vid_items}')
        play_url = vid_items[0]['play']
        st_play, play_bytes, _ = client.raw(play_url, send_cookies=False)
        expect(st_play == 200 and b'ftyp' in play_bytes[:64], f'Playable video check failed: status={st_play}, len={len(play_bytes)}')
        st_rng, rng_bytes, _ = client.raw(play_url, headers={'Range': 'bytes=0-1023'}, send_cookies=False)
        expect(st_rng == 206 and len(rng_bytes) == 1024, f'Range playback check failed: status={st_rng}, len={len(rng_bytes)}')
        st_thumb, thumb_bytes, _ = client.raw(vid_items[0]['thumb'], send_cookies=False)
        expect(st_thumb == 200 and thumb_bytes.startswith(b'\xff\xd8'), f'Video poster thumb failed: status={st_thumb}')
        say(f'Step 3 complete: video uploaded, transcoded ({len(play_bytes):,} bytes MP4), plays (200 + 206 Range) and poster OK.')

        # --- STEP 4: An update that fails -> previous release answers again with all data ---
        say('=== Step 4: Failed update (broken home_album.py) -> automatic rollback ===')
        p5_before_fail = client.snapshot(album_dir)
        run_as_user(user, home, ['git', 'switch', '-c', 'broken-update-drill'], cwd=checkout)
        ha_path = checkout / 'album/home_album.py'
        ha_path.write_text(ha_path.read_text(encoding='utf-8') + '\nraise RuntimeError("rehearsal-broken-candidate")\n', encoding='utf-8')
        run_as_user(user, home, ['git', 'commit', '-am', 'Intentional broken update for rehearsal'], cwd=checkout)

        fail_res = run_as_user(user, home, [*cli, 'update'], cwd=checkout, timeout=300, check=False)
        expect(fail_res.returncode != 0, 'Broken update unexpectedly succeeded!')
        fail_out = (fail_res.stdout + '\n' + fail_res.stderr).strip()
        say(f'Failed update exited {fail_res.returncode}: {fail_out.splitlines()[-1] if fail_out else ""}')
        expect('Previous album restored' in fail_out or 'повернуто' in fail_out, f'Missing rollback confirmation: {fail_out}')

        run_as_user(user, home, [*cli, 'status'], cwd=checkout, timeout=30)
        p5_after_fail = client.snapshot(album_dir)
        for key in ('totalPhotos', 'totalEvents', 'events', 'favourites', 'hidden', 'originals', 'images'):
            expect(p5_after_fail[key] == p5_before_fail[key], f'After failed update mismatch in {key}')
        st_play2, _, _ = client.raw(play_url, send_cookies=False)
        expect(st_play2 == 200, f'Video stopped playing after failed-update rollback ({st_play2})')
        run_as_user(user, home, ['git', 'switch', 'preview-5-candidate'], cwd=checkout)
        say('Step 4 complete: failed update rolled back cleanly; previous Preview 5 album and video still answer.')

        # --- STEP 5: Way back to the older release after a week with the new one ---
        say(f'=== Step 5: Way back to {from_tag} (schema {schema_before} -> {schema_after}, restore pre-update backup) ===')
        run_as_user(user, home, [*cli, 'stop'], cwd=checkout, timeout=60)

        # 5a. With a newer schema the old release refuses the database in plain words and changes nothing.
        # With the same schema it opens the album and shows the same photos.
        probe_dir = home / 'OurDaysAlbum-p5-probe'
        shutil.copytree(album_dir, probe_dir)
        subprocess.run(['chown', '-R', f'{user}:{user}', str(probe_dir)], check=True)
        db_probe = probe_dir / 'album.sqlite3'
        db_hash_before = hashlib.sha256(db_probe.read_bytes()).hexdigest()
        with contextlib.closing(socket.socket()) as sock:
            sock.bind(('127.0.0.1', 0))
            spare_port = sock.getsockname()[1]
        if schema_after == schema_before:
            check_old_release_opens(user, home, old_python, service_dir / 'releases' / old_release, probe_dir, spare_port,
                                    password, p5_after_fail)
            say(f'Confirmed {from_tag} opens the album of the new release (schema {schema_after}) with the same photos')
        else:
            refuse_res = run_as_user(
                user, home,
                [old_python, '-B', str(service_dir / 'releases' / old_release / 'album/home_album.py'),
                 '--folder', str(probe_dir), '--port', str(spare_port), '--this-computer-only'],
                cwd=home, timeout=60, check=False,
            )
            refuse_text = (refuse_res.stdout + '\n' + refuse_res.stderr).strip()
            expect(refuse_res.returncode != 0, f'{from_tag} unexpectedly opened schema {schema_after} database!')
            expect(f'Unsupported album database version {schema_after}' in refuse_text
                   and f'supports up to {schema_before}' in refuse_text,
                   f'Unexpected refusal text from {from_tag}: {refuse_text}')
            db_hash_after = hashlib.sha256(db_probe.read_bytes()).hexdigest()
            expect(db_hash_after == db_hash_before, f'{from_tag} modified the schema {schema_after} database file!')
            say(f'Confirmed {from_tag} refused schema {schema_after} unchanged: {refuse_text.splitlines()[-1]}')

        # 5b. Follow docs/Home-service.md#restore-a-backup word by word to restore pre-update backup into the older release
        run_as_user(user, home, [*cli, 'remove'], cwd=checkout, timeout=60)
        service_dir.rename(home / '.ourdays-service.preview5')
        album_dir.rename(home / 'OurDaysAlbum.preview5')
        run_as_user(user, home, ['git', 'switch', '--detach', from_tag], cwd=checkout)
        # Older releases' album-service.py probes the port without SO_REUSEADDR, so wait out kernel TIME_WAIT (~60 s).
        tw_start = time.monotonic()
        tw_deadline = tw_start + 75
        while time.monotonic() < tw_deadline:
            with contextlib.closing(socket.socket()) as probe:
                try:
                    probe.bind(('127.0.0.1', port))
                    break
                except OSError:
                    time.sleep(1.0)
        tw_waited = time.monotonic() - tw_start
        if tw_waited >= 1.0:
            say(f'Waited {tw_waited:.1f} s for kernel TIME_WAIT on port {port} before {from_tag} install --restore')
        restore_res = run_as_user(
            user, home,
            [*cli, 'install', '--boot', '--manual-readers', '--port', str(port), '--restore', str(backup_dir)],
            cwd=checkout, timeout=300,
        )
        for line in (restore_res.stdout + '\n' + restore_res.stderr).splitlines():
            if line.strip():
                say(f'  [restore] {line}')
        run_as_user(user, home, [*cli, 'status'], cwd=checkout, timeout=30)

        schema_restored = db_schema(album_dir / 'album.sqlite3')
        expect(schema_restored == schema_before, f'Expected restored schema {schema_before}, got {schema_restored}')

        # Old sign-in cookie must be rejected after restore; old password signs in cleanly
        st_old_cookie, _, _ = client.raw('/api/admin/hidden')
        expect(st_old_cookie == 401, f'Pre-restore cookie should be 401, got {st_old_cookie}')
        client.cookies.clear()
        client.json('/api/admin/login', {'name': 'Demo', 'password': password})

        restored_state = client.snapshot(album_dir)
        for key in ('totalPhotos', 'totalEvents', 'events', 'favourites', 'hidden', 'originals', 'images'):
            expect(restored_state[key] == before_state[key],
                   f'Restored {from_tag} mismatch in {key}: {restored_state[key]} != {before_state[key]}')
        st_h2, _, _ = client.raw(hidden_photo['src'], send_cookies=False)
        expect(st_h2 == 404, f'Hidden photo opened unauthenticated after restore ({st_h2})')
        restored_videos = [p for e in restored_state['events'] for p in e['photos'] if p.get('media') == 'video']
        expect(len(restored_videos) == 0, 'Post-update Preview 5 video should not be in pre-update backup')
        say(f'Step 5 complete: restored {from_tag} (schema {schema_restored}) matches pre-update state identically; '
            'Preview 5 video added after the backup is absent from the restored album (kept in ~/OurDaysAlbum.preview5).')
        say('ALL 5 STEPS PASSED.')
    finally:
        with contextlib.suppress(Exception):
            run_as_user(user, home, [*cli, 'remove'], cwd=checkout, timeout=60, check=False)
        subprocess.run(['loginctl', 'disable-linger', user], capture_output=True)
        subprocess.run(['userdel', '-r', user], capture_output=True)


def main(argv=None):
    parser = argparse.ArgumentParser(description='Rehearse an Our Days upgrade and rollback.')
    parser.add_argument('--service', action='store_true',
                        help='run the full 5-step real album-service.py update and rollback rehearsal on Linux (requires sudo)')
    parser.add_argument('--from', dest='from_tag', default=None,
                        help='release tag to upgrade from (default: v0.1.0-preview.2 locally, v0.1.0-preview.5 with --service)')
    args = parser.parse_args(argv)
    if args.service:
        run_service_drill(args.from_tag or 'v0.1.0-preview.5')
    else:
        with tempfile.TemporaryDirectory() as folder:
            drill(Path(folder), from_tag=args.from_tag or 'v0.1.0-preview.2')


if __name__ == '__main__':
    main()
