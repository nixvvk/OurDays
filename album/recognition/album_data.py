"""Read-only album metadata helpers for standalone recognition scripts.

Keeps album/recognition independent of album/hosting while reading the same
published archive, family settings, edits, holds, and upload records.
"""
from contextlib import closing
import datetime
import json
from pathlib import Path
import re
import sqlite3
import unicodedata


def primary_name(names, source, lang=None):
    """Display name for a member: requested language, source language, or any non-empty language."""
    if not isinstance(names, dict):
        return ''
    if lang and names.get(lang):
        return names[lang]
    if names.get(source):
        return names[source]
    return next((v for v in names.values() if v), '')


def person_key(name):
    return unicodedata.normalize('NFC', str(name)).strip().lower()


def before_birth(photo, birthdays):
    """Exclude only on the capture date, at the precision both dates share."""
    if not birthdays or photo.get('dateFrom') in ('event', 'estimated', 'unknown'):
        return ()
    stamp = photo.get('date')
    if not isinstance(stamp, str):
        return ()
    try:
        if re.fullmatch(r'[0-9]{4}(?:-[0-9]{2})?', stamp):
            datetime.date.fromisoformat(stamp + ('-01-01' if len(stamp) == 4 else '-01'))
        elif re.match(r'[0-9]{4}-[0-9]{2}-[0-9]{2}(?:$|[T ])', stamp):
            datetime.datetime.fromisoformat(stamp.removesuffix('Z'))
            stamp = stamp[:10]
        else:
            return ()
    except ValueError:
        return ()
    return tuple(m for m, born in birthdays.items() if stamp[:len(born)] < born[:len(stamp)])


def family_file(webroot):
    """The family settings the site was built from: `<webroot>/family-settings.json`
    on the server or `config/family.json` in a checkout."""
    album_dir = Path(__file__).resolve().parent.parent
    places = [
        Path(webroot) / 'family-settings.json',
        album_dir / 'config' / 'family.json',
        album_dir / 'config' / 'family.example.json',
    ]
    path = next((p for p in places if p.is_file()), None)
    if not path:
        raise RuntimeError('Family settings not found: expected ' + ' or '.join(map(str, places)))
    return json.loads(path.read_text(encoding='utf-8'))


def archive_key(webroot, con):
    """Which copy of the first archive is in force: 'db:<when>' once folded into
    the database, else the album manifest URL named in index.html."""
    try:
        row = con.execute("SELECT value FROM settings WHERE key='archive.folded'").fetchone()
    except sqlite3.OperationalError:
        row = None
    if row:
        return 'db:' + json.loads(row[0])['at']
    match = re.search(r'data-album-url="([^"]+)"', (Path(webroot) / 'index.html').read_text(encoding='utf-8'))
    if not match:
        raise ValueError('Album manifest missing')
    return match[1]


def archive_load(webroot, con, key):
    """(manifest, events) of the first archive for a key from archive_key."""
    if key.startswith('db:'):
        manifest = json.loads(con.execute("SELECT value FROM settings WHERE key='archive.manifest'").fetchone()[0])
        events = [json.loads(r[0]) for r in con.execute('SELECT payload FROM archive_events ORDER BY position')]
        return manifest, events
    webroot = Path(webroot)
    root = webroot.resolve()

    def read(url):
        p = (webroot / url.lstrip('/')).resolve()
        if not p.is_relative_to(root):
            raise ValueError('Invalid album path')
        return json.loads(p.read_text(encoding='utf-8'))

    manifest = read(key)
    return manifest, [e for y in manifest['years'] for e in read(y['url'])['events']]


def members_config(db, webroot, tables=None):
    """(source_language, members) merging family_file with saved admin members."""
    cfg = family_file(webroot)
    if tables is None:
        tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type IN ('table','view')")}
    stored = db.execute("SELECT value FROM settings WHERE key='members'").fetchone() if 'settings' in tables else None
    members = json.loads(stored[0]) if stored else cfg['members']
    return cfg['site']['sourceLanguage'], members


def project_dates(db, events):
    """Apply saved administrator date partitions (same rules as hosting/date_edits.py)."""
    rules = {}
    for source, photo, target, day in db.execute('SELECT source,photo,target,day FROM photo_dates'):
        rules.setdefault(source, {})[photo] = target, day
    for source, choices in rules.items():
        e = events.get(source)
        if not e:
            continue
        parts = {}
        for photo in e['photos']:
            target = source
            if photo['id'] in choices:
                target, day = choices[photo['id']]
                photo['date'] = day
                if len(day) == 10:
                    photo.pop('datePrecision', None)
                else:
                    photo['datePrecision'] = 'year' if day else 'unknown'
            parts.setdefault(target, []).append(photo)
        for key, rows in parts.items():
            ordered = sorted(rows, key=lambda p: p.get('date', ''))
            ids = {p['id'] for p in rows}
            event = dict(
                e,
                id=key,
                photos=ordered,
                hiddenPhotos=[i for i in e.get('hiddenPhotos', []) if i in ids],
                start=ordered[0].get('date', '')[:10],
                end=ordered[-1].get('date', '')[:10],
            )
            if key != source:
                event.update(notes='', kind='day', titleSource='person')
                event.pop('absorbed', None)
            if event.get('cover') not in ids:
                event['cover'] = ordered[0]['id']
            if 'datePrecision' in ordered[0]:
                event['datePrecision'] = ordered[0]['datePrecision']
            else:
                event.pop('datePrecision', None)
            events[key] = event


def album_index(db, webroot):
    """{photo id: (event, photo, hidden)} matching Admin.album_index() without importing hosting."""
    tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type IN ('table','view')")}
    _, base = archive_load(webroot, db, archive_key(webroot, db))
    events = {e['id']: e for e in base}
    upload_rows = []
    if 'upload_timeline' in tables:
        upload_rows = db.execute('SELECT payload FROM upload_timeline ORDER BY id').fetchall()
    else:
        for tbl in ('upload_events', 'upload_folders'):
            if tbl in tables:
                upload_rows.extend(db.execute(f'SELECT payload FROM {tbl} ORDER BY id').fetchall())
    for (raw,) in upload_rows:
        e = json.loads(raw)
        if e['id'] in events:
            target = events[e['id']]
            target['photos'] = list(target['photos']) + list(e['photos'])
            target['photos'].sort(key=lambda p: p['date'])
            target['hiddenPhotos'] = list(dict.fromkeys(list(target.get('hiddenPhotos', [])) + e.get('hiddenPhotos', [])))
            target['start'] = min(target['start'], e['start'])
            target['end'] = max(target['end'], e['end'])
        else:
            events[e['id']] = e
    if 'photo_dates' in tables:
        project_dates(db, events)
    if 'edits' in tables:
        for ident, raw in db.execute('SELECT id,payload FROM edits'):
            if ident not in events:
                continue
            edit = json.loads(raw)
            if 'deleted' in edit:
                events[ident]['deleted'] = edit['deleted']
            if 'hiddenPhotos' in edit:
                have = {p['id'] for p in events[ident]['photos']}
                events[ident]['hiddenPhotos'] = list(dict.fromkeys(
                    list(edit['hiddenPhotos']) + [h for h in events[ident].get('hiddenPhotos', []) if h in have]
                ))
    hidden = set()
    if 'admin_purged' in tables:
        hidden.update(r[0] for r in db.execute('SELECT photo FROM admin_purged'))
    if 'photo_hold' in tables:
        hidden.update(r[0] for r in db.execute('SELECT DISTINCT photo FROM photo_hold WHERE released IS NULL'))
    ordered = sorted(events.values(), key=lambda e: (e['start'], e['end']), reverse=True)
    for e in ordered:
        hidden.update(e.get('hiddenPhotos', []))
    index = {}
    for e in ordered:
        if e.get('deleted'):
            continue
        for p in e['photos']:
            index.setdefault(p['id'], (e, p, p['id'] in hidden))
    return index


def file_of(webroot, uploads_root, photo, size='full'):
    """The image file of a photo record in the given size (full, preview or thumb)."""
    url = photo['src'] if size == 'full' else photo.get(size) or photo['src']
    match = re.fullmatch(r'/api/upload-media/([a-f0-9]{32})/(full|preview|thumb)', url)
    if match:
        ident, kind = match.groups()
        path = Path(uploads_root) / 'images' / f'{ident}-{kind}.jpg'
        if not path.is_file():
            raise LookupError('Photo not found')
        return path
    web = Path(webroot)
    path = (web / url.lstrip('/')).resolve()
    if not path.is_relative_to(web.resolve()) or not path.is_file():
        raise LookupError('Photo not found')
    return path


def fingerprint(db_path, webroot):
    """Snapshot stamp of the album database and archive, matching Admin.fingerprint()."""
    uri = Path(db_path).resolve().as_uri() + '?mode=ro'
    with closing(sqlite3.connect(uri, uri=True)) as db:
        tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type IN ('table','view')")}
        revs = {}
        if 'settings' in tables:
            revs = dict(db.execute(
                "SELECT key,value FROM settings WHERE (key>='revision.' AND key<'revision/') OR key='archive.folded'"
            ))
        if 'archive.folded' in revs:
            catalog = 'db:' + json.loads(revs['archive.folded'])['at']
        else:
            catalog = archive_key(webroot, db)
        edits = (revs['revision.edits'] if 'revision.edits' in revs
                 else (db.execute('SELECT count(*),max(updated_at),sum(revision) FROM edits').fetchone()
                       if 'edits' in tables else None))
        holds = (revs['revision.holds'] if 'revision.holds' in revs
                 else (db.execute('SELECT count(*),max(rowid) FROM photo_hold WHERE released IS NULL').fetchone()
                       if 'photo_hold' in tables else None))
        grouping = (revs['revision.grouping'] if 'revision.grouping' in revs
                    else (db.execute("SELECT max(id) FROM admin_log WHERE action IN ('dates-apply','dates-undo','homes-apply','homes-undo')").fetchone()
                          if 'admin_log' in tables else None))
        purged = (revs['revision.purged'] if 'revision.purged' in revs
                  else (db.execute('SELECT count(*),max(at) FROM admin_purged').fetchone()
                        if 'admin_purged' in tables else None))
        key = [holds, grouping, catalog, edits, purged]
        if 'revision.uploads' in revs:
            key.append(revs['revision.uploads'])
        else:
            if 'upload_folders' in tables:
                key.append(db.execute('SELECT count(*),sum(length(payload)) FROM upload_folders').fetchone())
            if 'upload_events' in tables:
                key.append(db.execute('SELECT count(*),sum(length(payload)) FROM upload_events').fetchone())
        return json.dumps(key)
