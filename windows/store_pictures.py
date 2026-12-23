"""Take the pictures of the Windows app for its Microsoft Store page: five screens, in English and in Ukrainian.

Run on Windows (with .NET 10 and album/hosting/requirements.txt installed), or start the workflow
"Pictures of the Windows app":
    python windows/store_pictures.py --out FOLDER
Everything in the pictures is invented: the demo of the app, and an album for one minute on this computer.
"""
import argparse
import datetime
import json
from pathlib import Path
import sys
import tempfile
import threading
import time

from check_ui import ROOT, build_desktop_exe, run_ui, serve
from PIL import Image, ImageDraw

FAMILY = {'M': 'Mia', 'A': 'Alex', 'S': 'Sam', 'L': 'Leo'}
OTHERS = {'J': 'Jo', 'R': 'Robin', 'P': 'Pat', 'T': 'Taylor'}  # The people of the demo in the app.
KEPT_OUT = 'Taylor'
LAST_DAY = datetime.date(2026, 10, 4)
PHOTOS = ['MA', 'SL', 'MASL', 'LT', 'A', 'AS', 'MJ', 'M', 'MLJ', 'MT', 'MASL', 'RP',
          'L', 'ML', 'ASL', 'S', 'MAT', 'MASL', 'LP', 'M', 'AR', 'AS', 'J', 'SL']
PORT = 8767  # The usual port of an album: the address is in one picture.
SCREENS = ['1-start', '2-people', '3-rules', '4-review', '5-finished']


def export(folder):
    """A small Takeout folder. The newest photo is of LAST_DAY."""
    folder.mkdir()
    for i, people in enumerate(PHOTOS):
        day = LAST_DAY - datetime.timedelta(days=3 * (len(PHOTOS) - 1 - i))
        picture = Image.new('RGB', (800, 600), (120 + 5 * i, 170, 220 - 5 * i))
        ImageDraw.Draw(picture).ellipse((100 + 15 * i, 150, 400 + 15 * i, 450), fill=(240, 200 - 5 * i, 90))
        name = f'photo-{i + 1:02}.jpg'
        picture.save(folder / name)
        noon = datetime.datetime(day.year, day.month, day.day, 12, tzinfo=datetime.timezone.utc)
        (folder / (name + '.supplemental-metadata.json')).write_text(json.dumps({
            'title': name,
            'photoTakenTime': {'timestamp': str(int(noon.timestamp()))},
            'people': [{'name': (FAMILY | OTHERS)[letter]} for letter in people],
        }), encoding='utf-8')


def album(web):
    web.mkdir()
    (web / 'index.html').write_text('<html data-album-url="/manifest.json">', encoding='utf-8')
    (web / 'manifest.json').write_text(json.dumps({'schema': 2, 'years': []}), encoding='utf-8')
    config = json.loads((ROOT / 'album/config/family.example.json').read_text(encoding='utf-8'))
    config['site']['title'] = {'en': 'Our Days', 'uk': 'Наші дні'}
    config['members'] = [dict(id=name.lower(), name={'en': name, 'uk': name}, kind='person', aliases=[name])
                         for name in FAMILY.values()]
    (web / 'family-settings.json').write_text(json.dumps(config), encoding='utf-8')


def run(root, out):
    if sys.platform != 'win32':
        raise RuntimeError('windows/store_pictures.py opens the real app and must run on Windows.')
    export(root / 'export')
    album(root / 'web')
    exe = build_desktop_exe()
    server = serve(root / 'web', root / 'album.sqlite3', PORT, hosts={'127.0.0.1'}, uploads=True)
    # The drawings hold no text, so this album does not need Tesseract to read them.
    server.uploads.ocr_function = lambda _path: {'suspected': False, 'reason': ''}
    server.uploads.available = True
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        for _ in range(200):
            if server.uploads.status()['indexReady']:
                break
            time.sleep(0.05)
        else:
            raise RuntimeError('The album did not become ready in time.')
        common = ['--url', f'http://127.0.0.1:{PORT}/', '--folder', str(root / 'export'), '--state-dir', str(root / 'state')]
        # One real import first, so that the next one has a day to begin with.
        run_ui(exe, [*common, '--mode', 'full', '--keep-out', KEPT_OUT], root / 'import.json')
        for language in ([], ['--uk']):
            run_ui(exe, [*common, '--mode', 'store-pictures', '--last-day', LAST_DAY.isoformat(),
                         '--pictures', str(out), *language], root / 'pictures.json')
    finally:
        server.shutdown()
        server.server_close()
        server.uploads.close()
        thread.join()
    expected = {f'{language}-{screen}.png' for language in ('en', 'uk') for screen in SCREENS}
    found = {path.name for path in out.glob('*.png')}
    if found != expected:
        raise RuntimeError(f'Expected {sorted(expected)}, found {sorted(found)}')
    for name in sorted(expected):
        with Image.open(out / name) as picture:
            if picture.width < 1366 or picture.height < 768 or picture.mode != 'RGB':
                raise RuntimeError(f'{name} is {picture.width}x{picture.height} {picture.mode}: too small for the Store, or not plain colour')
            print(f'{name}: {picture.width}x{picture.height}')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--out', type=Path, required=True, help='a new or empty folder for the ten pictures')
    chosen = parser.parse_args().out.resolve()
    if chosen.exists() and any(chosen.iterdir()):
        parser.error(f'{chosen} is not empty')
    with tempfile.TemporaryDirectory(prefix='ourdays-store-', ignore_cleanup_errors=True) as tmp:
        run(Path(tmp), chosen)
