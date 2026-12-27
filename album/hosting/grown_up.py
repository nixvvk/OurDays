"""Ask once who is grown-up on all photos in the album (Overview after first import, and Family).

Grown-up is stored in its own table (`person_grown_up`), never as an invented birthday in `person_birthday`.
Only a user-entered 4-digit year of birth goes into `person_birthday` (year-only, never shown as a birthday highlight).
"""
from contextlib import closing
from datetime import datetime
import hashlib
import json
import re
import sqlite3

if __package__:
    from . import library_names, tell_us
    from .database import now
    from .home_rules import primary_name
    from .shared_edits import person_key
else:
    import library_names, tell_us
    from database import now
    from home_rules import primary_name
    from shared_edits import person_key

LATER_KEY = 'grownUp.later'
GUESSED = ('estimated', 'unknown', 'event')


def migrate(db):
    db.execute('CREATE TABLE IF NOT EXISTS person_grown_up(member TEXT PRIMARY KEY)')


def load(db):
    """Frozenset of member IDs marked grown-up on all photos in the album."""
    try:
        return frozenset(m for m, in db.execute('SELECT member FROM person_grown_up'))
    except sqlite3.OperationalError:
        return frozenset()


def effective_born(member, births, adults):
    """Real birthday when known, otherwise 'adult' for members marked grown-up, else None."""
    born = births.get(member)
    if born:
        return born
    return 'adult' if member in adults else None


def _first_years(admin, db, settings):
    """Earliest real camera year per non-pet member across visible album photos."""
    language = settings['site']['sourceLanguage']
    aliases = {}
    members = {m['id'] for m in settings['members'] if m.get('kind') != 'pet'}
    for m in settings['members']:
        ident = m['id'] if m['id'] in members else None
        for label in [*m.get('aliases', ()), primary_name(m['name'], language)]:
            key = person_key(label)
            if key and aliases.setdefault(key, ident) != ident:
                aliases[key] = None
    extra = {}
    for sql in ("SELECT photo,member FROM person_choice WHERE action='confirm'",
                "SELECT photo,member FROM person_system"):
        try:
            for photo, member in db.execute(sql):
                if member in members:
                    extra.setdefault(photo, set()).add(member)
        except sqlite3.OperationalError:
            pass
    earliest = {}
    for event in admin.store.events(db):
        if event.get('deleted'):
            continue
        hidden = set(event.get('hiddenPhotos', ()))
        for photo in event.get('photos', ()):
            pid = photo.get('id')
            if not pid or pid in hidden or photo.get('dateFrom') in GUESSED:
                continue
            raw_date = str(photo.get('date') or '')
            if len(raw_date) < 4 or not raw_date[:4].isascii() or not raw_date[:4].isdigit():
                continue
            year = int(raw_date[:4])
            found = set(extra.get(pid, ()))
            for label in (*photo.get('people', ()), *photo.get('selections', ())):
                who = aliases.get(person_key(label)) if label else None
                if who:
                    found.add(who)
            for who in found:
                if who not in earliest or year < earliest[who]:
                    earliest[who] = year
    return earliest


def _face_crops(admin, db, members):
    """Pick one clean face crop URL per member from the active face index when available."""
    people = getattr(admin, 'people', None)
    if not people or not members:
        return {}
    crops = {}
    try:
        with people.lock:
            if not people.available():
                return {}
            people.refresh(people.version()[0])
            path = people.path
            frames = people.frames
            if not path or not path.is_file() or path.is_symlink() or not frames:
                return {}
            uri = path.resolve().as_uri() + '?mode=ro'
            with closing(sqlite3.connect(uri, uri=True)) as index:
                cols = {r[1] for r in index.execute('PRAGMA table_info(face)')}
                # Prefer a confirmed face, then an automatic/example face that is live in people.frames.
                for face_id, member in db.execute(
                        "SELECT face,member FROM person_choice WHERE action='confirm' ORDER BY batch DESC"):
                    if member in members and member not in crops and face_id in frames:
                        crops[member] = f'/api/admin/people/{face_id}/crop'
                if len(crops) < len(members) and 'example' in cols:
                    order = 'strong DESC, (w*h) DESC' if {'strong', 'w', 'h'} <= cols else 'id DESC'
                    for face_id, member in index.execute(
                            f'SELECT id,example FROM face WHERE example IS NOT NULL ORDER BY {order}'):
                        if member in members and member not in crops and face_id in frames:
                            crops[member] = f'/api/admin/people/{face_id}/crop'
                if len(crops) < len(members) and 'person' in cols:
                    order = 'strong DESC, size DESC' if {'strong', 'size'} <= cols else 'id DESC'
                    for face_id, member in index.execute(
                            f'SELECT id,person FROM face WHERE person IS NOT NULL ORDER BY {order}'):
                        if member in members and member not in crops and face_id in frames:
                            crops[member] = f'/api/admin/people/{face_id}/crop'
                if len(crops) < len(members):
                    for face_id, member in db.execute(
                            'SELECT face,member FROM person_system ORDER BY created DESC'):
                        if member in members and member not in crops and face_id in frames:
                            crops[member] = f'/api/admin/people/{face_id}/crop'
    except (sqlite3.Error, OSError, LookupError):
        return {}
    return crops


def _has_imported_photos(admin, db):
    try:
        if db.execute("""SELECT 1 FROM upload_files WHERE status IN ('published','similar','document')
                         UNION ALL SELECT 1 FROM video_files WHERE status IN ('published','similar','document') LIMIT 1""").fetchone():
            return True
    except sqlite3.OperationalError:
        pass
    return any(not e.get('deleted') and any(p['id'] not in set(e.get('hiddenPhotos', ())) for p in e.get('photos', ()))
               for e in admin.store.events(db))


def state(admin):
    settings = admin.store.site_settings()
    language = settings['site']['sourceLanguage']
    members = [m for m in settings['members'] if m.get('kind') != 'pet']
    member_ids = {m['id'] for m in members}
    with closing(admin.store.connect()) as db:
        migrate(db)
        births = admin.store.birthdays(db)
        adults = load(db)
        dismissed = bool(db.execute('SELECT 1 FROM settings WHERE key=?', (LATER_KEY,)).fetchone())
        years = _first_years(admin, db, settings)
        crops = _face_crops(admin, db, member_ids)
        has_photos = _has_imported_photos(admin, db)
        busy = bool(getattr(admin.store, 'uploads', None)) and tell_us.busy(db)
    rows = []
    for m in members:
        mid = m['id']
        born = births.get(mid, '')
        label = (m['name'].get(language) or next((v for v in m['name'].values() if v), '') or mid).strip()
        rows.append(dict(
            id=mid,
            name=label,
            names=m.get('name') or {},
            group=m.get('group') or 'family',
            face=crops.get(mid) or '',
            firstYear=years.get(mid),
            grownUp=mid in adults,
            birthday=born,
            hasFullBirthday=len(born) == 10,
        ))
    needs = any(not r['grownUp'] and not r['birthday'] for r in rows)
    revision = hashlib.sha256(json.dumps(
        [sorted(births.items()), sorted(adults), [r['id'] for r in rows]], separators=(',', ':')
    ).encode('utf-8')).hexdigest()
    return dict(
        askOverview=bool(has_photos and not busy and not dismissed and needs),
        dismissed=dismissed,
        revision=revision,
        people=rows,
    )


def save(admin, payload):
    if not isinstance(payload, dict):
        raise ValueError('Invalid request')
    action = payload.get('action') or 'save'
    if action == 'later':
        with closing(admin.store.connect()) as db, db:
            migrate(db)
            db.execute("INSERT OR REPLACE INTO settings(key,value,updated_at) VALUES(?,?,?)", (LATER_KEY, '1', now()))
        return state(admin)
    if action != 'save':
        raise ValueError('Invalid action')
    items = payload.get('people')
    if not isinstance(items, list) or not items:
        raise ValueError('Invalid people list')
    settings = admin.store.site_settings()
    valid_ids = {m['id'] for m in settings['members'] if m.get('kind') != 'pet'}
    current_year = datetime.now().year
    cleaned = []
    seen = set()
    for row in items:
        if not isinstance(row, dict):
            raise ValueError('Invalid person entry')
        mid = row.get('id')
        if not isinstance(mid, str) or mid not in valid_ids or mid in seen:
            raise ValueError('Invalid member')
        seen.add(mid)
        grown = row.get('grownUp')
        if type(grown) is not bool:
            raise ValueError('Invalid grownUp flag')
        raw_year = row.get('birthYear', '')
        if raw_year is None:
            raw_year = ''
        if not isinstance(raw_year, str):
            raise ValueError('Invalid birthYear')
        year = raw_year.strip()
        if grown:
            year = ''
        elif year:
            if not re.fullmatch(r'[0-9]{4}', year) or not 1900 <= int(year) <= current_year:
                raise ValueError('Enter a 4-digit year of birth, or leave it empty.')
        cleaned.append((mid, grown, year))

    changed = set()
    with closing(admin.store.connect()) as db, db:
        migrate(db)
        db.execute('BEGIN IMMEDIATE')
        prior_births = admin.store.birthdays(db)
        prior_adults = load(db)
        for mid, grown, year in cleaned:
            was_adult = mid in prior_adults
            old_born = prior_births.get(mid, '')
            if grown:
                if not was_adult:
                    db.execute('INSERT OR IGNORE INTO person_grown_up(member) VALUES(?)', (mid,))
                    changed.add(mid)
            else:
                if was_adult:
                    db.execute('DELETE FROM person_grown_up WHERE member=?', (mid,))
                    changed.add(mid)
                if year:
                    if len(old_born) != 10 and old_born != year:
                        db.execute('INSERT OR REPLACE INTO person_birthday(member,born) VALUES(?,?)', (mid, year))
                        changed.add(mid)
                elif len(old_born) == 4:
                    db.execute('DELETE FROM person_birthday WHERE member=?', (mid,))
                    changed.add(mid)
        if changed:
            # Allow the re-run exam to record a newly passing result without waiting for 25% more photos.
            db.executemany(
                "UPDATE person_audit SET total=0 WHERE member=? AND rule=? AND state='insufficient'",
                [(mid, library_names.RULE) for mid in changed],
            )
            # Ensure people_generation advances even if triggers were created before person_grown_up existed.
            if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='people_generation'").fetchone():
                db.execute('UPDATE people_generation SET revision=revision+1')
        db.execute("INSERT OR REPLACE INTO settings(key,value,updated_at) VALUES(?,?,?)", (LATER_KEY, '1', now()))
    if changed:
        admin.log('grown-up', '; '.join(sorted(changed)))
    # Wake background worker immediately so the album compares faces again by itself.
    wake = getattr(getattr(admin.store, 'uploads', None), 'wake', None)
    if wake is not None and hasattr(wake, 'set'):
        wake.set()
    return state(admin)
