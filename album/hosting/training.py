"""Small administrator rounds. Only a POST may open a round or change a rule."""
from dataclasses import dataclass
import hashlib
import json
import random
import re
import time

try:
    from . import filter_audit, filter_holds, processing, training_journal as journal
except ImportError:
    import filter_audit, filter_holds, processing, training_journal as journal

CHOICES = {'documents': ['document', 'screenshot', 'ordinary'],
           'nudity': ['hide', 'keep'], 'faces': ['yes', 'other', 'outside'],
           'series': ['compact', 'all', 'different'], 'covers': ['first', 'second', 'third', 'current']}


def migrate(db):
    for table in (
        'module(module TEXT PRIMARY KEY,revision INTEGER DEFAULT 0,version INTEGER DEFAULT 1)',
        'rule(module,version,rule,created,source,answers,PRIMARY KEY(module,version))',
        'round(id INTEGER PRIMARY KEY,module,version,created,closed,admin)',
        'question(id INTEGER PRIMARY KEY,round,position,kind,subject,score,UNIQUE(round,position))',
        'answer(id INTEGER PRIMARY KEY,module,question,signal,answer,admin,at,undone,shown_version,sample_role,rule_version,retry)',
        'receipt(admin,retry,digest,response,PRIMARY KEY(admin,retry))',
        'run(id INTEGER PRIMARY KEY,module,version,started,finished,state,report)',
    ):
        db.execute('CREATE TABLE training_' + table)
    db.execute('CREATE UNIQUE INDEX one_round ON training_round(module) WHERE closed IS NULL')
    db.execute('CREATE UNIQUE INDEX one_answer ON training_answer(question) WHERE undone IS NULL')
    for module in processing.STAGES:
        db.execute('INSERT INTO training_module(module) VALUES(?)', (module,))
        db.execute("INSERT INTO training_rule VALUES(?,1,'{}',?,'default',0)", (module, time.time()))


@dataclass(frozen=True)
class Card:
    photos: tuple
    kind: str
    score: float
    event: str
    stack: str = ''
    face: str = ''
    group: str = ''

    def subject(self):
        result = dict(photos=self.photos, face=self.face)
        if self.kind.startswith('width-'):
            result['event'] = self.event
        return result


def select(cards, seen):
    pool = list(cards)
    rng = random.SystemRandom()
    rng.shuffle(pool)
    if any(c.group for c in pool):
        # Interleave zones separately within each confidence class, preserving random ties.
        groups = {}
        for card in pool:
            groups.setdefault((card.kind, card.group), []).append(card)
        pool = [bucket[i] for i in range(max(map(len, groups.values())))
                for bucket in groups.values() if i < len(bucket)]
    events, stacks = {}, set()
    for kind, count in [('random', 1), ('sure-yes', 2), ('border', 5), ('sure-no', 2)]:
        for c in pool:
            if kind != 'random' and (c.kind != kind or kind == 'sure-no' and not (c.score or c.group)):
                continue
            keys = {(p, c.face) for p in c.photos}
            if not keys or seen & keys or events.get(c.event, 0) >= 2 or c.stack and c.stack in stacks:
                continue
            seen.update(keys)
            events[c.event] = events.get(c.event, 0) + 1
            stacks.add(c.stack)
            yield c, kind
            count -= 1
            if not count:
                break


def pending(db, module):
    return db.execute("""SELECT q.id,q.position,q.kind,q.subject,r.id FROM training_round r
        JOIN training_question q ON q.round=r.id WHERE r.module=? AND r.closed IS NULL
        AND NOT EXISTS(SELECT 1 FROM training_answer a WHERE a.question=q.id AND a.undone IS NULL)
        ORDER BY q.position""", (module,)).fetchall()


def current(db, module, revision):
    rows = pending(db, module)
    result = dict(module=module, revision=revision, round=None, total=0, answered=0, question=None)
    if rows:
        key, pos, kind, raw, rid = rows[0]
        s = json.loads(raw)
        q = dict(id=key, position=pos, kind=kind, photos=s['photos'],
                 choices=CHOICES[module]+['unsure'], private=module in ('documents', 'nudity'))
        if module == 'covers' and 'values' in s:
            q['choices'] = ['first','second','third'][:len(s['photos'])]+['current','unsure']
        if module == 'faces':
            q['subject'] = dict(photo=s['photos'][0], face=s['face'])
        result.update(round=rid, total=pos-1+len(rows), answered=pos-1, question=q)
    return result


def dashboard(db, admin=None):
    modules = []
    for m, rev, version in db.execute('SELECT module,revision,version FROM training_module ORDER BY rowid'):
        count = len(pending(db, m))
        audit = dict(state='none', checked=0, candidates=0, errors=0, bound=None,
                     target={'faces': .03, 'documents': .05, 'nudity': .05}.get(m))
        if m in filter_audit.FILTERS:
            audit = filter_audit.status(db, m)
            provider = getattr(admin, 'training_candidates', {}).get(m)
            if provider and not audit['planned']:
                pool, seen = provider(db)
                audit['candidates'] = len({v[1] for v in pool.values()} - seen)
                if rev and version > 1:
                    audit['state'] = 'paused'
        rounds = db.execute("""SELECT count(*) FROM training_round WHERE module=? AND closed IS NOT NULL
            AND NOT EXISTS(SELECT 1 FROM training_question WHERE round=training_round.id AND kind='audit')""",
                            (m,)).fetchone()[0]
        answers = db.execute("""SELECT count(*) FROM training_answer WHERE module=?
            AND undone IS NULL AND answer!='unsure' AND sample_role!='audit'""", (m,)).fetchone()[0]
        running = bool(db.execute("SELECT 1 FROM training_run WHERE module=? AND state='running'", (m,)).fetchone())
        job = db.execute("""SELECT cursor,total FROM processing_job WHERE module=? AND
            state IN ('queued','working') AND retry LIKE 'round:%' ORDER BY id LIMIT 1""", (m,)).fetchone()
        modules.append(dict(module=m, revision=rev, version=version, rounds=rounds, answers=answers,
                            pending=count, state='review' if count else 'idle', audit=audit, running=running or bool(job)))
        if job:
            modules[-1]['progress'] = dict(done=job[0], total=job[1])
        if m in filter_audit.FILTERS:
            modules[-1]['hiddenCount'] = sum(key == m for key, _ in filter_holds.active(db))
        if m == 'faces' and getattr(admin,'people',None):
            try:
                from . import people_generation
            except ImportError:
                import people_generation
            modules[-1]['agreement'] = people_generation.agreement(admin.people, db)
        if m == 'covers':
            modules[-1]['answers'] = db.execute("SELECT count(*) FROM event_cover_vote").fetchone()[0]
        if m == 'series':
            last = db.execute("SELECT json_extract(report,'$.fallback') FROM scene_review").fetchone()
            modules[-1]['fallback'] = bool(last and last[0])
        if m == 'nudity':
            try:
                from . import privacy_rounds
            except ImportError:
                import privacy_rounds
            modules[-1].update(privacy_rounds.summary(json.loads(journal.rule(db, m)[1])))
            modules[-1]['enabled'] = bool(getattr(getattr(getattr(admin, 'store', None), 'uploads', None),
                                                  'screening', None))
        if m == 'documents':
            modules[-1]['ocr'] = bool(getattr(getattr(getattr(admin, 'store', None), 'uploads', None),
                                               'checking_documents', False))
    counts = {}
    if db.execute("SELECT 1 FROM sqlite_master WHERE name='upload_files'").fetchone():
        counts = dict(db.execute('SELECT status,count(*) FROM upload_files GROUP BY status'))
    jobs = dict(ready=counts.get('published', 0),
                waiting=sum(counts.get(k, 0) for k in ('similar', 'document', 'ready')),
                background=sum(counts.get(k, 0) for k in ('queued', 'processing')),
                failed=counts.get('error', 0))
    return dict(modules=modules, jobs=jobs)



def should_continue(rounds, errors):
    return rounds < 5 and (len(errors) < 8 or sum(errors) > 1)


def follow_up(db, module, version, cards, imported=False):
    """Stop asking independently of the separate audit for automatic actions."""
    if pending(db, module):
        return ()
    last, count = db.execute("""SELECT max(id),count(*) FROM training_round
                                WHERE module=? AND closed IS NOT NULL AND NOT EXISTS(
                                    SELECT 1 FROM training_question WHERE round=training_round.id AND kind='audit')
                              """, (module,)).fetchone()
    if not imported:
        if not last or not db.execute('SELECT 1 FROM training_round WHERE id=? AND version=?',
                                     (last, version-1)).fetchone():
            return ()
        if not db.execute("SELECT 1 FROM training_rule WHERE module=? AND version=? AND source='answers'",
                          (module, version)).fetchone():
            return ()
        answers = db.execute("""SELECT q.score,a.answer FROM training_answer a JOIN training_question q
            ON q.id=a.question WHERE q.round=? AND a.undone IS NULL AND a.answer!='unsure'""", (last,))
        errors = [(s >= .5) != (answer not in ('ordinary', 'keep')) for s, answer in answers]
        if not should_continue(count, errors):
            return ()
    answered = {p for raw, in db.execute("""SELECT q.subject FROM training_question q JOIN training_answer a
        ON a.question=q.id WHERE a.module=? AND a.undone IS NULL""", (module,))
                for p in json.loads(raw)['photos']}
    return cards if any(c.kind == 'border' and answered.isdisjoint(c.photos) for c in cards) else ()


def open_round(db, module, version, actor, cards):
    seen = set()
    for raw, in db.execute("""SELECT q.subject FROM training_question q JOIN training_answer a
        ON a.question=q.id WHERE a.module=? AND a.undone IS NULL""", (module,)):
        s = json.loads(raw)
        seen.update((p, s['face']) for p in s['photos'])
    if module == 'series' and cards and all(c.kind.startswith('width-') for c in cards):
        try:
            from . import series_rounds
        except ImportError:
            import series_rounds
        chosen = list(series_rounds.select(cards, seen))
    elif module=='covers' and cards and hasattr(cards[0],'values'):
        try:
            from . import cover_rounds
        except ImportError:
            import cover_rounds
        chosen = list(cover_rounds.select(cards,seen))
    else:
        chosen = list(select(cards, seen))
    if not chosen:
        return None
    rid = db.execute('INSERT INTO training_round(module,version,created,admin) VALUES(?,?,?,?)',
                     (module, version, time.time(), actor)).lastrowid
    db.executemany('INSERT INTO training_question(round,position,kind,subject,score) VALUES(?,?,?,?,?)',
                   ((rid, i, kind, json.dumps(c.subject()), c.score) for i, (c, kind) in enumerate(chosen, 1)))
    return rid


def read(db, module, route, revision):
    if route == 'round':
        return current(db, module, revision)
    if route == 'runs':
        return dict(revision=revision,
                    runs=[dict(id=k, version=v, state=s, report=json.loads(r)) for k, v, s, r in db.execute(
                        'SELECT id,version,state,report FROM training_run WHERE module=? ORDER BY id DESC', (module,))],
                    versions=[v for v, in db.execute('SELECT version FROM training_rule WHERE module=? ORDER BY version', (module,))])
    raise LookupError('Not found')


def answer(db, module, revision, version, actor, payload):
    row = current(db, module, revision)
    q = row['question']
    if not q or q['id'] != payload['question']:
        raise FileExistsError
    if payload.get('answer') not in q['choices']:
        raise ValueError('Invalid request')
    if module == 'series':
        cover = payload.get('cover')
        if cover is not None and (payload['answer'] != 'compact' or cover not in q['photos']):
            raise ValueError('Invalid series choice')
        db.execute("UPDATE training_question SET subject=json_set(subject,'$.cover',?) WHERE id=?",
                   (cover, q['id']))
    if module == 'nudity':
        reason = payload.get('reason')
        if reason not in (None, 'female', 'male', 'breast'):
            raise ValueError('Invalid request')
        db.execute("UPDATE training_question SET subject=json_set(subject,'$.reason',?) WHERE id=?",
                   (reason, q['id']))
    db.execute("""INSERT INTO training_answer(module,question,answer,admin,at,shown_version,sample_role,rule_version,retry)
        VALUES(?,?,?,?,?,?,?,?,?)""", (module, q['id'], payload['answer'], actor, time.time(), revision,
                                       q['kind'], version, payload['retry']))
    if row['total'] == q['position']:
        db.execute('UPDATE training_round SET closed=? WHERE id=?', (time.time(), row['round']))
        return True
    return False


def back(db, module, actor, question):
    last = db.execute("""SELECT a.id,a.question,a.admin FROM training_answer a JOIN training_question q ON q.id=a.question
        JOIN training_round r ON q.round=r.id WHERE r.module=? AND r.closed IS NULL AND a.undone IS NULL
        ORDER BY a.id DESC LIMIT 1""", (module,)).fetchone()
    if not last or last[1:] != (question, actor):
        raise FileExistsError
    db.execute('UPDATE training_answer SET undone=? WHERE id=?', (time.time(), last[0]))


def request(admin, db, route, post, data):
    module, _, action = route.partition('/')
    if not route and not post:
        return 200, dashboard(db, admin)
    returning = route == 'hidden/return' and post
    if returning:
        module = data.get('module')
        if module not in filter_audit.FILTERS:
            raise ValueError('Invalid request')
    if module not in CHOICES:
        raise LookupError('Not found')
    db.execute('BEGIN IMMEDIATE' if post else 'BEGIN')
    rev, version = db.execute('SELECT revision,version FROM training_module WHERE module=?', (module,)).fetchone()
    if not post:
        return 200, read(db, module, action, rev)
    actor, retry = admin.actor.name, data.get('retry')
    if not isinstance(retry, str) or not re.fullmatch('[a-zA-Z0-9._:-]{1,128}', retry) or type(data.get('revision')) is not int:
        raise ValueError('Invalid request')
    digest = hashlib.sha256(json.dumps([route, data], sort_keys=True).encode()).hexdigest()
    receipt = db.execute('SELECT digest,response FROM training_receipt WHERE admin=? AND retry=?', (actor, retry)).fetchone()
    if receipt:
        if receipt[0] != digest:
            raise FileExistsError
        return 200, json.loads(receipt[1])
    question = data.get('question')
    if action in ('answer', 'back') and (type(question) is not int or not 0 < question < 2**63):
        raise ValueError('Invalid request')
    if action == 'answer':
        other = db.execute("""SELECT admin,answer FROM training_answer
            WHERE module=? AND question=? AND undone IS NULL""", (module, question)).fetchone()
        if other:
            return 409, dict(answeredBy=other[0], answer=other[1], revision=rev)
    if returning:
        rev = filter_holds.revision(filter_holds.active(db))
    if rev != data['revision']:
        raise FileExistsError
    result = dict(ok=True, revision=rev+1)
    if returning:
        photos = data.get('photos')
        if (not isinstance(photos, list) or not 1 <= len(photos) <= 96
                or not all(isinstance(p, str) for p in photos) or len(photos) != len(set(photos))):
            raise ValueError('Invalid photo list')
        result.update(filter_holds.release(admin, db, module, photos, actor))
    elif action == 'audit':
        if pending(db, module):
            raise FileExistsError
        result['round'] = filter_audit.start(admin, db, module, version, actor)
    elif action == 'more':
        if pending(db, module):
            raise FileExistsError
        provider = getattr(admin, 'training_sources', {}).get(module)
        result['round'] = open_round(db, module, version, actor, provider(db) if provider else ())
        if not result['round']:
            result['running'] = bool(db.execute("""SELECT 1 FROM processing_job WHERE module=?
                AND state IN ('queued','working') AND retry LIKE 'round:%'""", (module,)).fetchone())
    elif action == 'answer':
        row = current(db, module, rev)
        rid = row['round']
        result['closed'] = answer(db, module, rev, version, actor, data)
        if result['closed'] and row['question']['kind'] == 'audit':
            result['run'] = filter_audit.close(db, module, rid, actor)
        elif result['closed']:
            decision = getattr(admin, 'training_decisions', {}).get(module)
            if decision:
                decision(db, rid, actor)
            result['run'] = journal.recalculate(admin, db, module)
    elif action == 'restore':
        if pending(db, module):
            raise FileExistsError
        if type(data.get('version')) is not int:
            raise ValueError('Invalid request')
        result['run'] = journal.recalculate(admin, db, module, data['version'])
    elif re.fullmatch(r'runs/[1-9][0-9]{0,17}/undo', action):
        result.update(journal.undo(admin, db, module, int(action.split('/')[1]), actor))
    elif action == 'back':
        back(db, module, actor, question)
    else:
        raise LookupError('Not found')
    db.execute('UPDATE training_module SET revision=revision+1 WHERE module=?', (module,))
    db.execute('INSERT INTO training_receipt VALUES(?,?,?,?)', (actor, retry, digest, json.dumps(result)))
    return 200, result


def preview(admin, db, photo):
    for module in CHOICES:
        rows = pending(db, module)
        if rows and photo in json.loads(rows[0][3])['photos']:
            item = admin.review_index().get(photo)
            if item and not item[0].get('deleted'):
                return admin.file_of(item[1], 'preview')
            worker = getattr(getattr(admin.store, 'uploads', None), 'processing_handlers', {}).get(module)
            if worker and hasattr(worker, 'waiting') and photo in worker.waiting(db):
                return worker.uploads.upload_media(photo[7:], 'preview', admin=True, held=True)
    if any(p == photo for _, p in filter_holds.active(db)):
        item = admin.review_index().get(photo)
        if item and not item[0].get('deleted'):
            return admin.file_of(item[1], 'preview')
    raise LookupError('Photo not found')
