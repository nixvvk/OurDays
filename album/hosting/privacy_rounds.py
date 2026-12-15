"""Private questions use scored evidence only on this computer."""
from contextlib import closing
import json
from math import floor
import sqlite3

try:
    from . import document_rounds, screening, training_journal as journal
except ImportError:
    import document_rounds, screening, training_journal as journal


LABELS = dict(zip(('female', 'male', 'breast'), screening.ZONES))


def fit(examples, prior=None):
    # Store only grid points. A confirmed boundary rounds toward caution,
    # and later Keep answers can never cross it, even after cache loss.
    prior = prior or {}
    ceiling = {k: floor(prior.get('ceilings', {}).get(k, .70)*20) for k in screening.ZONES}
    threshold = {k: floor(prior.get('thresholds', {}).get(k, .25)*20) for k in screening.ZONES}
    misses = 0
    for scores, answer, reason in examples:
        zone = LABELS.get(reason)
        if not zone:
            signals = [k for k in screening.ZONES if scores[k] >= .20]
            if len(signals) != 1 or scores['erotic'] >= .80:
                continue
            zone = signals[0]
        step = floor(scores[zone]*20)
        if answer == 'hide':
            if step < 4:
                misses += 1
            else:
                ceiling[zone] = min(ceiling[zone], step)
        elif answer == 'keep' and step >= 4:
            threshold[zone] = max(threshold[zone], step+1)
    return dict(thresholds={k: min(v, ceiling[k])/20 for k, v in threshold.items()},
                ceilings={k: v/20 for k, v in ceiling.items()},
                misses=max(misses, prior.get('misses', 0)))


def summary(rule):
    def level(value):
        return 'high' if value <= .25 else 'medium' if value <= .45 else 'low'
    return dict(modelMisses=rule.get('misses', 0),
                sensitivity={label: level(rule.get('thresholds', {}).get(zone, .25))
                             for label, zone in LABELS.items()})


class Privacy(document_rounds.Documents):
    module = 'nudity'
    review_kind = 'sensitive'
    allow = 'keep'
    model = 'v1:' + ':'.join(screening.MODELS)

    def request(self, db):
        return super().request(db) if self.uploads.screening else ()

    def __call__(self, part):
        if not self.uploads.screening and part.kind != 'run':
            return lambda db: None
        return super().__call__(part)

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
        for saved, in db.execute("SELECT rule FROM training_rule WHERE module='nudity'"):
            known = cls.read_rule(saved)
            if known:
                for zone in limits:
                    limits[zone] = min(limits[zone], known['ceilings'][zone])
        if not rule and min(limits.values()) == .70:
            return {}
        return dict(fit((), dict(rule, ceilings=limits)), model=cls.model)

    def admit(self, features):
        try:
            with closing(self.store.connect()) as db:
                saved = journal.rule(db, self.module)
        except sqlite3.Error:
            return 'unavailable'
        rule = self.read_rule(saved[1]) if saved else None
        if rule is None:
            return 'unavailable'
        return screening.admission(features, rule.get('thresholds'))

    def learn(self, db, prior):
        rows = list(db.execute("""SELECT coalesce(a.signal,json_extract(q.subject,'$.photos[0]')),
            a.answer,json_extract(q.subject,'$.reason') FROM training_answer a
            LEFT JOIN training_question q ON a.question=q.id
            WHERE a.module=? AND a.undone IS NULL AND a.sample_role!='audit' AND a.answer IN ('keep','hide') ORDER BY a.id""",
                               (self.module,)))
        saved = self.evidence if hasattr(self, 'evidence') else self.cached([p for p, _, _ in rows])
        protected = self.protected(db, json.dumps(prior))
        if protected is None:
            return prior
        if not saved:
            return protected
        examples = ((saved[p], answer, reason) for p, answer, reason in rows if p in saved)
        return dict(fit(examples, protected), model=self.model)

    def auto_kind(self, values, rule):
        if self.uploads.screening and screening.classify(values, rule.get('thresholds')) == 'hold':
            return 'sensitive'
        return None

    def rating(self, values, rule):
        thresholds = rule.get('thresholds', {})
        decision = screening.classify(values, thresholds)
        distances = [values[k]-thresholds.get(k, .25) for k in screening.ZONES]
        if decision == 'question' or max(distances) >= -.05 and max(distances) < .10:
            kind = 'border'
        elif decision == 'hold':
            kind = 'sure-yes'
        else:
            kind = 'border' if values['context'] >= .40 else 'sure-no'
        # Only the categorical prediction is persisted with the question.
        return kind, int(decision == 'hold')

    def group(self, values, rule):
        if not any(values[k] for k in (*screening.ZONES, 'context', 'erotic')):
            return ''
        return max(screening.ZONES, key=lambda k: values[k]-rule.get('thresholds', {}).get(k, .25))

    def ask_waiting(self, kind):
        return True
