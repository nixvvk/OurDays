"""Private review of playback copies. Photo labels, permissions and samples never enter this reader."""
import base64
from contextlib import closing
import json
import random
import sqlite3
import struct
import tempfile
import time
from pathlib import Path

try:
    from . import face_audit, uploads as photos
except ImportError:
    import face_audit
    import uploads as photos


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
        found = False
        for key in published:
            if key in shown and (key in read or not shown[key].get('people')):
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
        """CREATE TABLE IF NOT EXISTS video_check(member TEXT PRIMARY KEY,state TEXT,total INTEGER,
           planned INTEGER,enabled INTEGER DEFAULT 0)""",
        """CREATE TABLE IF NOT EXISTS video_draw(member TEXT,face INTEGER,video TEXT,position INTEGER,
           answer TEXT,PRIMARY KEY(member,video))""",
        'CREATE TABLE IF NOT EXISTS video_used(member TEXT,video TEXT,PRIMARY KEY(member,video))',
    ):
        db.execute(sql)
    if 'question' not in {row[1] for row in db.execute('PRAGMA table_info(video_face)')}:
        db.execute('ALTER TABLE video_face ADD COLUMN question INTEGER')
    for name in ('seen', 'aside'):          # how long the face is in the picture (ms); 1 for a face outside the family
        if name not in {row[1] for row in db.execute('PRAGMA table_info(video_face)')}:
            db.execute(f'ALTER TABLE video_face ADD COLUMN {name} INTEGER NOT NULL DEFAULT 0')
    db.execute('CREATE INDEX IF NOT EXISTS video_draw_face ON video_draw(face)')
    db.execute('CREATE INDEX IF NOT EXISTS video_face_member ON video_face(member)')
    if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='settings'").fetchone():
        # Automatic names appear and go at once, like those of photos: the family's pages are built again.
        for table in ('video_check', 'video_draw'):
            for change in ('INSERT', 'UPDATE', 'DELETE'):
                db.execute(f"""CREATE TRIGGER IF NOT EXISTS rev_{table}_{change.lower()} AFTER {change} ON {table} BEGIN
                    INSERT INTO settings VALUES('revision.people','1','') ON CONFLICT(key) DO UPDATE SET value=value+1; END""")
    db.execute('CREATE TABLE IF NOT EXISTS video_epoch(id INTEGER PRIMARY KEY, revision INTEGER)')
    db.execute('INSERT OR IGNORE INTO video_epoch VALUES(1,0)')
    # A gallery change changes the rule being tested, including its nearest competing name.
    for event in ('INSERT', 'UPDATE OF member', 'DELETE'):
        side = 'OLD' if event == 'DELETE' else 'NEW'
        condition = 'OLD.member IS NOT NEW.member' if event.startswith('UPDATE') else side + '.member IS NOT NULL'
        db.execute(f"""CREATE TRIGGER IF NOT EXISTS video_gallery_{event.split()[0]} AFTER {event} ON video_face
            WHEN {condition} BEGIN DELETE FROM video_check; DELETE FROM video_draw; END""")
    db.execute('DROP TRIGGER IF EXISTS video_erase_DELETE')
    db.execute('DROP TRIGGER IF EXISTS video_erase_UPDATE')
    for event, condition in [('DELETE', ''), ('UPDATE OF status', "WHEN NEW.status NOT IN ('similar','ready','published')")]:
        db.execute(f"""CREATE TRIGGER IF NOT EXISTS video_erase_{event.split()[0]} AFTER {event} ON video_files
            {condition} BEGIN
            DELETE FROM video_check WHERE state='running' AND member IN (SELECT member FROM video_draw WHERE video=OLD.id);
            DELETE FROM video_draw WHERE video=OLD.id OR member NOT IN (SELECT member FROM video_check);
            DELETE FROM video_face WHERE video=OLD.id;
            DELETE FROM video_read WHERE video=OLD.id;
            DELETE FROM video_read_failure WHERE video=OLD.id;
            DELETE FROM video_used WHERE video=OLD.id;
            END""")


def clear(db, member=None):
    if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='video_face'").fetchone():
        db.execute('PRAGMA secure_delete=ON')
        db.execute('UPDATE video_epoch SET revision=revision+1')
        if member is None:
            db.execute('DELETE FROM video_read')
        # An unlabelled track could be the forgotten person. Preserve other named examples.
        db.execute('DELETE FROM video_face WHERE ? IS NULL OR member IS NULL OR member=?', (member, member))
        db.execute('DELETE FROM video_check')
        db.execute('DELETE FROM video_draw')
        db.execute('DELETE FROM video_used WHERE ? IS NULL OR member=?', (member, member))


def unit(data):
    values = struct.unpack('<128f', data)
    if not .99 < sum(x*x for x in values) < 1.01:
        raise ValueError('Invalid request')
    return values


def candidates(db, member):
    # Two independent supporting videos. Never match against another track of the same video.
    refs = [(v, name, unit(raw)) for v, name, raw in db.execute(
        'SELECT video,member,vector FROM video_face WHERE member IS NOT NULL')]
    if len({v for v, name, _ in refs if name == member}) < 2:
        return {}
    best = {}
    for key, video, raw in db.execute("""SELECT id,video,vector FROM video_face
            WHERE member IS NULL AND NOT aside AND video NOT IN (SELECT video FROM video_face WHERE member IS NOT NULL)
            AND video NOT IN (SELECT video FROM video_used WHERE member=?) ORDER BY id""", (member,)):
        vector = unit(raw)
        scores, rival = {}, 0
        for source, name, reference in refs:
            score = sum(a*b for a, b in zip(vector, reference))
            if name == member:
                scores[source] = max(score, scores.get(source, 0))
            else:
                rival = max(score, rival)
        score = sorted(scores.values())[-2]
        if score >= .6 and score >= rival + .1 and score > best.get(video, (0,))[0]:
            best[video] = score, key
    return {video: key for video, (_, key) in best.items()}


def start(db, member):
    if db.execute("SELECT 1 FROM video_check WHERE member=? AND state!='failed'", (member,)).fetchone():
        raise FileExistsError
    pool = candidates(db, member)
    size = face_audit.required(len(pool))
    if len(pool) < size:
        raise FileExistsError
    order = random.SystemRandom().sample(sorted(pool), len(pool))
    db.execute('DELETE FROM video_draw WHERE member=?', (member,))
    db.execute("INSERT OR REPLACE INTO video_check VALUES(?,'running',?,?,0)", (member, len(pool), size))
    db.executemany('INSERT INTO video_draw VALUES(?,?,?,?,NULL)',
                   ((member, pool[v], v, i) for i, v in enumerate(order)))
    db.executemany('INSERT INTO video_used VALUES(?,?)', ((member, v) for v in order[:size]))


def question(db, member):
    item = db.execute("""SELECT face FROM video_draw JOIN video_check USING(member)
        WHERE member=? AND state='running' AND position<planned AND answer IS NULL ORDER BY position LIMIT 1""",
                      (member,)).fetchone()
    return item[0] if item else None


def answer(db, member, face, choice):
    if type(face) is not int or question(db, member) != face or choice not in ('yes', 'no', 'unsure'):
        raise ValueError('Invalid request')
    db.execute('UPDATE video_draw SET answer=? WHERE member=? AND face=?', (choice, member, face))
    if not question(db, member):
        total, planned = db.execute('SELECT total,planned FROM video_check WHERE member=?', (member,)).fetchone()
        correct = db.execute("SELECT count(*) FROM video_draw WHERE member=? AND answer='yes'", (member,)).fetchone()[0]
        passed = correct == planned and planned >= 100 and face_audit.bound(total, planned, 0) <= face_audit.TARGET
        db.execute('UPDATE video_check SET state=? WHERE member=?', ('passed' if passed else 'failed', member))


def enabled(db, member):
    return bool(db.execute("SELECT 1 FROM video_check WHERE member=? AND state='passed' AND enabled=1", (member,)).fetchone())


def toggle(db, member, on):
    if type(on) is not bool or not db.execute("UPDATE video_check SET enabled=? WHERE member=? AND state='passed'",
                                             (on, member)).rowcount:
        raise FileExistsError


def save(db, video, rows):
    db.execute('DELETE FROM video_read_failure WHERE video=?', (video,))
    db.execute('INSERT INTO video_read VALUES(?)', (video,))
    for track, ms, vector, crop, question, *seen in rows:
        unit(vector)
        if not crop or len(crop) > 200000 or ms < 0:
            raise ValueError('Invalid request')
        db.execute('INSERT INTO video_face(video,track,play,vector,crop,question,seen) VALUES(?,?,?,?,?,?,?)',
                   (video, track, ms, vector, crop, question, *(seen or [0])))


def read_next(store, reader):
    # The photo processing loop calls this only after running out of eligible work.
    if (not reader or not store.available or not store.index_ready or store.stop.is_set()
            or getattr(getattr(store, 'edits_store', None), 'recognition_block', None)
            or not store.videos.screened() or store.videos.photos_wait()
            or not store.model_slot.acquire(blocking=False)):
        return False
    try:
        with closing(store.connect()) as db:
            epoch = db.execute('SELECT revision FROM video_epoch').fetchone()[0]
            deferred = {v for v, in db.execute('SELECT video FROM video_read_failure WHERE attempts>=3 OR retry>?',
                                                (time.time(),))}
            pending = eligible(store, db, unread=True, background=True, deferred=deferred)
            video = next((v for v, _ in pending if v not in deferred), None)
        if not video:
            return False
        try:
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
            if not any(v == video for v, _ in eligible(store, db, unread=True)):
                raise FileExistsError
            save(db, video, source.execute("""SELECT track,play_ms,vector,crop,question,end_ms-start_ms+500
                FROM video_tracks WHERE video=?""", (video,)))


def automatic(db, face):
    rows = db.execute("""SELECT member FROM video_draw JOIN video_check USING(member)
        WHERE face=? AND state='passed' AND enabled=1""", (face,)).fetchall()
    return rows[0][0] if len(rows) == 1 else None


def names_for(db, video):
    names = {name or automatic(db, key) for key, name in db.execute('SELECT id,member FROM video_face WHERE video=?', (video,))}
    names.discard(None)
    return sorted(names)


def origins(db):
    """{(photo id, member): was it an administrator} for the names that come from faces in videos."""
    if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='video_face'").fetchone():
        return {}
    names = {('upload-' + video, member): False for video, member in db.execute("""SELECT f.video,min(d.member)
        FROM video_check c JOIN video_draw d USING(member) JOIN video_face f ON f.id=d.face
        WHERE c.state='passed' AND c.enabled=1 AND f.member IS NULL AND NOT f.aside GROUP BY f.id HAVING count(*)=1""")}
    names.update({('upload-' + video, member): True for video, member in db.execute('SELECT video,member FROM video_face WHERE member IS NOT NULL')})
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


def void(db, video, group):
    """A face that is put aside leaves the checks. One that is running, or that counted this face, no longer holds."""
    faces = '(SELECT id FROM main.video_face WHERE video=? AND coalesce(question,track)=?)'
    db.execute(f"""DELETE FROM video_check WHERE state!='failed' AND member IN (SELECT d.member FROM video_draw d
        WHERE d.face IN {faces} AND (d.answer IS NOT NULL OR video_check.state='running'))""", (video, group))
    db.execute(f'DELETE FROM video_draw WHERE face IN {faces} OR member NOT IN (SELECT member FROM video_check)', (video, group))


def teach(db, key, member, members, aside=False):
    """Give a face its name, take the name away, or put the face aside as one outside the family."""
    if type(key) is not int:
        raise ValueError('Invalid request')
    row = db.execute("""SELECT video,published,member,coalesce(question,track) FROM video_face JOIN review_video USING(video)
                        WHERE id=?""", (key,)).fetchone()
    if not row:
        raise FileExistsError
    video, published, previous, group = row
    db.execute('UPDATE main.video_face SET member=?,aside=? WHERE video=? AND coalesce(question,track)=?',
               (member or None, int(aside), video, group))
    if aside:
        void(db, video, group)
    if not member and not previous:
        return False
    if not published:
        if needs_two(db, video):
            names = confirmed(db, video)
            if len(names) >= 2 and set(names).issubset(members) and dated(db, video):
                place(db, video, members, names)
                db.execute('DELETE FROM review_video WHERE video=?', (video,))
                return True
        return False
    # Change only the labels on the existing timeline entry, never regroup a published video.
    remaining = {name for name, in db.execute('SELECT member FROM video_face WHERE video=?', (video,))}
    for ident, raw in db.execute('SELECT id,payload FROM upload_timeline'):
        event = json.loads(raw)
        for item in event['photos']:
            if item['id'] != 'upload-' + video:
                continue
            names = list(item.get('people', []))
            if previous and previous not in remaining and photos.MEMBERS.get(previous) in names:
                names.remove(photos.MEMBERS[previous])
            if member and photos.MEMBERS[member] not in names:
                names.append(photos.MEMBERS[member])
            item['people'] = names
            db.execute('UPDATE upload_timeline SET payload=? WHERE id=?', (json.dumps(event), ident))
            return
    raise FileExistsError


def face_info(row):
    key, video, play, crop, member = row
    return dict(id=key, video=video, at=play / 1000, crop=base64.b64encode(crop).decode('ascii'), member=member)


def sort_faces(db):
    """One row for each question. `state` is 0 for a face that still needs an answer, 1 with a name and 2 put aside.

    The faces that are seen longest come first. The second face of a video counts with half of its time, the third with
    a third, and so on, so that one crowded video does not fill the first pages. Names do not change the order."""
    db.execute("""CREATE TEMP TABLE review_face AS
        WITH face AS (SELECT min(id) AS id,video,coalesce(question,track) AS part,sum(seen) AS seen,max(member) AS member,max(aside) AS aside
                      FROM video_face GROUP BY 2,3),
             auto AS (SELECT f.video,coalesce(question,track) AS part,min(d.member) AS name FROM video_face f JOIN video_draw d ON d.face=f.id
                      JOIN video_check c ON c.member=d.member AND c.state='passed' AND c.enabled=1
                      GROUP BY 1,2 HAVING count(DISTINCT d.member)=1)
        SELECT face.id,face.video,CASE WHEN face.aside THEN 2 WHEN face.member IS NOT NULL OR auto.part IS NOT NULL THEN 1 ELSE 0 END AS state,
               CASE WHEN face.member IS NULL THEN auto.name END AS automatic,
               1.0*face.seen/row_number() OVER (PARTITION BY face.video ORDER BY face.seen DESC,face.id) AS weight
        FROM face LEFT JOIN auto ON auto.video=face.video AND auto.part=face.part""")


def ready(db):
    """Videos with names that an administrator can add, and how many of their faces still have none.

    One without a day is not among them: "Videos to check" asks for the day and adds it with its names."""
    return [(video, left) for video, left in db.execute("""SELECT video,sum(state=0) FROM review_face JOIN review_video USING(video)
        WHERE NOT published GROUP BY video HAVING sum(state=1) ORDER BY min(id)""").fetchall() if not needs_two(db, video) and dated(db, video)]


def summary(db, members, offset, reader, selected, results, view='todo'):
    waiting, unread = db.execute('SELECT count(*),sum(video NOT IN (SELECT video FROM video_read)) FROM review_video').fetchone()
    failed = [v for v, in db.execute('''SELECT video FROM video_read_failure JOIN review_video USING(video)
                                       WHERE attempts>=3 ORDER BY video''')]
    result = dict(members=list(members), waiting=waiting, unread=(unread or 0) - len(failed), failed=failed, reader=bool(reader),
                  faces=[], checks=[], offset=offset)
    fields = 'SELECT id,video,play,crop,member FROM video_face '
    if selected:
        key = question(db, selected)
        if key:
            row = db.execute(fields + 'WHERE id=?', (key,)).fetchone()
            if row:
                result['question'] = face_info(row)
    for member in members if results else ():
        check = db.execute('SELECT state,planned,enabled FROM video_check WHERE member=?', (member,)).fetchone()
        taught = db.execute('SELECT count(DISTINCT video) FROM video_face WHERE member=?', (member,)).fetchone()[0]
        if not check or check[0] == 'failed':
            available = len(candidates(db, member)) if taught >= 2 else 0
            status = dict(state='failed' if check else 'off', available=available, planned=face_audit.required(available))
        else:
            done = db.execute('SELECT count(answer) FROM video_draw WHERE member=?', (member,)).fetchone()[0]
            status = dict(state=check[0], planned=check[1], done=done, enabled=bool(check[2]))
        result['checks'].append(dict(member=member, taught=taught, **status))
    if results:
        result['total'] = 0
        return result
    sort_faces(db)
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
        result['faces'].append(info)
    return result


def request(admin, payload):
    store = admin.store.uploads
    if not store:
        raise LookupError('Not found')
    reader = getattr(store.processing_handlers.get('faces'), 'reader', None)
    action = payload.get('action', 'list')
    member, key = payload.get('member', ''), payload.get('face')
    offset = payload.get('offset', 0)
    view = payload.get('view', 'todo')
    if type(offset) is not int or not 0 <= offset <= 10000000 or not isinstance(member, str) or view not in (*VIEWS, 'ready'):
        raise ValueError('Invalid request')
    with admin.people.lock, store.lock, closing(store.connect()) as db, db:
        db.execute('BEGIN' if action == 'list' else 'BEGIN IMMEDIATE')
        if getattr(admin.store, 'recognition_block', None):
            raise FileExistsError
        members = {m['id']: True for m in admin.store.site_settings(db)['members']
                   if m.get('kind') != 'pet' and m.get('album', True) and m['id'] in photos.MEMBERS}
        if member and member not in members:
            raise ValueError('Invalid member')
        review_scope(store, db)
        placing = action == 'place'
        if action == 'teach':
            placing = teach(db, key, member, members)
        elif action == 'aside':
            teach(db, key, '', members, aside=True)
        elif action == 'place':
            place(db, payload.get('video'), members, payload.get('names'))
            db.execute('DELETE FROM review_video WHERE video=?', (payload['video'],))
        elif action == 'start' and member:
            start(db, member)
        elif action == 'answer' and member:
            if not db.execute('SELECT 1 FROM video_face WHERE id=?', (key,)).fetchone():
                raise FileExistsError
            answer(db, member, key, payload.get('answer'))
        elif action == 'toggle' and member:
            toggle(db, member, payload.get('on'))
        elif action != 'list':
            raise ValueError('Invalid request')
        result = summary(db, members, offset, reader, member, payload.get('results') is True, view)
    if placing:
        store.videos.wake.set()
    return result
