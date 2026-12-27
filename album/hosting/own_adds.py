"""Photos the album added by itself, because it was sure of somebody in the family on them, and the way back to Sort imports.

Each such photo carries its own step in `ownStep` of the upload. "Not Ben" on it, or an administrator, sends it back: it
leaves its event, loses the names the album gave it and waits again. `sentBack` then keeps the album from adding it a
second time. A photo that a person has worked on since stays where it is."""
from contextlib import closing
import json
import re

PAGE = 50
ANNOUNCED = 'people.announced'    # settings: members that an administrator has read about in `news`. Absent: nobody has yet


def moment(db):
    """When the album added something, and the last thing an administrator had done before."""
    try:
        from .shared_edits import now
    except ImportError:
        from shared_edits import now
    return dict(at=now(), log=db.execute('SELECT coalesce(max(id),0) FROM admin_log').fetchone()[0])


def mark(db, ident):
    """In the transaction that placed the photo."""
    db.execute("UPDATE upload_files SET payload=json_set(payload,'$.ownStep',json(?)) WHERE id=?", (json.dumps(moment(db)), ident))


def films():
    """The same for videos. It needs this module, so it is imported late."""
    try:
        from . import video_own
    except ImportError:
        import video_own
    return video_own


def sent_back(db):
    """Photos that only a person may add."""
    return {'upload-'+i for i, in db.execute("SELECT id FROM upload_files WHERE json_type(payload,'$.sentBack')='true'")}


def waits(db, photo):
    return bool(has_uploads(db) and db.execute("""SELECT 1 FROM upload_files WHERE 'upload-'||id=? AND status!='published'
                AND json_type(payload,'$.sentBack')='true'""", (photo,)).fetchone())


def has_uploads(db):
    return db.execute("SELECT 1 FROM sqlite_master WHERE name='upload_files'").fetchone()


def steps(db, member=''):
    """{photo: step} for photos and videos in the album, newest first. With `member`: only those that have a name of the
    album for them."""
    if not has_uploads(db) or not started(db):
        return {}
    found = {**photo_steps(db, member), **films().steps(db, member)}
    return dict(sorted(sorted(found.items()), key=lambda item: item[1]['at'], reverse=True))


def photo_steps(db, member):
    if member:
        if not db.execute('SELECT 1 FROM person_system WHERE member=? LIMIT 1', (member,)).fetchone():
            return {}
    elif (not db.execute('SELECT 1 FROM person_system LIMIT 1').fetchone()
          and not db.execute("SELECT 1 FROM person_choice WHERE action='confirm' LIMIT 1").fetchone()):
        return {}
    rows = db.execute("""SELECT 'upload-'||id,json_extract(payload,'$.ownStep') FROM upload_files
        WHERE status='published' AND json_type(payload,'$.ownStep')='object'
        AND (?='' OR EXISTS(SELECT 1 FROM person_system WHERE photo='upload-'||upload_files.id AND member=?))
        """, (member, member))
    return {p: json.loads(raw) for p, raw in rows}


def worked_on(db, found):
    """The photos of {photo: step} that a person has edited, dated, stacked or confirmed since the album added them."""
    if not found:
        return set()
    keys = json.dumps(list(found))
    touched = {p for p, last in db.execute("""SELECT photo,max(id) FROM admin_log
        WHERE photo IN (SELECT value FROM json_each(?)) GROUP BY photo""", (keys,)) if last > found[p]['log']}
    touched |= {p for p, at in db.execute("""SELECT photo,max(at) FROM person_choice
        WHERE photo IN (SELECT value FROM json_each(?)) GROUP BY photo""", (keys,)) if at > found[p]['at']}
    touched |= {p for p, in db.execute("SELECT photo FROM photo_dates WHERE photo IN (SELECT value FROM json_each(?))", (keys,))}
    touched |= films().touched(db, found)
    return touched | {p for photos in written(db, found) if len(photos) == 1 for p in photos}


def written(db, found):
    """The photos of each event that has only photos of `found` and to which a person gave a name, a place or notes. An
    event ends with its last photo, and these words would end with it."""
    alone = []
    if not found:           # also an album without uploads, which has no such table
        return alone
    for raw, edit in db.execute("""SELECT t.payload,e.payload FROM upload_timeline t LEFT JOIN edits e ON e.id=t.id
            WHERE e.id IS NOT NULL OR json_extract(t.payload,'$.titleSource')='person' OR json_extract(t.payload,'$.notes')!=''"""):
        if not any(photo in raw for photo in found):
            continue
        event, edit = json.loads(raw), json.loads(edit or '{}')
        photos = {p['id'] for p in event['photos']}
        if photos <= set(found) and (event.get('titleSource') == 'person' or event.get('notes') or edit.get('placeAt')
                                     or any(edit.get(key) for key in ('title', 'place', 'notes'))):
            alone.append(photos)
    return alone


def candidates(db, photos, visible):
    """(photos the album added, those of them that have to stay). Ask before a decision about them is saved."""
    found = {p: s for p, s in steps(db).items() if p in photos}
    stay = worked_on(db, found) | (found.keys() - visible)
    # All of them may leave in one step, so the last photos of an event stay together.
    for photos in written(db, {p: s for p, s in found.items() if p not in stay}):
        stay |= photos
    return found.keys(), stay


def take_back(uploads, db, photos):
    """Inside the caller's transaction, under the upload lock. Afterwards the caller gives the result to uploads.rehash."""
    hashes = []
    for photo in sorted(photos):
        ident = photo[7:]
        if not films().send_back(db, photo):
            db.execute("""UPDATE upload_files SET payload=json_set(json_remove(payload,'$.ownStep'),'$.sentBack',json('true'),
                          '$.held',json(?)) WHERE id=?""", (json.dumps(dict(batch='own-'+ident, **{'as': 'similar'})), ident))
        hashes += uploads.held_return_in(db, 'own-'+ident)[1]
        db.execute('DELETE FROM person_system WHERE photo=?', (photo,))
    return hashes


def after_removal(uploads, db, member, own, stay, visible):
    """The answer to "Not Ben" on photos: how many went back, how many had to stay, and how many others came in with that name."""
    back = own - stay
    hashes = take_back(uploads, db, back) if back else []
    return dict(sentBack=len(back), stayed=len(stay), others=len(steps(db, member).keys() & visible - stay)), hashes


def announced(db):
    row = db.execute('SELECT value FROM settings WHERE key=?', (ANNOUNCED,)).fetchone()
    return set(json.loads(row[0])) if row else set()


def started(db):
    """An administrator has read the first announcement. That is asked once for the whole album, not for each person."""
    return bool(db.execute('SELECT 1 FROM settings WHERE key=?', (ANNOUNCED,)).fetchone())


def news(db, order):
    """People whom the album names by itself after its own test, and nobody was told yet. Said once for each person."""
    try:
        from . import library_names
    except ImportError:
        import library_names
    # The first time, photos wait for the answer. Later people are only announced.
    new = library_names.allowed(db) - announced(db)
    return [m for m in order if m in new]


def seen(admin, members):
    order = [m['id'] for m in admin.store.site_settings()['members']]
    if not isinstance(members, list) or not members or not all(m in order for m in members):
        raise ValueError('Invalid request')
    try:
        from .shared_edits import now
    except ImportError:
        from shared_edits import now
    with admin.import_review_lock, closing(admin.store.connect()) as db, db:
        db.execute('BEGIN IMMEDIATE')
        db.execute('INSERT OR REPLACE INTO settings(key,value,updated_at) VALUES(?,?,?)',
                   (ANNOUNCED, json.dumps(sorted(announced(db) | set(members))), now()))
        # It also makes the worker look at the waiting photos again, without waiting for another change.
        db.execute('INSERT INTO admin_log(at,action,photo,event,kind,admin) VALUES(?,?,?,?,?,?)',
                   (now(), 'person-automatic', '', '', 'seen', getattr(admin.actor, 'name', '') or ''))
    return dict(ok=True)


def refresh(admin, hashes):
    """After the commit."""
    admin.store.uploads.rehash(hashes)
    admin.held_cache = admin.cache_key = admin.people.queue_key = None


def listed(admin, member, offset):
    settings = admin.store.site_settings()
    if member and member not in {m['id'] for m in settings['members']}:
        raise LookupError('Family member not found')
    try:
        from . import recognition_results, video_people
    except ImportError:
        import recognition_results
        import video_people
    order = [m['id'] for m in settings['members']]
    with closing(admin.store.connect()) as db:
        new, begun = news(db, order) if not member and not offset else [], started(db)
        found = steps(db, member)
        visible = recognition_results.shown(admin, db) if found else {}
        keys = [p for p in found if p in visible]
        page = keys[offset:offset+PAGE]
        stay = worked_on(db, {p: found[p] for p in page}) if page else ()
        names = {}
        for photo, who in db.execute("""SELECT photo,member FROM person_system UNION
                SELECT photo,member FROM person_choice WHERE action='confirm'""") if page else ():
            names.setdefault(photo, set()).add(who)
        for photo, who in video_people.origins(db, True) if page else ():
            names.setdefault(photo, set()).add(who)
    photos = []
    for key in page:
        event, photo = visible[key]
        photos.append(dict(photo=key, added=found[key]['at'], date=photo.get('date', ''), event=event['id'],
                           eventTitle=admin.store.all().get(event['id'], {}).get('title') or event.get('title', ''),
                           names=[m for m in order if m in names.get(key, ())], canReturn=key not in stay,
                           thumb=f'/api/admin/media/{key}/thumb', full=f'/api/admin/media/{key}/full',
                           **(dict(media='video', seconds=photo.get('seconds', 0), play=f'/api/admin/upload-media/{key[7:]}/play')
                              if photo.get('media') == 'video' else {})))
    return dict(total=len(keys), offset=offset, limit=PAGE, member=member, photos=photos, news=new, started=begun)


def request(admin, action, member, payload, offset):
    uploads = getattr(admin.store, 'uploads', None)
    if not uploads:
        raise ValueError('Uploaded photos are unavailable')
    if action == 'added':
        if payload is not None:
            raise ValueError('Invalid request')
        try:
            from . import doubtful_names
        except ImportError:
            import doubtful_names
        return dict(listed(admin, member, offset), doubts=doubtful_names.count(admin))
    if action == 'seen':
        return seen(admin, payload.get('members') if payload else None)
    photo = payload.get('photo') if payload else None
    if not isinstance(photo, str) or not re.fullmatch('upload-[a-f0-9]{32}', photo):
        raise ValueError('Invalid photo list')
    try:
        from . import recognition_results
    except ImportError:
        import recognition_results
    with admin.import_review_lock, admin.people.lock, uploads.lock, closing(admin.store.connect()) as db:
        visible = recognition_results.shown(admin, db).keys()
        with db:
            db.execute('BEGIN IMMEDIATE')
            own, stay = candidates(db, {photo}, visible)
            if not own:
                raise LookupError('This photo is no longer in this list. Refresh the page.')
            hashes = take_back(uploads, db, own - stay)
            if not stay:
                try:
                    from .shared_edits import now
                except ImportError:
                    from shared_edits import now
                db.execute('INSERT INTO admin_log(at,action,photo,event,kind,admin) VALUES(?,?,?,?,?,?)',
                           (now(), 'held-return', photo, '', '', getattr(admin.actor, 'name', '') or ''))
    refresh(admin, hashes)
    return dict(ok=True, sentBack=len(own - stay), stayed=len(stay))
