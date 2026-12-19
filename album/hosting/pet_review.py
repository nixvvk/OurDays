"""Album-wide pet review. Only an administrator assigns names, never a similarity score."""
from collections import defaultdict
import hashlib
import json
import secrets

try:
    from .uploads import similarity, person_key
except ImportError:
    from uploads import similarity, person_key


def labels(db):
    row = db.execute("SELECT value FROM settings WHERE key='pet.labels'").fetchone()
    return json.loads(row[0]) if row else {}


def group(unknown, learned, prints):
    """Only compare pet candidates. Compare to the representative, avoiding chains of matches."""
    def close(a, b):
        if a not in prints or b not in prints:
            return False
        return similarity(prints[a], prints[b], max_hash_distance=6, max_colour_rms=20) is not None

    groups = []
    for key in sorted(unknown):
        names = {pet for other, pet in learned.items() if close(key, other)}
        hint = next(iter(names)) if len(names) == 1 else ''
        target = next((g for g in groups if g['hint'] == hint and close(key, g['ids'][0])), None)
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
    active = {k: p for k, (_, p, hidden) in admin.album_index().items() if not hidden}
    overlay = labels(db)
    sources, prints, rows, unknown, learned = {}, {}, {}, set(), {}
    found, waiting = set(), set()
    dates = {}
    if uploads:
        dates = dict(db.execute('SELECT id,created FROM upload_batches'))
        for i, batch, state, flag, privacy, document, fp in db.execute("""
            SELECT id,batch,status,json_extract(payload,'$.petFound'),json_extract(payload,'$.privacy'),
                   json_extract(payload,'$.document.suspected'),json_extract(payload,'$.fingerprint')
              FROM upload_files WHERE status='published' OR
                (status='similar' AND json_extract(payload,'$.petFound')=1)
              ORDER BY rowid"""):
            key = 'upload-' + i
            sources[key] = batch
            if state == 'similar':
                # Never turn pet labelling into a new route past the private or document queues.
                if privacy != 'clear' or document != 0:
                    continue
                waiting.add(key)
            if flag:
                found.add(key)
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
        if key not in found and not p.get('pet') and not names and key not in overlay:
            continue
        if key in waiting:
            thumb = '/api/admin/held-media/' + key[7:] + '/thumb'
        else:
            thumb = p.get('thumb') or p.get('preview') or p.get('src', '')
        manual = overlay.get(key, '')
        if manual in pets:
            names.add(manual)
        if not names:
            unknown.add(key)
        elif len(names) == 1 and key not in waiting:
            learned[key] = next(iter(names))
        rows[key] = dict(thumb=thumb, waiting=key in waiting, manual=manual, names=sorted(names))
    revision = hashlib.sha256(json.dumps([rows, pets], sort_keys=True).encode()).hexdigest()
    if payload is None:
        batches = defaultdict(lambda: dict(learned=0, waiting=0, unnamed=0))
        for key in rows:
            summary = batches[sources.get(key, '')]
            summary['learned'] += key in learned
            summary['waiting'] += key in waiting
            summary['unnamed'] += key in unknown
        prints = {k: json.loads(prints[k]) for k in rows if k in prints}
        if uploads:
            for k in rows.keys() - prints.keys():
                fp = db.execute('SELECT payload FROM photo_fingerprints WHERE id=?', (k,)).fetchone()
                if fp:
                    prints[k] = json.loads(fp[0])
        batches_by_time = sorted(batches, key=lambda b: (dates.get(b,''), b))
        return dict(revision=revision, photos=rows, pets=list(pets.values()),
                    imports=[dict(number=n, date=dates.get(b,'')[:10], **batches[b]) for n, b in enumerate(batches_by_time, 1)],
                    groups=group(unknown, learned, prints))
    if payload.get('revision') != revision:
        raise FileExistsError
    picked = payload.get('photos')
    action = payload.get('action')
    if (action not in ('name','remove') or not isinstance(picked, list) or not 1 <= len(picked) <= 200
            or any(not isinstance(k, str) or k not in rows for k in picked) or len(set(picked)) != len(picked)):
        raise ValueError('Invalid photo list')
    if action == 'remove':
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
    if members is not None:
        db.execute("INSERT OR REPLACE INTO settings VALUES('members',?,?)",
                   (json.dumps(members, ensure_ascii=False), stamp))
    db.execute("INSERT OR REPLACE INTO settings VALUES('pet.labels',?,?)", (json.dumps(overlay), stamp))
    db.execute('INSERT INTO admin_log(at,action,photo,event,kind,admin) VALUES(?,?,?,?,?,?)',
               (stamp, 'pet-'+action, '', '', str(len(picked)), getattr(admin.actor,'name','')))
    db.commit()
    if members is not None and uploads:
        uploads.set_members(members, config['site']['sourceLanguage'])
    return dict(ok=True, changed=len(picked))
