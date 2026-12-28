"""Carry out answers from "Photos to decide" in the events as they are stored.

A fresh grouping of the whole album (home_rules.regroup) only says which photos are open questions and what was offered
for them. It is never written here. So an event that a grouping of today would make differently, also the chosen trip
itself, stays as it is and cannot block an answer: the chosen photos move, and nothing else does."""
import datetime as dt
import json

if __package__:
    from . import home_rules, photo_shoots, trip_places
else:
    import home_rules
    import photo_shoots
    import trip_places

# Why one photo stays a question. The page translates these texts (locales/messages.tsv).
CLOSED = 'This photo is no longer an open trip question: its event was changed by hand, or the photo was placed already. Move it from its event instead.'
GONE = 'This choice is no longer offered for the photo. Choose again.'
MIXED = 'This trip is not an event of its own yet: its photos are still together with photos from home. Open Homes and trips and preview the changes first.'


class Refused(ValueError):
    """None of the answers can be carried out. `answer` goes to the page with the error."""
    def __init__(self, problems):
        super().__init__(problems[0]['error'])
        self.answer = dict(problems=problems)


def _uploads():
    if __package__:
        from . import trip_rules
    else:
        import trip_rules
    return trip_rules


def _day(text):
    return dt.date.fromisoformat(text[:10])


class Album:
    """The stored events, and the few of them that the answers change."""
    def __init__(self, admin, db, uploads, group, homes, chosen):
        self.uploads, self.rules = uploads, (homes, group['awayKm'], group['bridgeKm'], group['weeklyHomeGroups'])
        self.hidden, self.chosen = admin.hidden_ids(), chosen
        self.stored = dict(db.execute('SELECT id,payload FROM upload_events ORDER BY id'))
        self.events = {i: json.loads(raw) for i, raw in self.stored.items()}
        self.edits = {i: json.loads(raw) for i, raw in db.execute('SELECT id,payload FROM edits')}
        self.owner = {p['id']: i for i, e in self.events.items() for p in e['photos']}
        self.touched, self.moved = set(), 0

    def shown(self, event):
        return [p for p in event['photos'] if p['id'] not in self.hidden and p['id'] not in event.get('hiddenPhotos', ())]

    def open(self, key):
        """A photo can join this event. Never a deleted one, a photo shoot or an event of the original archive."""
        event, edit = self.events[key], self.edits.get(key, {})
        return (key.startswith('uploaded-event-') and not event.get('deleted') and not edit.get('deleted')
                and not event.get('datePrecision') and not photo_shoots.is_separate(event, edit))

    def untouched(self, key):
        """No person gave this event its name or its photos."""
        event = self.events[key]
        return event.get('titleSource') == 'auto' and not event.get('manualGroup') and key not in self.edits

    def photo(self, ident):
        return next(p for p in self.events[self.owner[ident]]['photos'] if p['id'] == ident)

    def sides(self, event):
        """Where the photos of an event were taken that have a place, as far as a home is known: {'home','away'}."""
        where = _uploads().whereabouts
        return {side for p in self.shown(event) if p['id'] not in self.chosen and (side := where(p, *self.rules[:2]))}

    def alone(self, photo):
        """The event that the album would make of this photo alone."""
        return self.uploads.auto_groups([photo], home_rules.digest([photo['id']]), rules=self.rules, data={}, review={})[0]

    # --- where a photo goes

    def trip(self, companions, day):
        """The stored trip that holds these photos, also when a grouping of today would cut or join it differently."""
        found = {}
        for ident in companions - self.chosen:
            found.setdefault(self.owner[ident], []).append(ident)
        ranked = []
        for key, ids in found.items():
            event = self.events[key]
            rest = {p['id'] for p in event['photos'] if _uploads().located(p)} - self.chosen
            # Photos of one trip that are stored as an everyday event become the trip, but never photos from home.
            if self.open(key) and (event.get('kind') == 'trip' or rest <= companions):
                same = sum(p['date'][:10] == day for p in event['photos'])
                ranked.append((event.get('kind') != 'trip', -same, -len(ids), key))
        return min(ranked)[-1] if ranked else None

    def home(self, photo, group):
        """The event of the home week, else an everyday event at home on that day, else None: then a new one is made."""
        key, n, day = group['id'], 1, photo['date'][:10]
        while key in self.events and not (self.open(key) and self.events[key].get('kind') != 'trip'):
            n += 1
            key = f"{group['id']}-{n}"
        if key:
            group['id'] = key
            if key in self.events:
                return key
        near = [(-sum(p['date'][:10] == day for p in e['photos']), i) for i, e in self.events.items()
                if e.get('kind') == 'day' and self.open(i) and self.untouched(i) and e['start'] <= day <= e['end']
                and self.sides(e) == {'home'}]
        return min(near)[1] if near else None

    # --- changes

    def move(self, ident, into, mark, group=None):
        """Put one photo into a stored event, or into a new one made of `group`."""
        uploads, source = _uploads(), self.owner[ident]
        photo = self.photo(ident)
        photo.update(mark)
        photo.pop('locationInferred', None)
        self.touched.add(source)
        if into == source or into is None and len(self.events[source]['photos']) == 1:
            return source     # it is there already, and now a person has said so
        if into is None:
            into = group['id'] or 'uploaded-event-' + home_rules.digest([ident])[:32]
            while into in self.events or into in self.stored:
                into = 'uploaded-event-' + home_rules.digest([into])[:32]
            named = {k: group[k] for k in ('titleUk', 'placeSource') if group.get(k)}
            self.events[into] = dict(id=into, title=group['title'], titleSource='auto', kind=group['kind'], place=group['place'], notes='',
                                     start=photo['date'][:10], end=photo['date'][:10], photos=[], cover=ident, hiddenPhotos=[], **named)
        event = self.events[into]
        # Without coordinates a photo only has the place of its event, so it takes the new one (see move_photos).
        kept = photo.get('country') if uploads.located(photo) else ''
        photo['place'] = event.get('place') or (photo.get('place', '') if uploads.located(photo) else '')
        photo['country'] = self.uploads.country(photo) or self.uploads.country_from_place(photo['place']) or kept or uploads.NO_LOCATION
        self.moved += 1
        left = self.events[source]
        left['photos'].remove(photo)
        order = photo['date'], ident
        at = next((n for n, p in enumerate(event['photos']) if (p['date'], p['id']) > order), len(event['photos']))
        event['photos'].insert(at, photo)
        self.owner[ident] = into
        self.touched.add(into)
        event['start'], event['end'] = min(event['start'], photo['date'][:10]), max(event['end'], photo['date'][:10])
        if left['photos']:
            days = [p['date'][:10] for p in left['photos']]
            self.dates(source, min(days), max(days))
            if left.get('cover') == ident:
                left['cover'] = next((p['id'] for p in left['photos'] if p.get('media') != 'video'), left['photos'][0]['id'])
        return into

    def dates(self, key, start, end):
        """New days of an event, also in a title that the album made of them."""
        event, uploads = self.events[key], _uploads()
        before = uploads.span(_day(event['start']), _day(event['end']))
        event['start'], event['end'] = start, end
        days, title = uploads.span(_day(start), _day(end)), event.get('title', '')
        # The title of a home week names the whole week, whatever photos it holds.
        if days != before and self.untouched(key) and '-week-' not in key and title.endswith(' · ' + before):
            event['title'] = title.removesuffix(before) + days
            if event.get('titleUk'):
                event['titleUk'] = trip_places.ukrainian('', event['titleUk'].rsplit(' · ', 1)[0], days)

    def result(self):
        """(remove, write) for the database: only events that are really different."""
        keys = [i for i in sorted(self.touched) if self.events[i] != (json.loads(self.stored[i]) if i in self.stored else None)]
        return ({i: self.stored[i] for i in keys if i in self.stored},
                {i: json.dumps(self.events[i]) for i in keys if self.events[i]['photos']})


def waiting(db, pending):
    """Questions that a grouping no longer asks, because another answer already keeps their trip as it is.

    Photos without a place can be stored inside the trip they are asked about. After "Add to trip" for one of them the
    trip is never rebuilt again, and the others would stay in the list without a choice."""
    known = {row['photo'] for row in pending}
    open_rows = {i: raw for i, raw in db.execute('SELECT photo,payload FROM trip_questions') if i not in known}
    rows = []
    if not open_rows:
        return rows
    locked, uploads = home_rules.protected(db), _uploads()
    for key, raw in db.execute('SELECT id,payload FROM upload_events ORDER BY id'):
        event = json.loads(raw)
        if (key in locked or event.get('kind') != 'trip' or event.get('titleSource') != 'auto' or not any(p.get('onTrip') for p in event['photos'])
                or any(event.get(k) for k in ('deleted', 'manualGroup', 'absorbed', 'notes', 'hiddenPhotos', 'datePrecision', 'separate'))):
            continue
        for p in event['photos']:
            if p['id'] not in open_rows or uploads.located(p) or any(p.get(k) for k in ('onTrip', 'groupChoice', 'locationInferred')):
                continue
            pick = home_rules.KEPT_PREFIX + key
            rows.append(dict(photo=p['id'], date=p['date'], suggested=pick, trip=event['title'], choices=[pick, 'home', 'own', 'later'],
                             options=[dict(key=pick, place=event.get('place', ''), date=event['start'], kept=True, title=event['title'])],
                             reason=[r for r in json.loads(open_rows[p['id']])['reason'] if r != 'travellers']))
    return rows


def place(admin, db, uploads, group, homes, picks):
    """(what happened, remove, write) for {photo: chosen key}. Writes nothing."""
    trips = {}
    plan = home_rules.regroup(db, uploads, group, homes, admin.hidden_ids(), trips=trips)[0]
    pending = plan['pending'] + waiting(db, plan['pending'])
    open_now = {row['photo']: row for row in pending}
    album, problems, placed = Album(admin, db, uploads, group, homes, set(picks)), [], []
    for ident in sorted(picks, key=lambda i: (open_now.get(i, {}).get('date', ''), i)):
        row, pick = open_now.get(ident), picks[ident]
        why = CLOSED if row is None else GONE if pick not in row['choices'] else None
        if not why:
            photo = album.photo(ident)
            if pick == 'own' and row.get('lone'):
                # A lone trip photo is already its own event in the plan: "its own event" confirms that short trip.
                new = album.alone(photo)
                key = album.move(ident, None, dict(onTrip=True), new)
                album.events[key]['kind'] = 'trip'
                album.events[key].pop('shortTrip', None)
            elif pick == 'own':
                album.move(ident, None, dict(groupChoice='separate'), album.alone(dict(photo, groupChoice='separate')))
            elif pick == 'home':
                new = album.alone(dict(photo, groupChoice='home'))
                source = album.events[album.owner[ident]]
                stay = source.get('kind') == 'day' and album.sides(source) == {'home'}
                album.move(ident, source['id'] if stay else album.home(photo, new), dict(groupChoice='home'), new)
            else:
                kept = pick.startswith(home_rules.KEPT_PREFIX)
                into = pick[len(home_rules.KEPT_PREFIX):] if kept else album.trip(trips[pick], photo['date'][:10])
                if into:
                    was = dict(album.events[into])
                    album.move(ident, into, dict(onTrip=True))
                    event = album.events[into]
                    event['kind'] = 'trip'
                    event.pop('shortTrip', None)
                    if not kept and (event['start'], event['end']) != (was['start'], was['end']):
                        start, end = event['start'], event['end']
                        event.update(start=was['start'], end=was['end'])
                        album.dates(into, start, end)
                else:
                    why = MIXED if trips[pick] - album.chosen else GONE
        if why:
            known = ident in album.owner and album.photo(ident)
            problems.append(dict(photo=ident, date=known['date'] if known else '', error=why))
        else:
            placed.append(ident)
    if not placed:
        reasons = {p['error'] for p in problems}
        if reasons == {CLOSED}:
            raise home_rules.NotOpen(CLOSED)
        if MIXED not in reasons:
            raise home_rules.Stale(picks, 'a choice is no longer offered for a chosen photo')
        raise Refused(problems)
    remove, write = album.result()
    shown = {i: e.get('kind') for side in (remove, write) for i, raw in side.items() if album.shown(e := json.loads(raw))}
    old, new = remove.keys() & shown.keys(), write.keys() & shown.keys()
    before = {i: json.loads(remove[i]).get('kind') for i in old}
    trips_changed = sum(shown[i] == 'trip' for i in new) - sum(kind == 'trip' for kind in before.values())
    return dict(before=plan['before'], after=plan['before'] + len(new) - len(old), tripsBefore=plan['tripsBefore'],
                tripsAfter=plan['tripsBefore'] + trips_changed, moved=album.moved, placed=sorted(placed), skipped=len(problems), problems=problems,
                pending=[row for row in pending if row['photo'] not in placed]), remove, write
