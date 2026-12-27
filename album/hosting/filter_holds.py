"""Automatic filter actions and the administrator-only list of their active holds."""
import hashlib
import json
import re
import time

try:
    from . import filter_audit, training_journal as journal
except ImportError:
    import filter_audit, training_journal as journal


def active(db):
    return {(module, photo): (int(source.split(':')[1]), kind)
            for module, photo, source in db.execute("""SELECT reason,photo,source FROM photo_hold
                WHERE released IS NULL AND reason IN ('documents','nudity') ORDER BY rowid DESC""")
            if re.fullmatch('filter-'+module+r':[1-9][0-9]*:(document|screenshot|sensitive)', source)
            for kind in (source.split(':')[2],)}


def revision(items):
    return int.from_bytes(hashlib.sha256(repr(items).encode()).digest()[:6], 'big')


def listed(admin, items):
    index = admin.review_index() if items else {}
    return {(m, p): index[p] for m, p in items if p in index and not index[p][0].get('deleted')}


def page(admin, db, params):
    def value(key, default):
        values = params.get(key, [default])
        if len(values) != 1:
            raise ValueError('Invalid request')
        return values[0]
    module = value('module', 'all')
    offset, limit = value('offset', '0'), value('limit', '48')
    if (module not in ('all', *filter_audit.FILTERS) or not re.fullmatch('[0-9]{1,9}', offset)
            or not re.fullmatch('[0-9]{1,2}', limit) or not 1 <= int(limit) <= 96):
        raise ValueError('Invalid request')
    offset, limit = int(offset), int(limit)
    items = active(db)
    index = listed(admin, items)
    keys = [(m, p) for m, p in index if module in ('all', m)]
    rows = []
    for m, p in keys[offset:offset+limit]:
        event, photo, _ = index[m, p]
        run, kind = items[m, p]
        rows.append(dict(module=m, photo=p, source='filter-'+m, kind=kind, run=run, private=True,
                         date=photo.get('date', ''), eventTitle=event.get('title', '')))
    return dict(revision=revision(items), total=len(keys), offset=offset, limit=limit, items=rows)


def pause(db, module):
    db.execute("""UPDATE training_audit SET state='paused',enabled=0 WHERE module=? AND state='passed'""",
               (module,))


def mark_return(db, module, photos, actor):
    pause(db, module)
    db.executemany("UPDATE review_items SET state='kept',admin=? WHERE source=? AND photo=? AND state='hidden'",
                   ((actor, 'filter-'+module, p) for p in photos))


def release(admin, db, module, photos, actor, view, undo=False):
    items = active(db)
    if any((module, p) not in items for p in photos):
        raise FileExistsError
    events = view.events
    # An undo can restore several photos from one event in a single transaction.
    for event in events:
        row = db.execute("SELECT payload FROM edits WHERE id=?", (event['id'],)).fetchone()
        if row:
            event['hiddenPhotos'] = json.loads(row[0]).get('hiddenPhotos', event.get('hiddenPhotos', []))
    _, back, still = admin.decide_holds(db, events, module, set(), set(photos), actor)
    view.scope.difference_update(set(photos) - back)
    if not undo:
        mark_return(db, module, photos, actor)
        click = time.time_ns()  # Photos returned together are one decision (privacy_limits.py).
        for p in photos:
            journal.record(db, module, 'hold', p, 'return', True, p not in back, admin=actor)
            journal.signal(admin, db, module, p, 'ordinary' if module == 'documents' else 'keep',
                           actor, f'return:{items[module, p][0]}.{click}:{p}', view=view)
    return dict(returned=len(photos), stillHidden=still, revision=revision(active(db)))


def restore(worker, db, kind, key, current, previous):
    if kind != 'hold' or not current or (worker.module, key) not in active(db):
        return False
    # Undo is not a Keep vote. Preserve the row identity, including its original score.
    source = 'filter-'+worker.module
    if not db.execute("SELECT 1 FROM review_items WHERE photo=? AND source=? AND state='hidden'",
                      (key, source)).fetchone():
        return False
    release(worker.admin, db, worker.module, [key], worker.admin.actor.name, worker, True)
    pause(db, worker.module)
    if previous:
        db.execute("""UPDATE review_items SET score=?,source=?,state=?,created_at=?,decided_at=?,admin=?
                      WHERE photo=? AND source=? AND state='hidden'""", (*previous,key,source))
    else:
        db.execute("DELETE FROM review_items WHERE photo=? AND source=? AND state='hidden'", (key,source))
    return True


def allowed(db, module, version, reader):
    key = filter_audit.policy(db, module, reader)
    return key and db.execute("""SELECT 1 FROM training_audit JOIN training_module USING(module,version)
        WHERE module=? AND version=? AND reader=? AND state='passed' AND enabled=1 AND policy=?
        AND checked>=? AND errors=0 AND bound<=.05""", (module, version, reader, key, filter_audit.MINIMUM)).fetchone()


def hide(worker, db, run, photo, event, kind, expected):
    module, source = worker.module, 'filter-'+worker.module
    last, version, _ = journal.latest(db, module, 'hold', photo)
    if version != expected:
        return
    # Retrying refreshes the version stamp. An intervening return must still
    # win even if it left the same visible value as before the scoring pass.
    if last and db.execute("SELECT 1 FROM training_action WHERE id=? AND run IS NULL", (last,)).fetchone():
        return
    if db.execute("SELECT 1 FROM photo_hold WHERE reason=? AND photo=?", (module, photo)).fetchone():
        return
    if db.execute("SELECT 1 FROM review_items WHERE kind=? AND photo=? AND state!='open'",
                  (worker.review_kind, photo)).fetchone():
        return
    if db.execute("""SELECT 1 FROM training_answer a LEFT JOIN training_question q ON a.question=q.id
           WHERE a.module=? AND a.undone IS NULL
           AND coalesce(a.signal,json_extract(q.subject,'$.photos[0]'))=?""", (module, photo)).fetchone():
        return
    row = db.execute("SELECT payload FROM edits WHERE id=?", (event['id'],)).fetchone()
    if row:
        edit = json.loads(row[0])
        if edit.get('deleted'):
            return
        event = dict(event, hiddenPhotos=edit.get('hiddenPhotos', event.get('hiddenPhotos', [])))
    with journal.applying(db, module):
        worker.admin.decide_holds(db, [event], module, {photo}, set(), f'{source}:{run}:{kind}')
    prior = db.execute("""SELECT score,source,state,created_at,decided_at,admin FROM review_items
                          WHERE kind=? AND photo=?""", (worker.review_kind, photo)).fetchone()
    journal.record(db, module, 'hold', photo, 'hide', prior, True, run=run, expected=expected)
    db.execute("""INSERT INTO review_items(kind,photo,score,source,state,created_at)
        VALUES(?,?,0,?,'hidden',?) ON CONFLICT(kind,photo) DO UPDATE SET
        source=excluded.source,state='hidden',score=0""", (worker.review_kind, photo, source, str(time.time())))


def prepare(worker, part):
    # A pass applies only to the frozen candidates. New arrivals have their own admission gate.
    if part.kind != 'run':
        return None
    module = worker.module
    from contextlib import closing
    with closing(worker.store.connect()) as db:
        version, raw = journal.rule(db, module)
        if part.version != str(version):
            return None
        pool = filter_audit.approved(db, module, worker.admin)
        if not pool:
            return None
        stamps = {p: journal.latest(db, module, 'hold', p)[1] for p in part.photos}
    rule = worker.read_rule(raw)
    if rule is None or (not rule and raw != '{}'):
        return None
    saved = worker.cached([p for p in part.photos if p in pool], worker.index)
    actions = []
    for photo, values in saved.items():
        item = worker.index.get(photo)
        kind = worker.auto_kind(values, rule)
        if item and kind and pool.get(photo) == kind and not item[0].get('deleted'):
            actions.append((photo, item[0], kind, stamps[photo]))
    if not actions:
        return None

    def apply(db):
        signature = filter_audit.reader(worker.admin, module)
        if not signature or signature != worker.model or not allowed(db, module, version, signature):
            return
        rid = int(part.retry.removeprefix('run:'))
        for action in actions:
            hide(worker, db, rid, *action)
    return apply
