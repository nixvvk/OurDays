"""Administrator-only naming controls. A system assignment is never a reference."""
from contextlib import closing, nullcontext
import json
import re
import sqlite3

if __package__:
    from . import face_audit as audit, face_candidates as candidates, doubtful_names, face_positions, library_names, own_adds
    from .database import now
else:
    import face_audit as audit, face_candidates as candidates, doubtful_names, face_positions, library_names, own_adds
    from database import now


def checkpoint(db, generation, rules, pools, exams=None):
    generation(db)
    for m,result in (exams or {}).items():
        library_names.record(db,m,rules,result)
    enabled = db.execute('SELECT member,rule FROM person_audit WHERE enabled!=0').fetchall()
    db.executemany('UPDATE person_audit SET enabled=0 WHERE member=? AND rule=?',
                   ((m,r) for m,r in enabled if rules.get(m)!=r and r!=library_names.RULE))
    for m,rule in rules.items():
        # A fixed blind sample cannot silently swap out a missing example.
        # Keep answers for the history and allow a fresh attempt on new data.
        pending = db.execute("""SELECT s.face,s.photo FROM person_sample s
                    JOIN person_audit a USING(member,rule)
                    WHERE s.member=? AND s.rule=? AND a.state='running'
                    AND (a.enabled=? OR (s.number<a.planned AND s.answer IS NULL))""",(m,rule,audit.AFTER_PASS))
        if any(pools[m].get(i) != p for i,p in pending):
            db.execute("""UPDATE person_audit SET state='insufficient',enabled=0
                       WHERE member=? AND rule=?""",(m,rule))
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
        exams = read_exams(index)
    def publish(db):
        checkpoint(db,generation,rules,pools,exams)
    publish.before_write = generation.before_write
    return publish


def read_exams(index):
    summary = json.loads(index.execute('SELECT data FROM summary').fetchone()[0])
    return {m:stats['exam'] for m,stats in summary.items() if stats.get('exam')}


def read_index(path):
    return sqlite3.connect(path.absolute().as_uri()+'?mode=ro', uri=True)


def log(db, action, actor):
    db.execute("""INSERT INTO admin_log(at,action,photo,event,kind,admin)
                VALUES(?,'person-automatic','','',?,?)""",(now(),action,actor))


def stamp(people, db):
    return (people.db_stamp(db),db.execute('SELECT revision,ready,active FROM people_generation').fetchone(),
            db.execute("SELECT count(*),max(rowid) FROM person_system").fetchone())


def request(admin, action, member, payload=None, *, offset=0):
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
    # After the recovery check: until the later Forgets are applied, no list may show a name and no photo may move.
    if action in ('added','back','seen'):
        return own_adds.request(admin,action,member,payload,offset)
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
    commit = admin.import_review_lock if payload is not None else nullcontext()
    uploads = getattr(admin.store,'uploads',None)
    placing = uploads.lock if payload is not None and uploads else nullcontext()
    with commit, people.lock, placing, closing(admin.store.connect()) as db:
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
            exams = read_exams(index)
            version = candidates.digest([start,active,rules])
            private = {p for p, in db.execute("SELECT photo FROM review_items WHERE kind='sensitive' AND state='open'")}

            def visible(i,p):
                return p in people.visible and people.frames.get(i,(None,))[0] == p

            def item(i,p):
                if not visible(i,p):
                    raise FileExistsError
                event,photo = people.visible[p]
                return dict(face=str(i),photo=p,date=photo.get('date',''),source='system',
                            place=photo.get('place') or event.get('place',''),
                            **({'datePrecision':photo['datePrecision']} if photo.get('datePrecision') else {}),
                            crop=f'/api/admin/people/{i}/crop',private=p in private,eventTitle=event.get('title',''))

            def status(m):
                remaining = len(audit.fresh_pool(db,m,pools.get(m,{})))
                result = audit.status(db,m,rules.get(m,''),remaining)
                return dict(result,remaining=remaining)

            if not action:
                rows = []
                shown = people.visible.keys() - private
                language = admin.store.site_settings()['site']['sourceLanguage']
                births = admin.store.birthdays(db)
                doubts = doubtful_names.waiting(index,db,people,private)
                for m,profile in people.members.items():
                    if member and m != member:
                        continue
                    info = status(m)
                    # Page after eligibility checks so a hidden photo cannot
                    # create a hole or disclose itself through the totals.
                    controls = total = 0
                    recent = []
                    for i,p,c in db.execute("""SELECT face,photo,control FROM person_system
                                 WHERE member=? ORDER BY created DESC,face""",(m,)):
                        if not visible(i,p):
                            continue
                        controls += c == 1
                        if offset <= total < offset+50:
                            recent.append(item(i,p))
                        total += 1
                    learned = library_names.row(db,m)
                    rows.append(dict(member=m,name=profile['name'].get(language) or next((v for v in profile['name'].values() if v), ''),controls=controls,
                                     total=total,nextOffset=offset+50 if total>offset+50 else None,
                                     enabled=audit.enabled(db,m,rules.get(m,'')) or bool(learned and learned['enabled']),
                                     paused=info['state']=='paused' or bool(learned and learned['state']=='paused' and not audit.enabled(db,m,rules.get(m,''))),audit=info,recent=recent,
                                     birthday=m in births,
                                     added=len(own_adds.steps(db,m).keys() & shown),
                                     canTurnOn=audit.qualified(db,m,rules.get(m,'')) or library_names.can_start(db,m),
                                     library=dict(exam=exams.get(m),state=learned['state'] if learned else 'none',
                                                  allowed=bool(learned and learned['allowed'])),
                                     doubts=doubtful_names.listed(doubts.get(m,()),item)))
                return dict(revision=version,people=rows)

            rule = rules.get(member,'')
            page = audit.page(db,member,rule,visible=visible)
            if payload is None and action=='check':
                return dict(revision=version,member=member,items=[item(i,p) for i,p in page],audit=status(member))
            if not payload or payload.get('revision') != version:
                raise FileExistsError
            doubts = doubtful_names.waiting(index,db,people,private).get(member,()) if action=='label' else ()
            removals = {}
            if action=='remove':
                face = payload.get('face')
                if (not isinstance(face,str) or not re.fullmatch('[1-9][0-9]{0,18}',face)
                        or int(face) > 2**63-1):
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
                    if row.get('answer')=='no' and db.execute(
                            'SELECT 1 FROM person_system WHERE member=? AND face=? AND photo=?',
                            (member,i,p)).fetchone():
                        removals[i] = p
            positions = {}
            for i,p in removals.items():
                item(i,p)
                pos,reason = face_positions.old_position(index,i,p,lambda k:admin.file_of(people.visible[k][1],'full'))
                if reason:
                    raise FileExistsError
                positions[i] = pos
            with db:
                db.execute('BEGIN IMMEDIATE')
                if start!=stamp(people,db):
                    raise FileExistsError
                if rev!=ready and not (action in ('remove','label') or action=='toggle' and payload.get('enabled') is False):
                    raise FileExistsError
                if action=='label':
                    result = doubtful_names.answer(admin,db,index,member,payload,doubts,actor)
                    db.execute('INSERT INTO person_request VALUES(?,?,?,?)',(actor,retry,digest,json.dumps(result)))
                    return result
                visible_now = people.visible.keys() - private
                own,stay = own_adds.candidates(db,set(removals.values()),visible_now)
                if action=='audit':
                    if status(member)['remaining']<100:
                        raise FileExistsError
                    audit.start(db,member,rule,pools[member],apply_after=payload.get('applyAfter',False))
                elif action=='toggle':
                    audit.toggle(db,member,rule,payload.get('enabled'))
                    if payload['enabled']:
                        audit.install(db,member,rule,pools[member])
                elif action=='check':
                    # Consent is bound to the exact person and fixed population.
                    # Never silently replace a missing sampled face at the last page.
                    check = status(member)
                    if check['state']=='running' and check['applyAfter']:
                        cohort = db.execute('SELECT face,photo FROM person_sample WHERE member=? AND rule=?',(member,rule))
                        if any(pools[member].get(i)!=p for i,p in cohort):
                            raise FileExistsError
                    audit.check(db,member,rule,answers,visible=visible)
                    if check['applyAfter'] and audit.enabled(db,member,rule):
                        audit.install(db,member,rule,pools[member])
                elif action=='remove':
                    audit.remove(db,member,int(face))
                else:
                    raise ValueError('Unknown action')
                for i,p in removals.items():
                    previous = db.execute('SELECT photo,saved FROM person_face_link WHERE face=?',(i,)).fetchone()
                    if previous and previous[0] != p:
                        raise FileExistsError
                    if not previous or not previous[1]:
                        face_positions.save_position(db,index,i,p,positions[i],None)
                moved,hashes = own_adds.after_removal(uploads,db,member,own,stay,visible_now) if removals else ({},[])
                log(db,action,actor)
                result = dict(ok=True,paused=status(member)['state']=='paused',audit=status(member),**moved)
                db.execute('INSERT INTO person_request VALUES(?,?,?,?)',(actor,retry,digest,json.dumps(result)))
            if moved.get('sentBack'):
                own_adds.refresh(admin,hashes)
            return result
