"""Durable app handoff. No new path for publishing or reading an image."""
from contextlib import closing
import hashlib
import json
import re
import time


def initialize(db):
    db.executescript("""
        CREATE TABLE IF NOT EXISTS import_runs(
          token TEXT PRIMARY KEY, library TEXT NOT NULL, source TEXT NOT NULL,
          started INTEGER NOT NULL, sealed INTEGER NOT NULL DEFAULT 0);
        CREATE TABLE IF NOT EXISTS import_dispatch(
          batch TEXT PRIMARY KEY, run TEXT NOT NULL, digest TEXT NOT NULL,
          amount INTEGER NOT NULL, manifest TEXT, result TEXT,
          attempts INTEGER NOT NULL DEFAULT 0, retry INTEGER NOT NULL DEFAULT 0, finished INTEGER);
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
            or any(not isinstance(item, dict) or set(item) - {'id','members','pet','petFound','scans'}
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
            received = {r[0] for r in db.execute('SELECT client FROM upload_files WHERE batch=?', (batch,))}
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
            ORDER BY d.rowid LIMIT 1""", (now,)).fetchone()
    if not pending:
        return False
    batch, manifest, attempts = pending
    try:
        # Reuse the normal document, privacy, member, duplicate and trip checks.
        result = finish(batch, json.loads(manifest), dispatched=True)
        counts = {name: result[name] for name in ('added', 'alreadyInAlbum', 'waiting', 'failed')}
    except Exception:
        # No raw errors or private handles in logs or in progress replies.
        with closing(store.connect()) as db, db:
            db.execute('UPDATE import_dispatch SET attempts=attempts+1,retry=? WHERE batch=?',
                       (now + 5 * 2**attempts, batch))
    else:
        with closing(store.connect()) as db, db:
            db.execute('UPDATE import_dispatch SET manifest=NULL,result=?,finished=? WHERE batch=?',
                       (json.dumps(counts), int(time.time()), batch))
    return True


def snapshot(db, token):
    run = db.execute('SELECT started,sealed FROM import_runs WHERE token=?', (token,)).fetchone()
    if not run:
        raise LookupError('Batch not found')
    started, sealed = run
    totals = dict(added=0, alreadyInAlbum=0, waiting=0, failed=0)
    total = blocked = finished = 0
    for amount, result, attempts, at in db.execute('SELECT amount,result,attempts,finished FROM import_dispatch WHERE run=?', (token,)):
        total += amount
        if result:
            finished = max(finished, at)
            for name, count in json.loads(result).items():
                totals[name] += count
        elif attempts >= 5:
            blocked += amount
    pending = db.execute("""SELECT count(*) FROM import_dispatch d JOIN upload_files f ON f.batch=d.batch
        WHERE run=? AND result IS NULL AND status IN ('queued','processing')""", (token,)).fetchone()[0]
    checked = total - pending
    state = ('attention' if blocked else 'receiving' if not sealed else
             'complete' if sum(totals.values()) == total else 'processing')
    elapsed = max(0, int(time.time()) - started)
    estimate = None
    if state == 'processing' and pending and checked >= 10 and elapsed >= 10:
        estimate = max(1, round(elapsed * pending / checked))
    return dict(state=state, total=total, checked=checked, secondsRemaining=estimate,
                started=started, finished=finished, blocked=blocked, **totals)


def status(store, body):
    token = key(body)
    if set(body) == {'run', 'batch'}:
        batch = body['batch']
        if not isinstance(batch, str) or not re.fullmatch('[a-f0-9]{32}', batch):
            raise ValueError('Invalid request')
        with closing(store.connect()) as db:
            row = db.execute('SELECT amount FROM import_dispatch WHERE batch=? AND run=?', (batch, token)).fetchone()
        return {'accepted': row[0] if row else 0}
    if set(body) - {'run', 'seal'}:
        raise ValueError('Invalid request')
    with closing(store.connect()) as db, db:
        db.execute('BEGIN IMMEDIATE' if 'seal' in body else 'BEGIN')
        if 'seal' in body:
            sent = body['seal']
            if type(sent) is not int or sent < 1 or sent != db.execute(
                    'SELECT sum(amount) FROM import_dispatch WHERE run=?', (token,)).fetchone()[0]:
                raise ValueError('Invalid photo list')
            db.execute('UPDATE import_runs SET sealed=1 WHERE token=? AND sealed=0', (token,))
        return snapshot(db, token)


def recent(db):
    # The administrator sees progress, never a continuation key.
    if not db.in_transaction:
        db.execute('BEGIN')
    return [snapshot(db, row[0]) for row in db.execute(
        'SELECT token FROM import_runs ORDER BY started DESC,rowid DESC LIMIT 10')]
