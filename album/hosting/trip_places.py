"""Name a trip after its city, its island or its region, else its country, from an offline gazetteer.

The gazetteer (locales/places.json.gz, built by scripts/build-places.py from GeoNames, CC BY 4.0) lists cities with
at least 15 000 people, their first-level regions and a few large islands. Lookups run here on the server only: no
coordinate leaves the home. Without the file, trips keep today's country names.

Rule, for the located photos of one trip:
  1. a city, when at least 60 % of them lie within 15 km of it or of its suburbs (the most populous such city).
     A suburb is a city with a city of the same country at least four times larger within 20 km; it counts for
     that larger city;
  2. else a large island, when every one lies inside its box and the nearest city is in the island's country;
  3. else a region, when every photo has a city within 100 km and the nearest ones all lie in the same
     first-level region;
  4. else nothing, and the caller keeps the country.
"""
import gzip
import json
import math
import secrets
import time
from functools import lru_cache
from pathlib import Path

FILE = Path(__file__).resolve().parents[1] / 'locales' / 'places.json.gz'
TERMS = Path(__file__).resolve().parents[1] / 'locales' / 'album.tsv'
CITY_KM = 15
CITY_SHARE = .6
REGION_KM = 100
SUBURB_KM = 20
SUBURB_RATIO = 4
CELL = .5  # degrees


def km(a, b):
    """Great-circle distance in km between two (lat, lon) pairs."""
    la1, lo1, la2, lo2 = map(math.radians, (*a, *b))
    h = math.sin((la2-la1)/2)**2 + math.cos(la1)*math.cos(la2)*math.sin((lo2-lo1)/2)**2
    return 12742 * math.asin(min(1, math.sqrt(h)))


class Gazetteer:
    def __init__(self, data):
        self.cities = [tuple(c) for c in data.get('cities', [])]
        self.regions = data.get('regions', {})
        self.islands = data.get('islands', [])
        self.grid = {}
        self._metro = {}
        for i, c in enumerate(self.cities):
            self.grid.setdefault((math.floor(c[2]/CELL), math.floor(c[3]/CELL)), []).append(i)

    def near(self, lat, lon, limit):
        """(distance, city) for gazetteer cities within `limit` km."""
        reach = max(1, math.ceil(limit/(111*CELL*max(.2, math.cos(math.radians(lat))))))
        cy, cx = math.floor(lat/CELL), math.floor(lon/CELL)
        out = []
        rows = math.ceil(limit/(111*CELL))
        columns = round(360/CELL)
        for y in range(cy-rows, cy+rows+1):
            # Cells wrap at the date line.
            for x in {(x + columns//2) % columns - columns//2 for x in range(cx-reach, cx+reach+1)}:
                for i in self.grid.get((y, x), ()):
                    c = self.cities[i]
                    d = km((lat, lon), (c[2], c[3]))
                    if d <= limit:
                        out.append((d, c))
        return out

    def metro(self, city):
        """The city a suburb belongs to: the most populous city within 20 km at least four times larger, else itself."""
        if city not in self._metro:
            big = [c for _, c in self.near(city[2], city[3], SUBURB_KM)
                   if c[4] == city[4] and c[6] >= SUBURB_RATIO*city[6]]
            self._metro[city] = max(big, key=lambda c: (c[6], c[0])) if big else city
        return self._metro[city]

    def name(self, points):
        """(English, Ukrainian, level) for located points [(lat, lon)], or None to keep the country."""
        points = [(float(a), float(b)) for a, b in points]
        if not points:
            return None
        cover = {}
        for p in points:
            for c in {self.metro(c) for _, c in self.near(*p, CITY_KM)}:
                cover[c] = cover.get(c, 0) + 1
        best = [c for c, n in cover.items() if n >= CITY_SHARE*len(points)]
        if best:
            c = max(best, key=lambda c: (c[6], cover[c], c[0]))
            return c[0], c[1], 'city'
        nearest = []
        for p in points:
            hits = self.near(*p, REGION_KM)
            nearest.append(min(hits)[1] if hits else None)
        for island in self.islands:
            s, w, n, e = island['box']
            if (all(s <= a <= n and w <= b <= e for a, b in points)
                    and all(c is not None and c[4] == island['country'] for c in nearest)):
                return island['name'], island.get('uk', ''), 'island'
        codes = {(c[4], c[5]) for c in nearest if c is not None}
        if len(codes) == 1 and None not in nearest:
            region = self.regions.get('.'.join(next(iter(codes))))
            if region:
                return region[0], region[1], 'region'
        return None


@lru_cache(maxsize=4)
def _load(path, stamp):
    if not stamp:
        return None
    with gzip.open(path, 'rb') as f:
        return Gazetteer(json.loads(f.read()))


def gazetteer(path=None):
    """The shipped gazetteer, read once per file version; None when it is missing or unreadable."""
    path = Path(path or FILE)
    try:
        stamp = path.stat().st_mtime_ns
    except OSError:
        stamp = 0
    try:
        return _load(str(path), stamp)
    except (OSError, ValueError, EOFError):
        return None


@lru_cache(maxsize=4)
def _terms(path, stamp):
    pairs, months = {}, {}
    if stamp:
        for line in Path(path).read_text(encoding='utf-8').splitlines():
            cells = line.split('\t')
            if len(cells) == 3:
                months[cells[0]] = cells[2]
            elif len(cells) == 2:
                pairs[cells[0]] = cells[1]
    return pairs, months


def terms():
    try:
        stamp = TERMS.stat().st_mtime_ns
    except OSError:
        stamp = 0
    return _terms(str(TERMS), stamp)


def ukrainian(place_en, place_uk, days):
    """A Ukrainian title: the place, then the English day span with each month in its form after a day number."""
    pairs, months = terms()
    place = place_uk or pairs.get(place_en, place_en)
    for en, uk in months.items():
        days = days.replace(' '+en, ' '+uk)
    return f'{place} · {days}'


def trip_title(photos, days, gaz=None):
    """(place, title, titleUk) for an automatic trip, or None to keep the country name."""
    gaz = gaz if gaz is not None else gazetteer()
    if gaz is None:
        return None
    found = gaz.name([(p['lat'], p['lon']) for p in photos if 'lat' in p and 'lon' in p])
    if not found:
        return None
    en, uk, _ = found
    return en, f'{en} · {days}', ukrainian(en, uk, days)


# "Update trip names" in Homes and trips: rename automatic trips only. Photos never move.
GAZETTEER = 'gazetteer'


def _modules():
    try:
        from . import home_rules, uploads
    except ImportError:
        import home_rules, uploads
    return home_rules, uploads


def plan(admin, db):
    """(changes, counts): new names for automatic trips, from their visible located photos. Writes nothing."""
    home_rules, uploads = _modules()
    store = getattr(admin.store, 'uploads', None)
    if store is None:
        raise LookupError('Event not found')
    gaz = gazetteer()
    if gaz is None:
        raise ValueError('The place list is missing from this installation.')
    locked = home_rules.protected(db) | home_rules.manual(db)
    hidden = set(admin.hidden_ids())
    countries = store.country_names() | {'', uploads.PLACE_UNSET, uploads.NO_LOCATION}
    changes, counts = [], dict(renamed=0, unchanged=0, manual=0, familyPlace=0, unlocated=0)
    for key, raw in db.execute('SELECT id,payload FROM upload_events ORDER BY id'):
        e = json.loads(raw)
        if e.get('deleted') or e.get('kind') != 'trip' or e.get('datePrecision'):
            continue
        if e.get('titleSource') != 'auto' or key in locked:
            counts['manual'] += 1
            continue
        if e.get('placeSource') != GAZETTEER and e.get('place', '') not in countries:
            counts['familyPlace'] += 1  # a place name the family gave nearby events
            continue
        excluded = hidden | set(e.get('hiddenPhotos', []))
        located = [p for p in e['photos'] if p['id'] not in excluded and 'lat' in p and 'lon' in p]
        days = uploads.span(uploads.dt.date.fromisoformat(e['start']), uploads.dt.date.fromisoformat(e['end']))
        found = trip_title(located, days, gaz)
        if not found:
            counts['unlocated' if not located else 'unchanged'] += 1
            continue
        place, title, title_uk = found
        if (e.get('title'), e.get('titleUk'), e.get('place')) == (title, title_uk, place):
            counts['unchanged'] += 1
            continue
        changes.append(dict(id=key, before=e.get('title', ''), title=title, titleUk=title_uk, place=place,
                            digest=home_rules.digest(raw)))
        counts['renamed'] += 1
    return changes, counts


NAME_FIELDS = ('title', 'titleUk', 'place', 'placeSource')
KEEP_UNDO = 30 * 86400


def forget_undo(db):
    """Drop rename undo points older than 30 days."""
    db.execute('DELETE FROM trip_name_undo WHERE at<?', (time.time() - KEEP_UNDO,))


def rename(admin, db, action, body, stamp):
    """preview, apply (with the preview's ticket) or undo (with the token apply returned).

    The undo point keeps only the four name fields of each renamed trip (and which of them were absent) with a
    fingerprint of the renamed trip: no photos, no coordinates. It lasts 30 days."""
    home_rules, _ = _modules()
    if not isinstance(body, dict):
        raise ValueError('Invalid request')
    if action == 'undo':
        token = body.get('undo')
        if set(body) != {'undo'} or not isinstance(token, str):
            raise ValueError('Invalid request')
        db.execute('BEGIN IMMEDIATE')
        forget_undo(db)
        row = db.execute('SELECT payload FROM trip_name_undo WHERE token=?', (token,)).fetchone()
        if not row:
            raise FileExistsError
        saved = json.loads(row[0])
        current = dict(db.execute('SELECT id,payload FROM upload_events WHERE id IN (%s)' % ','.join('?'*len(saved)),
                                  list(saved)).fetchall()) if saved else {}
        # Undo only if nothing changed these trips since the rename.
        if any(home_rules.digest(current.get(k)) != v['after'] for k, v in saved.items()):
            raise FileExistsError
        for k, v in saved.items():
            e = json.loads(current[k])
            # Keep the key order of the regroup's payload, or a later regroup undo sees a different digest.
            for field in NAME_FIELDS:
                if field not in v['before']:
                    e.pop(field, None)
            e.update(v['before'])
            db.execute('UPDATE upload_events SET payload=? WHERE id=?', (json.dumps(e), k))
        db.execute('DELETE FROM trip_name_undo')
        result = dict(restored=len(saved))
    else:
        if action == 'preview' and body:
            raise ValueError('Invalid request')
        if action == 'apply' and (set(body) != {'ticket'} or not isinstance(body['ticket'], str)):
            raise ValueError('Invalid request')
        changes, counts = plan(admin, db)
        ticket = home_rules.digest([home_rules.inputs(db), changes])
        if action == 'preview':
            shown = [dict(id=c['id'], before=c['before'], title=c['title'], titleUk=c['titleUk']) for c in changes]
            return dict(counts, changes=shown[:200], ticket=ticket)
        db.execute('BEGIN IMMEDIATE')
        forget_undo(db)
        if home_rules.digest([home_rules.inputs(db), plan(admin, db)[0]]) != body['ticket'] or ticket != body['ticket']:
            raise FileExistsError
        saved = {}
        for c in changes:
            e = json.loads(db.execute('SELECT payload FROM upload_events WHERE id=?', (c['id'],)).fetchone()[0])
            before = {k: e[k] for k in NAME_FIELDS if k in e}
            e.update(title=c['title'], titleUk=c['titleUk'], place=c['place'], placeSource=GAZETTEER)
            new = json.dumps(e)
            db.execute('UPDATE upload_events SET payload=? WHERE id=?', (new, c['id']))
            saved[c['id']] = dict(before=before, after=home_rules.digest(new))
        if saved:
            token = secrets.token_urlsafe(24)
            db.execute('DELETE FROM trip_name_undo')
            db.execute('INSERT INTO trip_name_undo(token,payload,at) VALUES(?,?,?)', (token, json.dumps(saved), time.time()))
        else:
            # Nothing renamed: the previous rename can still be undone.
            row = db.execute('SELECT token FROM trip_name_undo ORDER BY at DESC LIMIT 1').fetchone()
            token = row[0] if row else None
        result = dict(counts, undo=token)
    db.execute('INSERT INTO admin_log(at,action,photo,event,kind,admin) VALUES(?,?,?,?,?,?)',
               (stamp, 'trip-names-'+action, '', '', '', getattr(admin.actor, 'name', '') or ''))
    admin.cache_key = None
    return result
