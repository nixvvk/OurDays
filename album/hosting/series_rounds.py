"""Short, diverse series rounds using existing private fingerprints."""
from contextlib import closing
from collections import Counter
from copy import copy
import hashlib
import json
import time

try:
    from . import processing, series_choices, stills, training, uploads, training_journal as journal
except ImportError:
    import processing, series_choices, stills, training, uploads, training_journal as journal


def signal(admin, db, stack, event, photos, answer, cover=None, *, view, choice=None):
    """The stack operation itself is the signal. General photo hides never call this."""
    if not getattr(admin.store, 'uploads', None):
        return
    if answer == 'cover':
        # Replacing a favourite is one evolving preference for this stack.
        db.execute("""UPDATE training_answer SET undone=? WHERE module='series' AND answer='cover'
                   AND undone IS NULL AND json_valid(signal) AND json_extract(signal,'$.stack')=?""",
                   (time.time(), stack))
        auto = db.execute('SELECT picked FROM photo_stacks WHERE id=?',(stack,)).fetchone()
        if auto and auto[0] == cover:
            db.execute("UPDATE training_module SET revision=revision+1 WHERE module='series'")
            return
    key = json.dumps(dict(stack=stack, event=event, photos=photos, cover=cover, choice=choice))
    who = getattr(admin.actor, 'name', '') or ''
    log = db.execute('SELECT max(id) FROM admin_log').fetchone()[0]
    journal.signal(admin, db, 'series', key, answer, who, 'stack-'+str(log), view=view)


def cover_examples(db):
    # Repeated changes to one stack express one current preference.
    examples = {}
    cutoff = db.execute('''SELECT coalesce(json_extract(r.rule,'$.coverAnswer'),0)
          FROM training_module m JOIN training_rule r ON m.module=r.module AND m.version=r.version
          WHERE m.module='series' AND r.source='restore' ''').fetchone()
    for raw, in db.execute("""SELECT signal FROM training_answer WHERE module='series' AND signal IS NOT NULL
                              AND answer='cover' AND undone IS NULL AND json_valid(signal)
                              AND (? IS NULL OR id<=?) ORDER BY id""",
                            cutoff*2 if cutoff else (None,None)):
        example = json.loads(raw)
        if isinstance(example, dict) and example.get('cover') in example.get('photos', []):
            examples[example['stack']] = example
    return list(examples.values())


def preference(examples, quality, boxes):
    """Use a preference only when it picks more covers on untouched events."""
    default = (0., 0., 0.)
    events = sorted({e['event'] for e in examples}, key=lambda k: hashlib.sha256(k.encode()).digest())
    reserved = set(events[:len(events)//5])
    check = [e for e in examples if e['event'] in reserved]
    seen = {key for e in check for key in e['photos']}
    train = [e for e in examples if e['event'] not in reserved and seen.isdisjoint(e['photos'])]
    if len(train) < 8 or len(reserved) < 8:
        return default

    def features(group):
        peak = max(1, max(quality.get(k, 0) for k in group))
        return [(quality.get(k, 0)/peak, int(bool(boxes.get(k))), i/max(1, len(group)-1))
                for i, k in enumerate(group)]

    delta = [0., 0., 0.]
    for example in train:
        group, chosen = example['photos'], example['cover']
        for i, values in enumerate(zip(*features(group))):
            delta[i] += values[group.index(chosen)]-sum(values)/len(values)
    weights = tuple(v/(40+len(train)) for v in delta)

    def correct(example, shift):
        group = example['photos']
        values = features(group)
        def merit(i):
            f = values[i]
            return f[0]+.12*f[1]+sum(w*x for w, x in zip(shift, f))
        return group[max(range(len(group)), key=merit)] == example['cover']

    gain = sum(correct(e, weights)-correct(e, default) for e in check)
    return weights if gain > 0 else default


def band(width):
    return 'width-'+str(1+sum(width >= edge for edge in (.25, .50, .80, 1.10)))


def select(cards, seen):
    """Two per width, preferring new events and balancing burst lengths."""
    used = {p for p, _ in seen}
    lengths, events = Counter(), Counter()
    groups = {w: [] for w in range(1, 6)}
    for card in cards:
        groups[int(card.kind[-1])].append(card)

    def size(c):
        return 0 if len(c.photos) == 2 else 1 if len(c.photos) < 6 else 2

    for _ in range(2):
        for pool in groups.values():
            possible = [c for c in pool if events[c.event] < 2 and used.isdisjoint(c.photos)]
            if not possible:
                continue
            card = min(possible, key=lambda c: (events[c.event], lengths[size(c)], c.photos))
            events[card.event] += 1
            lengths[size(card)] += 1
            used.update(card.photos)
            yield card, card.kind


class Series:
    job_kinds = ('index-new', 'rescore-all', 'run')
    module = 'series'

    def __init__(self, admin):
        self.admin = admin
        self.store = admin.store
        for group, method in [('snapshots', self), ('sources', self.request), ('learners', self.learn),
                              ('targets', self.targets), ('decisions', self.decide)]:
            vars(admin).setdefault('training_'+group, {})[self.module] = method

    def request(self, db):
        return training.Rescore(tuple(self.targets(db)))

    def snapshot(self, db, extra=()):
        # Capture the catalogue before the writer starts. lock_decision checks
        # data_version after locking and retries if another publisher committed.
        view = copy(self)
        events = self.store.events()
        view.index = self.admin.review_index(events)
        hidden = {photo for event in events for photo in event.get('hiddenPhotos', ())}
        view.visible = frozenset(photo for photo, (event, item, _) in view.index.items()
                                 if not event.get('deleted') and photo not in hidden and stills.is_still(item))
        view.restore = self.admin.training_restore[self.module]
        return view

    def targets(self, db):
        if hasattr(self, 'visible'):
            return sorted(self.visible)
        self.admin.hidden_ids()
        return self.admin.live_stills

    def learn(self, db, prior):
        # The existing event choices are the unique training rows for the width model.
        return dict(rounds=db.execute("""SELECT count(*) FROM training_round
            WHERE module='series' AND closed IS NOT NULL""").fetchone()[0],
                    coverAnswer=db.execute("SELECT coalesce(max(id),0) FROM training_answer WHERE module='series'").fetchone()[0],
                    choice=db.execute('SELECT coalesce(max(id),0) FROM event_series_choices').fetchone()[0])

    def decide(self, db, rid, actor):
        from datetime import datetime, timezone
        stamp = datetime.now(timezone.utc).isoformat()
        index = self.index
        reviewed, _ = self.admin.series_history(db, True)
        for raw, answer in db.execute("""SELECT q.subject,a.answer FROM training_question q
                JOIN training_answer a ON q.id=a.question WHERE q.round=? AND a.undone IS NULL
                AND a.answer!='unsure'""", (rid,)):
            subject = json.loads(raw)
            photos, event = subject['photos'], subject['event']
            if any(p in reviewed or p not in self.visible or index[p][0]['id'] != event
                   or index[p][0].get('deleted') or index[p][2] for p in photos):
                continue  # a later manual edit wins
            if series_choices.linked(db, event, photos):
                continue
            kept = [subject.get('cover') or photos[0]] if answer == 'compact' else photos
            action = {'compact': 'series-collapse', 'all': 'series-keep', 'different': 'series-different'}[answer]
            revision = db.execute("SELECT revision FROM edits WHERE id=?", (event,)).fetchone()
            choice = db.execute("""INSERT INTO event_series_choices(event,photos,kept,action,admin,revision,at,source)
                 VALUES(?,?,?,?,?,?,?,'training')""", (event, json.dumps(photos), json.dumps(kept),
                                                       action, actor, revision[0] if revision else 0, stamp)).lastrowid
            if answer == 'compact':
                series_choices.collapse(db, event, photos, kept, actor, choice, stamp)

    def sample(self, db, fresh, scope=None):
        blocked, _ = self.admin.series_history(db, True)
        excluded = set(blocked) | self.admin.hidden_ids()
        for row in db.execute('SELECT '+series_choices.COLUMNS+' FROM photo_stacks'):
            excluded.update(series_choices.frames(row))
        events = [e for e in self.admin.review_events()
                  if not e.get('deleted') and (scope is None or e['id'] in scope[0])]
        if scope is not None:
            scoped_ids = sorted({p['id'] for e in events for p in e['photos'] if p['id'] not in excluded})
            quality = (dict(db.execute('SELECT photo,sharp FROM photo_quality WHERE photo IN (SELECT value FROM json_each(?))',
                                       (json.dumps(scoped_ids),))) if scoped_ids else {})
        else:
            quality = dict(db.execute('SELECT photo,sharp FROM photo_quality'))
        cards = []
        for event in events:
            items = [p for p in event['photos'] if p['id'] not in excluded]
            if len(items) < 2 or fresh is not None and all(p['id'] not in fresh for p in items):
                continue
            prints = self.store.uploads.event_fingerprints(items)
            for group in uploads.scene_candidates(items, prints, self.store.uploads.family_rules.family):
                if fresh is not None and fresh.isdisjoint(group):
                    continue
                width = max(uploads.scene_change(group[0], k, prints, {}) for k in group[1:])
                first = max(group, key=lambda k: (quality.get(k, 0), k == event.get('cover')))
                keys = (first, *(p for p in group if p != first))
                cards.append(training.Card(keys, band(width), width, event['id']))
        return cards

    def __call__(self, part):
        if not part.last:
            return lambda db: None
        with closing(self.store.connect()) as db:
            version, rule = journal.rule(db, self.module)
            previous = json.loads(rule)
            incoming = part.kind == 'index-new'
            fresh = {p for p, in db.execute('SELECT photo FROM processing_item WHERE job=?',
                                             (part.job,))} if incoming else (part.scope[1] if part.scope else None)
            stamp = self.admin.scene_version(db, part.scope)
            # New arrivals use the fitted starter immediately. Three rounds
            # limit follow-up questions during a training pass only.
            ask = part.retry.startswith('round:') or previous.get('rounds', 0) < 3
            cards = self.sample(db, fresh, part.scope) if not incoming and ask else []
            chosen = training.choose(db, self.module, cards) if cards else ()
            if part.kind == 'run' and (training.previous_round(db,self.module)[1] >= 5 or db.execute(
                    "SELECT 1 FROM training_rule WHERE module=? AND version=? AND source='restore'",
                    (self.module,version)).fetchone()):
                chosen = ()  # Restore runs a pass. It never prompts for another round.
        run = int(part.retry.removeprefix('run:')) if part.kind == 'run' else None
        plan = self.admin.scene_run(prepare=run, scope=part.scope) if run and not chosen else None
        if incoming:
            plan = self.admin.scene_run(prepare='incoming', affected=fresh, scope=part.scope)
            # Offer only the doubts left by this pass. Settled stacks stay settled.
            cards = [training.Card(group,band(width),width,event)
                     for event,group,width in plan.questions]
            if cards:
                with closing(self.store.connect()) as db:
                    chosen = training.choose(db,self.module,cards)

        def apply(db):
            if journal.rule(db, self.module)[0] != version or self.admin.scene_version(db, part.scope) != stamp:
                raise FileExistsError
            if plan:
                plan(db)
            elif run:
                journal.complete(db, run)
            if cards and not training.pending(db, self.module):
                if training.save_round(db, self.module, version, '', chosen, follow=part.kind == 'run'):
                    db.execute("UPDATE training_module SET revision=revision+1 WHERE module='series'")
        return apply
