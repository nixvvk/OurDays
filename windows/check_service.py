"""Exercise the actual .NET import engine and the public v2 service on loopback."""
import datetime
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import time
from urllib.request import build_opener, ProxyHandler

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'album'))
from hosting.shared_edits import serve


def run(root):
    folder = root / 'weekend'
    subprocess.run(['node', ROOT / 'demo/weekend.mjs', folder], check=True)
    weekend = json.loads((folder / 'weekend.json').read_text(encoding='utf-8'))
    for i, labels in enumerate([['Iv', 'Kit'], ['Iv']]):
        picture = weekend['photos'][i]
        # The PNG has no embedded capture date. In Pacific daylight time this is still Saturday.
        stamp = datetime.datetime(2026, 9, 6, 6, 55, tzinfo=datetime.timezone.utc)
        sidecar = {
            'photoTakenTime': {'timestamp': str(int(stamp.timestamp()))},
            'geoData': {k: picture[k] for k in ('latitude', 'longitude')},
            'people': [{'name': name} for name in labels]
        }
        (folder / (picture['file'] + '.supplemental-metadata.json')).write_text(json.dumps(sidecar), encoding='utf-8')

    web = root / 'web'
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
    server = serve(web, root / 'album.sqlite3', 0, hosts={'127.0.0.1'}, uploads=True)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        port = server.server_address[1]
        opener = build_opener(ProxyHandler({}))

        def get(path):
            with opener.open(f'http://127.0.0.1:{port}/api/{path}', timeout=10) as response:
                return json.load(response)

        for _ in range(200):
            status = get('uploads/status')
            if status['enabled'] and status['indexReady']:
                break
            time.sleep(0.05)
        else:
            raise RuntimeError('Check that Tesseract with English data is available.')
        subprocess.run(['dotnet', 'run', '--no-build', '--project', ROOT / 'windows/Checks',
                        '--', str(port), folder], check=True, timeout=180)
        with server.uploads.connect() as db:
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
        thread.join()


if __name__ == '__main__':
    if not __debug__:
        raise RuntimeError('Run without Python optimization to keep assertions enabled.')
    with tempfile.TemporaryDirectory(prefix='ourdays-windows-') as tmp:
        run(Path(tmp))
