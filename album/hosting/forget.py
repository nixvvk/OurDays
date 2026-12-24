"""Forget learned information while leaving the source library and its labels alone."""
from collections import defaultdict
from contextlib import closing
import json
from pathlib import Path
import sqlite3

if __package__:
    from . import people_live, face_candidates
else:
    import people_live, face_candidates


def migrate(db):
    db.execute("""CREATE TABLE person_forgotten(face INTEGER PRIMARY KEY,photo TEXT,box TEXT)""")
    db.execute("CREATE TABLE forget_applied(token TEXT PRIMARY KEY)")


def refusals(db):
    out = defaultdict(list)
    for p,raw in db.execute("SELECT photo,box FROM person_forgotten ORDER BY face,photo,box"):
        out[p].append(json.loads(raw))
    return dict(out)


def matches(x,y,w,h,box):
    if not box:
        return True
    a,b,u,v = box
    return (.6*u <= w <= 1.6*u and .6*v <= h <= 1.6*v
            and abs(x-a) <= .3*u and abs(y-b) <= .3*v)


def mask(rows, banned):
    out = []
    for p,stamp,model,raw,w,h in rows:
        if p in banned:
            items = json.loads(raw)
            # Multiple generations can refer to the same physical face. Match
            # every refusal on the unchanged reading before removing the union.
            removed = set()
            for box in banned[p]:
                indices = [i for i,f in enumerate(items) if matches(f['x'],f['y'],f['width'],f['height'],box)]
                if not indices:
                    # Changed detection. Never substitute a different person for the erased example.
                    items = []
                    break
                removed.update(indices)
            raw = json.dumps([f for i,f in enumerate(items) if i not in removed])
        out.append((p,stamp,model,raw,w,h))
    return out


def indices(people):
    for path in dict.fromkeys([people.path,people.original,*(f for f,_ in people_live.files(people.store.db))]):
        if path.is_file():
            if path.is_symlink() or path.stat().st_nlink!=1:
                raise ValueError('Unsafe index')
            yield path


def targets(people, db, member):
    manual = dict(db.execute("SELECT face,photo FROM person_choice WHERE member=? AND action='confirm'",(member,)))
    automatic = dict(db.execute('SELECT face,photo FROM person_system WHERE member=?',(member,)))
    examples = {}
    boxes = {}
    for path in indices(people):
        with closing(sqlite3.connect(path.absolute().as_uri()+'?mode=ro',uri=True)) as index:
            if 'example' in {r[1] for r in index.execute("PRAGMA table_info(face)")}:
                examples.update(index.execute('SELECT id,photo FROM face WHERE example=?',(member,)))
            for i,p,x,y,w,h in index.execute('SELECT id,photo,x,y,w,h FROM face'):
                if w and h:
                    boxes[i,p] = [x+w/2,y+h/2,w,h]
    for i,m in getattr(people,'anchors',{}).items():
        if m==member:
            examples[i]=people.frames[i][0]
    for i, in db.execute("SELECT face FROM person_choice WHERE member!=? AND action IN ('confirm','pet')",(member,)):
        examples.pop(i,None)
    rows = [(i,p,boxes.get((i,p))) for i,p in sorted((examples|automatic|manual).items())]
    counts = dict(examples=len(examples),confirmations=len(manual),automatic=len(automatic),prints=len(rows))
    return rows,counts


def attach(db,path,alias):
    if path.is_symlink() or path.stat().st_nlink!=1:
        raise ValueError('Unsafe index')
    for _,name,attached in db.execute('PRAGMA database_list'):
        if name==alias:
            if not Path(attached).samefile(path):
                raise FileExistsError
            return
    db.execute(f'ATTACH DATABASE ? AS {alias}',(str(path),))
    db.execute(f'PRAGMA {alias}.secure_delete=ON')
    if not db.in_transaction:
        db.execute(f'PRAGMA {alias}.synchronous=FULL')


def prepare(people, db):
    # Both locks are held. Keep the two published generations, the current
    # reader and the legacy index atomic with the album. Old, disposable
    # generations can outnumber SQLite's ATTACH slots after interrupted cleanup.
    kept = set(db.execute("SELECT active,previous FROM people_generation").fetchone())
    live = {people.original,people.path}
    live.update(path for path,token in people_live.files(people.store.db) if token in kept)
    paths = list(indices(people))
    # A worker may have finished writing a file without publishing it yet.
    if any(p not in live for p in paths) and db.execute(
            "SELECT 1 FROM processing_job WHERE module='faces' AND state='working' LIMIT 1").fetchone():
        raise FileExistsError
    schemas = {}
    for n,path in enumerate(paths):
        if path not in live:
            # Only disposable single-link indexes enumerated by files().
            # A busy copy must not silently survive a successful erasure.
            try:
                path.unlink()
            except PermissionError as error:
                raise FileExistsError from error
            continue
        schema = 'idx'+str(n)
        attach(db,path,schema)
        schemas[schema] = path != people.original
    cache = Path(str(people.store.db)+'.readings-v2.sqlite3')
    for path,alias in ((cache,'prints'),(cache.with_suffix('.links.sqlite3'),'links')):
        if path.exists():
            attach(db,path,alias)
            schemas[alias] = False
    return schemas


def erase(people, db, member, rows, schemas):
    try:
        from . import video_people
    except ImportError:
        import video_people
    video_people.clear(db, member)
    banned = defaultdict(list)
    for i,p,box in rows:
        banned[p].append(box)
    db.execute('PRAGMA secure_delete=ON')
    db.executemany('INSERT OR REPLACE INTO person_forgotten VALUES(?,?,?)',
                   ((i,p,json.dumps(box)) for i,p,box in rows))
    for schema,current in schemas.items():
        if not schema.startswith('idx'):
            continue
        for i,p,x,y,w,h in db.execute(f'SELECT id,photo,x,y,w,h FROM {schema}.face').fetchall():
            if p in banned and any(not box or w and h and matches(x+w/2,y+h/2,w,h,box) for box in banned[p]):
                for table in ('edge','hint'):
                    db.execute(f'DELETE FROM {schema}.{table} WHERE query=? OR ref=?',(i,i))
                db.execute(f'DELETE FROM {schema}.face WHERE id=?',(i,))
        if current:
            db.execute(f"DELETE FROM {schema}.proposal WHERE member=?",(member,))
            if db.execute(f"SELECT 1 FROM {schema}.sqlite_master WHERE type='table' AND name='sure'").fetchone():
                db.execute(f"DELETE FROM {schema}.sure WHERE member=?",(member,))
            db.execute(f"UPDATE {schema}.summary SET data=json_remove(data,?)",('$.'+json.dumps(member),))
            db.execute(f"UPDATE {schema}.snapshot SET version=''")
    if 'prints' in schemas:
        readings = [r for r in db.execute('SELECT photo,stamp,model,faces,width,height FROM prints.readings') if r[0] in banned]
        db.executemany('UPDATE prints.readings SET faces=? WHERE photo=?',((r[3],r[0]) for r in mask(readings,banned)))
    if 'links' in schemas:
        db.execute('DELETE FROM links.ranking')
    for table in ('person_exclusion','person_rejected'):
        db.executemany(f'DELETE FROM {table} WHERE face=? AND photo=? AND member=?',
                       ((i,p,member) for i,p,_ in rows))
    for table in ('person_choice','person_check','person_system','person_sample','person_audit','person_other'):
        db.execute(f'DELETE FROM {table} WHERE member=?',(member,))
    if __package__:
        from . import recognition_results
    else:
        import recognition_results
    recognition_results.forget_undo(db,member=member)
    for table in ('person_round_step','person_focus_step'):
        db.execute(f'DELETE FROM {table} WHERE target=?',(member,))
    db.execute('UPDATE people_generation SET revision=revision+1')
    people.base_key = people.queue_key = None


def request(admin, member, data, actor):
    if __package__:
        from .shared_edits import now
    else:
        from shared_edits import now
    people = admin.people
    with admin.import_review_lock,people.lock,closing(admin.store.connect()) as db:
        db.execute('PRAGMA foreign_keys=ON')
        if data is not None:
            if data.get('confirm') is not True:
                raise ValueError('Confirmation required')
            retry = data['retry']
            digest = face_candidates.digest(['forget',data])
            old = db.execute('SELECT digest,result FROM person_request WHERE actor=? AND retry=?',(actor,retry)).fetchone()
            if old:
                if old[0]!=digest:
                    raise FileExistsError
                return json.loads(old[1])
        if people.available():
            people.refresh(people.version()[0])
        if not member or member not in {m['id'] for m in admin.store.site_settings()['members'] if m.get('kind')!='pet'}:
            raise ValueError('Invalid member')
        epoch = db.execute('PRAGMA main.data_version').fetchone()
        start = people.db_stamp(db)
        rows,counts = targets(people,db,member)
        revision = face_candidates.digest([start,member,rows,counts])
        if data is not None and revision != data.get('revision'):
            raise FileExistsError
        if data is None:
            return dict(revision=revision,member=member,**counts)
        if __package__:
            from . import forget_history as history
        else:
            import forget_history as history
        history.attach(db,history.path(admin.store))
        schemas = prepare(people,db)
        db.execute('PRAGMA synchronous=FULL')
        with db:
            db.execute('BEGIN IMMEDIATE')
            if (revision != data.get('revision') or start != people.db_stamp(db)
                    or epoch != db.execute('PRAGMA main.data_version').fetchone()):
                raise FileExistsError
            history.record(db,member,rows)
            erase(people,db,member,rows,schemas)
            db.execute("""INSERT INTO admin_log(at,action,photo,event,kind,admin)
                        VALUES(?,'person-automatic','','','forget',?)""",(now(),actor))
            result = dict(ok=True,**counts)
            db.execute('INSERT INTO person_request VALUES(?,?,?,?)',(actor,retry,digest,json.dumps(result)))
        return result
