"""Names for photos that wait in Sort imports: what the album suggests, and which names came from a suggestion.

Reading only. A suggestion publishes nothing and names nobody. An administrator adds the photo with the names left on
its card, and the album then remembers which of them it had filled in itself (`suggestedNames` of the upload)."""
from contextlib import closing
import json
import sqlite3


def suggest(admin, photos, members):
    """{upload id: {'confirmed', 'sure', 'maybe', 'others'}} for waiting photos, given as {upload id: capture date}.

    `confirmed` was named in Confirm people, `sure` and `maybe` are the album's own suggestions, and `others` counts
    the faces left without a sure name. A photo that the album has not read yet is missing from the answer."""
    people = admin.people
    order = [m['id'] for m in members if m.get('kind') != 'pet']
    if not photos or getattr(admin.store, 'recognition_block', None):
        return {}
    result = {}
    try:
        with people.lock:
            # The first reader has no suggestions of its own.
            if people.path == people.original or not people.available():
                return {}
            index = sqlite3.connect(people.path.absolute().as_uri()+'?mode=ro', uri=True)
        with closing(index), closing(admin.store.connect()) as db:
            birthdays = admin.store.birthdays()
            has_sure = bool(index.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='sure'").fetchone())
            for ident, date in photos.items():
                found = one(index, db, 'upload-'+ident, date, order, birthdays, has_sure=has_sure)
                if found:
                    result[ident] = found
    except (sqlite3.Error, OSError):
        return {}   # the list works without suggestions
    return result


def unread(admin, photos):
    """Those of the waiting photos whose faces the album has not looked at yet. Empty while it cannot say."""
    people = admin.people
    if not photos or getattr(admin.store, 'recognition_block', None):
        return set()
    try:
        with people.lock:
            if people.path == people.original or not people.available():
                return set()
            index = sqlite3.connect(people.path.absolute().as_uri()+'?mode=ro', uri=True)
        with closing(index):
            return {i for i in photos if not index.execute('SELECT 1 FROM image WHERE photo=?', ('upload-'+i,)).fetchone()}
    except (sqlite3.Error, OSError):
        return set()


def one(index, db, photo, date, order, birthdays, *, has_sure=None):
    # Both load this module themselves.
    if __package__:
        from .forget import matches
        from .shared_edits import before_birth
    else:
        from forget import matches
        from shared_edits import before_birth
    if not index.execute('SELECT 1 FROM image WHERE photo=?', (photo,)).fetchone():
        return None
    banned = [json.loads(raw) for raw, in db.execute('SELECT box FROM person_forgotten WHERE photo=?', (photo,))]
    if not all(banned):
        return None   # a person was forgotten here and the place is unknown
    choices = {f: (action, m) for f, action, m in
               db.execute('SELECT face,action,member FROM person_choice WHERE photo=?', (photo,))}
    refused = set(db.execute("""SELECT face,member FROM person_exclusion WHERE photo=?
                                UNION SELECT face,member FROM person_rejected WHERE photo=?""", (photo, photo)))
    aside = {f for f, in db.execute('SELECT face FROM person_other WHERE photo=?', (photo,))}
    early = set(before_birth(dict(date=date), birthdays))
    names = dict(confirmed=set(), sure=set(), maybe=set())
    left = []
    if has_sure is None:
        has_sure = bool(index.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='sure'").fetchone())
    query = ("""SELECT f.id,f.x,f.y,f.w,f.h,p.member,p.strength,s.member FROM face f
                LEFT JOIN proposal p ON p.face=f.id LEFT JOIN sure s ON s.face=f.id
                WHERE f.photo=? ORDER BY f.id""" if has_sure else
             """SELECT f.id,f.x,f.y,f.w,f.h,p.member,p.strength,NULL FROM face f
                LEFT JOIN proposal p ON p.face=f.id WHERE f.photo=? ORDER BY f.id""")
    for face, x, y, w, h, member, strength, sure_member in index.execute(query, (photo,)):
        action, chosen = choices.get(face, (None, None))
        if action == 'confirm' and chosen in order:
            names['confirmed'].add(chosen)
        elif action in ('dismiss', 'pet') or face in aside:
            continue
        elif (not action and sure_member in order and sure_member not in early
              and (face, sure_member) not in refused
              and not any(matches(x+w/2, y+h/2, w, h, box) for box in banned)):
            names['sure'].add(sure_member)
        elif (action or member not in order or member in early or (face, member) in refused
                or any(matches(x+w/2, y+h/2, w, h, box) for box in banned)):
            left.append(None)
        elif strength == 'sure':
            names['sure'].add(member)
        else:
            names['maybe'].add(member)
            left.append(member)
    names['sure'] -= names['confirmed']
    names['maybe'] -= names['confirmed'] | names['sure']
    return dict({k: [m for m in order if m in v] for k, v in names.items()}, others=len(left))


def chosen(entry):
    """The names of one added photo that the page had filled in. Each has to be among the names it is added with."""
    value = entry.get('suggested', [])
    members = entry.get('members')
    if (not isinstance(value, list) or not isinstance(members, list) or len(value) > len(members)
            or any(not isinstance(m, str) or m not in members for m in value)):
        raise ValueError('Invalid tags')
    return sorted(set(value))


def mark(db, ident, members):
    db.execute("UPDATE upload_files SET payload=json_set(payload,'$.suggestedNames',json(?)) WHERE id=?",
               (json.dumps(members), ident))


def marked(db):
    """{photo id: member ids} for photos in the album with a name that began as a suggestion of the album."""
    if not db.execute("SELECT 1 FROM sqlite_master WHERE name='upload_files'").fetchone():
        return {}
    return {'upload-'+i: set(json.loads(raw)) for i, raw in db.execute(
        """SELECT id,json_extract(payload,'$.suggestedNames') FROM upload_files
           WHERE status='published' AND json_type(payload,'$.suggestedNames')='array'""")}
