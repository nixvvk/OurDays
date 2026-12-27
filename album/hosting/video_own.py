"""Videos the album may add by itself, because it is sure of somebody in the family in them.

`judge` gives each waiting video one word: `go`, or the reason why it waits. The rule is the one for photos
(library_names.py): the person has passed the test on the names of the photo library, an administrator has read the first
announcement, and a clear face in the video is surely that person. Whom the matching is sure about, and who of the people to
keep out cannot be ruled out, comes from recognition/video_match.py. Everything else about the video is checked here.

`step` adds those with `go`. The album lays such a name over the video while it is read, like one on a photo: turning automatic
names off for this person takes it away, and nothing learns from it. The video is then in the list of own_adds.py, with the
way back.

An import app says whom somebody keeps out (`import.keepOut`). For an import without that list an administrator is asked
once, and `import.keepOutAnswer` holds the answer.

To count without changing anything, for a copy of an album that this version has run on:
    python3 -m hosting.video_own album.sqlite3 --ids videos.tsv"""
from collections import Counter
from contextlib import closing, nullcontext
import json

try:
    from . import library_names, own_adds, video_matching as matching
except ImportError:
    import library_names
    import own_adds
    import video_matching as matching

ONCE = 12                   # so many videos in one step, as for photos
READING = 1                 # what a reading of faces has to know: how clear a face is, and when it is in the picture
# The words of `judge` in the order in which it asks, and what the dry run prints for them.
REASONS = {
    'document': 'looks like a document',
    'private': 'the privacy check holds it',
    'small': 'too small or not readable for the privacy check',
    'hidden': 'a hidden import or a copy of a hidden video',
    'back': 'somebody sent it back',
    'date': 'no date, or only a guessed one',
    'failed': 'the faces could not be read',
    'forgotten': 'its faces were deleted when somebody was forgotten',
    'reading': 'the faces are still to be read',
    'comparing': 'the faces are still to be compared',
    'empty': 'no face found',
    'nobody': 'nobody surely recognised',
    'named': 'only names that somebody gave: one click adds it',
    'exam': 'the album may not name this person by itself yet',
    'seen': 'nobody has pressed "Got it" yet',
    'birth': 'a name from before the birth',
    'twice': 'one person twice at the same moment',
    'two': 'the import asks for two family members',
    'kept': 'somebody to keep out may be in it',
    'left': 'the answer was: somebody has to stay out',
    'ask': 'surely recognised, waits for the answer who has to stay out',
    'go': 'surely recognised, goes in',
}


def create(db):
    """`video_sure` and `video_doubt` are a cache of the last matching. A row of `video_doubt` for face 0 says that the
    matching looked for this person at all. `video_system` holds the names that the album gave to videos in the album."""
    for table, column in (('video_face', 'start INTEGER'), ('video_face', 'strong INTEGER NOT NULL DEFAULT 0'), ('video_read', 'version INTEGER NOT NULL DEFAULT 0')):
        if column.split()[0] not in {row[1] for row in db.execute(f'PRAGMA table_info({table})')}:
            db.execute(f'ALTER TABLE {table} ADD COLUMN {column}')
    db.execute('CREATE TABLE IF NOT EXISTS video_sure(face INTEGER PRIMARY KEY,member TEXT NOT NULL)')
    db.execute('CREATE TABLE IF NOT EXISTS video_doubt(face INTEGER NOT NULL,member TEXT NOT NULL,PRIMARY KEY(face,member))')
    db.execute('CREATE TABLE IF NOT EXISTS video_system(video TEXT NOT NULL,member TEXT NOT NULL,face INTEGER NOT NULL,at TEXT NOT NULL,PRIMARY KEY(video,member))')
    for event in ('UPDATE OF member,aside', 'DELETE'):
        db.execute(f"""CREATE TRIGGER IF NOT EXISTS video_sure_{event.split()[0]} AFTER {event} ON video_face BEGIN
            DELETE FROM video_sure WHERE face=OLD.id; DELETE FROM video_doubt WHERE face=OLD.id; END""")


def clear(db):
    db.execute('DELETE FROM video_sure')
    db.execute('DELETE FROM video_doubt')


def away(db):
    """Everybody whom the import of a waiting video keeps out."""
    return sorted({member for member, in db.execute("""SELECT DISTINCT k.value FROM upload_batches b,json_each(b.payload,'$.import.keepOut') k
        WHERE b.id IN (SELECT batch FROM video_files WHERE status='similar')""") if isinstance(member, str)})


def save(db, sure, doubt, asked):
    """Keep what a matching found. `asked` are the people of `away` that it looked for."""
    clear(db)
    db.executemany('INSERT INTO video_sure SELECT id,?2 FROM video_face WHERE id=?1 AND member IS NULL AND NOT aside', sure)
    db.executemany('INSERT INTO video_doubt SELECT id,?2 FROM video_face WHERE id=?1 AND member IS NULL AND NOT aside', doubt)
    db.executemany('INSERT INTO video_doubt VALUES(0,?)', ((member,) for member in asked))


def judge(db, videos=None, people=None):
    """{video: (word, [(face, member)])} for all waiting videos, or for some. The faces are those with a sure name.
    `people`: who can be named in this album now."""
    rows = db.execute("""SELECT f.id,f.status,f.details,b.payload,
        EXISTS(SELECT 1 FROM import_hidden WHERE batch=f.batch)
        FROM video_files f JOIN upload_batches b ON b.id=f.batch
        WHERE f.status IN ('similar','document') AND b.published=1 AND json_type(b.payload,'$.discarded') IS NULL ORDER BY f.rowid""").fetchall()
    now, done = matching.state(db)
    may = library_names.allowed(db)
    seen = dict(may=may if people is None else may & set(people), started=own_adds.started(db), fresh=now == done, looked=set(), faces={},
                births=dict(db.execute('SELECT member,born FROM person_birthday')),
                read={video: (faces, version) for video, faces, version in db.execute('SELECT video,faces,version FROM video_read')},
                failed={video for video, in db.execute('SELECT video FROM video_read_failure WHERE attempts>=3')})
    sure, doubt = dict(db.execute('SELECT face,member FROM video_sure').fetchall()), {}
    for face, member in db.execute('SELECT face,member FROM video_doubt'):
        doubt.setdefault(face, set()).add(member)
    seen['looked'] = doubt.pop(0, set())
    for face, video, start, long, member, aside in db.execute('SELECT id,video,start,seen,member,aside FROM video_face ORDER BY id'):
        seen['faces'].setdefault(video, []).append(dict(id=face, start=start or 0, end=(start or 0) + max(0, long - 500), named=member, aside=aside,
                                                        sure=sure.get(face), doubt=doubt.get(face, ())))
    return {video: ('hidden', []) if hidden else word(video, status, json.loads(details), json.loads(batch).get('import', {}), seen)
            for video, status, details, batch, hidden in rows if videos is None or video in videos}


def word(video, status, details, sent, seen):
    """The answer for one video. `seen`: what `judge` read for all of them."""
    faces = seen['faces'].get(video, [])
    found = [(face['id'], face['sure']) for face in faces if face['sure']]
    return _reason(video, status, details, sent, seen, faces, {member for _, member in found}), found


def _reason(video, status, details, sent, seen, faces, sure):
    if status == 'document':
        return 'document'
    if details.get('privacy') != 'clear':
        return 'private' if details.get('privacy') == 'hold' else 'small'
    if details.get('likeHidden') or not details.get('awaitPeople'):
        return 'hidden'
    if details.get('sentBack'):
        return 'back'
    if not details.get('date'):
        return 'date'
    if video in seen['failed']:
        return 'failed'
    count, version = seen['read'].get(video, (0, -1))
    if count > 0 and not faces:
        return 'forgotten'
    if version < READING:
        return 'reading'
    if not count:
        return 'empty'
    named = {face['named'] for face in faces if face['named']}
    if not seen['fresh'] and any(not face['named'] and not face['aside'] for face in faces):
        return 'comparing'
    if not sure:
        return 'named' if named else 'nobody'
    if not sure <= seen['may']:         # a name that the album may not give is no reason, but the others still count
        sure = sure & seen['may']
        if not sure:
            return 'exam'
    if not seen['started']:
        return 'seen'
    if _before_birth(details, sure | named, seen['births']):
        return 'birth'
    if _twice(faces):
        return 'twice'
    if len(sure | named) < sent.get('minimumMembers', 1):
        return 'two'
    return _kept_out(sent, seen, faces) or 'go'


def _before_birth(details, members, births):
    try:
        from .shared_edits import before_birth
    except ImportError:
        from shared_edits import before_birth
    return before_birth(details, {member: births[member] for member in members if member in births})


def _twice(faces):
    """One person in two places at the same moment means that at least one of the two names is wrong."""
    spans = {}
    for face in faces:
        member = face['named'] or face['sure']
        if member:
            spans.setdefault(member, []).append((face['start'], face['end']))
    return any(start <= end for rows in spans.values() for (_, end), (start, _) in zip(sorted(rows), sorted(rows)[1:]))


def _kept_out(sent, seen, faces):
    """Why the people to keep out hold this video, or nothing."""
    if 'keepOut' not in sent:
        return {'nobody': '', 'somebody': 'left'}.get(sent.get('keepOutAnswer'), 'ask')
    out = set(sent['keepOut'])
    if out & {member for face in faces for member in (face['named'], face['sure']) if member}:
        return 'kept'
    # Whoever is outside the family for an administrator can still be somebody that only the import app knows.
    if sent.get('keepOutOthers') and any(not face['named'] and not face['sure'] for face in faces):
        return 'kept'
    if not out <= seen['looked']:
        return 'comparing'
    return 'kept' if any(out & face['doubt'] for face in faces if face['doubt']) else ''


def step(store, admin):
    """Put up to ONCE videos on their way into the album. `video_places.py` finds their events. Returns whether it moved any."""
    if getattr(admin.store, 'recognition_block', None):
        return False
    with closing(store.connect()) as db:
        if not matching.current(db, store) or not own_adds.started(db) or not library_names.allowed(db):
            return False
        # Everything that can change an answer: names, videos, faces, permissions, and what an administrator said. The photo
        # input counts too: when a video enters the album it changes, and the others on their way wait again (`withdrawn`).
        mark = (matching.state(db), *(db.execute(sql).fetchone()[0] for sql in (
            'SELECT revision FROM video_epoch', 'SELECT revision FROM people_generation', 'SELECT max(id) FROM admin_log')))
        if mark == store.videos.own_seen:
            return False
        go = [video for video, (why, _) in judge(db, people=family(admin)).items() if why == 'go'][:ONCE]
    if not go:
        store.videos.own_seen = mark
        return False
    with admin.import_review_lock, admin.people.lock, store.lock, closing(store.connect()) as db, db:
        db.execute('BEGIN IMMEDIATE')
        if not matching.current(db, store):
            return False
        people = family(admin)
        may, moved = library_names.allowed(db) & people, 0
        for video, (why, names) in judge(db, set(go), people).items():
            if why == 'go':
                give(db, video, [(face, member) for face, member in names if member in may])
                moved += 1
    admin.held_cache = None
    store.videos.wake.set()
    return bool(moved)


def family(admin):
    return {m['id'] for m in admin.store.site_settings()['members'] if m.get('kind') != 'pet' and m.get('album', True)}


def give(db, video, names):
    """Inside the transaction that adds the video. What the import said is kept for the way back."""
    details = json.loads(db.execute('SELECT details FROM video_files WHERE id=?', (video,)).fetchone()[0])
    named = {member for member, in db.execute('SELECT DISTINCT member FROM video_face WHERE video=? AND member IS NOT NULL', (video,))}
    asked, stamp = details['asked'], own_adds.moment(db)
    details.pop('awaitPeople')
    details['ownStep'] = dict(stamp, asked=asked)
    details['asked'] = {**asked, 'recognize': False, 'members': sorted({*asked.get('members', ()), *named})}
    db.execute("UPDATE video_files SET status='ready',details=? WHERE id=?", (json.dumps(details), video))
    db.executemany('INSERT OR IGNORE INTO video_system VALUES(?,?,?,?)', ((video, member, face, stamp['at']) for face, member in names if member not in named))


def withdrawn(db, batch, people, uploads):
    """The videos of `give` that the album would not add any more, although they are on their way into an event. Between the
    two steps somebody can take a permission away, forget a person or change an answer. Called in the writing transaction."""
    rows = [(ident, json.loads(raw)) for ident, raw in db.execute(
        "SELECT id,details FROM video_files WHERE batch=? AND status='ready' AND json_type(details,'$.ownStep')='object'", (batch,))]
    if not rows:
        return set()
    if not matching.current(db, uploads):
        return {ident for ident, _ in rows}
    given = {ident: {member for member, in db.execute('SELECT member FROM video_system WHERE video=?', (ident,))} for ident, _ in rows}
    may = library_names.allowed(db) & set(people)
    # `judge` looks at waiting videos, so they wait again for the moment of the question.
    db.execute('SAVEPOINT own_again')
    try:
        for ident, details in rows:
            restore(details)
            db.execute("UPDATE video_files SET status='similar',details=? WHERE id=?", (json.dumps(details), ident))
        words = judge(db, set(given), people)
    finally:
        db.execute('ROLLBACK TO own_again')
        db.execute('RELEASE own_again')
    return {ident for ident, names in given.items()
            if ident not in words or words[ident][0] != 'go' or not names <= {member for _, member in words[ident][1]} & may}


def named(db):
    """{face: (video, member)} for the names that the album gave and that count now: the person has the permission, and
    nobody has said something else about the face. A face that was deleted with a forgotten person takes no name along."""
    if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='video_system'").fetchone():
        return {}
    return {face: (video, member) for face, video, member in db.execute("""SELECT s.face,s.video,s.member FROM video_system s
        JOIN person_audit a ON a.member=s.member AND a.rule=? AND a.state='passed' AND a.enabled=1
        LEFT JOIN main.video_face f ON f.id=s.face WHERE f.id IS NULL OR (f.member IS NULL AND NOT f.aside)""", (library_names.RULE,))}


def steps(db, member=''):
    """{photo id: step} for the videos in the album that it added by itself, as `own_adds.steps` for photos."""
    if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='video_system'").fetchone():
        return {}
    return {'upload-' + video: json.loads(raw) for video, raw in db.execute("""SELECT id,json_extract(details,'$.ownStep') FROM video_files
        WHERE status='published' AND json_type(details,'$.ownStep')='object'
        AND (?1='' OR EXISTS(SELECT 1 FROM video_system WHERE video=video_files.id AND member=?1))""", (member,))}


def touched(db, found):
    """The videos of `steps` in which a person has named somebody since."""
    out = set()
    for photo in found:
        row = db.execute('SELECT details FROM video_files WHERE id=?', (photo[7:],)).fetchone()
        if row:
            details = json.loads(row[0])
            faces = {member for member, in db.execute('SELECT DISTINCT member FROM main.video_face WHERE video=? AND member IS NOT NULL', (photo[7:],))}
            if details.get('named') or faces - set(details['asked']['members']):
                out.add(photo)
    return out


def restore(details):
    """The video waits as it did before the album took it."""
    details['asked'] = details.pop('ownStep')['asked']
    details['awaitPeople'] = True


def cancel_pending(db, *, batch=None, member=None):
    """Videos that the album was just adding by itself wait again: of an import that is hidden, or with a person who is
    forgotten or gets no more names, or all. Inside that transaction, so that no older version of the album adds them."""
    if {name for name, in db.execute("SELECT name FROM sqlite_master WHERE name IN ('video_files','video_system')")} != {'video_files', 'video_system'}:
        return
    if batch is None and member is None:
        condition, value = '? IS NULL', None
    elif member is not None:
        condition, value = 'id IN (SELECT video FROM video_system WHERE member=?)', member
    else:
        condition, value = 'batch=?', batch
    rows = db.execute(f"""SELECT id,details FROM video_files WHERE status='ready' AND {condition}
                          AND json_type(details,'$.ownStep')='object'""", (value,)).fetchall()
    for video, raw in rows:
        details = json.loads(raw)
        restore(details)
        db.execute("UPDATE video_files SET status='similar',details=? WHERE id=?", (json.dumps(details), video))
        db.execute('DELETE FROM video_system WHERE video=?', (video,))


def send_back(db, photo):
    """Prepare a video for `uploads.held_return_in`, which takes it out of its event. False for a photo."""
    ident = photo[7:]
    row = db.execute("SELECT details FROM video_files WHERE id=? AND status='published' AND json_type(details,'$.ownStep')='object'", (ident,)).fetchone()
    if not row:
        return False
    details = json.loads(row[0])
    restore(details)
    details.update(sentBack=True, held={'batch': 'own-' + ident, 'as': 'similar'})
    db.execute('UPDATE video_files SET details=? WHERE id=?', (json.dumps(details), ident))
    db.execute('DELETE FROM video_system WHERE video=?', (ident,))
    return True


def corrected(db, before, now):
    """The names of the album that an administrator has just called wrong: {photo id: member}. `before` is what `named` said
    before the answer, `now` {face: the right member, or None for somebody outside the family}. The album then gives this
    person no more names by itself, as after "This isn't Ben" on a photo."""
    wrong = {}
    for face, right in now.items():
        video, member = before.get(face, (None, None))
        if member and member != right:
            wrong['upload-' + video] = member
            db.execute('DELETE FROM video_system WHERE video=? AND member=?', (video, member))
            library_names.stop(db, member, 'paused')
    return wrong


# --- whom the people of one import keep out: asked once ---

SENT = """FROM upload_batches b WHERE b.published=1 AND json_type(b.payload,'$.discarded') IS NULL
    AND json_type(b.payload,'$.import')='object' AND json_type(b.payload,'$.import.keepOut') IS NULL"""


def kept_out(payload, known):
    """What an app says about people to keep out, checked, for `import` of the new batch. Nothing when it says nothing: then
    an administrator is asked. `known`: the members of the album. One it does not know can only be somebody unknown."""
    if 'keepOut' not in payload:
        if 'keepOutOthers' in payload:
            raise ValueError('Invalid batch')
        return {}
    out, others = payload['keepOut'], payload.get('keepOutOthers', False)
    if not isinstance(out, list) or len(out) > 1000 or not all(isinstance(member, str) for member in out) or type(others) is not bool:
        raise ValueError('Invalid batch')
    return {'keepOut': sorted(set(out) & known), **({'keepOutOthers': True} if others or set(out) - known else {})}


def imports(db, verdicts, senders):
    """The questions for "Videos to check": one for each library and sender whose videos came without a list, when the album is
    sure of at least one. With the answer "somebody" it stays, so that the answer can be changed."""
    found = {}
    waits = {video: why for video, (why, _) in verdicts.items() if why in ('ask', 'left')}
    for video, batch, created, sent in db.execute(f"""SELECT f.id,b.id,b.created,json_extract(b.payload,'$.import')
            FROM video_files f JOIN upload_batches b ON b.id=f.batch WHERE b.id IN (SELECT b.id {SENT}) ORDER BY b.rowid"""):
        if video in waits:
            sent = json.loads(sent)
            row = found.setdefault((sent.get('source'), sent.get('library'), sent.get('sender'), waits[video]),
                                   dict(videos=0, since=created, sender=senders(sent), answered=waits[video] == 'left', batches=[]))
            row.update(videos=row['videos'] + 1, until=created)
            if batch not in row['batches']:
                row['batches'].append(batch)
    return list(found.values())


def answer(store, batches, said):
    """Keep the answer for the imports that the question on the page was about, and for no other one: an import that was still
    arriving is a new question, and so is one with another answer. Returns how many imports it covers."""
    if said not in ('nobody', 'somebody') or not isinstance(batches, list) or not all(isinstance(batch, str) for batch in batches):
        raise ValueError('Invalid request')
    with store.lock, closing(store.connect()) as db, db:
        db.execute('BEGIN IMMEDIATE')
        found = db.execute(f"""UPDATE upload_batches SET payload=json_set(payload,'$.import.keepOutAnswer',?)
            WHERE id IN (SELECT b.id {SENT}) AND id IN (SELECT value FROM json_each(?))""", (said, json.dumps(batches))).rowcount
        if not found:
            raise LookupError('This import is no longer in the list. Refresh the page.')
        return found



def main():
    import argparse
    import os
    from pathlib import Path
    import sqlite3

    parser = argparse.ArgumentParser(description='Count which waiting videos the album would add by itself, and why the others wait. Changes nothing.')
    parser.add_argument('database', type=Path, help='album.sqlite3 of a copy of the album. This version has to have run on it, until it had compared the faces')
    parser.add_argument('--ids', type=Path, help='a new file for the ids: video, reason and the sure names, with a tab between them. It is private')
    args = parser.parse_args()
    try:
        with closing(sqlite3.connect(args.database.resolve(strict=True).as_uri() + '?mode=ro', uri=True)) as db:
            db.execute('BEGIN')
            found = judge(db)
    except (OSError, sqlite3.Error) as error:
        parser.exit(2, f'This album cannot be read: {error}. Has this version of the album run on it?\n')
    if args.ids:
        with open(os.open(args.ids, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), 'w', encoding='utf-8') as file:
            file.writelines(f"{video}\t{why}\t{','.join(sorted({member for _, member in names}))}\n" for video, (why, names) in found.items())
    counts = Counter(why for why, _ in found.values())
    print(f"{len(found):6} videos wait")
    for why, text in reversed(REASONS.items()):
        if counts[why] or why in ('go', 'ask'):
            print(f'{counts[why]:6} {text} ({why})')


if __name__ == '__main__':
    main()
