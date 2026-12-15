"""Document rounds. A worker scores one picture at a time outside the album write lock."""
from contextlib import closing
import json

try:
    from . import document_scores as scores, filter_holds, processing, training, training_journal as journal, uploads
except ImportError:
    import document_scores as scores, filter_holds, processing, training, training_journal as journal, uploads


class Documents:
    module = 'documents'
    allow = 'ordinary'
    review_kind = 'document'

    def group(self, values, rule):
        return ''
    portion = 1

    def __init__(self, admin):
        self.admin = admin
        self.store = admin.store
        self.uploads = getattr(admin.store, 'uploads', None)
        self.job = None
        self.cache = scores.Cache(self.store.db)
        for group, method in [('sources', self.request), ('learners', self.learn),
                              ('targets', self.targets), ('decisions', self.decide), ('candidates', self.audit_pool),
                              ('restore', self.restore)]:
            vars(admin).setdefault('training_'+group, {})[self.module] = method

    @property
    def ocr(self):
        return bool(self.uploads and self.uploads.checking_documents)

    @property
    def model(self):
        vision = ':vision1' if self.uploads and self.uploads.screening else ''
        return 'v1:' + (self.uploads.languages if self.ocr else 'no-ocr') + vision

    def eligible(self, db):
        own = {p for p, in db.execute('SELECT photo FROM photo_hold WHERE reason=? AND released IS NULL',
                                     (self.module,))}
        self.admin.hidden_ids()
        return own | self.admin.live_photos | self.waiting(db).keys()

    def waiting(self, db):
        if not self.uploads:
            return {}
        # A combined hold reaches the privacy questions first. Removing the
        # screening helper must never release previously flagged pictures.
        return {'upload-'+i: (batch, answer) for i, batch, answer in db.execute('''
            SELECT id,batch,json_extract(payload,'$.documentReview') FROM upload_files
            WHERE status='document' AND coalesce(json_extract(payload,'$.privacy'),?)='clear'
        ''', ('unavailable' if self.uploads.screening else 'clear',))}

    def ordinary(self, db):
        waiting = self.waiting(db)
        result = {p[7:] for p, (_, answer) in waiting.items() if answer == 'ordinary'}
        version, raw = journal.rule(db, self.module)
        rule = json.loads(raw)
        if version > 1 and rule.get('count') and waiting:
            evidence = self.cache.all(self.module, self.model, list(waiting))
            result.update(p[7:] for p, values in evidence.items()
                          if not waiting[p][1] and scores.verdict(values, rule) == 'clear')
        return result

    def decide_waiting(self, db, photo, answer):
        db.execute('''UPDATE upload_files SET payload=json_set(payload,'$.documentReview',?)
                      WHERE id=? AND status='document' ''', (answer, photo[7:]))


    def request(self, db):
        if db.execute("""SELECT 1 FROM processing_job WHERE module=? AND state IN ('working','queued')
                          AND (kind='run' OR retry LIKE 'round:%')""", (self.module,)).fetchone():
            raise FileExistsError
        photos = self.eligible(db)
        if photos:
            rev, version = db.execute('SELECT revision,version FROM training_module WHERE module=?',
                                      (self.module,)).fetchone()
            processing.enqueue(db, 'rescore-all', self.module, f'round:{self.module}:{rev}', str(version), photos)
        return ()

    def targets(self, db):
        return self.eligible(db)

    def extract(self, path, original):
        def read(p, features):
            uploads.ocr(p, self.uploads.languages, features=features)
        def visual(p):
            values = self.uploads.screening.exchange(p)
            if not isinstance(values, dict):
                raise ValueError('Invalid reply')
            return values
        return scores.extract(path, original, read if self.ocr else None,
                              visual if self.uploads and self.uploads.screening else None)

    def admit(self, features):
        with closing(self.store.connect()) as db:
            rule = json.loads(journal.rule(db, self.module)[1])
        return scores.verdict(features, rule)

    def remember(self, ident, features):
        path = self.uploads.root/'images'/f'{ident}-full.jpg'
        source = self.uploads.original(ident)
        self.cache.write('upload-'+ident, self.module, self.model, scores.stamp(path, source), features)

    def score(self, photo, entry):
        path = (self.admin.file_of(entry, 'full') if entry is not None else
                self.uploads.upload_media(photo[7:], 'full', admin=True, held=True))
        original = None
        if self.uploads and photo.startswith('upload-'):
            original = self.uploads.original(photo[7:])
            if original and (original.is_symlink() or not original.is_file()):
                original = None
        mark = scores.stamp(path, original)
        model = self.model
        if self.cache.read(photo, self.module, model, mark) is None:
            values = self.extract(path, original)
            if mark != scores.stamp(path, original) or model != self.model:
                raise FileExistsError
            self.cache.write(photo, self.module, model, mark, values)

    def learn(self, db, prior):
        rows = db.execute("""SELECT coalesce(a.signal,json_extract(q.subject,'$.photos[0]')),a.answer
            FROM training_answer a LEFT JOIN training_question q ON a.question=q.id
            WHERE a.module=? AND a.undone IS NULL AND a.sample_role!='audit' AND a.answer!='unsure' ORDER BY a.id""", (self.module,))
        labels = list(rows)
        values = self.cache.all(self.module, self.model, [p for p, _ in labels])
        return scores.fit((values[p], answer) for p, answer in labels if p in values) or prior

    def decide(self, db, rid, actor):
        # Apply the whole round together so Back never releases or hides anything.
        events = self.store.events()
        index = self.admin.review_index(events)
        keep, hide = set(), set()
        waiting = self.waiting(db)
        for photo, answer in db.execute("""SELECT json_extract(q.subject,'$.photos[0]'),a.answer
                FROM training_question q JOIN training_answer a ON a.question=q.id
                WHERE q.round=? AND a.undone IS NULL AND a.answer!='unsure'""", (rid,)):
            if photo in waiting:
                self.decide_waiting(db, photo, answer)
            elif photo in index and not index[photo][0].get('deleted'):
                (keep if answer == self.allow else hide).add(photo)
        self.admin.decide_holds(db, events, self.module, hide, keep, actor)
        for photo in keep | hide:
            journal.record(db, self.module, 'hold', photo, 'decision', index[photo][2], photo in hide, admin=actor)
            db.execute("UPDATE review_items SET state=? WHERE kind=? AND photo=? AND state='open'",
                       ('hidden' if photo in hide else 'kept', self.review_kind, photo))

    def rating(self, values, rule):
        score = max(scores.probabilities(values, rule))
        decision = scores.verdict(values, rule)
        kind = {'question': 'border', 'clear': 'sure-no'}.get(decision, 'sure-yes')
        return kind, score

    def ask_waiting(self, kind):
        return kind == 'border'

    def restore(self, db, kind, key, current, previous):
        return filter_holds.restore(self, db, kind, key, current, previous)

    def auto_kind(self, values, rule):
        decision = scores.verdict(values, rule)
        return decision if decision in ('document', 'screenshot') else None

    def audit_pool(self, db):
        """Use visible, scored photos only. Any answered sibling blocks its repeat group."""
        current = json.loads(journal.rule(db, self.module)[1])
        self.admin.hidden_ids()
        groups = self.admin.active_stacks(db)
        stacks = {p: 'stack:'+str(key) for group in groups.values() for key, (cover, rest) in group.items()
                  for p in [cover, *rest]}
        def scene(p):
            return stacks.get(p, 'file:'+p)
        seen = {scene(p) for p, in db.execute("""SELECT coalesce(a.signal,json_extract(q.subject,'$.photos[0]'))
            FROM training_answer a LEFT JOIN training_question q ON q.id=a.question
            WHERE a.module=? AND a.undone IS NULL""", (self.module,)) if p}
        seen.update(scene(p) for p, in db.execute(
            "SELECT photo FROM review_items WHERE kind=? AND state!='open'", (self.review_kind,)))
        seen.update(scene(p) for p, in db.execute('SELECT photo FROM photo_hold WHERE reason=?', (self.module,)))
        pool = {}
        for photo, values in self.cache.all(self.module, self.model).items():
            if photo in self.admin.live_photos:
                kind = self.auto_kind(values, current)
                if kind:
                    pool[photo] = (kind, scene(photo))
        return pool, seen

    def candidates(self, db, ids=None):
        version, raw = journal.rule(db, self.module)
        rule = json.loads(raw)
        allowed = self.eligible(db)
        groups = self.admin.active_stacks(db)
        stacks = {p: key for group in groups.values() for key, (cover, rest) in group.items()
                  for p in [cover, *rest]}
        cards = []
        waiting = self.waiting(db)
        for p, values in self.cache.all(self.module, self.model, ids).items():
            if p not in allowed:
                continue
            kind, score = self.rating(values, rule)
            if p in waiting:
                if waiting[p][1] or not self.ask_waiting(kind):
                    continue
                event = 'batch:'+waiting[p][0]
            elif p in self.index and not self.index[p][0].get('deleted'):
                event = self.index[p][0]['id']
            else:
                continue
            if self.module == 'nudity' and p in waiting:
                kind = 'border'
            cards.append(training.Card((p,), kind, score, event, stacks.get(p, ''),
                                       group=self.group(values, rule)))
        return version, cards

    def __call__(self, part):
        if self.job != (part.epoch, part.job):
            self.index = self.admin.review_index()
            with closing(self.store.connect()) as db:
                self.held = self.waiting(db)
            self.job = part.epoch, part.job
        for p in part.photos:
            if part.kind == 'run':
                # Rule changes use saved evidence only. A cache rebuild has its own job.
                continue
            item = self.index.get(p)
            if item and not item[0].get('deleted'):
                self.score(p, item[1])
            elif p in self.held:
                try:
                    self.score(p, None)
                except LookupError:
                    pass  # The upload was already decided in Sort imports.
        change = filter_holds.prepare(self, part)
        if not part.last:
            return change or (lambda db: None)
        self.job = None
        with closing(self.store.connect()) as db:
            version, cards = None, ()
            if part.retry.startswith('round:'):
                version, cards = self.candidates(db)
            elif part.kind in ('index-new', 'run') and not training.pending(db, self.module):
                imported = part.kind == 'index-new'
                ids = [p for p, in db.execute('SELECT photo FROM processing_item WHERE job=?',
                                               (part.job,))] if imported else None
                version, pool = self.candidates(db, ids)
                cards = training.follow_up(db, self.module, version, pool, imported)
        self.index = None

        def apply(db):
            if change:
                change(db)
            if part.kind == 'run':
                journal.complete(db, int(part.retry.removeprefix('run:')))
            if version and version == journal.rule(db, self.module)[0] and not training.pending(db, self.module):
                if training.open_round(db, self.module, version, '', cards):
                    db.execute('UPDATE training_module SET revision=revision+1 WHERE module=?', (self.module,))
        return apply
