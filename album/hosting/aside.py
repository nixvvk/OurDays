"""What an administrator set aside in Sort imports, on the page "Hidden photos and videos": how many photos and videos there
are and how much space they take, put them back on the waiting list, or delete them for good.

A deleted item keeps its row and the hash of its file, so the same file stays out later. It keeps no fingerprint of the
picture: most photos here are copies, and the fingerprint of a copy would shut out the album's own photo as well.
Deleting is asked for by name (the ticked ones) or for all of one kind, with a ticket for exactly the list that was shown.
"""
from contextlib import closing, suppress
import hashlib
import json
from pathlib import Path
import re
import sqlite3
from urllib.parse import parse_qs, urlsplit

try:
    from . import document_scores, private_answers, processing, video_review
except ImportError:
    import document_scores
    import private_answers
    import processing
    import video_review

PAGE = 48
PART = 200                                  # deleted in one transaction, so that the album never waits long
KINDS = ('video', 'photo')
CHANGED = 'The list has changed. Refresh the page.'
REASON = 'Deleted for good by an administrator'


def photo_size(uploads, ident, original):
    files = [uploads.root / 'images' / f'{ident}-{label}.jpg' for label in ('full', 'preview', 'thumb')]
    if original:
        files.append(uploads.root / 'originals' / f'{ident}.{original}')
    total = 0
    for path in files:
        with suppress(OSError):
            total += path.stat().st_size
    return total


def items(uploads, db, kind):
    """Everything of one kind that is set aside. Videos: the largest first. Photos: the last set aside first."""
    found = []
    if kind == 'video':
        for row in db.execute("SELECT id,size,details FROM video_files WHERE status='dismissed' ORDER BY rowid").fetchall():
            said = json.loads(row['details'])
            at = said.get('held', {}).get('at')
            found.append({'id': row['id'], 'date': said.get('date', ''), 'seconds': said.get('seconds') or 0, 'bytes': row['size'] + (said.get('playBytes') or 0),
                          'private': said.get('privacy', 'clear') != 'clear', **({'until': at + video_review.ASIDE_DAYS * 86400} if at else {})})
        return sorted(found, key=lambda item: -item['bytes'])
    for row in db.execute("""SELECT id,json_extract(payload,'$.date') date,json_extract(payload,'$.original') original,
            json_extract(payload,'$.privacy') privacy FROM upload_files WHERE status='dismissed'
            ORDER BY coalesce(json_extract(payload,'$.held.batch'),'') DESC,rowid DESC""").fetchall():
        found.append({'id': row['id'], 'date': row['date'] or '', 'bytes': photo_size(uploads, row['id'], row['original']), 'private': row['privacy'] not in (None, 'clear')})
    return found


def ticket(found):
    return hashlib.sha256('\n'.join(sorted(item['id'] for item in found)).encode()).hexdigest()


def listed(uploads, kind='', offset=0):
    """The totals of both kinds and one page of `kind`, or of the first kind that has any."""
    with closing(uploads.connect()) as db:
        found = {name: items(uploads, db, name) for name in KINDS}
    kind = kind if kind in KINDS else next((name for name in KINDS if found[name]), 'video')
    rows = found[kind]
    offset = max(0, min(offset, len(rows) - 1)) // PAGE * PAGE
    base = '/api/admin/upload-media/'
    return {'totals': {name: {'count': len(found[name]), 'bytes': sum(item['bytes'] for item in found[name])} for name in KINDS},
            'kind': kind, 'offset': offset, 'page': PAGE, 'ticket': ticket(rows),
            'items': [{**item, 'thumb': f"{base}{item['id']}/thumb", 'full': f"{base}{item['id']}/{'play' if kind == 'video' else 'full'}"}
                      for item in rows[offset:offset + PAGE]]}


def chosen(uploads, payload):
    """(kind, the items that the request names). All of them must still be set aside."""
    kind, wanted = payload.get('kind'), payload.get('items')
    if kind not in KINDS:
        raise ValueError('Invalid request')
    with closing(uploads.connect()) as db:
        found = items(uploads, db, kind)
    if payload.get('all') is True:
        if not found or payload.get('ticket') != ticket(found):
            raise LookupError(CHANGED)
        return kind, found
    if (not isinstance(wanted, list) or not 0 < len(wanted) <= PAGE or any(not isinstance(i, str) or not re.fullmatch('[a-f0-9]{32}', i) for i in wanted)
            or len(set(wanted)) != len(wanted)):
        raise ValueError('Invalid request')
    by_id = {item['id']: item for item in found}
    if any(ident not in by_id for ident in wanted):
        raise LookupError(CHANGED)
    return kind, [by_id[ident] for ident in wanted]


def delete_videos(uploads, wanted):
    with uploads.lock, closing(uploads.connect()) as db, db:
        db.execute('BEGIN IMMEDIATE')
        gone = [i for i in wanted if db.execute("SELECT 1 FROM video_files WHERE id=? AND status='dismissed'", (i,)).fetchone()]
        for ident in gone:
            video_review.forget(db, ident)
    uploads.videos.unlink(gone)
    return gone


def delete_photos(admin, wanted):
    """Every trace of the picture goes in one transaction, the files after it. A restart deletes files that were left."""
    uploads, store = admin.store.uploads, admin.store
    with admin.import_review_lock, admin.people.lock, uploads.lock:
        with closing(store.connect()) as db:
            gone = [i for i in wanted if db.execute("SELECT 1 FROM upload_files WHERE id=? AND status='dismissed'", (i,)).fetchone()]
            if not gone:
                return gone
            photos = ['upload-' + ident for ident in gone]
            with db:
                admin.people.erase_many(db, photos)         # attaches databases, so it comes before anything is written
                processing.invalidate(db, photos)
                private_answers.purged(db, photos)
                for ident, photo in zip(gone, photos):
                    sha, = db.execute('SELECT sha FROM upload_files WHERE id=?', (ident,)).fetchone()
                    uploads.remember_removed(db, photo, sha, None)
                    db.execute("UPDATE upload_files SET status='deleted',payload=? WHERE id=?", (json.dumps({'reason': REASON, 'aside': 1}), ident))
                    db.execute('UPDATE upload_hints SET taken=NULL,lat=NULL,lon=NULL WHERE file=?', (ident,))
        admin.held_cache = None
    keeper = getattr(store, 'backup', None)
    if keeper:
        keeper.unlink_or_defer(uploads, gone)
    else:
        uploads.unlink_deleted_files(gone)
    # The deletion is durable. A cache of scores must not turn it into a failed request.
    with suppress(sqlite3.Error, OSError, ValueError):
        if Path(str(store.db) + '.screening.sqlite3').exists():
            cache = document_scores.Cache(store.db)
            for photo in photos:
                cache.erase(photo)
    return gone


def delete(admin, payload):
    uploads = admin.store.uploads
    kind, wanted = chosen(uploads, payload)
    if payload.get('confirm') != len(wanted):
        raise ValueError('Confirm how many items to delete')
    sizes, gone = {item['id']: item['bytes'] for item in wanted}, []
    ids = list(sizes)
    try:
        for start in range(0, len(ids), PART):
            part = ids[start:start + PART]
            gone += delete_videos(uploads, part) if kind == 'video' else delete_photos(admin, part)
    finally:
        if gone:
            admin.log('aside-delete', str(len(gone)), '', kind)
    if not gone:
        raise LookupError(CHANGED)
    return {'ok': True, 'deleted': len(gone), 'bytes': sum(sizes[i] for i in gone)}


def give_back(admin, payload):
    """The chosen items wait in Sort imports again, as they did before they were set aside."""
    uploads = admin.store.uploads
    if payload.get('all'):
        raise ValueError('Invalid request')
    kind, wanted = chosen(uploads, payload)
    table, column = ('video_files', 'details') if kind == 'video' else ('upload_files', 'payload')
    hashes, back = [], 0
    with uploads.lock:
        with closing(uploads.connect()) as db, db:
            db.execute('BEGIN IMMEDIATE')
            for item in wanted:
                row = db.execute(f"SELECT batch,{column} said FROM {table} WHERE id=? AND status='dismissed'", (item['id'],)).fetchone()
                if not row:
                    continue
                said = json.loads(row['said'])
                said.setdefault('held', {}).setdefault('as', 'similar')
                back += 1
                if kind == 'video':
                    video_review.take_back(db, item['id'], row['batch'], said)
                    continue
                held = said.pop('held')
                said.pop('reason', None)
                if held.get('discardedBatch'):
                    db.execute("UPDATE upload_batches SET payload=json_remove(payload,'$.discarded') WHERE id=?", (row['batch'],))
                db.execute('UPDATE upload_files SET status=?,payload=? WHERE id=?', (held['as'], json.dumps(said), item['id']))
                hashes.append((item['id'], (said.get('fingerprint') or {}).get('hash')))
        uploads.rehash(hashes)
        admin.held_cache = None
    if not back:
        raise LookupError(CHANGED)
    admin.log('aside-return', str(back), '', kind)
    return {'ok': True, 'returned': back}


def route(handler, admin, method, path, payload, headers):
    """Everything below /api/admin/aside. The caller has checked the sign-in and that it comes from home."""
    uploads = getattr(admin.store, 'uploads', None)
    if not uploads:
        return handler.reply(404, {'error': 'Not found'}, headers)
    if method == 'GET' and path == '/api/admin/aside':
        asked = parse_qs(urlsplit(handler.path).query)
        offset = asked.get('offset', ['0'])[0]
        return handler.reply(200, listed(uploads, asked.get('kind', [''])[0], int(offset) if re.fullmatch('[0-9]{1,7}', offset) else 0), headers)
    if method == 'POST' and path == '/api/admin/aside/delete':
        return handler.reply(200, delete(admin, payload), headers)
    if method == 'POST' and path == '/api/admin/aside/return':
        return handler.reply(200, give_back(admin, payload), headers)
    return handler.reply(404, {'error': 'Not found'}, headers)
