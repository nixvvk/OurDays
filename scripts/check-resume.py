"""Interrupt the real Mac transfer midway through 1,001 distinct synthetic files."""
from pathlib import Path
import random
import subprocess
import sys
import tempfile
import threading
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'album'))
import local_album


def run(root, binary, changed=False):
    source = root / 'source'
    source.mkdir()
    randomizer = random.Random(72)
    for n in range(4 if changed else 1001):
        image = Image.frombytes('RGB', (32, 24), randomizer.randbytes(32 * 24 * 3))
        image.resize((192, 144)).save(source / f'sample-{n}.png')
    server, _ = local_album.build(root / 'album', port=0, empty=True,
                                  document_check=lambda _: {'suspected': False, 'reason': ''})
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        if changed:
            # The second receipt is on the server only. Exclude its person before resuming.
            args = [binary, str(server.server_port), source]
            if subprocess.run([*args, 'pause'], timeout=90).returncode != 73:
                raise RuntimeError('No interrupted batch')
            subprocess.run([*args, 'exclude'], timeout=90, check=True)
            with server.uploads.connect() as db:
                rows = db.execute('SELECT f.client,f.status,b.published FROM upload_files f '
                                  'JOIN upload_batches b ON b.id=f.batch').fetchall()
            withheld = [(status, done) for key, status, done in rows if key == 'sample-1']
            if len(withheld) != 1 or withheld[0][1] or withheld[0][0] == 'published':
                raise RuntimeError('Excluded file was sent again or finished')
            if sorted(key for key, status, _ in rows if status == 'published') != ['sample-0', 'sample-2', 'sample-3']:
                raise RuntimeError('Resume lost or repeated a selection')
            print('Excluded receipt remained unfinished and three eligible photos were placed', flush=True)
            return
        for phase in ('interrupt', 'resume', 'replay'):
            result = subprocess.run([binary, str(server.server_port), source, phase], timeout=900)
            expected = 73 if phase == 'interrupt' else 0
            if result.returncode != expected:
                raise RuntimeError(f'{phase} stopped with code {result.returncode} instead of {expected}')
            with server.uploads.connect() as db:
                rows = db.execute('SELECT client,id,status FROM upload_files').fetchall()
            count = 501 if phase == 'interrupt' else 1001
            if len(rows) != count or len({r[0] for r in rows}) != count:
                raise RuntimeError(f'{phase} missing or repeated upload')
            if phase != 'interrupt':
                for client, identifier, status in rows:
                    original = server.uploads.original(identifier)
                    if status != 'published' or original.read_bytes() != (source / (client + '.png')).read_bytes():
                        raise RuntimeError('Unpublished or altered original')
            print(f'{phase} verified {count} unique uploads', flush=True)
    finally:
        server.shutdown()
        thread.join()
        server.server_close()
        server.uploads.close()


if __name__ == '__main__':
    subprocess.run(['swift', 'build', '--product', 'ResumeChecks'], cwd=ROOT, check=True)
    output = subprocess.check_output(['swift', 'build', '--show-bin-path'], cwd=ROOT, text=True)
    with tempfile.TemporaryDirectory() as temp:
        run(Path(temp), Path(output.strip()) / 'ResumeChecks', changed=True)
    with tempfile.TemporaryDirectory() as temp:
        run(Path(temp), Path(output.strip()) / 'ResumeChecks')
