"""Names on a card in "Videos to check": what the album knows about the people in a video that waits, and the names that
an administrator gives it there.

Such a name says who is in the video, not which face it is. It stays apart, in `details.named`, and goes into the event
beside the names of the import and of "Faces in videos". So it teaches the album nothing, and correcting a face does not
take it away.
"""
import json

try:
    from . import video_checks as checks, video_matching as matching, video_own
except ImportError:
    import video_checks as checks
    import video_matching as matching
    import video_own


def family(members, known):
    """Who can be named: people and pets that the album shows. `known` is `FamilyRules.members` of the album."""
    return [m for m in members if m.get('album', True) and m['id'] in known]


def choices(members, known):
    """The buttons of a card. `close` are those that a large family shows first."""
    return [{'id': m['id'], 'pet': m.get('kind') == 'pet', 'close': m.get('group', 'family') in ('family', 'pets')} for m in family(members, known)]


def wanted(names, members, known):
    """The names of a request, checked."""
    if not isinstance(names, list) or any(type(name) is not str for name in names) or len(set(names)) != len(names):
        raise ValueError('Invalid request')
    if not set(names) <= {m['id'] for m in family(members, known)}:
        raise ValueError('The list of family members has changed. Refresh the page.')
    return sorted(names)


def by_hand(db, video=None):
    """{video: the member ids that an administrator chose on its card}."""
    if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='video_files'").fetchone():
        return {}
    rows = db.execute("""SELECT id,json_extract(details,'$.named') FROM video_files WHERE json_type(details,'$.named')='array'
        AND (? IS NULL OR id=?)""", (video, video))
    return {ident: json.loads(names) for ident, names in rows}


def known(db, row, people, reader):
    """For one card: the names that are sure (`named`), those of a passed check (`automatic`), those to ask about
    (`suggested`), and how far the search for faces is.

    `state` is '' when the album looks for no faces here: the check of its pictures holds this video, or its import named
    the people. Otherwise it is `off`, `looking`, `failed`, `read`, or `forgotten`: it had faces, but they went when somebody
    was forgotten. After `read`, `faces` counts those that still need an answer, and `aside` those of people outside the
    family."""
    details, video = json.loads(row['details']), row['id']
    said = {'named': set(details.get('asked', {}).get('members', ())), 'automatic': set(), 'suggested': set()}
    out = {'state': '', 'faces': 0, 'aside': 0}
    if details.get('awaitPeople') and not details.get('likeHidden') and details.get('privacy') == 'clear':
        failed = db.execute('SELECT 1 FROM video_read_failure WHERE video=? AND attempts>=3', (video,)).fetchone()
        out['state'] = _faces(db, video, people, out, said) or ('failed' if failed else 'looking' if reader else 'off')
    return _told(out, said)


def _faces(db, video, people, out, said):
    """Count the faces of a video that was read into `out`, and put their names into `said`. '' for one that was not read."""
    found = db.execute('SELECT faces FROM video_read WHERE video=?', (video,)).fetchone()
    if not found:
        return ''
    own = video_own.named(db)
    questions = {}                          # several tracks can be one question
    for face, part, member, aside in db.execute('SELECT id,coalesce(question,track),member,aside FROM video_face WHERE video=? ORDER BY id', (video,)):
        questions.setdefault(part, []).append((face, member, aside))
    for tracks in questions.values():
        names = {member for _, member, _ in tracks} - {None}
        passed = {checks.automatic(db, face) or own.get(face, ('', None))[1] for face, _, _ in tracks} - {None}
        if any(aside for _, _, aside in tracks):
            out['aside'] += 1
        elif names:
            said['named'] |= names
        elif len(passed) == 1:
            said['automatic'] |= passed
        else:
            out['faces'] += 1
            said['suggested'].add(matching.suggested(db, tracks[0][0], people))
    return 'forgotten' if found[0] and not questions else 'read'


def _told(out, said):
    said['automatic'] -= said['named']
    said['suggested'] -= said['named'] | said['automatic'] | {None}
    return {**out, **{key: sorted(names) for key, names in said.items()}}


def sure(db, details, item, known):
    """Who is in a video of the album for another reason than a name by hand: a named face, or the import. `known`: as in `family`."""
    shown = {ident for ident, name in known.items() if name in item.get('people', ())}
    faces = {name for name, in db.execute('SELECT DISTINCT member FROM video_face WHERE video=? AND member IS NOT NULL', (item['id'][7:],))}
    return shown & (faces | set(details.get('asked', {}).get('members', ())) | shown - set(details.get('named', ())))


def published(db, row, item, people, reader, members):
    """As `known`, for a video that is in the album. `members`: those of its `FamilyRules`. `chosen` are the names by hand, which the card can change."""
    details, video = json.loads(row['details']), row['id']
    fixed, by = sure(db, details, item, members), set(details.get('named', ()))
    said, out = {'named': set(fixed), 'automatic': set(), 'suggested': set()}, {'state': '', 'faces': 0, 'aside': 0}
    out['state'] = _faces(db, video, people, out, said)
    if not out['state'] and not fixed:      # the album reads no video that its import named
        failed = db.execute('SELECT 1 FROM video_read_failure WHERE video=? AND attempts>=3', (video,)).fetchone()
        out['state'] = 'failed' if failed else 'looking' if reader else 'off'
    return {**_told(out, said), 'chosen': sorted(by - fixed)}
