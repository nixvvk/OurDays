"""Private review of playback copies. Photo labels, permissions and samples never enter this reader."""
import base64
from contextlib import closing, nullcontext
import json
import re
import sqlite3
import tempfile
import time
from pathlib import Path

try:
    from . import own_adds, processing, video_checks as checks, video_matching as matching, video_names, video_own
except ImportError:
    import own_adds
    import processing
    import video_checks as checks
    import video_matching as matching
    import video_names
    import video_own


WAITING = """FROM video_files f JOIN upload_batches b ON b.id=f.batch
    WHERE f.status='similar' AND b.published=1 AND json_type(b.payload,'$.discarded') IS NULL
    AND json_type(f.details,'$.awaitPeople')='true' AND json_type(f.details,'$.asked.recognize')='true'
    AND json_type(f.details,'$.likeHidden') IS NULL
    AND json_extract(f.details,'$.made')=1 AND json_extract(f.details,'$.privacy')='clear'"""
PUBLISHED = """FROM video_files f WHERE f.status='published'
    AND (coalesce(json_array_length(f.details,'$.asked.members'),0)=0 OR f.id IN (SELECT video FROM video_read))"""
PAGE = 8
VIEWS = {'todo': 'state=0', 'named': 'state=1', 'aside': 'state=2'}     # of the faces; 'ready' lists videos


def visible(store, db):
    return {item['id'][7:]: item for event in store.events(db) if not event.get('deleted')
            for item in event['photos'] if item.get('media') == 'video'
            and item['id'] not in event.get('hiddenPhotos', ())}


def eligible(store, db, unread=False, *, background=False, deferred=()):
    missing = ' AND f.id NOT IN (SELECT video FROM video_read)' if unread else ''
    for key, in db.execute('SELECT f.id ' + WAITING + missing + ' ORDER BY f.rowid'):
        yield key, False
    published = [v for v, in db.execute('SELECT f.id ' + PUBLISHED + missing + ' ORDER BY f.rowid')]
    if published and any(v not in deferred for v in published):
        # Only the idle background probe may skip a rebuild. The page and the final
        # eligibility check always read the current timeline in their own transaction.
        if background:
            revisions = tuple((k, v) for k, v in db.execute("""SELECT key,value FROM settings
                WHERE key IN ('generation','revision.uploads','revision.grouping','revision.edits',
                              'revision.holds','revision.purged') ORDER BY key"""))
            revisions = (db.execute('SELECT revision FROM video_epoch').fetchone()[0], revisions)
            idle = store.videos.face_idle
            if idle and idle[0] == revisions and time.monotonic() < idle[1]:
                return
            store.videos.face_idle = None
        shown = visible(store, db)
        read = set() if unread else {v for v, in db.execute('SELECT video FROM video_read')}
        chosen = video_names.by_hand(db)
        found = False
        for key in published:
            # Names from the card do not say which face is whose, so the album still looks for the faces.
            if key in shown and (key in read or {*shown[key].get('people', ())} <= {store.family_rules.members.get(m) for m in chosen.get(key, ())}):
                found = True
                yield key, True
        if background and not found:
            store.videos.face_idle = revisions, time.monotonic() + 180


def review_scope(store, db):
    # Limit every review query, including the candidate pool, to this transaction's visible tracks.
    db.execute('CREATE TEMP TABLE review_video(video TEXT PRIMARY KEY,published INTEGER)')
    db.executemany('INSERT INTO review_video VALUES(?,?)', eligible(store, db))
    db.execute("""CREATE TEMP VIEW video_face AS SELECT * FROM main.video_face
                  WHERE video IN (SELECT video FROM review_video)""")



def create(db):
    for sql in (
        """CREATE TABLE IF NOT EXISTS video_face(id INTEGER PRIMARY KEY AUTOINCREMENT,video TEXT,track INTEGER,
           play INTEGER,vector BLOB,crop BLOB,member TEXT,UNIQUE(video,track))""",
        'CREATE TABLE IF NOT EXISTS video_read(video TEXT PRIMARY KEY)',
        'CREATE TABLE IF NOT EXISTS video_read_failure(video TEXT PRIMARY KEY, attempts INTEGER, retry REAL)',
    ):
        db.execute(sql)
    if 'question' not in {row[1] for row in db.execute('PRAGMA table_info(video_face)')}:
        db.execute('ALTER TABLE video_face ADD COLUMN question INTEGER')
    for name in ('seen', 'aside'):          # how long the face is in the picture (ms); 1 for a face outside the family
        if name not in {row[1] for row in db.execute('PRAGMA table_info(video_face)')}:
            db.execute(f'ALTER TABLE video_face ADD COLUMN {name} INTEGER NOT NULL DEFAULT 0')
    if 'faces' not in {row[1] for row in db.execute('PRAGMA table_info(video_read)')}:
        # How many faces the album found. It stays when a person is forgotten, so such a video is never one without faces.
        db.execute('ALTER TABLE video_read ADD COLUMN faces INTEGER NOT NULL DEFAULT 0')
        db.execute('UPDATE video_read SET faces=(SELECT count(*) FROM video_face WHERE video_face.video=video_read.video)')
    db.execute('CREATE INDEX IF NOT EXISTS video_face_member ON video_face(member)')
    db.execute('CREATE TABLE IF NOT EXISTS video_epoch(id INTEGER PRIMARY KEY, revision INTEGER)')
    db.execute('INSERT OR IGNORE INTO video_epoch VALUES(1,0)')
    checks.create(db)
    matching.create(db)
    video_own.create(db)
    db.execute('DROP TRIGGER IF EXISTS video_erase_DELETE')
    db.execute('DROP TRIGGER IF EXISTS video_erase_UPDATE')
    for event, condition in [('DELETE', ''), ('UPDATE OF status', "WHEN NEW.status NOT IN ('similar','ready','published')")]:
        db.execute(f"""CREATE TRIGGER IF NOT EXISTS video_erase_{event.split()[0]} AFTER {event} ON video_files
            {condition} BEGIN
            DELETE FROM video_check WHERE state='running' AND id IN (SELECT round FROM video_draw WHERE video=OLD.id);
            DELETE FROM video_draw WHERE video=OLD.id;
            DELETE FROM video_face WHERE video=OLD.id;
            DELETE FROM video_read WHERE video=OLD.id;
            DELETE FROM video_read_failure WHERE video=OLD.id;
            DELETE FROM video_used WHERE video=OLD.id;
            DELETE FROM video_system WHERE video=OLD.id;
            END""")


def clear(db, member=None):
    if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='video_face'").fetchone():
        db.execute('PRAGMA secure_delete=ON')
        video_own.cancel_pending(db, member=member)     # while the names still say which videos these are
        db.execute('UPDATE video_epoch SET revision=revision+1')
        if member is None:
            db.execute('DELETE FROM video_read')
        # An unlabelled track could be the forgotten person. Preserve other named examples.
        db.execute('DELETE FROM video_face WHERE ? IS NULL OR member IS NULL OR member=?', (member, member))
        db.execute('DELETE FROM video_check')
        matching.clear(db)
        db.execute('DELETE FROM video_used WHERE ? IS NULL OR member=?', (member, member))
        db.execute('DELETE FROM video_system WHERE ? IS NULL OR member=?', (member, member))


def save(db, video, rows):
    """Keep the faces of one video: (track, best moment, vector, crop, question, how long, and since when and how clear).

    A second reading only adds what the first one did not know. Where a person has already said something about a face, and
    the reader now sees other faces than then, the old ones stay and are never sure. Faces that were deleted because
    somebody was forgotten do not come back."""
    db.execute('DELETE FROM video_read_failure WHERE video=?', (video,))
    rows = [(*row, *(0, None, 0)[len(row) - 5:]) for row in rows]
    for _, ms, vector, crop, *_ in rows:
        checks.unit(vector)
        if not crop or len(crop) > 200000 or ms < 0:
            raise ValueError('Invalid request')
    again = db.execute('SELECT faces FROM video_read WHERE video=?', (video,)).fetchone()
    db.execute('INSERT OR REPLACE INTO video_read(video,faces,version) VALUES(?,?,?)', (video, len(rows), video_own.READING))
    if again:
        db.execute('UPDATE video_match SET revision=revision+1')
        old = {(track, play): bytes(vector) for track, play, vector in db.execute('SELECT track,play,vector FROM video_face WHERE video=?', (video,))}
        if old and old == {(row[0], row[1]): bytes(row[2]) for row in rows}:
            db.executemany('UPDATE video_face SET start=?,strong=? WHERE video=? AND track=?', ((row[6], row[7], video, row[0]) for row in rows))
            return
        if again[0] and not old or db.execute("""SELECT 1 FROM video_face WHERE video=?1 AND (member IS NOT NULL OR aside)
                UNION SELECT 1 FROM video_draw WHERE video=?1""", (video,)).fetchone():
            db.execute('UPDATE video_read SET faces=? WHERE video=?', (*again, video))
            return
        db.execute('DELETE FROM video_face WHERE video=?', (video,))
    db.executemany('INSERT INTO video_face(video,track,play,vector,crop,question,seen,start,strong) VALUES(?,?,?,?,?,?,?,?,?)',
                   ((video, *row) for row in rows))


def again(db, deferred):
    """A waiting video whose faces were read before the album kept how clear they are. One at a time, after everything else, and
    never while an import is being checked. The version in `video_read` is the mark where to go on after a restart."""
    if db.execute("SELECT 1 FROM video_files WHERE status IN ('received','queued','processing') LIMIT 1").fetchone():
        return None
    rows = db.execute('SELECT f.id ' + WAITING + """ AND f.id IN (SELECT video FROM video_read WHERE version<?
        AND (faces=0 OR video IN (SELECT video FROM video_face))) ORDER BY f.rowid""", (video_own.READING,))
    return next((video for video, in rows if video not in deferred), None)


def family(admin, db):
    """{id: True} for the people that a face in a video can be."""
    return {m['id']: True for m in admin.store.site_settings(db)['members']
            if m.get('kind') != 'pet' and m.get('album', True) and m['id'] in admin.store.uploads.family_rules.members}


def read_next(store, reader, admin=None):
    """One step in the background: read a video, or find out who the faces could be. False when there is nothing to do."""
    # The photo processing loop calls this only after running out of eligible work.
    if (not reader or not store.available or not store.index_ready or store.stop.is_set()
            or getattr(getattr(store, 'edits_store', None), 'recognition_block', None)
            or not store.videos.screened() or store.videos.photos_wait()):
        return False
    if admin and video_own.step(store, admin):
        return True
    if not store.model_slot.acquire(blocking=False):
        return False
    try:
        with closing(store.connect()) as db:
            epoch = db.execute('SELECT revision FROM video_epoch').fetchone()[0]
            deferred = {v for v, in db.execute('SELECT video FROM video_read_failure WHERE attempts>=3 OR retry>?',
                                                (time.time(),))}
            pending = eligible(store, db, unread=True, background=True, deferred=deferred)
            video = next((v for v, _ in pending if v not in deferred), None)
            old = None if video else again(db, deferred)
            match = admin and matching.due(store, db, bool(video or old))
        if match:
            try:
                matching.refresh(store, reader, admin, review_scope, family)
            except (InterruptedError, FileExistsError):
                return False
            return True
        video = video or old
        if not video:
            return False
        try:
            processing.release_screening(store)
            scan(store, reader, video, epoch)
        except (InterruptedError, FileExistsError):
            return False
        except (RuntimeError, ValueError, OSError):
            with closing(store.connect()) as db, db:
                db.execute('BEGIN IMMEDIATE')
                if epoch == db.execute('SELECT revision FROM video_epoch').fetchone()[0]:
                    db.execute("""INSERT INTO video_read_failure(video,attempts,retry)
                        SELECT id,1,? FROM video_files WHERE id=? AND status IN ('published','similar')
                        ON CONFLICT(video) DO UPDATE SET attempts=attempts+1,retry=excluded.retry""",
                               (time.time() + 300, video))
            raise
        return True
    finally:
        store.model_slot.release()


def scan(store, reader, video, epoch):
    with closing(store.connect()) as db:
        row = db.execute("SELECT json_extract(details,'$.seconds') FROM video_files WHERE id=?", (video,)).fetchone()
        if not row:
            raise FileExistsError
    path = store.videos.target(video, 'play')
    with tempfile.TemporaryDirectory(dir=reader.path.parent, prefix='.face-') as name:
        target = Path(name) / 'new'
        reader.child('video_tracks', '--copy', path, '--models', reader.models, '--output', target,
                     seconds=row[0] or 0, stopped=lambda: store.stop.is_set() or store.videos.photos_wait())
        if store.stop.is_set():
            raise InterruptedError
        with closing(sqlite3.connect(target)) as source, closing(store.connect()) as db, db:
            db.execute('BEGIN IMMEDIATE')
            if epoch != db.execute('SELECT revision FROM video_epoch').fetchone()[0]:
                raise FileExistsError
            if not (any(v == video for v, _ in eligible(store, db, unread=True)) or db.execute(
                    'SELECT 1 ' + WAITING + ' AND f.id=? AND f.id IN (SELECT video FROM video_read WHERE version<?)', (video, video_own.READING)).fetchone()):
                raise FileExistsError
            save(db, video, source.execute("""SELECT track,play_ms,vector,crop,question,end_ms-start_ms+500,start_ms,strong
                FROM video_tracks WHERE video=?""", (video,)))


def names_for(db, video):
    names = {name or checks.automatic(db, key) for key, name in db.execute('SELECT id,member FROM video_face WHERE video=?', (video,))}
    names.discard(None)
    return sorted(names)


def origins(db, by_hand=False):
    """{(photo id, member): was it an administrator} for the names that come from faces in videos. With `by_hand` also those
    from a card in "Videos to check"."""
    if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='video_face'").fetchone():
        return {}
    names = {('upload-' + video, member): False for video, member in db.execute("""SELECT f.video,min(c.member)
        FROM video_check c JOIN video_draw d ON d.round=c.id JOIN video_face f ON f.id=d.face
        WHERE c.state='passed' AND c.enabled=1 AND f.member IS NULL AND NOT f.aside GROUP BY f.id HAVING count(DISTINCT c.member)=1""")}
    names.update({('upload-' + video, member): False for video, member in video_own.named(db).values()})
    names.update({('upload-' + video, member): True for video, member in db.execute('SELECT video,member FROM video_face WHERE member IS NOT NULL')})
    if by_hand:
        names.update({('upload-' + video, member): True for video, members in video_names.by_hand(db).items() for member in members})
    return names


def dated(db, video):
    return bool(db.execute("SELECT 1 FROM video_files WHERE id=? AND coalesce(json_extract(details,'$.date'),'')!=''", (video,)).fetchone())


def needs_two(db, video):
    return bool(db.execute('SELECT 1 ' + WAITING +
                           " AND f.id=? AND json_extract(b.payload,'$.import.minimumMembers')=2", (video,)).fetchone())


def confirmed(db, video):
    return sorted({name for name, in db.execute('SELECT member FROM video_face WHERE video=?', (video,)) if name})


def place(db, video, members, approved):
    if not isinstance(video, str):
        raise ValueError('Invalid request')
    row = db.execute('SELECT f.details,b.payload ' + WAITING + ' AND f.id=?', (video,)).fetchone()
    if not row:
        raise FileExistsError
    minimum = json.loads(row[1]).get('import', {}).get('minimumMembers', 1)
    kept = confirmed(db, video)
    names = kept if minimum == 2 else names_for(db, video)
    if names != approved:
        raise FileExistsError
    if not set(names).issubset(members) or len(names) < max(1, minimum):
        raise ValueError('Invalid request')
    details = json.loads(row[0])
    if not details.get('date'):
        raise ValueError('Enter the day when this video was made')
    details.pop('awaitPeople')
    # A name from a passed check is laid over the event when it is read, so it can be turned off again.
    details['asked'].update(recognize=False, members=kept)
    db.execute("UPDATE video_files SET status='ready',details=? WHERE id=?", (json.dumps(details), video))


def teach(db, key, member, members, known, aside=False):
    """Give a face its name, take the name away, or put the face aside as one outside the family. Returns whether its
    video goes into the album now, and the people whose video names pause because of the answer. `known`: `FamilyRules.members` of the album."""
    if type(key) is not int:
        raise ValueError('Invalid request')
    row = db.execute("""SELECT video,published,member,coalesce(question,track) FROM video_face JOIN review_video USING(video)
                        WHERE id=?""", (key,)).fetchone()
    if not row:
        raise FileExistsError
    video, published, previous, group = row
    db.execute('UPDATE main.video_face SET member=?,aside=? WHERE video=? AND coalesce(question,track)=?',
               (member or None, int(aside), video, group))
    paused = checks.told(db, video, group, member) if member or aside else []
    if not member and not previous:
        return False, paused
    if not published:
        if needs_two(db, video):
            names = confirmed(db, video)
            if len(names) >= 2 and set(names).issubset(members) and dated(db, video):
                place(db, video, members, names)
                db.execute('DELETE FROM review_video WHERE video=?', (video,))
                return True, paused
        return False, paused
    # Change only the labels on the existing timeline entry, never regroup a published video.
    remaining = {name for name, in db.execute('SELECT member FROM video_face WHERE video=?', (video,))} | {*video_names.by_hand(db, video).get(video, ())}
    for ident, raw in db.execute('SELECT id,payload FROM upload_timeline'):
        event = json.loads(raw)
        for item in event['photos']:
            if item['id'] != 'upload-' + video:
                continue
            names = list(item.get('people', []))
            if previous and previous not in remaining and known.get(previous) in names:
                names.remove(known[previous])
            if member and known[member] not in names:
                names.append(known[member])
            item['people'] = names
            db.execute('UPDATE upload_timeline SET payload=? WHERE id=?', (json.dumps(event), ident))
            if previous and previous not in confirmed(db, video):
                # "Add to album" wrote the names of the faces beside those of the import. This one is no longer sure.
                details = json.loads(db.execute('SELECT details FROM video_files WHERE id=?', (video,)).fetchone()[0])
                said = details.get('asked', {}).get('members', [])
                if previous in said:
                    details['asked']['members'] = [name for name in said if name != previous]
                    db.execute('UPDATE video_files SET details=? WHERE id=?', (json.dumps(details), video))
            return False, paused
    raise FileExistsError


def face_info(row):
    key, video, play, crop, member = row
    return dict(id=key, video=video, at=play / 1000, crop=base64.b64encode(crop).decode('ascii'), member=member)


def sort_faces(db):
    """One row for each question. `state` is 0 for a face that still needs an answer, 1 with a name and 2 put aside.

    The faces that are seen longest come first. The second face of a video counts with half of its time, the third with
    a third, and so on, so that one crowded video does not fill the first pages. Names do not change the order."""
    db.execute('CREATE TEMP TABLE own_name(face INTEGER PRIMARY KEY,member TEXT)')
    db.executemany('INSERT INTO own_name VALUES(?,?)', ((face, member) for face, (_, member) in video_own.named(db).items()))
    db.execute("""CREATE TEMP TABLE review_face AS
        WITH face AS (SELECT min(id) AS id,video,coalesce(question,track) AS part,sum(seen) AS seen,max(member) AS member,max(aside) AS aside
                      FROM video_face GROUP BY 2,3),
             auto AS (SELECT f.video,coalesce(question,track) AS part,min(c.member) AS name FROM video_face f JOIN video_draw d ON d.face=f.id
                      JOIN video_check c ON c.id=d.round AND c.state='passed' AND c.enabled=1
                      GROUP BY 1,2 HAVING count(DISTINCT c.member)=1),
             own AS (SELECT f.video,coalesce(question,track) AS part,min(o.member) AS name FROM video_face f JOIN own_name o ON o.face=f.id GROUP BY 1,2)
        SELECT face.id,face.video,CASE WHEN face.aside THEN 2 WHEN face.member IS NOT NULL OR auto.part IS NOT NULL OR own.part IS NOT NULL THEN 1 ELSE 0 END AS state,
               CASE WHEN face.member IS NULL THEN coalesce(auto.name,own.name) END AS automatic,
               1.0*face.seen/row_number() OVER (PARTITION BY face.video ORDER BY face.seen DESC,face.id) AS weight
        FROM face LEFT JOIN auto ON auto.video=face.video AND auto.part=face.part LEFT JOIN own ON own.video=face.video AND own.part=face.part""")


def unnamed(store):
    """For the Overview: how many faces in videos wait for a name, as the list "Waiting to be named" counts them."""
    with store.lock, closing(store.connect()) as db, db:
        if not db.execute('SELECT 1 FROM main.video_face WHERE member IS NULL AND NOT aside').fetchone():
            return 0
        review_scope(store, db)
        sort_faces(db)
        return db.execute('SELECT count(*) FROM review_face WHERE ' + VIEWS['todo']).fetchone()[0]


def ready(db):
    """Videos with names that an administrator can add, and how many of their faces still have none.

    One without a day is not among them: "Videos to check" asks for the day and adds it with its names."""
    return [(video, left) for video, left in db.execute("""SELECT video,sum(state=0) FROM review_face JOIN review_video USING(video)
        WHERE NOT published GROUP BY video HAVING sum(state=1) ORDER BY min(id)""").fetchall() if not needs_two(db, video) and dated(db, video)]


def summary(db, members, offset, reader, selected, results, view='todo', only=None):
    waiting, unread = db.execute('SELECT count(*),sum(video NOT IN (SELECT video FROM video_read)) FROM review_video').fetchone()
    failed = [v for v, in db.execute('''SELECT video FROM video_read_failure JOIN review_video USING(video)
                                       WHERE attempts>=3 ORDER BY video''')]
    result = dict(members=list(members), waiting=waiting, unread=(unread or 0) - len(failed), failed=failed, reader=bool(reader),
                  faces=[], checks=[], offset=offset)
    fields = 'SELECT id,video,play,crop,member FROM video_face '
    if selected:
        key = checks.question(db, selected)
        if key:
            row = db.execute(fields + 'WHERE id=?', (key,)).fetchone()
            if row:
                result['question'] = face_info(row)
    result['checks'] = [checks.state(db, member) for member in members] if results else []
    if results:
        result['total'] = 0
        return result
    sort_faces(db)
    if only:
        db.execute('DELETE FROM review_face WHERE video!=?', (only,))
    videos = ready(db)
    result['counts'] = {name: db.execute('SELECT count(*) FROM review_face WHERE ' + state).fetchone()[0] for name, state in VIEWS.items()}
    result['counts']['ready'] = len(videos)
    result['view'], result['total'] = view, result['counts'][view]
    result['offset'] = offset = min(offset, max(0, result['total'] - 1) // PAGE * PAGE)
    if view == 'ready':
        result['videos'] = [dict(id=video, names=names_for(db, video), left=left, preview=f'/api/admin/held-media/{video}/preview')
                            for video, left in videos[offset:offset + PAGE]]
        return result
    for key, name in db.execute(f'SELECT id,automatic FROM review_face WHERE {VIEWS[view]} ORDER BY weight DESC,id LIMIT ? OFFSET ?', (PAGE, offset)).fetchall():
        info = face_info(db.execute(fields + 'WHERE id=?', (key,)).fetchone())
        info['published'] = bool(db.execute('SELECT published FROM review_video WHERE video=?', (info['video'],)).fetchone()[0])
        info['needsTwo'] = not info['published'] and needs_two(db, info['video'])
        info['automatic'] = name
        info['suggested'] = matching.suggested(db, key, members) if view == 'todo' else None
        result['faces'].append(info)
    return result


def told(admin, db, key, right, own, names):
    """After an answer about the face `key`: did it say that the album gave a wrong name by itself? Then this name goes, and
    the album gives this person no more names by itself. When the face is nobody of the family, the video goes back to
    "Videos to check" too, as a photo does after "This isn't Ben". Returns (what the page tells, hashes)."""
    group = [face for face, in db.execute("""SELECT t.id FROM main.video_face f JOIN main.video_face t ON t.video=f.video
        AND coalesce(t.question,t.track)=coalesce(f.question,f.track) WHERE f.id=?""", (key,))]
    wrong = video_own.corrected(db, names, dict.fromkeys(group, right))
    if not wrong:
        return {}, []
    added, stay = own
    back = wrong.keys() & added - stay if right is None else set()
    hashes = own_adds.take_back(admin.store.uploads, db, back) if back else []
    return dict(ownPaused=sorted(set(wrong.values())), sentBack=len(back)), hashes


def request(admin, payload):
    store = admin.store.uploads
    if not store:
        raise LookupError('Not found')
    reader = getattr(store.processing_handlers.get('faces'), 'reader', None)
    action = payload.get('action', 'list')
    member, key = payload.get('member', ''), payload.get('face')
    offset = payload.get('offset', 0)
    view, only = payload.get('view', 'todo'), payload.get('only')
    if only is not None and not (isinstance(only, str) and re.fullmatch('[a-f0-9]{32}', only)):
        raise ValueError('Invalid request')
    if type(offset) is not int or not 0 <= offset <= 10000000 or not isinstance(member, str) or view not in (*VIEWS, 'ready'):
        raise ValueError('Invalid request')
    answers = action in ('teach', 'aside', 'answer')
    with admin.import_review_lock if answers else nullcontext(), admin.people.lock, store.lock, closing(store.connect()) as db, db:
        db.execute('BEGIN' if action == 'list' else 'BEGIN IMMEDIATE')
        if getattr(admin.store, 'recognition_block', None):
            raise FileExistsError
        members = family(admin, db)
        if member and member not in members:
            raise ValueError('Invalid member')
        review_scope(store, db)
        placing, paused, moved, hashes = action == 'place', [], {}, []
        if answers and type(key) is int:            # before the answer: what the album said by itself, and what somebody has worked on
            names = video_own.named(db)
            film = 'upload-' + names[key][0] if key in names else ''
            own = own_adds.candidates(db, {film}, {'upload-' + video for video in visible(store, db)}) if film else (set(), set())
        if action in ('teach', 'aside'):
            placing, paused = teach(db, key, member if action == 'teach' else '', members, store.family_rules.members, aside=action == 'aside')
        elif action == 'place':
            place(db, payload.get('video'), members, payload.get('names'))
            db.execute('DELETE FROM review_video WHERE video=?', (payload['video'],))
        elif action == 'start' and member:
            checks.start(db, member)
        elif action == 'answer' and member:
            if not db.execute('SELECT 1 FROM video_face WHERE id=?', (key,)).fetchone():
                raise FileExistsError
            checks.answer(db, member, key, payload.get('answer'))
        elif action == 'toggle' and member:
            checks.toggle(db, member, payload.get('on'))
        elif action != 'list':
            raise ValueError('Invalid request')
        if action == 'aside' or action == 'teach' and member or action == 'answer' and payload.get('answer') == 'no':
            moved, hashes = told(admin, db, key, member if action == 'teach' else None, own, names)
            if moved.get('sentBack'):
                db.execute('DELETE FROM review_video WHERE video=?', (film[7:],))
        result = summary(db, members, offset, reader, member, payload.get('results') is True, view, only)
        result.update(paused=paused, **moved)
    if moved:
        own_adds.refresh(admin, hashes)
    if placing:
        store.videos.wake.set()
    return result
