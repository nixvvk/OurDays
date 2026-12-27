"""Automatic names earned by the exam on the photo library's own names (recognition/shared_exam.py).

One row of person_audit per person, with a rule of its own that stays the same when the index is built again:
total    occasions with a sure name of this person in the last exam that passed or ended the permission (0: none yet)
planned  1 while that exam allows new names
state    passed: the names are shown · insufficient: not passed yet · paused: a name was wrong · off: switched off
enabled  1 only together with 'passed'
Names go to photos that wait in Sort imports, never to photos that are in the album already."""
import time

RULE = 'library-1'
GUESSED = ('estimated', 'unknown', 'event')


def row(db, member):
    found = db.execute('SELECT total,planned,state,enabled FROM person_audit WHERE member=? AND rule=?', (member, RULE)).fetchone()
    return dict(zip(('checked', 'allowed', 'state', 'enabled'), found)) if found else None


def record(db, member, rules, result):
    """Take the exam of a new index into account. Only `start` gives a stopped person the names back.

    Every new index asks again and only its own answer counts. So a repeated exam is no second chance that stays: a family
    whose names are wrong too often loses the names with the next index (docs/parts/recognition.md)."""
    if not isinstance(result, dict):
        return
    old = row(db, member)
    # Whoever may have names already keeps them while their own evidence is enough, whatever the family's shared one says.
    passed = result['passed'] is True or bool(old and old['allowed']) and result.get('proven') is True
    if old and old['allowed'] and not passed:
        # A failure counts at once, also when corrected names leave too few occasions. Names on photos stay.
        db.execute('UPDATE person_audit SET total=?,planned=0 WHERE member=? AND rule=?', (result['checked'], member, RULE))
    if not passed:
        return
    if old is None:
        # Decisions that an administrator made about the blind check before this exam existed.
        states = set(db.execute("""SELECT state,enabled FROM person_audit WHERE member=?
                  AND rule NOT LIKE 'previous:%'""", (member,)))
        refused = db.execute("""SELECT 1 FROM person_sample WHERE member=? AND answer='no'
                             AND rule NOT LIKE 'previous:%'""", (member,)).fetchone()
        # A new index also ends the permission of a passed check. That looks like "off", so it is taken as off.
        state = ('paused' if refused or any(s == 'paused' for s, _ in states) else
                 'off' if ('passed', 0) in states and ('passed', 1) not in states else 'passed')
    else:
        # A person who fails later keeps the names on photos: only `planned` ends. Stopped stays stopped.
        state = 'passed' if old['state'] == 'insufficient' else old['state']
    db.execute('INSERT OR REPLACE INTO person_audit VALUES(?,?,?,?,1,?,?)',
               (member, RULE, time.time(), result['checked'], state, int(state == 'passed')))


def stop(db, member, state):
    """paused: after a wrong name. off: by the administrator. Also for a person who has not taken the exam yet."""
    db.execute("""INSERT INTO person_audit VALUES(?,?,?,0,0,?,0) ON CONFLICT(member,rule)
                  DO UPDATE SET state=CASE WHEN state='off' THEN state ELSE excluded.state END,enabled=0""",
               (member, RULE, time.time(), state))
    try:
        from . import video_own
    except ImportError:
        import video_own
    video_own.cancel_pending(db, member=member)


def can_start(db, member):
    old = row(db, member)
    return bool(old and old['allowed'])


def start(db, member):
    """The administrator turns automatic naming on. Without a passed exam only names that are on photos come back."""
    old = row(db, member)
    if not old:
        return
    shown = old['allowed'] or db.execute('SELECT 1 FROM person_system WHERE member=? AND rule=?', (member, RULE)).fetchone()
    db.execute('UPDATE person_audit SET state=?,enabled=? WHERE member=? AND rule=?',
               ('passed' if shown else 'insufficient', int(bool(shown)), member, RULE))


def allowed(db):
    """Members whose faces may get new names now."""
    return {m for m, in db.execute("""SELECT member FROM person_audit WHERE rule=? AND state='passed'
            AND enabled=1 AND planned=1""", (RULE,))}


def choose(db, index, pending, births, rules, limit):
    """{photo: (stamp, [(face, member)])} for waiting photos with a sure name of somebody in the family.

    Other faces may stay without a name, also those too small or blurred to compare: a stranger beside the family does not
    hold a photo back (the maintainer's decision, D13). People to keep out are left out by the app, before anything is sent.
    The index calls a face sure only after comparing it with photos of this person from about that time, so the age is no
    question here. That takes a photo with a certain day.

    Nothing at all moves before an administrator has read the first announcement (own_adds.news)."""
    try:
        from . import face_audit, own_adds
        from .shared_edits import before_birth
    except ImportError:
        import face_audit, own_adds
        from shared_edits import before_birth
    members = allowed(db)
    if not members or not own_adds.started(db) or limit <= 0 or not index.execute("SELECT 1 FROM sqlite_master WHERE name='sure'").fetchone():
        return {}
    names = dict(index.execute('SELECT face,member FROM sure'))
    photos = {p for p, in index.execute('SELECT DISTINCT photo FROM face JOIN sure ON sure.face=face.id')} & pending.keys()
    if not photos:
        return {}
    # A decision that is not a name, or one about the photo as a whole, needs a person again.
    stopped = {p for p, in db.execute("""SELECT photo FROM person_choice WHERE action!='confirm'
        UNION SELECT photo FROM person_check UNION SELECT photo FROM person_other UNION SELECT photo FROM person_exclusion
        UNION SELECT photo FROM person_rejected UNION SELECT photo FROM person_forgotten UNION SELECT photo FROM admin_purged
        UNION SELECT photo FROM review_items WHERE kind='sensitive' AND state='open'
        UNION SELECT photo FROM photo_hold WHERE released IS NULL
        UNION SELECT photo FROM person_sample WHERE answer IN ('no','unsure')
        UNION SELECT s.photo FROM person_sample s JOIN person_audit a USING(member,rule)
              WHERE a.state='running' AND s.answer IS NULL AND s.number<a.planned
        UNION SELECT 'upload-'||id FROM upload_files WHERE status='similar' AND json_array_length(payload,'$.similar')>0""")}
    confirmed = {(f, p): m for f, p, m in db.execute("""SELECT c.face,c.photo,c.member FROM person_choice c
        JOIN person_face_link l ON l.photo=c.photo AND l.face=c.face WHERE c.action='confirm' AND l.saved IS NOT NULL""")}
    checked = {(f, p): (m, r) for f, p, m, r in db.execute("""SELECT s.face,s.photo,s.member,s.rule FROM person_system s
        JOIN person_audit a USING(member,rule) JOIN person_sample t USING(member,rule,face,photo)
        WHERE a.enabled=1 AND a.state='passed' AND (t.answer IS NULL OR t.answer='yes')""")}
    # A decision that is not tied to a face of this index, and an earlier automatic name that no longer counts, need a person.
    for face, photo in db.execute("SELECT face,photo FROM person_choice WHERE action='confirm'"):
        if (face, photo) not in confirmed:
            stopped.add(photo)
    earlier = {}
    for face, photo in db.execute('SELECT face,photo FROM person_system'):
        earlier.setdefault(photo, set()).add(face)
    qualified, chosen = {}, {}
    for photo in sorted(photos-stopped):
        item, given, new, kept = pending[photo][1], [], [], set()
        if not item.get('date') or item.get('dateFrom') in GUESSED:
            continue            # the names are ready, but a person has to accept the day
        for face, stamp, strong, eligible in index.execute("""SELECT id,stamp,strong,eligible FROM face JOIN image USING(photo)
                                                              WHERE photo=?""", (photo,)):
            member = confirmed.get((face, photo))
            if not member and strong:
                member, rule = checked.get((face, photo), (None, None))
                if member:
                    if (member, rule) not in qualified:
                        qualified[member, rule] = rules.get(member) == rule and face_audit.qualified(db, member, rule)
                    if eligible != member or not qualified[member, rule]:
                        member = None
                    if member:
                        kept.add(face)
                if not member and names.get(face) in members:
                    member = names[face]
                    new.append((face, member))
            given.append(member)
        if earlier.get(photo, set()) != kept:
            continue
        given = [m for m in given if m]
        # One person twice on a photo means that at least one of the two names is wrong. A name from before the birth, too.
        if not new or len(set(given)) != len(given) or set(given) & set(before_birth(item, births)):
            continue
        if len(given) < item.get('needPeople', 0):
            continue
        chosen[photo] = stamp, new
        if len(chosen) >= limit:
            break
    return chosen


def give(db, photo, names):
    """In the transaction that places the photo. The names stay an overlay that one click takes back."""
    db.executemany('INSERT INTO person_system VALUES(?,?,?,?,?,0)', ((f, photo, m, RULE, time.time()) for f, m in names))
