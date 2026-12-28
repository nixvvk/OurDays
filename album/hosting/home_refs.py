"""Move, snapshot and restore event-scoped references during reversible home-week regrouping.

Handles photo_stacks (including video twin stacks), series, event_series_choices,
event_cover_vote, cover_examples and automatic_cover inside the caller's SQLite transaction.
"""
import datetime as dt
import json
import sqlite3

STACK_COLS = 'id,event,cover,alternate,batch,members,score,at,picked'
SERIES_COLS = 'id,event,photos,state,created_at,decided_at,admin,proposed,kept'
CHOICE_COLS = 'id,event,photos,kept,action,admin,revision,at,source'
VOTE_COLS = 'id,event,photo,delta,actor'
EXAMPLE_COLS = 'event,version,choices'
AUTO_COVER_COLS = 'event,photo,version'

AUTO_STACK_PREFIXES = ('auto-', 'scene-', 'rendition-', 'video-')
CHUNK = 500


class UndoBlocked(FileExistsError):
    """A person changed a stack, series, cover or event on a regrouped event after Apply."""
    user_message = True


def event_changed():
    raise UndoBlocked('An event changed after grouping, for example from a new import or edit, so this change cannot be undone.')


def _has_table(db, name):
    return db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)).fetchone() is not None


def _select_by_event(db, table, cols, events, order):
    if not events or not _has_table(db, table):
        return []
    keys = sorted(events)
    rows = []
    for i in range(0, len(keys), CHUNK):
        part = keys[i:i + CHUNK]
        marks = ','.join('?' * len(part))
        rows.extend(list(r) for r in db.execute(f'SELECT {cols} FROM {table} WHERE event IN ({marks})', part))
    key_index = cols.split(',').index(order)
    rows.sort(key=lambda r: r[key_index])
    return rows


def _delete_by_col(db, table, col, values):
    if not values or not _has_table(db, table):
        return
    keys = sorted(values)
    for i in range(0, len(keys), CHUNK):
        part = keys[i:i + CHUNK]
        marks = ','.join('?' * len(part))
        db.execute(f'DELETE FROM {table} WHERE {col} IN ({marks})', part)


def _stack_members(row):
    return json.loads(row[5]) if row[5] else [row[2], row[3]]


def is_auto_stack(row):
    """True when a stack was made by the album itself and nobody changed its shown photo by hand."""
    batch = row[4] or ''
    cover, picked = row[2], row[8] or ''
    return batch.startswith(AUTO_STACK_PREFIXES) and (not picked or cover == picked)


def _default_stacks_follow(db, source, into, moved):
    if __package__:
        from .uploads import stacks_follow
    else:
        from uploads import stacks_follow
    return stacks_follow(db, source, into, moved)


def referenced_events(db):
    """Events referenced by stacks, series, series choices or cover votes."""
    out = set()
    for table in ('photo_stacks', 'series', 'event_series_choices', 'event_cover_vote'):
        if _has_table(db, table):
            out.update(i for i, in db.execute(f'SELECT event FROM {table}'))
    return out


def would_cut(db, event_id, photo_to_dest):
    """True when splitting `event_id` according to `photo_to_dest` would cut any stack, series or series choice."""
    if _has_table(db, 'photo_stacks'):
        for row in db.execute(f'SELECT {STACK_COLS} FROM photo_stacks WHERE event=?', (event_id,)):
            dests = {photo_to_dest[p] for p in _stack_members(row) if p in photo_to_dest}
            if len(dests) > 1:
                return True
    for table in ('series', 'event_series_choices'):
        if _has_table(db, table):
            for (raw,) in db.execute(f'SELECT photos FROM {table} WHERE event=?', (event_id,)):
                dests = {photo_to_dest[p] for p in json.loads(raw) if p in photo_to_dest}
                if len(dests) > 1:
                    return True
    return False


def _photo_owners(events):
    return {p['id']: eid for eid, raw in events.items() for p in json.loads(raw).get('photos', ())}


def rested_covers(db, before_events, after_events):
    """How many chosen covers (`event_cover_vote`) would rest because two or more land in one destination event."""
    touched = set(before_events) | set(after_events)
    votes = _select_by_event(db, 'event_cover_vote', VOTE_COLS, touched, 'id')
    if not votes:
        return 0
    owner_after = _photo_owners(after_events)
    by_dest = {}
    for row in votes:
        dst = owner_after.get(row[2])
        if dst is None and row[1] in after_events:
            dst = row[1]
        if dst is not None:
            by_dest.setdefault(dst, []).append(row)
    return sum(max(0, len(group) - 1) for group in by_dest.values())


def snapshot(db, events):
    """Deterministic snapshot of all event-scoped reference tables for `events`."""
    return {
        'stacks': _select_by_event(db, 'photo_stacks', STACK_COLS, events, 'id'),
        'series': _select_by_event(db, 'series', SERIES_COLS, events, 'id'),
        'choices': _select_by_event(db, 'event_series_choices', CHOICE_COLS, events, 'id'),
        'votes': _select_by_event(db, 'event_cover_vote', VOTE_COLS, events, 'id'),
        'examples': _select_by_event(db, 'cover_examples', EXAMPLE_COLS, events, 'event'),
        'autoCovers': _select_by_event(db, 'automatic_cover', AUTO_COVER_COLS, events, 'event'),
    }


def _repoint_votes(db, pre_votes, pre_examples, owner_after, after_events):
    """Move event_cover_vote and cover_examples into destination events. Newest vote (max id) wins per event."""
    if not pre_votes or not _has_table(db, 'event_cover_vote'):
        return 0
    by_dest = {}
    for row in pre_votes:
        dst = owner_after.get(row[2])
        if dst is None and row[1] in after_events:
            dst = row[1]
        if dst is not None:
            by_dest.setdefault(dst, []).append(row)
    winners = {}
    losers = []
    for dst, group in by_dest.items():
        winner = max(group, key=lambda r: r[0])
        winners[dst] = winner
        losers.extend(r for r in group if r[0] != winner[0])
    for row in losers:
        db.execute('DELETE FROM event_cover_vote WHERE id=?', (row[0],))
    has_examples = _has_table(db, 'cover_examples')
    example_events = {r[0] for r in pre_examples}
    moving = [(dst, w) for dst, w in winners.items() if w[1] != dst]
    if moving:
        # Park moving rows under temporary unique keys first so cycles/swaps never hit UNIQUE(event)
        # and winning rows are never deleted (which would fire forget_cover_choices).
        for dst, w in moving:
            tmp = f'\x00home-move-{w[0]}'
            db.execute('UPDATE event_cover_vote SET event=? WHERE id=?', (tmp, w[0]))
            if has_examples and w[1] in example_events:
                db.execute('UPDATE cover_examples SET event=? WHERE event=?', (tmp, w[1]))
        for dst, w in moving:
            tmp = f'\x00home-move-{w[0]}'
            db.execute('UPDATE event_cover_vote SET event=? WHERE id=?', (dst, w[0]))
            if has_examples:
                db.execute('DELETE FROM cover_examples WHERE event=?', (dst,))
                if w[1] in example_events:
                    db.execute('UPDATE cover_examples SET event=? WHERE event=?', (dst, tmp))
    return len(losers)


def move(db, before_events, after_events, stacks_follow_fn=None):
    """Move stacks, series, series choices and cover votes inside the caller's transaction.

    Returns {'before': snapshot, 'after': snapshot, 'rested': int} for home_undo.
    """
    touched = set(before_events) | set(after_events)
    pre = snapshot(db, touched)
    owner_before = _photo_owners(before_events)
    owner_after = _photo_owners(after_events)
    follow = stacks_follow_fn or _default_stacks_follow

    by_pair = {}
    for pid, src in owner_before.items():
        dst = owner_after.get(pid)
        if dst and dst != src:
            by_pair.setdefault((src, dst), []).append(pid)
    for (src, dst), moved_ids in by_pair.items():
        follow(db, src, dst, moved_ids)

    for table, key in (('series', 'series'), ('event_series_choices', 'choices')):
        if not pre[key] or not _has_table(db, table):
            continue
        for row in pre[key]:
            dests = {owner_after[p] for p in json.loads(row[2]) if p in owner_after}
            if len(dests) > 1:
                raise ValueError('Grouping would split a series across events')
            if len(dests) == 1:
                dst = next(iter(dests))
                if dst != row[1]:
                    db.execute(f'UPDATE {table} SET event=? WHERE id=?', (dst, row[0]))

    rested = _repoint_votes(db, pre['votes'], pre['examples'], owner_after, after_events)
    _delete_by_col(db, 'automatic_cover', 'event', touched)
    post = snapshot(db, touched)
    return {'before': pre, 'after': post, 'rested': rested}


def restore(db, refs_undo, before_events, after_events):
    """Restore exact pre-apply references inside the caller's transaction.

    Blocks with UndoBlocked when a person edited stacks, series or cover votes after Apply.
    Allows automatic covers and album-made stacks/open series added after Apply: late automatic
    stacks follow their photos back to the restored event or end when split.
    """
    pre, post = refs_undo['before'], refs_undo['after']
    touched = set(before_events) | set(after_events)
    owner_before = _photo_owners(before_events)
    cur = snapshot(db, touched)

    if cur['votes'] != post['votes']:
        raise UndoBlocked('A cover choice changed after grouping, so this change cannot be undone.')
    if cur['choices'] != post['choices']:
        raise UndoBlocked('A series choice changed after grouping, so this change cannot be undone.')

    post_series = {r[0]: r for r in post['series']}
    cur_series = {r[0]: r for r in cur['series']}
    late_open_series = []
    for sid, row in post_series.items():
        cur_row = cur_series.get(sid)
        if cur_row == row:
            continue
        # series_list quietly closes an open series to 'gone' when fewer than two frames remain.
        if (row[3] == 'open' and cur_row is not None and cur_row[3] == 'gone'
                and cur_row[:3] == row[:3] and cur_row[4] == row[4] and cur_row[6:] == row[6:]):
            continue
        raise UndoBlocked('A similar-photo review changed after grouping, so this change cannot be undone.')
    for sid, row in cur_series.items():
        if sid not in post_series:
            if row[3] not in ('open', 'gone'):
                raise UndoBlocked('A similar-photo review changed after grouping, so this change cannot be undone.')
            if row[3] == 'open':
                late_open_series.append(row)

    post_stacks = {r[0]: r for r in post['stacks']}
    cur_stacks = {r[0]: r for r in cur['stacks']}
    late_auto_stacks = []
    for sid, row in cur_stacks.items():
        if sid in post_stacks:
            if row != post_stacks[sid]:
                raise UndoBlocked('A photo stack changed after grouping, so this change cannot be undone.')
        else:
            if not is_auto_stack(row):
                raise UndoBlocked('A photo stack changed after grouping, so this change cannot be undone.')
            late_auto_stacks.append(row)
    scene_covers = {p for r in late_auto_stacks if (r[4] or '').startswith('scene-') for p in _stack_members(r)}
    for sid, row in post_stacks.items():
        if sid not in cur_stacks:
            if not is_auto_stack(row) or row[2] not in scene_covers:
                raise UndoBlocked('A photo stack changed after grouping, so this change cannot be undone.')

    # Clear current/post-apply rows on touched events and any pre-apply primary keys.
    _delete_by_col(db, 'photo_stacks', 'event', touched)
    _delete_by_col(db, 'photo_stacks', 'id', {r[0] for r in pre['stacks']})
    _delete_by_col(db, 'series', 'event', touched)
    _delete_by_col(db, 'series', 'id', {r[0] for r in pre['series']})
    _delete_by_col(db, 'event_series_choices', 'event', touched)
    _delete_by_col(db, 'event_series_choices', 'id', {r[0] for r in pre['choices']})
    _delete_by_col(db, 'event_cover_vote', 'event', touched)
    _delete_by_col(db, 'event_cover_vote', 'id', {r[0] for r in pre['votes']})
    _delete_by_col(db, 'cover_examples', 'event', touched | {r[0] for r in pre['examples']})
    _delete_by_col(db, 'automatic_cover', 'event', touched | {r[0] for r in pre['autoCovers']})

    # Insert exact pre-apply rows; cover_examples and automatic_cover go AFTER event_cover_vote
    # so forget_cover_choices and expire_automatic triggers never discard restored rows.
    if pre['stacks'] and _has_table(db, 'photo_stacks'):
        db.executemany(f'INSERT INTO photo_stacks({STACK_COLS}) VALUES(?,?,?,?,?,?,?,?,?)', pre['stacks'])
    if pre['series'] and _has_table(db, 'series'):
        db.executemany(f'INSERT INTO series({SERIES_COLS}) VALUES(?,?,?,?,?,?,?,?,?)', pre['series'])
    if pre['choices'] and _has_table(db, 'event_series_choices'):
        db.executemany(f'INSERT INTO event_series_choices({CHOICE_COLS}) VALUES(?,?,?,?,?,?,?,?,?)', pre['choices'])
    if pre['votes'] and _has_table(db, 'event_cover_vote'):
        db.executemany(f'INSERT INTO event_cover_vote({VOTE_COLS}) VALUES(?,?,?,?,?)', pre['votes'])
    if pre['examples'] and _has_table(db, 'cover_examples'):
        db.executemany(f'INSERT INTO cover_examples({EXAMPLE_COLS}) VALUES(?,?,?)', pre['examples'])
    if pre['autoCovers'] and _has_table(db, 'automatic_cover'):
        db.executemany(f'INSERT INTO automatic_cover({AUTO_COVER_COLS}) VALUES(?,?,?)', pre['autoCovers'])

    # Late album-made automatic stacks follow their photos back to the restored event or end.
    used_photos = {p for row in pre['stacks'] for p in _stack_members(row)}
    for row in late_auto_stacks:
        cover = row[2]
        dest = owner_before.get(cover)
        if not dest or cover in used_photos:
            continue
        others = [p for p in _stack_members(row) if p != cover and p not in used_photos and owner_before.get(p) == dest]
        if not others:
            continue
        updated = [row[0], dest, cover, others[0], row[4], json.dumps([cover, *others]), row[6], row[7], row[8]]
        db.execute(f'INSERT OR IGNORE INTO photo_stacks({STACK_COLS}) VALUES(?,?,?,?,?,?,?,?,?)', updated)
        used_photos.update((cover, *others))

    # Late album-made open series candidates follow when intact in one restored event; otherwise drop.
    for row in late_open_series:
        dests = {owner_before[p] for p in json.loads(row[2]) if p in owner_before}
        if len(dests) == 1:
            updated = [row[0], next(iter(dests)), *row[2:]]
            db.execute(f'INSERT OR IGNORE INTO series({SERIES_COLS}) VALUES(?,?,?,?,?,?,?,?,?)', updated)


def _iso_monday(date_text):
    d = dt.date.fromisoformat(date_text[:10])
    return (d - dt.timedelta(days=d.weekday())).isoformat()


def short_home_offer(db, uploads, hidden=()):
    """Fast count of short everyday home events that can join their week, without running a full regroup.

    Returns 0 once the one-time offer was dismissed or applied, when weekly home grouping is off,
    or when no home is configured.
    """
    if db.execute("SELECT 1 FROM settings WHERE key='overview.shortHomeOfferDone' AND value='true'").fetchone():
        return 0
    if __package__:
        from . import home_rules, photo_shoots
        from .family_rules import clean_homes
        from .photo_place import located
        from .trip_rules import home_on, whereabouts
    else:
        import home_rules, photo_shoots
        from family_rules import clean_homes
        from photo_place import located
        from trip_rules import home_on, whereabouts
    cfg = home_rules.settings(db, uploads)
    group = cfg.get('grouping') or {}
    raw_homes = cfg.get('homes') or []
    if not group.get('weeklyHomeGroups') or not raw_homes:
        return 0
    homes = clean_homes(raw_homes)
    away_km = group['awayKm']
    manual_ids = home_rules.manual(db)
    overlay = {i: json.loads(raw) for i, raw in db.execute('SELECT id,payload FROM edits')}
    ref_ids = referenced_events(db)
    hidden = set(hidden)
    count = 0
    for key, raw in db.execute(
            "SELECT id,payload FROM upload_events WHERE id LIKE 'uploaded-event-%' AND id NOT LIKE 'uploaded-event-week-%'"):
        if key in manual_ids:
            continue
        e = json.loads(raw)
        if photo_shoots.is_separate(e, overlay.get(key)):
            continue
        if (e.get('deleted') or e.get('kind') != 'day' or e.get('titleSource') != 'auto'
                or any(e.get(k) for k in ('notes', 'absorbed', 'manualGroup', 'hiddenPhotos', 'datePrecision'))):
            continue
        photos = e.get('photos') or ()
        if not photos or any(not p['id'].startswith('upload-') or p.get('onTrip')
                             or p.get('groupChoice') is True or p['id'] in hidden for p in photos):
            continue
        has_home = False
        has_away = False
        has_located = False
        for p in photos:
            if located(p):
                has_located = True
                w = whereabouts(p, homes, away_km)
                if w == 'away':
                    has_away = True
                    break
                if w == 'home':
                    has_home = True
        if has_away:
            continue
        if key in ref_ids:
            if not has_home:
                continue
            start, end = e.get('start', ''), e.get('end', '')
            if start and end and _iso_monday(start) != _iso_monday(end):
                week_map = {p['id']: _iso_monday(p['date']) for p in photos if p.get('date')}
                if would_cut(db, key, week_map):
                    continue
            count += 1
        elif has_home or (not has_located and any(home_on(p['date'], homes) for p in photos if p.get('date'))):
            count += 1
    return count


def dismiss_short_home_offer(db, admin, stamp):
    """Record that the administrator dismissed the one-time Overview offer. Moves nothing."""
    db.execute('BEGIN IMMEDIATE')
    db.execute("INSERT OR REPLACE INTO settings VALUES('overview.shortHomeOfferDone','true',?)", (stamp,))
    db.execute("INSERT INTO admin_log(at,action,photo,event,kind,admin) VALUES(?,'homes-dismiss-short','','','',?)",
               (stamp, getattr(admin.actor, 'name', '') or ''))
    return {'ok': True}
