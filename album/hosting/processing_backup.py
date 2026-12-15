"""Versioned checks for durable processing data. Excludes rebuildable caches and worker leases."""
import hashlib
import json

FIRST_SCHEMA = 7
DECISIONS = ('person_choice', 'person_exclusion', 'event_cover_vote', 'event_series_choices',
             'photo_stacks', 'training_module', 'training_rule', 'training_round', 'training_question',
             'training_answer', 'training_action', 'training_run', 'training_receipt')


def checksum(db, queries):
    value = hashlib.sha256()
    for name, sql in queries:
        value.update((name + '\n').encode())
        for row in db.execute(sql):
            value.update(json.dumps(tuple(row), separators=(',', ':'), allow_nan=False).encode())
            value.update(b'\n')
    return value.hexdigest()


def proof(db):
    holds = [('holds', 'SELECT photo,reason,source,at FROM photo_hold WHERE released IS NULL ORDER BY photo,reason')]
    decisions = [(name, 'SELECT * FROM ' + name + ' ORDER BY rowid') for name in DECISIONS]
    if db.execute('PRAGMA user_version').fetchone()[0] >= 8:
        decisions.append(('training_audit', 'SELECT * FROM training_audit ORDER BY id'))
    if db.execute('PRAGMA user_version').fetchone()[0] >= 11:
        for name in ('person_other','person_audit','person_sample','person_system','person_rejected'):
            decisions.append((name, 'SELECT * FROM '+name+' ORDER BY rowid'))
    if db.execute('PRAGMA user_version').fetchone()[0] >= 12:
        decisions.append(('forgotten','SELECT * FROM person_forgotten ORDER BY face'))
    if db.execute('PRAGMA user_version').fetchone()[0] >= 13:
        decisions.append(('history','SELECT * FROM forget_history ORDER BY token'))
    if db.execute('PRAGMA user_version').fetchone()[0] >= 14:
        decisions.append(('examples','SELECT * FROM cover_examples ORDER BY event'))
    if db.execute('PRAGMA user_version').fetchone()[0] >= 15:
        decisions.append(('covers','SELECT * FROM automatic_cover ORDER BY event'))
    decisions += [('members', "SELECT value FROM settings WHERE key='members'"),
                  ('reviews', "SELECT photo,kind,state FROM review_items WHERE state!='open' ORDER BY photo,kind")]
    return dict(version=1, holdsSHA256=checksum(db, holds), decisionsSHA256=checksum(db, decisions),
                checkpointsSHA256=checksum(db, [
                    ('jobs', 'SELECT id,kind,module,retry,version,digest,cursor,total,predecessor FROM processing_job ORDER BY id'),
                    ('items', 'SELECT job,position,photo FROM processing_item ORDER BY job,position')]))


def rebuild(admin):
    """Keep the request until the cache jobs are durable. No image work at startup."""
    try:
        from . import processing
    except ImportError:
        import processing
    with admin.store.connect() as db:
        row = db.execute('SELECT epoch FROM processing_rebuild').fetchone()
        if not row:
            return
        admin.hidden_ids()
        photos = set(admin.live_photos)
        # An interrupted round can refer to a held picture. Its score is disposable too.
        photos.update(p for p, in db.execute("SELECT photo FROM photo_hold WHERE reason IN ('documents','nudity') AND released IS NULL"))
        db.execute('BEGIN IMMEDIATE')
        if not db.execute('DELETE FROM processing_rebuild WHERE epoch=?', (row[0],)).rowcount:
            return
        if photos:
            for module in ('documents', 'nudity', 'faces'):
                processing.enqueue(db, 'rescore-all', module, 'restore:'+row[0]+':'+module, row[0], photos)
