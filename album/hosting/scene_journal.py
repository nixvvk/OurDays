"""One reversible journal entry per connected set of old and new stacks."""
import hashlib
import json
import time

try:
    from . import series_choices as choices, training_journal as journal
except ImportError:
    import series_choices as choices, training_journal as journal


def partitions(before, after):
    parents = {}

    def root(key):
        while parents[key] != key:
            parents[key] = parents[parents[key]]
            key = parents[key]
        return key

    for row in [*before, *after]:
        first, *others = choices.frames(row)
        parents.setdefault(first, first)
        for key in others:
            parents.setdefault(key, key)
            parents[root(key)] = root(first)
    groups = {}
    for key in sorted(parents):
        groups.setdefault(root(key), ([], [], []))[0].append(key)
    for position, rows in enumerate((before, after), 1):
        for row in sorted(rows):
            groups[root(row[2])][position].append(list(row))
    yield from groups.values()


def record(db, batch, before, after, report, run=None, *, expected):
    if run is None:
        version = journal.rule(db, 'series')[0]
        run = db.execute("""INSERT INTO training_run(module,version,started,state,report)
                  VALUES('series',?,?,'running','{}')""", (version, time.time())).lastrowid
    log = db.execute('SELECT coalesce(max(id),0) FROM admin_log').fetchone()[0]
    choice = db.execute('SELECT coalesce(max(id),0) FROM event_series_choices').fetchone()[0]
    holds = db.execute('SELECT coalesce(max(rowid),0) FROM photo_hold').fetchone()[0]
    for photos, old, new in partitions(before, after):
        key = hashlib.sha256(json.dumps(photos).encode()).hexdigest()[:32]
        value = dict(rows=new, log=log, choice=choice, holds=holds, photos=photos)
        journal.record(db, 'series', 'partition', key, 'partition', old, value, run=run, expected=expected.get(key, 0))
    # Keep replaced admin rows in the private journal, never in the response.
    prior = {table:db.execute('SELECT * FROM '+table).fetchone()
             for table in ('scene_review','scene_restore')}
    if any(prior.values()):
        journal.record(db, 'series', 'checkpoint', batch, 'snapshot', prior, None, run=run, expected=0)
    journal.complete(db, run)
    db.execute('UPDATE training_run SET report=? WHERE id=?', (json.dumps(dict(report, batch=batch)), run))
    db.execute("UPDATE training_module SET revision=revision+1 WHERE module='series'")


def restore(db, kind, key, current, previous):
    if kind != 'partition':
        return False
    rows = current['rows']
    photos = current['photos']
    event = (rows or previous)[0][1]
    if choices.linked(db, event, photos) != rows:
        return False
    ids = json.dumps(photos)
    if db.execute("""SELECT 1 FROM admin_log WHERE id>? AND action='stack-cover'
                     AND photo IN (SELECT value FROM json_each(?))""", (current['log'], ids)).fetchone():
        return False
    if db.execute("""SELECT 1 FROM event_series_choices c,json_each(c.photos) p WHERE c.id>?
                     AND p.value IN (SELECT value FROM json_each(?))""", (current['choice'], ids)).fetchone():
        return False
    if db.execute("""SELECT 1 FROM photo_hold WHERE (released IS NULL OR rowid>?)
                     AND photo IN (SELECT value FROM json_each(?))""", (current['holds'], ids)).fetchone():
        return False
    if db.execute('SELECT 1 FROM admin_purged WHERE photo IN (SELECT value FROM json_each(?))', (ids,)).fetchone():
        return False
    choices.replace(db, rows, previous)
    return True


def undo(admin, db, batch):
    row = db.execute("""SELECT id FROM training_run WHERE module='series'
                        AND json_extract(report,'$.batch')=?""", (batch,)).fetchone()
    if not row:
        return None  # The most recent pre-upgrade pass still has its original receipt.
    actor = getattr(admin.actor, 'name', '')
    result = journal.undo(admin, db, 'series', row[0], actor)
    skipped = {item['id'] for item in result['skipped']}
    counts = [(n, m) for key, n, m in db.execute("""SELECT object_id,json_array_length(after,'$.rows'),
            json_array_length(before) FROM training_action WHERE run=? AND object_type='partition'""", row) if key not in skipped]
    db.execute("UPDATE training_module SET revision=revision+1 WHERE module='series'")
    return dict(ok=True, removed=sum(n for n, _ in counts), restored=sum(m for _, m in counts),
                skipped=result['skipped'])
