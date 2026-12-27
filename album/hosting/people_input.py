"""Build the second reader's private input without opening either face index."""
from contextlib import closing
from dataclasses import dataclass, field
import hashlib
import json

if __package__:
    from . import held_names, stills
else:
    import held_names
    import stills


@dataclass(frozen=True)
class Snapshot:
    version: str
    data: dict = field(repr=False)
    files: dict = field(repr=False)
    unplaced: int = 0
    conflicts: int = 0
    birthdays: dict = field(default_factory=dict,repr=False)
    refusals: dict = field(default_factory=dict,repr=False)
    calendar: dict = field(default_factory=dict,repr=False)
    adults: dict = field(default_factory=dict,repr=False)


def stamp(path):
    stat = path.stat()
    return f'{stat.st_size}-{stat.st_mtime_ns}'


def month(value, unknown=1):
    """Months since year 0 of a date or a birthday. `unknown` stands for the month that a year alone leaves open."""
    try:
        year, number = int(value[:4]), int(value[5:7] or unknown)
    except (TypeError, ValueError):
        return None
    return year*12+number-1 if 1 <= number <= 12 else None


def answers(db, photos, members, files, pets):
    positions = {}
    blocked, conflicts = set(), set()
    confirmed, refused = {}, {}
    rows = db.execute("""WITH decisions AS (
        SELECT face,photo,action,member,batch FROM person_choice WHERE action IN ('confirm','dismiss','pet')
        UNION ALL SELECT face,photo,'exclude',member,batch FROM person_exclusion
        UNION ALL SELECT face,photo,'exclude',member,0 FROM person_rejected)
        SELECT d.photo,d.action,d.member,d.batch,s.id,s.x,s.y,s.size,s.width,s.height,s.revision
        FROM decisions d LEFT JOIN person_face_link l ON d.face=l.face AND d.photo=l.photo
        LEFT JOIN person_face s ON s.id=l.saved AND s.photo=l.photo AND s.convention='upright-center-long-v1'
        ORDER BY d.photo,s.id,d.action,d.member""")
    for p, action, member, batch, saved, x, y, size, w, h, revision in rows:
        if p not in photos or (action != 'dismiss' and member not in (pets if action == 'pet' else members)):
            continue
        if not saved or revision != files[p][1]:
            # Until the old decision can be placed, protect the whole picture.
            blocked.add(p)
            continue
        state = positions.setdefault(saved, dict(id=saved, photo=p, x=x, y=y, size=size, width=w, height=h,
                                                 is_not=[], nobody=False, **{'is': None}))
        if action == 'pet':
            # Reserve the box without assigning a human or adding a human negative.
            # Only a local, anonymous group number goes to the pet matcher.
            if state.get('pet', pets[member]) != pets[member]:
                conflicts.add(p)
            state['pet'] = pets[member]
        elif action == 'exclude':
            refused[saved, member] = max(batch, refused.get((saved, member), -1))
            if member not in state['is_not']:
                state['is_not'].append(member)
        elif action == 'dismiss':
            state['nobody'] = True
        elif action == 'confirm' and member in members and member not in photos[p]['ineligible']:
            if state['is'] not in (None, member):
                conflicts.add(p)
            state['is'] = member
            confirmed[saved, member] = max(batch, confirmed.get((saved, member), -1))
    for saved, state in positions.items():
        member = state['is']
        if 'pet' in state and (member or state['nobody']):
            conflicts.add(state['photo'])
        if not member:
            continue
        if state['nobody']:
            conflicts.add(state['photo'])
        elif member in state['is_not']:
            # Keep both original decisions intact for undo. Project only the newest.
            if confirmed[saved, member] > refused[saved, member]:
                state['is_not'].remove(member)
            else:
                state['is'] = None
    withheld = blocked | conflicts
    return [s for s in positions.values() if s['photo'] not in withheld], blocked, conflicts


# The exam and the rule for names that the album gives by itself. A new value lets an updated album compare all faces again.
# It is no part of `rule`, because that would also end the checks that an administrator has begun.
EXAM = 'shared-2'
HELD = 'pending-private-'     # the event of a photo that a check holds back. Also a 'pending-' one, so `sure` counts for it


def awaiting(admin, *, held=False):
    """Private candidates for the local reader only. Never extend album_index.

    With `held` also the photos that the check for intimate photos, documents or pets holds back, for the names on their cards
    in Sort imports. Only the reader and that page may ask so: nothing else may show such a photo or add it by itself."""
    store = admin.store
    uploads = getattr(store, 'uploads', None)
    if not uploads or not uploads.screening or getattr(store, 'recognition_block', None):
        return {}
    result = {}
    with closing(store.connect()) as db:
        rows = db.execute("""SELECT f.id,json_extract(f.payload,'$.date'),json_extract(b.payload,'$.import.minimumMembers'),
                      f.status='similar' AND json_extract(f.payload,'$.privacy')='clear'
                        AND json_extract(f.payload,'$.privacyReview') IS NULL AND json_extract(f.payload,'$.document.suspected')=0
                        AND NOT coalesce(json_extract(f.payload,'$.petFound'),0)
                        AND NOT EXISTS(SELECT 1 FROM import_hidden WHERE batch=f.batch)
               FROM upload_files f JOIN upload_batches b ON b.id=f.batch
               WHERE f.status IN ('similar','document') AND b.published=1 AND json_type(b.payload,'$.import')='object'
                 AND json_type(f.payload,'$.awaitPeople')='true'
                 AND coalesce(json_extract(f.payload,'$.privacyReview'),'')!='hide'
                 AND NOT EXISTS(SELECT 1 FROM photo_hold WHERE photo='upload-'||f.id AND released IS NULL)
                 AND NOT EXISTS(SELECT 1 FROM admin_purged WHERE photo='upload-'||f.id)""")
        for ident, date, need, clear in rows:
            if not clear and not held:
                continue
            key = 'upload-' + ident
            # Group one source day for independent evidence, including undated scans.
            event = dict(id=('pending-' if clear else HELD)+(date or '')[:10],title='')
            photo = dict(id=key,date=date or '',src='/api/upload-media/'+ident+'/full',awaitPeople=True)
            if need:
                photo['needPeople'] = need
            result[key] = (event,photo)
    return result


def snapshot(admin, rule=None, *, include_pending=False):
    if __package__:
        from .shared_edits import before_birth, person_key
    else:
        from shared_edits import before_birth, person_key
    settings = admin.store.site_settings()
    language = settings['site']['sourceLanguage']
    members = {m['id']: m for m in settings['members'] if m.get('kind') != 'pet'}
    aliases = {}
    for member in settings['members']:
        key = member['id'] if member['id'] in members else None
        for label in member['aliases'] + [member['name'].get(language) or next((v for v in member['name'].values() if v), '')]:
            alias = person_key(label)
            if aliases.setdefault(alias, key) != key:
                aliases[alias] = None  # shared aliases never provide a reference
    photos, files, calendar = {}, {}, {}
    birthdays = admin.store.birthdays()
    grown = getattr(admin.store, 'grown_ups', None)
    adults = grown() if callable(grown) else {}
    added = {}
    with closing(admin.store.connect()) as db:
        own = held_names.marked(db)
        for photo, member in admin.store.visible_approved_names(db):
            if member in members:
                added.setdefault(photo,set()).add(member)
    pictures = dict(admin.album_index())
    if include_pending:
        for key, (event,photo) in awaiting(admin, held=True).items():
            pictures.setdefault(key,(event,photo,False))
    for key, (event, photo, hidden) in sorted(pictures.items()):
        if hidden or not stills.is_still(photo):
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
        # A name that began as a suggestion of the album teaches it nothing, and the other name may be there only
        # because this one was. A face confirmed in Confirm people still counts (`saved`).
        if own.get(key, set()) & names:
            photos[key]['suggested'] = True
        # Only a day that the camera recorded can show how old a child is.
        if len(str(photo.get('date') or '')) >= 10 and photo.get('dateFrom') not in ('estimated', 'unknown', 'event'):
            photos[key]['month'] = month(photo['date']) or 0
    with closing(admin.store.connect()) as db:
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
        pets = {m['id']: i for i, m in enumerate(settings['members']) if m.get('kind') == 'pet'}
        saved, missing, conflicts = answers(db, photos, members, files, pets)
        if __package__:
            from .forget import refusals
        else:
            from forget import refusals
        blocked = refusals(db)
        for p in photos.keys() & blocked.keys():
            photos[p].update(names=[],named=False)
            if None in blocked[p]:
                missing.add(p)
    for p in missing | conflicts:
        del photos[p], files[p], calendar[p]
    data = dict(interface=2, photos=list(photos.values()), people=[dict(id=k, kind='member', born=month(birthdays.get(k), 12),
                                                                         **({'adultSince': adults[k]} if k in adults and k not in birthdays else {}))
                                                                         for k in sorted(members)],
                rule=rule or dict(version='review-2', score=.68, margin=.10, line=.40,
                                  wideReview=[.52, .20], calibrate=True), saved=saved, hints=[])
    payload = (EXAM, data, birthdays, blocked, calendar, [(p, s) for p, (_, s) in files.items()])
    key = hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()
    return Snapshot(key, data, files, len(missing), len(conflicts), birthdays, blocked, calendar, adults)
