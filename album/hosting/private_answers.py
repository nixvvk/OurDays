"""Answers about private photos that an administrator gives outside a private round.

Adding a photo that was held as private, after "Safe to share", and the two buttons of the review list count like the
answers of a round. privacy_limits.py says what they may change. Everything stays in the album's own database, and
neither a log line nor a page says what somebody answered."""
from contextlib import closing
import json
import secrets
import sqlite3
import time

try:
    from . import screening, training_journal as journal
except ImportError:
    import screening, training_journal as journal

MODULE = 'nudity'
# The privacy check cleared this waiting photo after its limits changed. Nobody has looked at it, so nothing may add
# it by itself: people_input.py and uploads._place_held leave every photo with a `privacyReview` to a person.
BY_LIMIT = 'limit'


def record(db, photos, answer, actor, where):
    """Save one decision inside the caller's transaction. All `photos` of a call are one click."""
    version, _ = journal.rule(db, MODULE)
    click, stamp = f'{where}.{secrets.token_hex(8)}', time.time()
    db.executemany("""INSERT INTO training_answer(module,signal,answer,admin,at,shown_version,sample_role,
        rule_version,retry) VALUES(?,?,?,?,?,?,'manual',?,?)""",
        [(MODULE, p, answer, actor or '', stamp, version, version, f'{click}:{p}') for p in sorted(photos)])
    db.execute('UPDATE training_module SET revision=revision+1 WHERE module=?', (MODULE,))


def added(uploads, db, ident):
    """An administrator has looked at this one photo, said that it is safe to share, and adds it."""
    worker = uploads.processing_handlers.get(MODULE)
    if worker:
        record(db, ['upload-'+ident], 'keep', getattr(worker.admin.actor, 'name', ''), 'held')


def withdraw(db, photos, where):
    """Undo of a step takes back the answers that it gave."""
    if db.execute("SELECT 1 FROM sqlite_master WHERE name='training_answer'").fetchone() and db.execute(
            """UPDATE training_answer SET undone=? WHERE module=? AND undone IS NULL AND retry LIKE ?||'.%'
            AND signal IN (SELECT value FROM json_each(?))""",
            (time.time(), MODULE, where, json.dumps(sorted(photos)))).rowcount:
        db.execute('UPDATE training_module SET revision=revision+1 WHERE module=?', (MODULE,))


def purged(db, photos):
    """A photo deleted for good takes its Safe answers with it. Its Hide stays as a bare limit, without scores:
    otherwise deleting a private photo would open the check for the next one like it."""
    db.execute("""UPDATE training_answer SET undone=? WHERE module=? AND undone IS NULL AND answer!='hide' AND coalesce(signal,
        (SELECT json_extract(subject,'$.photos[0]') FROM training_question WHERE id=question))
        IN (SELECT value FROM json_each(?))""", (time.time(), MODULE, json.dumps(sorted(photos))))


def state(db):
    """What has happened since the rule in use was learned: (its version, Safe answers, Hide answers, taken back)."""
    return tuple(db.execute("""SELECT m.version,
        (SELECT count(*) FROM training_answer a WHERE a.module=m.module AND undone IS NULL AND sample_role='manual'
            AND a.rule_version=m.version AND answer='keep'),
        (SELECT count(*) FROM training_answer a WHERE a.module=m.module AND undone IS NULL AND sample_role='manual'
            AND a.rule_version=m.version AND answer='hide'),
        (SELECT count(*) FROM training_answer a WHERE a.module=m.module AND undone>=r.created
            AND a.rule_version<m.version)
        FROM training_module m JOIN training_rule r USING(module,version) WHERE m.module=?""", (MODULE,)).fetchone())


def busy(db):
    """A verification judges one fixed rule, and an unfinished round can still take its answers back."""
    return db.execute("""SELECT 1 FROM training_audit WHERE module=:m AND state='running' UNION ALL
        SELECT 1 FROM training_round r JOIN training_question q ON q.round=r.id WHERE r.module=:m AND r.closed IS NULL
        AND (q.kind='audit' OR EXISTS(SELECT 1 FROM training_answer a WHERE a.question=q.id AND a.undone IS NULL))""",
        dict(m=MODULE)).fetchone()


def effect(rule):
    """All that decides about a photo now or guards a later limit."""
    return (screening.limits(rule), {k: rule.get('ceilings', {}).get(k, .70) for k in screening.ZONES},
            rule.get('contextCeiling', screening.SCENE_RANGE[1]))


def settle(admin):
    """Learn from the answers given since the last rule, when there are enough. A Hide and an Undo count at once.

    Called after the photo itself is saved. A failure here loses nothing: the answers are there for the next time."""
    worker = getattr(getattr(admin.store, 'uploads', None), 'processing_handlers', {}).get(MODULE)
    if not worker:
        return
    try:
        with closing(admin.store.connect()) as db:
            for _ in range(4):
                before = state(db)
                seen = getattr(worker, 'settled', None)
                seen = seen if seen and seen[0] == before[0] else (before[0], 0, 0, 0)
                if before[2:] == seen[2:] and before[1]-seen[1] < screening.SAFE_ANSWERS or busy(db):
                    return
                view = worker.snapshot(db)
                with db:
                    db.execute('BEGIN IMMEDIATE')
                    # Reading the scores takes a moment, and an import writes all the time. Only a new answer or a
                    # new rule makes this reading useless.
                    if state(db) != before or busy(db):
                        continue
                    previous = json.loads(journal.rule(db, MODULE)[1])
                    if effect(view.learn(db, previous)) != effect(previous):
                        journal.recalculate(admin, db, MODULE, view=view, empty=True)
                    else:
                        worker.settled = before
                return
    except (sqlite3.Error, OSError, ValueError, LookupError):
        pass


# Finished uploads that wait only for an administrator. The mark of a person's own answer is never touched.
_WAITING = """SELECT f.id,json_extract(f.payload,'$.privacy'),json_extract(f.payload,'$.privacyReview')
    FROM upload_files f JOIN upload_batches b ON b.id=f.batch
    WHERE f.status IN ('document','similar') AND b.published=1 AND NOT coalesce(json_extract(b.payload,'$.discarded'),0)
    AND (json_extract(f.payload,'$.privacy')='hold' AND json_extract(f.payload,'$.privacyReview') IS NULL
      OR json_extract(f.payload,'$.privacy')='clear' AND coalesce(json_extract(f.payload,'$.privacyReview'),'limit')='limit')
    AND NOT EXISTS(SELECT 1 FROM photo_hold WHERE photo='upload-'||f.id AND released IS NULL)
    AND NOT EXISTS(SELECT 1 FROM admin_purged WHERE photo='upload-'||f.id)
    AND NOT EXISTS(SELECT 1 FROM import_hidden WHERE batch=f.batch)"""


def judge_again(worker, version):
    """After the limits or the scores changed: which waiting photos lose or get the mark "May be intimate". It never adds
    a photo. `version`: the rule of this run, or None for the rule in use."""
    if not worker.uploads:
        return lambda db: None
    with closing(worker.store.connect()) as db:
        saved = journal.rule(db, MODULE)
        rows = {i: (privacy, review) for i, privacy, review in db.execute(_WAITING)}
    rule = worker.read_rule(saved[1])
    if rule is None or version is not None and str(saved[0]) != str(version) or not rows:
        return lambda db: None
    limits = screening.limits(rule)
    changes = []
    for photo, values in worker.cached(['upload-'+i for i in rows], held=True).items():
        privacy, review = rows[photo[7:]]
        verdict = screening.classify(values, limits)
        if verdict != privacy:
            changes.append((verdict, BY_LIMIT if verdict == 'clear' else None, photo[7:], privacy, review))

    def apply(db):
        if journal.rule(db, MODULE)[0] != saved[0]:
            return
        db.executemany("""UPDATE upload_files SET payload=CASE WHEN ?2 IS NULL
            THEN json_remove(json_set(payload,'$.privacy',?1),'$.privacyReview')
            ELSE json_set(payload,'$.privacy',?1,'$.privacyReview',?2) END
            WHERE id=?3 AND status IN ('document','similar') AND json_extract(payload,'$.privacy')=?4
            AND json_extract(payload,'$.privacyReview') IS ?5""", changes)
    return apply


def unmarked(uploads):
    """Waiting photos that lost the mark because the limits changed."""
    with closing(uploads.connect()) as db:
        return {i for i, in db.execute("""SELECT id FROM upload_files WHERE status IN ('document','similar')
            AND json_extract(payload,'$.privacy')='clear' AND json_extract(payload,'$.privacyReview')=?""", (BY_LIMIT,))}
