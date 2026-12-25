"""Private home rules and a reversible regroup of untouched automatic events."""
import contextlib
import datetime as dt
import hashlib
import json
import re
import secrets

MAX_AWAY_KM = 2000


def _home_refs():
    if __package__:
        from . import home_refs
    else:
        import home_refs
    return home_refs


def _photo_shoots():
    if __package__:
        from . import photo_shoots
    else:
        import photo_shoots
    return photo_shoots


def primary_name(names, source, lang=None):
    """Display name for a member: requested language, source language, or any non-empty language."""
    if not isinstance(names, dict):
        return ''
    if lang and names.get(lang):
        return names[lang]
    if names.get(source):
        return names[source]
    return next((v for v in names.values() if v), '')


def repair_member_names(store):
    """Fill missing main-language names once at startup so Preview 5 can still open this album."""
    stamp = dt.datetime.now(dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
    with store.lock, contextlib.closing(store.connect()) as db, db:
        live = store.site_settings(db)
        source = live['site']['sourceLanguage']
        fixed, members = [], []
        for m in live['members']:
            name = dict(m.get('name') or {})
            if not (name.get(source) or '').strip():
                fallback = primary_name(name, source)
                if fallback:
                    name[source] = fallback
                    fixed.append(m['id'])
            members.append({**m, 'name': name})
        if not fixed:
            return []
        db.execute("INSERT OR REPLACE INTO settings VALUES('members',?,?)",
                   (json.dumps(members, ensure_ascii=False), stamp))
        db.execute('INSERT INTO admin_log(at,action,photo,event,kind,admin) VALUES(?,?,?,?,?,?)',
                   (stamp, 'members-main-name', '; '.join('changed: ' + i for i in fixed), '', '', ''))
        return fixed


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


def _edits_manual(db):
    ps = _photo_shoots()
    return {i for i, raw in db.execute('SELECT id,payload FROM edits') if not ps.is_only_separate_off(json.loads(raw))}


def protected(db):
    return _edits_manual(db) | {i for i, in db.execute("""SELECT source FROM photo_dates UNION SELECT event FROM event_cover_vote
        UNION SELECT event FROM event_series_choices UNION SELECT event FROM series UNION SELECT event FROM photo_stacks""")}


def manual(db):
    return _edits_manual(db) | {i for i, in db.execute("""SELECT source FROM photo_dates
        UNION SELECT target FROM photo_dates""")}


def only_kind(before, after):
    """Prove that undo cannot invalidate a referencing stack, series or cover: the two payloads differ only in
    kind, or in photos a person added to a kept trip (marked onTrip) with the dates they widened."""
    left, right = json.loads(before), json.loads(after)
    left.pop('shortTrip', None)
    right.pop('shortTrip', None)
    if left.pop('kind', None) not in ('day', 'trip') or right.pop('kind', None) not in ('day', 'trip'):
        return False
    if left == right:
        return True
    old, new = left.pop('photos', []), right.pop('photos', [])
    ids = {p['id'] for p in old}
    extra = [p for p in new if p['id'] not in ids]
    for side in (left, right):
        side.pop('start', None)
        side.pop('end', None)
    return bool(extra) and all(p.get('onTrip') for p in extra) and [p for p in new if p['id'] in ids] == old and left == right


def placed_only(remove, write, chosen):
    """True when a change moves only the chosen photos: every other photo keeps its companions, and an event
    without a chosen photo keeps its kind."""
    def parts(side):
        out = {}
        for raw in side.values():
            e = json.loads(raw)
            ids = {p['id'] for p in e['photos']}
            rest = frozenset(ids - chosen)
            if rest:
                out.setdefault(rest, []).append((e.get('kind'), bool(ids & chosen)))
        return out
    old, new = parts(remove), parts(write)
    if set(old) != set(new):
        return False
    return all(any(c for _, c in old[r] + new[r]) or {k for k, _ in old[r]} == {k for k, _ in new[r]} for r in old)


def placed_part(remove, write, chosen):
    """Only the events a placement touches: those holding a chosen photo before or after, and the events that
    keep the other photos of those. Every other event stays exactly as it is stored."""
    photos = lambda raw: {p['id'] for p in json.loads(raw)['photos']}
    old = {i: photos(raw) for i, raw in remove.items()}
    new = {i: photos(raw) for i, raw in write.items()}
    keep_old = {i for i, ids in old.items() if ids & chosen}
    keep_new = {i for i, ids in new.items() if ids & chosen}
    while True:
        rests = {frozenset(old[i] - chosen) for i in keep_old} | {frozenset(new[i] - chosen) for i in keep_new}
        rests.discard(frozenset())
        more_old = keep_old | {i for i, ids in old.items() if frozenset(ids - chosen) in rests} | (keep_new & old.keys())
        more_new = keep_new | {i for i, ids in new.items() if frozenset(ids - chosen) in rests} | (keep_old & new.keys())
        if (more_old, more_new) == (keep_old, keep_new):
            break
        keep_old, keep_new = more_old, more_new
    return {i: remove[i] for i in keep_old}, {i: write[i] for i in keep_new}


def joined_photos(before, after):
    old = {p['id'] for p in json.loads(before)['photos']}
    return {p['id'] for p in json.loads(after)['photos']} - old


KEPT_PREFIX = 'kept:'


def _day(text):
    return dt.date.fromisoformat(text[:10])


def _offer_kept_trips(review, groups, photos, standing, group, hidden, located, distance, family, overlay):
    """Add kept trips to the trip questions and explain each question. A kept trip covers the dates of its
    visible photos, one day either side. A lone trip photo near a kept trip is asked instead of left alone.
    Returns {photo id: kept option keys} for validating a pick."""
    one = dt.timedelta(days=1)
    trips = []
    for key, (_raw, e) in standing.items():
        shown = [p for p in e['photos'] if p['id'] not in hidden and p['id'] not in e.get('hiddenPhotos',())]
        if e.get('kind')!='trip' or e.get('deleted') or not shown:
            continue
        days = sorted(_day(p['date']) for p in shown if p.get('date'))
        if not days:
            continue
        who = set().union(*(set(family(p)) for p in shown))
        spots = [p for p in shown if located(p)]
        shown_title = overlay.get(key,{}).get('title') or e.get('title','')
        trips.append(dict(key=KEPT_PREFIX+key, title=shown_title, place=e.get('place',''),
                          first=days[0], last=days[-1], who=who, spots=spots))

    def near(p, require_place):
        d = _day(p['date'])
        found = [t for t in trips if t['first']-one <= d <= t['last']+one]
        if require_place:
            found = [t for t in found if any((d := distance(p,q)) is not None and d <= group['bridgeKm'] for q in t['spots'])]
        return found

    def option(t):
        return dict(key=t['key'], place=t['place'], date=t['first'].isoformat(), kept=True, title=t['title'])

    offers = {}
    lone = {g['photoIds'][0] for g in groups if g.get('kind')=='trip' and len(g['photoIds'])==1 and not g.get('target')}
    for row in list(review['short']):
        p = photos.get(row['photo'])
        if not p or p['id'].removeprefix('upload-') not in lone or p.get('onTrip'):
            continue
        found = near(p, True)
        if found:
            review['short'].remove(row)
            review['pending'].append(dict(photo=row['photo'], date=row['date'], options=[], lone=True))
    # Rebuilt trips are offered by the chooser under the smallest photo id of the trip group.
    rebuilt = {}
    for g in groups:
        if g.get('kind')=='trip' and g['photoIds']:
            shots = [photos['upload-'+i] for i in g['photoIds'] if 'upload-'+i in photos]
            rebuilt[min(g['photoIds'])] = (set().union(*(set(family(q)) for q in shots)) if shots else set(),
                                           min((q['date'][:10] for q in shots), default=''))
    for row in review['pending']:
        p = photos[row['photo']]
        people = set(family(p))
        d = _day(p['date'])
        found = near(p, bool(row.get('lone')))
        row['options'] = [dict(o, kept=False) for o in row['options']] + [option(t) for t in found]
        offers[row['photo']] = {t['key'] for t in found}
        def rank(o):
            who, first = (next(t['who'] for t in found if t['key']==o['key']), o['date']) if o['kept'] else \
                (rebuilt.get(o['key'], (set(), o['date']))[0], rebuilt.get(o['key'], (set(), o['date']))[1] or o['date'])
            return (len(people & who), -abs((d-_day(first)).days) if first else -999, o['kept'])
        best = max(row['options'], key=rank, default=None)
        row['suggested'] = best['key'] if best else ''
        row['trip'] = (best.get('title') or best.get('place','')) if best else ''
        best_who = (next(t['who'] for t in found if t['key']==best['key']) if best['kept'] else rebuilt.get(best['key'],(set(),''))[0]) if best else set()
        row['choices'] = [o['key'] for o in row['options']] + (['own','later'] if row.get('lone') else ['home','own','later'])
        row['reason'] = ([] if located(p) else ['no_location']) + (['near_trip'] if row.get('lone') else ['trip_dates'])
        if people & best_who:
            row['reason'].append('travellers')
    return offers


def regroup(db, uploads, group, homes, hidden, choices=None, *, include_referenced_home=False):
    if __package__:
        from .uploads import whereabouts, NO_LOCATION, trip_evidence, located, home_on, distance, family
    else:
        from uploads import whereabouts, NO_LOCATION, trip_evidence, located, home_on, distance, family
    locked, fixed = protected(db), manual(db)
    home_refs = _home_refs()
    allow_ref_home = bool(include_referenced_home and group['weeklyHomeGroups'] and homes)
    original, photos, owner, taken = {}, {}, {}, set()
    retained, conflicts, kept = {}, [], []
    reserved, fixed_short, confirmed = set(), [], set()
    ref_eligible, short_kept = set(), []
    standing = {}
    # Saved edits overlay the stored events: a removed event is gone, and a new title is only for display.
    overlay = {i:json.loads(raw) for i,raw in db.execute('SELECT id,payload FROM edits')}
    observations = trip_evidence.metadata(db)
    choices = dict(choices or {})
    # A kept trip is never rebuilt, so the generic chooser cannot offer it. Handle those picks here.
    joins = {i: v for i, v in choices.items() if v.startswith(KEPT_PREFIX)}
    for i in joins:
        del choices[i]

    def type_only(key, e, raw):
        """Change only the kind of an event whose members must stay. Located photos decide; photos without a
        location never block. Returns the reason the kind could not be decided, or ''."""
        explicit = (e.get('manualGroup') or e.get('absorbed') or any(p.get('onTrip') for p in e['photos'])
                    or (len(e['photos'])==1 and choices.get(e['photos'][0]['id'])=='confirm'))
        shown = [p for p in e['photos'] if p['id'] not in hidden and p['id'] not in e.get('hiddenPhotos',())]
        places = [whereabouts(p,homes,group['awayKm']) for p in shown]
        sure = [w for w in places if w]
        enough = len(sure)>=2 or (len(shown)==1 and len(sure)==1)
        if 'home' in sure and 'away' in sure:
            conflicts.append(dict(id=key,title=e['title'],home=places.count('home'),
                                  away=places.count('away'),unknown=places.count('')))
            reason = 'mixed'
        elif not sure and any(located(p) and not home_on(p['date'],homes) for p in shown):
            reason = 'noHome'
        elif sure and not enough:
            reason = 'tooFew'
        else:
            reason = ''
        kind = None if reason or not sure or explicit else 'trip' if sure[0]=='away' else 'day'
        if kind and e.get('kind') in ('day','trip') and e['kind']!=kind:
            e['kind'] = kind
            if kind=='day':
                e.pop('shortTrip',None)
                retained[key] = (raw,json.dumps(e))
            elif len(e['photos'])==1 and (observations.get(e['photos'][0]['id'],(None,None))[1] or 0)>1000:
                e['kind'] = 'day'
            else:
                if len(e['photos'])==1:
                    e['shortTrip']=True
                retained[key] = (raw,json.dumps(e))
        if reason and not explicit and (reason!='noHome' or e.get('kind')!='trip'):
            dates = sorted({p['date'][:10] for p in shown if p.get('date')})
            kept.append(dict(id=key,title=e['title'],kind=e.get('kind',''),reason=reason,
                             start=dates[0] if dates else e.get('start',''),end=dates[-1] if dates else e.get('end',''),
                             home=places.count('home'),away=places.count('away'),unknown=places.count('')))

    def reserve(e, key, raw):
        if e.get('deleted') or overlay.get(key,{}).get('deleted') or e.get('kind')!='trip':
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
        if _photo_shoots().is_separate(e, overlay.get(key)):
            continue
        if (e.get('deleted') or overlay.get(key,{}).get('deleted') or not key.startswith('uploaded-event-')
                or any(not p['id'].startswith('upload-') for p in e['photos'])):
            reserve(e,key,raw)
            continue
        person_edited = (key in fixed or e.get('titleSource') != 'auto'
                         or any(e.get(k) for k in ('notes', 'absorbed', 'manualGroup', 'hiddenPhotos', 'datePrecision'))
                         or any(p.get('onTrip') or p.get('groupChoice') is True or p['id'] in hidden for p in e['photos']))
        ref_only = (key in locked) and not person_edited
        if person_edited or (ref_only and not (allow_ref_home and e.get('kind') == 'day')):
            # Never move the frames of an edited or ineligible referenced event. Only its kind may follow its locations.
            type_only(key, e, raw)
            reserve(e, key, raw)
            standing[key] = (raw, e)
            if allow_ref_home and person_edited and e.get('kind') == 'day' and not key.startswith('uploaded-event-week-'):
                shown = [p for p in e['photos'] if p['id'] not in hidden and p['id'] not in e.get('hiddenPhotos', ())]
                sure = [w for w in (whereabouts(p, homes, group['awayKm']) for p in shown) if w]
                if sure and all(w == 'home' for w in sure):
                    short_kept.append(dict(id=key, title=overlay.get(key, {}).get('title') or e.get('title', ''),
                                           start=e.get('start', ''), end=e.get('end', ''), reason='edited'))
            continue
        if ref_only:
            shown = [p for p in e['photos'] if p['id'] not in hidden and p['id'] not in e.get('hiddenPhotos', ())]
            places = [whereabouts(p, homes, group['awayKm']) for p in shown]
            sure = [w for w in places if w]
            if sure and all(w == 'home' for w in sure):
                ref_eligible.add(key)
            else:
                type_only(key, e, raw)
                reserve(e, key, raw)
                standing[key] = (raw, e)
                if (not sure and not any(located(p) for p in shown) and not key.startswith('uploaded-event-week-')
                        and any(home_on(p['date'], homes) for p in shown if p.get('date'))):
                    short_kept.append(dict(id=key, title=overlay.get(key, {}).get('title') or e.get('title', ''),
                                           start=e.get('start', ''), end=e.get('end', ''), reason='noLocation'))
                continue
        original[key] = raw
        for p in e['photos']:
            photos[p['id']] = p
            owner[p['id']] = key
    rules = (homes, group['awayKm'], group['bridgeKm'], group['weeklyHomeGroups'])
    while True:
        review, inferred = {}, set()
        groups = uploads.auto_groups(list(photos.values()), digest(sorted(photos)), rules=rules,
            data=observations, review=review, choices=choices, inferred=inferred, reserved=reserved)
        if not ref_eligible:
            break
        pending_ids = {r['photo'] for r in review.get('pending', ())} | {r['photo'] for r in review.get('short', ())}
        photo_to_dest, photo_kind = {}, {}
        for idx, g in enumerate(groups):
            for short_id in g['photoIds']:
                pid = 'upload-' + short_id
                photo_to_dest[pid] = idx
                photo_kind[pid] = g.get('kind')
        rejected = []
        for key in sorted(ref_eligible):
            e = json.loads(original[key])
            pids = [p['id'] for p in e['photos']]
            if home_refs.would_cut(db, key, photo_to_dest):
                rejected.append((key, 'splitStack'))
            elif any(pid in pending_ids or photo_kind.get(pid) != 'day' for pid in pids):
                rejected.append((key, ''))
        if not rejected:
            break
        for key, why in rejected:
            ref_eligible.remove(key)
            raw = original.pop(key)
            e = json.loads(raw)
            for p in e['photos']:
                photos.pop(p['id'], None)
                owner.pop(p['id'], None)
            type_only(key, e, raw)
            reserve(e, key, raw)
            standing[key] = (raw, e)
            if why and not key.startswith('uploaded-event-week-'):
                short_kept.append(dict(id=key, title=overlay.get(key, {}).get('title') or e.get('title', ''),
                                       start=e.get('start', ''), end=e.get('end', ''), reason=why))
    used = review.pop('used') | confirmed
    if set(choices) - used:
        raise Stale(set(choices) - used, 'a chosen photo is no longer an open trip question')
    if used - set(choices):
        raise FileExistsError('the grouping used a choice that was not given')
    offers = _offer_kept_trips(review, groups, photos, standing, group, hidden, located, distance, family, overlay)
    stale = {pid for pid, pick in joins.items() if pick not in offers.get(pid, ())}
    if stale:
        raise Stale(stale, 'a kept trip is no longer offered for a chosen photo')
    joined = set()
    for pid, pick in joins.items():
        key = pick[len(KEPT_PREFIX):]
        raw, e = standing[key]
        p = photos.pop(pid)
        owner.pop(pid)
        short = pid.removeprefix('upload-')
        g = next(g for g in groups if short in g['photoIds'])
        g['photoIds'].remove(short)
        p['onTrip'] = True
        e['photos'] = sorted(e['photos']+[p],key=lambda q:(q['date'],q['id']))
        e['start'], e['end'] = min(e['start'],p['date'][:10]), max(e['end'],p['date'][:10])
        e.pop('shortTrip',None)
        retained[key] = (raw,json.dumps(e))
        joined.add(pid)
    groups = [g for g in groups if g['photoIds']]
    review['pending'] = [r for r in review['pending'] if r['photo'] not in joined]
    review['short'] = [r for r in review['short'] if r['photo'] not in joined]
    for p in photos.values():
        p.pop('locationInferred',None)
        if p['id'] in inferred:
            p['locationInferred']=True
    for row in review['pending']+review['short']:
        row['thumb']=photos[row['photo']]['thumb']
        row.setdefault('full',photos[row['photo']].get('src') or photos[row['photo']].get('preview') or photos[row['photo']]['thumb'])
    review['short'].extend(fixed_short)
    result = {}
    moved = len(joined)
    week_sources = set()
    for g in groups:
        rows = sorted([photos['upload-'+i] for i in g['photoIds']],key=lambda p:(p['date'],p['id']))
        origin = owner[rows[0]['id']]
        old = json.loads(original[origin])
        same = len(rows)==len(old['photos']) and all(owner[p['id']]==origin for p in rows)
        is_week = bool(g.get('id', '').startswith('uploaded-event-week-'))
        promote_week = (allow_ref_home and same and is_week and not origin.startswith('uploaded-event-week-')
                        and not (g['id'] in taken and g['id'] not in original))
        key = g['id'] if promote_week else (origin if same else g['id'])
        if not same and (not key or (key in taken and key not in original)):
            key = 'uploaded-event-'+digest(sorted(p['id'] for p in rows))[:32]
        if key in result or (key in taken and key not in original) or (key in locked and key not in original):
            raise FileExistsError('a regrouped event would replace a protected or existing event')
        if is_week:
            for p in rows:
                src = owner[p['id']]
                if not src.startswith('uploaded-event-week-') and json.loads(original[src]).get('kind') == 'day':
                    week_sources.add(src)
        moved += sum(owner[p['id']]!=key and p['id'] not in hidden for p in rows)
        short = g['kind']=='trip' and len(rows)==1 and not rows[0].get('onTrip')
        same_payload = same and key==origin and rows==sorted(old['photos'],key=lambda p:(p['date'],p['id']))
        named = {k: g[k] for k in ('titleUk', 'placeSource') if g.get(k)}
        if (same_payload and bool(old.get('shortTrip'))==short and old.get('kind')==g['kind'] and old.get('title')==g['title']
                and old.get('place')==g['place'] and all(old.get(k)==named.get(k) for k in ('titleUk','placeSource'))):
            result[key] = original[key]
            continue
        for p in rows:
            p['place'] = g['place']
            p['country'] = uploads.country(p) or uploads.country_from_place(g['place']) or NO_LOCATION
        default_cover = next((p['id'] for p in rows if p.get('media') != 'video'), rows[0]['id'])
        result[key] = json.dumps(dict(id=key, title=g['title'], titleSource='auto', kind=g['kind'], place=g['place'],
            notes='', start=rows[0]['date'][:10], end=rows[-1]['date'][:10], photos=rows,
            cover=old['cover'] if same else default_cover, hiddenPhotos=[],**({'shortTrip':True} if short else {}), **named))
    if sorted('upload-'+i for g in groups for i in g['photoIds'])!=sorted(photos):
        raise FileExistsError('the regrouped events do not hold every photo exactly once')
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
    counts['kept'] = kept
    counts.update(review)
    for key in list(original):
        if original[key]==result.get(key):
            del original[key],result[key]
    counts['shortHomeJoined'] = sum(1 for src in week_sources if src in original) if allow_ref_home else 0
    counts['shortHomeKept'] = short_kept
    counts['restedCovers'] = home_refs.rested_covers(db, original, result) if allow_ref_home else 0
    return counts,original,result


class NotOpen(ValueError):
    """A chosen photo is no longer an open trip question."""


class Stale(FileExistsError):
    """Some chosen photos are no longer open trip questions under the current album, or the kept trip chosen for
    them is no longer offered. Names only those photos, so the other choices of the same answer can still go."""
    def __init__(self, ids, why):
        super().__init__(why)
        self.ids = frozenset(ids)


def inputs(db):
    """Everything a regroup reads from the database: events, grouping rules, hidden and removed photos, manual
    edits, stacks, series and covers, and the undo slot. The revision triggers bump these keys on every change.
    Background work that touches nothing here (face and pet recognition, privacy checks, thumbnails, logs) must not
    turn an answer into a conflict: on a busy album that made every answer fail."""
    return digest(db.execute("""SELECT key,value FROM settings WHERE key LIKE 'grouping.%' OR key IN ('generation',
        'revision.uploads','revision.edits','revision.grouping','revision.holds','revision.purged','revision.removed',
        'revision.stacks','revision.covers') ORDER BY key""").fetchall() + db.execute('SELECT token FROM home_undo').fetchall())


def change(admin, db, action, body, stamp, *, retry=3, still=None):
    uploads = getattr(admin.store,'uploads',None)
    if not uploads:
        raise LookupError('Event not found')
    version = inputs(db)
    row = db.execute('SELECT token FROM home_undo').fetchone()
    if action=='get':
        return dict(settings(db, uploads),undo=row[0] if row else None)
    if action=='undo':
        home_refs = _home_refs()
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
        added = set().union(*(joined_photos(before[i],current[i]) for i in safe)) if safe else set()
        referenced = {i for raw, in db.execute('SELECT photos FROM series') for i in json.loads(raw)}
        referenced |= {i for i, in db.execute('SELECT photo FROM event_cover_vote')}
        for cover, alternate, members in db.execute('SELECT cover,alternate,members FROM photo_stacks'):
            referenced |= {cover, alternate, *json.loads(members or '[]')}
        if snapshot.get('refs') is not None:
            if ({i:digest(raw) for i,raw in current.items()}!=after or (changed & manual(db))-markers-safe
                    or added & {r if r.startswith('upload-') else 'upload-'+r for r in referenced}):
                home_refs.event_changed()
            home_refs.restore(db, snapshot['refs'],
                              {i: v for i, v in before.items() if i not in safe},
                              {i: v for i, v in after.items() if i not in safe})
        elif ({i:digest(raw) for i,raw in current.items()}!=after or (changed & manual(db))-markers-safe
                or (changed & protected(db))-safe or added & {r if r.startswith('upload-') else 'upload-'+r for r in referenced}):
            raise FileExistsError
        db.execute("DELETE FROM settings WHERE key LIKE 'grouping.%'")
        db.executemany('INSERT INTO settings VALUES(?,?,?)',snapshot['settings'])
        if 'offerDone' in snapshot:
            db.execute("DELETE FROM settings WHERE key='overview.shortHomeOfferDone'")
            if snapshot['offerDone']:
                db.execute('INSERT INTO settings VALUES(?,?,?)', snapshot['offerDone'])
        response = {'ok':True}
        remove, write = after, before
        db.execute('DELETE FROM home_undo')
    else:
        def plan():
            if action=='place':
                # One answer from the trip questions, applied with the saved rules and nothing else.
                new, clean = check(settings(db, uploads))
                picks = body.get('choices')
                if (not isinstance(picks,dict) or not picks or not all(isinstance(k,str) and isinstance(v,str) for k,v in picks.items())
                        or any(v in ('later','') for v in picks.values())):
                    raise ValueError('Invalid request')
                lone = set()
                if 'own' in picks.values():
                    # A lone trip photo is already its own event: "its own event" confirms that short trip.
                    lone = {r['photo'] for r in regroup(db,uploads,new['grouping'],clean,admin.hidden_ids())[0]['pending'] if r.get('lone')}
                choices = {k:(('confirm' if k in lone else 'separate') if v=='own' else v) for k,v in picks.items()}
            else:
                new, clean = check(body)
                if any(h['lat'] == h['lon'] == 0 for h in clean):
                    raise ValueError('Choose the town of this home. 0,0 is not a place')
                choices=body.get('choices',{})
            if not isinstance(choices,dict) or not all(isinstance(v,str) for v in choices.values()):
                raise ValueError('Invalid request')
            skipped = set()
            while True:
                try:
                    counts, remove, write = regroup(db, uploads, new['grouping'], clean, admin.hidden_ids(), choices,
                                                    include_referenced_home=(action in ('preview', 'apply')))
                    break
                except Stale as e:
                    gone = e.ids & choices.keys()
                    # "Add all" answers many questions at once. Placing some photos can close or change the question
                    # of another one, for example when its nearby trip is no longer offered. Leave only those open
                    # and place the rest; a skipped photo stays where it is, and the check below makes sure of that.
                    if action=='place' and gone and len(gone)<len(choices):
                        skipped |= gone
                        choices = {k: v for k, v in choices.items() if k not in gone}
                        continue
                    error = e
                except FileExistsError as e:
                    error = e
                if action!='place':
                    raise error
                open_now = {r['photo'] for r in regroup(db,uploads,new['grouping'],clean,admin.hidden_ids())[0]['pending']}
                stuck = sorted(set(choices)-open_now)
                if stuck:
                    raise NotOpen('This photo is no longer an open trip question: its event was changed by hand, or the '
                                     'photo was placed already. Move it from its event instead.') from None
                raise error
            if action=='place' and not placed_only(remove, write, set(choices)):
                raise ValueError('Other photos would move too. Open Homes and trips and preview the changes first.')
            if action=='place':
                remove, write = placed_part(remove, write, set(choices))
                counts = dict(counts, placed=sorted(choices), skipped=len(skipped))
            return new, clean, choices, counts, remove, write
        new, clean, choices, counts, remove, write = plan()
        prior = db.execute("SELECT * FROM settings WHERE key LIKE 'grouping.%' ORDER BY key").fetchall()
        generation = db.execute("SELECT value FROM settings WHERE key='generation'").fetchone()
        ticket = digest([generation,prior,new,counts,remove,write,row,choices])
        # A preview writes nothing. Apply recomputes this ticket and checks
        # for concurrent writes under the lock before changing the album.
        if action=='preview':
            return dict(counts,ticket=ticket)
        db.execute('BEGIN IMMEDIATE')
        if inputs(db)!=version:
            if action=='place':
                # On a busy album background passes (covers, privacy and document checks, new uploads) change these
                # inputs all the time, so a recalculation outside the lock could never catch up. Recalculate once
                # under the write lock, where nothing else can change, and apply that result. It is checked the same
                # way as the first one: each choice must still be an open question, only the chosen photos may move,
                # and an edit to an affected event or a choice that no longer fits leaves that photo where it is.
                # Requiring the very same events as before refused every answer while such a pass ran.
                try:
                    again = plan()
                except ValueError as e:
                    raise FileExistsError(f'recalculated under the lock: {e}'[:160]) from None
                if (generation!=db.execute("SELECT value FROM settings WHERE key='generation'").fetchone()
                        or prior!=db.execute("SELECT * FROM settings WHERE key LIKE 'grouping.%' ORDER BY key").fetchall()):
                    raise FileExistsError('the grouping rules changed meanwhile')
                new, clean, choices, counts, remove, write = again
            else:
                # Recalculate outside the transaction. Every attempt still needs the original ticket.
                db.rollback()
                if retry:
                    return change(admin, db, action, body, stamp, retry=retry-1, still=still)
                raise FileExistsError
        # The caller's own snapshot (the trip questions list) must still hold under the lock, so nothing
        # written between its last check and this calculation slips through.
        if still is not None and not still(db):
            raise FileExistsError('the trip questions list was answered or rebuilt meanwhile')
        if action!='place' and ticket!=body.get('ticket'):
            raise FileExistsError
        token = secrets.token_urlsafe(24)
        unchanged = {i for i in remove.keys() & write.keys() if only_kind(remove[i], write[i])}
        moved_remove = {i: v for i, v in remove.items() if i not in unchanged}
        moved_write = {i: v for i, v in write.items() if i not in unchanged}
        refs_undo = (_home_refs().move(db, moved_remove, moved_write, stacks_follow_fn=getattr(uploads, 'stacks_follow', None))
                     if action == 'apply' and (moved_remove or moved_write) else None)
        payload = dict(before=remove,after={i:digest(v) for i,v in write.items()},settings=prior)
        if refs_undo is not None:
            payload['refs'] = refs_undo
        rows_to_save = [('grouping.'+key,json.dumps(value),stamp) for key,value in
                        dict(new['grouping'],homes=clean,custom=new).items()]
        if action == 'apply' and counts.get('shortHomeJoined', 0) > 0:
            prior_offer = db.execute("SELECT * FROM settings WHERE key='overview.shortHomeOfferDone'").fetchone()
            payload['offerDone'] = list(prior_offer) if prior_offer else None
            rows_to_save.append(('overview.shortHomeOfferDone', 'true', stamp))
        db.execute('DELETE FROM home_undo')
        db.execute('INSERT INTO home_undo VALUES(?,?)',(token,json.dumps(payload)))
        db.executemany('INSERT OR REPLACE INTO settings VALUES(?,?,?)',rows_to_save)
        response = dict(counts,undo=token)
    db.executemany('DELETE FROM upload_events WHERE id=?',[(key,) for key in remove])
    db.executemany('INSERT INTO upload_events VALUES(?,?)',write.items())
    db.execute('INSERT INTO admin_log(at,action,photo,event,kind,admin) VALUES(?,?,?,?,?,?)',
               (stamp,'homes-'+action,'','','',getattr(admin.actor,'name','') or ''))
    admin.cache_key = None
    return response


def questions(admin, db):
    """The open trip questions under the saved rules, as the preview lists them in `pending`. Writes nothing."""
    uploads = getattr(admin.store,'uploads',None)
    if not uploads:
        return []
    new, clean = check(settings(db, uploads))
    return regroup(db,uploads,new['grouping'],clean,admin.hidden_ids())[0]['pending']
