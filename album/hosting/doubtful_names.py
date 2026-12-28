"""Names of the photo library that look like a mistake: one question for an administrator, "Is this really Ben?".

recognition/shared_exam.py finds them: the face looks like somebody else in the family, and nothing like the good examples of
the person whom the library names. One such name can stand between a family and the exam. The answers are stored like all
others about a face. "No" takes the photo out of what the album learns from and tests itself on. "Yes" keeps it there, so it
counts as a mistake of the album. The name in the photo library itself is never changed."""
from contextlib import closing
import re
import sqlite3

if __package__:
    from . import face_positions
    from .database import now
else:
    import face_positions
    from database import now

SHOWN = 6    # for each person at a time


def table(index):
    return index.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='doubt'").fetchone()    # not in older indexes


def waiting(index, db, people, private):
    """{member: [(face, photo, who it looks like)]} that nobody has answered. private: photos in the privacy check."""
    if not table(index):
        return {}
    refused = set(db.execute('SELECT face,member FROM person_exclusion'))
    answered = {i for i, in db.execute('SELECT face FROM person_choice')}
    result = {}
    for i, p, m, other in index.execute('SELECT face,photo,member,other FROM doubt JOIN face ON face.id=doubt.face ORDER BY photo,face'):
        if (p in people.visible and p not in private and people.frames.get(i, (None,))[0] == p and other in people.members
                and m in people.tagged.get(p, ()) and i not in answered and (i, m) not in refused):
            result.setdefault(m, []).append((i, p, other))
    return result


def count(admin):
    """How many questions wait, for the overview. Without one the album does not have to be read."""
    people = admin.people
    with people.lock, closing(admin.store.connect()) as db:
        if not people.available() or people.path == people.original:
            return 0
        with closing(sqlite3.connect(people.path.absolute().as_uri()+'?mode=ro', uri=True)) as index:
            if not table(index) or not index.execute('SELECT 1 FROM doubt').fetchone():
                return 0
            people.refresh(people.version()[0])
            private = {p for p, in db.execute("SELECT photo FROM review_items WHERE kind='sensitive' AND state='open'")}
            return sum(map(len, waiting(index, db, people, private).values()))


def listed(rows, item):
    return dict(total=len(rows), photos=[dict(item(i, p), looksLike=other) for i, p, other in rows[:SHOWN]])


def answer(admin, db, index, member, payload, rows, actor):
    """Store one answer. Inside the write transaction of auto_name.request."""
    face, says = payload.get('face'), payload.get('answer')
    if says not in ('yes', 'no') or not isinstance(face, str) or not re.fullmatch('[1-9][0-9]{0,18}', face):
        raise ValueError('Invalid answer')
    found = next(((i, p) for i, p, _ in rows if str(i) == face and p == payload.get('photo')), None)
    if not found:
        raise FileExistsError
    i, p = found
    position, reason = face_positions.old_position(index, i, p, lambda k: admin.file_of(admin.people.visible[k][1], 'full'))
    previous = db.execute('SELECT photo,saved FROM person_face_link WHERE face=?', (i,)).fetchone()
    if reason or previous and previous[0] != p:
        raise FileExistsError
    if not previous or not previous[1]:
        face_positions.save_position(db, index, i, p, position, None)
    action, at = 'confirm' if says == 'yes' else 'reject', now()
    batch = db.execute("INSERT INTO admin_log(at,action,photo,event,kind,admin) VALUES(?,?,'','','1',?)",
                       (at, 'person-'+action, actor)).lastrowid
    if says == 'no':
        db.execute('INSERT INTO person_exclusion VALUES(?,?,?,?)', (i, p, member, batch))
    db.execute("INSERT INTO person_choice VALUES(?,?,?,?,?,?,?,'')",
               (i, p, 'confirm' if says == 'yes' else 'later', member if says == 'yes' else '', batch, actor, at))
    return dict(ok=True)
