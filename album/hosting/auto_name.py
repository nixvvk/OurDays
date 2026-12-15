"""Administrator-only naming controls. A system assignment is never a reference."""
from contextlib import closing
import json
import re
import sqlite3

if __package__:
    from . import face_audit as audit, face_candidates as candidates, shared_edits as edits
else:
    import face_audit as audit, face_candidates as candidates, shared_edits as edits


def checkpoint(db, generation, rules, pools):
    generation(db)
    for m,rule in rules.items():
        db.execute('UPDATE person_audit SET enabled=0 WHERE member=? AND rule!=? AND enabled=1',(m,rule))
        if not audit.enabled(db,m,rule):
            continue
        # The reader ran without a write lock. Rejections and group choices may have arrived meanwhile.
        blocked = {p for p, in db.execute("""SELECT photo FROM person_rejected UNION SELECT photo FROM person_other
                   UNION SELECT photo FROM person_check UNION SELECT photo FROM person_choice
                   UNION SELECT photo FROM review_items WHERE kind='sensitive' AND state='open'""")}
        before = db.total_changes
        audit.install(db,m,rule,{i:p for i,p in pools[m].items() if p not in blocked})
        if db.total_changes != before:
            log(db,'pass','')


def prepare(store, generation):
    with closing(store.connect()) as db, closing(read_index(generation.path)) as index:
        rules,pools = candidates.inventory(index,db)
    return lambda db: checkpoint(db,generation,rules,pools)


def read_index(path):
    return sqlite3.connect(path.absolute().as_uri()+'?mode=ro', uri=True)


def log(db, action, actor):
    db.execute("""INSERT INTO admin_log(at,action,photo,event,kind,admin)
                VALUES(?,'person-automatic','','',?,?)""",(edits.now(),action,actor))


def stamp(people, db):
    return (people.db_stamp(db),db.execute('SELECT revision,ready,active FROM people_generation').fetchone(),
            db.execute("SELECT count(*),max(rowid) FROM person_system").fetchone())


def request(admin, action, member, payload=None):
    if action=='recover' or getattr(admin.store,'recognition_block',None):
        if __package__:
            from . import forget_history
        else:
            import forget_history
        if action=='recover':
            return forget_history.recover(admin,payload)
        if action:
            raise FileExistsError
        return forget_history.view(admin)
    if not isinstance(member,str) or not member and action:
        raise ValueError('Invalid member')
    people,actor = admin.people,admin.actor.name
    if action=='forget':
        if __package__:
            from . import forget
        else:
            import forget
        if payload is not None and (not isinstance(payload.get('retry'),str)
                                    or not re.fullmatch('[a-zA-Z0-9._:-]{1,128}',payload['retry'])):
            raise ValueError('Invalid retry')
        return forget.request(admin,member,payload,actor)
    with people.lock, closing(admin.store.connect()) as db:
        if payload is not None:
            retry = payload.get('retry')
            if not isinstance(retry,str) or not re.fullmatch('[a-zA-Z0-9._:-]{1,128}',retry):
                raise ValueError('Invalid retry')
            digest = candidates.digest([action,payload])
            old = db.execute('SELECT digest,result FROM person_request WHERE actor=? AND retry=?',(actor,retry)).fetchone()
            if old:
                if old[0]!=digest:
                    raise FileExistsError
                return json.loads(old[1])
        start = stamp(people,db)
        if not people.available() or people.path == people.original:
            if not action:
                return dict(people=[],revision='')
            raise FileExistsError
        people.refresh(people.version()[0])
        rev,ready,active = start[1]
        if active != people.generation or member and member not in people.members:
            raise FileExistsError
        with closing(read_index(people.path)) as index:
            rules,pools = candidates.inventory(index,db)
            version = candidates.digest([start,active,rules])
            private = {p for p, in db.execute("SELECT photo FROM review_items WHERE kind='sensitive' AND state='open'")}

            def item(i,p):
                if people.frames.get(i,(None,))[0] != p:
                    raise FileExistsError
                event,photo = people.visible[p]
                return dict(face=str(i),photo=p,date=photo.get('date',''),source='system',
                            crop=f'/api/admin/people/{i}/crop',private=p in private,eventTitle=event.get('title',''))

            def status(m):
                return audit.status(db,m,rules.get(m,''),len(pools.get(m,{})))

            if not action:
                rows = []
                language = admin.store.site_settings()['site']['sourceLanguage']
                for m,profile in people.members.items():
                    info = status(m)
                    recent = [item(i,p) for i,p in db.execute("""SELECT face,photo FROM person_system
                                WHERE member=? ORDER BY created DESC,face LIMIT 50""",(m,))
                              if people.frames.get(i,(None,))[0]==p]
                    controls = db.execute('SELECT count(*) FROM person_system WHERE member=? AND control=1',(m,)).fetchone()[0]
                    rows.append(dict(member=m,name=profile['name'][language],controls=controls,
                                     enabled=audit.enabled(db,m,rules.get(m,'')),
                                     paused=info['state']=='paused',audit=info,recent=recent))
                return dict(revision=version,people=rows)

            rule = rules.get(member,'')
            page = audit.page(db,member,rule)
            if payload is None and action=='check':
                return dict(revision=version,member=member,items=[item(i,p) for i,p in page],audit=status(member))
            if not payload or payload.get('revision') != version:
                raise FileExistsError
            removals = {}
            if action=='remove':
                face = payload.get('face')
                if not isinstance(face,str) or not re.fullmatch('[1-9][0-9]{0,17}',face):
                    raise ValueError('Invalid face')
                removals[int(face)] = payload.get('photo')
            if action=='check':
                data = payload.get('answers')
                if not isinstance(data,list) or len(data)!=len(page) or not data:
                    raise ValueError('Invalid check')
                answers = []
                for (i,p),row in zip(page,data):
                    if not isinstance(row,dict) or row.get('face')!=str(i):
                        raise FileExistsError
                    answers.append((i,row.get('answer')))
                    if row.get('answer')=='no' and status(member)['state']!='running':
                        removals[i] = p
            positions = {}
            for i,p in removals.items():
                item(i,p)
                pos,reason = edits.old_position(index,i,p,lambda k:admin.file_of(people.visible[k][1],'full'))
                if reason:
                    raise FileExistsError
                positions[i] = pos
            with db:
                db.execute('BEGIN IMMEDIATE')
                if start!=stamp(people,db):
                    raise FileExistsError
                if rev!=ready and not (action=='remove' or action=='toggle' and payload.get('enabled') is False):
                    raise FileExistsError
                if action=='audit':
                    if len(pools.get(member,{}))<100:
                        raise FileExistsError
                    audit.start(db,member,rule,pools[member])
                elif action=='toggle':
                    audit.toggle(db,member,rule,payload.get('enabled'))
                    if payload['enabled']:
                        audit.install(db,member,rule,pools[member])
                elif action=='check':
                    audit.check(db,member,rule,answers)
                elif action=='remove':
                    audit.remove(db,member,int(face))
                else:
                    raise ValueError('Unknown action')
                for i,p in removals.items():
                    edits.save_position(db,index,i,p,positions[i],None)
                log(db,action,actor)
                result = dict(ok=True,paused=status(member)['state']=='paused',audit=status(member))
                db.execute('INSERT INTO person_request VALUES(?,?,?,?)',(actor,retry,digest,json.dumps(result)))
                return result
