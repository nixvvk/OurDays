"""Videos the album may add by itself, because it is sure of somebody in the family in them.

`judge` gives each waiting video one word: `go`, or the reason why it waits. The rule is the one for photos
(library_names.py): the person has passed the test on the names of the photo library, an administrator has read the first
announcement, and a clear face in the video is surely that person. Whom the matching is sure about, and who of the people to
keep out cannot be ruled out, comes from recognition/video_match.py. Everything else about the video is checked here.

An import app says whom somebody keeps out (`import.keepOut`). For an import without that list an administrator is asked
once, and `import.keepOutAnswer` holds the answer.

To count without changing anything, for a copy of an album that this version has run on:
    python3 -m hosting.video_own album.sqlite3 --ids videos.tsv"""
from collections import Counter
from contextlib import closing
import json

try:
    from . import library_names, own_adds, video_matching as matching
except ImportError:
    import library_names
    import own_adds
    import video_matching as matching

READING = 1                 # what a reading of faces has to know: how clear a face is, and when it is in the picture
# The words of `judge` in the order in which it asks, and what the dry run prints for them.
REASONS = {
    'document': 'looks like a document',
    'private': 'the privacy check holds it',
    'small': 'too small or not readable for the privacy check',
    'hidden': 'a copy of a hidden video',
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
    matching looked for this person at all."""
    for table, column in (('video_face', 'start INTEGER'), ('video_face', 'strong INTEGER NOT NULL DEFAULT 0'), ('video_read', 'version INTEGER NOT NULL DEFAULT 0')):
        if column.split()[0] not in {row[1] for row in db.execute(f'PRAGMA table_info({table})')}:
            db.execute(f'ALTER TABLE {table} ADD COLUMN {column}')
    db.execute('CREATE TABLE IF NOT EXISTS video_sure(face INTEGER PRIMARY KEY,member TEXT NOT NULL)')
    db.execute('CREATE TABLE IF NOT EXISTS video_doubt(face INTEGER NOT NULL,member TEXT NOT NULL,PRIMARY KEY(face,member))')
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


def judge(db, videos=None):
    """{video: (word, [(face, member)])} for all waiting videos, or for some. The faces are those with a sure name."""
    rows = db.execute("""SELECT f.id,f.status,f.details,b.payload FROM video_files f JOIN upload_batches b ON b.id=f.batch
        WHERE f.status IN ('similar','document') AND b.published=1 AND json_type(b.payload,'$.discarded') IS NULL ORDER BY f.rowid""").fetchall()
    now, done = matching.state(db)
    seen = dict(may=library_names.allowed(db), started=own_adds.started(db), fresh=now == done, looked=set(), faces={},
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
    return {video: word(video, status, json.loads(details), json.loads(batch).get('import', {}), seen)
            for video, status, details, batch in rows if videos is None or video in videos}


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
