"""Metadata-only import checks. The request and opaque choices expire in memory."""
from collections import defaultdict, OrderedDict
from contextlib import closing, nullcontext
import hashlib
import json
import re
import secrets
import threading
import time

try:
    from .import_suggestions import Suggestions
    from .edit_rules import person_key
    from .upload_hints import clean_hints
except ImportError:
    from import_suggestions import Suggestions
    from edit_rules import person_key
    from upload_hints import clean_hints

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
    for sql in ('SELECT count(*),sum(undone) FROM import_operations',
                'SELECT id,revision FROM edits ORDER BY id',
                'SELECT photo FROM admin_purged ORDER BY photo',
                'SELECT id,length(payload) FROM upload_timeline ORDER BY id',
                'SELECT * FROM photo_dates ORDER BY source,photo',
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


def family(admin, proposed, assigned, db=None):
    live = admin.store.site_settings(db)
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
        admin.validate_members(live['members'] + additions, db=db)
    return ids, live


def candidates(admin, db, source, library):
    events = admin.store.events(db)
    admin.store.confirmed_names(events, db)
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
    for raw, in db.execute('SELECT links FROM import_operations WHERE undone=0 AND source=? AND library=?',(source,library)):
        for asset, rev, target, sha in json.loads(raw):
            if target in exact.get(sha, ()):
                links[asset].add((rev,target))
    rejected = set(db.execute("SELECT photo,member FROM person_exclusion"))
    rejected.update(db.execute("SELECT photo,member FROM person_choice WHERE action NOT IN ('confirm','pet')"))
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
    ids, live = family(admin, body.get('newMembers', []), assigned, db=db)
    aliases = {person_key(a):m['id'] for m in live['members'] for a in m['aliases']}
    visible, exact, links, rejected = candidates(admin, db, body['source'], body['library'])
    births = admin.store.birthdays(db)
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
        targets[i] = (target, hint['rev'], row.get('sha'))
    return results, targets


class Checks:
    def __init__(self, admin):
        self.admin = admin
        self.lock = threading.Lock()
        self.pages = OrderedDict()
        self.suggestions = Suggestions(admin)
        self.people = dict      # apps_port.py says here whether the apps can use a code

    def info(self, secure=True):
        with closing(self.admin.store.connect()) as db:
            if not secure:
                return dict(scope(db), suggestMembers=True, **self.people())
            return dict(scope(db), **self.people(), createMembers=True, update=1, updateModes=['names','exact'], pageSize=LIMIT, catalogRevision=revision(db))

    def app_info(self, uploads, secure, primary_name):
        store = self.admin.store
        live = store.site_settings()
        source = live['site']['sourceLanguage']
        extra = self.info(secure=secure)
        members = [dict(id=m['id'], name=primary_name(m['name'], source),
                        aliases=m['aliases'], kind=m.get('kind', 'person'), group=m['group'])
                   for m in live['members']]
        reader = getattr(uploads.processing_handlers.get('faces'), 'reader', None)
        return {
            **extra, **uploads.videos.info(), **store.import_dates(),
            'contract': 2, 'knownDetails': True, 'recordsSenders': True,
            'backgroundImport': bool(uploads.finish_in_background),
            'processingProgress': bool(uploads.finish_in_background),
            'scans': True, 'petScanReview': True, 'unlabelledImport': True,
            'minimumMembers': True, 'fileTime': True,
            'faceReader': bool(reader and uploads.screening and not getattr(store, 'recognition_block', None)),
            'album': live['site']['title'][source], 'members': members,
        }

    def offer(self, body):
        require(isinstance(body, dict) and set(body) == {'albumId', 'generation', 'entries'})
        with closing(self.admin.store.connect()) as db:
            check_scope(db, body)
            return self.suggestions.offer(body['entries'], scope(db))

    def pending(self, body=None):
        with closing(self.admin.store.connect()) as db:
            current = scope(db)
        if body is None:
            return self.suggestions.current(current)
        return self.suggestions.accept(body, current)

    def add_members(self, body):
        """Append once per library card, even if the importer missed the reply."""
        require(set(body) == {'albumId', 'generation', 'members'})
        requested = body['members']
        require(isinstance(requested, list) and 1 <= len(requested) <= 40)
        admin = self.admin
        with admin.people.lock:
            with closing(admin.store.connect()) as db:
                check_scope(db, body)
            live = admin.store.site_settings()
            language = live['site']['sourceLanguage']
            existing = {m['id']: m for m in live['members']}
            added, ids = [], []
            for item in requested:
                require(isinstance(item, dict) and set(item) == {'sourceKey', 'name', 'kind', 'group'})
                require(matches(item['sourceKey'], r'[a-f0-9]{64}'))
                require(isinstance(item['name'], str) and isinstance(item['group'], str))
                require(item['kind'] in ('person', 'pet'))
                # An opaque, album-specific ID keeps raw library keys out of the database and log.
                key = (body['albumId'] + ':' + item['sourceKey']).encode()
                code = 'member-' + hashlib.sha256(key).hexdigest()[:24]
                require(code not in ids)
                ids.append(code)
                prior = existing.get(code)
                if prior:
                    # Family can rename or regroup this member between attempts.
                    if prior.get('kind', 'person') != item['kind']:
                        raise FileExistsError()
                else:
                    added.append(dict(id=code, name={language: item['name']},
                                      kind=item['kind'], group=item['group']))
            if added:
                # The normal Family transaction validates all names, aliases, kinds,
                # groups and limits before writing anything. It also logs the additions.
                saved = admin.save_members([*live['members'], *added])
                existing = {m['id']: m for m in saved['members']}
            def public(member):
                return dict(id=member['id'], name=member['name'].get(language) or next((v for v in member['name'].values() if v), ''), group=member['group'],
                            kind=member.get('kind', 'person'), aliases=member['aliases'])
            return {'members': [public(existing[code]) for code in ids]}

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

    def change(self, session, verb, payload):
        admin = self.admin
        store = admin.store
        required = {'albumId','generation'}
        if verb != 'history':
            required.add('operation')
            require(matches(payload.get('operation'), r'[a-zA-Z0-9._-]{1,120}'))
        if verb == 'apply':
            required.update(('token','refs'))
            refs = payload.get('refs')
            require(matches(payload.get('token'), r'[a-zA-Z0-9_-]{1,100}'))
            require(isinstance(refs,list) and 0 < len(refs) <= LIMIT)
            require(all(matches(r, r'[a-zA-Z0-9_-]{1,100}') for r in refs) and len(set(refs)) == len(refs))
        require(set(payload) == required)
        upload_guard = store.uploads.lock if verb == 'apply' and getattr(store, 'uploads', None) else nullcontext()
        with admin.people.lock, upload_guard, closing(store.connect()) as db:
            if verb == 'history':
                check_scope(db, payload)
                name = admin.accounts.who(session)
                if name is None:
                    raise PermissionError()
                # Account creation separates a reused account name from its predecessor.
                account = db.execute('SELECT created_at FROM admins WHERE key=?',(person_key(name),)).fetchone()
                if name and not account:
                    raise PermissionError()
                actor = json.dumps([name,account])
                entries = db.execute("""SELECT receipt,undone,actor FROM import_operations
                    WHERE generation=? ORDER BY rowid DESC LIMIT 50""", (payload['generation'],))
                operations = []
                for raw, undone, owner in entries:
                    receipt = json.loads(raw)
                    if owner != actor:
                        # Enough to locate and undo an old approval without exposing source refs.
                        receipt = {k:receipt[k] for k in ('operation','photos','names','links')}
                    operations.append(dict(receipt, undone=bool(undone)))
                return {'operations':operations}
            key = (payload['generation'],payload['operation'])
            digest = hashlib.sha256(json.dumps(payload,sort_keys=True).encode()).hexdigest()
            if verb == 'undo':
                with db:
                    db.execute('BEGIN IMMEDIATE')
                    check_scope(db, payload)
                    name = admin.accounts.who(session)
                    if name is None:
                        raise PermissionError()
                    account = db.execute('SELECT created_at FROM admins WHERE key=?',(person_key(name),)).fetchone()
                    if name and not account:
                        raise PermissionError()
                    saved = db.execute("""SELECT actor,digest,receipt,undone FROM import_operations
                                          WHERE generation=? AND operation=?""",key).fetchone()
                    if not saved:
                        raise FileExistsError()
                    db.execute("""UPDATE import_operations SET undone=1,names='[]',links='[]'
                                  WHERE generation=? AND operation=?""",key)
                    receipt = json.loads(saved[2])
                    return {'undone':True,**{k:0 if saved[3] else receipt[k] for k in ('names','links')}}
            with db:
                db.execute('BEGIN IMMEDIATE')
                check_scope(db, payload)
                name = admin.accounts.who(session)
                if name is None:
                    raise PermissionError()
                account = db.execute('SELECT created_at FROM admins WHERE key=?',(person_key(name),)).fetchone()
                if name and not account:
                    raise PermissionError()
                actor = json.dumps([name,account])
                saved = db.execute("""SELECT actor,digest,receipt,undone FROM import_operations
                                      WHERE generation=? AND operation=?""",key).fetchone()
                if saved:
                    if saved[0] != actor or saved[1] != digest:
                        raise FileExistsError()
                    receipt = json.loads(saved[2])
                    return dict(receipt,undone=True) if saved[3] else receipt
                prepared = self.prepare_page(db, session, payload)
                receipt, members = self.commit_page(db, session, actor, digest, payload, prepared)
            if members:
                store.uploads.set_members(*members)
            return receipt

    def prepare_page(self, db, session, payload):
        with self.lock:
            page = self.pages.get(payload['token'])
        if not page or page[0] <= time.monotonic() or page[1] != hashlib.sha256(session.encode()).digest():
            raise FileExistsError()
        _, _, body, assigned, refs, results, targets = page
        if not set(payload['refs']) <= refs.keys():
            raise FileExistsError()
        try:
            fresh = compare(self.admin,db,body,assigned.copy())
        except ValueError:
            raise FileExistsError() from None
        if fresh != (results, targets):
            raise FileExistsError()
        names, links, photos, used = set(), [], set(), set()
        for ref in payload['refs']:
            i = refs[ref]
            target, rev, sha = targets[i]
            photos.add(target)
            for m in results[i]['members']:
                names.add((target,assigned.get(m,m)))
                used.add(m)
            if results[i]['link']:
                links.append((body['photos'][i]['id'],rev,target,sha))
        created = [dict(m,id=assigned[m['ref']]) for m in body.get('newMembers',[]) if m['ref'] in used]
        members = None
        if created:
            live = self.admin.store.site_settings(db)
            language = live['site']['sourceLanguage']
            new = [{'id':m['id'],'kind':m['kind'],'name':{language:m['name']}} for m in created]
            clean = self.admin.validate_members(live['members']+new, db=db)[-1]
            members = clean, language
        return page, body, names, links, photos, created, members

    def commit_page(self, db, session, actor, digest, payload, prepared):
        page, body, names, links, photos, created, members = prepared
        if revision(db) != body['catalogRevision']:
            raise FileExistsError()
        if members:
            db.execute("INSERT OR REPLACE INTO settings VALUES('members',?,datetime('now'))",(json.dumps(members[0]),))
        if self.admin.accounts.who(session) is None or page[0] <= time.monotonic():
            raise FileExistsError()
        receipt = dict(operation=payload['operation'],photos=len(photos),names=len(names),links=len(links),created=created)
        db.execute("""INSERT INTO import_operations
            (generation,operation,actor,digest,receipt,source,library,names,links)
            VALUES(?,?,?,?,?,?,?,?,?)""",(payload['generation'],payload['operation'],actor,digest,json.dumps(receipt),
                                         body['source'],body['library'],json.dumps(sorted(names)),json.dumps(links)))
        return receipt, members
