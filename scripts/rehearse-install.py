"""Follow the public starter commands in an empty directory using only the example configuration."""
from contextlib import contextmanager
import http.client
import json
import os
from pathlib import Path
import re
import secrets
import subprocess
import sys
import tempfile
import time

REPO = Path(__file__).resolve().parents[1]
ALBUM = REPO / 'album'


@contextmanager
def running(root, program, *args):
    # The demo command prints an ephemeral password. Keep all child output private.
    log = root / 'process-output'
    with log.open('wb') as output:
        server = subprocess.Popen([sys.executable, '-B', program, *args, '--port', '0'],
                                  cwd=ALBUM, stdin=subprocess.DEVNULL, stdout=output, stderr=subprocess.STDOUT)
        try:
            until = time.monotonic() + 180
            while time.monotonic() < until:
                if server.poll() is not None:
                    raise RuntimeError('Startup failed')
                if log.stat().st_size:
                    text = log.read_bytes()
                    if b'Stop with Ctrl+C' in text:
                        match = re.search(rb'http://127\.0\.0\.1:([1-9][0-9]{0,4})/', text)
                        if not match:
                            raise RuntimeError('Missing loopback URL')
                        yield int(match.group(1))
                        return
                time.sleep(.15)
            raise RuntimeError('Startup timed out')
        finally:
            if server.poll() is None:
                server.terminate()
                try:
                    server.wait(timeout=20)
                except subprocess.TimeoutExpired:
                    server.kill()
                    server.wait()
                    raise


def check(port):
    subprocess.run([sys.executable, '-B', 'scripts/check-install.py', f'http://127.0.0.1:{port}'],
                   cwd=REPO, check=True, timeout=150)


def request(port, path, body=None):
    connection = http.client.HTTPConnection('127.0.0.1', port, timeout=10)
    try:
        connection.request('POST' if body else 'GET', path, body, {'Content-Type': 'application/json'})
        result = connection.getresponse()
        if result.status != 200:
            raise RuntimeError('Unexpected response')
        return json.load(result)
    finally:
        connection.close()


def rehearse(root):
    with running(root, 'local_album.py', '--folder', root / 'demo') as port:
        check(port)
        if request(port, '/api/library')['totalPhotos'] < 1:
            raise RuntimeError('The demo should contain photos')
    print('Demo passed', flush=True)
    family = root / 'family.json'
    family.write_bytes((ALBUM / 'config/family.example.json').read_bytes())
    folder = root / 'private album'
    args = ('--folder', folder, '--family', family, '--this-computer-only')
    with running(root, 'home_album.py', *args) as port:
        if request(port, '/api/library')['totalPhotos'] or request(port, '/api/admin/session')['configured']:
            raise RuntimeError('The new album should be empty')
    password = secrets.token_urlsafe(24)
    result = subprocess.run([sys.executable, '-B', 'home_album.py', 'add-admin', 'Tester', '--folder', folder],
                            cwd=ALBUM, input=((password + '\n') * 2).encode(), capture_output=True,
                            timeout=45, start_new_session=(os.name != 'nt'))
    if result.returncode:
        raise RuntimeError('Administrator setup failed')
    with running(root, 'home_album.py', *args) as port:
        check(port)
        request(port, '/api/admin/login', json.dumps({'name': 'Tester', 'password': password}))
    print('Separate empty album, new administrator, restart and sign-in passed')


if __name__ == '__main__':
    with tempfile.TemporaryDirectory() as directory:
        rehearse(Path(directory))
