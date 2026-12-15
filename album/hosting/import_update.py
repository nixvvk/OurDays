"""Metadata-only import checks. The request and opaque choices expire in memory."""
from collections import defaultdict, OrderedDict
from contextlib import closing
import hashlib
import json
import re
import secrets
import threading
import time

try:
    from .uploads import clean_hints, person_key
except ImportError:
    from uploads import clean_hints, person_key

LIMIT = 2000
LIFETIME = 1800


def require(ok):
    if not ok:
        raise ValueError('Invalid request')


def matches(value, pattern):
    return isinstance(value, str) and re.fullmatch(pattern, value)


def scope(db):
    settings = dict(db.execute("SELECT key,value FROM settings WHERE key IN ('albumId','generation')"))
    return {'albumId': json.loads(settings['albumId']), 'generation': json.loads(settings.get('generation', '0'))}


def revision(db):
    # A compact value safe to round-trip through JavaScript. Application must
    # still freshly check every selected target and dispute, even on a match.
    digest = hashlib.blake2b(digest_size=6)
    for sql in ('SELECT id,revision FROM edits ORDER BY id',
                'SELECT photo FROM admin_purged ORDER BY photo',
                'SELECT id,length(payload) FROM upload_events ORDER BY id',
                'SELECT member,born FROM person_birthday ORDER BY member',
                "SELECT value FROM settings WHERE key='members'",
                'SELECT face,batch FROM person_choice ORDER BY face',
                'SELECT face,member FROM person_exclusion ORDER BY face,member'):
        digest.update(json.dumps(db.execute(sql).fetchall()).encode())
    return int.from_bytes(digest.digest(), 'big')


def check_scope(db, body):
    require(isinstance(body.get('albumId'), str) and type(body.get('generation')) is int)
    if scope(db) != {key: body[key] for key in ('albumId', 'generation')}:
        raise FileExistsError()


def family(admin, proposed, assigned):
    live = admin.store.site_settings()
    language = live['site']['sourceLanguage']
    ids = {m['id'] for m in live['members']}
    require(isinstance(proposed, list) and len(proposed) <= 40)
    additions = []
    for m in proposed:
        require(isinstance(m, dict) and set(m) == {'ref', 'name', 'kind'})
        require(isinstance(m['name'], str) and m['kind'] in ('person', 'pet'))
        ref = m['ref']
        require(matches(ref, r'[A-Za-z0-9_-]{1,100}') and ref not in ids)
        ids.add(ref)
        ident = assigned.setdefault(ref, 'person-' + secrets.token_hex(10))
        additions.append({'id':ident, 'name':{language:m['name']}, 'kind':m['kind']})
    if additions:
        admin.validate_members(live['members'] + additions)
    return ids, live


def candidates(admin, db, source, library):
    events = admin.store.events()
    admin.store.confirmed_names(events)
    hidden = admin.store.purged(db)
    for event in events:
        hidden.update(event.get('hiddenPhotos', []))
    visible = {p['id']:p for e in events if not e.get('deleted') for p in e['photos'] if p['id'] not in hidden}
    exact, links = defaultdict(set), defaultdict(set)
    # A hint alone is not a receipt. Only the original, finished, published
    # upload can establish the link, and only while visible in the album.
    for file, sha, asset, rev, kind, lib in db.execute("""
        SELECT f.id,f.sha,h.asset,h.rev,json_extract(b.payload,'$.import.source'),
               json_extract(b.payload,'$.import.library')
        FROM upload_files f JOIN upload_batches b ON b.id=f.batch
        LEFT JOIN upload_hints h ON h.file=f.id WHERE f.status='published' AND b.published=1"""):
        target = 'upload-' + file
        if target not in visible or not matches(sha, r'[0-9a-f]{64}'):
            continue
        exact[sha].add(target)
        if (kind, lib) == (source, library) and asset and rev:
            links[asset].add((rev, target))
    rejected = set(db.execute("SELECT photo,member FROM person_exclusion"))
    rejected.update(db.execute("SELECT photo,member FROM person_choice WHERE action != 'confirm'"))
    return visible, exact, links, rejected


def compare(admin, db, body, assigned):
    check_scope(db, body)
    require(set(body) <= {'albumId','generation','catalogRevision','source','library','photos','newMembers'})
    require(type(body.get('catalogRevision')) is int)
    if revision(db) != body['catalogRevision']:
        raise FileExistsError()
    require(matches(body.get('source'), r'[a-z][a-z0-9-]{0,30}'))
    require(matches(body.get('library'), r'[A-Za-z0-9._:-]{1,100}'))
    rows = body.get('photos')
    require(isinstance(rows, list) and 0 < len(rows) <= LIMIT)
    ids, live = family(admin, body.get('newMembers', []), assigned)
    aliases = {person_key(a):m['id'] for m in live['members'] for a in m['aliases']}
    visible, exact, links, rejected = candidates(admin, db, body['source'], body['library'])
    births = admin.store.birthdays()
    seen, results, targets = set(), [], {}
    for i, row in enumerate(rows):
        require(isinstance(row, dict) and set(row) <= {'id','rev','members','sha'})
        require(isinstance(row.get('rev'), str) and row['rev'] and matches(row.get('id'), r'[\x21-\x7e]{1,200}'))
        hint = clean_hints(row['id'], row['rev'])
        require(row['id'] not in seen)
        seen.add(row['id'])
        wanted = row.get('members')
        require(isinstance(wanted, list) and all(isinstance(m, str) and m in ids for m in wanted))
        require(len(set(wanted)) == len(wanted))
        if 'sha' in row:
            require(matches(row['sha'], r'[0-9a-f]{64}'))
        entry = {'index':i, 'status':'unverified'}
        results.append(entry)
        source = links.get(row['id'], set())
        matched = exact.get(row.get('sha'), set())
        if not source and not matched:
            continue
        entry['status'] = 'review'
        if len(source) > 1 or len(matched) > 1:
            continue
        if source:
            rev, target = next(iter(source))
            if rev != hint['rev'] or ('sha' in row and target not in matched):
                continue
        else:
            target = next(iter(matched))
        try:
            admin.store.uploads.media(target.removeprefix('upload-'), 'full')
        except LookupError:
            entry['status'] = 'unverified'
            continue
        photo = visible[target]
        names = {aliases.get(person_key(a)) for a in photo.get('people', []) + photo.get('selections', [])}
        missing = [m for m in wanted if m not in names]
        veto = admin.before_birth(photo, births)
        if any(m in veto or (target, m) in rejected for m in missing):
            continue
        if not missing and source:
            entry['status'] = 'unchanged'
            continue
        entry.update(status='add', members=missing, link=not source)
        targets[i] = (target, hint['rev'])
    return results, targets


class Checks:
    def __init__(self, admin):
        self.admin = admin
        self.lock = threading.Lock()
        self.pages = OrderedDict()

    def info(self):
        with closing(self.admin.store.connect()) as db:
            return dict(scope(db), updateModes=['names','exact'], pageSize=LIMIT, catalogRevision=revision(db))

    def preview(self, session, body):
        assigned = {}
        with closing(self.admin.store.connect()) as db:
            results, targets = compare(self.admin, db, body, assigned)
            if revision(db) != body['catalogRevision']:
                raise FileExistsError()
        token = secrets.token_urlsafe(32)
        refs = {secrets.token_urlsafe(16):i for i in targets}
        with self.lock:
            while self.pages and (len(self.pages) >= 16 or next(iter(self.pages.values()))[0] <= time.monotonic()):
                self.pages.popitem(last=False)
            self.pages[token] = (time.monotonic()+LIFETIME, hashlib.sha256(session.encode()).digest(),
                                 body, assigned, refs, results, targets)
        output = [dict(row) for row in results]
        for ref, i in refs.items():
            output[i]['ref'] = ref
        return {'token':token, 'lifetime':LIFETIME, 'results':output}
