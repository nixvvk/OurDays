"""Administrator review of recurring faces. Membership is never consent to assign a name."""
from collections import Counter, defaultdict
from contextlib import closing
import hashlib
import json
import re
import secrets
import sqlite3

if __package__:
    from . import face_positions
    from .database import now
else:
    import face_positions
    from database import now


def migrate(db):
    db.execute("""CREATE TABLE person_other(face INTEGER PRIMARY KEY,photo TEXT,collection TEXT,
                  action TEXT,member TEXT,batch INTEGER)""")
    db.execute("""CREATE TABLE person_request(actor TEXT,retry TEXT,digest TEXT,result TEXT,
                  PRIMARY KEY(actor,retry)) WITHOUT ROWID""")


def digest(value):
    return hashlib.sha256(json.dumps(value,sort_keys=True).encode()).hexdigest()


def group_rows(people, db):
    if not people.available() or people.path == people.original:
        return {}, ''
    people.refresh(people.version()[0])
    rows = defaultdict(list)
    with closing(sqlite3.connect(people.path.absolute().as_uri()+'?mode=ro',uri=True)) as index:
        if 'sample' not in {r[1] for r in index.execute('PRAGMA table_info(face)')}:
            return {}, ''
        for ident,cluster,sample,uncertain in index.execute('SELECT id,cluster,sample,uncertain FROM face WHERE sample>=0'):
            if ident in people.frames:
                rows[cluster].append((sample,ident,bool(uncertain)))
    decided = {i for i, in db.execute("SELECT face FROM person_choice WHERE action!='next'")}
    held = {i:(key,act) for i,key,act in db.execute('SELECT face,collection,action FROM person_other')}
    private = {p for p, in db.execute("SELECT photo FROM review_items WHERE kind='sensitive' AND state='open'")}
    groups = {}
    for items in rows.values():
        members = sorted(i for _,i,_ in items if i not in decided)
        if not members:
            continue
        key = digest(members)[:32]
        state = next((held[i][1] for i in members if i in held),'open')
        if state=='follow':
            continue
        photos, events, years, together = set(),set(),set(),Counter()
        for i in members:
            p = people.frames[i][0]
            photos.add(p)
            events.add(people.context[i][0])
            together.update(people.tagged[p])
            year = str(people.visible[p][1].get('date',''))[:4]
            if year.isascii() and year.isdigit():
                years.add(int(year))
        shown = []
        for pos,i,weak in sorted(items):
            if not pos or i in decided:
                continue
            p = people.frames[i][0]
            shown.append(dict(face=str(i),photo=p,date=people.visible[p][1].get('date',''),
                              place=people.visible[p][1].get('place') or people.visible[p][0].get('place',''),
                              **({'datePrecision':people.visible[p][1]['datePrecision']} if people.visible[p][1].get('datePrecision') else {}),
                              crop=f'/api/admin/people/{i}/crop',uncertain=weak,private=p in private))
        if not shown or len(events)<2 and state=='open':
            continue
        item = dict(id=key,photos=len(photos),events=len(events),years=sorted(years),faces=shown[:6],
                    oftenWith=[m for m,n in together.most_common(3)])
        groups[key] = (state,item,members)
    return groups,people.generation


def page(admin, params):
    state = params.get('state',['open'])[0]
    offset, limit = (int(params.get(k,[value])[0]) for k,value in [('offset',0),('limit',24)])
    if not 0 <= offset <= 10000000 or not 1 <= limit <= 24 or state not in ('open','later','not_relative'):
        raise ValueError('Invalid request')
    with admin.people.lock, closing(admin.store.connect()) as db:
        groups, revision = inventory(admin.people,db)
        rows = [item for status,item,_ in groups.values() if state==status]
        rows.sort(key=lambda r:(-r['photos'],-r['events'],r['id']))
        return dict(revision=revision,total=len(rows),offset=offset,items=rows[offset:offset+limit])


def inventory(people,db):
    groups, token = group_rows(people,db)
    return groups, digest([token,groups,list(db.execute('SELECT revision,active FROM people_generation'))])[:32]


def decide(admin, data):
    people, store = admin.people,admin.store
    actor, retry = admin.actor.name, data.get('retry')
    if not isinstance(retry,str) or not re.fullmatch('[a-zA-Z0-9._:-]{1,128}',retry):
        raise ValueError('Invalid request')
    with admin.import_review_lock, people.lock, closing(store.connect()) as db:
        old = db.execute('SELECT digest,result FROM person_request WHERE actor=? AND retry=?',(actor,retry)).fetchone()
        if old:
            if old[0]!=digest(data):
                raise FileExistsError
            return json.loads(old[1])
        generation = 'SELECT revision,active FROM people_generation'
        current = db.execute(generation).fetchone()
        start = people.db_stamp(db)
        groups, rev = inventory(people,db)
        key, action = data.get('id'),data.get('action')
        if data.get('revision')!=rev or not isinstance(key,str) or key not in groups:
            raise FileExistsError
        state,item,ids = groups[key]
        if (state=='open') == (action=='return'):
            raise FileExistsError
        if action not in ('new','assign','later','not_relative','return'):
            raise ValueError('Invalid request')
        naming = action in ('new','assign')
        faces = data.get('faces',[])
        shown = {r['face'] for r in item['faces']}
        if (not isinstance(faces,list) or any(type(i)!=str or i not in shown for i in faces)
                or len(faces)!=len(set(faces)) or naming and not faces or action=='return' and faces):
            raise ValueError('Invalid request')
        selected = set(map(int,faces)) if naming else set()
        member, family = '',None
        if action=='new':
            name, group = data.get('name'),data.get('group','relatives')
            if not isinstance(name,str) or not name.strip() or group not in ('family','relatives','friends'):
                raise ValueError('Invalid name')
            member = 'person-'+secrets.token_hex(6)
            live = store.site_settings()
            language = live['site']['sourceLanguage']
            new = dict(id=member,name={language:name.strip()},group=group,aliases=[])
            family = admin.validate_members(live['members']+[new])[-1]
            family[-1]['group'] = group
        elif action=='assign':
            member = data.get('member')
            if not isinstance(member,str) or member not in people.members:
                raise ValueError('Invalid name')
        rows = {i:people.frames[i][0] for i in ids}
        if any(member in people.ineligible[rows[i]] for i in selected):
            raise ValueError('Invalid name')
        with closing(sqlite3.connect(people.path.absolute().as_uri()+'?mode=ro',uri=True)) as index, db:
            positions = {}
            for i in selected:
                p = rows[i]
                pos,reason = face_positions.old_position(index,i,p,lambda k:admin.file_of(people.visible[k][1],'full'))
                if reason:
                    raise FileExistsError
                positions[i] = pos
            db.execute('BEGIN IMMEDIATE')
            if (start != people.db_stamp(db) or current[1] != people.generation
                    or db.execute(generation).fetchone() != current):
                raise FileExistsError
            if family:
                db.execute("INSERT OR REPLACE INTO settings VALUES('members',?,?)",(json.dumps(family,ensure_ascii=False),now()))
            kind = 'person-confirm' if naming else 'person-'+action
            batch = db.execute("INSERT INTO admin_log(at,action,photo,event,kind,admin) VALUES(?,?,'','',?,?)",
                               (now(),kind,str(len(selected) if naming else len(ids)),actor)).lastrowid
            for i,p in rows.items():
                if action=='return':
                    db.execute('DELETE FROM person_other WHERE face=?',(i,))
                elif i in selected:
                    if db.execute("""SELECT 1 FROM person_exclusion WHERE face=? AND member=? UNION ALL
                        SELECT 1 FROM person_choice WHERE photo=? AND member=? AND action='confirm'""",(i,member,p,member)).fetchone():
                        raise FileExistsError
                    previous = db.execute('SELECT photo,saved FROM person_face_link WHERE face=?',(i,)).fetchone()
                    if previous and previous[0] != p:
                        raise FileExistsError
                    if not previous or not previous[1]:
                        face_positions.save_position(db,index,i,p,positions[i],None)
                    db.execute("INSERT OR REPLACE INTO person_choice VALUES(?,?,'confirm',?,?,?,?,'')",
                               (i,p,member,batch,actor,now()))
                else:
                    db.execute('INSERT OR REPLACE INTO person_other VALUES(?,?,?,?,?,?)',
                               (i,p,key,'follow' if naming else action,member,batch))
            result = dict(ok=True,member=member,confirmed=len(selected),remaining=len(ids)-len(selected))
            db.execute('INSERT INTO person_request VALUES(?,?,?,?)',(actor,retry,digest(data),json.dumps(result)))
        people.queue_key = None
        if family and getattr(store,'uploads',None):
            store.uploads.set_members(family,language)
        return result
