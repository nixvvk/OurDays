"""Put videos into events. A video goes where the album would put a photo of the same time and place: `auto_groups`
chooses the event and `_into_events` writes it, for both. Nothing is regrouped, so an event that a person changed keeps
its title, dates, kind and cover.

`finish` places what is ready. What an administrator allows later is placed by the worker of `videos.py`.
"""
from contextlib import closing
import json

try:
    from . import error_log, trip_rules as photos, video_again, video_own, video_twins
except ImportError:
    import error_log
    import trip_rules as photos
    import video_again
    import video_own
    import video_twins

LATE = """FROM video_files f JOIN upload_batches b ON b.id=f.batch WHERE f.status='ready' AND b.published=1
    AND json_extract(b.payload,'$.discarded') IS NULL AND json_type(f.details,'$.asked') IS NOT NULL"""


def remember(db, batch, asked):
    """Keep who is in each video, also for one that waits for a decision."""
    for row in db.execute("SELECT id,client,details FROM video_files WHERE batch=? AND status IN ('ready','similar','document')", (batch,)).fetchall():
        details = json.loads(row['details'])
        if row['client'] in asked and 'asked' not in details:
            details['asked'] = {key: asked[row['client']][key] for key in ('members', 'pet', 'recognize')}
            db.execute('UPDATE video_files SET details=? WHERE id=?', (json.dumps(details), row['id']))


def settle(db, batch, copies, uploads):
    """Take out what does not go into an event now. `copies` is what `video_twins.earlier` found.
    Returns the ids whose files are of no use any more."""
    gone, back = [], video_own.withdrawn(db, batch, uploads.family_rules.members, uploads)
    for row in db.execute("SELECT * FROM video_files WHERE batch=? AND status='ready' ORDER BY rowid", (batch,)).fetchall():
        details = json.loads(row['details'])
        if 'asked' not in details or video_again.stopped(db, uploads, row):
            continue
        # Two copies that were held at the same time can both be allowed.
        twin = db.execute("""SELECT id FROM video_files WHERE sha256=? AND size=? AND id!=? AND (status='published' OR
            status='ready' AND batch=? AND rowid<(SELECT rowid FROM video_files WHERE id=?) AND json_type(details,'$.asked') IS NOT NULL)
            ORDER BY rowid LIMIT 1""", (row['sha256'], row['size'], row['id'], batch, row['id'])).fetchone()
        if db.execute('SELECT 1 FROM removed_photos WHERE sha=?', (row['sha256'],)).fetchone():
            status = 'removed'
        elif twin:
            status = 'duplicate'
            details['duplicateOf'] = twin['id']
        elif 'held' in details:
            continue                                # an administrator allowed it: one decision is enough
        else:
            if details['asked']['recognize'] or row['id'] in back:
                details['awaitPeople'] = True       # nobody has said who is in it
            if copies.get(row['id'], ('', '', False))[2]:
                details['likeHidden'] = True        # somebody hid this video, so its copy does not appear by itself
            if not details.keys() & {'awaitPeople', 'likeHidden'}:
                continue
            if 'ownStep' in details:                # the album wanted to add it by itself, but now a person has to look at it
                video_own.restore(details)
                db.execute('DELETE FROM video_system WHERE video=?', (row['id'],))
            details.pop('secondLook', None)
            status = 'similar'                      # it waits for an administrator, out of sight
        if status != 'similar':
            gone.append(row['id'])
        db.execute('UPDATE video_files SET status=?,details=? WHERE id=?', (status, json.dumps(details), row['id']))
    return gone


def item(row, spec, names, nowhere):
    """One video as an event lists it."""
    details, base = json.loads(row['details']), f"/api/upload-media/{row['id']}/"
    people = dict.fromkeys([*details['asked']['members'], *details.get('named', ())])       # the second by hand, on the card
    return {'src': base + 'full', 'preview': base + 'preview', 'thumb': base + 'thumb', 'media': 'video', 'play': base + 'play',
            **{key: details[key] for key in ('seconds', 'width', 'height', 'lat', 'lon') if key in details},
            'id': 'upload-' + row['id'], 'date': details['date'], 'people': [names[member] for member in people],
            'selections': [], 'country': spec['place'] or nowhere, 'place': spec['place'],
            **({'pet': True} if details['asked']['pet'] else {})}


def place(uploads, batch):
    """Put the ready videos of one batch into events. The caller holds `uploads.lock`. Each is placed once."""
    ready = "SELECT * FROM video_files WHERE batch=? AND status='ready' AND json_type(details,'$.asked') IS NOT NULL ORDER BY rowid"
    with closing(uploads.connect()) as db:
        copies = video_twins.earlier(uploads, db.execute(ready, (batch,)).fetchall())
    with closing(uploads.connect()) as db, db:
        db.execute('BEGIN IMMEDIATE')
        gone = settle(db, batch, copies, uploads)
    for ident in gone:
        uploads.videos.remove_files(ident)
    with closing(uploads.connect()) as db:
        rows = db.execute(ready, (batch,)).fetchall()
        spec = json.loads(db.execute('SELECT payload FROM upload_batches WHERE id=?', (batch,)).fetchone()[0])
    if not rows:
        return
    off, here = set(), {row['id'] for row in rows}
    for attempt in range(6):
        inferred, items = set(), [item(row, spec, uploads.family_rules.members, photos.NO_LOCATION) for row in rows]
        # A new trip has the tag of its batch in its id, so what is allowed later needs a tag of its own.
        groups = uploads.auto_groups([dict(video) for video in items], rows[0]['id'], off, inferred=inferred)
        behind = {ident: twin for ident, twin in copies.items() if ident in here and not twin[2] and (twin[1] or twin[0] in here)}
        groups = video_twins.together(groups, behind)
        try:
            with closing(uploads.connect()) as db, db:
                db.execute('BEGIN IMMEDIATE')
                current = db.execute(ready, (batch,)).fetchall()
                if [(r['id'], r['details']) for r in current] != [(r['id'], r['details']) for r in rows]:
                    raise ValueError('The videos of this import have changed. Finish it again.')
                if any(video_again.stopped(db, uploads, row) for row in rows):
                    return
                if video_own.withdrawn(db, batch, uploads.family_rules.members, uploads):
                    return                          # changed a moment ago: the next round lets them wait
                before = {event['id']: event for event in uploads.events(db)}
                told = uploads._into_events(db, spec, items, groups, before, inferred=inferred,
                                             on_trip={'upload-' + ident for ident in behind})     # the video it repeats is there
                video_twins.stack(db, behind, {event['id']: event for event in uploads.events(db)} if behind else {})
                db.executemany("UPDATE video_files SET status='published' WHERE id=?", [(row['id'],) for row in rows])
                db.execute("""UPDATE video_files SET details=json_remove(details,'$.secondLook')
                              WHERE batch=? AND status='published' AND json_type(details,'$.secondLook')='object'""", (batch,))
                spec['import']['newEvents'] = sorted(set(spec['import'].get('newEvents', [])) | {event['id'] for event in told} - set(before))
                db.execute('UPDATE upload_batches SET payload=? WHERE id=?', (json.dumps(spec), batch))
            return
        except photos.TripDoubt as doubt:
            if attempt == 5:
                raise
            off |= {'upload-' + ident for ident in doubt.photos}


def place_next(uploads):
    """Place what an administrator allowed after its import was finished. Returns whether something was placed. An
    import that fails is reported and tried again later: it holds up neither the others nor the next copies."""
    if not uploads.index_ready:
        return False
    with closing(uploads.connect()) as db:
        batches = [row[0] for row in db.execute(f'SELECT DISTINCT f.batch {LATE}')]
    placed = False
    for batch in batches:
        try:
            with uploads.lock:
                place(uploads, batch)
            placed = True
        except Exception as error:
            error_log.report(error)
    return placed


def imported(db, batch):
    """For "Hide everything from this import": the videos of one import that are in the album, as {photo id: SHA-256},
    and those of them that another finished import sent too."""
    own = {'upload-' + ident: sha for ident, sha in db.execute("SELECT id,sha256 FROM video_files WHERE batch=? AND status='published'", (batch,))}
    twins = db.execute("""SELECT f.sha256,json_extract(f.details,'$.duplicateOf') FROM video_files f JOIN upload_batches b ON b.id=f.batch
        WHERE f.batch<>? AND b.published=1 AND f.status IN ('published','duplicate') AND json_extract(b.payload,'$.discarded') IS NULL""", (batch,)).fetchall() if own else ()
    known = {sha for sha, _ in twins} | {'upload-' + of for _, of in twins if of}
    return own, {ident for ident, sha in own.items() if ident in known or sha in known}
