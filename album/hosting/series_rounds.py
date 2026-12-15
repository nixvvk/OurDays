"""Short, diverse series rounds using existing private fingerprints."""
from contextlib import closing
from collections import Counter
import json

try:
    from . import processing, series_choices, training, uploads, training_journal as journal
except ImportError:
    import processing, series_choices, training, uploads, training_journal as journal


def signal(admin, db, stack, event, photos, answer, cover=None):
    """The stack operation itself is the signal. General photo hides never call this."""
    if not getattr(admin.store, 'uploads', None):
        return
    key = json.dumps(dict(stack=stack, event=event, photos=photos, cover=cover))
    who = getattr(admin.actor, 'name', '') or ''
    log = db.execute('SELECT max(id) FROM admin_log').fetchone()[0]
    journal.signal(admin, db, 'series', key, answer, who, 'stack-'+str(log))


def cover_examples(db):
    # Repeated changes to one stack express one current preference.
    examples = {}
    for raw, in db.execute("""SELECT signal FROM training_answer WHERE module='series' AND signal IS NOT NULL
                              AND answer='cover' AND undone IS NULL AND json_valid(signal) ORDER BY id"""):
        example = json.loads(raw)
        if isinstance(example, dict) and example.get('cover') in example.get('photos', []):
            examples[example['stack']] = example
    return list(examples.values())


def preference(examples, quality, boxes):
    delta = [0., 0., 0.]
    for example in examples:
        group, chosen = example['photos'], example['cover']
        peak = max(1, max(quality.get(k, 0) for k in group))
        features = [(quality.get(k, 0)/peak, int(bool(boxes.get(k))), i/max(1, len(group)-1))
                    for i, k in enumerate(group)]
        for i, values in enumerate(zip(*features)):
            delta[i] += values[group.index(chosen)]-sum(values)/len(values)
    return [v/(40+len(examples)) for v in delta]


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
    module = 'series'

    def __init__(self, admin):
        self.admin = admin
        self.store = admin.store
        for group, method in [('sources', self.request), ('learners', self.learn),
                              ('targets', self.targets), ('decisions', self.decide)]:
            vars(admin).setdefault('training_'+group, {})[self.module] = method

    def request(self, db):
        if db.execute("""SELECT 1 FROM processing_job WHERE module='series' AND state IN ('working','queued')
                          AND (kind='run' OR retry LIKE 'round:%')""").fetchone():
            raise FileExistsError
        ids = self.targets(db)
        if ids:
            rev, version = db.execute("SELECT revision,version FROM training_module WHERE module='series'").fetchone()
            processing.enqueue(db, 'rescore-all', self.module, f'round:series:{rev}', str(version), ids)
        return ()

    def targets(self, db):
        self.admin.hidden_ids()
        return self.admin.live_photos

    def learn(self, db, prior):
        # The existing event choices are the unique training rows for the width model.
        signals = db.execute("""SELECT count(*) FROM training_answer WHERE module='series'
                  AND signal IS NOT NULL AND rule_version=(SELECT version FROM training_module WHERE module='series')
                  AND undone IS NULL""").fetchone()[0]
        return dict(manual=signals >= 10, rounds=db.execute("""SELECT count(*) FROM training_round
            WHERE module='series' AND closed IS NOT NULL""").fetchone()[0])

    def decide(self, db, rid, actor):
        from datetime import datetime, timezone
        stamp = datetime.now(timezone.utc).isoformat()
        index = self.admin.review_index()
        reviewed, _ = self.admin.series_history(db, True)
        for raw, answer in db.execute("""SELECT q.subject,a.answer FROM training_question q
                JOIN training_answer a ON q.id=a.question WHERE q.round=? AND a.undone IS NULL
                AND a.answer!='unsure'""", (rid,)):
            subject = json.loads(raw)
            photos, event = subject['photos'], subject['event']
            if any(p in reviewed or p not in index or index[p][0]['id'] != event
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

    def sample(self, db, fresh):
        blocked, _ = self.admin.series_history(db, True)
        excluded = set(blocked) | self.admin.hidden_ids()
        for row in db.execute('SELECT '+series_choices.COLUMNS+' FROM photo_stacks'):
            excluded.update(series_choices.frames(row))
        quality = dict(db.execute('SELECT photo,sharp FROM photo_quality'))
        cards = []
        for event in self.admin.review_events():
            if event.get('deleted'):
                continue
            items = [p for p in event['photos'] if p['id'] not in excluded]
            if len(items) < 2 or fresh is not None and all(p['id'] not in fresh for p in items):
                continue
            prints = self.store.uploads.event_fingerprints(items)
            for group in uploads.scene_candidates(items, prints):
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
            ready = previous.get('rounds', 0) >= 3 or previous.get('manual', False)
            fresh = {p for p, in db.execute('SELECT photo FROM processing_item WHERE job=?',
                                             (part.job,))} if part.kind == 'index-new' else None
            cards = self.sample(db, fresh) if part.retry.startswith('round:') or not ready else []
            stamp = self.admin.scene_version(db)
        run = int(part.retry.removeprefix('run:')) if part.kind == 'run' else None
        plan = self.admin.scene_run(prepare=run) if run and (ready or not cards) else None
        if ready and fresh is not None:
            plan = self.admin.scene_run(prepare='incoming', affected=fresh)

        def apply(db):
            if journal.rule(db, self.module)[0] != version or self.admin.scene_version(db) != stamp:
                raise FileExistsError
            if plan:
                plan(db)
            elif run:
                journal.complete(db, run)
            if cards and not training.pending(db, self.module):
                if training.open_round(db, self.module, version, '', cards):
                    db.execute("UPDATE training_module SET revision=revision+1 WHERE module='series'")
        return apply
