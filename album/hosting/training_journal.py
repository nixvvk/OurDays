"""Versioned rules and conditional inverses. Call inside the same write as the real object."""
import json
import time
try:
    from . import processing
except ImportError:
    import processing


def migrate(db):
    # Old receipts have no timestamp. Give upgrades a full retry window.
    db.execute('ALTER TABLE training_receipt ADD COLUMN created INTEGER NOT NULL DEFAULT 0')
    db.execute('UPDATE training_receipt SET created=?', (int(time.time()),))
    db.execute('CREATE INDEX receipt_expiry ON training_receipt(created)')
    db.execute("""CREATE TABLE training_action(id INTEGER PRIMARY KEY,run,module,object_type,object_id,
        action,before,after,version_before,version_after,actor,undo_of UNIQUE,
        UNIQUE(module,object_type,object_id,version_after))""")
    db.execute('CREATE UNIQUE INDEX training_by_run ON training_action(run,object_type,object_id)')
    db.execute('CREATE UNIQUE INDEX training_signal ON training_answer(module,admin,retry) WHERE signal IS NOT NULL')
    db.execute("""CREATE TRIGGER training_exhausted AFTER UPDATE OF state ON processing_job
        WHEN NEW.kind='run' AND NEW.state='failed' BEGIN
          UPDATE training_run SET state='stale',finished=CAST(strftime('%s','now') AS REAL)
          WHERE module=NEW.module AND 'run:'||id=NEW.retry AND state='running';
        END""")


def rule(db, module):
    return db.execute("""SELECT r.version,r.rule FROM training_module m JOIN training_rule r
        ON m.module=r.module AND m.version=r.version WHERE m.module=?""", (module,)).fetchone()


def start(db, module, photos):
    version, _ = rule(db, module)
    previous = db.execute("SELECT id FROM training_run WHERE module=? AND state='running'", (module,)).fetchall()
    for prior, in previous:
        db.execute("UPDATE training_run SET state='stale',finished=? WHERE id=?", (time.time(), prior))
        db.execute("""UPDATE processing_job SET state='stale',token=NULL,expiry=NULL
            WHERE retry=? AND state IN ('queued','working')""", ('run:'+str(prior),))
    rid = db.execute("""INSERT INTO training_run(module,version,started,state,report)
        VALUES(?,?,?,'running','{}')""", (module, version, time.time())).lastrowid
    if photos:
        processing.enqueue(db, 'run', module, 'run:'+str(rid), str(version), photos)
    else:
        complete(db, rid)
    return rid


def complete(db, run):
    counts = dict(db.execute('SELECT action,count(*) FROM training_action WHERE run=? GROUP BY action', (run,)))
    if not db.execute("""UPDATE training_run SET state='done',finished=?,report=?
        WHERE id=? AND state='running'""", (time.time(), json.dumps(counts), run)).rowcount:
        raise FileExistsError


def latest(db, module, kind, key):
    return db.execute("""SELECT id,version_after,actor FROM training_action
        WHERE module=? AND object_type=? AND object_id=? ORDER BY version_after DESC LIMIT 1""",
        (module, kind, key)).fetchone() or (None, 0, '')


def record(db, module, kind, key, action, before, after, *, run=None, admin='', undo_of=None):
    """Call for every manual edit too, even a return to the same value."""
    if run is not None and not db.execute("""SELECT 1 FROM training_run WHERE id=?
            AND module=? AND state='running'""", (run, module)).fetchone():
        raise FileExistsError
    version = latest(db, module, kind, key)[1]
    actor = 'run:'+str(run) if run is not None else 'admin:'+admin
    db.execute("""INSERT INTO training_action(run,module,object_type,object_id,action,before,after,
        version_before,version_after,actor,undo_of) VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
        (run, module, kind, key, action, json.dumps(before), json.dumps(after), version, version+1, actor, undo_of))


def undo(admin, db, module, run, actor):
    """Require both ownership and an atomic check of the actual value at the module."""
    restore = getattr(admin, 'training_restore', {}).get(module)
    if not db.execute("""UPDATE training_run SET state='undone' WHERE id=? AND module=?
            AND state IN ('done','stale')""", (run, module)).rowcount:
        raise FileExistsError
    skipped, restored = [], 0
    for ident, kind, key, before, after, version in db.execute("""SELECT id,object_type,object_id,before,after,
            version_after FROM training_action WHERE run=? ORDER BY id DESC""", (run,)):
        if not restore:
            raise FileExistsError
        original, applied = json.loads(before), json.loads(after)
        if (latest(db, module, kind, key) != (ident, version, 'run:'+str(run)) or
                not restore(db, kind, key, applied, original)):
            skipped.append(dict(type=kind, id=key))
            continue
        record(db, module, kind, key, 'undo', applied, original, admin=actor, undo_of=ident)
        restored += 1
    return dict(restored=restored, skipped=skipped)


def recalculate(admin, db, module, restore=None):
    version, previous = rule(db, module)
    if restore is not None:
        if type(restore) is not int or not 1 <= restore < version:
            raise ValueError('Invalid request')
        row = db.execute('SELECT rule,answers FROM training_rule WHERE module=? AND version=?', (module, restore)).fetchone()
        if not row:
            raise ValueError('Invalid request')
        encoded, count = row
    else:
        count = db.execute("""SELECT count(*) FROM training_answer WHERE module=?
            AND undone IS NULL AND answer!='unsure'""", (module,)).fetchone()[0]
        if not count:
            return None
        learn = getattr(admin, 'training_learners', {}).get(module)
        if not learn:
            return None
        encoded = json.dumps(learn(db, json.loads(previous)), allow_nan=False)
    db.execute('INSERT INTO training_rule VALUES(?,?,?,?,?,?)',
               (module, version+1, encoded, time.time(), 'restore' if restore else 'answers', count))
    db.execute('UPDATE training_module SET version=version+1 WHERE module=?', (module,))
    targets = getattr(admin, 'training_targets', {}).get(module)
    return start(db, module, list(targets(db)) if targets else [])


def signal(admin, db, module, key, answer, actor, retry):
    """An explicit manual decision. These samples do not participate in the audit."""
    version, _ = rule(db, module)
    changed = db.execute("""INSERT OR IGNORE INTO training_answer(module,signal,answer,admin,at,
        shown_version,sample_role,rule_version,retry) VALUES(?,?,?,?,?,?,'manual',?,?)""",
        (module, key, answer, actor, time.time(), version, version, retry))
    if not changed.rowcount:
        return
    db.execute('UPDATE training_module SET revision=revision+1 WHERE module=?', (module,))
    count = db.execute("""SELECT count(*) FROM training_answer WHERE module=? AND signal IS NOT NULL
        AND rule_version=? AND undone IS NULL""", (module, version)).fetchone()[0]
    if count >= 10 and not db.execute("SELECT 1 FROM training_round WHERE module=? AND closed IS NULL", (module,)).fetchone():
        recalculate(admin, db, module)
