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
    # A legacy reader could reuse a number for another photo or position in
    # a different backup. Keep each location in the union, even with one id.
    db.execute("CREATE TABLE restored_marks(face INTEGER,photo TEXT,box TEXT,PRIMARY KEY(face,photo,box))")
    db.execute("INSERT INTO restored_marks SELECT face,photo,box FROM person_forgotten")
    db.execute("DROP TABLE person_forgotten")
    db.execute("ALTER TABLE restored_marks RENAME TO person_forgotten")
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


def utc_stamp():
    if __package__:
        from .shared_edits import now
    else:
        from shared_edits import now
    return now()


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
            db.execute("""INSERT OR REPLACE INTO settings VALUES('recognition.note',?,?)""",
                       (json.dumps(dict(missing=True,at=backup[0] if backup else '')),utc_stamp()))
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
    try:
        from . import video_people
    except ImportError:
        import video_people
    video_people.clear(db)
    for table in ('person_choice','person_exclusion','person_system','person_sample','person_audit','person_other',
                  'person_round_step','person_focus_step','person_check_run','person_check','person_face_link',
                  'person_face','person_request','person_rejected'):
        db.execute('DELETE FROM '+table)
    if __package__:
        from . import recognition_results
    else:
        import recognition_results
    recognition_results.forget_undo(db,everything=True)
    for schema,current in schemas.items():
        if not schema.startswith('idx'):
            continue
        db.execute(f'DELETE FROM {schema}.edge')
        db.execute(f'DELETE FROM {schema}.hint')
        if current:
            db.execute(f'DELETE FROM {schema}.proposal')
            if db.execute(f"SELECT 1 FROM {schema}.sqlite_master WHERE type='table' AND name='sure'").fetchone():
                db.execute(f'DELETE FROM {schema}.sure')
            db.execute(f"UPDATE {schema}.snapshot SET version=''")
        db.execute(f'DELETE FROM {schema}.face')
        db.execute(f'DELETE FROM {schema}.image')
        if current:
            db.execute(f"UPDATE {schema}.summary SET data='{{}}'")
    if 'prints' in schemas:
        db.execute('DELETE FROM prints.readings')
    if 'links' in schemas:
        db.execute('DELETE FROM links.ranking')
    db.execute('UPDATE people_generation SET revision=revision+1,ready=-1')
    rev = db.execute('SELECT revision FROM people_generation').fetchone()[0]
    db.execute("INSERT OR REPLACE INTO settings VALUES('recognition.cleared',?,?)",
               (json.dumps(rev),utc_stamp()))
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
        # Before the first review after restore, legacy examples exist only as
        # sole library tags paired with a strong face. Read them outside the writer.
        if people.available():
            people.refresh(people.version()[0])
        prepared=[]
        for _,member,_,scope in rows:
            current,_=forget.targets(people,db,member)
            recorded=json.loads(scope)
            # If the restored index has lost a box, use the known position
            # from the ledger rather than masking every face in that picture.
            known={(i,p) for i,p,box in recorded}
            prepared.append((member,recorded + [row for row in current if row[2] or row[:2] not in known]))
        schemas=forget.prepare(people,db)
        db.execute('PRAGMA synchronous=FULL')
        with db:
            db.execute('BEGIN IMMEDIATE')
            if pending(db)!=rows or epoch!=db.execute('PRAGMA main.data_version').fetchone():
                raise FileExistsError
            for member,affected in prepared:
                forget.erase(people,db,member,affected,schemas)
            if data['action']=='clear':
                clear(people,db,schemas)
            # A restored round may still point at an example we just erased.
            # Retire it without recording an answer or changing other modules.
            if db.execute("UPDATE training_round SET closed=? WHERE module='faces' AND closed IS NULL",
                          (time.time(),)).rowcount:
                db.execute("UPDATE training_module SET revision=revision+1 WHERE module='faces'")
            db.executemany('INSERT INTO forget_history VALUES(?,?,?,?)',rows)
            db.execute("""INSERT INTO admin_log(at,action,photo,event,kind,admin)
                       VALUES(?,'person-automatic','','','recovery',?)""",(utc_stamp(),actor))
            db.execute('INSERT INTO person_request VALUES(?,?,?,?)',(actor,retry,digest,'{"ok":true}'))
        if data['action']=='clear':
            with db:
                db.execute("DELETE FROM settings WHERE key='recognition.cleared'")
        admin.store.recognition_block=None
        return dict(ok=True)
