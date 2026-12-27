"""Small administrator rounds. Only a POST may open a round or change a rule."""
from dataclasses import dataclass, field
import hashlib
import json
import os
import random
import re
import time

try:
    from . import filter_audit, filter_holds, processing, training_journal as journal
except ImportError:
    import filter_audit, filter_holds, processing, training_journal as journal

def reader_state(uploads, module):
    """Same four public states for readiness and training, never installation paths."""
    if uploads is None:
        return 'off'
    if module == 'documents':
        if os.environ.get('OURDAYS_OCR_STATE') == 'missing':
            return 'needs'
        if not getattr(uploads, 'document_check', False) or uploads.ocr_function is not None:
            return 'needs' if os.environ.get('OURDAYS_TESSERACT') else 'off'
        return 'done' if uploads.checking_documents else 'needs'
    if module == 'faces':
        handler = getattr(uploads, 'processing_handlers', {}).get('faces')
        reader = getattr(handler, 'reader', None)
        if reader is None:
            return 'needs' if os.environ.get('OURDAYS_FACE_STATE') else 'off'
        if getattr(reader, 'failed', False):
            return 'needs'
        return 'done' if os.environ.get('OURDAYS_FACE_STATE') == 'ready' else 'unknown'
    gate = getattr(uploads, 'screening', None)
    if not gate:
        return 'off'
    if not hasattr(gate, 'python'):
        return 'unknown'
    if (gate.failed or uploads.privacy_ok is False or not gate.python.is_file()
            or not (gate.root / 'privacy_worker.py').is_file() or not (gate.root / 'clip').is_dir()):
        return 'needs'
    return 'done' if uploads.privacy_ok else 'unknown'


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
    held: bool = field(default=False, kw_only=True)

    def subject(self):
        result = dict(photos=self.photos, face=self.face)
        if self.held:
            result['held'] = True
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
            q['current'] = s['photos'][0]
            q['choices'] = ['first','second','third'][:len(s['photos'])]+['current','unsure']
        if module == 'faces':
            q['subject'] = dict(photo=s['photos'][0], face=s['face'])
        result.update(round=rid, total=pos-1+len(rows), answered=pos-1, question=q)
    return result


def faces_blocked(admin):
    return bool(getattr(getattr(admin, 'store', None), 'recognition_block', None))


def dashboard(db, admin=None, *, begin=False):
    # Both the candidate providers and the hold list can take the upload mutex.
    # Finish even the outer SELECT cursor before any catalogue or file reads.
    counts = {}
    for m, provider in getattr(admin, 'training_candidates', {}).items():
        if m in filter_audit.FILTERS and not filter_audit.status(db, m, admin)['planned']:
            key = db.execute('SELECT module,revision,version FROM training_module WHERE module=?', (m,)).fetchone()
            pool, seen = provider(db)
            counts[key] = len({v[1] for v in pool.values()} - seen)
    listed = filter_holds.listed(admin, filter_holds.active(db)) if admin else {}
    agreement = None
    blocked = faces_blocked(admin)
    if not blocked and getattr(admin, 'people', None) and not db.in_transaction:
        try:
            from . import people_generation
        except ImportError:
            import people_generation
        token = db.execute('SELECT active FROM people_generation WHERE ready=revision').fetchone()
        agreement = (token, people_generation.agreement(admin.people, db))
    if begin:
        db.execute('BEGIN')
    modules = []
    for m, rev, version in db.execute('SELECT module,revision,version FROM training_module ORDER BY rowid'):
        count = 0 if blocked and m == 'faces' else len(pending(db, m))
        audit = dict(state='none', checked=0, candidates=0, errors=0, bound=None,
                     target={'faces': .01, 'documents': .05, 'nudity': .05}.get(m))
        if m in filter_audit.FILTERS:
            audit = filter_audit.status(db, m, admin)
            audit['minimum'] = filter_audit.MINIMUM
            reason = filter_audit.why(db, m, admin, audit)
            if reason:
                audit['why'] = reason
            if not audit['planned']:
                audit['candidates'] = counts.get((m, rev, version), 0)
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
        if m in ('faces', 'series') and version == 1:
            modules[-1]['startingParameters'] = True
        if job:
            modules[-1]['progress'] = dict(done=job[0], total=job[1])
        if m in filter_audit.FILTERS:
            modules[-1]['hiddenCount'] = sum(key == m for key, _ in listed)
        if admin is not None and m in ('faces', 'documents', 'nudity'):
            modules[-1]['readerState'] = reader_state(getattr(admin.store, 'uploads', None), m)
        if m == 'faces' and admin is not None:
            uploads = getattr(admin.store, 'uploads', None)
            handler = getattr(uploads, 'processing_handlers', {}).get('faces')
            modules[-1]['readerConfigured'] = getattr(handler, 'reader', None) is not None
        if m == 'faces' and agreement is not None:
            token, report = agreement
            current = db.execute('SELECT active FROM people_generation WHERE ready=revision').fetchone()
            modules[-1]['agreement'] = report if current == token else []
        if version == 1 and m in ('documents', 'covers'):
            modules[-1]['startingParameters'] = True
        if m == 'covers':
            if m in getattr(admin, 'training_sources', {}):
                modules[-1]['questions'] = True
            modules[-1]['answers'] = db.execute("SELECT count(*) FROM event_cover_vote").fetchone()[0]
        if m == 'series':
            last = db.execute("SELECT value='1' FROM settings WHERE key='series.fallback'").fetchone()
            if not last:
                last = db.execute("SELECT json_extract(report,'$.fallback') FROM scene_review").fetchone()
            modules[-1]['fallback'] = bool(last and last[0])
        if m == 'nudity':
            if version == 1:
                modules[-1]['startingParameters'] = True
            try:
                from . import privacy_rounds
            except ImportError:
                import privacy_rounds
            saved = journal.rule(db, m)
            privacy = privacy_rounds.Privacy.read_rule(saved[1]) if saved else None
            modules[-1].update(privacy_rounds.summary(privacy or {}))
            modules[-1]['enabled'] = privacy is not None and bool(getattr(getattr(getattr(admin, 'store', None), 'uploads', None),
                                                  'screening', None))
        if m == 'documents':
            owner = getattr(admin, 'training_snapshots', {}).get(m)
            if owner:
                modules[-1]['unreadable'] = len(owner.failures)
            modules[-1]['ocr'] = bool(getattr(getattr(getattr(admin, 'store', None), 'uploads', None),
                                               'checking_documents', False))
    counts = {}
    if db.execute("SELECT 1 FROM sqlite_master WHERE name='upload_files'").fetchone():
        counts = dict(db.execute('SELECT status,count(*) FROM upload_files GROUP BY status'))
    jobs = dict(ready=counts.get('published', 0),
                waiting=sum(counts.get(k, 0) for k in ('similar', 'document', 'ready')),
                background=sum(counts.get(k, 0) for k in ('queued', 'processing')),
                failed=counts.get('error', 0))
    handlers = getattr(getattr(admin.store, 'uploads', None), 'processing_handlers', {}) if admin else None
    progress = processing.progress(db, handlers)
    try:
        from . import unreadable_files
    except ImportError:
        import unreadable_files
    jobs['fileErrors'] = unreadable_files.count(db)
    jobs['failed'] = jobs['fileErrors']
    jobs['failedJobs'] = progress.get('failed', 0)
    jobs['failed'] += jobs['failedJobs']
    if 'revision' in progress:
        jobs['revision'] = progress['revision']
    jobs['blocked'] = progress.get('blocked', 0)
    jobs['blockedModules'] = progress.get('blockedModules', [])
    retries = [n for n, in db.execute("""SELECT revision_retries FROM processing_job
        WHERE module='faces' AND state IN ('queued','working') AND revision_retries>0 ORDER BY id""")]
    if retries:
        jobs['faceRevisionRetries'] = retries
    return dict(modules=modules, jobs=jobs)



def should_continue(rounds, errors):
    return rounds < 5 and (len(errors) < 8 or sum(errors) > 1)


def follow_up(db, module, version, cards, imported=False):
    """Stop asking independently of the separate audit for automatic actions."""
    if pending(db, module):
        return ()
    last, count = previous_round(db, module)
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
        # Documents have a stricter stop. A short, accurate round should
        # not prompt another one, even if the general eight-answer target is unmet.
        if not should_continue(count, errors) or (module == 'documents' and sum(errors) <= 1):
            return ()
    answered = {p for raw, in db.execute("""SELECT q.subject FROM training_question q JOIN training_answer a
        ON a.question=q.id WHERE a.module=? AND a.undone IS NULL""", (module,))
                for p in json.loads(raw)['photos']}
    return cards if any(c.kind == 'border' and answered.isdisjoint(c.photos) for c in cards) else ()


@dataclass(frozen=True)
class Rescore:
    photos: tuple


def open_round(db, module, version, actor, cards):
    return save_round(db, module, version, actor, choose(db, module, cards))


def choose(db, module, cards):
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
    return chosen


def previous_round(db, module):
    return db.execute("""SELECT r.id,coalesce(json_extract(q.subject,'$.depth'),1)
        FROM training_round r JOIN training_question q ON r.id=q.round AND q.position=1
        WHERE r.module=? AND r.closed IS NOT NULL AND q.kind!='audit'
        ORDER BY r.id DESC LIMIT 1""", (module,)).fetchone() or (None, 0)


def save_round(db, module, version, actor, chosen, *, follow=False):
    if not chosen:
        return None
    depth = previous_round(db, module)[1] + 1 if follow else 1
    rid = db.execute('INSERT INTO training_round(module,version,created,admin) VALUES(?,?,?,?)',
                     (module, version, time.time(), actor)).lastrowid
    db.executemany('INSERT INTO training_question(round,position,kind,subject,score) VALUES(?,?,?,?,?)',
                   ((rid, i, kind, json.dumps(dict(c.subject(), depth=depth)), c.score) for i, (c, kind) in enumerate(chosen, 1)))
    return rid


def read(db, module, route, revision, actor):
    if route == 'round':
        result = current(db, module, revision)
        last = last_answer(db, module)
        can_back = bool(last and last[2] == actor)
        return dict(result, canBack=can_back, lastQuestion=last[1] if can_back else None)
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


def last_answer(db, module):
    return db.execute("""SELECT a.id,a.question,a.admin FROM training_answer a JOIN training_question q ON q.id=a.question
        JOIN training_round r ON q.round=r.id WHERE r.module=? AND r.closed IS NULL AND a.undone IS NULL
        ORDER BY a.id DESC LIMIT 1""", (module,)).fetchone()


def back(db, module, actor, question):
    last = last_answer(db, module)
    rows = pending(db, module)
    # Older pages submit the open card. Only the last author can undo, and
    # only their latest answer from this same open round is retracted.
    if not last or last[2] != actor or not rows or question not in (last[1], rows[0][0]):
        raise FileExistsError
    db.execute('UPDATE training_answer SET undone=? WHERE id=?', (time.time(), last[0]))


def preparation_state(db):
    # The source can offer any photo. Capture decision changes before it
    # begins, and separately check permanent deletions on the chosen ids.
    versions = db.execute("SELECT count(*),total(rev) FROM processing_input").fetchone()
    return versions, processing.event_inputs(db)


def prepare_more(admin, db, module):
    """Providers must only read. Sampling runs outside the write transaction."""
    provider = getattr(admin, 'training_sources', {}).get(module)
    if not provider:
        return ()
    offered = provider(db)
    if isinstance(offered, Rescore):
        return offered
    # Force even a lazy source and the whole sample before claiming a writer.
    return choose(db, module, list(offered))


def commit_more(db, module, version, actor, rev, prepared):
    if not isinstance(prepared, Rescore):
        photos = {p for card, _ in prepared for p in card.photos}
        if any(db.execute("SELECT 1 FROM admin_purged WHERE photo=?", (p,)).fetchone() for p in photos):
            raise FileExistsError
        return save_round(db, module, version, actor, prepared)
    if db.execute("""SELECT 1 FROM processing_job WHERE module=? AND (
                    (kind='run' AND state IN ('working','queued')) OR
                    (retry LIKE 'round:%' AND state IN ('working','queued','failed')))""", (module,)).fetchone():
        raise FileExistsError
    removed = {p for p, in db.execute('SELECT photo FROM admin_purged')}
    photos = [p for p in prepared.photos if p not in removed]
    if photos:
        processing.enqueue(db, 'rescore-all', module, f'round:{module}:{processing.epoch(db)}:{rev}', str(version), photos)
    return None


def replay(db, actor, retry, digest):
    receipt = db.execute('SELECT digest,response FROM training_receipt WHERE admin=? AND retry=?', (actor, retry)).fetchone()
    if receipt:
        if receipt[0] != digest:
            raise FileExistsError
        return json.loads(receipt[1])


def lock_decision(admin, db, module, action, actor, retry, digest, returning=()):
    provider = getattr(admin, 'training_snapshots', {}).get(module)
    undo = action.startswith('runs/') and action.endswith('/undo')
    if returning or (undo and module in filter_audit.FILTERS) or (provider and (undo or action in ('answer', 'restore'))):
        # The catalogue takes the upload mutex. Order all such reads before
        # the album writer and retry if a publisher committed in between.
        for _ in range(4):
            marker = db.execute('PRAGMA data_version').fetchone()
            rows = pending(db, module)
            closing = returning or undo or action == 'restore' or len(rows) == 1
            view = None
            if closing and replay(db, actor, retry, digest) is None:
                if provider:
                    view = provider.snapshot(db, returning)
                else:
                    # Administrators can still return a hold after disabling its worker.
                    from types import SimpleNamespace
                    view = SimpleNamespace(admin=admin, module=module, events=admin.store.events(),
                                           scope=set(), learn=None)
                    view.restore = lambda *args: filter_holds.restore(view, *args)
            db.execute('BEGIN IMMEDIATE')
            if db.execute('PRAGMA data_version').fetchone() == marker:
                return view
            db.rollback()
        raise FileExistsError
    db.execute('BEGIN IMMEDIATE')


def request(admin, db, route, post, data):
    module, _, action = route.partition('/')
    if module == 'faces' and faces_blocked(admin):
        raise FileExistsError
    if not route and not post:
        return 200, dashboard(db, admin, begin=True)
    returning = route == 'hidden/return' and post
    if returning:
        module = data.get('module')
        if module not in filter_audit.FILTERS:
            raise ValueError('Invalid request')
    if module not in CHOICES:
        raise LookupError('Not found')
    state = 'SELECT revision,version FROM training_module WHERE module=?'
    if not post:
        db.execute('BEGIN')
        rev, _ = db.execute(state, (module,)).fetchone()
        return 200, read(db, module, action, rev, admin.actor.name)
    actor, retry = admin.actor.name, data.get('retry')
    if not isinstance(retry, str) or not re.fullmatch('[a-zA-Z0-9._:-]{1,128}', retry) or type(data.get('revision')) is not int:
        raise ValueError('Invalid request')
    digest = hashlib.sha256(json.dumps([route, data], sort_keys=True).encode()).hexdigest()
    preparing = action in ('more', 'audit')
    if preparing:
        # A concurrent duplicate can win while preparing. Recheck its receipt
        # first under the lock, even if the module revision has advanced.
        stamp = processing.epoch(db)
        before = db.execute(state, (module,)).fetchone()
        if (stamp and before[0] == data['revision'] and not pending(db, module)
                and replay(db, actor, retry, digest) is None):
            decisions = preparation_state(db)
            prepared = (filter_audit.prepare(admin, db, module) if action == 'audit'
                        else prepare_more(admin, db, module))
        else:
            stamp = None
    if returning:
        photos = data.get('photos')
        if (not isinstance(photos, list) or not 1 <= len(photos) <= 96
                or not all(isinstance(p, str) for p in photos) or len(photos) != len(set(photos))):
            raise ValueError('Invalid photo list')
    view = lock_decision(admin, db, module, action, actor, retry, digest, photos if returning else ())
    previous = replay(db, actor, retry, digest)
    if previous is not None:
        return 200, previous
    rev, version = db.execute(state, (module,)).fetchone()
    if preparing and (not stamp or stamp != processing.epoch(db) or before != (rev, version)
                      or decisions != preparation_state(db)):
        raise FileExistsError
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
        result.update(filter_holds.release(admin, db, module, photos, actor, view))
    elif action == 'toggle':
        enabled = data.get('enabled')
        result.update(enabled=enabled, run=filter_audit.toggle(db, module, admin, actor, enabled))
    elif action == 'audit':
        if pending(db, module):
            raise FileExistsError
        result['round'] = filter_audit.start(db, module, version, actor, prepared)
    elif action == 'more':
        if pending(db, module):
            raise FileExistsError
        result['round'] = commit_more(db, module, version, actor, rev, prepared)
        if not result['round']:
            result['running'] = bool(db.execute("""SELECT 1 FROM processing_job WHERE module=?
                AND state IN ('queued','working') AND retry LIKE 'round:%'""", (module,)).fetchone())
    elif action == 'answer':
        row = current(db, module, rev)
        rid = row['round']
        result['closed'] = answer(db, module, rev, version, actor, data)
        if result['closed'] and row['question']['kind'] == 'audit':
            if view:
                view.decide(db, rid, actor, audit=True)
            result['run'] = filter_audit.close(db, module, rid, actor, admin)
        elif result['closed']:
            decision = view.decide if view else getattr(admin, 'training_decisions', {}).get(module)
            if decision:
                decision(db, rid, actor)
            result['run'] = journal.recalculate(admin, db, module, view=view)
    elif action == 'restore':
        if pending(db, module):
            raise FileExistsError
        if type(data.get('version')) is not int:
            raise ValueError('Invalid request')
        result['run'] = journal.recalculate(admin, db, module, data['version'], view=view)
    elif re.fullmatch(r'runs/[1-9][0-9]{0,17}/undo', action):
        result.update(journal.undo(admin, db, module, int(action.split('/')[1]), actor, view=view))
    elif action == 'back':
        back(db, module, actor, question)
    else:
        raise LookupError('Not found')
    db.execute('UPDATE training_module SET revision=revision+1 WHERE module=?', (module,))
    processing.save_receipt(db, actor, retry, digest, result)
    return 200, result


def preview(admin, db, photo):
    for module in CHOICES:
        if module == 'faces' and faces_blocked(admin):
            continue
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
