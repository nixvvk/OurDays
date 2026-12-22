"""Which videos go into a backup when its disk is too small for all of them. The database and the photos always come first."""
import json
import shutil

# In the settings of the saved database: the ids of the videos whose files are not in that backup. A restored album keeps
# the list, so that its own backups do not stop at files it never got.
MISSING = 'restore.missingVideos'
SPARE = 50 * 1024 ** 2


def missing_ids(db):
    row = db.execute('SELECT value FROM settings WHERE key=?', (MISSING,)).fetchone()
    return set(json.loads(row[0])) if row else set()


def reserve(total, database):
    """What videos leave free, so that the photos and the database copies of the next months still fit."""
    return min(5e9, total / 20) + 8 * database


def size(path):
    try:
        return path.stat().st_size
    except FileNotFoundError:
        return None


def choose(keeper, root, copy, database, required):
    """Take the large files of videos that do not fit out of `required` ({folder: names}), and those that an earlier
    restore did not bring back. Writes the ids into `copy`, the database that will be saved. Returns None when every video
    is in the backup, or {'count', 'bytes', 'space', 'lost'}: `space` is what the disk needs more, `lost` is their number
    since a restore."""
    try:
        from . import backup
    except ImportError:
        import backup
    known, originals = missing_ids(copy), {name[:32]: name for name in required['uploads/originals']}
    new, lost = {}, set()                       # new: {id: {(folder, name): bytes to copy}}
    for video in required['uploads/video']:
        ident = video[:32]
        for part, name in (('uploads/originals', originals[ident]), ('uploads/video', video)):
            here = size(keeper.store.uploads.root / part.removeprefix('uploads/') / name)
            if here is None:
                if ident in known:              # a file that is lost for another reason still stops the backup
                    lost.add((part, name))
            elif here != size(root / part / name):
                new.setdefault(ident, {})[part, name] = here
    for part, name in lost:
        required[part].discard(name)
    left, space = [], 0
    if new:
        large, photos = {file for files in new.values() for file in files}, 0
        for part, source, keep in keeper.sources():
            have, there = backup.tree(source, keep, keeper.advance), backup.tree(root / part, advance=keeper.advance)
            photos += sum(info[0] for name, info in have.items() if (part, name) not in large
                          and (not part.startswith('uploads/') or name in required[part])
                          and not backup.same_file(name, info, there.get(name)))
        disk = shutil.disk_usage(root)
        room = disk.free - SPARE - database - photos - reserve(disk.total, database)
        for need, ident in sorted((sum(files.values()), ident) for ident, files in new.items()):     # as many as fit
            if need <= room:
                room -= need
            else:
                left.append((need, ident))
                for part, name in new[ident]:
                    required[part].discard(name)
        space = max(0, int(sum(need for need, _ in left) - room)) if left else 0
    ids = {name[:32] for _, name in lost} | {ident for _, ident in left}
    copy.execute('DELETE FROM settings WHERE key=?', (MISSING,))
    if not ids:
        return None
    copy.execute('INSERT INTO settings VALUES(?,?,?)', (MISSING, json.dumps(sorted(ids)), backup.now()))
    return {'count': len(left), 'bytes': sum(need for need, _ in left), 'space': space, 'lost': len(ids) - len(left)}
