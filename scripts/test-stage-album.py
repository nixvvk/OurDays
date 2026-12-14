"""Exercise the isolated album without an external host."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import socket

root = Path(__file__).resolve().parents[1]
with tempfile.TemporaryDirectory() as work:
    state = Path(work).resolve() / 'state'
    with socket.socket() as test:
        test.bind(('127.0.0.1', 0))
        port = test.getsockname()[1]
    command = [sys.executable, '-I', '-B', str(root / 'scripts/stage-album.py'),
               '--state', str(state), '--port', str(port)]
    state.mkdir(mode=0o700)
    guard = state / 'occupied'
    guard.write_bytes(b'untouched')
    assert subprocess.run(command, capture_output=True).returncode and guard.read_bytes() == b'untouched'
    guard.unlink()
    process = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    try:
        until = time.monotonic() + 120
        while not (state / 'demo-login').exists():
            if process.poll() is not None or time.monotonic() > until:
                raise RuntimeError('Test album did not start')
            time.sleep(.2)
        secret = (state / 'demo-login').read_bytes().splitlines()[1]
        subprocess.run([sys.executable, str(root / 'scripts/check-install.py'),
                        f'http://127.0.0.1:{port}'], check=True)
    finally:
        process.terminate()
        out, err = process.communicate(timeout=90)
    assert secret and secret not in out + err
    if os.name == 'posix':
        assert process.returncode == 0 and not list(state.iterdir())
    print('Isolated test passed')
