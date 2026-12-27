"""Immutable review generations. Only the small pointer update runs in the queue transaction."""
from contextlib import closing
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
import re
import secrets
import sqlite3

try:
    from .people_input import stamp
    from .processing import FaceRevisionChanged
except ImportError:
    from people_input import stamp
    from processing import FaceRevisionChanged

VERSION = 'review-interface-2'


def migrate(db):
    db.execute('''CREATE TABLE people_generation(id INTEGER PRIMARY KEY CHECK(id=1),
               revision INTEGER NOT NULL,ready INTEGER NOT NULL,active TEXT,previous TEXT)''')
    db.execute('INSERT INTO people_generation VALUES(1,0,-1,NULL,NULL)')
    observe(db)


PAYLOAD_FIELDS = {
    'edits': (('deleted', '0'), ('hiddenPhotos', "'[]'")),
    'upload_events': (('photos', "'[]'"), ('hiddenPhotos', "'[]'"), ('deleted', '0'),
                      ('datePrecision', "''"), ('start', "''"), ('end', "''")),
    'upload_folders': (('photos', "'[]'"), ('hiddenPhotos', "'[]'"), ('deleted', '0'),
                       ('datePrecision', "''"), ('start', "''"), ('end', "''")),
}


def payload_changed(before, after, fields):
    return ' OR '.join(
        f"coalesce(json_extract({before},'$.{key}'),{default})"
        f" IS NOT coalesce(json_extract({after},'$.{key}'),{default})"
        for key, default in fields
    )


def observe(db):
    # The upload store and the album can be initialized in either order.
    tables = {t for t, in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    if 'people_generation' not in tables:
        return
    existing = dict(db.execute("SELECT name,sql FROM sqlite_master WHERE type='trigger'"))

    def install(name, body):
        if existing.get(name) == f'CREATE TRIGGER {name} {body}':
            return
        if name in existing:
            db.execute(f'DROP TRIGGER IF EXISTS {name}')
        db.execute(f'CREATE TRIGGER IF NOT EXISTS {name} {body}')

    if 'upload_files' in tables:
        # Keep the existing revision guard around reads of pending imports.
        # Ordinary uploads do not invalidate a face pass.
        for op, aliases in [('INSERT',['NEW']), ('UPDATE',['OLD','NEW']), ('DELETE',['OLD'])]:
            changed = ' OR '.join(f"({a}.status IN ('similar','document') AND json_type({a}.payload,'$.awaitPeople')='true')"
                                  for a in aliases)
            install(f'plan_pending_{op}', f'AFTER {op} ON upload_files WHEN {changed}'
                    ' BEGIN UPDATE people_generation SET revision=revision+1; END')
    for table in ('person_choice','person_exclusion','person_birthday','person_grown_up','admin_purged','photo_hold',
                  'person_face','person_face_link','edits','upload_events','upload_folders',
                  'photo_dates','import_hidden','import_operations','settings','admin_log','person_rejected'):
        if table not in tables:
            continue
        fields = PAYLOAD_FIELDS.get(table)
        for op in ('INSERT','UPDATE','DELETE'):
            timing = 'AFTER'
            alias = 'OLD' if op == 'DELETE' else 'NEW'
            condition = ''
            if fields:
                if op == 'INSERT':
                    # REPLACE does not fire UPDATE or DELETE triggers on the default SQLite settings.
                    timing = 'BEFORE'
                    prior = f"coalesce((SELECT payload FROM {table} WHERE id=NEW.id),'{{}}')"
                    condition = f' WHEN {payload_changed(prior, "NEW.payload", fields)}'
                elif op == 'UPDATE':
                    condition = f" WHEN OLD.id IS NOT NEW.id OR {payload_changed('OLD.payload', 'NEW.payload', fields)}"
                else:
                    condition = f""" WHEN {payload_changed('OLD.payload', "'{}'", fields)}"""
            elif table == 'settings':
                condition = f" WHEN {alias}.key='members'"
            elif table == 'admin_log':
                condition = f" WHEN {alias}.action IN ('dates-apply','dates-undo')"
            install(f'plan_on_{table}_{op}', f'{timing} {op} ON {table}{condition}'
                    ' BEGIN UPDATE people_generation SET revision=revision+1; END')


def comparing(db):
    """Only unfinished work blocks every version of the input."""
    return db.execute("""SELECT 1 FROM processing_job WHERE module='faces'
                         AND state IN ('working','queued') LIMIT 1""").fetchone() is not None


def failed(db, version):
    """The latest failed comparison of this input, unless a newer one already succeeded."""
    row = db.execute("""SELECT f.id FROM processing_job f WHERE f.module='faces' AND f.state='failed'
                        AND f.version=? AND NOT EXISTS (SELECT 1 FROM processing_job d WHERE d.module='faces'
                        AND d.id>f.id AND d.state='done' AND d.version=f.version) ORDER BY f.id DESC LIMIT 1""",
                     (version,)).fetchone()
    return row[0] if row else None


def verified(db, uploads):
    """Only the live photo worker can vouch for a saved index after startup."""
    live = uploads.processing_handlers.get('faces')
    if not getattr(live, 'seen', None) or getattr(live.admin.store, 'recognition_block', None):
        return False
    row = db.execute('SELECT revision,active FROM people_generation WHERE ready=revision').fetchone()
    return bool(row and row[1] and tuple(row) == live.seen and live.people.path.is_file()
                and not live.people.path.is_symlink() and not comparing(db) and not failed(db, live.verified_version))


def revision(db):
    return db.execute('SELECT revision FROM people_generation').fetchone()[0]


def filename(database, token):
    if not re.fullmatch('[a-f0-9]{32}', token):
        raise ValueError
    return Path(str(database)+'.people-v2-'+token+'.sqlite3')


@dataclass(frozen=True)
class Generation:
    token: str
    path: Path
    revision: int
    signature: tuple

    def before_write(self):
        stat = self.path.stat()
        if self.path.is_symlink() or stat.st_nlink != 1 or self.signature != (stat.st_size, stat.st_mtime_ns):
            raise FileExistsError

    def __call__(self, db):
        if not db.execute('''UPDATE people_generation SET previous=active,active=?,ready=revision
                             WHERE revision=?''', (self.token,self.revision)).rowcount:
            raise FaceRevisionChanged


def prepare(database, readings, source, output, expected):
    if output['names'] or readings.is_symlink():
        raise ValueError
    token = secrets.token_hex(16)
    path = filename(database, token)
    path.touch(mode=0o600, exist_ok=False)
    try:
        with closing(sqlite3.connect(path)) as db, db:
            build(db, database, readings, source, output, token)
        if any(stamp(f) != rev for f, rev in source.files.values()):
            raise FileExistsError
        stat = path.stat()
        return Generation(token,path,expected,(stat.st_size,stat.st_mtime_ns))
    except BaseException:
        path.unlink(missing_ok=True)
        raise


def build(db, database, readings, source, output, token):
    with closing(sqlite3.connect(Path(database).absolute().as_uri()+'?mode=ro', uri=True)) as store:
        saved = {}
        for face, key in store.execute('SELECT face,saved FROM person_face_link WHERE saved IS NOT NULL'):
            saved.setdefault(key,face)
    db.executescript("""
        PRAGMA foreign_keys=ON;
        CREATE TABLE meta(version,generation);
        CREATE TABLE image(photo TEXT PRIMARY KEY,stamp,detections);
        CREATE TABLE face(id INTEGER PRIMARY KEY,photo REFERENCES image(photo) ON DELETE CASCADE,
                          x,y,w,h,strong,vector,cluster,sample,uncertain,eligible,example);
        CREATE INDEX by_picture ON face(photo);
        CREATE TABLE edge(query REFERENCES face(id) ON DELETE CASCADE,
                          ref REFERENCES face(id) ON DELETE CASCADE,score);
        CREATE INDEX by_reference ON edge(ref);
        CREATE TABLE hint(query,ref,score,gap);
        CREATE TABLE proposal(face INTEGER PRIMARY KEY REFERENCES face(id) ON DELETE CASCADE,member,strength);
        CREATE TABLE sure(face INTEGER PRIMARY KEY REFERENCES face(id) ON DELETE CASCADE,member);
        CREATE TABLE doubt(face INTEGER PRIMARY KEY REFERENCES face(id) ON DELETE CASCADE,member,other);
        CREATE TABLE summary(data);
        CREATE TABLE snapshot(version);
    """)
    db.execute('INSERT INTO meta VALUES(?,?)',(VERSION,token))
    db.execute('INSERT INTO snapshot VALUES(?)',(source.version,))
    if __package__:
        from .face_candidates import plan
    else:
        from face_candidates import plan
    policies, targets = plan(source,output)
    summary = {m:dict(stats,auditKey=policies[m]) for m,stats in output['people'].items()}
    db.execute('INSERT INTO summary VALUES(?)',(json.dumps(summary),))
    groups, candidates, display = {}, {}, {}
    for number, group in enumerate(output['cards']+output['unknown'],1):
        for pos, ref in enumerate(group.get('members',group['faces'])):
            if 'members' in group:
                sample = group['faces'].index(ref)+1 if ref in group['faces'] else 0
                display[tuple(ref)] = (sample, int(ref in group.get('uncertain', ())))
            key = tuple(ref)
            groups[key] = number
            if group.get('person'):
                candidates[key] = group['person']
    claimed = {(r['photo'],r['index']):r for r in output['faces']}
    if len(claimed) != len(output['faces']) or groups.keys()-claimed.keys():
        raise ValueError
    # The exam gives names only to photos that wait for one. Their event is made in people_input.awaiting.
    waiting = {p['photo'] for p in source.data['photos'] if p['event'].startswith('pending-')}
    pet_refs = {s['id'] for s in source.data['saved'] if 'pet' in s}
    links = {tuple(key):(ref,score) for key,ref,score in output.get('petLinks',())}
    doubts = {(d['photo'],d['index']):(d['person'],d['other']) for d in output.get('doubts',())}
    edges = []
    seen = set()
    with closing(sqlite3.connect(readings.absolute().as_uri()+'?mode=ro',uri=True)) as inp:
        for p, version, raw in inp.execute('SELECT photo,stamp,faces FROM readings'):
            if p not in source.files:
                continue
            if version != source.files[p][1]:
                raise FileExistsError
            seen.add(p)
            items = json.loads(raw)
            db.execute('INSERT INTO image VALUES(?,?,?)',(p,version,len(items)))
            for n, item in enumerate(items):
                key = p,n
                row = claimed.pop(key)
                if not row['usable'] and not row['saved']:
                    continue
                x,y,w,h = (item[k] for k in ('x','y','width','height'))
                if row['saved']:
                    if row['saved'] not in saved:
                        raise FileExistsError
                    ident = saved[row['saved']]
                else:
                    # An id from an open page must never drift to a different box.
                    material = json.dumps([p,version,x,y,w,h]).encode()
                    ident = 1+int(hashlib.sha256(material).hexdigest()[:15],16)
                db.execute('INSERT INTO face VALUES(?,?,?,?,?,?,?,NULL,?,?,?,?,?)',
                           (ident,p,x-w/2,y-h/2,w,h,int(item['strong']),groups.get(key,-ident),*display.get(key,(-1,0)),
                            targets.get(key),row.get('person')))
                if row.get('sure') and p in waiting and not row['saved']:
                    db.execute('INSERT INTO sure VALUES(?,?)',(ident,row['sure']))
                if key in doubts:
                    db.execute('INSERT INTO doubt VALUES(?,?,?)',(ident,*doubts[key]))
                if key in links:
                    ref, score = links.pop(key)
                    if (ref not in pet_refs or row['saved'] or key in candidates
                            or row.get('person') or row.get('eligible') or not .65 <= score <= 1.001):
                        raise ValueError
                    edges.append((ident,saved[ref],score))
                if key in candidates:
                    strength = (row.get('suggestion') or {}).get('strength','ask')
                    db.execute('INSERT INTO proposal VALUES(?,?,?)',(ident,candidates[key],strength))
    if seen != source.files.keys() or claimed or links:
        raise ValueError
    db.executemany('INSERT INTO edge VALUES(?,?,?)',edges)


def activate(people, legacy=False):
    """Existing readers finish on their original file. Never replace an open SQLite file."""
    with people.lock:
        if legacy:
            path = people.original
        else:
            with closing(people.store.connect()) as db:
                versions = db.execute('SELECT active,previous FROM people_generation').fetchone()
            for token in versions:
                if not isinstance(token, str) or not re.fullmatch('[a-f0-9]{32}', token):
                    continue
                path = filename(people.store.db,token)
                try:
                    if path.is_symlink() or not path.is_file() or path.stat().st_nlink != 1:
                        continue
                    with closing(sqlite3.connect(path.absolute().as_uri()+'?mode=ro',uri=True)) as db:
                        if db.execute('SELECT version,generation FROM meta').fetchone() != (VERSION,token):
                            continue
                        # Reject a readable header with a missing review table.
                        tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
                        if {'image', 'face', 'edge', 'hint', 'proposal', 'summary', 'snapshot'} <= tables:
                            break
                except (sqlite3.Error, OSError):
                    continue
            else:
                return False
        if people.path != path:
            people.path = path
            people.base_key = people.queue_key = None
        return True


def agreement(people, db):
    row = db.execute('SELECT active FROM people_generation WHERE ready=revision').fetchone()
    if not row or not isinstance(row[0],str) or not re.fullmatch('[a-f0-9]{32}',row[0]):
        return []
    path = filename(people.store.db,row[0])
    try:
        with people.lock:
            if people.path != path or not people.available():
                return []
            with closing(sqlite3.connect(path.absolute().as_uri()+'?mode=ro',uri=True)) as index:
                row = index.execute('SELECT data FROM summary').fetchone()
        summary = json.loads(row[0])
        fields = ('checked','wrong','per100','policy')
        return [dict(member=m, **{k:s['agreement'][k] for k in fields}) for m,s in summary.items() if 'agreement' in s]
    except (sqlite3.Error, OSError, TypeError, KeyError, ValueError, AttributeError):
        return []
