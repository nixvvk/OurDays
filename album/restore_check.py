"""Rehearse a restore on loopback. Standard output contains counts only."""
import argparse
import contextlib
import hashlib
import http.client
import json
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import threading
from pathlib import Path


def digest(path):
    value = hashlib.sha256()
    with path.open('rb') as f:
        for part in iter(lambda: f.read(1024 * 1024), b''):
            value.update(part)
    return value.hexdigest()


def totals(db, port):
    result = {}
    with contextlib.closing(sqlite3.connect(db.resolve().as_uri() + '?mode=ro', uri=True)) as con:
        con.execute('BEGIN')
        for label, table in [('stacks', 'photo_stacks'), ('answers', 'person_choice'),
                             ('administrators', 'admins'), ('birthdays', 'person_birthday')]:
            result[label] = con.execute(f'SELECT count(*) FROM {table}').fetchone()[0]
    with contextlib.closing(http.client.HTTPConnection('127.0.0.1', port, timeout=90)) as client:
        client.request('GET', '/api/library')
        response = client.getresponse()
        if response.status != 200:
            raise ValueError('Library did not open')
        data = json.loads(response.read())
    for key in ('totalPhotos', 'totalEvents'):
        if type(data[key]) is not int:
            raise ValueError('Bad count')
        result[key] = data[key]
    return result


def rehearse(source, scratch):
    root = source.resolve(strict=True)
    if scratch.resolve().is_relative_to(root):
        raise ValueError('Use another disk')
    mark = root / 'ALBUM-BACKUP.json'
    if mark.is_symlink():
        raise ValueError('Linked marker')
    raw = mark.read_bytes()
    record = json.loads(raw)
    name = record['database']
    if not re.fullmatch(r'edits-[0-9-]+\.sqlite3', name):
        raise ValueError('Invalid database name')
    with tempfile.TemporaryDirectory(dir=scratch) as fresh:
        folder = Path(fresh)
        db, family = folder / 'album.sqlite3', folder / 'family.json'
        for path, target, key in [(root / 'database' / name, db, 'databaseSHA256'),
                                  (root / 'private/family.json', family, 'familySHA256')]:
            if path.resolve(strict=True) != path:
                raise ValueError('Linked file')
            shutil.copyfile(path, target)
            if digest(target) != record[key]:
                raise ValueError('Check failed')
        with contextlib.closing(sqlite3.connect(db)) as con, con:
            if con.execute('PRAGMA integrity_check').fetchall() != [('ok',)]:
                raise ValueError('Damaged database')
            con.execute("DELETE FROM settings WHERE key LIKE 'backup.%'")
            if con.execute("SELECT 1 FROM upload_files WHERE status IN ('queued','processing')").fetchone():
                raise ValueError('Unfinished uploads')
        count = size = 0
        for part in ('uploads/images', 'uploads/originals', 'site/assets', 'site/media'):
            tree = root / part
            if tree.resolve() != tree:
                raise ValueError('Linked folder')
            dest = folder / part.replace('site/', 'web/')
            for entry in tree.rglob('*'):
                if entry.is_symlink() or entry.resolve() != entry:
                    raise ValueError('Linked entry')
                if entry.is_dir() or entry.name.endswith('.part'):
                    continue
                target = dest / entry.relative_to(tree)
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(entry, target)
                size += target.stat().st_size
                count += 1
        if (count, size) != (record['files'], record['bytes']) or mark.read_bytes() != raw:
            raise ValueError('Incomplete or changing backup')
        # The worker must exit before deleting its data. Windows locks live SQLite handles.
        command = ('import sys; sys.path.insert(0,sys.argv[1]); '
                   'from restore_check import inspect_copy, Path, json; '
                   'print(json.dumps(inspect_copy(Path(sys.argv[2]))))')
        child = subprocess.run([sys.executable, '-I', '-B', '-c', command,
                                str(Path(__file__).resolve().parent), str(folder)],
                               capture_output=True, timeout=600)
        if child.returncode:
            raise ValueError('Restored service did not start')
        result = json.loads(child.stdout)
        if not isinstance(result, dict) or len(result) != 6 or not all(type(v) is int for v in result.values()):
            raise ValueError('Unexpected restore response')
        return result


def inspect_copy(folder):
    import home_album
    server, _ = home_album.build(folder, folder / 'family.json', port=0, this_computer_only=True)
    worker = threading.Thread(target=server.serve_forever, daemon=True)
    worker.start()
    try:
        return totals(folder / 'album.sqlite3', server.server_port)
    finally:
        server.shutdown()
        worker.join()
        server.server_close()
        server.uploads.close()


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--live-db', type=Path)
    mode.add_argument('--backup', type=Path)
    parser.add_argument('--port', type=int, default=8770)
    parser.add_argument('--scratch', type=Path)
    args = parser.parse_args()
    try:
        if args.backup and not args.scratch:
            parser.error('Choose an existing private scratch directory with --scratch')
        report = totals(args.live_db, args.port) if args.live_db else rehearse(args.backup, args.scratch)
    except (Exception, SystemExit):
        raise SystemExit('Check failed. Verify the local port, settings, space and completed backup. See hosting/README.md.') from None
    print(json.dumps(report, sort_keys=True))
