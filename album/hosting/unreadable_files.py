"""Unreadable uploaded files (photos and videos) and same-disk backup acknowledgment.

Everything here is remembered in the album's `settings` table for all administrators
and never deletes any file or database row.
"""
import contextlib
import json

try:
    from .database import now
except ImportError:
    from database import now

DONE_KEY = 'unreadable.done'
OTHER_COPY_KEY = 'backup.otherCopy'


def _has_table(db, name):
    return bool(db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)).fetchone())


def _read_done(db):
    if not _has_table(db, 'settings'):
        return {}
    row = db.execute('SELECT value FROM settings WHERE key=?', (DONE_KEY,)).fetchone()
    if not row:
        return {}
    try:
        parsed = json.loads(row[0])
        return parsed if isinstance(parsed, dict) else {}
    except (TypeError, ValueError):
        return {}


def advice_for(kind, reason):
    """One plain sentence telling the family what to do with an unreadable file."""
    low = str(reason or '').lower()
    if kind == 'video':
        if 'size' in low or 'large' in low or 'limit' in low:
            return 'Shorten or compress the video and upload again, or press Done if you do not need it.'
        return 'Save a standard MP4 copy and upload again, or press Done if you do not need it.'
    if 'animated' in low:
        return 'Export a still frame as JPEG and upload again, or press Done if you do not need it.'
    if 'size' in low or 'exceed' in low or 'mb' in low:
        return 'Make a smaller copy and upload again, or press Done if you do not need it.'
    return 'Export this picture as JPEG in Photos and upload again, or press Done if you do not need it.'


def _video_reason(details_raw):
    try:
        details = json.loads(details_raw) if details_raw else {}
    except (TypeError, ValueError):
        details = {}
    if not isinstance(details, dict):
        details = {}
    if details.get('reason'):
        return str(details['reason'])
    code = str(details.get('code') or '').strip()
    mapped = {
        'unsupported': 'This video format is not supported',
        'unreadable': 'Could not read this video',
        'too_large': 'This video exceeds the size limit',
        'failed': 'Could not process this video',
    }
    return mapped.get(code, code or 'Could not read this video')


def _photo_reason(payload_raw):
    try:
        payload = json.loads(payload_raw) if payload_raw else {}
    except (TypeError, ValueError):
        payload = {}
    if not isinstance(payload, dict):
        return 'Could not read this file'
    return str(payload.get('reason') or 'Could not read this file')


def _table_cols(db, name):
    return {row[1] for row in db.execute(f"PRAGMA table_info({name})")}


def _raw_rows(db):
    """All error rows from `upload_files` and `video_files` not already published by sha."""
    rows = []
    if _has_table(db, 'upload_files'):
        cols = _table_cols(db, 'upload_files')
        if {'id', 'name', 'sha', 'payload'}.issubset(cols):
            has_batches = _has_table(db, 'upload_batches') and 'batch' in cols
            sql = (
                "SELECT f.rowid, f.id, f.name, f.sha, f.payload, "
                + ("COALESCE(b.created, '') " if has_batches else "'' ")
                + "FROM upload_files f "
                + ("LEFT JOIN upload_batches b ON b.id = f.batch " if has_batches else "")
                + "WHERE f.status = 'error' "
                + "AND NOT EXISTS (SELECT 1 FROM upload_files p WHERE p.sha != '' AND p.sha = f.sha AND p.status = 'published') "
                + "ORDER BY f.rowid DESC"
            )
            for rowid, ident, name, sha, payload, created in db.execute(sql):
                reason = _photo_reason(payload)
                rows.append({
                    'sort': (created or '', rowid),
                    'id': ident,
                    'kind': 'photo',
                    'name': name or ident,
                    'sha': sha or '',
                    'day': (created or '')[:10],
                    'reason': reason,
                    'advice': advice_for('photo', reason),
                })
        elif 'status' in cols:
            for (rowid,) in db.execute("SELECT rowid FROM upload_files WHERE status = 'error' ORDER BY rowid DESC"):
                rows.append({'sort': ('', rowid), 'id': str(rowid), 'kind': 'photo', 'name': str(rowid), 'sha': '', 'day': '', 'reason': 'Could not read this file', 'advice': advice_for('photo', '')})
    if _has_table(db, 'video_files'):
        vcols = _table_cols(db, 'video_files')
        if {'id', 'name', 'sha256', 'details', 'created'}.issubset(vcols):
            sql = (
                "SELECT v.rowid, v.id, v.name, v.sha256, v.details, COALESCE(v.created, '') "
                "FROM video_files v "
                "WHERE v.status = 'error' "
                "AND NOT EXISTS (SELECT 1 FROM video_files p WHERE p.sha256 != '' AND p.sha256 = v.sha256 AND p.status = 'published') "
                "ORDER BY v.rowid DESC"
            )
            for rowid, ident, name, sha, details, created in db.execute(sql):
                reason = _video_reason(details)
                rows.append({
                    'sort': (created or '', rowid),
                    'id': ident,
                    'kind': 'video',
                    'name': name or ident,
                    'sha': sha or '',
                    'day': (created or '')[:10],
                    'reason': reason,
                    'advice': advice_for('video', reason),
                })
        elif 'status' in vcols:
            for (rowid,) in db.execute("SELECT rowid FROM video_files WHERE status = 'error' ORDER BY rowid DESC"):
                rows.append({'sort': ('', rowid), 'id': str(rowid), 'kind': 'video', 'name': str(rowid), 'sha': '', 'day': '', 'reason': 'Could not read this video', 'advice': advice_for('video', '')})
    rows.sort(key=lambda r: r['sort'], reverse=True)
    return rows


def _entry_keys(row):
    keys = [f"{row['kind']}:{row['id']}"]
    if row.get('sha'):
        keys.append(f"{row['kind']}-sha:{row['sha']}")
    return keys


def list_items(db):
    """Active unreadable files across photos and videos, newest first, deduplicated by content."""
    done = _read_done(db)
    seen = set()
    items = []
    for row in _raw_rows(db):
        keys = _entry_keys(row)
        if any(k in done for k in keys):
            continue
        dedup = (row['kind'], row['sha'] or row['id'])
        if dedup in seen:
            continue
        seen.add(dedup)
        items.append({k: row[k] for k in ('id', 'kind', 'name', 'day', 'reason', 'advice')})
    return {'items': items, 'total': len(items)}


def count(db):
    return list_items(db)['total']


def mark_done(db, payload, admin=None):
    """Remember one or all unreadable files as Done for all administrators. Deletes nothing."""
    if not isinstance(payload, dict):
        raise ValueError('Invalid request')
    done = _read_done(db)
    stamp = now()
    if payload.get('all') is True:
        if set(payload) - {'all'}:
            raise ValueError('Invalid request')
        rows = _raw_rows(db)
        added = 0
        for row in rows:
            for key in _entry_keys(row):
                if key not in done:
                    done[key] = stamp
                    added += 1
        label = 'all'
    else:
        kind = payload.get('kind')
        ident = payload.get('id')
        if kind not in ('photo', 'video') or not isinstance(ident, str) or not ident or set(payload) - {'kind', 'id'}:
            raise ValueError('Invalid request')
        match = next((r for r in _raw_rows(db) if r['kind'] == kind and r['id'] == ident), None)
        keys = _entry_keys(match) if match else [f'{kind}:{ident}']
        for key in keys:
            done[key] = stamp
        label = f'{kind}:{ident}'
    with db:
        db.execute('INSERT OR REPLACE INTO settings VALUES(?,?,?)', (DONE_KEY, json.dumps(done, ensure_ascii=False), stamp))
    if admin is not None:
        admin.log('unreadable-done', label)
    return list_items(db)


def other_copy(db):
    if not _has_table(db, 'settings'):
        return False
    row = db.execute('SELECT value FROM settings WHERE key=?', (OTHER_COPY_KEY,)).fetchone()
    if not row:
        return False
    try:
        return json.loads(row[0]) is True
    except (TypeError, ValueError):
        return False


def other_copy_for(store):
    with contextlib.closing(store.connect()) as db:
        return other_copy(db)


def set_other_copy(db, payload, admin=None):
    if not isinstance(payload, dict) or set(payload) != {'accepted'} or type(payload['accepted']) is not bool:
        raise ValueError('Invalid request')
    accepted = payload['accepted']
    with db:
        db.execute('INSERT OR REPLACE INTO settings VALUES(?,?,?)', (OTHER_COPY_KEY, json.dumps(accepted), now()))
    if admin is not None:
        admin.log('backup-other-copy', 'on' if accepted else 'off')
    return accepted


def get_list(admin):
    with contextlib.closing(admin.store.connect()) as db:
        return list_items(db)


def post_done(admin, payload):
    with admin.store.lock, contextlib.closing(admin.store.connect()) as db:
        return mark_done(db, payload, admin)


def post_other_copy(admin, payload):
    with admin.store.lock, contextlib.closing(admin.store.connect()) as db:
        set_other_copy(db, payload, admin)
    return admin.backup_status()


def backup_status(admin):
    status = admin.backup().status()
    return {**status, 'otherCopy': True} if other_copy_for(admin.store) else status


def route(admin, method, path, payload):
    """Handle overview unreadable-files and backup other-copy routes, or return None."""
    if method == 'GET' and path == '/api/admin/unreadable':
        return get_list(admin)
    if method == 'POST' and path == '/api/admin/unreadable/done':
        return post_done(admin, payload)
    if method == 'POST' and path == '/api/admin/backup/other-copy':
        return post_other_copy(admin, payload)
    return None
