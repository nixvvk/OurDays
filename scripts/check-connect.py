"""A computer connects with a code and sends for one person: the real Mac engine and a real album, both on this computer.

Without a code the engine has to send what Preview 5 sent (Fixtures/ImportPreview5.json). With a code nothing but the open
question for the album's details may use plain HTTP, whatever goes wrong with the encrypted port. Needs Swift and the album environment.
"""
from pathlib import Path
import contextlib
import io
import json
import os
import random
import re
import secrets
import subprocess
import sys
import tempfile
import threading
import time
from unittest import mock

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'album'))
import home_album
from hosting import import_codes, people_look

FAMILY = home_album.ROOT / 'fixtures/lantern-bay-family.json'
PREVIEW_5 = json.loads((ROOT / 'Fixtures/ImportPreview5.json').read_text(encoding='utf-8'))['calls']
INFO = '/api/import/info'
PLAIN = {'content-type', 'x-upload-id', 'x-file-name', 'x-source-id', 'x-source-rev', 'x-taken-at', 'x-location', 'x-pet-found', 'authorization'}


class Album:
    """A real album that writes down who asked what, on which of its two ports."""

    def __init__(self, folder, port=0):
        self.server, _ = home_album.build(folder, None if folder.exists() else FAMILY, port=port, this_computer_only=True,
                                          document_check=lambda path: {'suspected': False, 'reason': ''}, apps_port=0)
        self.server.apps.needed = True          # on 127.0.0.1 an album needs no encrypted port; at home it does
        self.server.admin.accounts.configured = lambda: True
        self.calls = calls = []
        apps = self.server.apps

        class Handler(self.server.RequestHandlerClass):
            body = None

            def _read_body(self, size):
                data = super()._read_body(size)
                with contextlib.suppress(ValueError):
                    self.body = json.loads(data)
                return data

            def reply(self, status, data, headers=()):
                calls.append({'encrypted': self.server is apps.listener, 'method': self.command, 'path': self.path, 'body': self.body, 'status': status,
                              'headers': {k.lower(): v for k, v in self.headers.items() if k.lower() in PLAIN}})
                self.body = None
                return super().reply(status, data, headers)

        self.server.RequestHandlerClass = Handler
        apps.start()
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def ask(self, what='', **payload):
        """What a signed-in administrator does on the page."""
        status, answer = self.server.apps.request('POST' if payload else 'GET', import_codes.ROUTE + what, payload)
        if status != 200:
            raise RuntimeError(f'{what}: {status} {answer}')
        return answer

    def people(self):
        return {p['member']: p for p in self.ask()['people']}

    def arrived(self):
        """{photo: (sender, connection, bytes)} of everything the album has taken."""
        found = {}
        with contextlib.closing(self.server.uploads.connect()) as db:
            for client, key, spec in db.execute('SELECT f.client,f.id,b.payload FROM upload_files f JOIN upload_batches b ON b.id=f.batch'):
                said = json.loads(spec)['import']
                found[client] = said.get('sender'), said.get('connection'), self.server.uploads.original(key).read_bytes()
        return found

    def close(self):
        self.server.shutdown()
        self.server.server_close()
        self.server.uploads.close()
        self.thread.join()


def expect(fact, what):
    if not fact:
        raise RuntimeError(what)


def same_as_preview_5(calls):
    """The calls of one import, with the values of this run replaced as in the recording."""
    text = json.dumps([{k: call[k] for k in ('method', 'path', 'headers', 'body')} for call in calls])
    for name, pattern in (('batch', r'(?<=/batches/)[0-9a-f]{32}'), ('run', r'(?<="run": ")[0-9a-f]{32}'),
                          ('member', r'(?<="sender": ")[^"]+|(?<="members": \[")[^"]+')):
        text = re.sub(pattern, '{' + name + '}', text)
    text = re.sub(r'(?<="library": ")[^"]+', 'LIBRARY-1', text)
    old = [{'method': c['method'], 'path': c['path'], 'headers': {k.lower(): v for k, v in c['headers'].items()}, 'body': c['body']} for c in PREVIEW_5]
    # How often the app asks for the progress depends on the computer.
    progress = lambda call: call['path'] == '/api/import/runs/status' and 'seal' not in call['body']
    new, old = ([c for c in calls if not progress(c)] for calls in (json.loads(text), old))
    return new == old


def look(album, member, ask):
    """Photos without names. Only the face reader is played here: it finds the family on every third copy."""
    got, wait = [], float(os.environ.get('LOOK_SECONDS', 0))

    def answer(admin, reader, pictures, **options):
        expect(options['wanted'] == [member], str(options))
        if not got:
            time.sleep(wait)                    # a slow computer: LOOK_SECONDS=75 is longer than the app waits for anything else
        for data, date, guess in pictures:
            with Image.open(io.BytesIO(data)) as copy:
                expect(copy.format == 'JPEG' and copy.size == (480, 320) and not copy.info.get('exif') and guess and date[:7] == '2023-11', str(copy.info))
        got.append(len(pictures))
        return [('family', 'unsure', 'no')[n % 3] for n in range(len(pictures))]

    with mock.patch.object(album.server.apps.looks, 'reader', lambda: True), mock.patch.object(people_look, 'ask', answer), \
            mock.patch.object(people_look, 'learned', lambda found: {member}):
        expect(ask(8) == 'finished 3 3 0' and got == [8], str(got))
        expect(ask(12) == 'finished 5 4 0' and got == [8, 4], str(got))
        expect(ask(12) == 'finished 5 4 0' and got == [8, 4], 'It asked about the same photo twice')
    expect(all(c['encrypted'] or c['path'] == INFO for c in album.calls), 'A copy went over plain HTTP')
    print('Photos without names: small copies over the encrypted port, each one asked once', flush=True)


def run(root, binary):
    pictures, randomizer = root / 'pictures', random.Random(5)
    pictures.mkdir()
    for n in range(16):
        Image.frombytes('RGB', (32, 24), randomizer.randbytes(2304)).resize((480, 320)).save(pictures / f'sample-{n}.png')
    original = lambda n: (pictures / f'sample-{n}.png').read_bytes()
    said = []

    def step(album, computer, name, extra='', code=0):
        place = root / computer
        (place / 'state').mkdir(parents=True, exist_ok=True)
        album.calls.clear()
        done = subprocess.run([binary, str(album.server.server_port), pictures, place / 'state', place / 'keys.json', name, str(extra)],
                              capture_output=True, text=True, encoding='utf-8', timeout=180)
        said.append(done.stdout + done.stderr)
        expect(done.returncode == code, f'{computer}, {name}: {done.returncode} instead of {code}\n{said[-1]}')
        return done.stdout.strip()

    def key(computer):
        """What this computer keeps: the key of its only album, or None."""
        kept = json.loads((root / computer / 'keys.json').read_text(encoding='utf-8'))
        return next(iter(kept.values())).get('connection', {}).get('key')

    def only_asked(album, problem, answer):
        """It stopped, and neither port got a photo or a key."""
        expect(answer.startswith('stopped ' + problem), f'{problem} expected: {answer}')
        expect(all(c['path'] == INFO and 'authorization' not in c['headers'] for c in album.calls), f'{problem}: {album.calls}')

    album = Album(root / 'album')
    member, other = list(album.people())[:2]
    step(album, 'nameless', 'choose')
    step(album, 'nameless', 'send', 0)
    # The first question for the details belongs to this check: the app asks when the person connects.
    expect(album.calls[0]['path'] == INFO and same_as_preview_5(album.calls[1:]), 'Without a code the engine sends something else than Preview 5')
    expect(not any(c['encrypted'] for c in album.calls) and album.arrived()['sample-0'][1] is None, 'A connection without a code')
    expect(not any(p['libraries'] for p in album.people().values()), 'Days without a code')
    print('Without a code: the same calls as Preview 5', flush=True)

    code = album.ask('/code', member=member)['code']
    expect(step(album, 'mac', 'connect', f'{code[:4]} {code[4:8]} {code[8:]}') == 'connected ' + member, 'Not connected')
    expect([(c['encrypted'], c['path']) for c in album.calls] == [(False, INFO), (True, INFO), (True, '/api/import/connect')], str(album.calls))
    listed, = album.people()[member]['connections']
    expect((listed['name'], listed['app'], listed['state']) == ('FamilyMac', 'mac', 'active'), str(listed))
    step(album, 'mac', 'choose')
    step(album, 'mac', 'send', 4)
    plain, safe = [[c for c in album.calls if c['encrypted'] is way] for way in (False, True)]
    expect([c['path'] for c in plain] == [INFO], 'More than the open question went over plain HTTP')
    secret = key('mac')
    expect(all((c['headers'].get('authorization') == 'Bearer ' + secret) != (c['path'] == INFO) for c in safe), 'The key was missing or went too far')
    for n in range(4, 8):
        expect(album.arrived()[f'sample-{n}'] == (member, listed['id'], original(n)), f'sample-{n} is changed or belongs to nobody')
    print('With a code: the photos arrive for the right person, all over the encrypted port', flush=True)

    # The port closes, for example because the album could not open it again.
    album.server.apps.stop()
    only_asked(album, 'silent', step(album, 'mac', 'send', 8, code=3))
    expect(key('mac') == secret, 'The key is lost')
    port = album.server.server_port
    album.close()

    # The same album answers with another certificate, as after a restore.
    mine = Path(album.server.apps.path)
    kept = mine.read_bytes()
    mine.unlink()
    album = Album(root / 'album', port)
    album.ask('/code', member=other)
    only_asked(album, 'otherAlbum', step(album, 'mac', 'send', 8, code=3))
    expect(not any(c['encrypted'] for c in album.calls), 'It asked an album with another certificate')
    album.close()
    mine.write_bytes(kept)
    mine.chmod(0o600)
    album = Album(root / 'album', port)
    step(album, 'mac', 'send', 8)
    expect(album.arrived()['sample-8'][:2] == (member, listed['id']), 'It does not go on with its key')
    print('Without the encrypted port, or with another certificate, it stops and says so', flush=True)

    # An administrator removes this computer while another one stays connected.
    step(album, 'second', 'connect', album.ask('/code', member=other)['code'])
    album.ask('/disconnect', connection=listed['id'])
    expect(step(album, 'mac', 'send', 12, code=3).startswith('stopped ended') and key('mac') is None, 'A removed computer goes on')
    only_asked(album, 'ended', step(album, 'mac', 'send', 12, code=3))
    expect('sample-12' not in album.arrived(), 'A removed computer sent a photo')
    step(album, 'mac', 'connect', album.ask('/code', member=member)['code'])
    step(album, 'mac', 'leave', 12, code=73)

    # The app was closed after the last photo. The album checks them alone and moves the day.
    libraries = lambda: album.people()[member]['libraries']
    for _ in range(300):
        if libraries()[0]['photos'] == {'from': None, 'to': '2023-11-18'}:
            break
        time.sleep(.1)
    expect(album.arrived()['sample-12'][0] == member and key('mac') not in (None, secret), 'The new code does not work')
    print('A removed computer sends nothing until it has a new code', flush=True)
    old, = libraries()
    expect(old['photos'] == {'from': None, 'to': '2023-11-18'} and old['members'], f'The day did not move: {old}')
    # A new computer of the same person sends the same photos again, from 30 days before that day.
    step(album, 'laptop', 'connect', album.ask('/code', member=member)['code'])
    step(album, 'laptop', 'choose')
    told = step(album, 'laptop', 'goon', 12)
    new, = libraries()
    expect(told == 'sent 0 from 2023-10-19' and new['library'] != old['library'] and new['photos'] == old['photos'], f'{told}, {new}')
    expect(all(not p['libraries'] for m, p in album.people().items() if m != member), 'Somebody else got the days')
    print('A closed app does not stop the day, and a new computer goes on from there', flush=True)

    look(album, member, lambda number: step(album, 'laptop', 'look', number))
    album.close()

    keys = [secret, key('mac'), key('second'), key('laptop')]
    seen = '\n'.join(said) + ''.join(p.read_text(encoding='utf-8', errors='replace') for p in root.glob('*/state/**/*') if p.is_file())
    expect('sample-4' in seen and all(keys) and not any(k in seen for k in keys), 'A key is in the history or in what the app says')
    print('No key in the history files or in any text', flush=True)


if __name__ == '__main__':
    subprocess.run(['swift', 'build', '--product', 'ConnectJourney'], cwd=ROOT, check=True)
    binary = Path(subprocess.check_output(['swift', 'build', '--show-bin-path'], cwd=ROOT, text=True).strip()) / 'ConnectJourney'
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as temp, mock.patch.object(import_codes, 'OFFERED', True):
        run(Path(temp), binary)
    # Writes one entry into the login keychain and removes it. Elsewhere only when asked: it may be somebody's own Mac.
    if '--keychain' in sys.argv or os.environ.get('RUNNER_ENVIRONMENT') == 'github-hosted':
        done = subprocess.run([binary, 'keychain', secrets.token_hex(16)], check=True, capture_output=True, text=True, timeout=60)
        print('Keychain:', done.stdout.strip())
