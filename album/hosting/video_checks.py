"""The separate check of video names: one round of questions for one person, and which faces it covers afterwards.

A round keeps the faces that it learned from. A name that is added later never ends it: as the name of somebody else it
can only take an uncertain face out of it. A face from the round that turns out to be wrong pauses all video names of
that person, and taking back a name that the round learned from ends the round."""
from math import sumprod
import random
import struct

try:
    from . import face_audit
except ImportError:
    import face_audit

SCORE, MARGIN = .6, .1
ON = "c.state='passed' AND c.enabled=1"


def create(db):
    if {row[1] for row in db.execute('PRAGMA table_info(video_check)')} - {'id'} == {'member', 'state', 'total', 'planned', 'enabled'} and \
            not db.execute("SELECT 1 FROM pragma_table_info('video_check') WHERE name='id'").fetchone():
        db.execute('DROP TABLE video_check')            # from before the first release with faces in videos
        db.execute('DROP TABLE video_draw')
    for name in ('INSERT', 'UPDATE', 'DELETE'):
        db.execute(f'DROP TRIGGER IF EXISTS video_gallery_{name}')
    for sql in (
        """CREATE TABLE IF NOT EXISTS video_check(id INTEGER PRIMARY KEY AUTOINCREMENT,member TEXT NOT NULL,state TEXT NOT NULL,
           total INTEGER NOT NULL,planned INTEGER NOT NULL,enabled INTEGER NOT NULL DEFAULT 0)""",
        """CREATE TABLE IF NOT EXISTS video_draw(round INTEGER NOT NULL,face INTEGER NOT NULL,video TEXT NOT NULL,position INTEGER NOT NULL,
           answer TEXT,score REAL NOT NULL DEFAULT 0,PRIMARY KEY(round,video))""",
        'CREATE TABLE IF NOT EXISTS video_example(round INTEGER NOT NULL,face INTEGER NOT NULL,PRIMARY KEY(round,face))',
        'CREATE TABLE IF NOT EXISTS video_used(member TEXT,video TEXT,PRIMARY KEY(member,video))',
        'CREATE INDEX IF NOT EXISTS video_draw_face ON video_draw(face)',
        'CREATE INDEX IF NOT EXISTS video_example_face ON video_example(face)',
        """CREATE TRIGGER IF NOT EXISTS video_check_end AFTER DELETE ON video_check BEGIN
           DELETE FROM video_draw WHERE round=OLD.id; DELETE FROM video_example WHERE round=OLD.id; END""",
        """CREATE TRIGGER IF NOT EXISTS video_example_change AFTER UPDATE OF member ON video_face WHEN OLD.member IS NOT NEW.member
           BEGIN DELETE FROM video_check WHERE id IN (SELECT round FROM video_example WHERE face=OLD.id); END""",
        """CREATE TRIGGER IF NOT EXISTS video_example_gone AFTER DELETE ON video_face
           BEGIN DELETE FROM video_check WHERE id IN (SELECT round FROM video_example WHERE face=OLD.id); END""",
    ):
        db.execute(sql)
    if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='settings'").fetchone():
        # Automatic names appear and go at once, like those of photos: the family's pages are built again.
        for table in ('video_check', 'video_draw'):
            for change in ('INSERT', 'UPDATE', 'DELETE'):
                db.execute(f"""CREATE TRIGGER IF NOT EXISTS rev_{table}_{change.lower()} AFTER {change} ON {table} BEGIN
                    INSERT INTO settings VALUES('revision.people','1','') ON CONFLICT(key) DO UPDATE SET value=value+1; END""")


def unit(data):
    values = struct.unpack('<128f', data)
    if not .99 < sumprod(values, values) < 1.01:
        raise ValueError('Invalid request')
    return values


def candidates(db, member, examples=None):
    """{video: (score, face)}: who is this person by the rule that a round tests. Only names from videos count, from at
    least two of them, and somebody else must be clearly further away. `examples`: the faces that a round learned from."""
    refs = [(video, name, unit(raw)) for key, video, name, raw in db.execute(
        'SELECT id,video,member,vector FROM video_face WHERE member IS NOT NULL') if examples is None or name != member or key in examples]
    if len({video for video, name, _ in refs if name == member}) < 2:
        return {}
    best = {}
    for key, video, raw in db.execute("""SELECT id,video,vector FROM video_face
            WHERE member IS NULL AND NOT aside AND video NOT IN (SELECT video FROM video_face WHERE member IS NOT NULL)
            AND video NOT IN (SELECT video FROM video_used WHERE member=?) AND video NOT IN (SELECT d.video FROM video_draw d
            JOIN video_check c ON c.id=d.round WHERE c.member=? AND c.state='passed') ORDER BY id""", (member, member)):
        vector = unit(raw)
        scores, rival = {}, 0
        for source, name, reference in refs:
            score = sumprod(vector, reference)
            if name == member:
                scores[source] = max(score, scores.get(source, 0))
            else:
                rival = max(score, rival)
        score = sorted(scores.values())[-2]
        if score >= SCORE and score >= rival + MARGIN and score > best.get(video, (0,))[0]:
            best[video] = score, key
    return best


def start(db, member):
    if db.execute("SELECT 1 FROM video_check WHERE member=? AND state='running'", (member,)).fetchone():
        raise FileExistsError
    pool = candidates(db, member)
    size = face_audit.required(len(pool))
    if len(pool) < size:
        raise FileExistsError
    order = random.SystemRandom().sample(sorted(pool), len(pool))
    db.execute("DELETE FROM video_check WHERE member=? AND state!='passed'", (member,))
    ident = db.execute("INSERT INTO video_check(member,state,total,planned) VALUES(?,'running',?,?)", (member, len(pool), size)).lastrowid
    db.execute('INSERT INTO video_example SELECT ?,id FROM video_face WHERE member=?', (ident, member))
    db.executemany('INSERT INTO video_draw(round,face,video,position,score) VALUES(?,?,?,?,?)',
                   ((ident, pool[video][1], video, i, pool[video][0]) for i, video in enumerate(order)))
    db.executemany('INSERT INTO video_used VALUES(?,?)', ((member, video) for video in order[:size]))


def question(db, member):
    item = db.execute("""SELECT d.face FROM video_draw d JOIN video_check c ON c.id=d.round
        WHERE c.member=? AND c.state='running' AND d.position<c.planned AND d.answer IS NULL ORDER BY d.position LIMIT 1""", (member,)).fetchone()
    return item[0] if item else None


def answer(db, member, face, choice):
    if type(face) is not int or question(db, member) != face or choice not in ('yes', 'no', 'unsure'):
        raise ValueError('Invalid request')
    ident, = db.execute("SELECT id FROM video_check WHERE member=? AND state='running'", (member,)).fetchone()
    db.execute('UPDATE video_draw SET answer=? WHERE round=? AND face=?', (choice, ident, face))
    finish(db, ident, member)


def finish(db, ident, member):
    """Close a round that has all its answers. What an earlier round of this person allowed goes on beside it."""
    if question(db, member):
        return
    total, planned = db.execute('SELECT total,planned FROM video_check WHERE id=?', (ident,)).fetchone()
    correct, = db.execute("SELECT count(*) FROM video_draw WHERE round=? AND answer='yes' AND position<?", (ident, planned)).fetchone()
    refused = db.execute("SELECT 1 FROM video_draw WHERE round=? AND answer IN ('no','unsure')", (ident,)).fetchone()
    passed = not refused and correct == planned and planned >= 100 and face_audit.bound(total, planned, 0) <= face_audit.TARGET
    db.execute('UPDATE video_check SET state=?,enabled=? WHERE id=?', ('passed' if passed else 'failed', int(passed and enabled(db, member)), ident))


def enabled(db, member):
    return bool(db.execute(f'SELECT 1 FROM video_check c WHERE c.member=? AND {ON}', (member,)).fetchone())


def toggle(db, member, on):
    if type(on) is not bool or not db.execute("UPDATE video_check SET enabled=? WHERE member=? AND state='passed'", (on, member)).rowcount:
        raise FileExistsError


def automatic(db, face):
    rows = db.execute(f'SELECT DISTINCT c.member FROM video_draw d JOIN video_check c ON c.id=d.round WHERE d.face=? AND {ON}', (face,)).fetchall()
    return rows[0][0] if len(rows) == 1 else None


def cover(db, member):
    """Give new videos the permission of the newest passed round, while its answers still prove the limit for all of them.
    Returns how many more would need a round of their own."""
    row = db.execute("SELECT id,total,planned FROM video_check WHERE member=? AND state='passed' ORDER BY id DESC LIMIT 1", (member,)).fetchone()
    if not row:
        return 0
    ident, total, planned = row
    pool = sorted(candidates(db, member, {face for face, in db.execute('SELECT face FROM video_example WHERE round=?', (ident,))}).items(),
                  key=lambda item: item[1][1])
    room, more = 0, len(pool)
    while room < more:                                  # the largest number of videos that the answers are enough for
        half = (room + more + 1) // 2
        room, more = (half, more) if face_audit.required(total + half) <= planned else (room, half - 1)
    last, = db.execute('SELECT max(position) FROM video_draw WHERE round=?', (ident,)).fetchone()
    db.executemany('INSERT INTO video_draw(round,face,video,position,score) VALUES(?,?,?,?,?)',
                   ((ident, face, video, max(last or 0, planned - 1) + i, score) for i, (video, (score, face)) in enumerate(pool[:room], 1)))
    if room:
        db.execute('UPDATE video_check SET total=total+? WHERE id=?', (room, ident))
    return len(pool) - room


def told(db, video, group, member):
    """Somebody said who a face is (`member`), or that it is nobody from the family (none). Returns the people whose video
    names pause because a round had said something else."""
    faces = [row for row in db.execute('SELECT id,vector FROM main.video_face WHERE video=? AND coalesce(question,track)=?', (video, group))]
    marks = ','.join('?' * len(faces))
    wrong = {name for name, in db.execute(f"""SELECT DISTINCT c.member FROM video_draw d JOIN video_check c ON c.id=d.round
        WHERE d.face IN ({marks}) AND c.state IN ('running','passed') AND c.member IS NOT ?""", (*(key for key, _ in faces), member))}
    for name in wrong:
        db.execute("UPDATE video_check SET state='paused',enabled=0 WHERE member=? AND state IN ('running','passed')", (name,))
    if member:
        named = [unit(raw) for _, raw in faces]
        near = [(ident, face) for ident, face, score, raw in db.execute("""SELECT d.round,d.face,d.score,f.vector FROM video_draw d
                JOIN video_check c ON c.id=d.round JOIN main.video_face f ON f.id=d.face
                WHERE c.member!=? AND c.state IN ('running','passed') AND d.answer IS NULL AND f.member IS NULL""", (member,))
                if max(sumprod(unit(raw), vector) for vector in named) > score - MARGIN]
        db.executemany('DELETE FROM video_draw WHERE round=? AND face=?', near)
        for ident in {ident for ident, _ in near}:
            shrink(db, ident)
        for ident, in db.execute(f"""SELECT DISTINCT c.id FROM video_draw d JOIN video_check c ON c.id=d.round
                WHERE d.face IN ({marks}) AND c.state='running' AND c.member=?""", (*(key for key, _ in faces), member)).fetchall():
            db.execute(f"UPDATE video_draw SET answer='yes' WHERE round=? AND face IN ({marks}) AND answer IS NULL", (ident, *(key for key, _ in faces)))
            finish(db, ident, member)
    return sorted(wrong)


def shrink(db, ident):
    """A round lost faces that are no longer certain. What is left of its random order is still a random order."""
    member, state = db.execute('SELECT member,state FROM video_check WHERE id=?', (ident,)).fetchone()
    left = [video for video, in db.execute('SELECT video FROM video_draw WHERE round=? ORDER BY position', (ident,))]
    if state != 'running':
        db.execute('UPDATE video_check SET total=? WHERE id=?', (len(left), ident))
        return
    planned = face_audit.required(len(left))
    if planned > len(left):
        db.execute('DELETE FROM video_check WHERE id=?', (ident,))
        return
    db.executemany('UPDATE video_draw SET position=? WHERE round=? AND video=?', ((i, ident, video) for i, video in enumerate(left)))
    db.executemany('INSERT OR IGNORE INTO video_used VALUES(?,?)', ((member, video) for video in left[:planned]))
    db.execute('UPDATE video_check SET total=?,planned=? WHERE id=?', (len(left), planned, ident))
    finish(db, ident, member)


def state(db, member):
    """What Results says about one person."""
    taught, = db.execute('SELECT count(DISTINCT video) FROM video_face WHERE member=?', (member,)).fetchone()
    rows = {name: (ident, planned) for name, ident, planned in db.execute('SELECT state,id,planned FROM video_check WHERE member=? ORDER BY id', (member,))}
    found = dict(member=member, taught=taught, enabled=enabled(db, member))
    for name in ('running', 'passed', 'paused', 'failed'):
        if name in rows:
            ident, planned = rows[name]
            found.update(state=name, planned=planned, done=db.execute('SELECT count(answer) FROM video_draw WHERE round=? AND position<?', (ident, planned)).fetchone()[0])
            break
    else:
        found.update(state='off')
    if found['state'] != 'running':
        available = len(candidates(db, member)) if taught >= 2 else 0
        found.update(available=available, needed=face_audit.required(available))
    found['covered'], = db.execute("SELECT count(*) FROM video_draw d JOIN video_check c ON c.id=d.round WHERE c.member=? AND c.state='passed'", (member,)).fetchone()
    return found
