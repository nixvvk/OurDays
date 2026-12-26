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


_FOLD = str.maketrans({'\u044c': '', '\u044a': '', "'": '', '’': '', 'ʼ': '', '\u044b': '\u0438', '\u0456': '\u0438', '\u0457': '\u0438', '\u0439': '\u0438',
                       '\u044d': '\u0435', '\u0454': '\u0435', '\u0451': '\u0435', '\u0491': '\u0433'})


def fold(text):
    """Lower case without accents, apostrophes or doubled letters, with Russian and Ukrainian Cyrillic letters brought
    together (soft and hard signs dropped; i, yi, short i and y read as i; e, ye and yo as e; g with upturn as g)."""
    import re
    import unicodedata
    text = unicodedata.normalize('NFKD', str(text or '').casefold())
    text = ''.join(ch for ch in text if not unicodedata.combining(ch)).translate(_FOLD)
    text = re.sub(r'[^\w]+', ' ', text).strip()
    return re.sub(r'(\w)\1+', r'\1', text)


_VOWELS = str.maketrans('', '', '\u0430\u0435\u0438\u043e\u0443\u044e\u044faeiouy')


def _skeleton(folded):
    """Cyrillic consonants only, so the Russian and the Ukrainian spelling of one city meet: they mostly differ
    in vowels (o or e in one, i in the other)."""
    import re
    return re.sub(r'(\w)\1+', r'\1', folded.translate(_VOWELS).replace(' ', ''))


def _index(gaz):
    """(folded names, Cyrillic skeletons, weight, item) for every city, region and island, built once per file."""
    if getattr(gaz, '_search', None) is None:
        rows = []
        def add(names, weight, item):
            folded = [fold(n) for n in names if n]
            rows.append((folded, [_skeleton(f) for f in folded if any('\u0430' <= ch <= '\u044f' for ch in f)], weight, item))
        for c in gaz.cities:
            add((c[0], c[1]), (2, c[6]), ('city', c))
        by_region = {}
        for c in gaz.cities:
            by_region.setdefault(c[4] + '.' + c[5], []).append(c)
        for code, names in gaz.regions.items():
            inside = by_region.get(code)
            if inside:
                add(names, (1, sum(c[6] for c in inside)), ('region', names, max(inside, key=lambda c: c[6])))
        for island in gaz.islands:
            add((island['name'], island.get('uk', '')), (1, 10**9), ('island', island))
        gaz._search = rows
    return gaz._search


def _score(query, folded, skeletons, sketch):
    """0 for no match, else higher is better: whole name, start of the name, start of a word, Cyrillic consonants."""
    best = 0
    for n in folded:
        if n == query and len(query) >= 4:
            return 4
        if n.startswith(query):
            best = max(best, 3)
        elif (' ' + n).find(' ' + query) >= 0:
            best = max(best, 2)
    if not best and sketch and any(s.startswith(sketch) for s in skeletons):
        best = 1
    return best


def search(query, country=lambda lat, lon: '', limit=8, gaz=None):
    """Places from the shipped gazetteer whose name starts like `query`, for typing a place instead of coordinates.

    Each answer: name, nameUk, region, regionUk, country (from the album's own world map), kind (city, region or
    island), lat and lon. Nothing leaves the home: the list ships with the album."""
    gaz = gaz or gazetteer()
    q = fold(query)
    if gaz is None or len(q) < 2:
        return []
    sketch = _skeleton(q) if any('\u0430' <= ch <= '\u044f' for ch in q) and len(_skeleton(q)) >= 2 else ''
    found = []
    for folded, skeletons, weight, item in _index(gaz):
        s = _score(q, folded, skeletons, sketch)
        if s:
            found.append((s, weight, item))
    found.sort(key=lambda f: (-f[0], -f[1][0], -f[1][1]))
    out, seen = [], set()
    for _, _, item in found:
        if item[0] == 'region':
            _, names, top = item
            lat, lon = top[2], top[3]
            entry = {'kind': 'region', 'name': names[0], 'nameUk': names[1] or '', 'region': '', 'regionUk': ''}
        elif item[0] == 'island':
            island = item[1]
            south, west, north, east = island['box']
            lat, lon = (south+north)/2, (west+east)/2
            entry = {'kind': 'island', 'name': island['name'], 'nameUk': island.get('uk', ''), 'region': '', 'regionUk': ''}
        else:
            c = item[1]
            lat, lon = c[2], c[3]
            region = gaz.regions.get(c[4] + '.' + c[5]) or ['', '']
            entry = {'kind': 'city', 'name': c[0], 'nameUk': c[1] or '', 'region': region[0], 'regionUk': region[1] or ''}
        entry.update(country=country(lat, lon) or '', lat=round(lat, 4), lon=round(lon, 4))
        key = (entry['kind'], entry['name'], entry['region'], entry['country'])
        if key in seen:
            continue
        seen.add(key)
        out.append(entry)
        if len(out) >= limit:
            break
    return out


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


@lru_cache(maxsize=4096)
def _named(gaz, points):
    found = gaz.name(points) if gaz else None
    return found[0] if found else ''


def from_photos(events, homes):
    """Give an event without a place the one its visible photos were taken at. Nothing is written, and a photo without
    coordinates stays without them. Most of the located photos at home: the place of that home. Else the city, island
    or region that fits them, else the country of most of them."""
    _, uploads = _modules()
    for e in events:
        if e.get('deleted') or e.get('place', '') not in ('', uploads.PLACE_UNSET, uploads.NO_LOCATION):
            continue
        hidden = set(e.get('hiddenPhotos', ()))
        located = [p for p in e['photos'] if uploads.located(p) and p['id'] not in hidden]
        if not located:
            continue
        near = {}
        for p in located:
            home = uploads.home_on(p.get('date', ''), homes)
            if home and home.get('place') and uploads.distance(p, home) <= CITY_KM:
                near[home['place']] = near.get(home['place'], 0) + 1
        place = max(near, key=near.get) if near else ''
        if not place or near[place] < CITY_SHARE*len(located):
            # About a kilometre is enough for a city, and makes the answer reusable while more photos arrive.
            place = _named(gazetteer(), tuple(sorted((round(p['lat'], 2), round(p['lon'], 2)) for p in located)))
        if not place:
            lands = [p['country'] for p in located if p.get('country') not in (None, '', uploads.NO_LOCATION)]
            place = max(sorted(set(lands)), key=lands.count) if lands else ''
        if place:
            e.update(place=place, placeFrom='photos')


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
    # Only a title a person gave is kept: one written in the event editor, one from an import that named the event,
    # or a trip whose dates were corrected by hand. A cover vote, a series, stacked similar shots or another saved
    # edit keep the photos of a trip, not its name: counting them here kept almost every trip the album had named.
    overlay = {i: json.loads(raw) for i, raw in db.execute('SELECT id,payload FROM edits')}
    dated = {i for i, in db.execute('SELECT source FROM photo_dates UNION SELECT target FROM photo_dates')}
    hidden = set(admin.hidden_ids())
    countries = store.country_names() | {'', uploads.PLACE_UNSET, uploads.NO_LOCATION}
    changes, counts = [], dict(renamed=0, unchanged=0, manual=0, familyPlace=0, unlocated=0)
    for key, raw in db.execute('SELECT id,payload FROM upload_events ORDER BY id'):
        e = json.loads(raw)
        if e.get('deleted') or e.get('kind') != 'trip' or e.get('datePrecision'):
            continue
        edit = overlay.get(key, {})
        if edit.get('deleted'):
            continue
        if uploads.title_source(e) != 'auto' or 'title' in edit or key in dated:
            counts['manual'] += 1
            continue
        if edit.get('place') or edit.get('placeAt'):
            counts['familyPlace'] += 1  # a place a person set in the event editor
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
        # The ticket names the renames shown. Background passes change the album all the time; apply goes ahead when
        # the same renames are still due under the write lock.
        ticket = home_rules.digest(changes)
        if action == 'preview':
            shown = [dict(id=c['id'], before=c['before'], title=c['title'], titleUk=c['titleUk']) for c in changes]
            return dict(counts, changes=shown[:200], ticket=ticket)
        db.execute('BEGIN IMMEDIATE')
        forget_undo(db)
        if home_rules.digest(plan(admin, db)[0]) != body['ticket'] or ticket != body['ticket']:
            raise FileExistsError  # the renames due now differ from the preview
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


# --- Display localization: coordinate-grounded Ukrainian place & automatic title names ---
import re as _re

LEGACY_TOWN_TERMS = frozenset(('Bristol', 'Kraków', 'Porto'))
HOME_MATCH_KM = 60
_MONTH_RE = r'(?:January|February|March|April|May|June|July|August|September|October|November|December)'
# Exact date spans written by uploads.span() (single day, same-month, cross-month, cross-year) or ISO dates/years.
_AUTO_SPAN_RE = _re.compile(
    rf'^(?:'
    rf'\d{{1,2}}(?:\u2013\d{{1,2}})? {_MONTH_RE} \d{{4}}'
    rf'|\d{{1,2}} {_MONTH_RE} \u2014 \d{{1,2}} {_MONTH_RE} \d{{4}}'
    rf'|\d{{1,2}} {_MONTH_RE} \d{{4}} \u2014 \d{{1,2}} {_MONTH_RE} \d{{4}}'
    rf'|{_MONTH_RE}(?: \d{{4}})?'
    rf'|\d{{4}}-\d{{2}}-\d{{2}}(?: [\u2013\u2014-] \d{{4}}-\d{{2}}-\d{{2}})?'
    rf'|\d{{4}}(?: [\u2013\u2014-] \d{{4}})?'
    rf')$'
)
_AUTO_ARCHIVE_RE = _re.compile(r'^Photo archive · batch \d+$')


@lru_cache(maxsize=4096)
def _place_candidates(gaz, lat2, lon2):
    """Valid (English, Ukrainian) place pairs that belong to (lat2, lon2) in the gazetteer."""
    pairs = {}
    near = sorted(gaz.near(lat2, lon2, CITY_KM), key=lambda pair: (pair[0], -pair[1][6]))
    for _, c in near:
        pairs.setdefault(c[0], c[1])
        m = gaz.metro(c)
        pairs.setdefault(m[0], m[1])
    nearest_hits = near or sorted(gaz.near(lat2, lon2, REGION_KM), key=lambda pair: pair[0])
    nearest = nearest_hits[0][1] if nearest_hits else None
    if nearest is not None:
        for island in gaz.islands:
            s, w, n, e = island['box']
            if s <= lat2 <= n and w <= lon2 <= e and nearest[4] == island['country']:
                pairs.setdefault(island['name'], island.get('uk', ''))
        region = gaz.regions.get(nearest[4] + '.' + nearest[5])
        if region:
            pairs.setdefault(region[0], region[1])
    return tuple(pairs.items())


def _translate_segment(seg, local_map, non_town_terms, town_terms):
    """Return (translated, matched_local_or_pinned) for one comma-separated place segment."""
    if seg in local_map:
        uk = local_map[seg]
        if uk:
            return uk, True
        return seg, seg in town_terms
    if seg.endswith(' and surroundings'):
        stem = seg[:-17]
        if stem in local_map:
            uk = local_map[stem]
            suffix = non_town_terms.get('and surroundings', 'and surroundings')
            return f'{uk or stem} {suffix}', bool(uk) or stem in town_terms
        return seg, False
    if seg in non_town_terms:
        return non_town_terms[seg], False
    return seg, False


def _translate_place_str(text, local_map, non_town_terms, town_terms):
    """Translate a place string using only coordinate-grounded towns plus country terms, else ''."""
    raw = str(text or '').strip()
    if not raw:
        return ''
    parts = raw.split(', ')
    out, touched_local = [], False
    for seg in parts:
        tr, local = _translate_segment(seg, local_map, non_town_terms, town_terms)
        out.append(tr)
        touched_local = touched_local or local
    joined = ', '.join(out)
    return joined if touched_local or (joined != raw and len(parts) > 1 and any(p in local_map for p in parts)) else ''


def _translate_days(days, months):
    out = days
    for en, uk in months.items():
        if en in out:
            out = out.replace(' ' + en, ' ' + uk)
            if out.startswith(en + ' ') or out == en:
                out = uk + out[len(en):]
    return out


def _localize_title_uk(title_uk, local_map, surroundings_uk=''):
    """Update an existing automatic titleUk whose English town segment now has a Ukrainian name."""
    suffix = (' ' + surroundings_uk) if surroundings_uk else ''
    parts = title_uk.split(' · ')
    changed = False
    for i, part in enumerate(parts):
        if part in local_map and local_map[part]:
            parts[i] = local_map[part]
            changed = True
        elif suffix and part.endswith(suffix):
            stem = part[:-len(suffix)]
            if stem in local_map and local_map[stem]:
                parts[i] = local_map[stem] + suffix
                changed = True
    return ' · '.join(parts) if changed else ''


def _event_local_map(gaz, pts, homes):
    local_map = {}
    for lat2, lon2 in pts:
        for en, uk in _place_candidates(gaz, lat2, lon2):
            local_map.setdefault(en, uk)
    if homes and pts:
        for h in homes:
            hlat, hlon = h.get('lat'), h.get('lon')
            if hlat is None or hlon is None:
                continue
            if any(km((lat2, lon2), (hlat, hlon)) <= HOME_MATCH_KM for lat2, lon2 in pts):
                for en, uk in _place_candidates(gaz, round(float(hlat), 2), round(float(hlon), 2)):
                    local_map.setdefault(en, uk)
    return local_map


def _is_known_auto_head(head, local_map, non_town_terms):
    """True when `head` is a town/place or generic label the album itself writes before ' · <date span>'."""
    if head in local_map or head in non_town_terms:
        return True
    if head.endswith(' and surroundings') and head[:-17] in local_map:
        return True
    if ' and ' in head:
        left, right = head.split(' and ', 1)
        if left in non_town_terms and right in non_town_terms:
            return True
    parts = head.split(', ')
    return len(parts) > 1 and all(
        s in local_map or s in non_town_terms or (s.endswith(' and surroundings') and s[:-17] in local_map)
        for s in parts
    )


def _is_bare_auto_title(title, non_town_terms):
    """True when a whole unmarked title without ' · ' is an album term, country pair, or date span."""
    if title in non_town_terms or _AUTO_SPAN_RE.match(title):
        return True
    if ' and ' in title:
        left, right = title.split(' and ', 1)
        if left in non_town_terms and right in non_town_terms:
            return True
    return False


def localize_events(events, edits=None, homes=(), gaz=None):
    """Attach coordinate-grounded Ukrainian placeUk, titleUk, routeUk and photo placeUk to public events.

    Never translates a family-edited title or place, never translates arbitrary words inside custom titles,
    and resolves same-name towns (e.g. Paris FR vs Paris US, Lagos PT vs Lagos NG) by each event's own coordinates.
    """
    gaz = gaz if gaz is not None else gazetteer()
    if gaz is None or not events:
        return events
    pairs, months = terms()
    town_terms = {k: v for k, v in pairs.items() if k in LEGACY_TOWN_TERMS}
    non_town_terms = {k: v for k, v in pairs.items() if k not in LEGACY_TOWN_TERMS}
    edits = edits or {}
    for e in events:
        if e.get('deleted'):
            continue
        photos = e.get('photos') or ()
        pts = tuple(dict.fromkeys(
            (round(float(p['lat']), 2), round(float(p['lon']), 2))
            for p in photos if 'lat' in p and 'lon' in p
        ))
        if not pts:
            continue
        local_map = _event_local_map(gaz, pts, homes)
        if not local_map:
            continue
        edit = edits.get(e['id']) or {}
        place_edited = e.get('placeSource') == 'person' or 'place' in edit
        title_edited = e.get('titleSource') == 'person' or ('title' in edit and edit.get('titleSource') != 'auto')

        # 1. Event place (only when not edited by a person, and only for towns matching this location).
        place = str(e.get('place') or '')
        if not place_edited and place:
            place_uk = _translate_place_str(place, local_map, non_town_terms, town_terms)
            if place_uk:
                e['placeUk'] = place_uk
            elif any(t in place for t in town_terms):
                # Keep a non-matching place literal so album.tsv cannot rewrite an unrelated town word.
                e['placeUk'] = ', '.join(non_town_terms.get(s, s) for s in place.split(', '))

        # 2. Automatic event title: translate ONLY when the whole title has an exact album-generated form.
        title = str(e.get('title') or '')
        if not title_edited and title:
            existing_uk = str(e.get('titleUk') or '')
            if existing_uk and e.get('titleSource') == 'auto':
                updated = _localize_title_uk(existing_uk, local_map, non_town_terms.get('and surroundings', ''))
                if updated:
                    e['titleUk'] = updated
            elif not existing_uk:
                matched_auto = False
                if _AUTO_ARCHIVE_RE.match(title):
                    matched_auto = True
                elif ' · ' in title:
                    head, rest = title.split(' · ', 1)
                    if _AUTO_SPAN_RE.match(rest) and _is_known_auto_head(head, local_map, non_town_terms):
                        matched_auto = True
                        head_uk = _translate_place_str(head, local_map, non_town_terms, town_terms)
                        if head_uk:
                            e['titleUk'] = f'{head_uk} · {_translate_days(rest, months)}'
                elif e.get('titleSource') == 'auto':
                    head_uk = _translate_place_str(title, local_map, non_town_terms, town_terms)
                    if head_uk:
                        matched_auto = True
                        e['titleUk'] = head_uk
                elif _is_bare_auto_title(title, non_town_terms):
                    matched_auto = True
                # An unmarked title whose whole form is not an automatic album title was typed by a person:
                # mark it literal on display so client-side month/term replacement never half-translates it.
                if not matched_auto and e.get('titleSource') != 'auto':
                    e['titleSource'] = 'person'

        # 3. Event route stops (multi-stop trips).
        route = e.get('route')
        if isinstance(route, list) and route:
            route_uk = [
                _translate_place_str(stop, local_map, non_town_terms, town_terms) or non_town_terms.get(stop, stop)
                for stop in route
            ]
            if route_uk != route:
                e['routeUk'] = route_uk

        # 4. Individual photo places (for map pins & labels when a photo carries a town distinct from the event's).
        seen_p = {}
        new_photos = None
        event_head = place.split(', ', 1)[0] if e.get('placeUk') else ''
        for idx, p in enumerate(photos):
            pp = p.get('place')
            if not pp or pp in ('Location on the map', place, event_head) or 'lat' not in p or 'lon' not in p:
                continue
            key = (round(float(p['lat']), 2), round(float(p['lon']), 2), pp)
            if key not in seen_p:
                pmap = dict(_place_candidates(gaz, key[0], key[1]))
                seen_p[key] = _translate_place_str(pp, pmap, non_town_terms, town_terms)
            p_uk = seen_p[key]
            if p_uk:
                if new_photos is None:
                    new_photos = list(photos)
                new_photos[idx] = {**p, 'placeUk': p_uk}
        if new_photos is not None:
            e['photos'] = new_photos
    return events
