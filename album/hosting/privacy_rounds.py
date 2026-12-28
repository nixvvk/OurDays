"""Private questions use scored evidence only on this computer."""
from contextlib import closing
import json
from math import floor
import sqlite3

try:
    from . import document_rounds, filter_audit, privacy_limits, private_answers, screening, training_journal as journal
except ImportError:
    import document_rounds, filter_audit, privacy_limits, private_answers, screening, training_journal as journal


LABELS = privacy_limits.LABELS


def review_limits(examples, prior):
    """Maintain legacy hint metadata for rollback only. It has no effect on a hold.

    A recalled Hide vetoes relaxation of every soft signal that would have
    caught it. A Keep needs a single cause and four other nearby Keep votes.
    """
    blocked = set(prior.get('reviewBlocks', []))
    positive = {k: [] for k in screening.QUESTIONS}
    for scores, answer, reason in examples:
        signals = screening.questions(scores)
        if answer == 'hide':
            blocked.update(signals)
        elif (answer == 'keep' and not reason and len(signals) == 1
              and scores['erotic'] < .80 and all(scores[z] < .20 for z in screening.ZONES)):
            k = signals[0]
            step = floor(scores[k]*100) - screening.QUESTIONS[k] + 1
            if 1 <= step <= 5:
                positive[k].append(step)
    offsets = {k: (sorted(rows)[4] if len(rows) >= 5 and k not in blocked else 0)
               for k, rows in positive.items()}
    return dict(reviewOffsets=offsets, reviewBlocks=sorted(blocked))


def fit(examples, prior=None, *, lost=None, gone=False):
    examples = list(examples)
    return dict(privacy_limits.fit(examples, prior, lost=lost, gone=gone),
                **review_limits([e[:3] for e in examples], prior or {}))


def summary(rule):
    def level(value):
        return 'high' if value <= .25 else 'medium' if value <= .45 else 'low'
    limits = screening.limits(rule)
    return dict(modelMisses=rule.get('misses', 0),
                sensitivity={label: level(limits[zone])
                             for label, zone in LABELS.items()})


def retry_click(retry):
    """Buttons outside a round save `where:decision:photo`. The first two parts are one click."""
    return retry.rsplit(':', 1)[0] if retry else None


class Privacy(document_rounds.Documents):
    module = 'nudity'
    review_kind = 'sensitive'
    allow = 'keep'
    model = 'v1:' + ':'.join(screening.MODELS)

    @property
    def has_extra_head(self):
        if not self.uploads:
            return frozenset()
        gate = self.uploads.screening
        heads = set()
        if screening.has_scene_head(gate):
            heads.add('scene')
        if screening.has_bare_head(gate):
            heads.add('bare')
        return frozenset(heads)

    def _needs_refresh(self, photo, values, model):
        if (photo, model) in self._id_tried:
            return False
        heads = self.has_extra_head
        if 'scene' in heads and not screening.has_scene_scores(values) and not values.get('scene_checked'):
            return True
        return 'bare' in heads and not screening.has_bare_scores(values) and not values.get('bare_checked')

    def _mark_checked(self, photo, values, model, had_head):
        if not had_head:
            return
        heads = had_head if isinstance(had_head, frozenset) else frozenset(('scene',))
        missing = False
        if 'scene' in heads and not screening.has_scene_scores(values):
            values['scene_checked'] = 1
            missing = True
        if 'bare' in heads and not screening.has_bare_scores(values):
            values['bare_checked'] = 1
            missing = True
        if missing:
            self._id_tried.add((photo, model))

    def request(self, db):
        return super().request(db) if self.uploads.screening else ()

    def snapshot(self, db, extra=()):
        view = super().snapshot(db, extra)
        view.verified_scores = filter_audit.evidence(view, db)
        return view

    def __call__(self, part):
        if not self.uploads.screening and part.kind != 'run':
            return lambda db: None
        change = super().__call__(part)
        # The rule changed, or the waiting photos got new scores (photo_again.py). Both can move the mark.
        if not part.last or part.kind != 'run' and not part.retry.startswith('again:'):
            return change
        again = private_answers.judge_again(self, part.version if part.kind == 'run' else None)

        def apply(db):
            change(db)
            again(db)
        return apply

    def waiting(self, db):
        if not self.uploads:
            return {}
        return {'upload-'+i: (batch, answer) for i, batch, answer in db.execute("""
            SELECT id,batch,json_extract(payload,'$.privacyReview') FROM upload_files
            WHERE status IN ('document','similar') AND json_extract(payload,'$.privacy') IN ('hold','unavailable')""")}

    def decide_waiting(self, db, photo, answer):
        # Even Keep leaves publication, dates, people and document checks to the inbox.
        db.execute("""UPDATE upload_files SET payload=json_set(payload,'$.privacyReview',?,'$.privacy',?)
                      WHERE id=? AND status IN ('document','similar')
                      AND json_extract(payload,'$.privacy') IN ('hold','unavailable')""",
                   (answer, 'clear' if answer == 'keep' else 'hold', photo[7:]))

    def extract(self, path, original):
        values = self.uploads.screening.exchange(path)
        if not isinstance(values, dict):
            raise ValueError('Invalid reply')
        return values

    @classmethod
    def read_rule(cls, raw):
        try:
            rule = json.loads(raw)
            if rule == {}:
                return rule
            if (not isinstance(rule, dict) or rule.get('model') != cls.model or
                    type(rule.get('misses')) is not int or rule['misses'] < 0):
                return None
            levels = rule.get('thresholds')
            caps = rule.get('ceilings')
            def valid(table):
                return (isinstance(table, dict) and set(table) == set(screening.ZONES) and
                        all(type(v) in (float, int) and .20 <= v <= .70 and v*20 == int(v*20)
                            for v in table.values()))
            if 'reviewBlocks' in rule or 'reviewOffsets' in rule:
                blocked = rule.get('reviewBlocks')
                offsets = rule.get('reviewOffsets')
                if (not isinstance(blocked, list) or not isinstance(offsets, dict)
                        or set(offsets) != set(screening.QUESTIONS)
                        or any(type(n) is not int or not 0 <= n <= 5 for n in offsets.values())
                        or any(not isinstance(k, str) or offsets.get(k) != 0 for k in blocked)):
                    return None
            def scene(v):
                return type(v) in (float, int) and .20 <= v <= .70 and v*20 == int(v*20)
            if (not valid(rule.get('inherited', levels)) or not scene(rule.get('contextCeiling', .70))
                    or rule.get('context') is not None and not scene(rule['context'])):
                return None
            if valid(levels) and valid(caps) and all(levels[k] <= caps[k] for k in screening.ZONES):
                return rule
        except (ValueError, TypeError, RecursionError):
            pass
        return None

    @classmethod
    def protected(cls, db, raw):
        """Restoring an earlier rule cannot withdraw later safety decisions."""
        rule = cls.read_rule(raw)
        if rule is None:
            return None
        limits = dict(rule.get('ceilings', dict.fromkeys(screening.ZONES, .70)))
        top = scene = rule.get('contextCeiling', screening.SCENE_RANGE[1])
        blocked = set(rule.get('reviewBlocks', []))
        for saved, in db.execute("SELECT rule FROM training_rule WHERE module='nudity'"):
            blocked.update((cls.read_rule(saved) or {}).get('reviewBlocks', []))
        # The rule in use holds every Hide that still stands. Newer answers may have outweighed older ones.
        now = cls.read_rule(journal.rule(db, cls.module)[1])
        if now:
            scene = min(scene, now.get('contextCeiling', scene))
            for zone in limits:
                limits[zone] = min(limits[zone], now['ceilings'][zone])
        if not rule and min(limits.values()) == .70 and scene == top and not blocked:
            return {}
        restored = fit((), dict(rule, ceilings=limits, reviewBlocks=sorted(blocked)), lost=0, gone=True)
        level = rule.get('context')
        restored.update(contextCeiling=scene, context=None if level is None else min(level, scene))
        for k, step in rule.get('reviewOffsets', {}).items():
            if k not in blocked:
                restored['reviewOffsets'][k] = step
        return dict(restored, model=cls.model)

    def admit(self, features):
        try:
            with closing(self.store.connect()) as db:
                saved = journal.rule(db, self.module)
        except sqlite3.Error:
            return 'unavailable'
        rule = self.read_rule(saved[1]) if saved else None
        if rule is None:
            return 'unavailable'
        return screening.admission(features, screening.limits(rule))

    def learn(self, db, prior):
        rows = list(db.execute("""SELECT coalesce(a.signal,json_extract(q.subject,'$.photos[0]')),
            a.answer,json_extract(q.subject,'$.reason'),a.id,a.question IS NOT NULL,a.retry FROM training_answer a
            LEFT JOIN training_question q ON a.question=q.id
            WHERE a.module=? AND a.undone IS NULL AND a.sample_role!='audit' AND a.answer IN ('keep','hide') ORDER BY a.id""",
                               (self.module,)))
        saved = self.evidence if hasattr(self, 'evidence') else self.cached([r[0] for r in rows])
        if self.read_rule(json.dumps(prior)) is None or rows and not saved:
            return prior
        # The latest Safe and the latest Hide of a photo count once each. A later Hide also ends its Safe answer.
        # A later Safe answer does not end the Hide: like any other, it needs enough newer ones.
        latest = {}
        for photo, answer, reason, key, asked, retry in rows:
            latest.pop((photo, 'keep'), None)
            latest[photo, answer] = (reason, key, None if asked else retry_click(retry))
        examples = [privacy_limits.Example(saved[p], answer, *more)
                    for (p, answer), more in latest.items() if p in saved]
        lost = [more[1] for (p, answer), more in latest.items() if answer == 'hide' and p not in saved]
        # After an Undo nobody can tell what a missing Safe answer had raised, so nothing is kept for it.
        undone = db.execute("""SELECT 1 FROM training_answer WHERE module=? AND answer='keep' AND undone>=
            (SELECT max(created) FROM training_rule WHERE module=?)""", (self.module, self.module)).fetchone()
        gone = not undone and any(answer == 'keep' and p not in saved for p, answer in latest)
        return dict(fit(examples, prior, lost=max(lost, default=None), gone=gone), model=self.model)

    def auto_kind(self, values, rule):
        if self.uploads.screening and screening.classify(values, screening.limits(rule)) == 'hold':
            return 'sensitive'
        return None

    def rating(self, values, rule):
        thresholds = screening.limits(rule)
        decision = screening.classify(values, thresholds)
        if screening.has_scene_scores(values):
            distances = (
                [values[k]-thresholds[k] for k in screening.GENITALS]
                + [values[k]-cut for k, cut in screening.DIRECT_EXTRA]
                + [values[screening.ZONES[2]]-screening.breast_limit(thresholds)]
            )
            if screening.has_bare_scores(values):
                distances.append(values['bare_small']-screening.BARE_SMALL_HOLD)
            if screening.scene_confirmed(values):
                distances.append(values['context']-thresholds['context'])
        else:
            distances = [values[k]-thresholds[k] for k in screening.ZONES] + [values['context']-thresholds['context']]
        if -.05 <= max(distances) < .10:
            kind = 'border'
        elif decision == 'hold':
            kind = 'sure-yes'
        else:
            kind = 'sure-no'
        # Only the categorical prediction is persisted with the question.
        return kind, int(decision == 'hold')

    def group(self, values, rule):
        if not any(values[k] for k in screening.ZONES):
            return ''
        limits = screening.limits(rule)
        return max(screening.ZONES, key=lambda k: values[k]-limits[k])

    def ask_waiting(self, kind):
        return True
