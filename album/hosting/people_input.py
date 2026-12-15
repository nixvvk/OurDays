"""Build the second reader's private input without opening either face index."""
from dataclasses import dataclass, field
import hashlib
import json


@dataclass(frozen=True)
class Snapshot:
    version: str
    data: dict = field(repr=False)
    files: dict = field(repr=False)
    unplaced: int = 0
    birthdays: dict = field(default_factory=dict,repr=False)
    refusals: dict = field(default_factory=dict,repr=False)
    calendar: dict = field(default_factory=dict,repr=False)


def stamp(path):
    stat = path.stat()
    return f'{stat.st_size}-{stat.st_mtime_ns}'


def answers(db, photos, members, files):
    positions = {}
    blocked = set()
    rows = db.execute("""WITH decisions AS (
        SELECT face,photo,action,member FROM person_choice
        UNION ALL SELECT face,photo,'exclude',member FROM person_exclusion
        UNION ALL SELECT face,photo,'exclude',member FROM person_rejected)
        SELECT d.photo,d.action,d.member,s.id,s.x,s.y,s.size,s.width,s.height,s.revision
        FROM decisions d LEFT JOIN person_face_link l ON d.face=l.face AND d.photo=l.photo
        LEFT JOIN person_face s ON s.id=l.saved AND s.photo=l.photo AND s.convention='upright-center-long-v1'
        ORDER BY d.photo,s.id,d.action,d.member""")
    for p, action, member, saved, x, y, size, w, h, revision in rows:
        if p not in photos or (action == 'exclude' and member not in members):
            continue
        if not saved or revision != files[p][1]:
            # Until the old decision can be placed, protect the whole picture.
            blocked.add(p)
            continue
        state = positions.setdefault(saved, dict(id=saved, photo=p, x=x, y=y, size=size, width=w, height=h,
                                                 is_not=[], nobody=False, **{'is': None}))
        if action == 'exclude':
            if member not in state['is_not']:
                state['is_not'].append(member)
        elif action == 'dismiss':
            state['nobody'] = True
        elif action == 'confirm' and member in members and member not in photos[p]['ineligible']:
            if state['is'] not in (None, member):
                blocked.add(p)
            state['is'] = member
    for state in positions.values():
        if state['is'] and (state['nobody'] or state['is'] in state['is_not']):
            blocked.add(state['photo'])
    return [s for s in positions.values() if s['photo'] not in blocked], blocked


def snapshot(admin, rule=None):
    if __package__:
        from .shared_edits import before_birth, person_key
    else:
        from shared_edits import before_birth, person_key
    settings = admin.store.site_settings()
    language = settings['site']['sourceLanguage']
    members = {m['id']: m for m in settings['members'] if m.get('kind') != 'pet'}
    aliases = {person_key(a): k for k, m in members.items() for a in m['aliases'] + [m['name'][language]]}
    photos, files, calendar = {}, {}, {}
    birthdays = admin.store.birthdays()
    added = {}
    with admin.store.connect() as db:
        for photo, member in admin.store.approved_names(db):
            if member in members:
                added.setdefault(photo,set()).add(member)
    for key, (event, photo, hidden) in sorted(admin.album_index().items()):
        if hidden:
            continue
        try:
            path = admin.file_of(photo, 'full')
            if not path.is_file() or path.is_symlink():
                continue
            files[key] = (path.absolute(), stamp(path))
        except (OSError, LookupError):
            continue
        year = str(photo.get('date') or '')[:4]
        calendar[key] = {k:photo.get(k) for k in ('date','dateFrom')}
        names = {aliases.get(person_key(t)) for t in photo.get('people', []) + photo.get('selections', []) if t}
        names.update(added.get(key, ()))
        blocked = sorted(before_birth(photo, birthdays))
        # Never turn an ambiguous group label into a single-person reference.
        valid = names if None not in names and names.isdisjoint(blocked) else set()
        photos[key] = dict(photo=key, event=event['id'], named=bool(names), names=sorted(valid),
                           year=int(year) if year.isascii() and year.isdigit() else 0, ineligible=blocked)
    with admin.store.connect() as db:
        links = {}
        for ident, cover, other, raw in db.execute('SELECT id,cover,alternate,members FROM photo_stacks ORDER BY id'):
            for p in json.loads(raw) if raw else (cover, other):
                links.setdefault(p, []).append('stack:'+ident)
        if db.execute("SELECT 1 FROM sqlite_master WHERE name='photo_fingerprints'").fetchone():
            for p, key in db.execute("SELECT id,json_extract(payload,'$.hash') FROM photo_fingerprints"):
                if key:
                    links.setdefault(p, []).append('copy:'+str(key))
        for p, values in links.items():
            if p in photos:
                photos[p]['links'] = values
        saved, missing = answers(db, photos, members, files)
        if __package__:
            from .forget import refusals
        else:
            from forget import refusals
        blocked = refusals(db)
        for p in photos.keys() & blocked.keys():
            photos[p].update(names=[],named=False)
            if None in blocked[p]:
                missing.add(p)
    for p in missing:
        del photos[p], files[p]
    data = dict(interface=2, photos=list(photos.values()), people=[dict(id=k, kind='member') for k in sorted(members)],
                rule=rule or dict(version='review-1', score=.68, margin=.10, line=.40, calibrate=True), saved=saved, hints=[])
    payload = (data, birthdays, blocked, calendar, [(p, s) for p, (_, s) in files.items()])
    key = hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()
    return Snapshot(key, data, files, len(missing), birthdays, blocked, calendar)
