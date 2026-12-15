"""Document rounds. A worker scores one picture at a time outside the album write lock."""
from contextlib import closing
import json

try:
    from . import document_scores as scores, processing, training, training_journal as journal, uploads
except ImportError:
    import document_scores as scores, processing, training, training_journal as journal, uploads


class Documents:
    job_kinds = ('index-new', 'rescore-all', 'run')
    module = 'documents'
    portion = 1
    run_portion = processing.LIMIT  # Rule passes read cached numbers without opening images.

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
        return 'v1:' + (self.uploads.languages if self.ocr else 'no-ocr')

    def eligible(self, db):
        own = {p for p, in db.execute('SELECT photo FROM photo_hold WHERE reason=? AND released IS NULL',
                                     (self.module,))}
        self.admin.hidden_ids()
        return own | self.admin.live_photos

    def request(self, db):
        return training.Rescore(tuple(self.eligible(db)))

    def targets(self, db):
        return self.eligible(db)

    def extract(self, path, original):
        def read(p, features):
            uploads.ocr(p, self.uploads.languages, features=features)
        return scores.extract(path, original, read if self.ocr else None)

    def paths(self, photo, entry):
        path = self.admin.file_of(entry, 'full')
        original = None
        if self.uploads and photo.startswith('upload-'):
            original = self.uploads.original(photo[7:])
            if original and (original.is_symlink() or not original.is_file()):
                original = None
        return path, original

    def cached(self, ids=None, index=None):
        # Share the worker's snapshot within a batch. Learners can run on a
        # different thread and must take their own view of the catalogue.
        def current(photo):
            nonlocal index
            if index is None:
                index = self.admin.review_index()
            item = index.get(photo)
            if not item or item[0].get('deleted'):
                return None
            try:
                return scores.stamp(*self.paths(photo, item[1]))
            except (OSError, LookupError):
                return None
        return self.cache.all(self.module, self.model, ids, current=current)

    def score(self, photo, entry):
        path, original = self.paths(photo, entry)
        mark = scores.stamp(path, original)
        model = self.model
        if self.cache.read(photo, self.module, model, mark) is None:
            values = self.extract(path, original)
            if mark != scores.stamp(*self.paths(photo, entry)) or model != self.model:
                raise FileExistsError
            self.cache.write(photo, self.module, model, mark, values)

    def learn(self, db, prior):
        rows = db.execute("""SELECT json_extract(q.subject,'$.photos[0]'),a.answer
            FROM training_answer a JOIN training_question q ON a.question=q.id
            WHERE a.module=? AND a.undone IS NULL AND a.answer!='unsure' ORDER BY a.id""", (self.module,))
        labels = list(rows)
        values = self.cached([p for p, _ in labels])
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
        for p, values in self.cached(index=self.index).items():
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
            chosen = training.choose(db, self.module, cards) if cards else ()
        self.index = None

        def apply(db):
            if part.kind == 'run':
                journal.complete(db, int(part.retry.removeprefix('run:')))
            if version and version == journal.rule(db, self.module)[0] and not training.pending(db, self.module):
                if training.save_round(db, self.module, version, '', chosen):
                    db.execute('UPDATE training_module SET revision=revision+1 WHERE module=?', (self.module,))
        return apply
