"""Document rounds. A worker scores one picture at a time outside the album write lock."""
from contextlib import closing
import json

try:
    from . import document_scores as scores, processing, training, training_journal as journal, uploads
except ImportError:
    import document_scores as scores, processing, training, training_journal as journal, uploads


class Documents:
    module = 'documents'
    portion = 1

    def __init__(self, admin):
        self.admin = admin
        self.store = admin.store
        self.uploads = getattr(admin.store, 'uploads', None)
        self.job = None
        self.cache = scores.Cache(self.store.db)
        for group, method in [('sources', self.request), ('learners', self.learn),
                              ('targets', self.targets), ('decisions', self.decide)]:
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
        return own | self.admin.live_photos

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
        path = self.admin.file_of(entry, 'full')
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
        rows = db.execute("""SELECT json_extract(q.subject,'$.photos[0]'),a.answer
            FROM training_answer a JOIN training_question q ON a.question=q.id
            WHERE a.module=? AND a.undone IS NULL AND a.answer!='unsure' ORDER BY a.id""", (self.module,))
        labels = list(rows)
        values = self.cache.all(self.module, self.model, [p for p, _ in labels])
        return scores.fit((values[p], answer) for p, answer in labels if p in values) or prior

    def decide(self, db, rid, actor):
        # Apply the whole round together so Back never releases or hides anything.
        events = self.store.events()
        index = self.admin.review_index(events)
        keep, hide = set(), set()
        for photo, answer in db.execute("""SELECT json_extract(q.subject,'$.photos[0]'),a.answer
                FROM training_question q JOIN training_answer a ON a.question=q.id
                WHERE q.round=? AND a.undone IS NULL AND a.answer!='unsure'""", (rid,)):
            if photo in index and not index[photo][0].get('deleted'):
                (keep if answer == 'ordinary' else hide).add(photo)
        self.admin.decide_holds(db, events, self.module, hide, keep, actor)
        for photo in keep | hide:
            journal.record(db, self.module, 'hold', photo, 'decision', index[photo][2], photo in hide, admin=actor)
            db.execute("UPDATE review_items SET state=? WHERE kind='document' AND photo=? AND state='open'",
                       ('hidden' if photo in hide else 'kept', photo))

    def candidates(self, db):
        version, raw = journal.rule(db, self.module)
        rule = json.loads(raw)
        allowed = self.eligible(db)
        groups = self.admin.active_stacks(db)
        stacks = {p: key for group in groups.values() for key, (cover, rest) in group.items()
                  for p in [cover, *rest]}
        cards = []
        for p, values in self.cache.all(self.module, self.model).items():
            if p not in allowed or p not in self.index or self.index[p][0].get('deleted'):
                continue
            score = max(scores.probabilities(values, rule))
            kind = 'sure-yes' if score >= .8 else 'border' if score >= .2 else 'sure-no'
            cards.append(training.Card((p,), kind, score, self.index[p][0]['id'], stacks.get(p, '')))
        return version, cards

    def __call__(self, part):
        if self.job != (part.epoch, part.job):
            self.index = self.admin.review_index() if part.kind != 'run' else {}
            self.job = part.epoch, part.job
        for p in part.photos:
            if part.kind == 'run':
                # Rule changes use saved evidence only. A cache rebuild has its own job.
                continue
            item = self.index.get(p)
            if item and not item[0].get('deleted'):
                self.score(p, item[1])
        if not part.last:
            return lambda db: None
        self.job = None
        with closing(self.store.connect()) as db:
            version, cards = self.candidates(db) if part.retry.startswith('round:') else (None, ())
        self.index = None

        def apply(db):
            if part.kind == 'run':
                journal.complete(db, int(part.retry.removeprefix('run:')))
            if version and version == journal.rule(db, self.module)[0] and not training.pending(db, self.module):
                if training.open_round(db, self.module, version, '', cards):
                    db.execute('UPDATE training_module SET revision=revision+1 WHERE module=?', (self.module,))
        return apply
