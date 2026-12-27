"""Automatic names earned by the exam on the photo library's own names (recognition/library_exam.py).

One row of person_audit per person, with a rule of its own that stays the same when the index is built again:
total    occasions with a name in the last exam that counted (0: no exam yet)
planned  1 while that exam allows new names
state    passed: the names are shown · insufficient: not passed yet · paused: a name was wrong · off: switched off
enabled  1 only together with 'passed'
Names go to photos that wait in Sort imports, never to photos that are in the album already."""
from datetime import datetime
import json
import time

RULE = 'library-1'
AGAIN = 1.25    # an exam repeated on nearly the same photos would only be another draw
GUESSED = ('estimated', 'unknown', 'event')


def row(db, member):
    found = db.execute('SELECT total,planned,state,enabled FROM person_audit WHERE member=? AND rule=?', (member, RULE)).fetchone()
    return dict(zip(('checked', 'allowed', 'state', 'enabled'), found)) if found else None


def record(db, member, rules, result):
    """Take the exam of a new index into account. Only `start` gives a stopped person the names back."""
    if not isinstance(result, dict):
        return
    old = row(db, member)
    passed = result.get('enough') is True and result['passed'] is True
    if old and old['allowed'] and not passed:
        # A failure counts at once, also when corrected names leave too few occasions. Names on photos stay.
        db.execute('UPDATE person_audit SET total=?,planned=0 WHERE member=? AND rule=?',
                   (max(old['checked'], result['checked']), member, RULE))
        return
    if not result.get('enough') or old and result['checked'] < old['checked']*AGAIN:
        return
    if old is None:
        # Decisions that an administrator made about the blind check before this exam existed.
        states = set(db.execute("""SELECT state,enabled FROM person_audit WHERE member=?
                  AND rule NOT LIKE 'previous:%'""", (member,)))
        refused = db.execute("""SELECT 1 FROM person_sample WHERE member=? AND answer='no'
                             AND rule NOT LIKE 'previous:%'""", (member,)).fetchone()
        # A new index also ends the permission of a passed check. That looks like "off", so it is taken as off.
        state = ('paused' if refused or any(s == 'paused' for s, _ in states) else
                 'off' if ('passed', 0) in states and ('passed', 1) not in states else
                 'passed' if passed else 'insufficient')
    elif old['state'] == 'insufficient' and passed:
        state = 'passed'
    else:
        # A person who fails later keeps the names on photos: only `planned` ends. Stopped stays stopped.
        state = old['state']
    db.execute('INSERT OR REPLACE INTO person_audit VALUES(?,?,?,?,?,?,?)',
               (member, RULE, time.time(), result['checked'], int(passed), state, int(state == 'passed')))


def stop(db, member, state):
    """paused: after a wrong name. off: by the administrator. Also for a person who has not taken the exam yet."""
    db.execute("""INSERT INTO person_audit VALUES(?,?,?,0,0,?,0) ON CONFLICT(member,rule)
                  DO UPDATE SET state=CASE WHEN state='off' THEN state ELSE excluded.state END,enabled=0""",
               (member, RULE, time.time(), state))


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


def label_years(db, events, settings, births):
    """{member: years} with a dated photo on which the library named this person alone."""
    try:
        from .held_names import marked
        from .home_rules import primary_name
        from .shared_edits import person_key
    except ImportError:
        from held_names import marked
        from home_rules import primary_name
        from shared_edits import person_key
    language, people = settings['site']['sourceLanguage'], {}
    for member in settings['members']:
        ident = member['id'] if member.get('kind') != 'pet' else None
        for label in [*member['aliases'], primary_name(member['name'], language)]:
            if people.setdefault(person_key(label), ident) != ident:
                people[person_key(label)] = None
    own, years = marked(db), {}
    for event in events:
        if event.get('deleted'):
            continue
        hidden = set(event.get('hiddenPhotos', ()))
        for photo in event.get('photos', ()):
            labels = photo.get('people', []) + photo.get('selections', [])
            names = {people.get(person_key(t)) for t in labels if t} if labels else ()
            if (len(names) != 1 or None in names or photo['id'] in hidden or photo['id'] in own
                    or photo.get('dateFrom') in GUESSED):
                continue
            member = next(iter(names))
            try:
                day = datetime.fromisoformat(photo['date']).date()
            except (ValueError, KeyError, TypeError):
                continue
            if day.isoformat() >= (births.get(member) or ''):
                years.setdefault(member, set()).add(day.year)
    return years


def confirmed_years(db, events, births):
    dates = {p['id']: p for e in events if not e.get('deleted') for p in e.get('photos', ())}
    years = {}
    for key, member in db.execute("SELECT photo,member FROM person_choice WHERE action='confirm'"):
        photo = dates.get(key)
        if not photo or photo.get('dateFrom') in GUESSED:
            continue
        try:
            day = datetime.fromisoformat(photo['date']).date()
        except (ValueError, KeyError, TypeError):
            continue
        if day.isoformat() >= (births.get(member) or ''):
            years.setdefault(member, set()).add(day.year)
    return years


def choose(db, index, pending, store, births, rules, limit):
    """{photo: (stamp, [(face, member)])} for waiting photos with a sure name of somebody in the family.

    Other faces may stay without a name, also those too small or blurred to compare: a stranger beside the family does not
    hold a photo back (the maintainer's decision, D13). People to keep out are left out by the app, before anything is sent.

    Nothing at all moves before an administrator has read the first announcement (own_adds.news)."""
    try:
        from . import face_audit, grown_up, own_adds
        from .shared_edits import before_birth
    except ImportError:
        import face_audit, grown_up, own_adds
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
    adults = grown_up.load(db)
    qualified, years, chosen = {}, None, {}
    for photo in sorted(photos-stopped):
        item, given, new, kept = pending[photo][1], [], [], set()
        if item.get('guess') and not item.get('date'):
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
        if not all(face_audit.eligible_age(item, grown_up.effective_born(m, births, adults), ()) for _, m in new):
            if years is None:
                events = store.events()
                years = label_years(db, events, store.site_settings(), births)
                for m, found in confirmed_years(db, events, births).items():
                    years.setdefault(m, set()).update(found)
            # A child without an example from about that time is a face without a name.
            young = {m for _, m in new if not face_audit.eligible_age(item, grown_up.effective_born(m, births, adults), years.get(m, ()))}
            new, given = [(f, m) for f, m in new if m not in young], [m for m in given if m not in young]
        if not new or len(given) < item.get('needPeople', 0):
            continue
        chosen[photo] = stamp, new
        if len(chosen) >= limit:
            break
    return chosen


def give(db, photo, names):
    """In the transaction that places the photo. The names stay an overlay that one click takes back."""
    db.executemany('INSERT INTO person_system VALUES(?,?,?,?,?,0)', ((f, photo, m, RULE, time.time()) for f, m in names))
