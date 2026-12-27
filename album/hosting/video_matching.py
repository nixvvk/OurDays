"""Who could a face in a video be? Runs the matching of the recognition worker and keeps what it found.

A suggestion is a question to an administrator, never a name. The candidates are the videos that a check of one person can
ask about. Both are only a cache: they are made again after a name, a video or the faces of the photos changed."""
from contextlib import closing
import json
from math import sumprod
from pathlib import Path
import sqlite3
import tempfile
import time

try:
    from . import grown_up, people_generation, people_input, video_checks as checks
    from .library_names import GUESSED
except ImportError:
    import grown_up
    import people_generation
    import people_input
    import video_checks as checks
    from library_names import GUESSED

# Bump when recognition/video_match.py changes who can be named automatically.
RULE = 'shared-2'
PAUSE, LONG = 20, 300           # seconds between two runs: usually, and while videos wait to be read or after a failure


def create(db):
    for sql in (
        'CREATE TABLE IF NOT EXISTS video_match_failure(id INTEGER PRIMARY KEY,stamp TEXT NOT NULL,attempts INTEGER NOT NULL)',
        'CREATE TABLE IF NOT EXISTS video_suggestion(face INTEGER PRIMARY KEY,member TEXT NOT NULL,score REAL NOT NULL)',
        'CREATE TABLE IF NOT EXISTS video_candidate(member TEXT NOT NULL,video TEXT NOT NULL,face INTEGER NOT NULL,score REAL NOT NULL,PRIMARY KEY(member,video))',
        'CREATE TABLE IF NOT EXISTS video_learned(member TEXT NOT NULL,face INTEGER NOT NULL,PRIMARY KEY(member,face))',
        'CREATE INDEX IF NOT EXISTS video_candidate_face ON video_candidate(face)',
        'CREATE INDEX IF NOT EXISTS video_learned_face ON video_learned(face)',
        'CREATE TABLE IF NOT EXISTS video_match(id INTEGER PRIMARY KEY,revision INTEGER NOT NULL,done TEXT NOT NULL)',
        "INSERT OR IGNORE INTO video_match VALUES(1,0,'')",
        # Candidates that were found with an example that is taken back are worth nothing.
        """CREATE TRIGGER IF NOT EXISTS video_match_name AFTER UPDATE OF member,aside ON video_face
           WHEN OLD.member IS NOT NEW.member OR OLD.aside IS NOT NEW.aside BEGIN
           DELETE FROM video_suggestion WHERE face=OLD.id;
           DELETE FROM video_candidate WHERE OLD.member IS NOT NEW.member AND member IN (SELECT member FROM video_learned WHERE face=OLD.id);
           UPDATE video_match SET revision=revision+1; END""",
        """CREATE TRIGGER IF NOT EXISTS video_match_gone AFTER DELETE ON video_face BEGIN
           DELETE FROM video_suggestion WHERE face=OLD.id;
           DELETE FROM video_candidate WHERE face=OLD.id OR member IN (SELECT member FROM video_learned WHERE face=OLD.id);
           UPDATE video_match SET revision=revision+1; END""",
        """CREATE TRIGGER IF NOT EXISTS video_match_new AFTER INSERT ON video_face BEGIN
           UPDATE video_match SET revision=revision+1; END""",
        """CREATE TRIGGER IF NOT EXISTS video_match_passed AFTER UPDATE OF state ON video_check WHEN NEW.state='passed' BEGIN
           UPDATE video_match SET revision=revision+1; END""",
    ):
        db.execute(sql)


def clear(db):
    for table in ('video_suggestion', 'video_candidate', 'video_learned'):
        db.execute('DELETE FROM ' + table)
    db.execute('DELETE FROM video_match_failure')
    own().clear(db)
    db.execute('UPDATE video_match SET revision=revision+1')


def own():
    """video_own.py reads the state of this module, so it is imported late."""
    try:
        from . import video_own
    except ImportError:
        import video_own
    return video_own


def state(db):
    """(what a run would start from now, what the last one started from)"""
    revision, done = db.execute('SELECT revision,done FROM video_match').fetchone()
    row = db.execute('SELECT active FROM people_generation').fetchone()
    return f'{revision} {row and row[0] or ""} {RULE}', done


def current(db, store):
    key, done = state(db)
    return key == done and people_generation.verified(db, store)


def failed(db):
    key, done = state(db)
    return key != done and bool(db.execute(
        'SELECT 1 FROM video_match_failure WHERE stamp=? AND attempts>=3', (key,)).fetchone())


def due(store, db, busy):
    """`busy`: videos wait to be read. They go first, but the list gets its suggestions from time to time."""
    if time.monotonic() < store.videos.match_after[busy]:
        return False
    now, done = state(db)
    return now != done and bool(db.execute('SELECT 1 FROM video_face WHERE member IS NULL AND NOT aside').fetchone())


def questions(db, members):
    """({face: name}, {number: (member, round or None, faces it learned from)}): everything there is to find candidates for."""
    named, videos = {}, {}
    for face, video, member in db.execute('SELECT id,video,member FROM video_face WHERE member IS NOT NULL'):
        named[face] = member
        videos.setdefault(member, set()).add(video)
    asks = {}
    for member in members:
        if len(videos.get(member, ())) >= 2:
            asks[len(asks) + 1] = member, None, {face for face, name in named.items() if name == member}
        row = db.execute("SELECT max(id) FROM video_check WHERE member=? AND state='passed'", (member,)).fetchone()
        if row[0]:
            asks[len(asks) + 1] = member, row[0], {face for face, in db.execute('SELECT face FROM video_example WHERE round=?', row)}
    return named, asks


def of_index(admin, active, sql):
    """Rows of the index of the photos, or none when there is no index yet."""
    path = people_generation.filename(admin.store.db, active) if active else None
    if not path or path.is_symlink() or not path.is_file():
        return []
    with closing(sqlite3.connect(path.absolute().as_uri() + '?mode=ro', uri=True)) as index:
        return index.execute(sql).fetchall()


def twice(admin, active):
    """The people whom the album found twice on one photo in several events (recognition/shared_exam.py)."""
    return sorted(m for data, in of_index(admin, active, 'SELECT data FROM summary') for m, stats in json.loads(data).items()
                  if (stats.get('exam') or {}).get('twice'))


def photo_faces(admin, active, members):
    """The confirmed faces in photos that the album shows, by the centre of the face."""
    rows = of_index(admin, active, 'SELECT photo,x+w/2,y+h/2,example,strong FROM face WHERE example IS NOT NULL')
    if not rows:
        return []
    shown = admin.album_index()
    return [(photo, x, y, member, shown[photo][0]['id'], year(shown[photo][1].get('date')), month(shown[photo][1]), int(bool(strong)))
            for photo, x, y, member, strong in rows
            if member in members and photo in shown and not shown[photo][2]]


def year(date):
    text = str(date or '')[:4]
    return int(text) if len(text) == 4 and text.isascii() and text.isdigit() and int(text) else 1


def month(item):
    """Months since year 0, or 0 where only a guess is known."""
    date = str(item.get('date') or '')
    return 0 if len(date) < 10 or item.get('dateFrom') in GUESSED else people_input.month(date) or 0


def months_of_birth(db, members):
    """[(member, month of birth)] of everybody in the family. Somebody without a birthday has None, or "adult:<year>" when the
    family called them grown-up from that year on."""
    births = dict(db.execute('SELECT member,born FROM person_birthday'))
    adults = grown_up.load(db)
    return [(m, people_input.month(births[m], 12) if m in births else f'adult:{adults[m]}' if m in adults else None) for m in sorted(members)]


def refresh(store, reader, admin, scope, family):
    """One run. `scope` limits a connection to the videos that an administrator can see, `family` lists the members."""
    key = None
    videos, began = store.videos, time.monotonic()
    videos.match_after = [began + LONG] * 2
    try:
        with closing(store.connect()) as db:
            db.execute('BEGIN')
            scope(store, db)
            epoch, = db.execute('SELECT revision FROM video_epoch').fetchone()
            key, _ = state(db)
            members = family(admin, db)
            named, asks = questions(db, members)
            # A name of somebody who left the family still tells that a face is not one of the others.
            tracks = [(face, video, member, year(date), vector, month(dict(date=date)), strong) for face, video, member, date, vector, strong in db.execute(
                """SELECT v.id,v.video,v.member,json_extract(f.details,'$.date'),v.vector,v.strong
                   FROM video_face v JOIN video_files f ON f.id=v.video WHERE NOT v.aside""")]
            away = own().away(db)
            born = months_of_birth(db, members)
        with tempfile.TemporaryDirectory(dir=reader.path.parent, prefix='.face-') as folder:
            source, target = Path(folder) / 'list', Path(folder) / 'new'
            write(source, tracks, photo_faces(admin, key.split(' ')[1], members), asks, born, away, twice(admin, key.split(' ')[1]))
            reader.child('video_match', '--input', source, '--faces', reader.path, '--output', target,
                         stopped=lambda: store.stop.is_set() or videos.photos_wait())
            with closing(sqlite3.connect(target)) as result:
                suggestions = result.execute('SELECT face,name,score FROM suggestion').fetchall()
                sure = [row for row in result.execute('SELECT face,name FROM sure') if row[1] in members]
                doubt = result.execute('SELECT face,name FROM doubt').fetchall()
                found = {}
                for ask, video, face, score in result.execute('SELECT ask,video,face,score FROM candidate'):
                    found.setdefault(ask, {})[video] = score, face
        with closing(store.connect()) as db, db:
            db.execute('BEGIN IMMEDIATE')
            if epoch != db.execute('SELECT revision FROM video_epoch').fetchone()[0]:
                raise FileExistsError                   # somebody was forgotten meanwhile
            scope(store, db)
            save(db, named, asks, suggestions, found, key)
            own().save(db, sure, doubt, away)
            db.execute('DELETE FROM video_match_failure')
    except (InterruptedError, FileExistsError):
        videos.match_after = [time.monotonic() + PAUSE] * 2
        raise
    except (RuntimeError, ValueError, OSError, sqlite3.Error):
        if key is not None:
            with closing(store.connect()) as db, db:
                db.execute("""INSERT INTO video_match_failure VALUES(1,?,1) ON CONFLICT(id) DO UPDATE SET
                              attempts=CASE WHEN stamp=excluded.stamp THEN attempts+1 ELSE 1 END,stamp=excluded.stamp""", (key,))
        raise
    # A small computer spends at most a tenth of its time on this.
    end = time.monotonic()
    videos.match_after = [end + max(PAUSE, 10 * (end - began)), end + max(LONG, 10 * (end - began))]


def write(path, tracks, photos, asks, born=(), away=(), twice=()):
    path.touch(mode=0o600, exist_ok=False)
    with closing(sqlite3.connect(path)) as db:
        db.execute('PRAGMA journal_mode=OFF')
        db.execute('CREATE TABLE track(id INTEGER PRIMARY KEY,video TEXT,name TEXT,year INTEGER,vector BLOB,month INTEGER,strong INTEGER)')
        db.execute('CREATE TABLE photo(photo TEXT,x REAL,y REAL,name TEXT,event TEXT,year INTEGER,month INTEGER,strong INTEGER)')
        db.execute('CREATE TABLE born(name TEXT,month INTEGER)')
        db.execute('CREATE TABLE away(name TEXT)')
        db.execute('CREATE TABLE twice(name TEXT)')
        db.execute('CREATE TABLE ask(id INTEGER PRIMARY KEY,person TEXT,whole INTEGER)')
        db.execute('CREATE TABLE example(ask INTEGER,face INTEGER)')
        db.executemany('INSERT INTO track VALUES(?,?,?,?,?,?,?)', tracks)
        db.executemany('INSERT INTO photo VALUES(?,?,?,?,?,?,?,?)', photos)
        db.executemany('INSERT INTO born VALUES(?,?)', born)
        db.executemany('INSERT INTO away VALUES(?)', ((name,) for name in away))
        db.executemany('INSERT INTO twice VALUES(?)', ((name,) for name in twice))
        db.executemany('INSERT INTO ask VALUES(?,?,?)', ((key, member, ident is None) for key, (member, ident, _) in asks.items()))
        db.executemany('INSERT INTO example VALUES(?,?)', ((key, face) for key, (_, ident, faces) in asks.items() if ident is not None for face in faces))
        db.commit()


def save(db, named, asks, suggestions, found, key):
    """Keep a result. Names that somebody gave or took back while the matching ran count here too."""
    now = dict(db.execute('SELECT id,member FROM video_face WHERE member IS NOT NULL'))
    lost = {face for face, member in named.items() if now.get(face) != member}
    added = {}
    for face in (face for face, member in now.items() if named.get(face) != member):
        added.setdefault(now[face], []).append(checks.unit(db.execute('SELECT vector FROM video_face WHERE id=?', (face,)).fetchone()[0]))
    for table in ('video_suggestion', 'video_candidate', 'video_learned'):
        db.execute('DELETE FROM ' + table)
    db.executemany("""INSERT INTO video_suggestion SELECT id,?2,?3 FROM video_face WHERE id=?1 AND member IS NULL AND NOT aside""", suggestions)
    for number, (member, ident, faces) in asks.items():
        if faces & lost:
            continue
        rows = found.get(number, {})
        rivals = [vector for name, vectors in added.items() if name != member for vector in vectors]
        if rivals:
            rows = {video: (score, face) for video, (score, face) in rows.items() if not rivalled(db, face, score, rivals)}
        if ident is None:
            db.executemany('INSERT INTO video_learned VALUES(?,?)', ((member, face) for face in faces))
            db.executemany('INSERT INTO video_candidate VALUES(?,?,?,?)', ((member, video, face, score) for video, (score, face) in rows.items()))
        else:
            checks.cover(db, member, rows)
    db.execute('UPDATE video_match SET done=?', (key,))


def rivalled(db, face, score, rivals):
    row = db.execute('SELECT vector FROM video_face WHERE id=?', (face,)).fetchone()
    return not row or max(sumprod(checks.unit(row[0]), vector) for vector in rivals) > score - checks.MARGIN


def suggested(db, face, members):
    """The person to ask about for a face in the list, or None. All tracks of one question have to agree."""
    try:
        from .shared_edits import before_birth
    except ImportError:
        from shared_edits import before_birth
    rows = db.execute("""SELECT DISTINCT s.member,json_extract(v.details,'$.date'),json_extract(v.details,'$.dateFrom')
        FROM video_face f JOIN video_face t ON t.video=f.video AND coalesce(t.question,t.track)=coalesce(f.question,f.track)
        JOIN video_suggestion s ON s.face=t.id JOIN video_files v ON v.id=f.video WHERE f.id=?""", (face,)).fetchall()
    if len(rows) != 1 or rows[0][0] not in members:
        return None
    member, date, source = rows[0]
    if before_birth(dict(date=date, dateFrom=source), dict(db.execute('SELECT member,born FROM person_birthday WHERE member=?', (member,)))):
        return None
    refused = db.execute("""SELECT 1 FROM video_draw d JOIN video_check c ON c.id=d.round
        WHERE d.face=? AND c.member=? AND d.answer='no'""", (face, member)).fetchone()
    return None if refused else member
