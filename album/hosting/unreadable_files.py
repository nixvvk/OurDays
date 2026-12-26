"""Unreadable uploaded files (photos and videos) and same-disk backup acknowledgment.

Everything here is remembered in the album's `settings` table for all administrators
and never deletes any file or database row.
"""
import contextlib
import datetime
import json
import time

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


def readiness(admin, secure, only=None):
    """Readiness points for Settings, or only the `secure` point for Overview without touching originals/space."""
    ends = getattr(admin, 'certificate_ends', None)
    if secure == 'done' and ends is not None and ends - time.time() <= 30 * 86400:
        sec = {'id': 'secure', 'state': 'needs', 'expires': datetime.datetime.fromtimestamp(ends, datetime.timezone.utc).isoformat()}
    else:
        sec = {'id': 'secure', 'state': secure}
    if only == 'secure':
        return {'points': [sec]}
    try:
        from . import backup as backup_mod, shared_edits, training
    except ImportError:
        import backup as backup_mod, shared_edits, training
    rows = []
    def add(key, state, **facts):
        rows.append({'id': key, 'state': state, **facts})
    add('signIn', 'done' if admin.configured() else 'needs')
    rows.append(sec)
    if getattr(admin, 'callers_unknown', False):
        add('callers', 'unknown')
    uploads = getattr(admin.store, 'uploads', None)
    state, sizes = admin.space.point()
    add('space', state, **sizes)
    bk = admin.backup_status() if getattr(admin.store, 'backup', None) else {}
    if not bk.get('folder'):
        add('backupDisk', 'off')
        add('restoreCheck', 'off')
    else:
        same = bk.get('sameDisk')
        last = bk.get('last') or {}
        bad = bk.get('stalled') or last.get('ok') is False
        gone = last.get('videosMissing') or {}
        left = gone.get('count', 0)
        add('backupDisk', 'needs' if bad or same or left else 'unknown' if same is None else 'done',
            **({'container': True} if bk.get('container') else {}),
            **({'missingVideos': left, 'missingSpace': gone['space']} if left else {}))
        report = bk.get('drill') or {}
        passed = last.get('ok') and report.get('current') and report.get('state') == 'passed'
        add('restoreCheck', 'done' if passed else 'needs', **({'at': report['at']} if report else {}))
    if not uploads:
        for key in ('waiting', 'originals', 'documents', 'privacy', 'faces'):
            add(key, 'off')
        return {'points': rows}
    with contextlib.closing(admin.store.connect()) as db:
        waiting = db.execute('SELECT count(*) FROM upload_files WHERE ' + shared_edits.PENDING_UPLOADS).fetchone()[0] + uploads.videos.unfinished(db)
        gaps = backup_mod.missing_originals(db)
    for key, n in (('waiting', waiting), ('originals', gaps)):
        add(key, 'needs' if n else 'done', count=n)
    if uploads.index_skipped:
        add('archive', 'needs', count=uploads.index_skipped, **({'waiting': True} if uploads.index_held else {}))
    for key in ('documents', 'privacy', 'faces'):
        add(key, training.reader_state(uploads, key))
    state, facts = uploads.videos.point()
    add('videos', state, **facts)
    return {'points': rows}


def route(admin, method, path, payload):
    """Handle overview unreadable-files and backup other-copy routes, or return None."""
    if method == 'GET' and path == '/api/admin/unreadable':
        return get_list(admin)
    if method == 'POST' and path == '/api/admin/unreadable/done':
        return post_done(admin, payload)
    if method == 'POST' and path == '/api/admin/backup/other-copy':
        return post_other_copy(admin, payload)
    return None


def library_catalog(uploads, hidden, family_fn, stills_mod, no_location):
    """Year list for the home page and Overview, including per-year and total trip counts."""
    import copy
    events = uploads.events()
    groups = {}
    if getattr(uploads, 'edits_store', None):
        uploads.edits_store.confirmed_names(events)
    for e in events:
        groups.setdefault(e['start'][:4] or 'unknown', []).append(e)
    m = copy.deepcopy(uploads.manifest)
    m['years'] = []
    for year, es in sorted(groups.items(), key=lambda pair: '' if pair[0] == 'unknown' else pair[0], reverse=True):
        facets, films, places = {}, {}, {}
        count = event_count = trip_count = 0
        for e in es:
            hidden_here = set(e.get('hiddenPhotos', [])) | hidden
            visible = [] if e.get('deleted') else [p for p in e['photos'] if p['id'] not in hidden_here]
            if visible:
                event_count += 1
                if e.get('kind') == 'trip':
                    trip_count += 1
            for p in visible:
                place = p.get('country') or no_location
                key = ','.join(family_fn(p)) or (':pet' if p.get('pet') is True else '')
                places[place] = places.get(place, 0) + 1
                grp = facets.setdefault(place, {})
                grp[key] = grp.get(key, 0) + 1
                count += 1
                if not stills_mod.is_still(p):
                    fgrp = films.setdefault(place, {})
                    fgrp[key] = fgrp.get(key, 0) + 1
        m['years'].append({
            'year': year,
            'url': '/api/library/year/' + year,
            'photos': count,
            'events': event_count,
            'trips': trip_count,
            'facets': facets,
            'places': places,
            **({'videoFacets': films} if films else {}),
        })
    m.update(
        totalPhotos=sum(y['photos'] for y in m['years']),
        totalEvents=sum(y['events'] for y in m['years']),
        totalTrips=sum(y['trips'] for y in m['years']),
        uploads=True,
    )
    return m
