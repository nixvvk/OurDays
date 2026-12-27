"""Versioned checks for durable processing data. Excludes rebuildable caches and worker leases."""
from contextlib import closing
import hashlib
import json
import re

FIRST_SCHEMA = 7
# Proof v1 is defined by source schema, explicit fields and logical keys.
# Physical row order and columns added by a later migration are irrelevant.
DECISIONS = {
    'edits': ('id,payload,revision,updated_at', 'id'),
    'admin_purged': ('photo,event,kind,at', 'photo'),
    'person_birthday': ('member,born', 'member'),
    'person_check': ('position,face,photo,member,verify,stamp,batch,result', 'position'),
    'series': ('id,event,photos,state,created_at,decided_at,admin,proposed,kept', 'id'),
    'person_choice': ('face,photo,action,member,batch,actor,at,prior', 'face'),
    'person_exclusion': ('face,photo,member,batch', 'face,member'),
    'event_cover_vote': ('id,event,photo,delta,actor', 'id'),
    'event_series_choices': ('id,event,photos,kept,action,admin,revision,at,source', 'id'),
    'photo_stacks': ('id,event,cover,alternate,batch,members,score,at,picked', 'id'),
    'training_module': ('module,revision,version', 'module'),
    'training_rule': ('module,version,rule,created,source,answers', 'module,version'),
    'training_round': ('id,module,version,created,closed,admin', 'id'),
    'training_question': ('id,round,position,kind,subject,score', 'id'),
    'training_answer': ('id,module,question,signal,answer,admin,at,undone,shown_version,sample_role,rule_version,retry','id'),
    'training_action': ('id,run,module,object_type,object_id,action,before,after,version_before,version_after,actor,undo_of','id'),
    'training_run': ('id,module,version,started,finished,state,report', 'id'),
    'training_receipt': ('admin,retry,digest,response,created', 'admin,retry'),
    'favourites': ('photo,at', 'photo'),
    'scene_review': ('batch,choice','batch'),
}
UPLOADS = {
    'upload_files': ('id,status','id'),
    'removed_photos': ('id,sha,fingerprint,at', 'id'),
    'photo_dates': ('source,photo,target,day','source,photo'),
    'import_hidden': ('batch,photo,token','photo'),
    'privacy_gate': ('enabled','enabled'),
}


def checksum(db, queries):
    value = hashlib.sha256()
    for name, sql in queries:
        value.update((name + '\n').encode())
        for row in db.execute(sql):
            value.update(json.dumps(tuple(row), separators=(',', ':'), allow_nan=False).encode())
            value.update(b'\n')
    return value.hexdigest()


def proof(db, source_schema=None):
    installed = db.execute('PRAGMA user_version').fetchone()[0]
    schema = installed if source_schema is None else source_schema
    if not FIRST_SCHEMA <= schema <= installed:
        raise ValueError('Incompatible processing schema')
    holds = [('holds', 'SELECT photo,reason,source,at,released FROM photo_hold ORDER BY photo,reason,source,at,released')]
    decisions = [(name, f'SELECT {cols} FROM {name} ORDER BY {key}') for name,(cols,key) in DECISIONS.items()]
    tables = {name for name, in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    # An editing-only album may not have upload tables. An empty table
    # created on first start must have the same digest as an absent one.
    for name,(cols,key) in UPLOADS.items():
        decisions.append((name, f'SELECT {cols} FROM {name} ORDER BY {key}' if name in tables else 'SELECT 1 WHERE 0'))
    if schema >= 8:
        decisions.append(('training_audit', 'SELECT id,module,version,created,admin,candidates,sample,checked,errors,state,bound,reader,policy FROM training_audit ORDER BY id'))
    if schema >= 10:
        decisions.append(('person_other', 'SELECT face,photo,collection,action,member,batch FROM person_other ORDER BY face'))
    if schema >= 11:
        decisions += [
            ('person_audit','SELECT member,rule,started,total,planned,state,enabled FROM person_audit ORDER BY member,rule'),
            ('person_sample','SELECT member,rule,face,photo,number,answer FROM person_sample ORDER BY member,rule,face'),
            ('person_system','SELECT face,photo,member,rule,created,control FROM person_system ORDER BY face'),
            ('person_rejected','SELECT face,photo,member FROM person_rejected ORDER BY face,member')]
    if schema >= 12:
        decisions.append(('forgotten','SELECT face,photo,box FROM person_forgotten ORDER BY face,photo,box'))
    if schema >= 13:
        decisions.append(('history','SELECT token,member,created,scope FROM forget_history ORDER BY token'))
    if schema >= 14:
        decisions.append(('examples','SELECT event,version,choices FROM cover_examples ORDER BY event'))
    if schema >= 16:
        decisions.append(('filter_switches','SELECT id,enabled FROM training_audit ORDER BY id'))
    if schema >= 15:
        decisions.append(('covers','SELECT event,photo,version FROM automatic_cover ORDER BY event'))
    decisions += [('members', "SELECT value FROM settings WHERE key='members'"),
                  ('reviews', "SELECT photo,kind,state,decided_at,admin FROM review_items WHERE state!='open' ORDER BY photo,kind")]
    # Preview 5 compares the exact sequence of table names, even for empty tables.
    grown_up = 'SELECT member,since FROM person_grown_up ORDER BY member' if 'person_grown_up' in tables else 'SELECT 1 WHERE 0'
    return dict(version=1, grownUpSHA256=checksum(db, [('person_grown_up', grown_up)]),
                holdsSHA256=checksum(db, holds), decisionsSHA256=checksum(db, decisions),
                checkpointsSHA256=checksum(db, [
                    ('jobs', 'SELECT id,kind,module,retry,version,digest,cursor,total,predecessor FROM processing_job ORDER BY id'),
                    ('items', 'SELECT job,position,photo FROM processing_item ORDER BY job,position')]))


def rebuild(admin):
    """Keep the request until the cache jobs are durable. No image work at startup."""
    try:
        from . import processing
    except ImportError:
        import processing
    with closing(admin.store.connect()) as db, db:
        row = db.execute('SELECT epoch FROM processing_rebuild').fetchone()
        if not row:
            return
        admin.hidden_ids()
        photos = set(admin.live_stills)
        # An interrupted round can refer to a held picture. Its score is disposable too.
        photos.update(p for p, in db.execute("SELECT photo FROM photo_hold WHERE reason IN ('documents','nudity') AND released IS NULL"))
        photos = {p for p in photos if re.fullmatch(r'[A-Za-z0-9_-]{1,160}', p)}
        db.execute('BEGIN IMMEDIATE')
        if not db.execute('DELETE FROM processing_rebuild WHERE epoch=?', (row[0],)).rowcount:
            return
        # Another restore needs a full rebuild on the new disk. Preserve
        # explicit review requests and the checkpoints of unfinished runs.
        db.execute("""UPDATE processing_job SET state='stale',token=NULL,expiry=NULL
                      WHERE kind='rescore-all' AND retry LIKE 'restore:%'
                        AND state IN ('working','queued','failed')""")
        if photos:
            for module in ('documents', 'nudity', 'faces'):
                processing.enqueue(db, 'rescore-all', module, 'restore:'+row[0]+':'+module, row[0], photos)
