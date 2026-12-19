"""Private home rules and a reversible regroup of untouched automatic events."""
import datetime as dt
import hashlib
import json
import re
import secrets

MAX_AWAY_KM = 2000


def member_group(member, previous=None):
    """Old editors omit group. Preserve an existing choice unless the kind changed."""
    kind = member.get('kind', 'person')
    previous = previous or {}
    groups = ('pets',) if kind == 'pet' else ('family', 'relatives', 'friends')
    prior = previous.get('group') if previous.get('kind', 'person') == kind else None
    group = member.get('group', prior or groups[0])
    if kind not in ('person', 'pet') or group not in groups:
        raise ValueError('Invalid groups')
    return group


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def settings(db, uploads):
    saved = db.execute("SELECT value FROM settings WHERE key='grouping.custom'").fetchone()
    if saved:
        return json.loads(saved[0])
    homes, away = uploads.trip_settings(db)
    bridge, weekly = uploads.group_settings()
    rows = [dict(h, **{k:None if h[k] == day else h[k] for k, day in
                       [('from','0001-01-01'),('until','9999-12-31')]}) for h in homes]
    return dict(homes=rows, grouping=dict(awayKm=away, bridgeKm=bridge, weeklyHomeGroups=weekly))


def check(raw):
    try:
        from .uploads import clean_homes
    except ImportError:
        from uploads import clean_homes
    homes, group = raw.get('homes'), raw.get('grouping')
    if not isinstance(group, dict) or set(group) != {'awayKm','bridgeKm','weeklyHomeGroups'}:
        raise ValueError('Invalid request')
    for key, low, high in [('awayKm',1,MAX_AWAY_KM), ('bridgeKm',0,20000)]:
        if type(group[key]) not in (int,float) or not low <= group[key] <= high:
            raise ValueError('Invalid request')
    if type(group['weeklyHomeGroups']) is not bool:
        raise ValueError('Invalid request')
    clean = clean_homes(homes)
    for i, (h, entry) in enumerate(zip(clean, homes)):
        if (set(entry)-set(h) or any(type(entry[k]) is not str or h[k]!=entry[k] for k in ('id','name','place') if k in entry)
            or not re.fullmatch('[a-zA-Z0-9_-]{1,32}', h['id']) or h['from']>h['until']
            or any(entry.get(k) is not None and (entry[k]!=h[k] or len(h[k])!=10) for k in ('from','until'))
            or any(o['id']==h['id'] or max(h['from'],o['from'])<=min(h['until'],o['until']) for o in clean[:i])):
            raise ValueError('Invalid request')
    # A home label, address or identifiable key must never become an event title or URL.
    private = [dict(h, id=digest(h['id'])[:16], name='', place='') for h in clean]
    return {'homes':homes, 'grouping':group}, private


def protected(db):
    return {i for i, in db.execute("""SELECT id FROM edits UNION SELECT source FROM photo_dates UNION SELECT event FROM event_cover_vote
        UNION SELECT event FROM event_series_choices UNION SELECT event FROM series UNION SELECT event FROM photo_stacks""")}


def manual(db):
    return {i for i, in db.execute("""SELECT id FROM edits UNION SELECT source FROM photo_dates
        UNION SELECT target FROM photo_dates""")}


def only_kind(before, after):
    """Prove that undo cannot invalidate a referencing stack, series or cover."""
    left, right = json.loads(before), json.loads(after)
    left.pop('shortTrip', None)
    right.pop('shortTrip', None)
    return (left.pop('kind', None) in ('day', 'trip') and right.pop('kind', None) in ('day', 'trip')
            and left == right)


def regroup(db, uploads, group, homes, hidden, choices=None):
    if __package__:
        from .uploads import whereabouts, NO_LOCATION, trip_evidence
    else:
        from uploads import whereabouts, NO_LOCATION, trip_evidence
    locked, fixed = protected(db), manual(db)
    original, photos, owner, taken = {}, {}, {}, set()
    retained, conflicts = {}, []
    reserved, fixed_short, confirmed = set(), [], set()
    observations = trip_evidence.metadata(db)

    def reserve(e, key, raw):
        if e.get('deleted') or e.get('kind')!='trip':
            return
        visible = [p for p in e['photos'] if p['id'] not in hidden and p['id'] not in e.get('hiddenPhotos',())]
        reserved.update(p['date'][:10] for p in visible if p.get('date'))
        # A manual title or cover must not strand the sole photo outside the feed.
        if len(e['photos'])==1 and visible and e.get('shortTrip'):
            p = visible[0]
            fixed_short.append(dict(photo=p['id'],date=p['date'],place=e.get('place',''),thumb=p['thumb']))
            if (choices or {}).get(p['id'])=='confirm':
                confirmed.add(p['id'])
                e.pop('shortTrip')
                retained[key] = (raw,json.dumps(e))
    for key, raw in db.execute('SELECT id,payload FROM upload_events ORDER BY id'):
        taken.add(key)
        e = json.loads(raw)
        if (key in fixed or not key.startswith('uploaded-event-') or e.get('titleSource')!='auto'
            or any(e.get(k) for k in ('notes','absorbed','manualGroup','hiddenPhotos','deleted','datePrecision'))
            or any(p.get('onTrip') or p.get('groupChoice') is True or p['id'] in hidden or not p['id'].startswith('upload-') for p in e['photos'])):
            reserve(e,key,raw)
            continue
        if key in locked:
            # Never move the frames inside a referenced event.
            places = [whereabouts(p,homes,group['awayKm']) for p in e['photos']]
            if len(set(places))>1:
                conflicts.append(dict(id=key,title=e['title'],home=places.count('home'),
                                      away=places.count('away'),unknown=places.count('')))
            places = set(places)
            kind = 'trip' if places=={'away'} else 'day' if places=={'home'} else None
            if kind and e.get('kind') in ('day','trip') and e['kind']!=kind:
                e['kind'] = kind
                if kind=='day':
                    e.pop('shortTrip',None)
                elif len(e['photos'])==1:
                    if (observations.get(e['photos'][0]['id'],(None,None))[1] or 0)>1000:
                        continue
                    e['shortTrip']=True
                retained[key] = (raw,json.dumps(e))
            reserve(e,key,raw)
            continue
        original[key] = raw
        for p in e['photos']:
            photos[p['id']] = p
            owner[p['id']] = key
    rules = (homes,group['awayKm'],group['bridgeKm'],group['weeklyHomeGroups'])
    review,inferred = {},set()
    groups = uploads.auto_groups(list(photos.values()),digest(sorted(photos)),rules=rules,
        data=observations,review=review,choices=choices,inferred=inferred,reserved=reserved)
    if set(choices or {})!=review.pop('used') | confirmed:
        raise FileExistsError
    for p in photos.values():
        p.pop('locationInferred',None)
        if p['id'] in inferred:
            p['locationInferred']=True
    for row in review['pending']+review['short']:
        row['thumb']=photos[row['photo']]['thumb']
    review['short'].extend(fixed_short)
    result = {}
    moved = 0
    for g in groups:
        rows = sorted([photos['upload-'+i] for i in g['photoIds']],key=lambda p:(p['date'],p['id']))
        origin = owner[rows[0]['id']]
        old = json.loads(original[origin])
        same = len(rows)==len(old['photos']) and all(owner[p['id']]==origin for p in rows)
        key = origin if same else g['id']
        if not same and (not key or key in taken):
            key = 'uploaded-event-'+digest(sorted(p['id'] for p in rows))[:32]
        if key in result or (key in taken and key not in original) or key in locked:
            raise FileExistsError
        moved += sum(owner[p['id']]!=key and p['id'] not in hidden for p in rows)
        short = g['kind']=='trip' and len(rows)==1 and not rows[0].get('onTrip')
        same_payload = same and rows==sorted(old['photos'],key=lambda p:(p['date'],p['id']))
        if same_payload and bool(old.get('shortTrip'))==short and old.get('kind')==g['kind'] and old.get('title')==g['title'] and old.get('place')==g['place']:
            result[key] = original[key]
            continue
        for p in rows:
            p['place'] = g['place']
            p['country'] = uploads.country(p) or uploads.country_from_place(g['place']) or NO_LOCATION
        result[key] = json.dumps(dict(id=key, title=g['title'], titleSource='auto', kind=g['kind'], place=g['place'],
            notes='', start=rows[0]['date'][:10], end=rows[-1]['date'][:10], photos=rows,
            cover=old['cover'] if same else rows[0]['id'], hiddenPhotos=[],**({'shortTrip':True} if short else {})))
    if sorted('upload-'+i for g in groups for i in g['photoIds'])!=sorted(photos):
        raise FileExistsError
    for key,(old,new) in retained.items():
        original[key],result[key] = old,new
    # Match the library's visible events. A day can become a trip without changing ID.
    def visible(event):
        excluded = set(event.get('hiddenPhotos', []))
        return not event.get('deleted') and any(p['id'] not in hidden and p['id'] not in excluded
                                                for p in event['photos'])

    before = {e['id']: e.get('kind') for e in uploads.events() if visible(e)}
    after = {key: kind for key, kind in before.items() if key not in original}
    for key, raw in result.items():
        event = json.loads(raw)
        if visible(event):
            after[key] = event.get('kind')
    counts = dict(before=len(before), after=len(after), moved=moved,
                  tripsBefore=sum(k == 'trip' for k in before.values()),
                  tripsAfter=sum(k == 'trip' for k in after.values()))
    counts['typeOnly'] = len(retained)
    counts['mixed'] = conflicts
    counts.update(review)
    for key in list(original):
        if original[key]==result.get(key):
            del original[key],result[key]
    return counts,original,result


def change(admin, db, action, body, stamp, *, retry=3):
    uploads = getattr(admin.store,'uploads',None)
    if not uploads:
        raise LookupError('Event not found')
    version = db.execute('PRAGMA data_version').fetchone()
    row = db.execute('SELECT token FROM home_undo').fetchone()
    if action=='get':
        return dict(settings(db, uploads),undo=row[0] if row else None)
    if action=='undo':
        db.execute('BEGIN IMMEDIATE')
        saved = db.execute('SELECT payload FROM home_undo WHERE token=?',(body.get('undo') if type(body.get('undo')) is str else '',)).fetchone()
        if not saved:
            raise FileExistsError
        snapshot = json.loads(saved[0])
        before, after = snapshot['before'], snapshot['after']
        changed = before.keys() | after.keys()
        current = {i:raw for i,raw in db.execute('SELECT id,payload FROM upload_events') if i in changed}
        safe = {i for i in current.keys() & before.keys() if only_kind(before[i],current[i])}
        # A short-trip confirmation leaves all manual edits and references untouched.
        markers = {i for i in safe if json.loads(before[i]).get('shortTrip') and
                   dict(json.loads(current[i]),shortTrip=True)==json.loads(before[i])}
        if ({i:digest(raw) for i,raw in current.items()}!=after or (changed & manual(db))-markers
                or (changed & protected(db))-safe):
            raise FileExistsError
        db.execute("DELETE FROM settings WHERE key LIKE 'grouping.%'")
        db.executemany('INSERT INTO settings VALUES(?,?,?)',snapshot['settings'])
        response = {'ok':True}
        remove, write = after, before
        db.execute('DELETE FROM home_undo')
    else:
        new, clean = check(body)
        choices=body.get('choices',{})
        if not isinstance(choices,dict) or not all(isinstance(v,str) for v in choices.values()):
            raise ValueError('Invalid request')
        counts, remove, write = regroup(db,uploads,new['grouping'],clean,admin.hidden_ids(),choices)
        prior = db.execute("SELECT * FROM settings WHERE key LIKE 'grouping.%' ORDER BY key").fetchall()
        generation = db.execute("SELECT value FROM settings WHERE key='generation'").fetchone()
        ticket = digest([generation,prior,new,counts,remove,write,row,choices])
        # A preview writes nothing. Apply recomputes this ticket and checks
        # for concurrent writes under the lock before changing the album.
        if action=='preview':
            return dict(counts,ticket=ticket)
        db.execute('BEGIN IMMEDIATE')
        if db.execute('PRAGMA data_version').fetchone()!=version:
            # Recalculate outside the transaction. Every attempt still needs the original ticket.
            db.rollback()
            if retry:
                return change(admin, db, action, body, stamp, retry=retry-1)
            raise FileExistsError
        if ticket!=body.get('ticket'):
            raise FileExistsError
        token = secrets.token_urlsafe(24)
        db.execute('DELETE FROM home_undo')
        db.execute('INSERT INTO home_undo VALUES(?,?)',(token,json.dumps(dict(before=remove,
            after={i:digest(v) for i,v in write.items()},settings=prior))))
        db.executemany('INSERT OR REPLACE INTO settings VALUES(?,?,?)',
            [('grouping.'+key,json.dumps(value),stamp) for key,value in
             dict(new['grouping'],homes=clean,custom=new).items()])
        response = dict(counts,undo=token)
    db.executemany('DELETE FROM upload_events WHERE id=?',[(key,) for key in remove])
    db.executemany('INSERT INTO upload_events VALUES(?,?)',write.items())
    db.execute('INSERT INTO admin_log(at,action,photo,event,kind,admin) VALUES(?,?,?,?,?,?)',
               (stamp,'homes-'+action,'','','',getattr(admin.actor,'name','') or ''))
    admin.cache_key = None
    return response
