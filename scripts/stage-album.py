"""A disposable, fictional album. Run as a dedicated account with no family access."""
import argparse
import os
from pathlib import Path
import signal
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]


def start(state, port):
    state = state.expanduser().absolute()
    if state.resolve() != state or state.is_relative_to(ROOT) or not 1024 <= port <= 65535:
        raise ValueError('Choose a dedicated state directory outside the checkout and an unprivileged port')
    if hasattr(os, 'geteuid') and os.geteuid() == 0:
        raise ValueError('Run staging as a separate unprivileged account')
    state.mkdir(mode=0o700, parents=True, exist_ok=True)
    if os.name == 'posix' and (state.stat().st_uid != os.getuid() or state.stat().st_mode & 0o077):
        raise ValueError('The staging account alone must own and access the directory')
    if any(state.iterdir()):
        raise ValueError('The staging directory must be empty. Check for an existing service first')
    for key in ('ALBUM_CONFIG', 'OURDAYS_BACKUP_FAMILY', 'FAMILY_ALBUM_ADMIN_PASSWORD_FILE'):
        os.environ.pop(key, None)
    if (ROOT / 'album/config/family.json').exists() or (ROOT / 'album/config/album.tsv').exists():
        raise ValueError('Use a clean public export with no family files')
    sys.path.insert(0, str(ROOT / 'album'))
    import local_album
    with tempfile.TemporaryDirectory(dir=state) as work:
        server, facts = local_album.build(work, port=port)
        try:
            if server.server_address != ('127.0.0.1', port):
                raise RuntimeError('Expected a loopback listener')
            with (state / 'demo-login').open('x', encoding='utf-8') as f:
                os.chmod(f.name, 0o600)
                f.write(facts['admin'] + '\n' + facts['password'] + '\n')
            print('Fictional test album on loopback. Restart to reset. No family uploads.', flush=True)
            server.serve_forever()
        finally:
            server.server_close()
            server.uploads.close()
            (state / 'demo-login').unlink(missing_ok=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--state', type=Path, required=True)
    parser.add_argument('--port', type=int, default=8871)
    args = parser.parse_args()
    def stop(*_):
        raise KeyboardInterrupt
    signal.signal(signal.SIGTERM, stop)
    try:
        start(args.state, args.port)
    except KeyboardInterrupt:
        pass
    except ValueError as exc:
        sys.exit(str(exc))
