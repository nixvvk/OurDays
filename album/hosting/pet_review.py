"""Album-wide pet review. Only an administrator assigns names, never a similarity score."""
from collections import defaultdict
from contextlib import closing
import sqlite3
import threading
import hashlib
import json
import secrets

try:
    from .edit_rules import person_key
    from .photo_prints import similarity
except ImportError:
    from edit_rules import person_key
    from photo_prints import similarity


class Backfill:
    """One explicit, resumable pass over eligible uploads. No changes to album or review decisions."""

    def __init__(self, admin):
        self.admin = admin
        self.lock = threading.Lock()
        self.progress = dict(state='idle', total=0, checked=0, saved=0, candidates=0, errors=0)

    def reader(self):
        reader = getattr(getattr(self.admin.store, 'uploads', None), 'screening', None)
        return reader if callable(getattr(reader, 'check', None)) else None

    def request(self, body):
        with self.lock:
            reader = self.reader()
            active = self.progress['state'] in ('running', 'stopping')
            if body == {'action':'stop'}:
                if active:
                    self.progress['state'] = 'stopping'
            elif body is not None:
                if body != {'action':'start', 'confirmed':True} or body.get('confirmed') is not True or not reader:
                    raise ValueError('Invalid request')
                if active:
                    raise FileExistsError
                self.progress = dict(state='running', total=0, checked=0, saved=0, candidates=0, errors=0)
                threading.Thread(target=self.run, args=(reader,), daemon=True, name='pet-evidence').start()
            return dict(self.progress, available=reader is not None)

    def candidates(self, db):
        visible = self.admin.album_index()
        ids = db.execute("""SELECT f.id FROM upload_files f LEFT JOIN pet_visual v ON v.file=f.id
                            WHERE v.file IS NULL AND f.status='published'
                            AND json_extract(f.payload,'$.privacy')='clear'
                            AND json_extract(f.payload,'$.document.suspected')=0 ORDER BY f.rowid""")
        return {key:visible[key][1] for (i,) in ids if (key:='upload-'+i) in visible and not visible[key][2]}

    def still_eligible(self, db, key):
        # A writer may have hidden a photo or changed its admission during inference.
        # The admin caches visibility, so unrelated jobs do not reload the whole album.
        self.admin.hidden_ids()
        return key in self.admin.live_photos and db.execute("""
            SELECT 1 FROM upload_files f LEFT JOIN pet_visual v ON v.file=f.id
            WHERE f.id=? AND v.file IS NULL AND f.status='published'
            AND json_extract(f.payload,'$.privacy')='clear'
            AND json_extract(f.payload,'$.document.suspected')=0""",(key[7:],)).fetchone()

    def run(self, reader):
        final = 'failed'
        try:
            with closing(self.admin.store.connect()) as db:
                snapshot = db.execute('PRAGMA data_version').fetchone()
                photos = self.candidates(db)
                with self.lock:
                    self.progress['total'] = len(photos)
                failures = 0
                for key, photo in photos.items():
                    if self.stopping(reader):
                        final = 'stopped'
                        return
                    saved = error = candidate = 0
                    try:
                        version = db.execute('PRAGMA data_version').fetchone()
                        if version == snapshot or self.still_eligible(db, key):
                            verdict = reader.check(self.admin.file_of(photo, 'full'))
                            if verdict == ('clear','clear'):
                                evidence = getattr(verdict, 'pet', None)
                                if evidence is None:
                                    final = 'updateReader'
                                    return
                                if self.stopping(reader):
                                    final = 'stopped'
                                    return
                                # A concurrent hide or delete wins. Never replace a dismissal.
                                current = db.execute('PRAGMA data_version').fetchone()
                                if current == version or self.still_eligible(db, key):
                                    with db:
                                        db.execute('BEGIN IMMEDIATE')
                                        if current == db.execute('PRAGMA data_version').fetchone():
                                            saved = db.execute('INSERT OR IGNORE INTO pet_visual VALUES(?,?,?)',
                                                               (key[7:], *evidence)).rowcount
                                            candidate = saved and evidence[0]
                            elif verdict in ('clear','hold','document','screenshot'):
                                final = 'updateReader'
                                return
                            elif not isinstance(verdict, tuple):
                                raise RuntimeError('No local scores')
                        failures = 0
                    except (OSError, ValueError, LookupError, RuntimeError, sqlite3.Error):
                        error = 1
                        failures += 1
                    with self.lock:
                        self.progress['checked'] += 1
                        self.progress['saved'] += saved
                        self.progress['candidates'] += candidate
                        self.progress['errors'] += error
                    if failures >= 5:
                        return
                final = 'failed' if photos and self.progress['errors'] == len(photos) else 'done'
        except (OSError, ValueError, LookupError, RuntimeError, sqlite3.Error):
            pass
        finally:
            with self.lock:
                self.progress['state'] = final

    def stopping(self, reader):
        with self.lock:
            return self.progress['state'] == 'stopping' or reader is not self.reader()


def labels(db):
    row = db.execute("SELECT value FROM settings WHERE key='pet.labels'").fetchone()
    return json.loads(row[0]) if row else {}


def not_ours(db):
    """Photos of animals the family said are not their pets. Kept apart from pet.labels, which only names family pets."""
    row = db.execute("SELECT value FROM settings WHERE key='pet.notOurs'").fetchone()
    return set(json.loads(row[0])) if row else set()


def group(unknown, learned, prints, visual=None):
    """Compare to a representative only. Never assign a pet by similarity."""
    vectors = {}
    for key, raw in (visual or {}).items():
        if isinstance(raw,bytes) and len(raw)==512:
            values = tuple(n-128 for n in raw)
            length = sum(n*n for n in values)**.5
            if length:
                vectors[key] = (values,length)

    def close(a,b):
        if a in prints and b in prints:
            if similarity(prints[a], prints[b], max_hash_distance=6, max_colour_rms=20) is not None:
                return True
        if a not in vectors or b not in vectors:
            return False
        x,s = vectors[a]
        y,t = vectors[b]
        return sum(m*n for m,n in zip(x,y)) >= .86*s*t

    groups = []
    # Bound comparisons even when a family has thousands of photos of one pet.
    examples = defaultdict(list)
    for key, pet in sorted(learned.items()):
        if len(examples[pet])<32:
            examples[pet].append(key)
    for key in sorted(unknown):
        names = {pet for pet, keys in examples.items() if any(close(key, k) for k in keys)}
        hint = next(iter(names)) if len(names) == 1 else ''
        target = next((g for g in reversed(groups[-64:]) if g['hint']==hint and len(g['ids'])<100
                       and close(key, g['ids'][0])), None)
        if target is None:
            target = dict(hint=hint, ids=[])
            groups.append(target)
        target['ids'].append(key)
    return sorted(groups, key=lambda g: (-len(g['ids']), g['ids'][0]))


def review(admin, db, payload, stamp):
    store = admin.store
    uploads = getattr(store, 'uploads', None)
    version = db.execute('PRAGMA data_version').fetchone()
    members = None
    config = store.site_settings()
    pets = {m['id']: m for m in config['members'] if m.get('kind') == 'pet'}
    aliases = {person_key(a): k for k, m in pets.items() for a in m['aliases']}
    index = admin.album_index()
    active = {k: p for k, (_, p, hidden) in index.items() if not hidden}
    places = {k: p.get('place') or e.get('place', '') for k, (e, p, hidden) in index.items() if not hidden}
    overlay = labels(db)
    strangers = not_ours(db)
    sources, prints, rows, unknown, learned = {}, {}, {}, set(), {}
    found, waiting, held_dates = set(), set(), {}
    detected, ignored = set(), set()
    dates = {}
    if uploads:
        dates = dict(db.execute('SELECT id,created FROM upload_batches'))
        for i, batch, state, flag, privacy, document, fp, candidate, taken in db.execute("""
            SELECT f.id,batch,status,json_extract(payload,'$.petFound'),json_extract(payload,'$.privacy'),
                   json_extract(payload,'$.document.suspected'),json_extract(payload,'$.fingerprint'),v.candidate,
                   json_extract(payload,'$.date')
              FROM upload_files f LEFT JOIN pet_visual v ON v.file=f.id WHERE status='published' OR
                (status='similar' AND (json_extract(payload,'$.petFound')=1 OR v.candidate IN (1,-1)))
              ORDER BY f.rowid"""):
            key = 'upload-' + i
            sources[key] = batch
            if state == 'similar':
                # Never turn pet labelling into a new route past the private or document queues.
                if privacy != 'clear' or document != 0:
                    continue
                waiting.add(key)
                # A photo still waiting is not in an event yet: its date comes from the upload.
                held_dates[key] = taken or ''
            if flag:
                found.add(key)
            elif candidate in (1,-1) and privacy=='clear' and document==0:
                detected.add(key)
                if candidate==-1:
                    ignored.add(key)
            if fp and payload is None and (key in active or key in waiting):
                prints[key] = fp
    confirmed = defaultdict(set)
    if not getattr(store, 'recognition_block', None):
        for photo, member in db.execute("SELECT photo,member FROM person_choice WHERE action='pet'"):
            if member in pets:
                confirmed[photo].add(member)
    for photo, member in store.visible_approved_names(db):
        if member in pets:
            confirmed[photo].add(member)
    for key in sorted(set(active) | waiting):
        p = active.get(key, {})
        names = {aliases.get(person_key(a)) for a in p.get('people', []) + p.get('selections', [])}
        names.discard(None)
        names.update(confirmed[key])
        if key not in found and key not in detected and not p.get('pet') and not names and key not in overlay and key not in strangers:
            continue
        if key in waiting:
            thumb = '/api/admin/held-media/' + key[7:] + '/thumb'
        else:
            thumb = p.get('thumb') or p.get('preview') or p.get('src', '')
        manual = overlay.get(key, '')
        if manual in pets:
            names.add(manual)
        suggested = key in detected and not names and not p.get('pet')
        skipped = suggested and key in ignored
        stranger = key in strangers and not names
        if not names and not skipped and not stranger:
            unknown.add(key)
        elif len(names) == 1 and key not in waiting:
            learned[key] = next(iter(names))
        rows[key] = dict(thumb=thumb, full=thumb.rsplit('/',1)[0]+'/full' if key in waiting else ('/api/admin/media/'+key+'/full'),
                         waiting=key in waiting, manual=manual, names=sorted(names),
                         date=str(p.get('date') or held_dates.get(key, '')), place=places.get(key, ''),
                         **({'datePrecision': p['datePrecision']} if p.get('datePrecision') else {}),
                         suggested=suggested, skipped=skipped, notOurs=stranger)
    # Let an admin explicitly release labels that can no longer be edited on a tile.
    # Return counts only. The revision covers the precise set, including unavailable photos.
    unavailable = defaultdict(list)
    for key in overlay.keys() - rows.keys():
        unavailable[overlay[key]].append(key)
    revision = hashlib.sha256(json.dumps([rows, pets, overlay, sorted(strangers)], sort_keys=True).encode()).hexdigest()
    if payload is None:
        batches = defaultdict(lambda: dict(learned=0, waiting=0, unnamed=0))
        for key in rows:
            summary = batches[sources.get(key, '')]
            summary['learned'] += key in learned
            summary['waiting'] += key in waiting
            summary['unnamed'] += key in unknown
        prints = {k: json.loads(prints[k]) for k in rows if k in prints}
        visual = {}
        if uploads:
            for k in unknown | learned.keys():
                vector = db.execute('SELECT vector FROM pet_visual WHERE file=?',(k.removeprefix('upload-'),)).fetchone()
                if vector:
                    visual[k] = vector[0]
            for k in rows.keys() - prints.keys():
                fp = db.execute('SELECT payload FROM photo_fingerprints WHERE id=?', (k,)).fetchone()
                if fp:
                    prints[k] = json.loads(fp[0])
        batches_by_time = sorted(batches, key=lambda b: (dates.get(b,''), b))
        return dict(revision=revision, photos=rows, pets=list(pets.values()),
                    unavailable={m:len(keys) for m,keys in unavailable.items()},
                    imports=[dict(number=n, date=dates.get(b,'')[:10], **batches[b]) for n, b in enumerate(batches_by_time, 1)],
                    groups=group(unknown, learned, prints, visual))
    if payload.get('revision') != revision:
        raise FileExistsError
    picked = payload.get('photos')
    action = payload.get('action')
    if action == 'clearUnavailable':
        member = payload.get('member')
        if not isinstance(member,str) or picked is not None or not unavailable.get(member):
            raise ValueError('Invalid pet')
        picked = unavailable[member]
    elif (action not in ('name','remove','skip','restore','notOurs','ours') or not isinstance(picked, list) or not 1 <= len(picked) <= 200
            or any(not isinstance(k, str) or k not in rows for k in picked) or len(set(picked)) != len(picked)):
        raise ValueError('Invalid photo list')
    if action in ('skip','restore'):
        if any(not rows[k]['suggested'] or rows[k]['skipped']!=(action=='restore') for k in picked):
            raise FileExistsError
    elif action == 'notOurs':
        if not unknown.issuperset(picked):
            raise FileExistsError
        strangers.update(picked)
    elif action == 'ours':
        if any(not rows[k]['notOurs'] for k in picked):
            raise FileExistsError
        strangers.difference_update(picked)
    elif action in ('remove','clearUnavailable'):
        if any(k not in overlay for k in picked):
            raise FileExistsError
        for k in picked:
            del overlay[k]
    else:
        if not unknown.issuperset(picked):
            raise FileExistsError
        member = payload.get('member', '')
        name = payload.get('name', '')
        if not isinstance(member, str) or not isinstance(name, str) or bool(member) == bool(name.strip()):
            raise ValueError('Invalid name')
        if name.strip():
            member = 'pet-' + secrets.token_hex(6)
            new = dict(id=member, kind='pet', group='pets', aliases=[],
                       name={config['site']['sourceLanguage']:name.strip()})
            members = admin.validate_members([*config['members'], new])[-1]
        elif member not in pets:
            raise ValueError('Invalid name')
        overlay.update(dict.fromkeys(picked, member))
    db.execute('BEGIN IMMEDIATE')
    if version != db.execute('PRAGMA data_version').fetchone():
        raise FileExistsError
    if action in ('skip','restore'):
        db.executemany('UPDATE pet_visual SET candidate=? WHERE file=?',
                       [(-1 if action=='skip' else 1,k[7:]) for k in picked])
    if members is not None:
        db.execute("INSERT OR REPLACE INTO settings VALUES('members',?,?)",
                   (json.dumps(members, ensure_ascii=False), stamp))
    if action in ('notOurs','ours'):
        db.execute("INSERT OR REPLACE INTO settings VALUES('pet.notOurs',?,?)", (json.dumps(sorted(strangers)), stamp))
    else:
        db.execute("INSERT OR REPLACE INTO settings VALUES('pet.labels',?,?)", (json.dumps(overlay), stamp))
    db.execute('INSERT INTO admin_log(at,action,photo,event,kind,admin) VALUES(?,?,?,?,?,?)',
               (stamp, 'pet-'+action, '', '', str(len(picked)), getattr(admin.actor,'name','')))
    db.commit()
    if members is not None and uploads:
        uploads.set_members(members, config['site']['sourceLanguage'])
    return dict(ok=True, changed=len(picked))
