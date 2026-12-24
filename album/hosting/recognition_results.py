"""Results for People and Pets (Preview 4.2): who the album knows, on how many photos, and a reversible "Not X".

Teach (rounds, groups, accuracy checks) stays in the existing People and Pets endpoints. This module only reads
what those decisions produced, plus one correction: "Not X" on a single photo, with an exact undo. Counts come from
Admin.member_photos, so the Family page and Results always agree.
"""
import hashlib
import json
import secrets
import time
from contextlib import closing, nullcontext

try:
    from . import library_names, own_adds, stills, video_names, video_people
except ImportError:
    import library_names
    import own_adds
    import stills
    import video_names
    import video_people

VIEWS = ('confirmed', 'found', 'waiting', 'tagged')
LIMITS = (24, 48, 96)


KEEP_UNDO = 30 * 86400


def migrate(db):
    db.execute("""CREATE TABLE IF NOT EXISTS recognition_undo(batch TEXT PRIMARY KEY,member TEXT NOT NULL,
                  photo TEXT NOT NULL,face INTEGER NOT NULL,before TEXT NOT NULL,after TEXT NOT NULL,at REAL NOT NULL)""")


def forget_undo(db, member=None, photos=None, everything=False):
    """Drop undo history that would bring back a name: when a person is forgotten, photos are purged,
    or recognition is reset or recovered. Undo then answers that the change can no longer be undone."""
    if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='recognition_undo'").fetchone():
        return
    if everything:
        db.execute('DELETE FROM recognition_undo')
    if member is not None:
        db.execute('DELETE FROM recognition_undo WHERE member=?', (member,))
    if photos:
        db.executemany('DELETE FROM recognition_undo WHERE photo=?', ((p,) for p in photos))


def revision(db):
    """Changes whenever a decision, the family list or the photos change. Recognition progress alone does not."""
    rows = db.execute("""SELECT key,value FROM settings WHERE key IN ('members','pet.labels','pet.notOurs',
        'revision.people','revision.uploads','revision.edits','revision.holds','revision.purged','revision.removed')
        ORDER BY key""").fetchall()
    return hashlib.sha256(json.dumps(rows).encode()).hexdigest()[:32]


def table(db, name):
    return bool(db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)).fetchone())


def scan(admin, db, kind='people'):
    """The album's own pass over all photos, for this kind. "done" only when the pass really finished:
    for people, the face jobs are idle and the people index in use is the one the last pass produced;
    for pets, the existing-photo check is not running and no photo is left to check."""
    if kind == 'pets':
        try:
            from . import pet_review
        except ImportError:
            import pet_review
        if not hasattr(admin, 'pet_scan'):
            admin.pet_scan = pet_review.Backfill(admin)
        progress = dict(admin.pet_scan.progress)
        left = len(admin.pet_scan.candidates(db)) if admin.pet_scan.reader() else None
        # The existing-photo check runs only when an administrator starts it, so a stopped check is paused, not queued.
        if progress.get('state') in ('running', 'stopping'):
            state = 'running'
        elif progress.get('state') in ('failed', 'updateReader'):
            state = 'failed'
        elif left is None:
            state = 'paused'
        else:
            state = 'done' if not left else 'paused'
        total = progress.get('total') or 0
        done = total if state == 'done' else min(progress.get('checked') or 0, total)
        return dict(state=state, done=done, total=total, finished=state == 'done', job=f'pets:{left}')
    people = admin.people
    raw = people.refresh_status(db)
    state = {'working': 'running', 'queued': 'queued', 'blocked': 'queued', 'failed': 'failed',
             'retrying': 'failed', 'paused': 'paused', 'off': 'paused', 'waiting': 'done'}.get(raw, 'queued')
    active = db.execute('SELECT active FROM people_generation WHERE ready=revision').fetchone() \
        if table(db, 'people_generation') else None
    loaded = getattr(people, 'generation', None)
    if state == 'done' and (getattr(people, 'refreshing', False) or not active or active[0] != loaded):
        state = 'running'
    job = db.execute("SELECT cursor,total FROM processing_job WHERE module='faces' ORDER BY id DESC LIMIT 1").fetchone() \
        if table(db, 'processing_job') else None
    done, total = (min(job[0], job[1]), job[1]) if job else (0, 0)
    if state == 'done':
        done = total
    return dict(state=state, done=done, total=total, finished=state == 'done', job=str(loaded or ''))


def shown(admin, db):
    """Photos Results may show: in the album, not hidden, and not waiting in the privacy check.
    The Family page counts hidden photos too, for its removal guard. Results does not show them."""
    private = {p for p, in db.execute("SELECT photo FROM review_items WHERE kind='sensitive' AND state='open'")} \
        if table(db, 'review_items') else set()
    return {k: (e, p) for k, (e, p, hidden) in admin.review_index().items() if not hidden and k not in private}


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
                                  enabled=bool(row.get('enabled')),
                                  library=(row.get('library') or {}).get('state', 'none'),
                                  learning=bool(((row.get('library') or {}).get('exam') or {}).get('checked')))
    return out


def folds(admin, db, kind):
    if kind == 'pets':
        try:
            from . import pet_review
        except ImportError:
            import pet_review
        # The same list Pets shows: eligible, unnamed, visible suggestions that were set aside.
        rows = pet_review.review(admin, db, None, '').get('photos', {})
        later = sum(1 for p in rows.values() if p.get('skipped') and not p.get('names'))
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
        current = scan(admin, db, kind)
        rev = revision(db)
        fold = folds(admin, db, kind)
        visible = shown(admin, db)
    members = []
    for m in live['members']:
        if (m.get('kind') == 'pet') != (kind == 'pets'):
            continue
        routes = photos.get(m['id'], {})
        audit = found.get(m['id'])
        busy = audit and audit['state'] in ('running', 'paused')
        members.append(dict(id=m['id'], name=m['name'].get(language) or next(iter(m['name'].values()), ''),
                            group=m.get('group', ''), **{v: len(routes.get(v, set()) & visible.keys()) for v in VIEWS},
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


def ready(admin):
    """After a restore the album first repeats the later Forgets. Until then names it found are not shown and not changed."""
    if getattr(admin.store, 'recognition_block', None):
        raise FileExistsError


def detail(admin, member, view, offset=0, limit=48):
    live = admin.store.site_settings()
    if member not in {m['id'] for m in live['members']}:
        raise LookupError('Family member not found')
    if view not in VIEWS:
        raise ValueError('Invalid view')
    if type(offset) is not int or offset < 0 or limit not in LIMITS:
        raise ValueError('Invalid page')
    if view != 'tagged':    # those names come from the photo library
        ready(admin)
    chosen = admin.member_photos(live).get(member, {}).get(view, set())
    pet = any(m['id'] == member and m.get('kind') == 'pet' for m in live['members'])
    with closing(admin.store.connect()) as db:
        rev = revision(db)
        faces = faces_for(db, member, view)
        visible = shown(admin, db)
        films, by_hand = video_people.origins(db), video_names.by_hand(db)
        own = own_adds.steps(db) if view != 'tagged' else {}
    # Filter before paging, so a hidden or private photo never leaves a hole or shows through the total.
    rows = sorted((visible[p] for p in chosen if p in visible), key=lambda r: (str(r[1].get('date', '')), r[1]['id']), reverse=True)
    out = []
    for event, photo in rows[offset:offset+limit]:
        face = faces.get(photo['id'])
        # A name without a face (a library tag, a pet label, an approved name update) is corrected where it was made.
        fix = 'card' if member in by_hand.get(photo['id'].removeprefix('upload-'), ()) else 'videos' if (photo['id'], member) in films else None if face is not None and view != 'tagged' else 'library' if view == 'tagged' else 'pets' if pet else 'names'
        out.append(dict(photo=photo['id'], face=str(face) if face is not None else None, canRemove=fix is None, fixIn=fix,
                        thumb=f"/api/admin/media/{photo['id']}/thumb", full=f"/api/admin/media/{photo['id']}/full",
                        crop=f'/api/admin/people/{face}/crop' if face is not None and view != 'tagged' else None,
                        date=str(photo.get('date', '')), datePrecision=photo.get('datePrecision', ''),
                        dateFrom=photo.get('dateFrom', ''), place=place_of(event, photo),
                        event=event.get('title', ''), **(dict(own=True) if photo['id'] in own else {}),
                        **({} if stills.is_still(photo) else dict(media='video', seconds=photo.get('seconds', 0),
                                                                  play=f"/api/admin/upload-media/{photo['id'].removeprefix('upload-')}/play"))))
    return dict(revision=rev, member=member, view=view, total=len(rows), offset=offset, limit=limit, photos=out)


def snapshot(db, member, face, controls=None):
    """Everything a "Not X" can change for this member, so undo restores it exactly or refuses.
    controls limits the control flags kept to the rows the correction changed."""
    system = db.execute('SELECT face,photo,control FROM person_system WHERE member=? ORDER BY face', (member,)).fetchall()
    return dict(choice=db.execute('SELECT * FROM person_choice WHERE face=?', (face,)).fetchone(),
                exclusion=db.execute('SELECT * FROM person_exclusion WHERE face=? AND member=?', (face, member)).fetchone(),
                system=[r for r in system if controls is None or r[0] in controls],
                systemRow=db.execute('SELECT * FROM person_system WHERE face=?', (face,)).fetchone(),
                rejected=db.execute('SELECT * FROM person_rejected WHERE face=? AND member=?', (face, member)).fetchone(),
                audit=db.execute('SELECT rule,state,enabled FROM person_audit WHERE member=? ORDER BY rule', (member,)).fetchall())


def plain(value):
    return json.loads(json.dumps(value))


def not_this(admin, member, body, stamp):
    """Remove this member's name from one photo. Confirmed faces go back to "Later" and the album learns the refusal.
    A name the album found is removed and that person's automatic names pause until a new accuracy check. A photo that
    the album added by itself then waits in Sort imports again (own_adds)."""
    if not isinstance(body, dict) or set(body) - {'photo', 'face', 'view', 'revision'}:
        raise ValueError('Invalid request')
    view, photo, face = body.get('view'), body.get('photo'), body.get('face')
    if view == 'tagged':
        raise ValueError('This name comes from the photo library. Change it there, then import again.')
    if view not in ('confirmed', 'found', 'waiting') or not isinstance(photo, str) or not isinstance(face, str) or not face.isdigit():
        raise ValueError('Invalid request')
    ready(admin)
    face = int(face)
    live = admin.store.site_settings()
    if member not in {m['id'] for m in live['members']}:
        raise LookupError('Family member not found')
    try:
        from . import face_audit
    except ImportError:
        import face_audit
    actor = getattr(admin.actor, 'name', '') or ''
    uploads = getattr(admin.store, 'uploads', None)
    with uploads.lock if uploads else nullcontext(), closing(admin.store.connect()) as db, db:
        migrate(db)
        visible = shown(admin, db).keys() if own_adds.steps(db) else set()
        db.execute('BEGIN IMMEDIATE')
        if body.get('revision') != revision(db):
            raise FileExistsError
        before = snapshot(db, member, face)
        own, stay = own_adds.candidates(db, {photo}, visible)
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
        moved, hashes = own_adds.after_removal(uploads, db, member, own, stay, visible)
        after = snapshot(db, member, face)
        # Keep only the control flags this correction changed, not every row of the person.
        old, new = {r[0]: r for r in before['system']}, {r[0]: r for r in after['system']}
        touched = {f for f in old.keys() & new.keys() if old[f] != new[f]}
        before['system'] = [old[f] for f in sorted(touched)]
        after['system'] = [new[f] for f in sorted(touched)]
        token = secrets.token_urlsafe(18)
        db.execute('DELETE FROM recognition_undo WHERE at<?', (time.time() - KEEP_UNDO,))
        db.execute('INSERT INTO recognition_undo VALUES(?,?,?,?,?,?,?)',
                   (token, member, photo, face, json.dumps(plain(before)), json.dumps(plain(after)), time.time()))
        db.execute('INSERT INTO admin_log(at,action,photo,event,kind,admin) VALUES(?,?,?,?,?,?)',
                   (stamp, 'results-not', photo, '', member, actor))
        paused = any(state == 'paused' for _, state, _ in after['audit']) and not any(state == 'paused' for _, state, _ in before['audit'])
        audit = next(({'state': s, 'enabled': bool(e)} for r, s, e in sorted(after['audit'], key=lambda r: r[0] == library_names.RULE) if not r.startswith('previous:')), None)
    admin.cache_key = None
    admin.people.queue_key = None
    if moved['sentBack']:
        own_adds.refresh(admin, hashes)
    return dict(removed=1, batch=token, paused=paused, audit=audit, **moved)


def undo(admin, body, stamp):
    token = body.get('batch') if isinstance(body, dict) else None
    if not isinstance(token, str):
        raise ValueError('Invalid request')
    ready(admin)
    with closing(admin.store.connect()) as db, db:
        migrate(db)
        db.execute('BEGIN IMMEDIATE')
        saved = db.execute('SELECT member,face,before,after,photo FROM recognition_undo WHERE batch=? AND at>=?',
                           (token, time.time() - KEEP_UNDO)).fetchone()
        if not saved:
            raise FileExistsError
        member, face, before, after = saved[0], saved[1], json.loads(saved[2]), json.loads(saved[3])
        # Refuse if anything this correction touched changed since: undo restores, it never merges.
        if plain(snapshot(db, member, face, {r[0] for r in after['system']})) != after:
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
        # A photo that went back to Sort imports stays there. The name is suggested again on its card.
        if before['systemRow'] and not after['systemRow'] and not own_adds.waits(db, saved[4]):
            db.execute('INSERT INTO person_system VALUES(?,?,?,?,?,?)', before['systemRow'])
        db.executemany('UPDATE person_system SET control=? WHERE face=?', [(c, f) for f, _, c in before['system']])
        db.executemany('UPDATE person_audit SET state=?,enabled=? WHERE member=? AND rule=?',
                       [(s, e, member, r) for r, s, e in before['audit']])
        if library_names.RULE not in {r for r, _, _ in before['audit']}:
            db.execute('DELETE FROM person_audit WHERE member=? AND rule=?', (member, library_names.RULE))
        db.execute('DELETE FROM recognition_undo WHERE batch=?', (token,))
        db.execute('INSERT INTO admin_log(at,action,photo,event,kind,admin) VALUES(?,?,?,?,?,?)',
                   (stamp, 'results-undo', '', '', member, getattr(admin.actor, 'name', '') or ''))
    admin.cache_key = None
    admin.people.queue_key = None
    return {'ok': True}
