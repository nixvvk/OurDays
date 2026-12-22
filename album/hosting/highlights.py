"""Highlights (Preview 4.3): a chosen set of the best photos of some people, a period or an occasion, played as a show.

An administrator creates and edits highlights. Family members see only the version that was approved last
(`published`), filtered again at every read, so a photo hidden after approval disappears from the show at once.
Music files and their routes belong to hosting/music.py; this module owns the tables, selection and the
highlight routes, and gives music.py `music_root`, `detach_music` and `published_tracks`.
"""
import datetime
import json
import math
import secrets
import threading
import time
from contextlib import closing
from pathlib import Path

try:
    from . import highlight_films
except ImportError:
    import highlight_films

OCCASIONS = ('', 'newyear', 'christmas', 'holidays', 'birthday', 'trips', 'events')
MUSIC_ENDS = ('loop', 'once')
QUALITIES = ('1080p', '4k')
ACTIONS = ('replace', 'remove', 'pin', 'unpin', 'move', 'cover', 'restore')
TIMING = dict(title=3, year=2, end=3, crossfade=0.8)
CAP_EVENTS = 7        # the per-event cap applies only when the candidates come from this many events
CAP_SHARE = 0.15
KEEP_TICKETS = 3600
DEFAULTS = dict(title='', titleUk='', people=[], together=False, **{'from': '', 'to': ''}, occasion='', events=[],
                minutes=3, secondsPerPhoto=5, fitMusic=False, musicEnd='loop', tracks=[], ageCaptions=True,
                zoom=True, yearCards=True)
REQUEST_BYTES = 65536
# Settings that decide which photos are eligible. Changing one requires choosing the photos again before approval.
SELECTION = ('people', 'together', 'from', 'to', 'occasion', 'events')
NAMES = Path(__file__).resolve().parents[1] / 'locales' / 'occasion-names.json'
lock = threading.Lock()


class Stale(Exception):
    """The highlight changed since the client read it. Carries the current state for the 409 reply."""
    def __init__(self, current):
        super().__init__('This highlight changed. Showing the latest version.')
        self.current = current


def migrate(db):
    db.execute("""CREATE TABLE IF NOT EXISTS highlight(id TEXT PRIMARY KEY,revision INTEGER NOT NULL,state TEXT NOT NULL,
                  settings TEXT NOT NULL,items TEXT NOT NULL,excluded TEXT NOT NULL,cover TEXT NOT NULL,
                  built INTEGER NOT NULL,rebuild INTEGER NOT NULL,published TEXT,pending INTEGER NOT NULL,render TEXT NOT NULL,
                  created REAL NOT NULL,updated REAL NOT NULL,approved REAL)""")
    db.execute("""CREATE TABLE IF NOT EXISTS highlight_undo(highlight TEXT PRIMARY KEY,revision INTEGER NOT NULL,
                  action TEXT NOT NULL,snapshot TEXT NOT NULL)""")
    db.execute("""CREATE TABLE IF NOT EXISTS highlight_ticket(ticket TEXT PRIMARY KEY,highlight TEXT NOT NULL,
                  revision INTEGER NOT NULL,proposal TEXT NOT NULL,at REAL NOT NULL)""")
    db.execute("""CREATE TABLE IF NOT EXISTS music_track(id TEXT PRIMARY KEY,title TEXT NOT NULL,artist TEXT NOT NULL,
                  seconds REAL NOT NULL,bytes INTEGER NOT NULL,format TEXT NOT NULL,added INTEGER NOT NULL)""")


def _video():
    try:
        from . import highlight_video
    except ImportError:
        import highlight_video
    return highlight_video


def music_root(uploads):
    """Where music.py keeps the track files: `<uploads root>/music`."""
    return Path(uploads.root) / 'music'


def no_render():
    return dict(state='none', quality='1080p', progress=0, bytes=0, revision=0)


def _row(db, ident):
    row = db.execute('SELECT * FROM highlight WHERE id=?', (ident,)).fetchone()
    if not row:
        raise LookupError('Highlight not found')
    cols = [c[0] for c in db.execute('SELECT * FROM highlight LIMIT 0').description]
    h = dict(zip(cols, row))
    for k in ('settings', 'items', 'excluded', 'render'):
        h[k] = json.loads(h[k])
    h['published'] = json.loads(h['published']) if h['published'] else None
    undo = db.execute('SELECT action FROM highlight_undo WHERE highlight=? AND revision=?', (ident, h['revision'])).fetchone()
    h['undo'] = undo[0] if undo else ''
    return h


def _save(db, h, bump=True):
    if bump:
        h['revision'] += 1
    h['updated'] = time.time()
    db.execute("""INSERT OR REPLACE INTO highlight VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
               (h['id'], h['revision'], h['state'], json.dumps(h['settings']), json.dumps(h['items']),
                json.dumps(h['excluded']), h['cover'], int(h['built']), int(h['rebuild']),
                json.dumps(h['published']) if h['published'] is not None else None, int(h['pending']),
                json.dumps(h['render']), h['created'], h['updated'], h['approved']))


def _tracks(h):
    return set(h['settings']['tracks']) | set((h['published'] or {}).get('settings', {}).get('tracks', []))


def detach_music(db, track_id):
    """For music.py, inside its own write transaction, before it deletes a track.
    Returns the ids of approved highlights that use the track (also in pending edits or a running render) and
    changes nothing then. Otherwise removes the track from drafts, bumps their revisions, switches fit-to-music off
    where no track is left, drops their videos, and returns []."""
    migrate(db)
    using = []
    for ident, in db.execute('SELECT id FROM highlight ORDER BY id').fetchall():
        h = _row(db, ident)
        tracks = _tracks(h)
        if track_id in tracks:
            using.append(h)
    busy = [h['id'] for h in using if h['state'] == 'approved' or h['render']['state'] in ('queued', 'running')]
    if busy:
        return busy
    # A track may exist only in the previous version. Never restore a reference to deleted music.
    for ident, raw in db.execute('SELECT highlight,snapshot FROM highlight_undo').fetchall():
        if track_id in _tracks(json.loads(raw)):
            db.execute('DELETE FROM highlight_undo WHERE highlight=?', (ident,))
    for h in using:
        db.execute('DELETE FROM highlight_undo WHERE highlight=?', (h['id'],))
        h['settings']['tracks'] = [t for t in h['settings']['tracks'] if t != track_id]
        if not h['settings']['tracks']:
            h['settings']['fitMusic'] = False
        h['render'] = no_render()
        h['rebuild'] = True
        _save(db, h)
    return []


def published_tracks(db, highlight_id):
    """Track ids of the published version, for the family audio route; None when the highlight is not approved."""
    migrate(db)
    try:
        h = _row(db, highlight_id)
    except LookupError:
        return None
    if h['state'] != 'approved' or not h['published']:
        return None
    return list(h['published']['settings']['tracks'])


# ---------------------------------------------------------------- validation

def _date(value, name):
    if value == '':
        return ''
    if not isinstance(value, str) or len(value) != 10:
        raise ValueError('Invalid date')
    try:
        datetime.date.fromisoformat(value)
    except ValueError:
        raise ValueError('Invalid date') from None
    return value


def settings_from(body, base, live, tracks, births):
    """Merge a request into settings, checking every field. Unknown fields are refused."""
    allowed = set(DEFAULTS)
    extra = set(body) - allowed - {'revision'}
    if extra:
        raise ValueError('Invalid request')
    s = dict(base)
    for k in allowed & set(body):
        s[k] = body[k]
    members = {m['id'] for m in live['members']}
    for k in ('title', 'titleUk'):
        if not isinstance(s[k], str) or len(s[k]) > 120:
            raise ValueError('A title can have up to 120 characters')
        s[k] = s[k].strip()
    for k in ('together', 'fitMusic', 'ageCaptions', 'zoom', 'yearCards'):
        if not isinstance(s[k], bool):
            raise ValueError('Invalid request')
    if (not isinstance(s['people'], list) or not 1 <= len(s['people']) <= 12 or len(set(map(str, s['people']))) != len(s['people'])
            or any(not isinstance(p, str) or p not in members for p in s['people'])):
        raise ValueError('Choose 1 to 12 people or pets from the Family page')
    if (not isinstance(s['events'], list) or len(s['events']) > 200
            or any(not isinstance(e, str) or not 0 < len(e) <= 160 for e in s['events'])):
        raise ValueError('Choose up to 200 events')
    s['events'] = list(dict.fromkeys(s['events']))
    if (not isinstance(s['tracks'], list) or len(s['tracks']) > 10
            or any(not isinstance(t, str) or t not in tracks for t in s['tracks'])):
        raise ValueError('Choose up to 10 music tracks from the music list')
    s['from'], s['to'] = _date(s['from'], 'start'), _date(s['to'], 'end')
    if s['from'] and s['to'] and s['from'] > s['to']:
        raise ValueError('The start date is after the end date')
    if s['occasion'] not in OCCASIONS:
        raise ValueError('Invalid occasion')
    if s['occasion'] == 'events' and not s['events']:
        raise ValueError('Choose at least one event')
    if s['occasion'] == 'birthday' and (len(s['people']) != 1 or len(births.get(s['people'][0], '')) != 10):
        raise ValueError("A birthday highlight needs one person whose birthday is on the Family page")
    if type(s['minutes']) not in (int, float) or not 0.5 <= s['minutes'] <= 60:
        raise ValueError('The length can be from half a minute to 60 minutes')
    if type(s['secondsPerPhoto']) is not int or not 2 <= s['secondsPerPhoto'] <= 20:
        raise ValueError('Each photo can show for 2 to 20 seconds')
    if s['musicEnd'] not in MUSIC_ENDS:
        raise ValueError('Invalid request')
    if s['fitMusic'] and not s['tracks']:
        raise ValueError('Add music before fitting the show to it')
    return s


def auto_title(s, live):
    names = {m['id']: m['name'] for m in live['members']}
    def who(lang):
        return ', '.join(names[p].get(lang) or next(iter(names[p].values()), '') for p in s['people'])
    word = {'newyear': 'New Year', 'christmas': 'Christmas', 'holidays': 'New Year and Christmas',
            'birthday': 'Birthdays', 'trips': 'Trips', 'events': 'Chosen events'}.get(s['occasion'])
    try:
        from . import trip_places
    except ImportError:
        import trip_places
    pairs = trip_places.terms()[0]
    words = (word, pairs.get(word, word)) if word else None
    en = f"{words[0]}: {who('en')}" if words else who('en')
    uk = f"{words[1]}: {who('uk')}" if words else who('uk')
    return en[:120], uk[:120]


# ---------------------------------------------------------------- candidates and selection

def _when(photo):
    """(date 'YYYY-MM-DD', hour or None) of a photo with a full date, else (None, None)."""
    d = str(photo.get('date') or '')
    if len(d) < 10 or photo.get('datePrecision') in ('year', 'month') or photo.get('dateFrom') == 'event':
        return None, None
    try:
        datetime.date.fromisoformat(d[:10])
    except ValueError:
        return None, None
    hour = int(d[11:13]) if len(d) >= 13 and d[11:13].isdigit() else None
    return d[:10], hour


def _anniversary(born, year):
    try:
        return datetime.date(year, int(born[5:7]), int(born[8:10]))
    except ValueError:      # 29 February in a year without it is kept on 28 February
        return datetime.date(year, 2, 28)


def _near_birthday(day, born, span=2):
    """Within `span` days of a birthday, counting real days, also across the turn of the year."""
    d = datetime.date.fromisoformat(day)
    return day >= born and any(abs((d - _anniversary(born, y)).days) <= span for y in (d.year - 1, d.year, d.year + 1))


def occasion_words():
    try:
        data = json.loads(NAMES.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {}
    return {k: [w.casefold() for w in v] for k, v in data.items() if isinstance(v, list)}


def named(event, occasion, words):
    """An event whose title names the occasion, in English or Ukrainian."""
    keys = {'newyear': ('newyear',), 'christmas': ('christmas',), 'holidays': ('newyear', 'christmas'),
            'birthday': ('birthday',)}.get(occasion, ())
    text = ' '.join(str(event.get(k) or '') for k in ('title', 'titleUk', 'editTitle')).casefold()
    return any(w in text for k in keys for w in words.get(k, ()))


def in_occasion(s, event, photo, births, words=None):
    occasion = s['occasion']
    if occasion in ('', 'events'):
        return occasion == ''
    if occasion == 'trips':
        return event.get('kind') == 'trip'
    if named(event, occasion, occasion_words() if words is None else words):
        return True
    day, hour = _when(photo)
    if not day:
        return False
    md = day[5:]
    new_year = (md == '12-31' and (hour is None or hour >= 18)) or (md == '01-01' and (hour is None or hour < 12))
    christmas = md in ('12-24', '12-25')
    if occasion == 'newyear':
        return new_year
    if occasion == 'christmas':
        return christmas
    if occasion == 'holidays':
        return new_year or christmas
    return _near_birthday(day, births[s['people'][0]])


def _hidden(admin, db):
    """Photos family members cannot see now: hidden, purged, or waiting in the privacy or document check."""
    hidden = set(admin.hidden_ids())
    if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='review_items'").fetchone():
        hidden |= {p for p, in db.execute("SELECT photo FROM review_items WHERE state='open' AND kind IN ('sensitive','document')")}
    return hidden


def _people(admin, live):
    """{photo id: member ids on it}: library names, confirmed faces and names the album found after its accuracy check."""
    out = {}
    for member, views in admin.member_photos(live).items():
        for view in ('tagged', 'confirmed', 'found'):
            for p in views.get(view, ()):
                out.setdefault(p, set()).add(member)
    return out


def visible_index(admin, db):
    """{photo id: (event, photo)} for photos family members see now, in events still in the album. Videos too."""
    hidden = _hidden(admin, db)
    return {k: (e, p) for k, (e, p, h) in admin.review_index().items()
            if not h and not e.get('deleted') and k not in hidden}


def context(admin):
    """Everything selection needs, read once: the visible photos, who is on them, scores, stacks and birthdays."""
    try:
        from . import cover_evidence
    except ImportError:
        import cover_evidence
    live = admin.store.site_settings()
    events = admin.store.events()
    admin.store.confirmed_names(events)
    edits = admin.store.all()
    with closing(admin.store.connect()) as db:
        migrate(db)
        index = visible_index(admin, db)
        for e, p in index.values():
            title = edits.get(e['id'], {}).get('title')
            if title and e.get('editTitle') != title:
                e['editTitle'] = title
        births = admin.store.birthdays(db)
        stacks = admin.active_stacks(db)
        votes = db.execute('SELECT id,event,photo,delta,actor FROM event_cover_vote ORDER BY id').fetchall()
        favourites = {p for p, in db.execute('SELECT photo FROM favourites')}
        tracks = {t: s for t, s in db.execute('SELECT id,seconds FROM music_track')}
        values, weights = cover_evidence.collect(admin, db, events, set(admin.hidden_ids()), votes, favourites)
    # One photo per stack or series: the frame the album shows; the others are its alternatives.
    covered = {}
    for by_stack in stacks.values():
        for shown, others in by_stack.values():
            for o in others:
                covered[o] = shown
    scores = {k: sum(w * x for w, x in zip(weights, v)) for k, v in values.items()}
    return dict(live=live, index=index, births=births, covered=covered, scores=scores, people=_people(admin, live),
                tracks=tracks, words=occasion_words(), renderer=_video().renderer(admin))


def candidates(ctx, s):
    """Photos and videos that fit the settings, best first, one per stack and one of each kind per minute of an event."""
    births, chosen, out = ctx['births'], set(s['people']), []
    added = set(s['events'])
    for k, (event, photo) in ctx['index'].items():
        if k in ctx['covered'] and ctx['covered'][k] in ctx['index']:
            continue
        on = ctx['people'].get(k, set())
        if not (chosen <= on if s['together'] else chosen & on):
            continue
        day = str(photo.get('date') or '')[:10]
        if s['from'] and (not day or day < s['from']):
            continue
        if s['to'] and (not day or day > s['to']):
            continue
        if not (in_occasion(s, event, photo, births, ctx['words']) or event['id'] in added):
            continue
        share = len(chosen & on) / len(chosen)
        out.append(dict(photo=k, event=event['id'], date=str(photo.get('date') or ''), year=day[:4] or 'unknown',
                        score=ctx['scores'].get(k, 0.) + .5 * share, seconds=film_seconds(photo)))
    out.sort(key=lambda c: (-c['score'], c['date'], c['photo']))
    seen, unique = set(), []
    for c in out:
        minute = (c['event'], c['date'][:16], bool(c['seconds'])) if len(c['date']) >= 16 else None
        if minute and minute in seen:
            continue
        seen.add(minute)
        unique.append(c)
    return unique


def film_seconds(photo):
    """How long a video is on the screen; 0 for a photo, which has the seconds of the show."""
    return highlight_films.part(photo)['seconds'] if highlight_films.is_film(photo) else 0


def target_seconds(s, tracks):
    music = sum(tracks.get(t, 0) for t in s['tracks'])
    return (music if s['fitMusic'] and music else s['minutes'] * 60), music


def most_of_an_event(n, pool):
    """The most items of one event among `n`, or None when `pool` has too few events for a limit."""
    return max(1, math.floor(CAP_SHARE * n)) if len({c['event'] for c in pool}) >= CAP_EVENTS else None


def slots(s, target, years):
    cards = TIMING['title'] + TIMING['end'] + (TIMING['year'] * years if s['yearCards'] else 0)
    return max(0, math.floor((target - cards) / s['secondsPerPhoto']))


def pick(pool, n, pinned, s, births):
    """n photos from `pool` (best first), spread over years, at most 15% from one event when there are 7 or more events.
    `pinned` photos are always kept and count towards the slots."""
    chosen = [c for c in pool if c['photo'] in pinned]
    n = max(n, len(chosen))
    rest = [c for c in pool if c['photo'] not in pinned]
    cap = most_of_an_event(n, pool)
    per_event = {}
    for c in chosen:
        per_event[c['event']] = per_event.get(c['event'], 0) + 1
    def fits(c):
        return cap is None or per_event.get(c['event'], 0) < cap
    def take(c):
        chosen.append(c)
        per_event[c['event']] = per_event.get(c['event'], 0) + 1
    by_year = {}
    for c in rest:
        by_year.setdefault(c['year'], []).append(c)
    room = n - len(chosen)
    if room > 0 and by_year:
        # Every year gets a share by its number of photos, at least one while there is room.
        years = sorted(by_year)
        if s['occasion'] == 'birthday' or room >= len(years):
            quota = {y: 1 for y in years[:room]}
        else:
            step = len(years) / room
            quota = {years[int(i * step)]: 1 for i in range(room)}
        left = room - sum(quota.values())
        total = sum(len(by_year[y]) for y in years)
        if left > 0:
            shares = {y: left * len(by_year[y]) / total for y in years}
            for y in years:
                quota[y] = quota.get(y, 0) + int(shares[y])
            for y in sorted(years, key=lambda y: shares[y] - int(shares[y]), reverse=True)[:room - sum(quota.values())]:
                quota[y] += 1
        for y, q in quota.items():
            for c in by_year[y]:
                if q <= 0:
                    break
                if fits(c):
                    take(c)
                    q -= 1
        used = {c['photo'] for c in chosen}
        for c in rest:     # fill what the spread left, best first, still within the cap
            if len(chosen) >= n:
                break
            if c['photo'] not in used and fits(c):
                take(c)
                used.add(c['photo'])
        for c in rest:     # the cap spreads a show; it never makes it shorter than the photos allow
            if len(chosen) >= n:
                break
            if c['photo'] not in used:
                take(c)
                used.add(c['photo'])
    return sorted(chosen, key=lambda c: (c['date'], c['photo']))


def propose(ctx, s, keep, excluded):
    """The item list for these settings: `keep` are pinned items that stay, `excluded` never come back. The photos are
    chosen first, as if there were no videos; then videos take the place of some."""
    pool = [c for c in candidates(ctx, s) if c['photo'] not in excluded]
    pinned = {p for p in keep if any(c['photo'] == p for c in pool)}
    target, _ = target_seconds(s, ctx['tracks'])
    photos, films = [c for c in pool if not c['seconds']], [c for c in pool if c['seconds']]
    kept = [c for c in films if c['photo'] in pinned]
    # The most photos that fit with their title, year and end cards: fewer photos can also mean fewer year cards.
    n = slots(s, target, 0)
    chosen = pick(photos, n, pinned, s, ctx['births'])
    while n > len(pinned) - len(kept) and length(s, chosen + kept) > target:
        n = min(n - 1, len(chosen) - 1)
        chosen = pick(photos, n, pinned, s, ctx['births'])
    chosen = highlight_films.mix(chosen + kept, films, pinned, lambda some: length(s, some) <= target,
                                 most_of_an_event(len(chosen + kept), pool))
    chosen.sort(key=lambda c: (c['date'], c['photo']))
    return [dict(photo=c['photo'], pinned=c['photo'] in pinned) for c in chosen], pool


def length(s, chosen):
    """The seconds of a show, as `timeline()` in highlight-player.js counts them."""
    years = {c['year'] for c in chosen}
    return round(TIMING['title'] + TIMING['end'] + (TIMING['year'] * len(years) if s['yearCards'] else 0)
                 + sum(c['seconds'] or s['secondsPerPhoto'] for c in chosen), 1)


def shown(ctx, items):
    """What `length` needs of a saved list."""
    photos = [ctx['index'][i['photo']][1] for i in items if i['photo'] in ctx['index']]
    return [dict(year=str(p.get('date') or '')[:4] or 'unknown', seconds=film_seconds(p)) for p in photos]


def summary(ctx, s, items, pool):
    target, music = target_seconds(s, ctx['tracks'])
    rows = shown(ctx, items)
    used, seconds = len(items), length(s, rows)
    if any(row['seconds'] for row in rows):     # videos last longer, so the time decides how many photos are missing
        needed = max(0, used + math.floor((target - seconds) / s['secondsPerPhoto']))
    else:
        needed = slots(s, target, len({row['year'] for row in rows}) if s['yearCards'] else 0)
    # "few": not enough eligible photos to fill the length. One photo short because another would need a new year card is not "few".
    few = len(pool) < needed or (used < needed and len(pool) <= used)
    verdict = 'none' if not pool else 'few' if few else 'many' if len(pool) > 2 * needed else 'ok'
    return dict(needed=needed, found=len(pool), used=used, seconds=seconds, musicSeconds=music, verdict=verdict)


def age(born, day):
    if not born or not day:
        return None
    b = datetime.date.fromisoformat(born if len(born) == 10 else born + '-07-01')
    d = datetime.date.fromisoformat(day)
    years = d.year - b.year - ((d.month, d.day) < (b.month, b.day))
    return years if years >= 0 else None


def caption(s, births, photo):
    if not s['ageCaptions'] or len(s['people']) != 1:
        return None
    born = births.get(s['people'][0], '')
    years = age(born, _when(photo)[0]) if born else None
    return None if years is None else dict(person=s['people'][0], years=years)


def item_view(ctx, s, item, admin_side):
    event, photo = ctx['index'][item['photo']]
    k = item['photo']
    day = str(photo.get('date') or '')
    out = dict(photo=k, pinned=item.get('pinned', False), year=day[:4] or 'unknown', event=event['id'], date=day,
               place=photo.get('place') or event.get('place', ''))
    if admin_side:
        out.update(thumb=f'/api/admin/media/{k}/thumb', full=f'/api/admin/media/{k}/full')
    else:
        out.update(thumb=photo.get('thumb') or photo.get('src'), full=photo.get('full') or photo.get('preview') or photo.get('src'))
    out.update(highlight_films.fields(photo, highlight_films.admin_play(photo) if admin_side else photo.get('play')))
    c = caption(s, ctx['births'], photo)
    if c:
        out['caption'] = c
    return out


def view(ctx, h, with_items=True):
    """The administrator's view of a highlight: settings, the working item list with what is visible now, and the summary."""
    s = h['settings']
    items = [i for i in h['items'] if i['photo'] in ctx['index']]
    pool = [c for c in candidates(ctx, s) if c['photo'] not in h['excluded']]
    out = dict(id=h['id'], revision=h['revision'], state=h['state'], **s, cover=h['cover'], excluded=h['excluded'],
               pending=bool(h['pending']), rebuild=bool(h['rebuild']), undo=h.get('undo', ''),
               render=_video().describe(ctx.get('renderer'), h, ctx['index']),
               summary=summary(ctx, s, items, pool) if h['built'] else None, timing=dict(TIMING, photo=s['secondsPerPhoto']),
               created=h['created'], updated=h['updated'], approved=h['approved'])
    if with_items:
        out['items'] = [item_view(ctx, s, i, True) for i in items]
    else:
        out.update(itemCount=len(items), **highlight_films.count(ctx, items))
        cover = h['cover'] if h['cover'] in ctx['index'] else (items[0]['photo'] if items else '')
        out['coverThumb'] = f'/api/admin/media/{cover}/thumb' if cover else ''
    return out


# ---------------------------------------------------------------- requests

def _check(body, h, ctx):
    if not isinstance(body, dict) or type(body.get('revision')) is not int or body.get('revision') != h['revision']:
        raise Stale(view(ctx, h))


# Only editable fields. Never rewind the revision, restore a deleted export or replay a render job.
EDIT_FIELDS = ('settings', 'items', 'cover', 'excluded', 'built', 'rebuild', 'state', 'pending', 'published', 'approved')


def _snapshot(h):
    return json.dumps({k: h[k] for k in EDIT_FIELDS})


def _write(admin, ident, body, change, action):
    """Read the context outside the transaction, then apply `change(h, ctx)` with the revision checked inside it."""
    ctx = context(admin)
    with lock, closing(admin.store.connect()) as db, db:
        migrate(db)
        db.execute('BEGIN IMMEDIATE')
        h = _row(db, ident)
        _check(body, h, ctx)
        if action in ('undo', 'unpublish') and set(body) != {'revision'}:
            raise ValueError('Invalid request')
        before = _snapshot(h)
        was_public = h['published']
        result = change(db, h, ctx)
        if action != 'undo' and before != _snapshot(h):
            h['undo'] = 'reapprove' if action == 'approve' and was_public else action
            db.execute('INSERT OR REPLACE INTO highlight_undo VALUES (?,?,?,?)',
                       (ident, h['revision'] + 1, h['undo'], before))
        elif action != 'undo':
            # No-op saves leave the undo slot and any finished video intact.
            return dict(view(ctx, h), **(result or {}))
        if action in ('unpublish', 'undo', 'approve'):
            db.execute('INSERT INTO admin_log(at,action,photo,event,kind,admin) VALUES(?,?,?,?,?,?)',
                       (datetime.datetime.now(datetime.timezone.utc).isoformat(), 'highlight-' + action,
                        '', '', ident, getattr(admin.actor, 'name', '') or ''))
        _save(db, h)
        out = view(ctx, h)
    if was_public != h['published']:
        admin.highlight_changes.publish()
    if result:
        out.update(result)
    return out


def _alternatives(ctx, h, photo, limit):
    if photo not in ctx['index']:
        raise LookupError('Photo not found')
    event, p = ctx['index'][photo]
    year = str(p.get('date') or '')[:4]
    used = {i['photo'] for i in h['items']} | set(h['excluded'])
    pool = [c for c in candidates(ctx, h['settings']) if c['photo'] not in used
            and (c['event'] == event['id'] or c['year'] == year)]
    pool.sort(key=lambda c: (c['event'] != event['id'], -c['score']))
    return [dict(photo=c['photo'], thumb=f"/api/admin/media/{c['photo']}/thumb", full=f"/api/admin/media/{c['photo']}/full",
                 date=c['date'], place=photo.get('place') or ctx['index'][c['photo']][0].get('place', ''),
                 score=round(c['score'], 3), **highlight_films.fields(photo, highlight_films.admin_play(photo)))
            for c in pool[:limit] for photo in [ctx['index'][c['photo']][1]]]


def options(admin, start='', end=''):
    start, end = _date(start, 'start'), _date(end, 'end')
    live = admin.store.site_settings()
    language = live['site']['sourceLanguage']
    edits = admin.store.all()
    with closing(admin.store.connect()) as db:
        index = visible_index(admin, db)
    counts, events = {}, {}
    for e, p in index.values():
        kind = 'videos' if highlight_films.is_film(p) else 'photos'
        found = counts.setdefault(e['id'], dict(photos=0))
        found[kind] = found.get(kind, 0) + 1
        events[e['id']] = e
    out = []
    for ident, e in events.items():
        if start and (e.get('end') or e.get('start', '')) < start or end and e.get('start', '') > end:
            continue
        edit = edits.get(ident, {})
        out.append(dict(id=ident, title=edit.get('title') or e.get('title', ''), titleUk=e.get('titleUk', ''),
                        start=e.get('start', ''), end=e.get('end', ''), kind=e.get('kind', ''), **counts[ident]))
    out.sort(key=lambda e: (e['start'], e['id']), reverse=True)
    people = [dict(id=m['id'], name=m['name'].get(language) or next(iter(m['name'].values()), ''), kind=m.get('kind', 'person'))
              for m in live['members']]
    return dict(people=people, events=out)


def create(admin, body):
    if not isinstance(body, dict):
        raise ValueError('Invalid request')
    ctx = context(admin)
    s = settings_from(body, DEFAULTS, ctx['live'], ctx['tracks'], ctx['births'])
    if not s['title']:
        s['title'], s['titleUk'] = auto_title(s, ctx['live'])
    items, _ = propose(ctx, s, set(), set())
    stamp = time.time()
    h = dict(id=secrets.token_hex(8), revision=0, state='draft', settings=s, items=items, excluded=[], cover='',
             built=True, rebuild=False, published=None, pending=False, render=no_render(), created=stamp, updated=stamp,
             approved=None)
    with lock, closing(admin.store.connect()) as db, db:
        migrate(db)
        db.execute('BEGIN IMMEDIATE')
        tracks_exist(db, s)
        _save(db, h)
    return view(ctx, h)


def listing(admin):
    ctx = context(admin)
    with closing(admin.store.connect()) as db:
        migrate(db)
        rows = [_row(db, i) for i, in db.execute('SELECT id FROM highlight ORDER BY created DESC')]
    return dict(highlights=[view(ctx, h, with_items=False) for h in rows])


def one(admin, ident):
    ctx = context(admin)
    with closing(admin.store.connect()) as db:
        migrate(db)
        return view(ctx, _row(db, ident))


def tracks_exist(db, s):
    """Checked again inside the write transaction: music.py may have deleted a track since the request was read."""
    known = {t for t, in db.execute('SELECT id FROM music_track')}
    if any(t not in known for t in s['tracks']):
        raise ValueError('Choose up to 10 music tracks from the music list')


def needs_rebuild(ctx, old, new, items):
    """Choosing photos again is needed when the eligible photos change, or when the show now holds a different
    number of photos. Titles, captions, zoom and music that does not set the length do not need it."""
    if any(old[k] != new[k] for k in SELECTION):
        return True
    years = {ctx['index'][i['photo']][1].get('date', '')[:4] or 'unknown' for i in items if i['photo'] in ctx['index']}
    count = lambda s: slots(s, target_seconds(s, ctx['tracks'])[0], len(years) if s['yearCards'] else 0)
    return count(old) != count(new)


def change_settings(admin, ident, body):
    def apply(db, h, ctx):
        s = settings_from({k: v for k, v in body.items() if k != 'revision'}, h['settings'], ctx['live'], ctx['tracks'], ctx['births'])
        tracks_exist(db, s)
        if s != h['settings']:
            if needs_rebuild(ctx, h['settings'], s, h['items']):
                h['rebuild'] = True
            h['settings'] = s
            h['pending'] = h['state'] == 'approved'
    return _write(admin, ident, body, apply, 'settings')


def build(admin, ident, body):
    if not isinstance(body, dict) or set(body) - {'revision', 'preview', 'ticket'}:
        raise ValueError('Invalid request')
    if body.get('preview') is not None and body.get('preview') is not True:
        raise ValueError('Invalid request')
    if body.get('preview') and 'ticket' in body:
        raise ValueError('Invalid request')
    ctx = context(admin)
    with closing(admin.store.connect()) as db:
        migrate(db)
        h = _row(db, ident)
    _check(body, h, ctx)
    keep = {i['photo'] for i in h['items'] if i.get('pinned')}
    items, _ = propose(ctx, h['settings'], keep, set(h['excluded']))
    before = {i['photo'] for i in h['items']}
    after = {i['photo'] for i in items}
    diff = dict(added=sorted(after - before), removed=sorted(before - after))
    if body.get('preview'):
        ticket = secrets.token_urlsafe(18)
        with lock, closing(admin.store.connect()) as db, db:
            migrate(db)
            db.execute('DELETE FROM highlight_ticket WHERE at<? OR highlight=?', (time.time() - KEEP_TICKETS, ident))
            db.execute('INSERT INTO highlight_ticket VALUES(?,?,?,?,?)', (ticket, ident, h['revision'], json.dumps(items), time.time()))
        proposal = dict(h, items=items)
        return dict(proposal=view(ctx, proposal), diff=diff, ticket=ticket)
    def apply(db, h, ctx):
        if 'ticket' in body:
            row = db.execute('SELECT revision,proposal FROM highlight_ticket WHERE ticket=? AND highlight=? AND at>=?',
                             (body['ticket'], ident, time.time() - KEEP_TICKETS)).fetchone()
            # A proposal is applied only as it was shown: a stale one is refused, never merged.
            if not row or row[0] != h['revision'] or json.loads(row[1]) != items:
                raise Stale(view(ctx, h))
            db.execute('DELETE FROM highlight_ticket WHERE ticket=?', (body['ticket'],))
        h['items'] = items
        h['built'] = True
        h['rebuild'] = False
        if h['cover'] not in after:
            h['cover'] = ''
        h['pending'] = h['state'] == 'approved'
        return dict(diff=diff)
    return _write(admin, ident, body, apply, 'build')


def items_change(admin, ident, body):
    if not isinstance(body, dict) or set(body) - {'revision', 'action', 'photo', 'with', 'to'}:
        raise ValueError('Invalid request')
    action, photo = body.get('action'), body.get('photo')
    if action not in ACTIONS or not isinstance(photo, str):
        raise ValueError('Invalid request')
    def apply(db, h, ctx):
        used = [i['photo'] for i in h['items']]
        if action == 'restore':
            if photo not in h['excluded']:
                raise LookupError('This photo is not left out')
            h['excluded'].remove(photo)
            return None
        if photo not in used:
            raise LookupError('This photo is not in the highlight')
        at = used.index(photo)
        if action == 'replace':
            new = body.get('with')
            pool = {c['photo'] for c in candidates(ctx, h['settings'])}
            if not isinstance(new, str) or new in used or new in h['excluded'] or new not in pool:
                raise ValueError('Choose a photo from the suggestions')
            h['items'][at] = dict(photo=new, pinned=True)
            h['excluded'].append(photo)
        elif action == 'remove':
            h['items'].pop(at)
            h['excluded'].append(photo)
            spare = [c for c in candidates(ctx, h['settings']) if c['photo'] not in used and c['photo'] not in h['excluded']
                     and not c['seconds']]
            if spare:     # the next best photo takes the free place, also of a video; the order the administrator set stays
                h['items'].insert(at, dict(photo=spare[0]['photo'], pinned=False))
        elif action in ('pin', 'unpin'):
            h['items'][at]['pinned'] = action == 'pin'
        elif action == 'move':
            to = body.get('to')
            if type(to) is not int or not 0 <= to < len(used):
                raise ValueError('Invalid position')
            h['items'].insert(to, h['items'].pop(at))
        elif action == 'cover':
            h['cover'] = photo
        if h['cover'] and h['cover'] not in {i['photo'] for i in h['items']}:
            h['cover'] = ''
        h['pending'] = h['state'] == 'approved'
        return None
    return _write(admin, ident, body, apply, action)


def approve(admin, ident, body):
    def apply(db, h, ctx):
        if h['rebuild']:
            raise ValueError('Choose the photos again before approving: the people, dates, occasion or length changed')
        if not h['built'] or not any(i['photo'] in ctx['index'] for i in h['items']):
            raise ValueError('Add photos before approving')
        tracks_exist(db, h['settings'])
        h['state'] = 'approved'
        h['pending'] = False
        h['approved'] = time.time()
        h['published'] = dict(settings=h['settings'], items=h['items'], cover=h['cover'], excluded=h['excluded'],
                              approved=h['approved'])
    return _write(admin, ident, body, apply, 'approve')


def discard(admin, ident, body):
    def apply(db, h, ctx):
        if not h['published']:
            raise ValueError('There is no approved version to go back to')
        pub = h['published']
        h['settings'], h['items'], h['cover'] = pub['settings'], pub['items'], pub['cover']
        h['excluded'] = list(pub.get('excluded', []))
        h['pending'] = False
        h['rebuild'] = False
    return _write(admin, ident, body, apply, 'discard')


def unpublish(admin, ident, body):
    def apply(db, h, ctx):
        if not h['published']:
            raise ValueError('This highlight is already private')
        # A finished, current file keeps its original path. It is now admin-only.
        if _video().valid(h, ctx['index']):
            h['render']['matches'] = h['revision'] + 1
        h.update(state='draft', published=None, approved=None, pending=False)
    return _write(admin, ident, body, apply, 'unpublish')


def undo(admin, ident, body):
    def apply(db, h, ctx):
        row = db.execute('SELECT snapshot FROM highlight_undo WHERE highlight=? AND revision=?',
                         (ident, h['revision'])).fetchone()
        if not row:
            raise ValueError('There is no change left to undo for this highlight')
        previous = json.loads(row[0])
        tracks_exist(db, previous['settings'])
        if previous['published']:
            tracks_exist(db, previous['published']['settings'])
        # Only a matching file from before the last change may be reused.
        render = h['render']
        matched = render.get('matches', render.get('revision'))
        same_selection = h['undo'] in ('approve', 'unpublish') and matched == h['revision']
        if render.get('state') == 'done' and (matched == h['revision'] - 1 or same_selection):
            render['matches'] = h['revision'] + 1
        h.update(previous)
        h['undo'] = ''
        db.execute('DELETE FROM highlight_undo WHERE highlight=?', (ident,))
    return _write(admin, ident, body, apply, 'undo')


def delete(admin, ident, body):
    ctx = context(admin)
    with lock, closing(admin.store.connect()) as db, db:
        migrate(db)
        db.execute('BEGIN IMMEDIATE')
        h = _row(db, ident)
        _check(body, h, ctx)
        db.execute('DELETE FROM highlight WHERE id=?', (ident,))
        db.execute('DELETE FROM highlight_undo WHERE highlight=?', (ident,))
        db.execute('DELETE FROM highlight_ticket WHERE highlight=?', (ident,))
    if h['published']:
        admin.highlight_changes.publish()
    ctx['renderer'].forget(ident)
    return {'ok': True}


def render(admin, ident, action, body):
    """Make, stop or delete the video of an approved highlight (hosting/highlight_video.py)."""
    video = _video().renderer(admin)
    if action == 'start':
        return video.start(ident, body)
    if action == 'stop':
        return video.stop(ident, body)
    return video.remove(ident, body)


def request(admin, method, rest, body, query):
    """Admin routes after /api/admin/highlights, split on '/'. Raises Stale for a 409 with the current state."""
    if method == 'GET' and not rest:
        return listing(admin)
    if method == 'GET' and rest == ['options']:
        return options(admin, (query.get('from') or [''])[0], (query.get('to') or [''])[0])
    if method == 'POST' and not rest:
        return create(admin, body)
    if not rest or not rest[0].isalnum() or len(rest[0]) != 16:
        raise LookupError('Highlight not found')
    ident, tail = rest[0], rest[1:]
    if method == 'GET' and not tail:
        return one(admin, ident)
    if method == 'GET' and tail == ['alternatives']:
        limit = (query.get('limit') or ['5'])[0]
        if not limit.isdigit() or not 1 <= int(limit) <= 10:
            raise ValueError('Invalid request')
        ctx = context(admin)
        with closing(admin.store.connect()) as db:
            migrate(db)
            h = _row(db, ident)
        return dict(alternatives=_alternatives(ctx, h, (query.get('photo') or [''])[0], int(limit)))
    if method == 'GET' and tail == ['video']:
        raise LookupError('There is no video for this highlight yet')
    if method != 'POST':
        raise LookupError('Not found')
    if not tail:
        return change_settings(admin, ident, body)
    if tail == ['build']:
        return build(admin, ident, body)
    if tail == ['items']:
        return items_change(admin, ident, body)
    if tail == ['approve']:
        return approve(admin, ident, body)
    if tail == ['unpublish']:
        return unpublish(admin, ident, body)
    if tail == ['undo']:
        return undo(admin, ident, body)
    if tail == ['discard']:
        return discard(admin, ident, body)
    if tail == ['delete']:
        return delete(admin, ident, body)
    if tail == ['render']:
        return render(admin, ident, 'start', body)
    if tail in (['render', 'stop'], ['render', 'delete']):
        return render(admin, ident, tail[1], body)
    raise LookupError('Not found')


# ---------------------------------------------------------------- family reads

def _published(admin):
    with closing(admin.store.connect()) as db:
        migrate(db)
        rows = [_row(db, i) for i, in db.execute("SELECT id FROM highlight WHERE state='approved' ORDER BY approved DESC")]
        index = visible_index(admin, db)
        births = admin.store.birthdays(db)
        tracks = {t: s for t, s in db.execute('SELECT id,seconds FROM music_track')}
    return rows, dict(index=index, births=births, tracks=tracks, renderer=_video().renderer(admin))


def _family(ctx, h, with_items):
    pub = h['published']
    s = pub['settings']
    items = [i for i in pub['items'] if i['photo'] in ctx['index']]
    cover = pub['cover'] if pub['cover'] in {i['photo'] for i in items} else (items[0]['photo'] if items else '')
    photo = ctx['index'][cover][1] if cover else {}
    out = dict(id=h['id'], title=s['title'], titleUk=s['titleUk'], cover=cover,
               coverThumb=photo.get('thumb') or photo.get('src') or '', seconds=length(s, shown(ctx, items)),
               itemCount=len(items), **highlight_films.count(ctx, items),
               tracks=[dict(id=t, seconds=ctx['tracks'][t]) for t in s['tracks'] if t in ctx['tracks']],
               musicEnd=s['musicEnd'], ageCaptions=s['ageCaptions'], zoom=s['zoom'], yearCards=s['yearCards'],
               timing=dict(TIMING, photo=s['secondsPerPhoto']))
    # The video only while it still matches what family members see now.
    video = _video().describe(ctx['renderer'], h, ctx['index'], family=True)
    if video.get('download'):
        out['video'] = video['download']
    if with_items:
        out['items'] = []
        for i in items:
            v = item_view(ctx, s, i, False)
            out['items'].append({k: v[k] for k in ('photo', 'full', 'thumb', 'date', 'year', 'caption', 'media', 'play', 'from', 'seconds') if k in v})
    return out


def family_list(admin):
    rows, ctx = _published(admin)
    return dict(highlights=[_family(ctx, h, False) for h in rows if h['published']])


def family_one(admin, ident):
    rows, ctx = _published(admin)
    for h in rows:
        if h['id'] == ident and h['published']:
            return _family(ctx, h, True)
    raise LookupError('Highlight not found')
