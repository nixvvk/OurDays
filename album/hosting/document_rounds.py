"""Document rounds. A worker scores one picture at a time outside the album write lock."""
from contextlib import closing
from copy import copy
from datetime import datetime, timezone
import json
import time
import subprocess

from PIL import Image

try:
    from . import document_scores as scores, filter_holds, processing, screening, training, training_journal as journal, uploads
except ImportError:
    import document_scores as scores, filter_holds, processing, screening, training, training_journal as journal, uploads


class Documents:
    job_kinds = ('index-new', 'rescore-all', 'run')
    module = 'documents'
    allow = 'ordinary'
    review_kind = 'document'

    def group(self, values, rule):
        return ''
    portion = 1
    run_portion = processing.LIMIT  # Rule passes read cached numbers without opening images.

    def __init__(self, admin):
        self.admin = admin
        self.store = admin.store
        self.uploads = getattr(admin.store, 'uploads', None)
        self.job = None
        self.failures = set()
        self._id_tried = set()
        self.cache = scores.Cache(self.store.db)
        for group, method in [('snapshots', self), ('sources', self.request), ('learners', self.learn),
                              ('targets', self.targets), ('decisions', self.decide), ('candidates', self.audit_pool),
                              ('restore', self.restore)]:
            vars(admin).setdefault('training_'+group, {})[self.module] = method

    @property
    def ocr(self):
        return bool(self.uploads and self.uploads.document_reader)

    @property
    def model(self):
        vision = ':vision1' if self.uploads and self.uploads.screening else ''
        return 'v1:' + (self.uploads.languages + ':' + self.uploads.reader_version if self.ocr else 'no-ocr') + vision

    def eligible(self, db):
        own = {p for p, in db.execute('SELECT photo FROM photo_hold WHERE reason=? AND released IS NULL',
                                     (self.module,))}
        self.admin.hidden_ids()
        return own | self.admin.live_stills | self.waiting(db).keys()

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
        saved = journal.rule(db, self.module)
        rule = scores.compatible(saved[1], self.model) if saved else {}
        # `waiting` has just checked the status and the privacy of all of them. Asking again for each file, with a
        # connection of its own, took two seconds for 2,000 documents each time the page opened.
        evidence = self.cached(list(waiting), {}, held=True) if waiting else {}
        return {p[7:] for p, values in evidence.items()
                if not any(values.get(k) for k in ('mrz', 'bank', 'identity'))
                and (waiting[p][1] == 'ordinary' or
                     (rule and not waiting[p][1] and scores.verdict(values, rule) == 'clear'))}

    def decide_waiting(self, db, photo, answer):
        db.execute('''UPDATE upload_files SET payload=json_set(payload,'$.documentReview',?)
                      WHERE id=? AND status='document' ''', (answer, photo[7:]))


    @property
    def has_id_head(self):
        return bool(self.uploads and screening.has_id_head(self.uploads.screening))

    @property
    def has_extra_head(self):
        return self.has_id_head

    def _needs_id_refresh(self, photo, values, model):
        return (self.has_id_head and 'id_card' not in values and not values.get('id_checked')
                and (photo, model) not in self._id_tried)

    def _needs_refresh(self, photo, values, model):
        return self._needs_id_refresh(photo, values, model)

    def _mark_checked(self, photo, values, model, had_head):
        if had_head and 'id_card' not in values:
            values['id_checked'] = 1
            self._id_tried.add((photo, model))

    def request(self, db):
        ids = self.eligible(db)
        cached = self.cached(list(ids))
        missing = ids - cached.keys()
        if self.has_extra_head:
            # Refresh waiting uploads that lack the new head, at most once per photo and reader.
            missing |= {p for p in self.waiting(db) if p in cached and self._needs_refresh(p, cached[p], self.model)}
        # A warm round still needs one sampling job, including the usual
        # stale-input and failed-job checks. It need not lease every cache hit.
        return training.Rescore(tuple(sorted(missing)) or tuple(sorted(ids)[:1]))

    def snapshot(self, db, extra=()):
        # A request-local copy. Never replace the worker's catalogue, or a
        # concurrent administrator's inputs, while waiting for the writer.
        view = copy(self)
        view.reader_id = self.model
        view.events = self.store.events()
        view.index = self.admin.review_index(view.events)
        view.scope = self.eligible(db)
        ids = {p for p, in db.execute("""SELECT coalesce(a.signal,json_extract(q.subject,'$.photos[0]'))
            FROM training_answer a LEFT JOIN training_question q ON a.question=q.id
            WHERE a.module=? AND a.undone IS NULL AND a.answer!='unsure'""", (self.module,))}
        ids.update(json.loads(row[3])['photos'][0] for row in training.pending(db, self.module))
        ids.update(extra)
        view.evidence = self.cached(list(ids), view.index)
        if self.model != view.reader_id:
            raise FileExistsError
        return view

    def targets(self, db):
        return self.scope if hasattr(self, 'scope') else self.eligible(db)

    def extract(self, path, original):
        def read(p, features):
            try:
                uploads.ocr(p, self.uploads.languages, features=features)
            except (OSError, ValueError, subprocess.SubprocessError):
                self.uploads.reader_failed = True
                raise
            self.uploads.reader_failed = False
        def visual(p):
            gate = self.uploads.screening
            if getattr(gate, 'supports_id', False):
                values = gate.exchange(p, include_id=True)
                if not isinstance(values, tuple) or len(values) != 2:
                    raise ValueError('Invalid reply')
                scores_map, id_card = values
                if not isinstance(scores_map, dict):
                    raise ValueError('Invalid reply')
                return {**scores_map, **({'id_card': id_card} if id_card is not None else {})}
            values = gate.exchange(p)
            if not isinstance(values, dict):
                raise ValueError('Invalid reply')
            return values
        return scores.extract(path, original, read if self.ocr else None,
                              visual if self.uploads and self.uploads.screening else None)

    def admit(self, features):
        with closing(self.store.connect()) as db:
            saved = journal.rule(db, self.module)
        rule = scores.compatible(saved[1], self.model) if saved else {}
        # Version 1 is the built-in rule, including fallback on invalid state.
        return (saved[0] if rule else 1), scores.verdict(features, rule)

    def observation(self, path):
        return self.model, scores.stamp(path)

    def remember(self, ident, features, observed):
        path = self.uploads.root/'images'/f'{ident}-full.jpg'
        source = self.uploads.scoring_original(ident)
        stamp = scores.stamp(path, source)
        if observed == self.observation(path):
            self.cache.write('upload-'+ident, self.module, observed[0], stamp, features)

    def paths(self, photo, entry, held=False):
        """The files of a photo. `held`: the caller has read from the database that this upload waits as a document."""
        path = (self.admin.file_of(entry, 'full') if entry is not None else
                self.uploads.media(photo[7:], 'full') if held else
                self.uploads.upload_media(photo[7:], 'full', admin=True, held=True))
        original = None
        if self.uploads and photo.startswith('upload-'):
            original = self.uploads.scoring_original(photo[7:])
        return path, original

    def cached(self, ids=None, index=None, *, classify=None, held=False):
        # Share the worker's snapshot within a batch. Learners can run on a
        # different thread and must take their own view of the catalogue.
        def current(photo):
            nonlocal index
            if index is None:
                index = self.admin.review_index()
            item = index.get(photo)
            if item and item[0].get('deleted'):
                return None
            if not item and not (self.uploads and photo.startswith('upload-')):
                return None
            try:
                return scores.stamps(*self.paths(photo, item[1] if item else None, held))
            except (OSError, LookupError):
                return None
        return self.cache.all(self.module, self.model, ids, current=current, classify=classify)

    def score(self, photo, entry):
        model = self.model
        errors = (OSError, LookupError, ValueError, SyntaxError, Image.DecompressionBombError,
                  subprocess.SubprocessError)
        try:
            path, original = self.paths(photo, entry)
            mark, former = scores.stamps(path, original)
        except FileExistsError:
            raise
        except errors:
            self.failures.add(photo)
            return
        existing = self.cache.read(photo, self.module, model, mark, former)
        refresh = existing is not None and entry is None and self._needs_refresh(photo, existing, model)
        if existing is None or refresh:
            try:
                had_head = self.has_extra_head
                values = self.extract(path, original)
                if mark != scores.stamp(*self.paths(photo, entry)) or model != self.model:
                    raise FileExistsError
            except FileExistsError:
                raise
            except errors:
                self.failures.add(photo)
                return
            self._mark_checked(photo, values, model, had_head)
            self.cache.write(photo, self.module, model, mark, values)
        self.failures.discard(photo)

    def learn(self, db, prior):
        rows = db.execute("""SELECT coalesce(a.signal,json_extract(q.subject,'$.photos[0]')),a.answer
            FROM training_answer a LEFT JOIN training_question q ON a.question=q.id
            WHERE a.module=? AND a.undone IS NULL AND a.sample_role!='audit' AND a.answer!='unsure' ORDER BY a.id""", (self.module,))
        labels = list(rows)
        values = self.evidence if hasattr(self, 'evidence') else self.cached([p for p, _ in labels])
        fitted = scores.fit((values[p], answer) for p, answer in labels if p in values)
        return dict(fitted, model=getattr(self, 'reader_id', self.model)) if fitted else prior

    def decide(self, db, rid, actor, *, audit=False):
        # Apply the whole round together so Back never releases or hides anything.
        events, index = self.events, self.index
        keep, hide = set(), set()
        waiting = self.waiting(db)
        stamp = datetime.now(timezone.utc).isoformat()
        for photo, answer, held, key in db.execute("""SELECT json_extract(q.subject,'$.photos[0]'),a.answer,
                json_extract(q.subject,'$.held'),a.id
                FROM training_question q JOIN training_answer a ON a.question=q.id
                WHERE q.round=? AND a.undone IS NULL AND a.answer!='unsure'""", (rid,)):
            if audit and (answer == self.allow or photo not in self.scope):
                continue  # Verification never clears a hold or overrides a withdrawal.
            if held or photo in waiting:
                # A decision belongs to the held copy. A later placement or
                # dismissal wins, and undoing it can make the card eligible again.
                if photo not in waiting:
                    db.execute('UPDATE training_answer SET undone=? WHERE id=?', (time.time(), key))
                    continue
                self.decide_waiting(db, photo, answer)
                db.execute('INSERT INTO admin_log(at,action,photo,event,kind,admin) VALUES(?,?,?,?,?,?)',
                           (stamp, 'review-upload', photo, '', self.module, actor))
            elif photo in index and not index[photo][0].get('deleted'):
                (keep if answer == self.allow else hide).add(photo)
        _, back, _ = self.admin.decide_holds(db, events, self.module, hide, keep, actor)
        kind = self.review_kind
        for photo in keep | hide:
            before = index[photo][2]
            after = photo in hide or (before and photo not in back)
            if after and photo in keep:
                self.scope.discard(photo)
            journal.record(db, self.module, 'hold', photo, 'decision', before, after, admin=actor)
            db.execute("""UPDATE review_items SET state=?,decided_at=?,admin=?
                WHERE kind=? AND photo=? AND state='open'""",
                ('hidden' if photo in hide else 'kept', stamp, actor, kind, photo))
            db.execute('INSERT INTO admin_log(at,action,photo,event,kind,admin) VALUES(?,?,?,?,?,?)',
                (stamp, 'review-hide' if photo in hide else 'review-keep', photo, index[photo][0]['id'], kind, actor))

    def rating(self, values, rule):
        score = max(scores.probabilities(values, rule))
        decision = scores.verdict(values, rule)
        kind = {'question': 'border', 'clear': 'sure-no'}.get(decision, 'sure-yes')
        return kind, score

    def ask_waiting(self, kind):
        return kind == 'border'

    def read_rule(self, raw):
        return scores.compatible(raw, self.model)

    def restore(self, db, kind, key, current, previous):
        return filter_holds.restore(self, db, kind, key, current, previous)

    def auto_kind(self, values, rule):
        decision = scores.verdict(values, rule)
        return decision if decision in ('document', 'screenshot') else None

    def audit_pool(self, db):
        """Use visible, scored photos only. Any answered sibling blocks its repeat group."""
        saved = journal.rule(db, self.module)
        current = self.read_rule(saved[1]) if saved else None
        if current is None or (not current and saved[1] != '{}'):
            return {}, set()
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
        def classify(p, values):
            if p in self.admin.live_stills and scene(p) not in seen:
                return self.auto_kind(values, current)
        return {p: (kind, scene(p)) for p, kind in self.cached(classify=classify).items()}, seen

    def candidates(self, db, ids=None):
        version, raw = journal.rule(db, self.module)
        rule = self.read_rule(raw)
        if rule is None:
            return version, []
        allowed = self.eligible(db)
        groups = self.admin.active_stacks(db)
        stacks = {p: key for group in groups.values() for key, (cover, rest) in group.items()
                  for p in [cover, *rest]}
        cards = []
        waiting = self.waiting(db)
        for p, values in self.cached(ids,self.index).items():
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
                                       group=self.group(values, rule), held=p in waiting))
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
                self.score(p, None)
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
            chosen = training.choose(db, self.module, cards) if cards else ()
        self.index = None

        def apply(db):
            if change:
                change(db)
            if part.kind == 'run':
                journal.complete(db, int(part.retry.removeprefix('run:')))
            if version and version == journal.rule(db, self.module)[0] and not training.pending(db, self.module):
                if training.save_round(db, self.module, version, '', chosen, follow=part.kind == 'run'):
                    db.execute('UPDATE training_module SET revision=revision+1 WHERE module=?', (self.module,))
        return apply
