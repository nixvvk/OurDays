"""One fixed verification per filter rule. Only that population can earn permission.

A verification of the private filter stays valid under new limits when its 60 answers still prove the same: see keep()."""
from datetime import datetime, timezone
import hashlib
import json
from math import comb
import random
import time

try:
    from . import screening, training_journal as journal
except ImportError:
    import screening, training_journal as journal

FILTERS = ('documents', 'nudity')
MINIMUM = 60


def migrate(db):
    db.execute("""CREATE TABLE training_audit(id INTEGER PRIMARY KEY,module,version,created,admin,
                  candidates,sample,checked INTEGER DEFAULT 0,errors INTEGER DEFAULT 0,
                  state TEXT DEFAULT 'running',bound,reader TEXT NOT NULL DEFAULT '',policy TEXT NOT NULL,
                  UNIQUE(module,version),UNIQUE(module,policy))""")


def bound(total, n, errors):
    # The standalone hosting folder must also work without recognition/evaluation.py.
    # Invert the same one-sided finite population test using integer arithmetic.
    lo, hi = errors, total-n+errors
    denominator = comb(total, n)
    while lo < hi:
        amount = (lo+hi+1)//2
        tail = sum(comb(amount, k)*comb(total-amount, n-k) for k in range(errors+1))
        if tail*20 >= denominator:
            lo = amount
        else:
            hi = amount-1
    return lo/total


def reader(admin, module):
    worker = getattr(admin, 'training_snapshots', {}).get(module)
    if module == 'nudity' and not getattr(getattr(worker, 'uploads', None), 'screening', None):
        return ''
    return worker.model if worker else ''


def policy(db, module, signature):
    # A restore or a no-op learning pass must not buy another draw. Use
    # decision inputs only, excluding counters and future learning limits.
    saved = journal.rule(db, module)
    if not saved:
        return ''
    _, raw = saved
    try:
        rule = json.loads(raw)
        if module == 'nudity' and isinstance(rule, dict):
            # A pass for an earlier rule cannot authorize the current one.
            limits = screening.limits(rule)
            rule = {'context': limits.pop('context'), 'directExposure': limits,
                    'rule': screening.RULE_VERSION, 'second': [screening.SECOND, screening.BARE_SCENE_MIN]}
        encoded = json.dumps([signature, rule], sort_keys=True, separators=(',', ':'), allow_nan=False)
    except (ValueError, RecursionError, AttributeError, TypeError):
        return ''
    return hashlib.sha256(encoded.encode()).hexdigest()


def status(db, module, admin=None):
    signature = reader(admin, module)
    key = policy(db, module, signature)
    row = db.execute("""SELECT a.state,a.checked,a.errors,a.bound,json_array_length(a.sample),
        a.candidates,a.reader,a.id,a.policy,a.version=m.version,a.enabled
        FROM training_audit a JOIN training_module m USING(module)
        WHERE a.module=? AND (a.version=m.version OR a.policy=?)
        ORDER BY a.version=m.version DESC LIMIT 1""", (module, key)).fetchone()
    if not row:
        return dict(state='none', enabled=False, checked=0, planned=0, candidates=0, errors=0, unsure=0, bound=None, target=.05)
    state, n, errors, upper, planned, pool, expected, audit, verified, current, switched = row
    if not current or (state == 'passed' and (not signature or not key or n < MINIMUM or errors
            or upper is None or upper > .05 or verified != key or expected != signature)):
        state = 'paused'
    if state == 'running':
        n += db.execute("""SELECT count(*) FROM training_answer a JOIN training_question q ON a.question=q.id
            JOIN training_round r ON q.round=r.id WHERE r.module=? AND r.closed IS NULL
            AND a.undone IS NULL AND q.kind='audit'""", (module,)).fetchone()[0]
    unsure = None if state == 'running' else db.execute("""SELECT count(*) FROM training_answer a
        JOIN training_question q ON q.id=a.question WHERE a.undone IS NULL AND a.answer='unsure'
        AND a.module=? AND q.kind='audit' AND json_extract(q.subject,'$.audit')=?""", (module, audit)).fetchone()[0]
    return dict(state=state, enabled=bool(switched and state == 'passed'), checked=n, candidates=len(json.loads(pool)), planned=planned, unsure=unsure,
                errors=None if state == 'running' else errors, bound=upper, target=.05)


def verified(db, module, admin):
    signature = reader(admin, module)
    key = policy(db, module, signature)
    row = db.execute("""SELECT id,candidates,sample,enabled FROM training_audit JOIN training_module USING(module,version)
        WHERE module=? AND state='passed' AND reader=? AND policy=? AND checked>=? AND errors=0
        AND bound<=.05""", (module, signature, key, MINIMUM)).fetchone()
    return row if signature and key else None


def approved(db, module, admin):
    row = verified(db, module, admin)
    return json.loads(row[1]) if row and row[3] else {}


def evidence(worker, db):
    """The saved scores of the verified list, read before the writer: (audit, {photo: scores}), or None."""
    row = verified(db, worker.module, worker.admin)
    return (row[0], worker.cached(list(json.loads(row[1])), worker.index)) if row else None


def doubted(db, module, pool):
    """Somebody has called a photo of the list safe, was not sure about one, or has brought one back."""
    return db.execute("""SELECT 1 FROM json_each(:pool) p JOIN photo_hold h ON h.photo=p.key
            WHERE h.reason=:module AND h.released IS NOT NULL
        UNION ALL SELECT 1 FROM training_answer a LEFT JOIN training_question q ON q.id=a.question
            WHERE a.module=:module AND a.undone IS NULL AND a.answer!='hide'
            AND coalesce(a.signal,json_extract(q.subject,'$.photos[0]')) IN (SELECT key FROM json_each(:pool))
        LIMIT 1""", dict(pool=pool, module=module)).fetchone()


def keep(db, module, admin, passed, before, after, scores=None):
    """Carry a passed verification over to limits that the answers have just changed. Call it with verified() of the
    old rule, after the new one is saved.

    The permission never covered the limits in general, only the photos of one fixed list, of which 60 drawn by chance
    were all right. Stricter limits still find the whole list. Under any others the list shrinks to the photos that
    are still found, and the 60 speak for it only when all of them are among these. The list never grows. The limits
    do not depend on the 60, because the answers of a verification teach nothing."""
    audit, raw, sample, switched = passed
    pool, sample = json.loads(raw), json.loads(sample)
    if doubted(db, module, raw):
        return
    old, new = screening.limits(before), screening.limits(after)
    if any(new[k] > old[k] for k in new):
        known = scores[1] if scores and scores[0] == audit else {}
        pool = {p: kind for p, kind in pool.items()
                if p in known and screening.classify(known[p], new) == 'hold'}
        if not set(sample) <= pool.keys():
            return
    upper = bound(len(pool), len(sample), 0)
    key = policy(db, module, reader(admin, module))
    # Another verification of the same limits, passed or not, has the last word about them.
    if upper > .05 or not key or db.execute("SELECT 1 FROM training_audit WHERE module=? AND policy=? AND id!=?",
                                            (module, key, audit)).fetchone():
        return
    db.execute("""UPDATE training_audit SET version=(SELECT version FROM training_module WHERE module=?),
        policy=?,candidates=?,bound=?,state='passed',enabled=? WHERE id=?""",
               (module, key, json.dumps(pool), upper, switched, audit))


def why(db, module, admin, audit):
    """For the page: why automatic hiding is still on after a change, or why it went off without a click. Else None."""
    if module != 'nudity':
        return None
    clicked = db.execute("""SELECT kind,at FROM admin_log WHERE action='filter-automatic' AND kind IN (?,?)
        ORDER BY rowid DESC LIMIT 1""", (module+'-on', module+'-off')).fetchone()
    row = db.execute("""SELECT id,version,created,candidates,reader FROM training_audit WHERE module=?
        ORDER BY id DESC LIMIT 1""", (module,)).fetchone()
    if not clicked or not row or not clicked[0].endswith('-on'):
        return None
    ident, version, created, pool, expected = row
    if datetime.fromisoformat(clicked[1]).timestamp() < created:
        return None  # A newer verification, which nobody has switched on yet.
    if audit['enabled']:
        drawn = db.execute("""SELECT 1 FROM training_question q JOIN training_round r ON r.id=q.round
            WHERE q.kind='audit' AND r.module=? AND r.version!=? AND json_extract(q.subject,'$.audit')=? LIMIT 1""",
                           (module, version, ident)).fetchone()
        return 'kept' if drawn else None
    if reader(admin, module) != expected:
        return 'reader'
    if audit['state'] == 'passed':
        return 'backup'  # Only a restored backup switches it off and leaves the verification as it is.
    if doubted(db, module, pool):
        return 'answer'
    if db.execute("SELECT 1 FROM training_rule WHERE module=? AND version>? AND source='restore'",
                  (module, version)).fetchone():
        return 'earlier'
    return 'limits' if version != journal.rule(db, module)[0] else None


def toggle(db, module, admin, actor, enabled):
    """The same write transaction owns the decision, the run and its receipt."""
    if module not in FILTERS or type(enabled) is not bool:
        raise ValueError('Invalid request')
    run = None
    if enabled:
        row = verified(db, module, admin)
        if not row:
            raise FileExistsError
        audit, pool, sample, switched = row
        if switched:
            return None
        db.execute('UPDATE training_audit SET enabled=1 WHERE id=?', (audit,))
        run = journal.start(db, module, sorted(json.loads(pool).keys() - set(json.loads(sample))))
    else:
        # Even an unavailable reader must not prevent switching off.
        db.execute('UPDATE training_audit SET enabled=0 WHERE module=?', (module,))
    db.execute("""INSERT INTO admin_log(at,action,photo,event,kind,admin)
                VALUES(?,'filter-automatic','','',?,?)""",
               (datetime.now(timezone.utc).isoformat(), module + ('-on' if enabled else '-off'), actor))
    return run


def prepare(admin, db, module):
    provider = getattr(admin, 'training_candidates', {}).get(module)
    if module not in FILTERS or not provider:
        raise ValueError('Invalid request')
    if status(db, module, admin)['state'] != 'none' or db.execute(
            "SELECT 1 FROM training_run WHERE module=? AND state='running'", (module,)).fetchone():
        raise FileExistsError
    stamp = db.execute('PRAGMA data_version').fetchone()
    before = reader(admin, module)
    candidates, used = provider(db)
    if before != reader(admin, module):
        raise FileExistsError
    # One representative per repeat group, in both the audit and the action.
    # Exclude entire groups used for tuning. Do not extrapolate to their siblings.
    scenes, pool = set(used), {}
    for key, (kind, scene) in sorted(candidates.items()):
        if scene not in scenes:
            pool[key] = kind
            scenes.add(scene)
    sample = random.SystemRandom().sample(sorted(pool), min(len(pool), MINIMUM))
    return stamp, json.dumps(pool), sample, before


def start(db, module, version, actor, prepared):
    # Groups, withdrawals or training signals may have changed the audit
    # population. Fail closed if there was a commit while building the sample.
    stamp, pool, sample, signature = prepared
    if stamp != db.execute('PRAGMA data_version').fetchone():
        raise FileExistsError
    if not sample:
        return None
    key = policy(db, module, signature)
    if not key or db.execute("SELECT 1 FROM training_audit WHERE module=? AND policy=?", (module, key)).fetchone():
        raise FileExistsError
    audit = db.execute("""INSERT INTO training_audit(module,version,created,admin,candidates,sample,reader,policy)
                VALUES(?,?,?,?,?,?,?,?)""", (module, version, time.time(), actor,
                                          pool, json.dumps(sample), signature, key)).lastrowid
    return page(db, audit, module, version, actor, sample)


def page(db, audit, module, version, actor, remaining):
    rid = db.execute('INSERT INTO training_round(module,version,created,admin) VALUES(?,?,?,?)',
                     (module, version, time.time(), actor)).lastrowid
    db.executemany("INSERT INTO training_question(round,position,kind,subject) VALUES(?,?,'audit',?)",
                   ((rid, i, json.dumps(dict(audit=audit, photos=[p], face='')))
                    for i, p in enumerate(remaining[:10], 1)))
    return rid


def close(db, module, rid, actor, admin):
    audit, version, pool, sample, checked, wrong, state, expected = db.execute("""
        SELECT a.id,a.version,a.candidates,a.sample,a.checked,a.errors,a.state,a.reader FROM training_audit a
        JOIN training_question q ON a.id=json_extract(q.subject,'$.audit')
        WHERE q.round=? AND a.module=? LIMIT 1""", (rid, module)).fetchone()
    if state != 'running':
        return None
    if reader(admin, module) != expected:
        db.execute("UPDATE training_audit SET state='paused',enabled=0 WHERE id=?", (audit,))
        return None
    sample, candidates = json.loads(sample), json.loads(pool)
    answers = list(db.execute("""SELECT json_extract(q.subject,'$.photos[0]'),a.answer
         FROM training_question q JOIN training_answer a ON q.id=a.question
         WHERE q.round=? AND a.undone IS NULL ORDER BY q.position""", (rid,)))
    if [p for p, _ in answers] != sample[checked:checked+10]:
        raise FileExistsError
    wrong += sum(answer != ('hide' if module == 'nudity' else candidates[p]) for p, answer in answers)
    checked += len(answers)
    upper = None
    if checked < len(sample):
        page(db, audit, module, version, actor, sample[checked:])
    else:
        upper = bound(len(candidates), checked, wrong)
        state = 'passed' if checked >= MINIMUM and wrong == 0 and upper <= .05 else 'insufficient'
    db.execute("UPDATE training_audit SET checked=?,errors=?,state=?,bound=? WHERE id=?",
               (checked, wrong, state, upper, audit))
    # A successful audit only makes the switch available.
    return None
