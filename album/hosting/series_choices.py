"""An explicit choice records one decision and a reversible partition of its frames."""
import hashlib
import json

try:
    from . import training_journal as journal
except ImportError:
    import training_journal as journal

COLUMNS = 'id,event,cover,alternate,batch,members,score,at,picked'


def frames(row):
    return json.loads(row[5]) if row[5] else [row[2], row[3]]


def linked(db, event, group, active=None):
    keys = set(group)
    return [list(row) for row in db.execute('SELECT '+COLUMNS+' FROM photo_stacks WHERE event=? ORDER BY id',
                                            (event,)) if (active is None or row[0] in active) and not keys.isdisjoint(frames(row))]


def replace(db, old, new):
    db.executemany('DELETE FROM photo_stacks WHERE id=?', ((row[0],) for row in old))
    db.executemany('INSERT INTO photo_stacks('+COLUMNS+') VALUES(?,?,?,?,?,?,?,?,?)', new)


def collapse(db, event, group, keep, actor, choice, stamp, active=None):
    """Assign each alternate to the nearest selected frame in capture order."""
    before = linked(db, event, group, active)
    covered = {p: [p] for p in keep}
    extra = {}
    for row in before:
        # A compared cover brings its existing alternates along. Never sever an
        # unseen sibling from an unrelated stack at a stale tab's request.
        remaining = [p for p in frames(row) if p not in group]
        if remaining and row[2] not in group:
            raise FileExistsError
        extra.setdefault(row[2], []).extend(remaining)
    for i, photo in enumerate(group):
        cover = min(keep, key=lambda p: abs(group.index(p)-i))
        if cover != photo:
            covered[cover].append(photo)
        covered[cover].extend(extra.get(photo, ()))
    key = 'choice-'+str(choice)
    after = []
    for cover, members in covered.items():
        if len(members) < 2:
            continue
        ident = hashlib.sha256((key+'|'+cover).encode()).hexdigest()[:24]
        after.append([ident, event, cover, members[1], key, json.dumps(members), 0., stamp, cover])
    replace(db, before, after)
    journal.record(db, 'series', 'choice', key, 'collapse', before, sorted(after), admin=actor)


def undo_rows(db, event, photos, choice, active):
    key = 'choice-'+str(choice)
    row = db.execute("""SELECT before,after FROM training_action WHERE module='series'
        AND object_type='choice' AND object_id=? AND action='collapse'""", (key,)).fetchone()
    if not row:
        raise FileExistsError
    old, new = map(json.loads, row)
    keys = set(photos).union(*(frames(stack) for stack in old+new))
    if linked(db, event, keys, active) != new:
        raise FileExistsError
    return key, new, old


def can_undo(db, event, saved, choice, active):
    try:
        undo_rows(db, event, json.loads(saved), choice, active)
    except FileExistsError:
        return False
    return True


def undo(db, event, photos, choice, actor, active):
    key, new, old = undo_rows(db, event, photos, choice, active)
    replace(db, new, old)
    journal.record(db, 'series', 'choice', key, 'undo', new, old, admin=actor)
