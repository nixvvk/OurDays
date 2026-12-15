"""Exercise the real Windows WPF desktop window against a disposable Our Days service on loopback.

Run on Windows (with .NET 10, Node and album/hosting/requirements.txt installed):
    python windows/check_ui.py
"""
import datetime
import json
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import threading
import time
from urllib.request import build_opener, ProxyHandler

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'album'))
from hosting.shared_edits import serve


class HoldSecondUploadProxy:
    """Tiny loopback TCP proxy that delays the second file POST so the UI can close mid-batch."""

    def __init__(self, target_port):
        self.target_port = target_port
        self.hold_second = True
        self.uploads_seen = 0
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self._sock.bind(('127.0.0.1', 0))
        self.port = self._sock.getsockname()[1]
        self._sock.listen(16)
        self._sock.settimeout(0.2)
        self._thread = threading.Thread(target=self._accept_loop, daemon=True)
        self._thread.start()

    def _accept_loop(self):
        while not self._stop.is_set():
            try:
                client, _ = self._sock.accept()
            except socket.timeout:
                continue
            except OSError:
                break
            threading.Thread(target=self._handle, args=(client,), daemon=True).start()

    def _handle(self, client):
        with client:
            client.settimeout(10)
            head = b''
            while b'\r\n\r\n' not in head:
                chunk = client.recv(4096)
                if not chunk:
                    return
                head += chunk
                if len(head) > 65536:
                    return
            first_line = head.split(b'\r\n', 1)[0].decode('ascii', errors='replace')
            is_file_upload = first_line.startswith('POST /api/uploads/batches/') and '/files ' in first_line
            delay = False
            if is_file_upload:
                with self._lock:
                    self.uploads_seen += 1
                    if self.hold_second and self.uploads_seen >= 2:
                        delay = True
            if delay:
                # Hold before forwarding to the real service so closing MainWindow leaves file #2 unsent.
                self._stop.wait(5.0)
                return
            with socket.create_connection(('127.0.0.1', self.target_port), timeout=10) as upstream:
                upstream.sendall(head)
                # Forward remaining request body + response bi-directionally until close.
                def pipe(src, dst):
                    try:
                        while True:
                            data = src.recv(16384)
                            if not data:
                                break
                            dst.sendall(data)
                    except OSError:
                        pass
                    finally:
                        try:
                            dst.shutdown(socket.SHUT_WR)
                        except OSError:
                            pass
                t1 = threading.Thread(target=pipe, args=(client, upstream), daemon=True)
                t2 = threading.Thread(target=pipe, args=(upstream, client), daemon=True)
                t1.start()
                t2.start()
                t1.join(timeout=30)
                t2.join(timeout=30)

    def close(self):
        self._stop.set()
        try:
            self._sock.close()
        except OSError:
            pass
        self._thread.join(timeout=2)


def build_desktop_exe():
    project = ROOT / 'windows' / 'Desktop' / 'Desktop.csproj'
    subprocess.run(['dotnet', 'build', str(project), '-c', 'Debug', '--nologo', '-v', 'q'], check=True)
    exe = ROOT / 'windows' / 'Desktop' / 'bin' / 'Debug' / 'net10.0-windows' / 'OurDays.exe'
    if not exe.exists():
        raise FileNotFoundError(f'Expected built desktop app at {exe}')
    return exe


def run_ui(exe, args, result_file):
    cmd = [str(exe), '--verify-ui', *args, '--result-file', str(result_file)]
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=120, check=False)
    if not result_file.exists():
        raise RuntimeError(f'OurDays.exe exited {proc.returncode} without result file:\n{proc.stdout}\n{proc.stderr}')
    data = json.loads(result_file.read_text(encoding='utf-8'))
    if proc.returncode != 0 or not data.get('ok'):
        raise RuntimeError(f'UI check failed ({data.get("mode")}): {data.get("error") or proc.stderr}')
    return data


def run(root):
    if sys.platform != 'win32':
        raise RuntimeError('windows/check_ui.py starts the real WPF window and must run on Windows.')

    folder = root / 'weekend'
    subprocess.run(['node', str(ROOT / 'demo/weekend.mjs'), str(folder)], check=True)
    weekend = json.loads((folder / 'weekend.json').read_text(encoding='utf-8'))
    # Match two photos to Iv (so mid-import close can happen after photo 1) and keep Kit out.
    for i, labels in enumerate([['Iv'], ['Iv', 'Kit'], ['Iv']]):
        picture = weekend['photos'][i]
        stamp = datetime.datetime(2026, 9, 5, 10 + i, 0, tzinfo=datetime.timezone.utc)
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

    exe = build_desktop_exe()
    server = serve(web, root / 'album.sqlite3', 0, hosts={'127.0.0.1'}, uploads=True)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    proxy = HoldSecondUploadProxy(server.server_address[1])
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
            raise RuntimeError('Album upload worker did not become ready in time.')

        state_dir = root / 'state'
        proxy_url = f'http://127.0.0.1:{proxy.port}/'

        # 1. Start the real window, walk all 5 steps, tag frame-4.png as Pip, and close mid-import after photo 1.
        run_ui(exe, [
            '--url', proxy_url,
            '--folder', str(folder),
            '--state-dir', str(state_dir),
            '--mode', 'interrupt-after-1',
            '--keep-out', 'Kit',
            '--tag-file', 'frame-4.png',
            '--tag-member', 'Pip',
            '--tag-date', '2026-09-05',
        ], root / 'res-1.json')

        # 2. Reopen the real window, click "Resume import", and finish the batch cleanly.
        proxy.hold_second = False
        run_ui(exe, [
            '--url', proxy_url,
            '--folder', str(folder),
            '--state-dir', str(state_dir),
            '--mode', 'resume',
        ], root / 'res-2.json')

        with server.uploads.connect() as db:
            rows = db.execute('SELECT id, name, status FROM upload_files').fetchall()
        assert len(rows) == 3 and all(r[2] == 'published' for r in rows), f'Unexpected rows: {rows}'

        photos = [p for e in get('library/year/2026')['events'] for p in e['photos']]
        assert len(photos) == 3, f'Expected 3 published photos, got {len(photos)}'
        assert sorted(p['people'] for p in photos) == [['Ivy'], ['Ivy'], ['Pip']]

        # 3. Third window run walks all 5 steps again and verifies 0 new photos are sent.
        run_ui(exe, [
            '--url', proxy_url,
            '--folder', str(folder),
            '--state-dir', str(state_dir),
            '--mode', 'second-run',
        ], root / 'res-3.json')

        with server.uploads.connect() as db:
            rows_after = db.execute('SELECT id, name, status FROM upload_files').fetchall()
        assert len(rows_after) == 3, f'Second run sent extra photos: {rows_after}'
        print('Real Windows desktop window verified end-to-end against live album service (all 5 steps, mid-import close, resume, repeat).')
    finally:
        proxy.close()
        server.shutdown()
        server.server_close()
        server.uploads.close()
        thread.join()


if __name__ == '__main__':
    if not __debug__:
        raise RuntimeError('Run without Python optimization to keep assertions enabled.')
    with tempfile.TemporaryDirectory(prefix='ourdays-win-ui-') as tmp:
        run(Path(tmp))
