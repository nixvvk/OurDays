"""Versioned rules and conditional inverses. Call inside the same write as the real object."""
from contextlib import contextmanager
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
    db.execute('CREATE TABLE training_applying(module TEXT PRIMARY KEY) WITHOUT ROWID')
    observe(db)
    db.execute('CREATE UNIQUE INDEX training_signal ON training_answer(module,admin,retry) WHERE signal IS NOT NULL')
    db.execute("""CREATE TRIGGER training_exhausted AFTER UPDATE OF state ON processing_job
        WHEN NEW.kind='run' AND NEW.state='failed' BEGIN
          UPDATE training_run SET state='stale',finished=CAST(strftime('%s','now') AS REAL)
          WHERE module=NEW.module AND 'run:'||id=NEW.retry AND state='running';
        END""")


@contextmanager
def applying(db, module):
    """Mark this transaction's writes only. Other writers cannot enter until it commits."""
    if not db.in_transaction:
        raise RuntimeError('A journal write requires a transaction')
    owned = db.execute('INSERT OR IGNORE INTO training_applying VALUES(?)', (module,)).rowcount
    try:
        yield
    finally:
        if owned:
            db.execute('DELETE FROM training_applying WHERE module=?', (module,))


def observe(db):
    """Keep a version marker even for deletes and same-value replacements.
    Raw object writes carry no inverse or private value in the journal.
    """
    sources = (
        ('photo_hold', 'documents', 'hold', 'photo', 'source'),
        ('photo_hold', 'nudity', 'hold', 'photo', 'source'),
        ('photo_hold', 'series', 'hold', 'photo', 'source'),
        ('photo_stacks', 'series', 'stack', 'id', None),
        ('event_series_choices', 'series', 'event', 'event', 'admin'),
        ('event_cover_vote', 'covers', 'event', 'event', 'actor'),
        ('person_choice', 'faces', 'face', 'face', 'actor'),
        ('person_exclusion', 'faces', 'face', 'face', None),
    )
    tables = {name for name, in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    for table, module, kind, key, author in sources:
        if table not in tables:
            continue
        for op in ('INSERT', 'UPDATE', 'DELETE'):
            row = 'OLD' if op == 'DELETE' else 'NEW'
            ident = f'CAST({row}.{key} AS TEXT)'
            actor = f"'{table}:'||{row}.{author}" if author else f"'{table}'"
            when = f"WHEN NOT EXISTS(SELECT 1 FROM training_applying WHERE module='{module}')"
            if table == 'photo_hold':
                when += f" AND {row}.reason IN ('manual','{module}')"
            db.execute(f"""CREATE TRIGGER mark_{table}_{module}_{op} AFTER {op} ON {table} {when} BEGIN
                INSERT INTO training_action(module,object_type,object_id,action,version_before,version_after,actor)
                SELECT '{module}','{kind}',{ident},'edit',v,v+1,{actor} FROM
                    (SELECT coalesce(max(version_after),0) AS v FROM training_action
                     WHERE module='{module}' AND object_type='{kind}' AND object_id={ident});
                DELETE FROM training_action WHERE module='{module}' AND object_type='{kind}'
                    AND object_id={ident} AND action='edit' AND run IS NULL AND undo_of IS NULL
                    AND id<last_insert_rowid();
            END""")


def finish_job(db, module, retry, version):
    if not retry.startswith('run:'):
        return
    row = db.execute("""SELECT id,state FROM training_run WHERE id=? AND module=? AND version=?""",
                     (int(retry[4:]), module, int(version))).fetchone()
    if not row or row[1] not in ('running', 'done'):
        raise FileExistsError
    # Some handlers finalize their own richer report inside this transaction.
    if row[1] == 'running':
        complete(db, row[0])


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
        (module, kind, str(key))).fetchone() or (None, 0, '')


def record(db, module, kind, key, action, before, after, *, expected=None, run=None, admin='', undo_of=None):
    """Call for every manual edit too, even a return to the same value."""
    if run is not None and not db.execute("""SELECT 1 FROM training_run WHERE id=?
            AND module=? AND state='running'""", (run, module)).fetchone():
        raise FileExistsError
    version = latest(db, module, kind, key)[1]
    if expected is not None or run is not None:
        if type(expected) is not int or expected != version:
            raise FileExistsError
    actor = 'run:'+str(run) if run is not None else 'admin:'+admin
    db.execute("""INSERT INTO training_action(run,module,object_type,object_id,action,before,after,
        version_before,version_after,actor,undo_of) VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
        (run, module, kind, str(key), action, json.dumps(before), json.dumps(after), version, version+1, actor, undo_of))


def undo(admin, db, module, run, actor, *, view=None):
    """Require both ownership and an atomic check of the actual value at the module."""
    restore = view.restore if view else getattr(admin, 'training_restore', {}).get(module)
    if not db.execute("""UPDATE training_run SET state='undone' WHERE id=? AND module=?
            AND state IN ('done','stale')""", (run, module)).rowcount:
        raise FileExistsError
    skipped, restored = [], 0
    for ident, kind, key, before, after, version in db.execute("""SELECT id,object_type,object_id,before,after,
            version_after FROM training_action WHERE run=? ORDER BY id DESC""", (run,)):
        if module == 'series' and kind == 'checkpoint':
            continue
        if not restore:
            raise FileExistsError
        original, applied = json.loads(before), json.loads(after)
        last = latest(db, module, kind, key)
        if last != (ident, version, 'run:'+str(run)):
            later = db.execute('SELECT undo_of FROM training_action WHERE id=?', (last[0],)).fetchone()
            reason = 'laterUndo' if later and later[0] is not None else 'laterEdit'
        elif not restore(db, kind, key, applied, original):
            reason = 'changed'
        else:
            reason = None
        if reason:
            skipped.append(dict(type=kind, id=key, reason=reason))
            continue
        record(db, module, kind, key, 'undo', applied, original, admin=actor, undo_of=ident)
        restored += 1
    db.execute("""UPDATE training_run SET report=json_set(report,'$.undone',json('true'),
                  '$.restored',?,'$.skipped',?,'$.laterUndo',?) WHERE id=?""",
               (restored, len(skipped), sum(s['reason'] == 'laterUndo' for s in skipped), run))
    if module == 'series':
        row = db.execute("SELECT before FROM training_action WHERE run=? AND object_type='checkpoint'",(run,)).fetchone()
        prior = json.loads(row[0]) if row and not skipped else {}
        for table in ('scene_restore', 'scene_review'):
            removed = db.execute("DELETE FROM "+table+" WHERE batch=(SELECT json_extract(report,'$.batch') FROM training_run WHERE id=?)",
                                 (run,)).rowcount
            saved = prior.get(table)
            if removed and saved and not db.execute("""SELECT 1 FROM training_run WHERE module='series'
                    AND state='undone' AND json_extract(report,'$.batch')=?""", (saved[0],)).fetchone():
                db.execute("INSERT INTO "+table+" VALUES(?,?,?,?)", saved)
    return dict(restored=restored, skipped=skipped)


def recalculate(admin, db, module, restore=None, *, view=None):
    version, previous = rule(db, module)
    if restore is not None:
        if type(restore) is not int or not 1 <= restore < version:
            raise ValueError('Invalid request')
        row = db.execute('SELECT rule,answers FROM training_rule WHERE module=? AND version=?', (module, restore)).fetchone()
        if not row:
            raise ValueError('Invalid request')
        encoded, count = row
        if module == 'nudity':
            try:
                from .privacy_rounds import Privacy
            except ImportError:
                from privacy_rounds import Privacy
            protected = Privacy.protected(db, encoded)
            if protected is None:
                raise ValueError('Invalid request')
            encoded = json.dumps(protected, allow_nan=False)
    else:
        count = db.execute("""SELECT count(*) FROM training_answer WHERE module=?
            AND undone IS NULL AND answer!='unsure' AND sample_role!='audit'""", (module,)).fetchone()[0]
        if not count:
            return None
        learn = view.learn if view else getattr(admin, 'training_learners', {}).get(module)
        if not learn:
            return None
        encoded = json.dumps(learn(db, json.loads(previous)), allow_nan=False)
    db.execute('INSERT INTO training_rule VALUES(?,?,?,?,?,?)',
               (module, version+1, encoded, time.time(), 'restore' if restore else 'answers', count))
    db.execute("UPDATE training_audit SET state='paused' WHERE module=? AND state IN ('passed','running')", (module,))
    db.execute('UPDATE training_module SET version=version+1 WHERE module=?', (module,))
    targets = view.targets if view else getattr(admin, 'training_targets', {}).get(module)
    return start(db, module, list(targets(db)) if targets else [])


def signal(admin, db, module, key, answer, actor, retry, *, view=None):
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
        recalculate(admin, db, module, view=view)
