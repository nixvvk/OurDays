"""Reconcile private Forget requests before letting a restored reader process anything."""
from contextlib import closing
import hashlib
import json
from pathlib import Path
import re
import secrets
import time

if __package__:
    from . import forget, face_candidates
else:
    import forget, face_candidates


def migrate(db):
    db.execute("CREATE TABLE forget_history(token TEXT PRIMARY KEY,member TEXT,created REAL,scope TEXT)")


def path(store):
    with closing(store.connect()) as db:
        row = db.execute("SELECT value FROM settings WHERE key='albumId'").fetchone()
    key = hashlib.sha256((row[0] if row else Path(store.db).name).encode()).hexdigest()
    # The privacy folder is itself an opt-in signal for upload screening.
    return Path(store.db).parent/'recognition-history'/('forget-'+key+'.sqlite3')


def attach(db,file):
    if file.parent.is_symlink() or file.is_symlink():
        raise ValueError('Unsafe history')
    file.parent.mkdir(mode=0o700,exist_ok=True)
    if not file.exists():
        file.touch(mode=0o600,exist_ok=False)
    forget.attach(db,file,'ledger')
    db.execute('''CREATE TABLE IF NOT EXISTS ledger.request(token TEXT PRIMARY KEY,member TEXT,
               created REAL,scope TEXT)''')


def record(db,member,rows):
    values = (secrets.token_hex(16),member,time.time(),json.dumps(rows))
    db.execute('INSERT INTO ledger.request VALUES(?,?,?,?)',values)
    db.execute('INSERT INTO forget_history VALUES(?,?,?,?)',values)


def pending(db):
    return db.execute('''SELECT * FROM ledger.request WHERE token NOT IN (SELECT token FROM forget_history)
                      ORDER BY created,token''').fetchall()


def inspect(admin,restored=False):
    store = admin.store
    file = path(store)
    with closing(store.connect()) as db, db:
        backup = db.execute("SELECT updated_at FROM settings WHERE key='recognition.restore'").fetchone()
        missing = not file.exists()
        if missing and not backup and not restored and not db.execute("SELECT 1 FROM forget_history").fetchone():
            return
        attach(db,file)
        db.execute('BEGIN IMMEDIATE')
        if missing and (backup or restored):
            db.execute("""INSERT OR REPLACE INTO settings VALUES('recognition.note',?,datetime('now'))""",
                       (json.dumps(dict(missing=True,at=backup[0] if backup else '')),))
        db.execute("DELETE FROM settings WHERE key='recognition.restore'")
        db.execute('INSERT OR IGNORE INTO ledger.request SELECT * FROM forget_history')
        rows = pending(db)
        if rows:
            db.execute("UPDATE person_audit SET enabled=0,state='paused' WHERE state='passed'")
            db.execute("UPDATE people_generation SET revision=revision+1")
            db.execute("DELETE FROM settings WHERE key='recognition.note'")
        note = db.execute("SELECT value FROM settings WHERE key='recognition.note'").fetchone()
    store.recognition_block = dict(count=len({r[1] for r in rows})) if rows else None
    store.recognition_note = json.loads(note[0]) if note else None


def view(admin):
    with closing(admin.store.connect()) as db:
        attach(db,path(admin.store))
        rows = pending(db)
        return dict(people=[],recovery=admin.store.recognition_block,
                    revision=face_candidates.digest([r[0] for r in rows]))


def clear(people, db, schemas):
    for table in ('person_choice','person_exclusion','person_system','person_sample','person_audit','person_other',
                  'person_round_step','person_focus_step','person_check_run','person_check','person_face_link',
                  'person_face','person_request'):
        db.execute('DELETE FROM '+table)
    for schema,current in schemas.items():
        if not schema.startswith('idx'):
            continue
        db.execute(f'DELETE FROM {schema}.face')
        db.execute(f'DELETE FROM {schema}.image')
        if current:
            db.execute(f"UPDATE {schema}.summary SET data='{{}}'")
    if 'prints' in schemas:
        db.execute('DELETE FROM prints.readings')
    if 'links' in schemas:
        db.execute('DELETE FROM links.ranking')
    db.execute('UPDATE people_generation SET revision=revision+1,ready=-1')
    people.base_key = people.queue_key = None


def recover(admin,data):
    if not data or data.get('confirm') is not True or data.get('action') not in ('clear','reapply'):
        raise ValueError('Confirmation required')
    actor,retry=admin.actor.name,data.get('retry')
    if not isinstance(retry,str) or not re.fullmatch('[a-zA-Z0-9._:-]{1,128}',retry):
        raise ValueError('Invalid request')
    digest=face_candidates.digest(['recover',data])
    people=admin.people
    with admin.import_review_lock,people.lock,closing(admin.store.connect()) as db:
        old=db.execute('SELECT digest,result FROM person_request WHERE actor=? AND retry=?',(actor,retry)).fetchone()
        if old:
            if old[0]!=digest:
                raise FileExistsError
            return json.loads(old[1])
        if not getattr(admin.store,'recognition_block',None):
            raise FileExistsError
        db.execute('PRAGMA foreign_keys=ON')
        attach(db,path(admin.store))
        epoch=db.execute('PRAGMA main.data_version').fetchone()
        rows=pending(db)
        if not rows or data.get('revision') != face_candidates.digest([r[0] for r in rows]):
            raise FileExistsError
        prepared=[]
        for _,member,_,scope in rows:
            current,_=forget.targets(people,db,member)
            affected={i:(i,p,box) for i,p,box in current}
            affected.update((i,(i,p,box)) for i,p,box in json.loads(scope))
            prepared.append((member,list(affected.values())))
        schemas=forget.prepare(people,db)
        with db:
            db.execute('BEGIN IMMEDIATE')
            if pending(db)!=rows or epoch!=db.execute('PRAGMA main.data_version').fetchone():
                raise FileExistsError
            for member,affected in prepared:
                forget.erase(people,db,member,affected,schemas)
            if data['action']=='clear':
                clear(people,db,schemas)
            db.executemany('INSERT INTO forget_history VALUES(?,?,?,?)',rows)
            db.execute("""INSERT INTO admin_log(at,action,photo,event,kind,admin)
                       VALUES(datetime('now'),'person-automatic','','','recovery',?)""",(actor,))
            db.execute('INSERT INTO person_request VALUES(?,?,?,?)',(actor,retry,digest,'{"ok":true}'))
        admin.store.recognition_block=None
        return dict(ok=True)
