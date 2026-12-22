"""Restore a backup into a new, empty album: `home_album.py --restore FOLDER`, in Docker `--restore /data/backup`, and
with the automatic start `scripts/album-service.py install --restore FOLDER`.

The backup is only read. Everything is copied into the folder `.restoring` of the new album, checked there with the code
of restore_check.py, and moved into place at the very end, the database last. An album without its database never starts,
so a stop at any point leaves no half album: the same command then begins again.
"""
import contextlib
import json
import os
import re
import shutil
import sqlite3
import subprocess
from pathlib import Path

import restore_check
from readers import say

STAGE = '.restoring'
LOCK = 'restore.lock'
MOVED = ('uploads', 'web', 'family.json', 'album.sqlite3')      # the database last: it makes the folder an album
SPARE = 50 * 1024 * 1024


class Refused(Exception):
    """An answer for the person at the terminal, in both languages."""

    def __init__(self, english, ukrainian, detail=''):
        super().__init__(english)
        self.answer = english, ukrainian, f' ({detail})' if detail else ''


def find_backup(given):
    """The folder that holds the marker: the one chosen on the admin page, or `album-backup` inside it."""
    if not str(given).strip():              # Path('') would be the current folder
        raise Refused('No backup folder was named after --restore. Nothing was changed.',
                      'Після --restore не вказано папку резервної копії. Нічого не змінено.')
    try:
        for folder in (Path(given).expanduser(), Path(given).expanduser() / 'album-backup'):
            mark = folder / 'ALBUM-BACKUP.json'
            if mark.is_file() and not mark.is_symlink():
                mark.read_bytes()
                return folder.resolve()
    except OSError as error:                # the backup of another account, for example of an album outside Docker
        raise Refused(f'This account may not read the backup in {given}. In Docker on Linux that is user 1000.',
                      f'Цей обліковий запис не може прочитати копію в {given}. У Docker на Linux це користувач 1000.', str(error)) from None
    raise Refused(f'No finished backup in {given}. Choose the backup folder of the album, with album-backup inside.',
                  f'У {given} немає завершеної резервної копії. Виберіть папку резервних копій альбому, у якій є album-backup.')


@contextlib.contextmanager
def only_one(stage):
    """Hold the stage for this process. The system lets go of it when the process ends, however it ends."""
    lock = sqlite3.connect(stage / LOCK, timeout=0, isolation_level=None)
    try:
        lock.execute('BEGIN EXCLUSIVE')
    except sqlite3.OperationalError:
        lock.close()
        raise Refused('This backup is already being restored here.', 'Тут уже триває відновлення.') from None
    try:
        yield
    finally:
        lock.close()


def must_be_empty(folder):
    """Nothing but what a stopped restore left. It is known by its stage, and it never has a database. On an exFAT disk a
    Mac puts a file `._name` beside each of them."""
    found = {entry.name for entry in folder.iterdir()} if folder.exists() else set()
    found -= {'._' + name for name in found}
    stage = folder / STAGE
    left = STAGE in found and stage.is_dir() and not stage.is_symlink() and ((stage / LOCK).is_file() or not any(stage.iterdir()))
    if found and not (left and found <= {STAGE, *MOVED[:-1]}):
        raise Refused(f'{folder} is not empty. A backup is restored only into a new, empty album. Nothing was changed.',
                      f'{folder} не порожня. Копію можна відновити лише в новий, порожній альбом. Нічого не змінено.')


def remove(path):
    def failed(function, name, error):
        if not isinstance(error, FileNotFoundError):        # `._name` on an exFAT disk goes together with its file
            raise error

    if path.is_dir() and not path.is_symlink():
        shutil.rmtree(path, onexc=failed)
    else:
        path.unlink(missing_ok=True)


def clear(folder, stage):
    """Back to the empty folder of the beginning. Only called for a folder that `must_be_empty` has accepted."""
    for name in MOVED[:-1]:
        remove(folder / name)
    for entry in stage.iterdir():
        if not entry.name.startswith(LOCK):     # SQLite keeps a journal beside the lock, and Windows removes no open file
            remove(entry)


def progress(total):
    """Tell every tenth part of a large copy."""
    told = 0

    def tell(done):
        nonlocal told
        if total and done * 10 // total > told:
            told = done * 10 // total
            say(f'Copied {told * 10} %', f'Скопійовано {told * 10} %')
    return tell if total > 1024 ** 3 else None


def staged(root, stage, mark, raw, record):
    """A checked copy of the backup in `stage`, exactly as the backup holds it. Returns the counts of the album."""
    copy = stage / 'album'
    copy.mkdir(mode=0o700)
    day, size = record['at'][:10], f"{record['bytes'] / 1e9:.1f}"
    say(f"Copying and checking the backup of {day}: {record['files']} files, {size} GB.",
        f"Копіюю й перевіряю резервну копію від {day}: файлів {record['files']}, {size} ГБ.")
    taken = restore_check.take_copy(root, copy, None, mark, raw, record, 'mediaSHA256' in record, progress(record['bytes']))
    say('Opening the copy to compare it with the backup.', 'Відкриваю копію, щоб порівняти її з резервною.')
    counts = restore_check.try_copy(copy, record, *taken)
    # Opening has built pages and started a new chapter in the database. The restored album begins from the saved one.
    for entry in copy.iterdir():
        if entry.name not in ('uploads', 'web'):
            remove(entry)
    for entry in (copy / 'web').iterdir():
        if entry.name not in ('assets', 'media'):
            remove(entry)
    database, family = restore_check.take_settings(root, copy, record)
    os.chmod(family, 0o600)
    with contextlib.closing(sqlite3.connect(database)) as db, db:
        # The new album must not write into the old backup by itself. An administrator chooses the folder again.
        db.execute("DELETE FROM settings WHERE key LIKE 'backup.%'")
    if taken[0]:
        # The first start reads here which album file is in force, and then builds the real page.
        if not re.fullmatch(r'/assets/[^"<>&\s]+', taken[0]):
            raise ValueError('Unusual catalog path')
        (copy / 'web/index.html').write_text(f'<!doctype html><html data-album-url="{taken[0]}"></html>\n', encoding='utf-8')
    left = [entry.stat().st_size for part in restore_check.PARTS for entry in (copy / part.replace('site/', 'web/')).rglob('*')
            if entry.is_file() and not entry.name.startswith('._') and (part != 'site/assets' or entry.suffix == '.json')]
    if (len(left), sum(left)) != (record['files'], record['bytes']) or mark.read_bytes() != raw:
        raise ValueError('The copy changed while it was checked')
    return counts


@contextlib.contextmanager
def answered():
    """Every failure becomes an answer for the person at the terminal."""
    failed = 'The backup could not be restored. The new album is still empty.', 'Копію не вдалося відновити. Новий альбом досі порожній.'
    try:
        yield
    except restore_check.DrillFailure as error:
        raise Refused(*failed, str(error)) from None
    except (OSError, ValueError, KeyError, TypeError, sqlite3.Error, subprocess.SubprocessError) as error:
        raise Refused(*failed, f'{type(error).__name__}: {error}') from None


def places(given, folder):
    """The folder of the backup, when both folders are right. Writes nothing."""
    root = find_backup(given)
    must_be_empty(folder)
    if folder.resolve().is_relative_to(root) or root.is_relative_to(folder.resolve()):
        raise Refused('Choose an album folder outside the backup.', 'Виберіть папку альбому поза резервною копією.')
    return root


def marker(root, raw):
    record, needed = restore_check.read_marker(root, raw)
    if 'version' not in record:
        raise Refused('This backup is from an old version of the album. Restore it by hand: docs/flows/backup-and-restore.md.',
                      'Цю копію зробила стара версія альбому. Відновіть її вручну: docs/flows/backup-and-restore.md.')
    return record, needed


def survey(given, folder):
    """Check a backup before a long preparation: all that can be known without a copy and without Pillow. The content of
    the photos is checked in the copy. Writes nothing. Returns (backup folder, marker, bytes needed, the album's address)."""
    root = places(given, Path(folder))
    with answered():
        code = (Path(__file__).resolve().parent / 'hosting/shared_edits.py').read_text(encoding='utf-8')      # its import needs Pillow
        newest = int(re.search(r'(?m)^SCHEMA_VERSION=(\d+)$', code)[1])
        record, needed = marker(root, (root / 'ALBUM-BACKUP.json').read_bytes())
        database, family = root / 'database' / record['database'], root / 'private/family.json'
        for path, key in ((database, 'databaseSHA256'), (family, 'familySHA256')):
            if path.resolve(strict=True) != path or restore_check.digest(path) != record.get(key):
                raise restore_check.BackupFault('Database or family file digest mismatch.')
        # `immutable`: SQLite then makes no file of its own beside the database of the backup.
        with contextlib.closing(sqlite3.connect(database.as_uri() + '?mode=ro&immutable=1', uri=True)) as db:
            schema = db.execute('PRAGMA user_version').fetchone()[0]
        if schema > newest:
            raise restore_check.BackupFault(f'Backup uses a newer database version {schema}. This release supports up to {newest}.')
        sizes = [entry.stat().st_size for _, _, entry in restore_check.backup_files(root)]
        if (len(sizes), sum(sizes)) != (record.get('files'), record['bytes']):
            raise restore_check.BackupFault('Backup file count or size mismatch.')
        if not record['counts']['administrators']:
            raise Refused('The album in this backup has no administrator. Restore it with album/home_album.py, then add one.',
                          'В альбомі цієї копії немає адміністратора. Відновіть його через album/home_album.py і додайте адміністратора.')
        settings = json.loads(family.read_text(encoding='utf-8'))
        return root, record, needed + SPARE, str((settings.get('server') or {}).get('url', ''))


def restore(given, folder):
    """Returns the counts of the restored album, or raises Refused with nothing changed."""
    folder = Path(folder)
    root = places(given, folder)
    fresh, mine = not folder.exists(), False
    stage, mark = folder / STAGE, root / 'ALBUM-BACKUP.json'
    try:
        with answered():
            raw = mark.read_bytes()
            record, needed = marker(root, raw)
            folder.mkdir(mode=0o700, parents=True, exist_ok=True)
            stage.mkdir(mode=0o700, exist_ok=True)
            with only_one(stage):
                mine = True
                try:
                    must_be_empty(folder)       # again, now that nobody else can begin
                    clear(folder, stage)
                    if shutil.disk_usage(folder).free < needed + SPARE:
                        raise Refused(f'Not enough free space: {(needed + SPARE) / 1e9:.1f} GB needed.',
                                      f'Замало вільного місця: потрібно {(needed + SPARE) / 1e9:.1f} ГБ.')
                    counts = staged(root, stage, mark, raw, record)
                    if hasattr(os, 'sync'):
                        os.sync()               # the photos are on the disk before the database says so
                    folder.chmod(0o700)         # a folder that was there before may be open to other accounts
                    for name in MOVED:
                        if (stage / 'album' / name).exists():
                            os.replace(stage / 'album' / name, folder / name)
                finally:
                    if not (folder / MOVED[-1]).exists():
                        with contextlib.suppress(OSError):
                            clear(folder, stage)
            return counts, record
    finally:
        with contextlib.suppress(OSError):
            if mine and ((folder / MOVED[-1]).exists() or not any((folder / name).exists() for name in MOVED)):
                shutil.rmtree(stage)        # otherwise it stays, so that the next try knows what to clear
        if fresh:
            with contextlib.suppress(OSError):
                folder.rmdir()              # only when it is empty again


def lost_videos(folder):
    """Names and days of the videos that this backup had no room for."""
    from hosting import video_backup
    with contextlib.closing(sqlite3.connect(Path(folder) / 'album.sqlite3')) as db:
        return [f"{json.loads(details).get('date', '')[:10]} {name}".strip() for ident, name, details in
                (db.execute('SELECT id,name,details FROM video_files WHERE id=?', (ident,)).fetchone()
                 for ident in sorted(video_backup.missing_ids(db)))]


def main(given, folder, start=None, container=False):
    """The command. `start` is the command that opens the album; the automatic start needs none. Returns the exit code."""
    try:
        counts, record = restore(given, folder)
        secure = json.loads((Path(folder) / 'family.json').read_text(encoding='utf-8')).get('server', {}).get('url', '').startswith('https://')
    except Refused as refused:
        say(*refused.answer)
        return 1
    except KeyboardInterrupt:
        say('Stopped. The new album is still empty.', 'Зупинено. Новий альбом досі порожній.')
        return 130
    say(f"Restored: {counts['totalPhotos']} photos in {counts['totalEvents']} events, as of {record['at'][:10]}.",
        f"Відновлено: фото {counts['totalPhotos']}, подій {counts['totalEvents']}, станом на {record['at'][:10]}.")
    if record.get('missingVideos'):
        lost = sorted(lost_videos(folder))
        say(f'Videos that were not in this backup: {len(lost)}. Only their pictures are back. Import them again from the libraries they came from, and they return to their places:',
            f'Відео, яких не було в цій копії: {len(lost)}. Повернулися лише їхні зображення. Імпортуйте ці відео ще раз із медіатек, з яких вони надійшли, і вони повернуться на свої місця:')
        for line in lost[:20] + ([f'… +{len(lost) - 20}'] if len(lost) > 20 else []):
            print('  ' + line)
    own = Path(__file__).resolve().parent / 'config/family.json'
    if own.exists() and own.read_bytes() != (Path(folder) / 'family.json').read_bytes():
        say(f'The album will use the settings in {own}, not the ones of the backup. Move that file away if you want those.',
            f'Альбом візьме налаштування з {own}, а не з резервної копії. Якщо потрібні вони, приберіть цей файл.')
    if start:
        say(f'Now start the album: {start}', f'Тепер запустіть альбом: {start}')
    if start and secure:
        option = 'OURDAYS_HTTPS=1' if container else '--https'
        say(f'This album used HTTPS: start it with {option}. It makes a new certificate, which every device must trust again.',
            f'Цей альбом працював через HTTPS: запустіть його з {option}. Він створить новий сертифікат, якому треба знову довіритися на кожному пристрої.')
    say('Administrators sign in with the same passwords. Then choose the backup folder again on the admin page.',
        'Адміністратори входять із тими самими паролями. Потім знову виберіть папку резервних копій на сторінці адміністратора.')
    return 0
