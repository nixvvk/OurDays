"""Exercise the actual .NET import engine and the public v2 service on loopback (photos and videos)."""
from contextlib import closing
import contextlib
import datetime
import hashlib
import json
from pathlib import Path
import random
import subprocess
import sys
import tempfile
import threading
import time
from unittest.mock import patch
from urllib.request import build_opener, ProxyHandler

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'album'))
import home_album
from hosting import ffmpeg_tools, import_codes, screening, video_review, videos
from hosting.shared_edits import serve

NOT_A_DOCUMENT = lambda path: {'suspected': False, 'reason': ''}
CALM = dict.fromkeys(screening.FIELDS, 0.0)
TEST_CHUNK = 32 * 1024


class _CalmScreening:
    """Stand-in privacy check matching album/test_video_frames.py so CI needs no ML models."""

    def check(self, path):
        return screening.admission(CALM)

    def close(self):
        pass


def _sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _wait_ready(get):
    for _ in range(200):
        status = get('uploads/status')
        if status['enabled'] and status['indexReady']:
            return
        time.sleep(0.05)
    raise RuntimeError('Upload store did not become ready in time.')


def _make_photo(path, bg, accent):
    image = Image.new('RGB', (160, 120), bg)
    draw = ImageDraw.Draw(image)
    draw.rectangle([20, 20, 140, 100], fill=accent)
    draw.ellipse([50, 35, 110, 85], fill=bg)
    image.save(path, 'JPEG', quality=90)


def _make_video(ffmpeg, path, source, freq, duration, crf):
    subprocess.run([
        ffmpeg, '-v', 'error', '-nostdin', '-y',
        '-f', 'lavfi', '-i', source,
        '-f', 'lavfi', '-i', f'sine=frequency={freq}:duration={duration}',
        '-map_metadata', '-1',
        '-c:v', 'libx264', '-pix_fmt', 'yuv420p', '-crf', str(crf),
        '-c:a', 'aac', '-movflags', '+faststart',
        str(path),
    ], check=True, timeout=120, stdin=subprocess.DEVNULL)


def _write_sidecar(media_path, stamp, lat, lon, names):
    sidecar = {
        'title': media_path.name,
        'photoTakenTime': {'timestamp': str(int(stamp.timestamp()))},
        'geoData': {'latitude': lat, 'longitude': lon},
        'people': [{'name': name} for name in names],
    }
    sidecar_path = media_path.parent / (media_path.name + '.supplemental-metadata.json')
    sidecar_path.write_text(json.dumps(sidecar), encoding='utf-8')


def run_photos(root):
    root.mkdir(parents=True, exist_ok=True)
    folder = root / 'weekend'
    subprocess.run(['node', str(ROOT / 'demo/weekend.mjs'), str(folder)], check=True)
    weekend = json.loads((folder / 'weekend.json').read_text(encoding='utf-8'))
    for i, labels in enumerate([['Iv', 'Kit'], ['Iv']]):
        picture = weekend['photos'][i]
        # The PNG has no embedded capture date. In Pacific daylight time this is still Saturday.
        stamp = datetime.datetime(2026, 9, 6, 6, 55, tzinfo=datetime.timezone.utc)
        sidecar = {
            'photoTakenTime': {'timestamp': str(int(stamp.timestamp()))},
            'geoData': {k: picture[k] for k in ('latitude', 'longitude')},
            'people': [{'name': name} for name in labels],
        }
        (folder / (picture['file'] + '.supplemental-metadata.json')).write_text(json.dumps(sidecar), encoding='utf-8')

    web = root / 'web-photos'
    web.mkdir()
    (web / 'index.html').write_text('<html data-album-url="/manifest.json">', encoding='utf-8')
    (web / 'manifest.json').write_text(json.dumps({'schema': 2, 'years': []}), encoding='utf-8')
    config = json.loads((ROOT / 'album/config/family.example.json').read_text(encoding='utf-8'))
    config['site']['title'] = {'en': 'Paper Coast', 'uk': 'Паперове узбережжя'}
    config['members'] = [
        dict(id=m['id'], name={'en': m['name'], 'uk': m['name']}, kind=m['kind'],
             aliases=[m['name'], *m['aliases']]) for m in weekend['members']
    ]
    (web / 'family-settings.json').write_text(json.dumps(config), encoding='utf-8')
    server = serve(web, root / 'photos.sqlite3', 0, hosts={'127.0.0.1'}, uploads=True)
    server.uploads.available = True
    server.uploads.ocr_function = NOT_A_DOCUMENT
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        port = server.server_address[1]
        opener = build_opener(ProxyHandler({}))

        def get(path):
            with opener.open(f'http://127.0.0.1:{port}/api/{path}', timeout=10) as response:
                return json.load(response)

        _wait_ready(get)
        subprocess.run(['dotnet', 'run', '--no-build', '--project', str(ROOT / 'windows/Checks'),
                        '--', str(port), str(folder)], check=True, timeout=180)
        with closing(server.uploads.connect()) as db:
            rows = db.execute('SELECT id,name,status FROM upload_files').fetchall()
        assert len(rows) == 2 and all(r[2] == 'published' and 'frame' not in r[1] for r in rows)
        assert {server.uploads.original(r[0]).read_bytes() for r in rows} == {
            (folder / f'frame-{n}.png').read_bytes() for n in (1, 4)
        }
        photos = [p for e in get('library/year/2026')['events'] for p in e['photos']]
        assert sorted((p['date'], p['people']) for p in photos) == [
            ('2026-09-05T12:00:00', ['Pip']), ('2026-09-05T23:55:00', ['Ivy'])]
        print('Original files, local dates across UTC midnight, tags, exclusions and duplicate checks verified.')
    finally:
        server.shutdown()
        server.server_close()
        server.uploads.close()
        thread.join(timeout=10)


def run_videos(root):
    root.mkdir(parents=True, exist_ok=True)
    tools = ffmpeg_tools.status()
    if tools['state'] == 'missing' or not tools.get('ffmpeg'):
        raise RuntimeError(f"Real FFmpeg is required for the Windows video service check: {tools}")
    ffmpeg = tools['ffmpeg']

    takeout = root / 'takeout'
    year_dir = takeout / 'Takeout' / 'Google Photos' / 'Photos from 2026'
    year_dir.mkdir(parents=True)
    lat, lon = 38.1, -29.8

    photo1 = year_dir / 'seaside-1.jpg'
    photo2 = year_dir / 'seaside-2.jpg'
    _make_photo(photo1, (70, 140, 210), (235, 190, 90))
    _make_photo(photo2, (60, 160, 110), (220, 100, 90))
    _write_sidecar(photo1, datetime.datetime(2026, 7, 5, 3, 20, tzinfo=datetime.timezone.utc), lat, lon, ['Lia'])
    _write_sidecar(photo2, datetime.datetime(2026, 7, 5, 3, 25, tzinfo=datetime.timezone.utc), lat, lon, ['Lia', 'Mum'])

    included = year_dir / 'seaside-included.mp4'
    kept_out = year_dir / 'seaside-kept-out.mp4'
    unnamed = year_dir / 'seaside-unnamed.mp4'
    _make_video(ffmpeg, included, 'testsrc2=size=320x240:rate=25:duration=3', 440, 3, crf=18)
    _make_video(ffmpeg, kept_out, 'smptebars=size=320x240:rate=15:duration=2', 520, 2, crf=24)
    _make_video(ffmpeg, unnamed, 'testsrc=size=320x240:rate=15:duration=2', 660, 2, crf=24)
    assert included.stat().st_size > TEST_CHUNK * 2, f'included video too small for multi-chunk resume: {included.stat().st_size}'

    _write_sidecar(included, datetime.datetime(2026, 7, 5, 3, 30, tzinfo=datetime.timezone.utc), lat, lon, ['Lia'])
    _write_sidecar(kept_out, datetime.datetime(2026, 7, 5, 3, 32, tzinfo=datetime.timezone.utc), lat, lon, ['Lia', 'Oak'])
    _write_sidecar(unnamed, datetime.datetime(2026, 7, 5, 3, 35, tzinfo=datetime.timezone.utc), lat, lon, [])

    included_bytes = included.read_bytes()
    kept_out_bytes = kept_out.read_bytes()
    unnamed_bytes = unnamed.read_bytes()
    included_sha = _sha256(included)
    kept_out_sha = _sha256(kept_out)
    unnamed_sha = _sha256(unnamed)

    web = root / 'web-videos'
    web.mkdir()
    (web / 'index.html').write_text('<html data-album-url="/manifest.json">', encoding='utf-8')
    (web / 'manifest.json').write_text(json.dumps({'schema': 2, 'years': []}), encoding='utf-8')
    config = json.loads((ROOT / 'album/config/family.example.json').read_text(encoding='utf-8'))
    config['site']['title'] = {'en': 'Seaside Family', 'uk': 'Родина біля моря'}
    config['members'] = [
        {'id': 'lia', 'name': {'en': 'Lia', 'uk': 'Лія'}, 'kind': 'person', 'aliases': ['Lia']},
        {'id': 'mum', 'name': {'en': 'Mum', 'uk': 'Мама'}, 'kind': 'person', 'aliases': ['Mum']},
    ]
    config['homes'] = [
        {'id': 'seaside', 'name': 'Seaside', 'place': 'Seaside, Coastland', 'lat': lat, 'lon': lon, 'from': None, 'until': None}
    ]
    (web / 'family-settings.json').write_text(json.dumps(config), encoding='utf-8')

    state_dir = root / 'win-state'
    state_dir.mkdir()

    with patch.object(videos, 'CHUNK', TEST_CHUNK):
        server = serve(web, root / 'videos.sqlite3', 0, hosts={'127.0.0.1'}, uploads=True)
        server.uploads.available = True
        server.uploads.ocr_function = NOT_A_DOCUMENT
        server.uploads.screening = _CalmScreening()
        assert server.uploads.videos.tools()['state'] != 'missing', server.uploads.videos.tools()

        receive_calls = 0
        received_bytes = 0
        real_receive = server.uploads.videos.receive

        def counting_receive(batch, ident, header, reader, size):
            nonlocal receive_calls, received_bytes
            receive_calls += 1
            received_bytes += size
            return real_receive(batch, ident, header, reader, size)

        server.uploads.videos.receive = counting_receive
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            port = server.server_address[1]
            opener = build_opener(ProxyHandler({}))

            def get(path):
                with opener.open(f'http://127.0.0.1:{port}/api/{path}', timeout=15) as response:
                    return json.load(response)

            def get_raw(path):
                with opener.open(f'http://127.0.0.1:{port}{path}', timeout=15) as response:
                    return response.status, response.read(), response.headers.get('Content-Type', '')

            _wait_ready(get)

            # Pass 1 + 2: stop mid-video and resume with a fresh client.
            subprocess.run([
                'dotnet', 'run', '--no-build', '--project', str(ROOT / 'windows/Checks'),
                '--', '--video-service', str(port), str(takeout), str(state_dir), 'resume',
            ], check=True, timeout=180)

            with closing(server.uploads.connect()) as db:
                photo_rows = db.execute('SELECT id,status FROM upload_files').fetchall()
                video_rows = db.execute('SELECT id,sha256,status,batch FROM video_files ORDER BY rowid').fetchall()
                video_batches = db.execute(
                    "SELECT COUNT(*) FROM upload_batches WHERE json_extract(payload,'$.import.media')='video'"
                ).fetchone()[0]

            assert len(photo_rows) == 2 and all(r['status'] == 'published' for r in photo_rows), photo_rows
            assert len(video_rows) == 2, f'expected 2 videos (included + unnamed), got {len(video_rows)}'
            assert video_batches == 2, f'expected 2 video batches (resume reused batch), got {video_batches}'
            assert received_bytes == len(included_bytes) + len(unnamed_bytes), (
                f'resumed transfer sent duplicate bytes: got {received_bytes}, expected {len(included_bytes) + len(unnamed_bytes)}'
            )
            assert receive_calls >= 6, f'expected multi-chunk transfer, got {receive_calls} calls'

            by_sha = {r['sha256']: r for r in video_rows}
            assert kept_out_sha not in by_sha, 'kept-out video reached video_files'
            assert set(by_sha) == {included_sha, unnamed_sha}, set(by_sha)
            assert by_sha[included_sha]['status'] == 'published', dict(by_sha[included_sha])
            assert by_sha[unnamed_sha]['status'] == 'similar', dict(by_sha[unnamed_sha])

            # Confirm the kept-out video bytes never appeared anywhere in the album's upload tree.
            for stored in server.uploads.root.rglob('*'):
                if stored.is_file():
                    data = stored.read_bytes()
                    assert data != kept_out_bytes and hashlib.sha256(data).hexdigest() != kept_out_sha, (
                        f'kept-out video found in {stored}'
                    )

            # Confirm the included video is in its event with name, date, place, exact original bytes, and playable output.
            year = get('library/year/2026')
            video_entries = [
                (event, item) for event in year['events']
                for item in event['photos'] if item.get('media') == 'video'
            ]
            assert len(video_entries) == 1, f'expected 1 visible video in album, got {len(video_entries)}'
            event, video_item = video_entries[0]
            assert video_item['people'] == ['Lia'], video_item
            assert video_item['date'] == '2026-07-04T20:30:00', video_item
            assert event['place'] == 'Seaside, Coastland', (event['place'], video_item)
            assert abs(video_item['lat'] - lat) < 1e-3 and abs(video_item['lon'] - lon) < 1e-3, video_item
            included_id = by_sha[included_sha]['id']
            assert video_item['id'] == 'upload-' + included_id, video_item
            assert server.uploads.original(included_id).read_bytes() == included_bytes, 'original video bytes differ'

            play_status, play_bytes, _ = get_raw(video_item['play'])
            assert play_status == 200 and len(play_bytes) > 1000, (play_status, len(play_bytes))
            thumb_status, thumb_bytes, thumb_type = get_raw(video_item['thumb'])
            assert thumb_status == 200 and thumb_bytes.startswith(b'\xff\xd8') and 'jpeg' in thumb_type, (thumb_status, thumb_type)

            # Confirm the unlabelled video waits in "Videos to check" with its original bytes intact.
            held = video_review.listed(server.uploads, config['members'])
            assert held['total'] == 1 and len(held['videos']) == 1, held
            card = held['videos'][0]
            unnamed_id = by_sha[unnamed_sha]['id']
            assert card['id'] == unnamed_id and card['unnamed'] is True, card
            assert card['document'] is False and card['private'] is False, card
            assert server.uploads.original(unnamed_id).read_bytes() == unnamed_bytes, 'unnamed video bytes differ'

            # Pass 3: second run must send nothing (zero video bytes, zero new batches or files).
            calls_before = receive_calls
            bytes_before = received_bytes
            subprocess.run([
                'dotnet', 'run', '--no-build', '--project', str(ROOT / 'windows/Checks'),
                '--', '--video-service', str(port), str(takeout), str(state_dir), 'repeat',
            ], check=True, timeout=180)
            assert receive_calls == calls_before and received_bytes == bytes_before, (
                f'second run uploaded video bytes: calls {calls_before}->{receive_calls}'
            )
            with closing(server.uploads.connect()) as db:
                assert db.execute('SELECT COUNT(*) FROM upload_files').fetchone()[0] == 2
                assert db.execute('SELECT COUNT(*) FROM video_files').fetchone()[0] == 2
                assert db.execute(
                    "SELECT COUNT(*) FROM upload_batches WHERE json_extract(payload,'$.import.media')='video'"
                ).fetchone()[0] == 2

            print('Windows Takeout video import, exclusion, Videos to check, mid-video resume and replay verified.')
        finally:
            server.shutdown()
            server.server_close()
            server.uploads.close()
            thread.join(timeout=10)


def run_connect(base):
    """Exercise real Windows code-to-key, pinned encrypted port, DPAPI storage, cert swap and disconnect."""
    t0 = time.monotonic()
    family = home_album.ROOT / 'fixtures/lantern-bay-family.json'
    pictures = base / 'pictures'
    pictures.mkdir(parents=True)
    rng = random.Random(7)
    originals = {}
    for n in range(5):
        p = pictures / f'sample-{n}.png'
        Image.frombytes('RGB', (32, 24), rng.randbytes(2304)).resize((160, 120)).save(p)
        originals[n] = p.read_bytes()

    info_path = '/api/import/info'
    watched_headers = {'authorization'}

    class RealAlbum:
        def __init__(self, folder, port=0):
            self.server, _ = home_album.build(
                folder, None if folder.exists() else family, port=port, this_computer_only=True,
                document_check=NOT_A_DOCUMENT, apps_port=0)
            self.server.apps.needed = True
            self.server.admin.accounts.configured = lambda: True
            self.calls = calls = []
            apps = self.server.apps

            class Handler(self.server.RequestHandlerClass):
                def reply(self, status, data, headers=()):
                    calls.append({
                        'encrypted': self.server is apps.listener,
                        'method': self.command,
                        'path': self.path,
                        'status': status,
                        'headers': {k.lower(): v for k, v in self.headers.items() if k.lower() in watched_headers},
                    })
                    return super().reply(status, data, headers)

            self.server.RequestHandlerClass = Handler
            apps.start()
            self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
            self.thread.start()

        def ask(self, what='', **payload):
            status, answer = self.server.apps.request('POST' if payload else 'GET', import_codes.ROUTE + what, payload)
            assert status == 200, (what, status, answer)
            return answer

        def people(self):
            return {p['member']: p for p in self.ask()['people']}

        def arrived(self):
            found = {}
            with closing(self.server.uploads.connect()) as db:
                for key, spec in db.execute(
                        'SELECT f.id,b.payload FROM upload_files f JOIN upload_batches b ON b.id=f.batch'):
                    said = json.loads(spec)['import']
                    raw = self.server.uploads.original(key).read_bytes()
                    found[hashlib.sha256(raw).hexdigest()] = (said.get('sender'), said.get('connection'), raw)
            return found

        def close(self):
            with contextlib.suppress(Exception):
                self.server.apps.stop()
            self.server.shutdown()
            self.server.server_close()
            self.server.uploads.close()
            self.thread.join(timeout=10)

    outputs = []
    keys_pc = base / 'keys-pc'
    keys_pc2 = base / 'keys-pc2'
    keys_nameless = base / 'keys-nameless'
    keys_other = base / 'keys-other'

    def step(album, keys_dir, command, extra='', expected_code=0):
        keys_dir.mkdir(parents=True, exist_ok=True)
        album.calls.clear()
        cmd = ['dotnet', 'run', '--no-build', '--project', str(ROOT / 'windows/Checks'),
               '--', '--connect-service', str(album.server.server_port), str(pictures), str(keys_dir), command]
        if extra != '':
            cmd.append(str(extra))
        done = subprocess.run(cmd, capture_output=True, text=True, encoding='utf-8', timeout=180)
        outputs.append(done.stdout + '\n' + done.stderr)
        assert done.returncode == expected_code, f'{command} ({extra}): rc={done.returncode} != {expected_code}\n{outputs[-1]}'
        return done.stdout.strip()

    with patch.object(import_codes, 'OFFERED', True):
        album = RealAlbum(base / 'album')
        try:
            member, other = list(album.people())[:2]
            sha = lambda n: hashlib.sha256(originals[n]).hexdigest()

            # 1) Without a code: plain HTTP, no key, no encrypted port, no history call or days.
            out = step(album, keys_nameless, 'send', 0)
            assert out == 'sent 1 0 0 0', out
            assert not any(c['encrypted'] for c in album.calls), album.calls
            assert not any(c['path'] == '/api/import/history' for c in album.calls), album.calls
            assert all('authorization' not in c['headers'] for c in album.calls), album.calls
            assert album.arrived()[sha(0)][1] is None, 'unexpected connection without code'
            assert not any(p['libraries'] for p in album.people().values()), 'days recorded without a code'
            assert not list((base / 'state-keys-nameless').glob('reports-*.json')), 'reports file created without a code'

            # 2) Connect with a 12-digit code over the pinned encrypted port.
            code = album.ask('/code', member=member)['code']
            out = step(album, keys_pc, 'connect', f'{code[:4]} {code[4:8]} {code[8:]}')
            assert out == f'connected {member}', out
            assert [(c['encrypted'], c['path']) for c in album.calls] == [
                (False, info_path), (True, info_path), (True, '/api/import/connect')
            ], album.calls
            listed, = album.people()[member]['connections']
            assert (listed['name'], listed['app'], listed['state']) == ('FamilyPC', 'windows', 'active'), listed

            # 3) Send a photo: ONLY GET /api/import/info touches plain HTTP; everything else uses encrypted port + Bearer key.
            out = step(album, keys_pc, 'send', 1)
            assert out == 'sent 1 0 0 0', out
            plain_calls = [c for c in album.calls if not c['encrypted']]
            safe_calls = [c for c in album.calls if c['encrypted']]
            assert [c['path'] for c in plain_calls] == [info_path], plain_calls
            bearers = {c['headers'].get('authorization') for c in safe_calls if c['path'] != info_path}
            assert len(bearers) == 1 and next(iter(bearers)).startswith('Bearer '), safe_calls
            secret_token = next(iter(bearers)).removeprefix('Bearer ')
            assert all('authorization' not in c['headers'] for c in safe_calls if c['path'] == info_path), safe_calls
            assert album.arrived()[sha(1)] == (member, listed['id'], originals[1]), 'photo bytes or sender mismatch'

            # 4) Closed encrypted port: refuses with Silent, keeps key, sends nothing over plain HTTP.
            album.server.apps.stop()
            out = step(album, keys_pc, 'send', 2, expected_code=3)
            assert out == 'stopped Silent', out
            assert all(c['path'] == info_path and 'authorization' not in c['headers'] for c in album.calls), album.calls
            assert sha(2) not in album.arrived()

            # 5) Different certificate (as after a restore): refuses with OtherAlbum, sends nothing on either port.
            port = album.server.server_port
            cert_path = Path(album.server.apps.path)
            saved_cert = cert_path.read_bytes()
            album.close()
            cert_path.unlink()
            album = RealAlbum(base / 'album', port=port)
            album.ask('/code', member=other)
            out = step(album, keys_pc, 'send', 2, expected_code=3)
            assert out == 'stopped OtherAlbum', out
            assert all(not c['encrypted'] and c['path'] == info_path and 'authorization' not in c['headers'] for c in album.calls), album.calls

            # Restore certificate -> existing DPAPI key keeps working.
            album.close()
            cert_path.write_bytes(saved_cert)
            with contextlib.suppress(OSError):
                cert_path.chmod(0o600)
            album = RealAlbum(base / 'album', port=port)
            out = step(album, keys_pc, 'send', 2)
            assert out == 'sent 1 0 0 0', out
            assert album.arrived()[sha(2)][:2] == (member, listed['id'])

            # 6) Admin disconnects computer while another stays connected -> Ended, forgets key, never falls back to plain HTTP.
            step(album, keys_other, 'connect', album.ask('/code', member=other)['code'])
            album.ask('/disconnect', connection=listed['id'])
            out = step(album, keys_pc, 'send', 3, expected_code=3)
            assert out == 'stopped Ended', out
            out = step(album, keys_pc, 'send', 3, expected_code=3)
            assert out == 'stopped Ended', out
            assert all(c['path'] == info_path and 'authorization' not in c['headers'] for c in album.calls), album.calls
            assert sha(3) not in album.arrived()

            # Reconnect with a new code and leave right after sealing sample-3 (2025-02-04).
            # The album finishes checking on its own and moves the day without the Windows process waiting.
            out = step(album, keys_pc, 'connect', album.ask('/code', member=member)['code'])
            assert out == f'connected {member}', out
            step(album, keys_pc, 'leave', 3, expected_code=73)

            libraries = lambda: album.people()[member]['libraries']
            for _ in range(300):
                libs = libraries()
                if libs and libs[0]['photos'] == {'from': None, 'to': '2025-02-04'}:
                    break
                time.sleep(0.1)
            assert album.arrived()[sha(3)][0] == member
            old, = libraries()
            assert old['photos'] == {'from': None, 'to': '2025-02-04'} and old['members'], old

            # 7) Second Windows PC for the same person: reads history, confirms "Yes", starts 30 days earlier,
            #    sends 0 new photos, reports `continues`, album moves day to PC 2 and hides PC 1; other person sees nothing.
            out = step(album, keys_pc2, 'connect', album.ask('/code', member=member)['code'])
            assert out == f'connected {member}', out
            out = step(album, keys_pc2, 'goon', 3)
            assert out == 'sent 0 from 2025-01-05', out
            new, = libraries()
            assert new['library'] != old['library'] and new['photos'] == old['photos'], (old, new)
            # Repeat on PC 2 with nothing new to send: posts /api/import/history without a run token (200).
            out = step(album, keys_pc2, 'send', 3)
            assert out == 'sent 0 1 0 0', out
            assert any(c['encrypted'] and c['method'] == 'POST' and c['path'] == '/api/import/history' and c['status'] == 200 for c in album.calls), album.calls

            # Locked file during scan holds the album day at 2025-02-04 even though sample-4 (2025-02-05) arrives cleanly;
            # a later complete scan moves the album day to 2025-02-05.
            out = step(album, keys_pc2, 'send-locked', 4)
            assert out == 'sent 1 0 0 0', out
            assert libraries()[0]['photos'] == {'from': None, 'to': '2025-02-04'}, f'locked scan moved album day: {libraries()}'
            out = step(album, keys_pc2, 'send', 4)
            assert out == 'sent 0 1 0 0', out
            assert libraries()[0]['photos'] == {'from': None, 'to': '2025-02-05'}, f'complete scan did not move album day: {libraries()}'

            assert all(not p['libraries'] for m, p in album.people().items() if m != member), 'other person got days'
            assert step(album, keys_other, 'libraries') == 'libraries 0'

            # 8) No plaintext key or home address in outputs, state files, report files, or DPAPI files on disk.
            all_output = '\n'.join(outputs)
            assert secret_token not in all_output, 'Bearer token leaked to process output'
            assert f'127.0.0.1:{port}' not in all_output, 'home address leaked to process output'
            for stored in base.rglob('*'):
                if stored.is_file() and stored.parent.name.startswith(('keys-', 'state-')):
                    raw_text = stored.read_bytes().decode('latin1')
                    assert secret_token not in raw_text, f'plaintext token found in {stored.name}'
            print(f'Windows code-to-key, pinned TLS, DPAPI, history reporting and second-PC continuation verified in {time.monotonic() - t0:.1f}s.')
        finally:
            album.close()


if __name__ == '__main__':
    if not __debug__:
        raise RuntimeError('Run without Python optimization to keep assertions enabled.')
    with tempfile.TemporaryDirectory(prefix='ourdays-windows-', ignore_cleanup_errors=True) as tmp:
        base = Path(tmp)
        run_photos(base / 'photos')
        run_videos(base / 'videos')
        run_connect(base / 'connect')
