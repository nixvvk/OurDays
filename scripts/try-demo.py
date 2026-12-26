"""Run a temporary Our Days album, optionally installing its packages in a fresh virtual environment."""
import argparse
import gc
import os
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile
import threading
import venv

ROOT = Path(__file__).resolve().parents[1]
ALBUM = ROOT / 'album'


def check():
    sys.path.insert(0, str(ALBUM))
    import local_album
    probe = runpy.run_path(str(ROOT / 'scripts/check-install.py'))['check']
    with tempfile.TemporaryDirectory() as folder:
        server, facts = local_album.build(folder, port=0)
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            if not facts['photos'] or not facts['events'] or facts['members'] == []:
                return 1
            return probe(facts['address'])
        finally:
            server.shutdown()
            worker.join()
            server.server_close()
            server.uploads.close()
            # Release cycles held by SQLite statements before Windows removes the folder.
            gc.collect()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--install', action='store_true', help='download demo dependencies into a temporary environment')
    parser.add_argument('--check', action='store_true', help='verify the demo on a spare port, print no login and exit')
    parser.add_argument('--port', type=int, default=8770, help='loopback port for the interactive demo')
    args = parser.parse_args()
    sys.path.insert(0, str(ALBUM))
    import python_version
    if sys.version_info < (3, 12):
        parser.exit(2, python_version.wrong_python() + '\n')
    if not 1024 <= args.port <= 65535:
        parser.error('Choose a port between 1024 and 65535')
    if not args.check and (later := python_version.for_your_own_album()):
        print(later, flush=True)
    if args.install:
        with tempfile.TemporaryDirectory(prefix='ourdays-environment-') as folder:
            python = Path(folder) / ('Scripts/python.exe' if os.name == 'nt' else 'bin/python')
            venv.EnvBuilder(with_pip=True).create(folder)
            subprocess.run([str(python), '-m', 'pip', 'install', '--disable-pip-version-check',
                            '-r', str(ALBUM / 'hosting/requirements.txt')], check=True)
            entry = [str(Path(__file__).resolve()), '--check'] if args.check else [
                str(ALBUM / 'local_album.py'), '--port', str(args.port)]
            return subprocess.call([str(python), '-B', *entry])
    try:
        import PIL, pillow_heif
    except ImportError:
        parser.error('Run with --install for a temporary environment or use the album setup Python')
    if args.check:
        return check()
    return subprocess.call([sys.executable, '-B', str(ALBUM / 'local_album.py'), '--port', str(args.port)])


if __name__ == '__main__':
    sys.path.append(str(ROOT / 'scripts'))
    from tell_us import AFTER_DEMO
    code = 0
    try:
        code = main()
    except KeyboardInterrupt:
        pass
    except SystemExit as stopped:       # an option that does not fit, --help, or a Python that is too old
        code = stopped.code
    # A person has looked at the demo, or it did not start. --check is for programs.
    if not {'--check', '-h', '--help'} & set(sys.argv):
        print(AFTER_DEMO, flush=True)
    sys.exit(code)
