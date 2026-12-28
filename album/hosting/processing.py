"""One album queue. Inference runs between transactions. Only finish may commit results."""
from contextlib import closing, contextmanager, nullcontext
from dataclasses import dataclass, replace
import sqlite3
import threading
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import subprocess
import time

STAGES = ('documents', 'nudity', 'faces', 'series', 'covers')
LEASE = 120
MAX_SECONDS = 600
LIMIT = 32
REVISION_WAIT = 60

FAILURE_CODES = frozenset({
    'timeout', 'database_locked', 'database_error', 'missing_file',
    'permission_denied', 'storage_io', 'worker_unavailable', 'memory_limit',
    'invalid_data', 'unexpected_error', 'input_conflict', 'worker_failed',
    'lease_expired', 'unknown',
})
SAFE_ERROR_TYPES = frozenset({
    'ArithmeticError', 'CalledProcessError', 'DatabaseError', 'EOFError',
    'FileExistsError', 'FileNotFoundError', 'FloatingPointError', 'IndexError',
    'IntegrityError', 'InterruptedError', 'IsADirectoryError', 'JSONDecodeError',
    'KeyError', 'LookupError', 'MemoryError', 'NotADirectoryError',
    'OperationalError', 'OSError', 'OverflowError', 'PermissionError',
    'ProcessLookupError', 'ProgrammingError', 'RuntimeError', 'SubprocessError',
    'TimeoutError', 'TimeoutExpired', 'TypeError', 'UnicodeDecodeError',
    'UnicodeError', 'ValueError', 'ZeroDivisionError',
})
FAILURE_ERROR_TYPES = SAFE_ERROR_TYPES | {'ConcurrentEdit', 'Exception', 'Unknown'}


def _has_error_table(db):
    return bool(db.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='processing_error'").fetchone())


def _ensure_error_table(db):
    if not _has_error_table(db):
        db.execute("""CREATE TABLE IF NOT EXISTS processing_error(
            job INTEGER PRIMARY KEY, code TEXT NOT NULL, error_type TEXT NOT NULL, at INTEGER NOT NULL)""")


def _record_error(db, job, code, error_type, at):
    _ensure_error_table(db)
    safe_code = code if code in FAILURE_CODES and code != 'unknown' else 'unexpected_error'
    safe_type = error_type if error_type in FAILURE_ERROR_TYPES and error_type != 'Unknown' else 'Exception'
    db.execute('INSERT OR REPLACE INTO processing_error(job,code,error_type,at) VALUES(?,?,?,?)',
               (int(job), safe_code, safe_type, max(0, int(at))))


def _clear_error(db, job):
    if _has_error_table(db):
        db.execute('DELETE FROM processing_error WHERE job=?', (int(job),))


def classify_exception(exc):
    """Map an exception to fixed, zero-PII (code, error_type) identifiers."""
    name = type(exc).__name__
    error_type = name if name in SAFE_ERROR_TYPES else 'Exception'
    if isinstance(exc, (TimeoutError, subprocess.TimeoutExpired)):
        return 'timeout', error_type
    if isinstance(exc, sqlite3.OperationalError):
        text = str(exc).lower()
        return ('database_locked' if 'locked' in text or 'busy' in text else 'database_error'), error_type
    if isinstance(exc, sqlite3.Error):
        return 'database_error', error_type
    if isinstance(exc, FileNotFoundError):
        return 'missing_file', error_type
    if isinstance(exc, PermissionError):
        return 'permission_denied', error_type
    if isinstance(exc, OSError):
        return 'storage_io', error_type
    if isinstance(exc, (RuntimeError, subprocess.SubprocessError)):
        return 'worker_unavailable', error_type
    if isinstance(exc, MemoryError):
        return 'memory_limit', error_type
    if isinstance(exc, (ValueError, KeyError, IndexError, TypeError, ArithmeticError)):
        return 'invalid_data', error_type
    return 'unexpected_error', error_type


class FaceRevisionChanged(FileExistsError):
    """The album changed during a face read or before its generation could be installed."""


def migrate(db):
    db.execute("CREATE TABLE processing_epoch(id INTEGER PRIMARY KEY CHECK(id=1), value TEXT NOT NULL)")
    db.execute("INSERT INTO processing_epoch VALUES(1,?)", (secrets.token_hex(16),))
    db.execute("""CREATE TABLE processing_job(
        id INTEGER PRIMARY KEY, kind TEXT NOT NULL, module TEXT NOT NULL, retry TEXT UNIQUE NOT NULL,
        version TEXT NOT NULL, digest TEXT NOT NULL, state TEXT NOT NULL DEFAULT 'queued',
        cursor INTEGER NOT NULL DEFAULT 0, total INTEGER NOT NULL, attempts INTEGER NOT NULL DEFAULT 0,
        token TEXT, expiry REAL, predecessor INTEGER)""")
    db.execute("CREATE INDEX processing_state ON processing_job(state,id)")
    db.execute("""CREATE TABLE processing_item(job INTEGER, position INTEGER, photo TEXT NOT NULL,
                  PRIMARY KEY(job,position)) WITHOUT ROWID""")
    db.execute("CREATE INDEX processing_photo ON processing_item(photo,job)")
    db.execute("CREATE TABLE processing_input(photo TEXT PRIMARY KEY, rev INTEGER NOT NULL)")
    db.execute("""CREATE TABLE IF NOT EXISTS processing_error(
        job INTEGER PRIMARY KEY, code TEXT NOT NULL, error_type TEXT NOT NULL, at INTEGER NOT NULL)""")
    observe(db)


def observe(db):
    """Upload tables can be created either before or after the editing store."""
    tables = {t for t, in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    if 'processing_job' in tables and 'processing_error' not in tables:
        db.execute("""CREATE TABLE IF NOT EXISTS processing_error(
            job INTEGER PRIMARY KEY, code TEXT NOT NULL, error_type TEXT NOT NULL, at INTEGER NOT NULL)""")
    if 'processing_input' not in tables:
        return
    sources = {
        'photo_hold': 'SELECT @.photo AS p',
        'photo_dates': 'SELECT @.photo AS p',
        'person_choice': 'SELECT @.photo AS p',
        'person_exclusion': 'SELECT @.photo AS p',
        'import_operations': "SELECT json_extract(value,'$[0]') AS p FROM json_each(@.names)",
        'upload_events': "SELECT json_extract(value,'$.id') AS p FROM json_each(@.payload,'$.photos')",
        'upload_folders': "SELECT json_extract(value,'$.id') AS p FROM json_each(@.payload,'$.photos')",
    }
    for table, query in sources.items():
        if table not in tables:
            continue
        for action in ('INSERT','UPDATE','DELETE'):
            rows = [query.replace('@', alias) for alias in ('OLD','NEW')
                    if (alias,action) not in (('OLD','INSERT'),('NEW','DELETE'))]
            if action == 'INSERT' and table.startswith('upload_'):
                # REPLACE does not fire DELETE triggers on the default SQLite settings.
                rows.append(query.replace('@.payload',f'(SELECT payload FROM {table} WHERE id=NEW.id)'))
            when = ''
            if table.startswith('upload_') and action == 'UPDATE':
                when = 'WHEN ' + ' OR '.join(
                    f"json_extract(OLD.payload,'$.{k}') IS NOT json_extract(NEW.payload,'$.{k}')"
                    for k in ('photos','hiddenPhotos','deleted','kind'))
            db.execute(f"""CREATE TRIGGER IF NOT EXISTS processing_{table}_{action} BEFORE {action} ON {table}
                {when} BEGIN
                  INSERT INTO processing_input SELECT p,1 FROM
                    ({' UNION '.join(rows)}) WHERE p IS NOT NULL
                    ON CONFLICT(photo) DO UPDATE SET rev=rev+1;
                END""")


def event_inputs(db, scope=None):
    """Include edits to other frames of the event, even outside this portion."""
    events, members = scope or (None, None)
    def rows(sql, keys=events):
        return tuple(row for row in db.execute(sql) if keys is None or row[0] in keys)
    return (
        # A first title or note creates a row. Its presence alone must not
        # invalidate the work, even for a handler without a catalogue.
        rows("""SELECT id,coalesce(json_extract(payload,'$.deleted'),0),
                       coalesce(json_extract(payload,'$.hiddenPhotos'),'[]') FROM edits
                WHERE json_extract(payload,'$.deleted') OR json_array_length(payload,'$.hiddenPhotos')>0
                ORDER BY id"""),
        rows('SELECT event,id,photo FROM event_cover_vote ORDER BY event,id'),
        rows('SELECT event,max(id) FROM event_series_choices GROUP BY event ORDER BY event'),
        rows('SELECT event,id,state,decided_at FROM series ORDER BY event,id'),
        rows('SELECT photo,reason,source,at FROM photo_hold WHERE released IS NULL ORDER BY photo,reason,source,at', members),
    )


def inputs(db, photos, module=None, scope=None):
    if module in ('series', 'covers'):
        return inputs(db, photos), event_inputs(db, scope)
    return tuple((p, rev) for p, rev in db.execute("""SELECT photo,rev FROM processing_input
        WHERE photo IN (SELECT value FROM json_each(?)) ORDER BY photo""", (json.dumps(photos),)))


def restored(db):
    db.execute("UPDATE processing_epoch SET value=?", (secrets.token_hex(16),))
    db.execute("UPDATE processing_job SET resume_after=0 WHERE resume_after>0")
    if _has_error_table(db):
        db.execute("DELETE FROM processing_error WHERE job IN (SELECT id FROM processing_job WHERE state='working')")
    db.execute("UPDATE processing_job SET token=NULL,expiry=NULL,state='queued',attempts=0 WHERE state='working'")


def save_receipt(db, actor, retry, digest, result):
    now = int(time.time())
    db.execute('DELETE FROM training_receipt WHERE created<?', (now - 30 * 86400,))
    db.execute('INSERT INTO training_receipt(admin,retry,digest,response,created) VALUES(?,?,?,?,?)',
               (actor, retry, digest, json.dumps(result), now))


def epoch(db):
    if db.execute("SELECT 1 FROM settings WHERE key='restore.pending'").fetchone():
        return None
    return db.execute("SELECT value FROM processing_epoch").fetchone()[0]


def enqueue(db, kind, module, retry, version, photos, predecessor=None):
    """The transaction that triggered the work also owns its retry key."""
    if not db.in_transaction or kind not in ('index-new', 'rescore-all', 'run') or module not in STAGES:
        raise ValueError('Invalid request')
    if any(not isinstance(value, str) or not 1 <= len(value) <= 256 for value in (retry, version)):
        raise ValueError('Invalid request')
    ids = sorted(set(photos))
    if not ids or not all(re.fullmatch(r'[A-Za-z0-9_-]{1,160}', p) for p in ids):
        raise ValueError('Invalid photo list')
    digest = hashlib.sha256(json.dumps([kind, module, version, ids, predecessor]).encode()).hexdigest()
    prior = db.execute("SELECT id,digest FROM processing_job WHERE retry=?", (retry,)).fetchone()
    if prior:
        if prior[1] != digest:
            raise ValueError('Invalid request')
        return prior[0]
    job = db.execute("""INSERT INTO processing_job(kind,module,retry,version,digest,total,predecessor)
                        VALUES(?,?,?,?,?,?,?)""", (kind, module, retry, version, digest, len(ids), predecessor)).lastrowid
    db.executemany("INSERT INTO processing_item VALUES(?,?,?)", ((job, n, p) for n, p in enumerate(ids)))
    return job


def published(db, photos):
    # A standalone upload store can also be used without the editing service.
    if not db.execute("SELECT 1 FROM sqlite_master WHERE name='processing_job'").fetchone():
        return
    ids = sorted('upload-' + photo for photo in photos)
    # A previous publication can have been undone before this one.
    prior_count = db.execute("""SELECT coalesce(max(job),0) FROM processing_item
        JOIN processing_job ON job=id WHERE photo IN (SELECT value FROM json_each(?))
        AND state='stale'""", (json.dumps(ids),)).fetchone()[0]
    version = hashlib.sha256(json.dumps([ids, prior_count, inputs(db, ids)]).encode()).hexdigest()
    prior = None
    for module in STAGES:
        prior = enqueue(db, 'index-new', module, 'publish:' + module + ':' + version, version, ids, prior)


# Manual and incoming scene checkpoints have their own journal run but
# do not supersede a failed background job. A newer queued rule always does.
LATEST_RULE_RUN = """SELECT max(r0.id) FROM training_run r0 WHERE r0.module={module}
    AND (r0.module!='series' OR json_extract(r0.report,'$.batch') IS NULL OR EXISTS (
        SELECT 1 FROM processing_job x WHERE x.module='series' AND x.kind='run'
        AND x.retry='run:'||r0.id))"""


def invalidate(db, photos):
    # Fence the old result even when the worker is already computing it.
    removed = set(photos)
    if not removed:
        return
    db.executemany("""INSERT INTO processing_input VALUES(?,1)
                        ON CONFLICT(photo) DO UPDATE SET rev=rev+1""", ((p,) for p in removed))
    jobs = db.execute("""SELECT id,kind,module,cursor,predecessor,retry,state FROM processing_job
        WHERE state IN ('working','queued','failed') AND id IN (
          SELECT job FROM processing_item WHERE photo IN (SELECT value FROM json_each(?)))
        ORDER BY id""", (json.dumps(sorted(removed)),)).fetchall()
    replacement = {}
    has_errors = _has_error_table(db)
    for job, kind, module, cursor, predecessor, retry, state in jobs:
        prior_error = (db.execute('SELECT code,error_type,at FROM processing_error WHERE job=?', (job,)).fetchone()
                       if has_errors and state == 'failed' else None)
        db.execute("UPDATE processing_job SET state='stale',token=NULL,expiry=NULL WHERE id=?", (job,))
        if has_errors:
            db.execute('DELETE FROM processing_error WHERE job=?', (job,))
        if kind == 'run':
            live = db.execute("SELECT 1 FROM sqlite_master WHERE name='training_run'").fetchone()
            if live and db.execute(f"""SELECT 1 FROM training_run r JOIN processing_job j
                    ON j.retry='run:'||r.id AND j.module=r.module
                    WHERE j.id=? AND (r.state='running' OR
                    (?='failed' AND r.state='stale' AND r.id=({LATEST_RULE_RUN.format(module='r.module')})
                     AND r.version=(SELECT version FROM training_module WHERE module=r.module)))""",
                    (job,state)).fetchone():
                try:
                    from . import training_journal
                except ImportError:
                    import training_journal
                remaining = [p for p, in db.execute("""SELECT photo FROM processing_item
                    WHERE job=? AND position>=? ORDER BY position""",
                    (job, cursor if state == 'failed' else 0)) if p not in removed]
                # The original run still owns its completed actions and their undo.
                # A failed remainder must wait for an explicit new Retry.
                if remaining or state != 'failed':
                    rid = training_journal.start(db, module, remaining)
                    if state == 'failed':
                        db.execute("UPDATE processing_job SET state='failed' WHERE retry=?", ('run:'+str(rid),))
                        if prior_error:
                            row = db.execute('SELECT id FROM processing_job WHERE retry=?', ('run:'+str(rid),)).fetchone()
                            if row:
                                _record_error(db, row[0], *prior_error)
            continue
        # Retain original receipts. Continue unfinished indexing and rescoring work,
        # in the same order, including earlier frames still needed by later stages.
        items = [row for row in db.execute(
            "SELECT position,photo FROM processing_item WHERE job=? ORDER BY position", (job,))
            if row[1] not in removed]
        done = sum(position < cursor for position, _ in items)
        prior = replacement.get(predecessor, predecessor)
        if done == len(items):
            replacement[job] = prior
            continue
        ids = [photo for _, photo in items]
        version = hashlib.sha256(json.dumps([job, ids]).encode()).hexdigest()
        prefix = next((p for p in ('restore:', 'round:', 'again:') if kind == 'rescore-all' and retry.startswith(p)), '')
        new = enqueue(db, kind, module, prefix + 'continue:' + str(job), version, ids, prior)
        db.execute("UPDATE processing_job SET cursor=?,state=? WHERE id=?",
                   (done, 'failed' if state == 'failed' else 'queued', new))
        if state == 'failed' and prior_error:
            _record_error(db, new, *prior_error)
        replacement[job] = new


def failure_revision(db):
    if not epoch(db):
        return None
    # A reply may be lost, followed by another failure at the identical cursor.
    # The generation must survive receipt expiry, even for an identical failure.
    last = db.execute("SELECT value FROM settings WHERE key='processing.retry'").fetchone()
    rows = db.execute("""SELECT id,cursor FROM processing_job
        WHERE state='failed' ORDER BY id""").fetchall()
    if not rows:
        return None
    data = json.dumps([epoch(db), last, rows]).encode()
    return int.from_bytes(hashlib.sha256(data).digest()[:6], 'big')


def retry(db, actor, data):
    key = data.get('retry')
    if (set(data) != {'retry', 'revision'} or type(data.get('revision')) is not int or
            not isinstance(key, str) or not re.fullmatch('[a-zA-Z0-9._:-]{1,128}', key)):
        raise ValueError('Invalid request')
    digest = hashlib.sha256(json.dumps(['processing/retry', data], sort_keys=True).encode()).hexdigest()
    db.execute('BEGIN IMMEDIATE')
    previous = db.execute('SELECT digest,response FROM training_receipt WHERE admin=? AND retry=?',
                          (actor, key)).fetchone()
    if previous:
        if previous[0] != digest:
            raise FileExistsError
        return json.loads(previous[1])
    if not epoch(db) or failure_revision(db) != data['revision']:
        raise FileExistsError
    jobs = db.execute("""SELECT id,kind,module,retry FROM processing_job
                         WHERE state='failed' ORDER BY id""").fetchall()
    count = 0
    for job, kind, module, ref in jobs:
        # A failed run can already have been undone, or replaced by a newer rule.
        if kind == 'run' and not db.execute(f"""UPDATE training_run SET state='running',finished=NULL
                WHERE module=? AND state='stale' AND 'run:'||id=?
                AND id=({LATEST_RULE_RUN.format(module='?')})
                AND version=(SELECT version FROM training_module WHERE module=?)""",
                (module, ref, module, module)).rowcount:
            db.execute("UPDATE processing_job SET state='stale' WHERE id=?", (job,))
            _clear_error(db, job)
            continue
        db.execute("""UPDATE processing_job SET state='queued',attempts=0,token=NULL,expiry=NULL
                      WHERE id=?""", (job,))
        _clear_error(db, job)
        count += 1
    result = dict(ok=True, retried=count)
    db.execute("""INSERT OR REPLACE INTO settings VALUES('processing.retry',?,datetime('now'))""",
               (json.dumps(secrets.token_hex(16)),))
    save_receipt(db, actor, key, digest, result)
    return result


# Only an executable, unfinished restore can make a run wait. A failed
# rebuild remains visible, but training can proceed without its cache.
WAITING_FOR_RESTORE = """j.kind='run' AND EXISTS (
    SELECT 1 FROM processing_job r WHERE r.module=j.module AND r.kind='rescore-all'
    AND r.retry LIKE 'restore:%' AND r.state IN ('working','queued')
    AND r.module IN (SELECT value FROM json_each(?)))"""


def rebuilders(registered):
    return json.dumps([module for kind, module in registered if kind == 'rescore-all'])


def failures(db):
    cols = {row[1] for row in db.execute('PRAGMA table_info(processing_job)')}
    if not cols:
        return []
    attempts_sql = 'j.attempts' if 'attempts' in cols else '0'
    if _has_error_table(db):
        rows = db.execute(f"""
            SELECT j.module, j.kind, e.code, e.error_type, e.at, j.cursor, j.total, {attempts_sql}
            FROM processing_job j LEFT JOIN processing_error e ON e.job=j.id
            WHERE j.state='failed' ORDER BY j.id""").fetchall()
    else:
        rows = db.execute(f"""
            SELECT j.module, j.kind, NULL, NULL, NULL, j.cursor, j.total, {attempts_sql}
            FROM processing_job j WHERE j.state='failed' ORDER BY j.id""").fetchall()
    result = []
    for module, kind, code, error_type, at, cursor, total, attempts in rows:
        if module not in STAGES or kind not in ('index-new', 'rescore-all', 'run'):
            continue
        safe_code = code if code in FAILURE_CODES else 'unknown'
        safe_type = error_type if error_type in FAILURE_ERROR_TYPES else 'Unknown'
        safe_at = int(at) if isinstance(at, int) and not isinstance(at, bool) and at >= 0 else 0
        result.append({
            'module': module,
            'kind': kind,
            'code': safe_code,
            'errorType': safe_type,
            'at': safe_at,
            'cursor': int(cursor or 0),
            'total': int(total or 0),
            'attempts': int(attempts or 0),
        })
    return result


def progress(db, handlers=None, *, details=None):
    result = dict(db.execute("SELECT state,count(*) FROM processing_job GROUP BY state"))
    if result.get('failed'):
        revision = failure_revision(db)
        if revision is not None:
            result['revision'] = revision
        # Bare progress(db) keeps the compact summary; callers with handlers
        # (including GET /api/admin/processing) or details=True include reasons.
        if handlers is not None if details is None else details:
            items = failures(db)
            if items:
                result['failures'] = items
    if result.get('failed') or result.get('queued'):
        available = json.dumps(STAGES) if handlers is None else rebuilders(routes(handlers))
        rows = db.execute(f"""WITH RECURSIVE chain(id,module,state) AS (
            SELECT id,module,state FROM processing_job WHERE state='failed'
            UNION SELECT j.id,j.module,j.state FROM processing_job j
            WHERE j.state='queued' AND {WAITING_FOR_RESTORE}
            UNION SELECT j.id,j.module,j.state FROM processing_job j JOIN chain b
            ON j.predecessor=b.id WHERE j.state='queued')
            SELECT module FROM chain WHERE state='queued'""", (available,)).fetchall()
        if not rows and not result.get('failed'):
            return result
        result['blocked'] = len(rows)
        result['blockedModules'] = sorted({m for m, in rows})
    return result


@dataclass(frozen=True)
class Portion:
    job: int
    module: str
    version: str
    cursor: int
    deadline: float
    photos: tuple
    epoch: str
    token: str
    inputs: tuple
    kind: str
    retry: str
    last: bool
    scope: tuple | None = None


def routes(handlers):
    """Snapshot exact job kinds before claiming. Bare handlers can only index new photos."""
    pairs = handlers.items() if isinstance(handlers, dict) else ((key, None) for key in handlers)
    result = {}
    for key, handler in pairs:
        if isinstance(key, tuple):
            result[key] = handler
        else:
            for kind in getattr(handler, 'job_kinds', ('index-new',)):
                result[kind, key] = handler
    return result


def take(db, handlers, *, clock=None, limit=LIMIT, admission=True, defer_events=False):
    registered = routes(handlers)
    if not registered or not 1 <= limit <= LIMIT:
        return None
    if not db.execute("SELECT 1 FROM processing_job WHERE state IN ('working','queued') LIMIT 1").fetchone():
        return None
    with db:
        db.execute('BEGIN IMMEDIATE')
        current = epoch(db)
        moment = time.time() if clock is None else clock
        if not current:
            return None
        if (admission and db.execute("SELECT 1 FROM sqlite_master WHERE name='upload_files'").fetchone() and
                db.execute("SELECT 1 FROM upload_files WHERE status IN ('queued','processing') LIMIT 1").fetchone()):
            return None
        if db.execute("SELECT 1 FROM processing_job WHERE state='working' AND expiry>?", (moment,)).fetchone():
            return None
        expired_jobs = [job for job, in db.execute(
            "SELECT id FROM processing_job WHERE state='working' AND expiry<=?", (moment,))]
        if expired_jobs:
            db.execute("""UPDATE processing_job SET state=CASE WHEN attempts>=3 THEN 'failed' ELSE 'queued' END,
                          token=NULL,expiry=NULL WHERE state='working' AND expiry<=?""", (moment,))
            at = int(moment)
            for job in expired_jobs:
                _record_error(db, job, 'lease_expired', 'TimeoutError', at)
        placeholders = ','.join('(?,?)' for _ in registered)
        values = tuple(value for pair in registered for value in pair)
        # All face jobs read the same album revision. During a pause another
        # batch would just repeat the same work. Other stages can still run.
        # Ignore a delay beyond the full interval if the wall clock moved back.
        row = db.execute(f"""SELECT j.id,j.module,j.version,j.cursor,j.kind,j.retry,j.total,j.attempts FROM processing_job j
                    LEFT JOIN processing_job prev ON prev.id=j.predecessor
                    WHERE j.state='queued' AND (j.predecessor IS NULL OR prev.state='done')
                    AND (j.kind,j.module) IN (VALUES {placeholders})
                    AND (j.module!='faces' OR NOT EXISTS (
                        SELECT 1 FROM processing_job WHERE state='queued' AND module='faces'
                        AND resume_after>? AND resume_after<=?))
                    AND NOT ({WAITING_FOR_RESTORE})
                    ORDER BY (j.kind='rescore-all' AND (j.retry LIKE 'restore:%' OR j.retry LIKE 'again:%')),j.id LIMIT 1""",
                    (*values, moment, moment+REVISION_WAIT, rebuilders(registered))).fetchone()
        if not row:
            return None
        job, module, version, cursor, kind, retry, total, attempts = row
        if isinstance(handlers, dict):
            handler = registered[kind, module]
            size = getattr(handler, 'portion', LIMIT)
            if kind == 'run':
                size = getattr(handler, 'run_portion', size)
            limit = min(limit, size)
        # The attempt number is already durable. A retry works on a smaller prefix.
        limit = max(1, limit >> min(2, attempts))
        photos = tuple(p for p, in db.execute("""SELECT photo FROM processing_item WHERE job=?
            AND position>=? ORDER BY position LIMIT ?""", (job, cursor, limit)))
        token = secrets.token_hex(16)
        db.execute("""UPDATE processing_job SET token=?,expiry=?,resume_after=0,state='working',attempts=attempts+1
                      WHERE id=?""", (token, moment + LEASE, job))
        start = time.monotonic() if clock is None else clock
        return Portion(job, module, version, cursor, start + MAX_SECONDS, photos, current, token,
                       inputs(db, photos, None if defer_events or cursor+len(photos)<total else module), kind, retry, cursor+len(photos) == total)


def expired(db, part, clock, *, reason=None):
    if (time.monotonic() if clock is None else clock) < part.deadline:
        return False
    if epoch(db) == part.epoch:
        updated = db.execute("""UPDATE processing_job SET token=NULL,expiry=NULL,
                      state=CASE WHEN attempts>=3 THEN 'failed' ELSE 'queued' END
                      WHERE id=? AND token=? AND state='working'""", (part.job, part.token)).rowcount
        if updated:
            code, error_type = reason or ('lease_expired', 'TimeoutError')
            _record_error(db, part.job, code, error_type, int(time.time() if clock is None else clock))
    return True


def renew(db, part, *, clock=None):
    """A late heartbeat must never resurrect an expired lease."""
    with db:
        db.execute('BEGIN IMMEDIATE')
        now = time.time() if clock is None else clock
        if expired(db, part, clock):
            return False
        return epoch(db) == part.epoch and bool(db.execute("""UPDATE processing_job SET expiry=?
            WHERE id=? AND token=? AND state='working' AND expiry>?""",
            (now + LEASE, part.job, part.token, now)).rowcount)


@contextmanager
def heartbeat(db, part, guard):
    path = db.execute("PRAGMA database_list").fetchone()[2]
    stopped = threading.Event()

    def pulse():
        while not stopped.wait(min(LEASE/3, max(.05, part.deadline-time.monotonic()))):
            try:
                with guard, closing(sqlite3.connect(path, timeout=5)) as other:
                    if not renew(other, part):
                        break
            except sqlite3.OperationalError:
                continue  # The same token and expiry are checked again on commit.

    thread = threading.Thread(target=pulse, daemon=True)
    if path:
        thread.start()
    try:
        yield
    finally:
        stopped.set()
        if path:
            thread.join()


def apply_result(db, apply):
    # A handler must leave the outer transaction to finish(). Refuse even a nested
    # context manager's premature COMMIT before any change becomes durable.
    def authorize(code, *unused):
        return sqlite3.SQLITE_DENY if code == sqlite3.SQLITE_TRANSACTION else sqlite3.SQLITE_OK
    db.set_authorizer(authorize)
    try:
        apply(db)
        if not db.in_transaction:
            raise RuntimeError('Processing handler ended its transaction')
    finally:
        db.set_authorizer(None)



def finish(db, part, apply, *, clock=None, reason=None):
    """Publish a bounded result and its checkpoint together, or neither."""
    # The caller already owns the commit lock. File checks finish before
    # taking a database writer. The callback then compares the input revision.
    check = getattr(apply, 'before_write', None)
    if check:
        check()
    with db:
        db.execute('BEGIN IMMEDIATE')
        moment = time.time() if clock is None else clock
        if epoch(db) != part.epoch or expired(db, part, clock, reason=reason):
            return False
        row = db.execute("""SELECT total,attempts FROM processing_job WHERE id=? AND token=? AND state='working'
                            AND expiry>? AND cursor=? AND version=?""",
                         (part.job, part.token, moment, part.cursor, part.version)).fetchone()
        if not row:
            return False
        def retry(failure):
            state = 'failed' if row[1] >= 3 else 'queued'
            db.execute("UPDATE processing_job SET token=NULL,expiry=NULL,state=? WHERE id=?", (state, part.job))
            code, error_type = failure
            _record_error(db, part.job, code, error_type, int(moment))
            return False
        if apply is None:
            return retry(reason or ('worker_failed', 'Exception'))
        removed = [p for p in part.photos if db.execute(
            "SELECT 1 FROM admin_purged WHERE photo=?", (p,)).fetchone()]
        if removed:
            invalidate(db, removed)
            return False
        if part.inputs != inputs(db, part.photos, part.module if part.last else None, part.scope):
            # Never apply a stale event plan. After three conflicts at the
            # same cursor stop until explicit Retry, as for failed inference.
            if part.module in ('series', 'covers'):
                return retry(('input_conflict', 'ConcurrentEdit'))
            db.execute("""UPDATE processing_job SET token=NULL,expiry=NULL,attempts=0,state='queued'
                         WHERE id=?""", (part.job,))
            return False
        cursor = part.cursor + len(part.photos)
        if part.kind == 'run' and part.retry.startswith('run:'):
            try:
                from . import training_journal
            except ImportError:
                import training_journal
            with training_journal.applying(db, part.module):
                apply_result(db, apply)
            if cursor == row[0]:
                training_journal.finish_job(db, part.module, part.retry, part.version)
        else:
            apply_result(db, apply)
        db.execute("""UPDATE processing_job SET token=NULL,expiry=NULL,attempts=0,state=?,cursor=? WHERE id=?""",
                   ('done' if cursor == row[0] else 'queued', cursor, part.job))
        _clear_error(db, part.job)
        return True


def scope_events(db, part, handler):
    # These workers prepare their event plan on the final portion. Resolve
    # the whole incoming job against the catalogue outside any writer.
    if part.module not in ('series', 'covers') or not part.last:
        return part
    scope = None
    store = getattr(getattr(handler, 'admin', None), 'store', None) or getattr(handler, 'store', None)
    if store is not None:
        ids = {p for p, in db.execute('SELECT photo FROM processing_item WHERE job=?', (part.job,))}
        events, members = set(), set()
        for event in store.events():
            photos = {p['id'] for p in event['photos']}
            if not ids.isdisjoint(photos):
                events.add(event['id'])
                members.update(photos)
        scope = events, members
    return replace(part, scope=scope, inputs=(part.inputs, event_inputs(db, scope)))


def work(db, handlers, guard=None, *, admission=True, model_slot=None, rates=None, screening=None):
    """Handlers compute outside the lock and return a small database callback.

    Series and cover handlers must return a no-op until the final portion.
    Only that portion guards event decisions. With a store, the handler may
    change only events containing photos from this job, for every job kind.
    """
    registered = routes(handlers)
    guard = guard or nullcontext()
    with guard:
        part = take(db, registered, admission=admission, defer_events=True)
    if not part:
        return False
    try:
        started = time.monotonic()
        handler = registered[part.kind, part.module]
        heavy = part.module in ('documents', 'nudity', 'faces') and getattr(handler, 'uses_model', True)
        slot = model_slot if heavy else None
        if slot is not None and not slot.acquire(timeout=1):
            # No inference started. Give this turn back without charging a retry.
            with guard, db:
                db.execute("""UPDATE processing_job SET state='queued',token=NULL,expiry=NULL,attempts=attempts-1
                              WHERE id=? AND token=? AND state='working'""", (part.job, part.token))
            return False
        try:
            if part.module == 'faces' and screening is not None and low_memory():
                screening.close()
            part = replace(part, deadline=time.monotonic()+MAX_SECONDS)
            with heartbeat(db, part, guard):
                part = scope_events(db, part, handler)
                apply = handler(part)
        finally:
            if slot is not None:
                slot.release()
        with guard:
            advanced = finish(db, part, apply)
        if advanced and rates is not None:
            rates.record(part.module, len(part.photos), time.monotonic()-started)
        return advanced
    except FaceRevisionChanged:
        # A concurrent publication invalidated the work. Discard its result
        # and return only this attempt, without advancing or forgiving real errors.
        with guard, db:
            db.execute('BEGIN IMMEDIATE')
            if epoch(db) == part.epoch and not expired(db, part, None):
                now = time.time()
                db.execute("""UPDATE processing_job SET token=NULL,expiry=NULL,state='queued',attempts=attempts-1,
                              revision_retries=revision_retries+1,resume_after=?
                              WHERE id=? AND token=? AND state='working' AND expiry>?""",
                           (now + REVISION_WAIT, part.job, part.token, now))
        return False
    except Exception as exc:
        # Never persist paths, model output or exception details in the album.
        reason = classify_exception(exc)
        with guard:
            return finish(db, part, None, reason=reason)


LOW_MEMORY_BYTES = 2 * 1024 ** 3
ONE_HELPER_BYTES = 3 * 1024 ** 3 // 2       # below this the check of a photo does not fit beside FFmpeg


def memory_limit():
    """Effective memory limit in bytes (smallest of OS RAM and Linux cgroup limit), or None if unknown."""
    limits = []
    for path in ('/sys/fs/cgroup/memory.max', '/sys/fs/cgroup/memory/memory.limit_in_bytes'):
        try:
            raw = Path(path).read_text(encoding='ascii').strip()
            if raw.isdigit():
                value = int(raw)
                if 0 < value < (1 << 60):
                    limits.append(value)
        except OSError:
            pass
    try:
        if hasattr(os, 'sysconf'):
            pages = os.sysconf('SC_PHYS_PAGES')
            size = os.sysconf('SC_PAGE_SIZE')
            if pages > 0 and size > 0:
                limits.append(pages * size)
    except (OSError, ValueError):
        pass
    return min(limits) if limits else None


def low_memory(threshold=LOW_MEMORY_BYTES):
    limit = memory_limit()
    return limit is not None and limit <= threshold


def release_screening(store):
    """Close an idle privacy worker before another heavy helper runs on a low-memory computer."""
    if not low_memory():
        return
    gate = getattr(store, 'screening', None)
    if gate is not None and hasattr(gate, 'close'):
        gate.close()


def worker_command(args):
    """Lower child priority only. Never change the foreground service priority."""
    if os.name == 'nt':
        return list(args), {'creationflags': subprocess.BELOW_NORMAL_PRIORITY_CLASS}
    return ['nice', '-n', '10', *args], {}
