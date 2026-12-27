"""Rehearse a restore on loopback. Standard output contains counts only."""
import argparse
import contextlib
import datetime
import os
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


COUNTS = ('stacks', 'answers', 'administrators', 'birthdays', 'totalPhotos', 'totalEvents')
SETS = ('visibleSHA256', 'hiddenSHA256')
PARTS = ('uploads/images', 'uploads/originals', 'uploads/video', 'uploads/music', 'site/assets', 'site/media')


class DrillFailure(ValueError):
    """Fixed messages only. Never echo marker contents, file names or photo IDs."""


class BackupFault(DrillFailure):
    """Evidence of a missing or inconsistent backup component."""


class ReportError(DrillFailure):
    def __init__(self, counts):
        self.counts = counts
        super().__init__('The check finished but the report folder could not be updated. Check access and free space.')


class Mismatch(BackupFault):
    def __init__(self, checks):
        self.checks = checks
        super().__init__('Restore mismatch in ' + ', '.join(checks) + '.')


def save_report(directory, raw, state, checks=(), verify_media=False):
    """Write a small private result atomically. The digest binds it to this exact backup."""
    data = {'at': datetime.datetime.now(datetime.timezone.utc).isoformat(),
            'proof': hashlib.sha256(raw).hexdigest(), 'state': state, 'checks': list(checks)}
    if verify_media:
        data['mediaRequested'] = True
    target = directory / '.ourdays-drill.json'
    if target.is_symlink() or (target.exists() and not target.is_file()):
        raise DrillFailure('Choose a private report folder.')
    stream = tempfile.NamedTemporaryFile(dir=directory, delete=False)
    draft = Path(stream.name)
    try:
        with stream:
            stream.write(json.dumps(data).encode('ascii'))
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(draft, target)
    finally:
        draft.unlink(missing_ok=True)


def archive_choice(record, explicit):
    if 'version' not in record:
        if any(key in record for key in ('archive', 'counts', *SETS)):
            raise BackupFault('Incomplete backup version.')
        if not explicit:
            raise DrillFailure('Older backup. Supply --catalog with the verified original /assets/ path.')
        return {'mode': 'files', 'path': explicit}
    if type(record['version']) is not int or record['version'] != 2 or explicit is not None:
        raise DrillFailure('Unsupported backup version or catalog override.')
    archive = record.get('archive')
    if not isinstance(archive, dict) or archive.get('mode') not in ('files', 'database'):
        raise BackupFault('Invalid archive mode.')
    return archive


def check_catalog(web, archive, folded, legacy):
    from hosting.shared_edits import catalog_file
    if not legacy and folded != (archive['mode'] == 'database'):
        raise BackupFault('Archive mode mismatch.')
    if folded and not legacy:
        if set(archive) != {'mode'}:
            raise BackupFault('Conflicting database archive record.')
        return None
    try:
        path = catalog_file(web, archive['path'])
        if not legacy and digest(path) != archive['sha256']:
            raise BackupFault('Catalog digest mismatch.')
        years = json.loads(path.read_text(encoding='utf-8'))['years']
        if not isinstance(years, list):
            raise ValueError
        checked = {}
        for year in years:
            url = year['url']
            if url == archive['path'] or url in checked:
                raise ValueError
            checked[url] = digest(catalog_file(web, url))
        if not legacy and checked != archive['years']:
            raise BackupFault('Year file digest mismatch.')
    except DrillFailure:
        raise
    except (FileNotFoundError, KeyError, TypeError, ValueError):
        raise BackupFault('Missing or invalid catalog or year file.') from None
    return archive['path']


def check_digests(block, actual):
    checks = {'grownUpSHA256':'grown-up answers', 'holdsSHA256':'processing holds', 'decisionsSHA256':'processing decisions',
              'checkpointsSHA256':'processing checkpoints'}
    failed = [label for key,label in checks.items() if not actual.get(key) or block.get(key) != actual[key]]
    if failed:
        raise Mismatch(failed)


def verify_processing(db, record, source_schema=None):
    """Use the source schema before any upgrades. No names or object ids in reports."""
    from hosting import processing_backup
    schema = db.execute('PRAGMA user_version').fetchone()[0]
    from hosting.shared_edits import SCHEMA_VERSION
    if schema > SCHEMA_VERSION:
        raise BackupFault(f'Backup uses a newer database version {schema}. This release supports up to {SCHEMA_VERSION}.')
    if schema < processing_backup.FIRST_SCHEMA and 'processing' not in record:
        return None
    block = record.get('processing')
    if isinstance(block, dict) and type(block.get('version')) is int and block['version'] > 1:
        raise BackupFault(f"Backup uses newer processing checks version {block['version']}.")
    if not isinstance(block, dict) or type(block.get('version')) is not int or block['version'] != 1:
        raise BackupFault('Missing or unsupported processing checks.')
    try:
        actual = processing_backup.proof(db, source_schema)
    except (sqlite3.Error, TypeError, ValueError):
        raise BackupFault('Unreadable processing decisions.') from None
    # Only a pre-Preview 6 source without the table can lack this check.
    # Return the complete proof so the scratch startup must preserve the empty set too.
    if 'grownUpSHA256' not in block and not db.execute(
            "SELECT 1 FROM sqlite_master WHERE name='person_grown_up'").fetchone():
        block = dict(block, grownUpSHA256=actual['grownUpSHA256'])
    check_digests(block, actual)
    return actual


def compare(record, result):
    expected = record.get('counts')
    if not isinstance(expected, dict):
        raise BackupFault('Missing backup counts.')
    different = [key for key in COUNTS if type(expected.get(key)) is not int or expected[key] != result[key]]
    for key in SETS:
        if record.get(key) != result[key]:
            different.append('visible photos' if key == 'visibleSHA256' else 'hidden photos')
    if different:
        raise Mismatch(different)


def visibility(server):
    # Use the running service's merged events and global hide rules, independent
    # of the projection that wrote the backup. Only digests leave the worker.
    hidden = server.admin.hidden_ids()
    visible, removed = set(), set()
    for event in server.store.events():
        target = removed if event.get('deleted') else visible
        target.update(p['id'] for p in event['photos'] if p['id'] not in hidden)

    def ids(values):
        return hashlib.sha256(json.dumps(sorted(values), separators=(',', ':')).encode('ascii')).hexdigest()

    return {'visibleSHA256': ids(visible), 'hiddenSHA256': ids(hidden | (removed - visible))}


def work_folder(path, root, kind, needed):
    try:
        folder = path.resolve(strict=True)
        if not folder.is_dir() or folder.is_relative_to(root):
            raise DrillFailure(f'Choose a private {kind} folder outside the backup.')
        if shutil.disk_usage(folder).free < needed:
            raise DrillFailure(f'Not enough free space in the {kind} folder.')
        with tempfile.NamedTemporaryFile(dir=folder) as probe:
            probe.write(b'check')
            probe.flush()
            os.fsync(probe.fileno())
        return folder
    except FileNotFoundError:
        raise DrillFailure(f'The {kind} folder does not exist.') from None
    except OSError:
        raise DrillFailure(f'Cannot write to the {kind} folder. Check access and free space.') from None


def read_marker(root, raw):
    """The marker of a backup and the bytes that a copy of it needs."""
    record = json.loads(raw)
    if not isinstance(record, dict) or type(record.get('bytes')) is not int or record['bytes'] < 0:
        raise BackupFault('Invalid backup size.')
    name = record.get('database')
    if not isinstance(name, str) or not re.fullmatch(r'edits-[0-9-]+\.sqlite3', name):
        raise BackupFault('Invalid backup database name.')
    try:
        return record, (record['bytes'] + (root / 'database' / name).stat().st_size
                        + (root / 'private/family.json').stat().st_size)
    except FileNotFoundError:
        raise BackupFault('The backup is missing its database or private settings.') from None


def backup_files(root):
    """(part, folder of the part, file) for every file of a backup that belongs to the album. Links are refused. `._name` is no
    album file: a Mac keeps attributes there on an exFAT disk."""
    for part in PARTS:
        tree = root / part
        if tree.resolve() != tree:
            raise BackupFault('Linked folder')
        for entry in tree.rglob('*'):
            if entry.is_symlink() or entry.resolve() != entry:
                raise BackupFault('Linked entry')
            if not entry.is_dir() and not entry.name.endswith('.part') and not entry.name.startswith('._'):
                yield part, tree, entry


def rehearse(source, scratch, catalog=None, report_dir=None, verify_media=False):
    root = source.resolve(strict=True)
    mark = root / 'ALBUM-BACKUP.json'
    if mark.is_symlink():
        raise ValueError('Linked marker')
    raw = mark.read_bytes()
    if report_dir is not None:
        report_dir = work_folder(report_dir, root, 'report', 4096)
        target = report_dir / '.ourdays-drill.json'
        if target.is_symlink() or (target.exists() and not target.is_file()):
            raise DrillFailure('Choose a private report folder with a replaceable report file.')
    try:
        record, required = read_marker(root, raw)
        scratch = work_folder(scratch, root, 'scratch', required + 50 * 1024 * 1024)
        counts = check_copy(root, scratch, catalog, mark, raw, record, verify_media)
    except (BackupFault, json.JSONDecodeError, UnicodeDecodeError) as exc:
        if report_dir is not None:
            save_report(report_dir, raw, 'failed', exc.checks if isinstance(exc, Mismatch) else (), verify_media)
        if isinstance(exc, BackupFault):
            raise
        raise DrillFailure('Invalid backup record.') from None
    except DrillFailure:
        raise  # An invalid option or work folder leaves the previous report intact.
    except Exception:
        if report_dir is not None:
            save_report(report_dir, raw, 'incomplete', verify_media=verify_media)
        raise DrillFailure('The restore check did not finish. Check free space, access and the local service, then run it again.') from None
    if report_dir is not None:
        try:
            save_report(report_dir, raw, 'passed' if catalog is None else 'unverified', verify_media=verify_media)
        except OSError:
            raise ReportError(counts) from None
    return counts


def check_copy(root, scratch, catalog, mark, raw, record, verify_media=False):
    with tempfile.TemporaryDirectory(dir=scratch) as fresh:
        folder = Path(fresh)
        return try_copy(folder, record, *take_copy(root, folder, catalog, mark, raw, record, verify_media))


def take_copy(root, folder, catalog, mark, raw, record, verify_media=False, progress=None):
    """Copy the backup into an empty folder, laid out as an album, and check every part of the copy against the marker.
    The backup is only read. Returns (catalog path or None, its database version, its processing proof) for `try_copy`."""
    if verify_media:
        from hosting.shared_edits import media_entry, media_list
        if 'version' not in record or 'mediaSHA256' not in record:
            raise DrillFailure('No media digest list. Make a fresh backup with OURDAYS_BACKUP_MEDIA_DIGESTS=1.')
        rate = 100 * 1024 * 1024
        seconds = max(1, (record['bytes'] + rate - 1) // rate)
        print(f'Estimated extra media check time is about {seconds} s at 100 MiB/s based on the recorded '
              'byte total. Many small files or slow disks can take longer.', file=sys.stderr, flush=True)
        media = []
    archive = archive_choice(record, catalog)
    db, _ = take_settings(root, folder, record)
    with contextlib.closing(sqlite3.connect(db)) as con, con:
        if con.execute('PRAGMA integrity_check').fetchall() != [('ok',)]:
            raise BackupFault('Damaged database')
        source_schema = con.execute('PRAGMA user_version').fetchone()[0]
        proof = verify_processing(con, record)
        folded = con.execute("SELECT 1 FROM settings WHERE key='archive.folded'").fetchone() is not None
        identity = con.execute("SELECT value FROM settings WHERE key='albumId'").fetchone()
        if identity or 'albumId' in record:
            if not identity or json.loads(identity[0]) != record.get('albumId'):
                raise BackupFault('Backup and database belong to different albums.')
        con.execute("DELETE FROM settings WHERE key LIKE 'backup.%'")
        for table in ('upload_files', 'video_files'):
            if (con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)).fetchone()
                    and con.execute(f"SELECT 1 FROM {table} WHERE status IN ('receiving','received','queued','processing')").fetchone()):
                raise BackupFault('Unfinished uploads')
    count = size = 0
    for part, tree, entry in backup_files(root):
        target = folder / part.replace('site/', 'web/') / entry.relative_to(tree)
        target.parent.mkdir(parents=True, exist_ok=True)
        if verify_media and target.exists():
            raise DrillFailure('File names collide on the scratch disk.')
        shutil.copyfile(entry, target)
        if verify_media and part != 'site/assets':
            media.append(media_entry(entry.relative_to(root).as_posix(), digest(target)))
        size += target.stat().st_size
        count += 1
        if progress:
            progress(size)
    catalog = check_catalog(folder / 'web', archive, folded, 'version' not in record)
    if mark.read_bytes() != raw:
        raise ValueError('Changing backup')
    if verify_media and media_list(media) != record['mediaSHA256']:
        raise BackupFault('Media digest mismatch. Check the backup before restoring.')
    if (count, size) != (record.get('files'), record['bytes']):
        raise BackupFault('Backup file count or size mismatch.')
    return catalog, source_schema, proof


def take_settings(root, folder, record):
    """The database and the family's settings of the backup, as they were saved."""
    db, family = folder / 'album.sqlite3', folder / 'family.json'
    for path, target, key in [(root / 'database' / record['database'], db, 'databaseSHA256'),
                              (root / 'private/family.json', family, 'familySHA256')]:
        if path.resolve(strict=True) != path:
            raise BackupFault('Linked file')
        shutil.copyfile(path, target)
        if digest(target) != record.get(key):
            raise BackupFault('Database or family file digest mismatch.')
    return db, family


def why(child):
    """The last words of a program that failed, and the line of our own code. `restore.py` shows them at the terminal;
    the backup check, whose messages are fixed, does not."""
    said = child.stderr.decode('utf-8', 'replace')
    last = next((line.strip() for line in reversed(said.splitlines()) if line.strip()), 'It said nothing.')
    here = str(Path(__file__).resolve().parent)
    lines = [(Path(name).name, number) for name, number in re.findall(r'File "(.+?)", line (\d+)', said) if name.startswith(here)]
    return f'{last[:300]} (code {child.returncode}' + (', {}, line {})'.format(*lines[-1]) if lines else ')')


def try_copy(folder, record, catalog, source_schema, proof):
    """Open the copy as an album, on this computer only, and compare what it shows with the marker. This changes its
    database, as the first start after a restore does. Returns the counts."""
    # The worker must exit before deleting its data. Windows locks live SQLite handles.
    command = ('import sys; sys.path.insert(0,sys.argv[1]); '
               'from restore_check import inspect_copy, Path, json; '
               'print(json.dumps(inspect_copy(Path(sys.argv[2]), sys.argv[3] or None, int(sys.argv[4]))))')
    child = subprocess.run([sys.executable, '-I', '-B', '-c', command,
                            str(Path(__file__).resolve().parent), str(folder), catalog or '', str(source_schema if proof else 0)],
                           capture_output=True, timeout=600)
    if child.returncode:
        raise ValueError(f'Restored service did not start. {why(child)}')
    try:
        result = json.loads(child.stdout)
    except ValueError:
        raise ValueError('Unexpected restore response') from None
    if proof and isinstance(result, dict):
        check_digests(proof, result.pop('processing', {}))
    if (not isinstance(result, dict) or set(result) != set(COUNTS + SETS)
            or not all(type(result[key]) is int for key in COUNTS)
            or not all(re.fullmatch('[a-f0-9]{64}', result[key]) for key in SETS)):
        raise ValueError('Unexpected restore response')
    if 'version' in record:
        compare(record, result)
    else:
        print('Older backup. No saved counts or visibility checks. Verify both independently.', file=sys.stderr)
    return {key: result[key] for key in COUNTS}


def inspect_copy(folder, catalog=None, source_schema=0):
    import home_album
    server, _ = home_album.build(folder, folder / 'family.json', port=0,
                                 this_computer_only=True, catalog=catalog, rehearsal=True)
    worker = threading.Thread(target=server.serve_forever, daemon=True)
    worker.start()
    try:
        result = totals(folder / 'album.sqlite3', server.server_port) | visibility(server)
        if source_schema:
            from hosting import processing_backup
            # Verify migrated rows under the source contract before starting a
            # new recovery epoch. Workers stay off throughout the rehearsal.
            with contextlib.closing(server.store.connect()) as db:
                result['processing'] = processing_backup.proof(db, source_schema)
            server.backup.initialize_generation()
            processing_backup.rebuild(server.admin)
        return result
    finally:
        server.shutdown()
        worker.join()
        server.server_close()
        server.uploads.close()


if __name__ == '__main__':
    # Isolated Python omits the script directory. Import the reviewed page builder from here.
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--live-db', type=Path)
    mode.add_argument('--backup', type=Path)
    parser.add_argument('--port', type=int, default=8770)
    parser.add_argument('--scratch', type=Path)
    parser.add_argument('--catalog', help='verified original /assets/ path for older backups only')
    parser.add_argument('--report-dir', type=Path, help='save a private drill result outside the backup')
    parser.add_argument('--verify-media', action='store_true', help='check every media file against the backup digest list')
    args = parser.parse_args()
    if args.verify_media and not args.backup:
        parser.error('--verify-media requires --backup')
    if args.report_dir and not args.backup:
        parser.error('--report-dir requires --backup')
    if args.catalog and not args.backup:
        parser.error('--catalog requires --backup')
    try:
        if args.backup and not args.scratch:
            parser.error('Choose an existing private scratch directory with --scratch')
        report = totals(args.live_db, args.port) if args.live_db else rehearse(
            args.backup, args.scratch, args.catalog, args.report_dir, args.verify_media)
    except ReportError as exc:
        print(json.dumps(exc.counts, sort_keys=True))
        raise SystemExit(str(exc)) from None
    except DrillFailure as exc:
        raise SystemExit(str(exc)) from None
    except (Exception, SystemExit):
        raise SystemExit('Check failed. Verify the local port, settings, space and completed backup. See hosting/README.md.') from None
    print(json.dumps(report, sort_keys=True))
    if args.backup:
        gone = json.loads((args.backup / 'ALBUM-BACKUP.json').read_text(encoding='utf-8')).get('missingVideos')
        if gone:
            print(f'Videos that are not in this backup: {gone}. A restore brings back only their pictures.', file=sys.stderr)
    # Only an unversioned record accepts an explicit catalog. Its counts
    # are useful evidence for a human but must never signal a verified drill.
    if args.catalog is not None:
        raise SystemExit(3)
