"""Durable app handoff. No new path for publishing or reading an image."""
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
import hashlib
import json
import re
import time
import threading


DISPATCH_EXTRA_CODES = frozenset({'member_changed', 'trip_conflict'})
DISPATCH_EXTRA_TYPES = frozenset({'TripDoubt'})


def _processing():
    try:
        from . import processing
    except ImportError:
        import processing
    return processing


def _unreadable_files():
    try:
        from . import unreadable_files
    except ImportError:
        import unreadable_files
    return unreadable_files


def _has_dispatch_error_table(db):
    return bool(db.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='import_dispatch_error'").fetchone())


def _ensure_dispatch_error_table(db):
    if not _has_dispatch_error_table(db):
        db.execute("""CREATE TABLE IF NOT EXISTS import_dispatch_error(
            batch TEXT PRIMARY KEY, code TEXT NOT NULL, error_type TEXT NOT NULL, at INTEGER NOT NULL)""")


def classify_dispatch_exception(exc):
    if type(exc).__name__ == 'TripDoubt':
        return 'trip_conflict', 'TripDoubt'
    if isinstance(exc, ValueError) and 'family members' in str(exc).lower():
        return 'member_changed', 'ValueError'
    return _processing().classify_exception(exc)


def initialize(db):
    db.executescript("""
        CREATE TABLE IF NOT EXISTS import_runs(
          token TEXT PRIMARY KEY, library TEXT NOT NULL, source TEXT NOT NULL,
          started INTEGER NOT NULL, sealed INTEGER NOT NULL DEFAULT 0);
        CREATE TABLE IF NOT EXISTS import_dispatch(
          batch TEXT PRIMARY KEY, run TEXT NOT NULL, digest TEXT NOT NULL,
          amount INTEGER NOT NULL, manifest TEXT, result TEXT,
          attempts INTEGER NOT NULL DEFAULT 0, retry INTEGER NOT NULL DEFAULT 0, finished INTEGER);
        CREATE TABLE IF NOT EXISTS import_dispatch_error(
          batch TEXT PRIMARY KEY, code TEXT NOT NULL, error_type TEXT NOT NULL, at INTEGER NOT NULL);
        CREATE INDEX IF NOT EXISTS dispatch_run ON import_dispatch(run);
        CREATE INDEX IF NOT EXISTS dispatch_pending ON import_dispatch(retry) WHERE result IS NULL;
    """)


def key(body):
    token = body.get('run') if isinstance(body, dict) else None
    if not isinstance(token, str) or not re.fullmatch('[a-f0-9]{32}', token):
        raise ValueError('Invalid request')
    return hashlib.sha256(token.encode()).hexdigest()


def enqueue(store, batch, body):
    """The saved manifest is the sender's approval for exactly this batch."""
    token = key(body)
    if (set(body) != {'run', 'photos'} or not isinstance(body['photos'], list) or not body['photos']
            or any(not isinstance(item, dict) or set(item) - {'id','members','pet','petFound','scans','recognize'}
                   for item in body['photos'])):
        raise ValueError('Invalid photo list')
    manifest = json.dumps({'photos': body['photos']}, sort_keys=True, separators=(',', ':'))
    digest = hashlib.sha256(manifest.encode()).hexdigest()
    with store.lock, closing(store.connect()) as db, db:
        db.execute('BEGIN IMMEDIATE')
        prior = db.execute('SELECT run,digest FROM import_dispatch WHERE batch=?', (batch,)).fetchone()
        if prior:
            if tuple(prior) != (token, digest):
                raise ValueError('Invalid request')
        else:
            asked = store.import_choices(body)
            row = db.execute("SELECT payload,CAST(strftime('%s',created) AS INTEGER) FROM upload_batches WHERE id=? AND published=0", (batch,)).fetchone()
            spec = json.loads(row[0]).get('import') if row else None
            if not spec:
                raise LookupError('Batch not found')
            received = {r[0] for r in db.execute('SELECT client FROM upload_files WHERE batch=?', (batch,))} | store.videos.arrived(db, batch)
            if len(asked) != len(body['photos']) or set(asked) != received:
                raise ValueError('Invalid photo list')
            identity = (token, spec['library'], spec['source'])
            db.execute('INSERT OR IGNORE INTO import_runs(token,library,source,started) VALUES(?,?,?,?)',
                       (*identity, row[1] or int(time.time())))
            if not db.execute('SELECT 1 FROM import_runs WHERE token=? AND library=? AND source=? AND sealed=0',
                              identity).fetchone():
                raise ValueError('Invalid request')
            db.execute('INSERT INTO import_dispatch(batch,run,digest,amount,manifest) VALUES(?,?,?,?,?)',
                       (batch, token, digest, len(asked), manifest))
    store.wake.set()
    return {'accepted': len(body['photos'])}


def step(store, finish):
    """Called by the existing single upload worker. Never hold a transaction
    across checks or placement. An interrupted finish can be replayed by ID."""
    now = int(time.time())
    with closing(store.connect()) as db:
        pending = db.execute("""SELECT batch,manifest,attempts FROM import_dispatch d
            WHERE result IS NULL AND retry<=? AND attempts<5
            AND NOT EXISTS (SELECT 1 FROM upload_files WHERE batch=d.batch AND status IN ('queued','processing'))
            AND NOT EXISTS (SELECT 1 FROM video_files WHERE batch=d.batch AND status IN ('received','queued','processing'))
            ORDER BY d.rowid LIMIT 1""", (now,)).fetchone()
    if not pending:
        return False
    batch, manifest, attempts = pending
    try:
        # Reuse the normal document, privacy, member, duplicate and trip checks.
        result = finish(batch, json.loads(manifest), dispatched=True)
        counts = {name: result[name] for name in ('added', 'alreadyInAlbum', 'waiting', 'failed')}
    except Exception as exc:
        # No raw errors or private handles in logs or in progress replies.
        code, error_type = classify_dispatch_exception(exc)
        proc = _processing()
        safe_code = (code if (code in proc.FAILURE_CODES and code != 'unknown') or code in DISPATCH_EXTRA_CODES
                     else 'unexpected_error')
        safe_type = (error_type if (error_type in proc.FAILURE_ERROR_TYPES and error_type != 'Unknown')
                     or error_type in DISPATCH_EXTRA_TYPES else 'Exception')
        with closing(store.connect()) as db, db:
            _ensure_dispatch_error_table(db)
            db.execute('UPDATE import_dispatch SET attempts=attempts+1,retry=? WHERE batch=?',
                       (now + 5 * 2**attempts, batch))
            db.execute('INSERT OR REPLACE INTO import_dispatch_error(batch,code,error_type,at) VALUES(?,?,?,?)',
                       (batch, safe_code, safe_type, now))
    else:
        with closing(store.connect()) as db, db:
            db.execute('UPDATE import_dispatch SET manifest=NULL,result=?,finished=? WHERE batch=?',
                       (json.dumps(counts), int(time.time()), batch))
            if _has_dispatch_error_table(db):
                db.execute('DELETE FROM import_dispatch_error WHERE batch=?', (batch,))
    return True


def _admin_dispatch_id(db_token):
    return hashlib.sha256(('admin-dispatch:' + db_token).encode()).hexdigest()[:24]


def _admin_dispatch_ticket(db_token, blocked_rows):
    payload = json.dumps(['admin-dispatch-ticket', db_token, blocked_rows], separators=(',', ':'))
    return hashlib.sha256(payload.encode('utf-8')).hexdigest()[:24]


def snapshot(db, token, *, admin_view=False):
    run = db.execute('SELECT started,sealed FROM import_runs WHERE token=?', (token,)).fetchone()
    if not run:
        raise LookupError('Batch not found')
    started, sealed = run
    totals = dict(added=0, alreadyInAlbum=0, waiting=0, failed=0)
    total = blocked = finished = 0
    blocked_rows = []
    for batch, amount, result, attempts, at in db.execute(
            'SELECT batch,amount,result,attempts,finished FROM import_dispatch WHERE run=? ORDER BY rowid', (token,)):
        total += amount
        if result:
            finished = max(finished, at)
            for name, count in json.loads(result).items():
                totals[name] += count
        elif attempts >= 5:
            blocked += amount
            blocked_rows.append([batch, amount])
    pending = sum(db.execute(f"""SELECT count(*) FROM import_dispatch d JOIN {table} f ON f.batch=d.batch
        WHERE run=? AND result IS NULL AND status IN ('received','queued','processing')""", (token,)).fetchone()[0]
        for table in ('upload_files', 'video_files'))
    checked = total - pending
    films = bool(db.execute("""SELECT 1 FROM import_dispatch d JOIN video_files f ON f.batch=d.batch
        WHERE run=? AND result IS NULL AND status IN ('received','queued','processing') LIMIT 1""", (token,)).fetchone())
    state = ('attention' if blocked else 'receiving' if not sealed else
             'complete' if sum(totals.values()) == total else 'processing')
    elapsed = max(0, int(time.time()) - started)
    estimate = None
    # Videos differ too much in length to count them like photos: see `Videos.progress`.
    if state == 'processing' and pending and not films and checked >= 10 and elapsed >= 10:
        estimate = max(1, round(elapsed * pending / checked))
    reply = dict(state=state, total=total, checked=checked, secondsRemaining=estimate,
                 started=started, finished=finished, blocked=blocked, **totals)
    if blocked:
        if _has_dispatch_error_table(db):
            allowed = (_processing().FAILURE_CODES - {'unknown'}) | DISPATCH_EXTRA_CODES
            codes = sorted({code for code, in db.execute("""
                SELECT e.code FROM import_dispatch d JOIN import_dispatch_error e ON e.batch=d.batch
                WHERE d.run=? AND d.result IS NULL AND d.attempts>=5""", (token,))
                if code in allowed})
            if codes:
                reply['failureCodes'] = codes
        if admin_view:
            # Domain-separated handles: never expose continuation keys or raw batch IDs.
            reply['dispatchId'] = _admin_dispatch_id(token)
            reply['dispatchTicket'] = _admin_dispatch_ticket(token, blocked_rows)
    return reply


class Throughput:
    """Recent seconds per unit for the single processing worker. No image identifiers."""
    def __init__(self):
        self.lock = threading.Lock()
        self.samples = {}

    def record(self, module, count, elapsed):
        if count < 1 or elapsed <= 0:
            return
        with self.lock:
            self.samples[module] = (self.samples.get(module, []) + [(count, elapsed)])[-32:]

    def estimate(self, stages):
        with self.lock:
            rates = self.samples.copy()
        remaining = {s['module']: s['total'] - s['done'] for s in stages if s['total'] > s['done']}
        if not remaining:
            return None
        # A document check is a poor predictor of face recognition. Wait for
        # observations of each remaining stage rather than inventing a speed.
        seconds = 0
        for module, count in remaining.items():
            samples = rates.get(module)
            if not samples:
                return None
            seconds += count * sum(t for _, t in samples) / sum(n for n, _ in samples)
        return max(1, round(seconds))


def processing_status(db, store, run=None):
    """Use the same read snapshot as the transfer receipt. A sender sees only its own run."""
    proc = _processing()
    STAGES = proc.STAGES
    if run is None:
        # Closed jobs are history, not part of today's progress. Keep raw
        # operations for the ETA: a second pass really does cost time.
        rows = db.execute("""SELECT module,state,sum(cursor),sum(total),max(resume_after)
            FROM processing_job WHERE state IN ('queued','working','failed')
            GROUP BY module,state""")
    else:
        # Restrict both the denominator and the cursor to files in this run.
        # A concurrent import may be queued in the same album.
        rows = db.execute("""SELECT j.module,j.state,sum(i.position<j.cursor),count(*),max(j.resume_after)
            FROM import_dispatch d JOIN upload_files f ON f.batch=d.batch
            JOIN processing_item i ON i.photo='upload-'||f.id JOIN processing_job j ON j.id=i.job
            WHERE d.run=? AND j.kind='index-new' AND j.state!='stale'
            GROUP BY j.module,j.state""", (run,))
    stages = {key: dict(module=key, total=0, done=0, active=False, failed=False) for key in STAGES}
    busy = failure = paused = False
    for module, state, done, total, resume in rows:
        stage = stages[module]
        stage['total'] += total
        stage['done'] += done
        stage['failed'] |= state == 'failed'
        stage['active'] |= state == 'working'
        busy |= state in ('queued', 'working')
        failure |= stage['failed']
        paused |= state == 'queued' and resume > time.time()
    result = {}
    if run is None:
        files = {}
        for status, count in db.execute("""SELECT status,count(*) FROM upload_files GROUP BY status
                UNION ALL SELECT status,count(*) FROM video_files WHERE status!='receiving' GROUP BY status"""):
            files[status] = files.get(status, 0) + count
        pending = sum(files.get(k, 0) for k in ('received', 'queued', 'processing'))
        placing, stuck = db.execute("""SELECT count(*),coalesce(sum(attempts>=5),0)
            FROM import_dispatch WHERE result IS NULL""").fetchone()
        receiving = bool(db.execute("""SELECT 1 FROM import_runs WHERE sealed=0 LIMIT 1""").fetchone())
        result.update(received=sum(files.values()), checking=pending, placing=placing,
                      receiving=receiving, fileErrors=_unreadable_files().count(db),
                      waitingReview=files.get('similar', 0) + files.get('document', 0))
        failed_jobs = proc.failures(db)
        if failed_jobs:
            result['failures'] = failed_jobs
        busy |= bool(pending or placing or receiving)
        paused |= bool(pending or placing or receiving)
        failure |= bool(stuck)
    if getattr(store, 'processing_error', False) and busy:
        paused = True
    listed = [s for s in stages.values() if s['total']]
    eta = store.processing_rates.estimate(listed) if busy and not paused and not failure else None
    films = store.videos.progress(db, run)
    if films:
        stage, left = films
        if stage['done'] < stage['total']:
            # Photos of the same run that already wait for a stage come on top.
            eta = None if left is None or paused or failure or (busy and eta is None and listed) else left + (eta or 0)
            busy = True
    if run is None and listed:
        # Count each photo once per open stage, including when a training
        # pass and an import overlap. A photo is finished only after all of
        # its pending passes have reached it. Never sum historical cursors.
        for module, count, complete in db.execute("""
            SELECT module, count(*), sum(finished) FROM (
                SELECT j.module, i.photo, min(i.position < j.cursor) AS finished
                FROM processing_job j JOIN processing_item i ON i.job=j.id
                WHERE j.state IN ('queued','working','failed')
                GROUP BY j.module,i.photo
            ) GROUP BY module"""):
            stages[module].update(total=count, done=complete)
    if films:
        listed = [films[0], *listed]
    return dict(result, state='attention' if failure else 'processing' if busy else 'complete',
                stages=listed, secondsRemaining=eta)


def has_videos(db, token):
    return bool(db.execute('SELECT 1 FROM import_dispatch d JOIN video_files f ON f.batch=d.batch WHERE d.run=? LIMIT 1', (token,)).fetchone())


def status(store, body):
    token = key(body)
    if set(body) == {'run', 'batch'}:
        batch = body['batch']
        if not isinstance(batch, str) or not re.fullmatch('[a-f0-9]{32}', batch):
            raise ValueError('Invalid request')
        with closing(store.connect()) as db:
            row = db.execute('SELECT amount FROM import_dispatch WHERE batch=? AND run=?', (batch, token)).fetchone()
        return {'accepted': row[0] if row else 0}
    if set(body) - {'run', 'seal', 'includeProcessing'} or type(body.get('includeProcessing', False)) is not bool:
        raise ValueError('Invalid request')
    with closing(store.connect()) as db, db:
        db.execute('BEGIN IMMEDIATE' if 'seal' in body else 'BEGIN')
        if 'seal' in body:
            sent = body['seal']
            if type(sent) is not int or sent < 1 or sent != db.execute(
                    'SELECT sum(amount) FROM import_dispatch WHERE run=?', (token,)).fetchone()[0]:
                raise ValueError('Invalid photo list')
            db.execute('UPDATE import_runs SET sealed=1 WHERE token=? AND sealed=0', (token,))
        result = snapshot(db, token)
        if body.get('includeProcessing') and (result['state'] == 'complete' or result['state'] == 'processing' and has_videos(db, token)):
            result['processing'] = processing_status(db, store, token)
            if result['state'] == 'processing' and result['processing']['state'] == 'complete':
                result['processing']['state'] = 'processing'        # all is checked, and the batch is not placed yet
        return result


def recent(db):
    # The administrator sees progress, never a continuation key.
    if not db.in_transaction:
        db.execute('BEGIN')
    return [snapshot(db, row[0], admin_view=True) for row in db.execute(
        'SELECT token FROM import_runs ORDER BY started DESC,rowid DESC LIMIT 10')]


def resolve_blocked(admin, store, body):
    """Allow an administrator to retry or dismiss blocked import_dispatch batches (attempts >= 5)."""
    if not isinstance(body, dict) or set(body) - {'action', 'dispatchId', 'batch', 'batches', 'ticket', 'confirmed'}:
        raise ValueError('Invalid request')
    action = body.get('action')
    if action not in ('retry', 'dismiss'):
        raise ValueError('Invalid request')
    dispatch_id = body.get('dispatchId')
    raw_batches = body.get('batches')
    if raw_batches is None and 'batch' in body:
        raw_batches = [body['batch']]
    if (dispatch_id is not None) == (raw_batches is not None):
        raise ValueError('Invalid request')
    if dispatch_id is not None and (not isinstance(dispatch_id, str) or not re.fullmatch('[a-f0-9]{24}', dispatch_id)):
        raise ValueError('Invalid request')
    if raw_batches is not None and (not isinstance(raw_batches, list) or not 1 <= len(raw_batches) <= 64
            or any(not isinstance(b, str) or not re.fullmatch('[a-f0-9]{32}', b) for b in raw_batches)):
        raise ValueError('Invalid request')
    ticket = body.get('ticket')
    if ticket is not None and (not isinstance(ticket, str) or not re.fullmatch('[a-f0-9]{24}', ticket)):
        raise ValueError('Invalid request')
    if action == 'dismiss':
        if body.get('confirmed') is not True or dispatch_id is None or raw_batches is not None or ticket is None:
            raise ValueError('Invalid request')
    try:
        from . import video_review
    except ImportError:
        import video_review
    now_dt = datetime.now(timezone.utc)
    stamp = int(now_dt.timestamp())
    held_step = 'held-' + now_dt.strftime('%Y%m%dT%H%M%S%f')
    at_iso = now_dt.isoformat(timespec='seconds')
    log_action = 'import-retry' if action == 'retry' else 'import-dismiss'
    actor = getattr(getattr(admin, 'actor', None), 'name', '') or ''
    with admin.import_review_lock, store.lock:
        logged_in_tx = False
        with closing(store.connect()) as db, db:
            db.execute('BEGIN IMMEDIATE')
            if dispatch_id is not None:
                matched_run = next(
                    (tok for tok, in db.execute('SELECT token FROM import_runs') if _admin_dispatch_id(tok) == dispatch_id),
                    None)
                if not matched_run:
                    raise LookupError('This import batch is no longer blocked. Refresh the page.')
                blocked_rows = [[b, amt] for b, amt in db.execute(
                    'SELECT batch,amount FROM import_dispatch WHERE run=? AND result IS NULL AND attempts>=5 ORDER BY rowid',
                    (matched_run,))]
                if not blocked_rows:
                    raise LookupError('This import batch is no longer blocked. Refresh the page.')
                if ticket is not None and _admin_dispatch_ticket(matched_run, blocked_rows) != ticket:
                    raise FileExistsError
                batches = [b for b, _ in blocked_rows]
            else:
                batches = list(dict.fromkeys(raw_batches))
            rows = {}
            for b in batches:
                row = db.execute(
                    'SELECT amount,attempts,result FROM import_dispatch WHERE batch=?', (b,)).fetchone()
                if not row or row[2] is not None or row[1] < 5:
                    raise LookupError('This import batch is no longer blocked. Refresh the page.')
                if db.execute("SELECT 1 FROM upload_files WHERE batch=? AND status IN ('queued','processing')",
                              (b,)).fetchone() or db.execute(
                        "SELECT 1 FROM video_files WHERE batch=? AND status IN ('received','queued','processing')", (b,)).fetchone():
                    raise ValueError('Wait until all files have been checked')
                rows[b] = row[0]
            has_err = _has_dispatch_error_table(db)
            if action == 'retry':
                for b in batches:
                    db.execute('UPDATE import_dispatch SET attempts=0,retry=0 WHERE batch=? AND result IS NULL', (b,))
                    if has_err:
                        db.execute('DELETE FROM import_dispatch_error WHERE batch=?', (b,))
            else:
                for b, amount in rows.items():
                    counts = json.dumps({'added': 0, 'alreadyInAlbum': 0, 'waiting': 0, 'failed': amount})
                    db.execute('UPDATE import_dispatch SET manifest=NULL,result=?,finished=? WHERE batch=?',
                               (counts, stamp, b))
                    if has_err:
                        db.execute('DELETE FROM import_dispatch_error WHERE batch=?', (b,))
                    db.execute("""UPDATE upload_files
                        SET payload=json_set(payload,'$.held',json_object(
                            'batch',?,'as',CASE WHEN status='ready' THEN 'similar' ELSE status END,'discardedBatch',1)),
                            status='dismissed'
                        WHERE batch=? AND status IN ('document','similar','ready')""",
                               (held_step, b))
                    video_review.set_aside(db, b, held_step)
                    db.execute("UPDATE upload_batches SET published=1,payload=json_set(payload,'$.discarded',1) WHERE id=? AND published=0",
                               (b,))
            if (Path(admin.store.db).resolve() == Path(store.db).resolve()
                    and db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='admin_log'").fetchone()):
                for b in batches:
                    db.execute('INSERT INTO admin_log(at,action,photo,event,kind,admin) VALUES(?,?,?,?,?,?)',
                               (at_iso, log_action, '', b, 'import', actor))
                logged_in_tx = True
        if not logged_in_tx:
            for b in batches:
                admin.log(log_action, '', b, 'import')
        if action == 'dismiss':
            admin.held_cache = None
            store.videos.sweep()
    if action == 'retry':
        store.wake.set()
        return {'ok': True, 'action': action, 'batches': len(batches), 'files': sum(rows.values())}
    return {'ok': True, 'action': action, 'batches': len(batches), 'files': sum(rows.values()), 'heldBatch': held_step}
