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


def run(root, binary):
    source = root / 'source'
    source.mkdir()
    randomizer = random.Random(72)
    for n in range(1001):
        image = Image.frombytes('RGB', (32, 24), randomizer.randbytes(32 * 24 * 3))
        image.resize((192, 144)).save(source / f'sample-{n}.png')
    server, _ = local_album.build(root / 'album', port=0, empty=True,
                                  document_check=lambda _: {'suspected': False, 'reason': ''})
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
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
        run(Path(temp), Path(output.strip()) / 'ResumeChecks')
