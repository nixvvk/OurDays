"""Administrator date corrections. Original media and archive files stay unchanged."""
import datetime
import hashlib
import json
import re
import secrets


def digest(value):
    return hashlib.sha256(json.dumps(value,sort_keys=True).encode()).hexdigest()


def project(db, events):
    """Apply the same event partitions to a live read and to a backup snapshot."""
    rules = {}
    for source, photo, target, day in db.execute('SELECT source,photo,target,day FROM photo_dates'):
        rules.setdefault(source,{})[photo] = target,day
    for source, choices in rules.items():
        e = events.get(source)
        if not e:
            continue
        parts = {}
        for photo in e['photos']:
            target = source
            if photo['id'] in choices:
                target, day = choices[photo['id']]
                photo['date'] = day
                if len(day)==10:
                    photo.pop('datePrecision',None)
                else:
                    photo['datePrecision'] = 'year' if day else 'unknown'
            parts.setdefault(target,[]).append(photo)
        for key, rows in parts.items():
            ordered = sorted(rows,key=lambda p:p.get('date',''))
            ids = {p['id'] for p in rows}
            event = dict(e,id=key,photos=ordered,hiddenPhotos=[i for i in e.get('hiddenPhotos',[]) if i in ids],
                         start=ordered[0].get('date','')[:10],end=ordered[-1].get('date','')[:10])
            if key!=source:
                event.update(notes='',kind='day',titleSource='person')
                event.pop('absorbed',None)
            if event.get('cover') not in ids:
                event['cover'] = ordered[0]['id']
            if 'datePrecision' in ordered[0]:
                event['datePrecision'] = ordered[0]['datePrecision']
            else:
                event.pop('datePrecision',None)
            events[key] = event


def guard(db, keys):
    state = [db.execute("SELECT value FROM settings WHERE key='generation'").fetchone()]
    for key in keys:
        for query in ('SELECT * FROM edits WHERE id=?','SELECT * FROM photo_stacks WHERE event=? ORDER BY id',
                      'SELECT * FROM upload_timeline WHERE id=?','SELECT * FROM archive_events WHERE id=?','SELECT * FROM event_cover_vote WHERE event=?',
                      'SELECT * FROM photo_dates WHERE source=? ORDER BY photo'):
            state.append(list(db.execute(query,(key,))))
    state.append(db.execute('SELECT count(*),max(at) FROM admin_purged').fetchone())
    return digest(state)


def plan(admin, db, body):
    source, day = body.get('event'), body.get('date')
    if not isinstance(source,str) or not isinstance(day,str):
        raise ValueError('Invalid request')
    if day and not re.fullmatch('[1-9][0-9]{3}',day):
        try:
            if len(day)!=10 or datetime.date.fromisoformat(day).isoformat()!=day:
                raise ValueError
        except ValueError:
            raise ValueError('Invalid request') from None
    event = next((e for e in admin.store.events() if e['id']==source and not e.get('deleted')),None)
    if not event:
        raise LookupError('Event not found')
    all_ids = {p['id'] for p in event['photos']}-admin.store.purged(db)
    selected = body.get('photos',sorted(all_ids))
    if not isinstance(selected,list) or not selected or any(type(i)!=str for i in selected):
        raise ValueError('Invalid request')
    ids = set(selected)
    if len(ids)!=len(selected) or not ids<=all_ids:
        raise FileExistsError
    stacks = []
    for key,cover,alt,raw in db.execute('SELECT id,cover,alternate,members FROM photo_stacks WHERE event=?',(source,)):
        group = set(json.loads(raw) if raw else (cover,alt))
        if ids & group:
            ids.update(group & all_ids)
            stacks.append(key)
    if body.get('onlyUndated') is True:
        # Never extend a missing-date selection to the entire event or to
        # a dated frame in a stack. Recheck on both preview and apply.
        if not day or 'photos' not in body or any(p.get('date') for p in event['photos'] if p['id'] in ids):
            raise FileExistsError
    root = db.execute('SELECT source FROM photo_dates WHERE target=? LIMIT 1',(source,)).fetchone()
    base = root[0] if root else source
    target = source if ids==all_ids else 'dated-'+digest([source,sorted(ids),day])[:32]
    keys = sorted({base,source,target})
    info = dict(count=len(ids),extra=len(ids)-len(selected),year=day[:4] or 'unknown',event=target)
    snapshot = guard(db,keys)
    ticket = digest([event,snapshot,sorted(ids),day,target])
    return info,ticket,base,keys,sorted(ids),stacks,snapshot


def change(admin, db, action, body, stamp):
    if not getattr(admin.store,'uploads',None):
        raise LookupError('Event not found')
    row = db.execute('SELECT token FROM date_undo').fetchone()
    if action=='get':
        return {'undo':row[0] if row else None}
    if action=='undo':
        db.execute('BEGIN IMMEDIATE')
        saved = db.execute('SELECT token,payload FROM date_undo').fetchone()
        if not saved or saved[0]!=body.get('undo'):
            raise FileExistsError
        prior = json.loads(saved[1])
        if guard(db,prior['keys'])!=prior['guard']:
            raise FileExistsError
        db.executemany('DELETE FROM photo_dates WHERE source=? AND photo=?',[(prior['base'],i) for i in prior['ids']])
        db.executemany('INSERT INTO photo_dates VALUES(?,?,?,?)',prior['rows'])
        db.executemany('UPDATE photo_stacks SET event=? WHERE id=?',[(prior['source'],i) for i in prior['stacks']])
        db.executemany('DELETE FROM edits WHERE id=?',prior['edits'])
        db.execute('DELETE FROM date_undo')
        response = {'ok':True}
    else:
        info,ticket,base,keys,ids,stacks,snapshot = plan(admin,db,body)
        if action=='preview':
            return dict(info,ticket=ticket)
        db.execute('BEGIN IMMEDIATE')
        # Background index updates are unrelated. Recheck the affected rows under the lock.
        if snapshot!=guard(db,keys) or ticket!=body.get('ticket'):
            raise FileExistsError
        source, target = body['event'],info['event']
        selected = set(ids)
        rows = [r for r in db.execute('SELECT * FROM photo_dates WHERE source=?',(base,)) if r[1] in selected]
        db.executemany('INSERT OR REPLACE INTO photo_dates VALUES(?,?,?,?)',[(base,i,target,body['date']) for i in ids])
        edits = []
        if target!=source:
            db.executemany('UPDATE photo_stacks SET event=? WHERE id=?',[(target,i) for i in stacks])
            # Transfer explicit hidden IDs. Independent physical holds follow the photo in project().
            original = db.execute('SELECT payload FROM edits WHERE id=?',(source,)).fetchone()
            payload = json.loads(original[0]) if original else {}
            hidden = set(payload.get('hiddenPhotos',[]))
            if hidden & selected:
                # Retain the source hold as well for a service that does not read date corrections.
                edits = [(target,)]
                db.execute('INSERT INTO edits VALUES(?,?,1,?)',(target,json.dumps({'hiddenPhotos':sorted(hidden & selected)}),stamp))
        token = secrets.token_urlsafe(24)
        prior = dict(base=base,keys=keys,source=source,ids=ids,rows=rows,edits=edits,stacks=stacks,guard=guard(db,keys))
        db.execute('DELETE FROM date_undo')
        db.execute('INSERT INTO date_undo VALUES(?,?)',(token,json.dumps(prior)))
        response = dict(info,undo=token)
    db.execute('INSERT INTO admin_log(at,action,photo,event,kind,admin) VALUES(?,?,?,?,?,?)',
               (stamp,'dates-'+action,'',prior['source'],str(len(prior['ids'])),getattr(admin.actor,'name','') or ''))
    return response
