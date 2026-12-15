"""Private questions use scored evidence only on this computer."""
from contextlib import closing
import json

try:
    from . import document_rounds, screening, training_journal as journal
except ImportError:
    import document_rounds, screening, training_journal as journal


LABELS = dict(zip(('female', 'male', 'breast'), screening.ZONES))


def fit(examples):
    # A decision about a photo need not be a label for any of the detectors.
    ceiling = dict.fromkeys(screening.ZONES, .70)
    threshold = dict.fromkeys(screening.ZONES, .25)
    misses = 0
    for scores, answer, reason in examples:
        zone = LABELS.get(reason)
        if answer == 'hide' and zone:
            if scores[zone] < .20:
                misses += 1
            else:
                ceiling[zone] = min(ceiling[zone], scores[zone])
        if answer == 'keep':
            if not zone:
                signals = [k for k in screening.ZONES if scores[k] >= .20]
                if len(signals) != 1 or scores['erotic'] >= .80:
                    continue
                zone = signals[0]
            if scores[zone] >= .20:
                threshold[zone] = max(threshold[zone], scores[zone]+.01)
    return dict(thresholds={k: min(v, ceiling[k]) for k, v in threshold.items()}, misses=misses)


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
            WHERE status IN ('document','similar') AND json_extract(payload,'$.privacy')='hold'""")}

    def decide_waiting(self, db, photo, answer):
        # Even Keep leaves publication, dates, people and document checks to the inbox.
        db.execute("""UPDATE upload_files SET payload=json_set(payload,'$.privacyReview',?,'$.privacy',?)
                      WHERE id=? AND status IN ('document','similar')
                      AND json_extract(payload,'$.privacy')='hold'""",
                   (answer, 'clear' if answer == 'keep' else 'hold', photo[7:]))

    def extract(self, path, original):
        values = self.uploads.screening.exchange(path)
        if not isinstance(values, dict):
            raise ValueError('Invalid reply')
        return values

    def admit(self, features):
        with closing(self.store.connect()) as db:
            rule = json.loads(journal.rule(db, self.module)[1])
        return screening.admission(features, rule.get('thresholds'))

    def learn(self, db, prior):
        rows = list(db.execute("""SELECT coalesce(a.signal,json_extract(q.subject,'$.photos[0]')),
            a.answer,json_extract(q.subject,'$.reason') FROM training_answer a
            LEFT JOIN training_question q ON a.question=q.id
            WHERE a.module=? AND a.undone IS NULL AND a.sample_role!='audit' AND a.answer IN ('keep','hide') ORDER BY a.id""",
                               (self.module,)))
        saved = self.cache.all(self.module, self.model, [p for p, _, _ in rows])
        # Do not silently relax a confirmed ceiling during a cache rebuild.
        if any(p not in saved and reason for p, _, reason in rows):
            return prior
        return fit((saved[p], answer, reason) for p, answer, reason in rows if p in saved) if saved else prior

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
