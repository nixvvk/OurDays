"""Run the Swift importer against the public service, temporary data and real OCR."""
from contextlib import closing
from datetime import datetime
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import time
from urllib.request import build_opener, ProxyHandler, Request, HTTPCookieProcessor
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
CAMERA_ZONE = 'America/Los_Angeles'
sys.path.insert(0, str(ROOT / 'album'))
import local_album


def create_album(root, weekend):
    config = json.loads((ROOT / 'album/config/family.example.json').read_text(encoding='utf-8'))
    config['site']['title'] = {'en': 'Paper Coast', 'uk': 'Паперове узбережжя'}
    config['members'] = [
        dict(id=m['id'], name={'en': m['name'], 'uk': m['name']}, kind=m['kind'],
             aliases=[m['name'], *m['aliases']]) for m in weekend['members']
    ]
    first = weekend['photos'][0]
    config['homes'] = [{'id': 'quay', 'name': first['place'], 'place': first['place'],
                        'lat': first['latitude'], 'lon': first['longitude'], 'from': None, 'until': None}]
    config['grouping']['weeklyHomeGroups'] = False
    source = root / 'family.json'
    source.write_text(json.dumps(config), encoding='utf-8')
    return local_album.build(root / 'demo', family=source, empty=True, port=0)


def verify_pages(port, root, facts):
    origin = f'http://127.0.0.1:{port}'
    client = build_opener(ProxyHandler({}), HTTPCookieProcessor())
    data = json.dumps({'name': facts['admin'], 'password': facts['password']}).encode()
    login = Request(origin + '/api/admin/login', data=data, headers={'Content-Type': 'application/json'})
    with client.open(login, timeout=15) as result:
        assert result.status == 200
    with client.open(origin + '/api/admin/inbox', timeout=15) as result:
        inbox = json.load(result)
        assert sum(inbox['held'].values()) == 1, 'Expected one item for a parent'
    with client.open(origin + '/api/library', timeout=15) as result:
        assert json.load(result)['totalPhotos'] == 8
    if os.environ.get('OURDAYS_JOURNEY') != '1':
        return
    chrome = os.environ.get('CHROME', '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome')
    for route, marker in [('/', 'The walk'), ('/admin.html', 'id="admin-login"'),
                          ('/tv.html', 'The walk')]:
        result = subprocess.run([chrome, '--headless', '--disable-extensions', '--no-first-run',
                                 '--no-default-browser-check', '--disable-background-networking',
                                 '--user-data-dir=' + str(root / 'chrome'),
                                 '--virtual-time-budget=15000', '--dump-dom', origin + route],
                                capture_output=True, timeout=75, check=True)
        page = result.stdout.decode('utf-8')
        assert marker in page and 'frame-5.png' not in page, f'Check rendered view {route}'
        if route == '/admin.html':
            assert 'id="admin-login" class="admin-login" hidden' not in page
    print('Rendered album, sign-in and TV views passed. One held frame in the signed-in inbox.')


def check(server, exe, folder, weekend):
    port = server.server_address[1]
    opener = build_opener(ProxyHandler({}))

    def get(path):
        with opener.open(f'http://127.0.0.1:{port}/api/{path}', timeout=10) as response:
            return json.load(response)

    def send(phase):
        subprocess.run([exe, str(port), folder, phase], check=True, timeout=180,
                       env={**os.environ, 'TZ': CAMERA_ZONE})

    for _ in range(200):
        limits = get('uploads/status')
        if not limits['enabled']:
            raise RuntimeError('Tesseract with English data is required for the real service test.')
        if limits['indexReady']:
            break
        time.sleep(0.05)
    assert limits['indexReady'], limits['error']
    assert get('import/info')['album'] == 'Paper Coast'
    send('initial')
    store = server.uploads
    frames = {p['id']: p for p in weekend['photos']}
    names = {m['id']: m['name'] for m in weekend['members']}

    def receipts():
        with store.connect() as con:
            rows = con.execute("SELECT client,id,status FROM upload_files").fetchall()
        assert len(rows) == len({row[0] for row in rows}), 'A photo was uploaded twice'
        return {key: (ident, status) for key, ident, status in rows}

    def events():
        return {e['id']: e for e in get('library/year/2026')['events']}

    def completed_jobs():
        # A successful send means the originals are safe. The cover worker can
        # still change the year until the last publication finishes processing.
        deadline = time.monotonic() + 60
        with closing(store.connect()) as con:
            while True:
                jobs = [tuple(row) for row in con.execute(
                    "SELECT id, module, state, cursor, total FROM processing_job ORDER BY id")]
                pending = [row for row in jobs if row[2] != 'done']
                if jobs and not pending:
                    return jobs
                if any(row[2] == 'failed' for row in pending) or time.monotonic() >= deadline:
                    raise AssertionError(('Unfinished weekend processing', pending))
                time.sleep(0.05)

    initial_jobs = completed_jobs()
    initial = receipts()
    assert set(initial) == {k for k, p in frames.items() if not p['late']}
    assert initial['frame-5'][1] == 'similar', initial
    initial_events = events()
    trip, = [e for e in initial_events.values() if e['kind'] == 'trip']
    trip_id = trip['id']
    photo_id = {key: 'upload-' + value[0] for key, value in initial.items()}
    assert {p['id'] for p in trip['photos']} == {photo_id[f'frame-{n}'] for n in (1, 2, 3, 6)}
    stack, = trip['stacks']
    assert set(stack['photos']) == {photo_id[f'frame-{n}'] for n in (1, 2, 3)}
    selected = next(i for i in stack['photos'] if i != stack['cover'])
    server.admin.stack_cover(stack['id'], selected)
    edits = {'title': 'The walk', 'notes': 'Bright and windy', 'place': 'Lantern Bay'}
    server.store.save(trip_id, {**edits, 'revision': 0})
    split_id = 'uploaded-event-week-evening'
    store.move_photos(trip_id, split_id, [photo_id['frame-6']], title='Evening', place='Lantern Bay')
    before = events()
    assert before[trip_id]['stacks'][0]['cover'] == selected

    send('late')
    settled = completed_jobs()
    assert {module for job, module, *_ in settled if job > initial_jobs[-1][0]} == {
        'documents', 'nudity', 'faces', 'series', 'covers'
    }, 'Expected all five stages for the late contribution'
    after = events()
    final = receipts()
    assert set(final) == set(frames), final
    assert {key for key, (_, status) in final.items() if status != 'published'} == {'frame-5'}
    assert all(final[k] == value for k, value in initial.items())
    updated = get('album-edits')['edits'][trip_id]
    assert all(updated[key] == value for key, value in edits.items())
    assert after[trip_id]['cover'] == before[trip_id]['cover']
    assert after[trip_id]['stacks'] == before[trip_id]['stacks']
    assert photo_id['frame-6'] in {p['id'] for p in after[split_id]['photos']}
    assert set(after) == set(before)
    assert sum(len(e['photos']) for e in after.values()) == 8
    home_days = set()
    for key, (ident, status) in final.items():
        frame = frames[key]
        assert store.original(ident).read_bytes() == (folder / frame['file']).read_bytes()
        matches = [(e, p) for e in after.values() for p in e['photos'] if p['id'] == 'upload-' + ident]
        if status == 'similar':
            assert not matches
            continue
        (event, photo), = matches
        instant = datetime.fromisoformat(frame['takenAt'].replace('Z', '+00:00'))
        local = instant.astimezone(ZoneInfo(CAMERA_ZONE)).replace(tzinfo=None)
        assert photo['date'] == local.isoformat(), (key, photo['date'], local)
        if key == 'frame-0':
            assert photo['date'] == '2026-09-04T23:55:00'
        assert set(photo['people']) == {names[m] for m in frame['members']}
        if frame['event'] == 'trip':
            assert event['id'] in {trip_id, split_id}
        else:
            assert event['kind'] == 'day' and event['id'] != split_id
            home_days.add(event['id'])
    assert len(home_days) == 3
    send('replay')
    assert completed_jobs() == settled, 'Replaying known photos scheduled new processing'
    assert receipts() == final and events() == after
    print('Two libraries and nine original files checked. Eight published, one held, no repeats.')
    print('Home days, trip, manual split, title, notes, covers and the late contribution passed.')


def main():
    if not __debug__:
        raise RuntimeError('Run without Python optimization so all integration assertions are active.')
    with tempfile.TemporaryDirectory(prefix='ourdays-weekend-') as tmp:
        root = Path(tmp)
        folder = root / 'weekend'
        subprocess.run(['node', ROOT / 'demo/weekend.mjs', folder], check=True)
        manifest = folder / 'weekend.json'
        weekend = json.loads(manifest.read_text(encoding='utf-8'))
        # This PNG has no embedded date. The first shot was late on Friday
        # in California, though its absolute timestamp is already Saturday.
        weekend['photos'][0]['takenAt'] = '2026-09-05T06:55:00Z'
        manifest.write_text(json.dumps(weekend), encoding='utf-8')
        server, facts = create_album(root, weekend)
        if os.environ.get('OURDAYS_JOURNEY') == '1':
            # Chrome pauses virtual time during a fetch. Back-to-back highlight
            # long polls can keep --dump-dom waiting after the page is ready.
            # Exercise the busy response and its timed retry in this fixture.
            server.admin.highlight_changes.slots = threading.BoundedSemaphore(0)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            check(server, sys.argv[1], folder, weekend)
            verify_pages(server.server_port, root, facts)
        finally:
            server.shutdown()
            server.server_close()
            server.uploads.close()
            thread.join()


if __name__ == '__main__':
    main()
