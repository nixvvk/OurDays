"""Private trip inbox. Only an explicit answer may move a photo."""
import json
import secrets

if __package__:
    from . import home_rules
else:
    import home_rules

PAGE = 12


def source(db):
    # Background checkpoints and unrelated training answers must not invalidate the list.
    return home_rules.digest(db.execute("""SELECT key,value FROM settings WHERE
        key LIKE 'grouping.%' OR key IN ('generation','revision.uploads','revision.edits',
        'revision.grouping','revision.holds','revision.purged','revision.removed',
        'revision.stacks','revision.covers') ORDER BY key""").fetchall())


def remember(db, rows):
    # Never persist names of people, image URLs or copies of the photos here.
    db.executemany("""INSERT INTO trip_questions(photo,payload) VALUES(?,?)
        ON CONFLICT(photo) DO UPDATE SET payload=excluded.payload""",
        [(row['photo'], json.dumps({k: row[k] for k in ('date','options','suggested','reason','trip','lone')
                                   if k in row})) for row in rows])


def refresh(admin, db):
    """Discover questions under the saved settings once per album revision, including on upgrade."""
    for _ in range(3):
        stamp = source(db)
        if db.execute('SELECT 1 FROM trip_question_state WHERE source=?', (stamp,)).fetchone():
            return
        uploads = admin.store.uploads
        pending = home_rules.questions(admin, db) if uploads.trip_settings(db)[0] else []
        fresh = {row['photo'] for row in pending}
        known = fresh.union(i for i, in db.execute('SELECT photo FROM trip_questions'))
        alive, visible = set(), set()
        if known:
            admin.hidden_ids()
            visible = admin.live_photos
            targets = set()
            for event in uploads._events_readonly():
                if not event.get('deleted') and any(p['id'] in visible for p in event['photos']):
                    targets.add('kept:' + event['id'])
                for p in event['photos']:
                    if p['id'] in known and not (p.get('onTrip') or p.get('groupChoice') or p.get('locationInferred')):
                        alive.add(p['id'])
            for row in pending:
                row['options'] = [o for o in row['options'] if not o.get('kept') or o['key'] in targets]
                if row['suggested'] and not any(o['key'] == row['suggested'] for o in row['options']):
                    row.update(suggested='', trip='', reason=[r for r in row['reason'] if r != 'travellers'])
        # Do the expensive discovery outside the write transaction. Never install a stale result.
        db.execute('BEGIN IMMEDIATE')
        if stamp != source(db):
            db.rollback()
            continue
        if db.execute('SELECT 1 FROM trip_question_state WHERE source=?', (stamp,)).fetchone():
            db.rollback()
            return
        remember(db, pending)
        db.executemany('DELETE FROM trip_questions WHERE photo=?', [(i,) for i in known - alive])
        # Regroup skips protected sources. Keep their unresolved questions, but never
        # silently apply an old suggestion to a changed event or a hidden destination.
        db.executemany('UPDATE trip_questions SET visible=?,current=? WHERE photo=?',
                       [(i in visible, i in fresh, i) for i in alive])
        db.execute("""INSERT INTO trip_question_state(id,source,version) VALUES(1,?,?)
            ON CONFLICT(id) DO UPDATE SET source=excluded.source,version=excluded.version""",
                   (stamp, secrets.token_urlsafe(24)))
        db.commit()
        return
    raise FileExistsError


def cached_count(db):
    """Opening the family album must not start trip discovery for the admin badge."""
    return db.execute("""SELECT count(*) FROM trip_questions WHERE visible AND EXISTS(
        SELECT 1 FROM trip_question_state WHERE source=?)""", (source(db),)).fetchone()[0]


def questions(admin, db, offset=0, count=False):
    if not getattr(admin.store, 'uploads', None):
        return {'total': 0}
    with admin.trip_question_lock:
        refresh(admin, db)
    db.execute('BEGIN')
    state = db.execute('SELECT source,version,deferred FROM trip_question_state').fetchone()
    if not state or state[0] != source(db):
        raise FileExistsError
    _, version, deferred = state
    total, suggested = db.execute("""SELECT count(*), count(*) FILTER (WHERE current AND NOT later
        AND json_extract(payload,'$.suggested')<>'') FROM trip_questions WHERE visible""").fetchone()
    if count:
        return {'total': total}
    offset = min(offset // PAGE, max(0, (total - 1) // PAGE)) * PAGE
    page = db.execute("""SELECT photo,payload,later,current FROM trip_questions WHERE visible
        ORDER BY later, json_extract(payload,'$.date') DESC, photo LIMIT ? OFFSET ?""", (PAGE, offset)).fetchall()
    ids = {i for i, *_ in page}
    frames, titles, origins = {}, {}, {}
    if ids:
        for e in admin.store.uploads._events_readonly():
            if e.get('deleted'):
                continue
            titles['kept:' + e['id']] = e.get('title', '')
            for p in e['photos']:
                if p['id'] in ids:
                    frames[p['id']] = dict(p)
                    origins[p['id']] = (e['id'], e['start'][:4])
        admin.store.confirmed_names([{'photos': list(frames.values())}], db)
    rows = []
    for photo, raw, later, current in page:
        p = frames.get(photo)
        if not p:
            raise FileExistsError
        row = json.loads(raw)
        if not current:
            row['event'], row['year'] = origins[photo]
            row.update(options=[], suggested='', trip='', reason=[r for r in row['reason'] if r == 'no_location'])
        for option in row['options']:
            if titles.get(option['key']):
                option['title'] = titles[option['key']]
                if row['suggested'] == option['key']:
                    row['trip'] = option['title']
        rows.append(dict(row, photo=photo, later=bool(later), protected=not current,
                         home=not row.get('lone'), thumb=p['thumb'], full=p.get('src') or p.get('preview') or p['thumb'],
                         people=list(dict.fromkeys(p.get('people', []) + p.get('selections', [])))))
    saved = db.execute("SELECT token FROM home_undo WHERE json_extract(payload,'$.placement')=1").fetchone()
    undo = json.loads(deferred)['token'] if deferred else saved[0] if saved else None
    return dict(rows=rows, offset=offset, limit=PAGE, total=total, suggestedCount=suggested, version=version, undo=undo)


def regroup(admin, db, action, body, stamp, still=None):
    """Pair the queue snapshot with the existing single-slot homes undo, in the same transaction."""
    if action == 'undo':
        row = db.execute("SELECT json_extract(payload,'$.questions') FROM home_undo WHERE token=?",
                         (body.get('undo') if isinstance(body.get('undo'), str) else '',)).fetchone()
    result = home_rules.change(admin, db, action, body, stamp, retry=0 if action == 'place' else 3, still=still)
    if action == 'get' and result.get('undo'):
        if db.execute("SELECT 1 FROM home_undo WHERE json_extract(payload,'$.placement')=1").fetchone():
            result['undo'] = None
    if action in ('apply', 'place'):
        previous = db.execute('SELECT photo,payload,later FROM trip_questions').fetchall()
        db.execute("""UPDATE home_undo SET payload=json_set(payload,'$.questions',json(?),'$.placement',?)""",
                   (json.dumps(previous), int(action == 'place')))
        remember(db, result['pending'])
        db.executemany('DELETE FROM trip_questions WHERE photo=?', [(i,) for i in body.get('choices', {})])
    if action == 'undo' and row and row[0]:
        db.execute('DELETE FROM trip_questions')
        db.executemany('INSERT INTO trip_questions(photo,payload,later) VALUES(?,?,?)', json.loads(row[0]))
    if action in ('apply', 'place', 'undo'):
        db.execute('DELETE FROM trip_question_state')
    return result


def decide(admin, db, action, body, stamp):
    if not getattr(admin.store, 'uploads', None):
        raise LookupError('Event not found')
    state = db.execute('SELECT source,version,deferred FROM trip_question_state').fetchone()
    if action == 'undo':
        token = body.get('undo')
        if not isinstance(token, str):
            raise ValueError('Invalid request')
        if state and state[2]:
            saved = json.loads(state[2])
            db.execute('BEGIN IMMEDIATE')
            if token != saved['token'] or db.execute("""UPDATE trip_question_state SET deferred=NULL,
                    version=? WHERE deferred=?""", (secrets.token_urlsafe(24), state[2])).rowcount != 1:
                raise FileExistsError
            db.execute('UPDATE trip_questions SET later=0 WHERE photo=?', (saved['photo'],))
            log(db, admin, stamp, 'trip-later-undo')
        elif db.execute("SELECT 1 FROM home_undo WHERE token=? AND json_extract(payload,'$.placement')=1",
                        (token,)).fetchone():
            regroup(admin, db, 'undo', body, stamp)
        else:
            raise FileExistsError
        return {'ok': True}
    if not state or state[1] != body.get('version') or state[0] != source(db):
        raise FileExistsError
    if body.get('all') is True and set(body) == {'all', 'version'}:
        picks = dict(db.execute("""SELECT photo,json_extract(payload,'$.suggested') FROM trip_questions
            WHERE visible AND current AND NOT later AND json_extract(payload,'$.suggested')<>''"""))
        if not picks:
            raise FileExistsError
    else:
        photo, choice = body.get('photo'), body.get('choice')
        if set(body) != {'photo', 'choice', 'version'} or not isinstance(photo, str) or not isinstance(choice, str):
            raise ValueError('Invalid request')
        row = db.execute('SELECT payload,later,current FROM trip_questions WHERE photo=? AND visible', (photo,)).fetchone()
        if not row:
            raise FileExistsError
        if choice == 'later':
            if row[1]:
                return {'changed': 0}
            db.execute('BEGIN IMMEDIATE')
            if state[0] != source(db) or db.execute("""UPDATE trip_question_state SET version=?,deferred=?
                    WHERE version=?""", (secrets.token_urlsafe(24), json.dumps(dict(photo=photo,
                    token=secrets.token_urlsafe(24))), state[1])).rowcount != 1:
                raise FileExistsError
            db.execute('UPDATE trip_questions SET later=1 WHERE photo=?', (photo,))
            log(db, admin, stamp, 'trip-later')
            return {'changed': 0}
        question = json.loads(row[0])
        allowed = {o['key'] for o in question['options']} | {'own'}
        if not question.get('lone'):
            allowed.add('home')
        if not row[2] or choice not in allowed:
            raise FileExistsError
        picks = {photo: choice}
    # Other tools can edit events without the import lock. The answer is checked under the write lock against
    # what a regroup reads (home_rules.inputs), and never retried: a stale selection must not become a new one.
    # Unrelated background writes (recognition, pets, privacy checks) do not count as a change.
    if state[0] != source(db):
        raise FileExistsError
    def still(locked):
        return (locked.execute('SELECT source,version FROM trip_question_state').fetchone() == (state[0], state[1])
                and source(locked) == state[0])
    result = regroup(admin, db, 'place', {'choices': picks}, stamp, still=still)
    return dict(changed=len(picks), undo=result['undo'])


def log(db, admin, stamp, action):
    db.execute('INSERT INTO admin_log(at,action,photo,event,kind,admin) VALUES(?,?,?,?,?,?)',
               (stamp, action, '', '', '', getattr(admin.actor, 'name', '') or ''))
