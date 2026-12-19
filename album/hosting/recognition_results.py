"""Results for People and Pets (Preview 4.2): who the album knows, on how many photos, and a reversible "Not X".

Teach (rounds, groups, accuracy checks) stays in the existing People and Pets endpoints. This module only reads
what those decisions produced, plus one correction: "Not X" on a single photo, with an exact undo. Counts come from
Admin.member_photos, so the Family page and Results always agree.
"""
import hashlib
import json
import secrets
import time
from contextlib import closing

VIEWS = ('confirmed', 'found', 'waiting', 'tagged')
LIMITS = (24, 48, 96)


def migrate(db):
    db.execute("""CREATE TABLE IF NOT EXISTS recognition_undo(batch TEXT PRIMARY KEY,member TEXT NOT NULL,
                  before TEXT NOT NULL,after TEXT NOT NULL,at REAL NOT NULL)""")


def revision(db):
    """Changes whenever a decision, the family list or the photos change. Recognition progress alone does not."""
    rows = db.execute("""SELECT key,value FROM settings WHERE key IN ('members','pet.labels','pet.notOurs',
        'revision.people','revision.uploads','revision.edits','revision.holds','revision.purged','revision.removed')
        ORDER BY key""").fetchall()
    return hashlib.sha256(json.dumps(rows).encode()).hexdigest()[:32]


def scan(admin, db):
    """The album's own pass over all photos. "done" only for the people index that is active now."""
    people = admin.people
    raw = people.refresh_status(db)
    state = {'working': 'running', 'queued': 'queued', 'blocked': 'queued', 'failed': 'failed',
             'retrying': 'failed', 'paused': 'paused', 'off': 'paused'}.get(raw, 'done')
    if state == 'done' and getattr(people, 'refreshing', False):
        state = 'running'
    job = db.execute("SELECT cursor,total FROM processing_job WHERE module='faces' ORDER BY id DESC LIMIT 1").fetchone() \
        if db.execute("SELECT 1 FROM sqlite_master WHERE name='processing_job'").fetchone() else None
    done, total = (min(job[0], job[1]), job[1]) if job else (0, 0)
    if state == 'done':
        done = total
    return dict(state=state, done=done, total=total, finished=state == 'done',
                job=str(getattr(people, 'generation', '') or ''))


def audits(admin):
    """Accuracy-check state per person, from the existing auto-naming status. Empty while no index is ready."""
    try:
        from . import auto_name
    except ImportError:
        import auto_name
    try:
        rows = auto_name.request(admin, None, '').get('people', [])
    except (FileExistsError, LookupError, OSError):
        return {}
    out = {}
    for row in rows:
        a = row.get('audit') or {}
        out[row['member']] = dict(state=a.get('state', 'none'), required=a.get('planned', 0), checked=a.get('checked', 0),
                                  planned=a.get('planned', 0), remaining=a.get('remaining', 0),
                                  paused='correction' if a.get('state') == 'paused' else None,
                                  enabled=bool(row.get('enabled')))
    return out


def folds(admin, db, kind):
    if kind == 'pets':
        try:
            from . import pet_review
        except ImportError:
            import pet_review
        later = db.execute('SELECT count(*) FROM pet_visual WHERE candidate=-1').fetchone()[0] \
            if db.execute("SELECT 1 FROM sqlite_master WHERE name='pet_visual'").fetchone() else 0
        return dict(notOurs=dict(photos=len(pet_review.not_ours(db))), later=dict(photos=later))
    if not db.execute("SELECT 1 FROM sqlite_master WHERE name='person_other'").fetchone():
        return dict(notFamily=dict(groups=0, faces=0), later=dict(groups=0, faces=0))
    counts = {a: (g, f) for a, g, f in db.execute("""SELECT action,count(DISTINCT collection),count(*) FROM person_other
        WHERE action IN ('not_relative','later') GROUP BY action""")}
    return dict(notFamily=dict(zip(('groups', 'faces'), counts.get('not_relative', (0, 0)))),
                later=dict(zip(('groups', 'faces'), counts.get('later', (0, 0)))))


def results(admin, kind):
    if kind not in ('people', 'pets'):
        raise ValueError('Invalid kind')
    live = admin.store.site_settings()
    language = live['site']['sourceLanguage']
    photos = admin.member_photos(live)
    found = audits(admin) if kind == 'people' else {}
    with closing(admin.store.connect()) as db:
        current = scan(admin, db)
        rev = revision(db)
        fold = folds(admin, db, kind)
    members = []
    for m in live['members']:
        if (m.get('kind') == 'pet') != (kind == 'pets'):
            continue
        routes = photos.get(m['id'], {})
        audit = found.get(m['id'])
        busy = audit and audit['state'] in ('running', 'paused')
        members.append(dict(id=m['id'], name=m['name'].get(language) or next(iter(m['name'].values()), ''),
                            group=m.get('group', ''), **{v: len(routes.get(v, ())) for v in VIEWS},
                            audit=audit, checked=current['finished'] and not busy))
    return dict(revision=rev, scan=current, members=members, folds=fold)


def place_of(event, photo):
    return photo.get('place') or event.get('place', '')


def faces_for(db, member, view):
    if view == 'confirmed':
        return dict(db.execute("SELECT photo,face FROM person_choice WHERE member=? AND action IN ('confirm','pet')", (member,)))
    if view in ('found', 'waiting'):
        return dict(db.execute('SELECT photo,face FROM person_system WHERE member=?', (member,)))
    return {}


def detail(admin, member, view, offset=0, limit=48):
    live = admin.store.site_settings()
    if member not in {m['id'] for m in live['members']}:
        raise LookupError('Family member not found')
    if view not in VIEWS:
        raise ValueError('Invalid view')
    if type(offset) is not int or offset < 0 or limit not in LIMITS:
        raise ValueError('Invalid page')
    chosen = admin.member_photos(live).get(member, {}).get(view, set())
    index = admin.review_index()
    with closing(admin.store.connect()) as db:
        rev = revision(db)
        faces = faces_for(db, member, view)
    rows = sorted((index[p] for p in chosen if p in index), key=lambda r: (str(r[1].get('date', '')), r[1]['id']), reverse=True)
    out = []
    for event, photo, hidden in rows[offset:offset+limit]:
        face = faces.get(photo['id'])
        out.append(dict(photo=photo['id'], face=str(face) if face is not None else None,
                        thumb=f"/api/admin/media/{photo['id']}/thumb", full=f"/api/admin/media/{photo['id']}/full",
                        crop=f'/api/admin/people/{face}/crop' if face is not None and view != 'tagged' else None,
                        date=str(photo.get('date', '')), datePrecision=photo.get('datePrecision', ''),
                        dateFrom=photo.get('dateFrom', ''), place=place_of(event, photo),
                        event=event.get('title', ''), hidden=bool(hidden)))
    return dict(revision=rev, member=member, view=view, total=len(rows), offset=offset, limit=limit, photos=out)


def snapshot(db, member, face):
    """Everything a "Not X" can change for this member, so undo restores it exactly or refuses."""
    return dict(choice=db.execute('SELECT * FROM person_choice WHERE face=?', (face,)).fetchone(),
                exclusion=db.execute('SELECT * FROM person_exclusion WHERE face=? AND member=?', (face, member)).fetchone(),
                system=db.execute('SELECT face,photo,control FROM person_system WHERE member=? ORDER BY face', (member,)).fetchall(),
                systemRow=db.execute('SELECT * FROM person_system WHERE face=?', (face,)).fetchone(),
                rejected=db.execute('SELECT * FROM person_rejected WHERE face=? AND member=?', (face, member)).fetchone(),
                audit=db.execute('SELECT rule,state,enabled FROM person_audit WHERE member=? ORDER BY rule', (member,)).fetchall())


def plain(value):
    return json.loads(json.dumps(value))


def not_this(admin, member, body, stamp):
    """Remove this member's name from one photo. Confirmed faces go back to "Later" and the album learns the refusal.
    A name the album found is removed and that person's automatic names pause until a new accuracy check."""
    if not isinstance(body, dict) or set(body) - {'photo', 'face', 'view', 'revision'}:
        raise ValueError('Invalid request')
    view, photo, face = body.get('view'), body.get('photo'), body.get('face')
    if view == 'tagged':
        raise ValueError('This name comes from the photo library. Change it there, then import again.')
    if view not in ('confirmed', 'found', 'waiting') or not isinstance(photo, str) or not isinstance(face, str) or not face.isdigit():
        raise ValueError('Invalid request')
    face = int(face)
    live = admin.store.site_settings()
    if member not in {m['id'] for m in live['members']}:
        raise LookupError('Family member not found')
    try:
        from . import face_audit
    except ImportError:
        import face_audit
    actor = getattr(admin.actor, 'name', '') or ''
    with closing(admin.store.connect()) as db, db:
        migrate(db)
        db.execute('BEGIN IMMEDIATE')
        if body.get('revision') != revision(db):
            raise FileExistsError
        before = snapshot(db, member, face)
        batch = int(time.time() * 1000)
        if view == 'confirmed':
            row = before['choice']
            if not row or row[1] != photo or row[3] != member or row[2] not in ('confirm', 'pet'):
                raise FileExistsError
            db.execute('DELETE FROM person_choice WHERE face=?', (face,))
            db.execute('INSERT OR IGNORE INTO person_exclusion VALUES(?,?,?,?)', (face, photo, member, batch))
            db.execute('INSERT INTO person_choice VALUES(?,?,?,?,?,?,?,?)', (face, photo, 'later', '', batch, actor, stamp, row[2]))
        else:
            row = before['systemRow']
            if not row or row[1] != photo or row[2] != member:
                raise FileExistsError
            face_audit.remove(db, member, face)
        after = snapshot(db, member, face)
        token = secrets.token_urlsafe(18)
        db.execute('INSERT INTO recognition_undo VALUES(?,?,?,?,?)',
                   (token, member, json.dumps(plain(before)), json.dumps(plain(after)), time.time()))
        db.execute('INSERT INTO admin_log(at,action,photo,event,kind,admin) VALUES(?,?,?,?,?,?)',
                   (stamp, 'results-not', photo, '', member, actor))
        paused = any(state == 'paused' for _, state, _ in after['audit']) and not any(state == 'paused' for _, state, _ in before['audit'])
        audit = next(({'state': s, 'enabled': bool(e)} for r, s, e in after['audit'] if not r.startswith('previous:')), None)
    admin.cache_key = None
    admin.people.queue_key = None
    return dict(removed=1, batch=token, paused=paused, audit=audit)


def undo(admin, body, stamp):
    token = body.get('batch') if isinstance(body, dict) else None
    if not isinstance(token, str):
        raise ValueError('Invalid request')
    with closing(admin.store.connect()) as db, db:
        migrate(db)
        db.execute('BEGIN IMMEDIATE')
        saved = db.execute('SELECT member,before,after FROM recognition_undo WHERE batch=?', (token,)).fetchone()
        if not saved:
            raise FileExistsError
        member, before, after = saved[0], json.loads(saved[1]), json.loads(saved[2])
        face = (before['choice'] or before['systemRow'] or [None])[0]
        # Refuse if anything this correction touched changed since: undo restores, it never merges.
        if plain(snapshot(db, member, face)) != after:
            raise FileExistsError
        db.execute('DELETE FROM person_choice WHERE face=?', (face,))
        if before['choice']:
            db.execute('INSERT INTO person_choice VALUES(?,?,?,?,?,?,?,?)', before['choice'])
        db.execute('DELETE FROM person_exclusion WHERE face=? AND member=?', (face, member))
        if before['exclusion']:
            db.execute('INSERT INTO person_exclusion VALUES(?,?,?,?)', before['exclusion'])
        db.execute('DELETE FROM person_rejected WHERE face=? AND member=?', (face, member))
        if before['rejected']:
            db.execute('INSERT INTO person_rejected VALUES(?,?,?)', before['rejected'])
        if before['systemRow'] and not after['systemRow']:
            db.execute('INSERT INTO person_system VALUES(?,?,?,?,?,?)', before['systemRow'])
        db.executemany('UPDATE person_system SET control=? WHERE face=?', [(c, f) for f, _, c in before['system']])
        db.executemany('UPDATE person_audit SET state=?,enabled=? WHERE member=? AND rule=?',
                       [(s, e, member, r) for r, s, e in before['audit']])
        db.execute('DELETE FROM recognition_undo WHERE batch=?', (token,))
        db.execute('INSERT INTO admin_log(at,action,photo,event,kind,admin) VALUES(?,?,?,?,?,?)',
                   (stamp, 'results-undo', '', '', member, getattr(admin.actor, 'name', '') or ''))
    admin.cache_key = None
    admin.people.queue_key = None
    return {'ok': True}
