"""Photo shoots: keep a shoot as one separate event on one chosen day.

No new database tables or schema bump:
- `upload_events.payload` stores `"separate": true` (keeping `"kind": "day"`).
- `edits.payload` may store `"separate": true` or `"separate": false`.
  An explicit `false` in `edits` always overrides `true` in `upload_events`.
"""
import datetime as dt
import json
import re
import uuid
from contextlib import closing

MONTHS = (
    'January', 'February', 'March', 'April', 'May', 'June',
    'July', 'August', 'September', 'October', 'November', 'December',
)
DAY_RE = re.compile(r'^\d{4}-\d{2}-\d{2}$')
NUM_SPLIT = re.compile(r'(\d+)')


def _uploads():
    if __package__:
        from . import uploads
    else:
        import uploads
    return uploads


def valid_day(value):
    """True when `value` is a real YYYY-MM-DD calendar date."""
    if not isinstance(value, str) or not DAY_RE.fullmatch(value):
        return False
    try:
        dt.date.fromisoformat(value)
        return True
    except ValueError:
        return False


def default_title(day):
    """Plain default title for a photo shoot on `day` (YYYY-MM-DD)."""
    return f"Photo shoot \u00b7 {int(day[8:10])} {MONTHS[int(day[5:7]) - 1]} {day[:4]}"


def is_separate(event, edit=None):
    """Effective separate flag: explicit boolean in `edits` beats `upload_events`."""
    if isinstance(edit, dict) and isinstance(edit.get('separate'), bool):
        return edit['separate']
    return bool(isinstance(event, dict) and event.get('separate'))


def apply_edit(event, edit):
    """Apply an `edits` row's `separate` boolean onto `event` (off always wins)."""
    if isinstance(edit, dict) and isinstance(edit.get('separate'), bool):
        if edit['separate']:
            event['separate'] = True
        else:
            event.pop('separate', None)


def check_separate_edit(payload, updates, allowed):
    """Validate an optional `separate` boolean in an event edit payload."""
    if 'separate' not in payload:
        return
    if type(payload['separate']) is not bool:
        raise ValueError('Invalid event state')
    if not allowed:
        raise PermissionError('Only an administrator can change whether an event stays separate.')
    updates['separate'] = payload['separate']


def event_action(uploads, admin, method, ident, what, payload, stamp):
    """Handle /api/admin/events/<id>/(nearby|merge|separate|move-out) actions."""
    if what == 'nearby' and method == 'GET':
        return 200, {'events': uploads.nearby_events(ident), 'canSeparate': uploads.can_separate(ident)}
    if what == 'merge' and method == 'POST':
        return 200, uploads.merge_events(ident, payload.get('with'))
    if what == 'separate' and method == 'POST':
        return 200, uploads.separate_events(ident)
    if what == 'move-out' and method == 'POST':
        return 200, move_out(uploads, admin, ident, payload.get('photos'), stamp)
    return 405, {'error': 'Method not allowed'}


def is_only_separate_off(edit):
    """True when an `edits` row only records `separate: false` and nothing else.

    Used so turning off `separate` on an auto-titled home event makes it ordinary
    again for home-week offers and regrouping.
    """
    return isinstance(edit, dict) and bool(edit) and set(edit) <= {'separate'} and edit.get('separate') is False


def _single_day(event):
    if not isinstance(event, dict):
        return ''
    start, end = event.get('start', ''), event.get('end', '')
    return start if start and start == end and valid_day(start) else ''


def prepare_batch(payload, load_events):
    """Validate and normalise an upload-page batch specification (day, trip, or shoot)."""
    allowed = {'title', 'place', 'notes', 'target', 'kind', 'shootDate'}
    if set(payload) - allowed:
        raise ValueError('Unknown fields')
    for k, limit in [('title', 160), ('place', 160), ('notes', 20000), ('target', 160), ('kind', 10), ('shootDate', 10)]:
        if not isinstance(payload.get(k, ''), str) or len(payload.get(k, '')) > limit:
            raise ValueError('Check the batch fields')
    spec = {k: payload.get(k, '').strip() for k in allowed}
    shoot_date = spec.pop('shootDate', '')
    is_shoot = spec['kind'] == 'shoot'
    if shoot_date:
        if not is_shoot:
            raise ValueError('Check the batch fields')
        if not valid_day(shoot_date):
            raise ValueError('Check the shoot date')
    if not spec['target'] and not spec['title'] and not is_shoot:
        raise ValueError('Enter an event title')
    spec['privateDraft'] = True
    if is_shoot:
        spec['kind'] = 'day'
        spec['separate'] = True
        if shoot_date:
            spec['shootDate'] = shoot_date
    elif spec['kind'] not in ('day', 'trip'):
        spec['kind'] = 'day'
    if spec['target']:
        existing = {e['id']: e for e in load_events()}
        if spec['target'] not in existing:
            raise ValueError('Event no longer found')
        target = existing[spec['target']]
        if target.get('separate'):
            spec['separate'] = True
            if not spec.get('shootDate'):
                day = _single_day(target)
                if day:
                    spec['shootDate'] = day
    return spec


def apply_publish(spec, payload, existing_events=None):
    """Apply optional shoot overrides at publish time and return the shoot day, or ''."""
    existing_events = existing_events or {}
    target_ev = existing_events.get(spec.get('target', ''))
    is_shoot = bool(spec.get('separate') or (target_ev and target_ev.get('separate')))
    if not is_shoot:
        if 'shootDate' in payload:
            raise ValueError('Invalid photo list')
        return ''
    if 'shootDate' in payload:
        day = payload['shootDate']
        if not isinstance(day, str) or not valid_day(day.strip()):
            raise ValueError('Check the shoot date')
        spec['shootDate'] = day.strip()
    for field, limit in (('title', 160), ('place', 160), ('notes', 20000)):
        if field in payload:
            val = payload[field]
            if not isinstance(val, str) or len(val) > limit:
                raise ValueError('Check the event descriptions')
            spec[field] = val.strip()
    shoot_day = spec.get('shootDate', '')
    if not valid_day(shoot_day) and target_ev:
        shoot_day = _single_day(target_ev)
        if shoot_day:
            spec['shootDate'] = shoot_day
    if not spec.get('target'):
        if not valid_day(shoot_day):
            raise ValueError('Choose the date of the photo shoot')
        if not spec.get('title'):
            spec['title'] = default_title(shoot_day)
    spec['separate'] = True
    return shoot_day if valid_day(shoot_day) else ''


def shoot_photo_date(shoot_day, raw_date):
    """Combine `shoot_day` with `raw_date`'s usable capture time-of-day, or `shoot_day` alone."""
    text = str(raw_date or '').strip()
    if len(text) > 10:
        norm = _uploads().capture_date(text)
        if norm and len(norm) >= 19 and norm[11:19] != '00:00:00':
            return f'{shoot_day}T{norm[11:19]}'
    return shoot_day


def _natural_key(name):
    return tuple(
        (0, int(part)) if part.isdigit() else (1, part)
        for part in NUM_SPLIT.split((name or '').casefold())
        if part
    )


def sort_photos(con, photos):
    """Sort shoot photos in place: timed photos by time-of-day first, untimed after by natural filename."""
    untimed_ids = []
    for p in photos:
        date = p.get('date') or ''
        if not (len(date) > 10 and date[10:11] in ('T', ' ')):
            pid = p.get('id', '')
            if pid.startswith('upload-'):
                untimed_ids.append(pid[7:])
    names = {}
    if untimed_ids and con is not None:
        unique = sorted(set(untimed_ids))
        for i in range(0, len(unique), 500):
            part = unique[i:i + 500]
            marks = ','.join('?' * len(part))
            for fid, fname in con.execute(f'SELECT id,name FROM upload_files WHERE id IN ({marks})', part):
                names[fid] = fname or ''

    def key(p):
        date = p.get('date') or ''
        day = date[:10]
        if len(date) > 10 and date[10:11] in ('T', ' '):
            return (day, 0, date[11:], (), p.get('id', ''))
        pid = p.get('id', '')
        fname = names.get(pid[7:], '') if pid.startswith('upload-') else ''
        return (day, 1, '', _natural_key(fname), pid)

    photos.sort(key=key)


def is_shoot_batch(spec, current):
    """True when an upload batch belongs to a photo shoot."""
    if not isinstance(spec, dict) or 'import' in spec:
        return False
    if spec.get('separate'):
        return True
    target = spec.get('target', '')
    return bool(target and current.get(target, {}).get('separate'))


def place_held_shoot(uploads, con, current, batch_id, spec, ident, d, members, reviewed, recognized, entered, pet=False):
    """Release a held photo from a photo-shoot batch into its shoot on the shoot date."""
    cand = spec.get('target') or (spec.get('publication') or {}).get('eventId', '')
    target_id = cand if cand in current and not current[cand].get('deleted') else ''
    shoot_day = spec.get('shootDate', '')
    if not valid_day(shoot_day) and target_id:
        shoot_day = _single_day(current[target_id])
    if not valid_day(shoot_day):
        fallback = uploads.capture_date(entered or d.get('date')) if hasattr(uploads, 'capture_date') else _uploads().capture_date(entered or d.get('date'))
        shoot_day = fallback[:10] if fallback else ''
    if not valid_day(shoot_day):
        raise ValueError('This photo has no capture date. Add it on the upload page, where the date can be entered')
    date = shoot_photo_date(shoot_day, d.get('date'))
    item = {'id': ident, 'members': members, 'date': date, 'notDocument': True, 'differentPhoto': True}
    if pet is True:
        item['pet'] = True
    if target_id:
        t = current[target_id]
        group = {'target': target_id, 'title': '', 'place': t.get('place', ''), 'kind': 'day', 'notes': '', 'separate': True, 'photoIds': [ident]}
    else:
        title = (spec.get('title') or '').strip() or default_title(shoot_day)
        group = {'target': '', 'title': title, 'place': spec.get('place', ''), 'kind': 'day', 'notes': spec.get('notes', ''), 'separate': True, 'photoIds': [ident]}
    return uploads._publish(
        con, batch_id, {'photos': [item], 'groups': [group], 'shootDate': shoot_day}, current,
        reviewed_private=reviewed, recognized=recognized,
    )


def merge_flag(con, dst, kept_event):
    """Keep the kept event's effective `separate` flag on a merged event."""
    if kept_event.get('separate'):
        dst['separate'] = True
        sort_photos(con, dst['photos'])
    else:
        dst.pop('separate', None)


def move_out(uploads, admin, event_id, photo_ids, stamp):
    """Move selected uploaded photos out of a separate event into their ordinary events.

    Refuses non-separate events and refuses moving every photo out of the event.
    Treats any route that would place a moved photo back into `event_id` as a fault.
    """
    up = _uploads()
    if not isinstance(photo_ids, list) or not photo_ids or any(type(i) is not str for i in photo_ids):
        raise ValueError('Choose at least one photo to move out.')
    want = list(dict.fromkeys(photo_ids))
    want_set = set(want)
    hidden_global = admin.hidden_ids() if admin else frozenset()

    with uploads.lock:
        # Prepare original dates and auto-group placement before opening the write transaction.
        with closing(uploads.connect()) as rcon:
            existing = {e['id']: e for e in uploads.events(rcon)}
            if event_id not in existing or existing[event_id].get('deleted'):
                raise LookupError('Event not found. Refresh the album.')
            ev = existing[event_id]
            if not ev.get('separate'):
                raise ValueError('Photos can be moved out only from a photo shoot.')
            if event_id in uploads.date_events(rcon):
                raise ValueError('The original event has changed. Refresh the plan.')
            row = rcon.execute('SELECT payload FROM upload_events WHERE id=?', (event_id,)).fetchone()
            if not row:
                raise ValueError('Only uploaded photos can be moved; photos of the original archive stay in their event')
            src = json.loads(row[0])
            moving = [dict(p) for p in src['photos'] if p['id'] in want_set]
            if len(moving) != len(want_set):
                if want_set - {p['id'] for p in moving} <= {p['id'] for p in ev['photos']}:
                    raise ValueError('Only uploaded photos can be moved; photos of the original archive stay in their event')
                raise LookupError('Photo not found in the event')
            hidden_here = set(ev.get('hiddenPhotos', [])) | set(hidden_global)
            if want_set & hidden_here:
                raise ValueError('Hidden photos cannot be moved out of a photo shoot. Refresh the page.')
            visible_before = [p for p in ev['photos'] if p['id'] not in hidden_here]
            visible_after = [p for p in visible_before if p['id'] not in want_set]
            if len(moving) >= len(ev['photos']) or (visible_before and not visible_after):
                raise ValueError('Leave at least one photo in this event, or clear the box This is a photo shoot instead.')
            # Restore original EXIF capture date from upload_files when available.
            orig_dates = {}
            short_ids = [p['id'][7:] for p in moving if p['id'].startswith('upload-')]
            for i in range(0, len(short_ids), 500):
                part = short_ids[i:i + 500]
                marks = ','.join('?' * len(part))
                for fid, raw in rcon.execute(f'SELECT id,payload FROM upload_files WHERE id IN ({marks})', part):
                    od = up.capture_date(json.loads(raw).get('date'))
                    if od:
                        orig_dates['upload-' + fid] = od

        auto_photos = []
        for p in moving:
            restored = orig_dates.get(p['id']) or up.capture_date(p.get('date'))
            if not restored:
                raise ValueError('One of the selected photos has no capture date and cannot be placed automatically.')
            p['date'] = restored
            auto_photos.append({
                'id': p['id'],
                'date': restored,
                'people': list(p.get('people', [])),
                **{k: p[k] for k in ('lat', 'lon') if k in p},
            })

        tag = 'moveout-' + uuid.uuid4().hex[:12]
        off = set()
        for attempt in range(6):
            inferred = set()
            groups = uploads.auto_groups(auto_photos, tag, off, inferred=inferred)
            for g in groups:
                if g.get('target') == event_id or g.get('id') == event_id:
                    raise RuntimeError(f'Moved photo routed back into separate event {event_id}')
            # Verify trip doubts before writing.
            with closing(uploads.connect()) as con, con:
                con.execute('BEGIN IMMEDIATE')
                cur_existing = {e['id']: e for e in uploads.events(con)}
                if event_id not in cur_existing or cur_existing[event_id].get('deleted'):
                    raise LookupError('Event not found. Refresh the album.')
                cur_ev = cur_existing[event_id]
                if not cur_ev.get('separate'):
                    raise ValueError('Photos can be moved out only from a photo shoot.')
                if event_id in uploads.date_events(con):
                    raise ValueError('The original event has changed. Refresh the plan.')
                srow = con.execute('SELECT payload FROM upload_events WHERE id=?', (event_id,)).fetchone()
                if not srow:
                    raise ValueError('Only uploaded photos can be moved; photos of the original archive stay in their event')
                src = json.loads(srow[0])
                by_short = {p['id'].removeprefix('upload-'): dict(p) for p in moving}
                if not want_set <= {p['id'] for p in src['photos']}:
                    raise LookupError('Photo not found in the event')
                cur_hidden = set(src.get('hiddenPhotos', []))
                for other in cur_existing.values():
                    cur_hidden.update(other.get('hiddenPhotos', []))
                if con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='admin_purged'").fetchone():
                    cur_hidden.update(r[0] for r in con.execute('SELECT photo FROM admin_purged'))
                if want_set & cur_hidden:
                    raise ValueError('Hidden photos cannot be moved out of a photo shoot. Refresh the page.')
                homes, away_km = uploads.trip_settings(con)
                trip_refused = set()
                for g in groups:
                    target = g.get('target', '')
                    if target and target in cur_existing and cur_existing[target].get('kind') == 'trip':
                        sel = [by_short[i] for i in g['photoIds']]
                        doubts = up.trip_doubts(cur_existing[target]['photos'], sel, homes, away_km)
                        trip_refused |= {k for k in doubts if k not in inferred}
                if trip_refused:
                    if attempt == 5:
                        raise ValueError('Could not place one of the selected photos outside a trip.')
                    off |= trip_refused
                    con.rollback()
                    continue

                moved_hidden = (set(src.get('hiddenPhotos', [])) | set(cur_ev.get('hiddenPhotos', []))) & want_set
                src['photos'] = [p for p in src['photos'] if p['id'] not in want_set]
                src['hiddenPhotos'] = [h for h in src.get('hiddenPhotos', []) if h not in want_set]
                if not src['photos']:
                    raise ValueError('Leave at least one photo in this event, or clear the box This is a photo shoot instead.')
                src['start'] = src['photos'][0]['date'][:10]
                src['end'] = src['photos'][-1]['date'][:10]
                if src.get('cover') not in {p['id'] for p in src['photos']}:
                    src['cover'] = src['photos'][0]['id']
                con.execute('INSERT OR REPLACE INTO upload_events VALUES(?,?)', (event_id, json.dumps(src)))

                dest_ids = []
                for g in groups:
                    target_id = g.get('target') or g.get('id') or ('uploaded-event-' + uuid.uuid4().hex)
                    if target_id == event_id:
                        raise RuntimeError(f'Moved photo routed back into separate event {event_id}')
                    sel = [by_short[i] for i in g['photoIds']]
                    drow = con.execute('SELECT payload FROM upload_events WHERE id=?', (target_id,)).fetchone()
                    if drow:
                        dst = json.loads(drow[0])
                    elif target_id in cur_existing:
                        t = cur_existing[target_id]
                        dst = {'id': target_id, 'title': t['title'], 'place': t.get('place', ''), 'notes': '',
                               'kind': t.get('kind', 'day'), 'photos': [], 'hiddenPhotos': []}
                    else:
                        dst = {'id': target_id, 'title': g.get('title', '') or 'Family day', 'titleSource': 'auto',
                               'place': g.get('place', ''), 'notes': '',
                               'kind': g.get('kind', 'day') if g.get('kind') in ('day', 'trip') else 'day',
                               'photos': [], 'hiddenPhotos': []}
                        if g.get('titleUk'):
                            dst['titleUk'] = g['titleUk']
                        if g.get('placeSource'):
                            dst['placeSource'] = g['placeSource']
                    for p in sel:
                        p['place'] = dst.get('place') or (p.get('place', '') if up.located(p) else '')
                        p['country'] = uploads.country(p) or uploads.country_from_place(p['place']) or (p.get('country') if up.located(p) else '') or up.NO_LOCATION
                        p.pop('onTrip', None)
                        if p['id'] in inferred:
                            p['locationInferred'] = True
                        else:
                            p.pop('locationInferred', None)
                    dst['photos'] += sel
                    dst['photos'].sort(key=lambda p: p['date'])
                    dst['start'] = dst['photos'][0]['date'][:10]
                    dst['end'] = dst['photos'][-1]['date'][:10]
                    if dst.get('cover') not in {p['id'] for p in dst['photos']}:
                        dst['cover'] = dst['photos'][0]['id']
                    sel_ids = {p['id'] for p in sel}
                    dst['hiddenPhotos'] = list(dict.fromkeys(dst.get('hiddenPhotos', []) + sorted(moved_hidden & sel_ids)))
                    con.execute('INSERT OR REPLACE INTO upload_events VALUES(?,?)', (target_id, json.dumps(dst)))
                    up.stacks_follow(con, event_id, target_id, sel_ids)
                    dest_ids.append(target_id)

                actor = getattr(admin.actor, 'name', '') or '' if admin else ''
                con.executemany(
                    "INSERT INTO admin_log(at,action,photo,event,kind,admin) VALUES(?,'event-move-out',?,?,'',?)",
                    [(stamp, pid, event_id, actor) for pid in want],
                )
                if admin is not None:
                    admin.cache_key = None
                return {'ok': True, 'id': event_id, 'moved': len(moving), 'left': len(src['photos']), 'destinations': dest_ids}
