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
    def discover():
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
        return pending, fresh, known, alive, visible

    stamp = source(db)
    if db.execute('SELECT 1 FROM trip_question_state WHERE source=?', (stamp,)).fetchone():
        return
    # Do the expensive discovery outside the write transaction first. On a busy album background passes change the
    # source while it runs, so then discover once more under the write lock, where nothing else can change.
    found = discover()
    db.execute('BEGIN IMMEDIATE')
    if stamp != source(db):
        stamp = source(db)
        found = discover()
    if db.execute('SELECT 1 FROM trip_question_state WHERE source=?', (stamp,)).fetchone():
        db.rollback()
        return
    pending, fresh, known, alive, visible = found
    listed = 'SELECT photo,payload,later,visible,current FROM trip_questions ORDER BY photo'
    before = db.execute(listed).fetchall()
    remember(db, pending)
    db.executemany('DELETE FROM trip_questions WHERE photo=?', [(i,) for i in known - alive])
    # Regroup skips protected sources. Keep their unresolved questions, but never
    # silently apply an old suggestion to a changed event or a hidden destination.
    db.executemany('UPDATE trip_questions SET visible=?,current=? WHERE photo=?',
                   [(i in visible, i in fresh, i) for i in alive])
    # The version names the list the admin sees. Background passes change the source all the time on a busy album,
    # and the admin page's counter rebuilds the list then. Keep the version when the list itself is the same, so an
    # answer to the list on screen is not refused only because the counter looked meanwhile.
    saved = db.execute('SELECT version FROM trip_question_state').fetchone()
    version = saved[0] if saved and db.execute(listed).fetchall() == before else secrets.token_urlsafe(24)
    db.execute("""INSERT INTO trip_question_state(id,source,version) VALUES(1,?,?)
        ON CONFLICT(id) DO UPDATE SET source=excluded.source,version=excluded.version""",
               (stamp, version))
    db.commit()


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
    # A background write right after the refresh may change the source again. Show this list anyway: every answer
    # is checked again under the write lock, and the next visit rebuilds the list.
    if not state:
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
        # Only the answers that were placed leave the list. "Add all" can leave a few open (home_rules.Stale).
        answered = result['placed'] if action == 'place' else body.get('choices', {})
        db.executemany('DELETE FROM trip_questions WHERE photo=?', [(i,) for i in answered])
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
    # The version names the list the admin saw. The album's source digest is not compared here: background passes
    # change it all the time on a busy album, which refused every answer. Each choice is checked again below.
    if not state or state[1] != body.get('version'):
        raise FileExistsError('the answer is for an older trip questions list')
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
            if db.execute("""UPDATE trip_question_state SET version=?,deferred=?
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
    # Other tools can edit events without the import lock. If anything a regroup reads changed, the answer is
    # recalculated once under the write lock (home_rules.change): a choice that no longer fits is refused there and
    # never becomes a different one, and only the chosen photos may move. Here the list itself must not have been
    # answered or rebuilt by someone else meanwhile.
    def still(locked):
        return locked.execute('SELECT version FROM trip_question_state').fetchone() == (state[1],)
    try:
        result = regroup(admin, db, 'place', {'choices': picks}, stamp, still=still)
    except home_rules.NotOpen:
        # The list is older than the album: show the current one instead of an error.
        raise FileExistsError('the chosen photo is no longer an open trip question') from None
    return {'changed': len(result['placed']), **{k: result[k] for k in ('skipped', 'problems', 'undo')}}


def short_home_offer(admin, db):
    """Cheap count for Overview's one-time offer. Never runs a full regroup."""
    if not getattr(admin.store, 'uploads', None):
        return 0
    if __package__:
        from . import home_refs
    else:
        import home_refs
    return home_refs.short_home_offer(db, admin.store.uploads, admin.hidden_ids())


def route(handler, admin, method, path, payload, robots, opened, stamp):
    """Handle /api/admin/homes and its actions, surfacing user-facing UndoBlocked messages as 409."""
    import contextlib
    if __package__:
        from . import home_refs
    else:
        import home_refs
    if method == 'POST' and path == '/api/admin/homes/dismiss-short':
        with opened(admin.store.db, timeout=10) as db:
            result = home_refs.dismiss_short_home_offer(db, admin, stamp)
        handler.reply(200, result, robots)
        return True
    if not ((method == 'GET' and path == '/api/admin/homes')
            or (method == 'POST' and path in ('/api/admin/homes/preview', '/api/admin/homes/apply',
                                              '/api/admin/homes/undo', '/api/admin/homes/place'))):
        return False
    # Keep background checkpoints out of the preview-to-write validation window.
    # Do not block read-only requests, image processing or an unrelated edit.
    guard = admin.import_review_lock if path.endswith(('/apply', '/place', '/undo')) else contextlib.nullcontext()
    try:
        with guard, opened(admin.store.db, timeout=10) as db:
            result = regroup(admin, db, 'get' if method == 'GET' else path.rsplit('/', 1)[1], payload, stamp)
    except home_refs.UndoBlocked as e:
        handler.reply(409, {'error': str(e)}, robots)
        return True
    handler.reply(200, result, robots)
    return True


def log(db, admin, stamp, action):
    db.execute('INSERT INTO admin_log(at,action,photo,event,kind,admin) VALUES(?,?,?,?,?,?)',
               (stamp, action, '', '', '', getattr(admin.actor, 'name', '') or ''))
