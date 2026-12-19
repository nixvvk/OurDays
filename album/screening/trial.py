"""Cross-validated review estimates. Keep household preferences in memory only."""
from dataclasses import dataclass
import numpy as np

from recognition.evaluation import Case, split
from recognition.nearcopy import nearcopy_links
from .engine import Reading


# A binary Hide never serves as evidence of a particular type of exposure.
REASONS = ("exposure", "intimate", "nursing")
DECISIONS = ("keep", "hide") + REASONS


@dataclass(frozen=True, repr=False)
class Example:
    event: int
    decision: str
    reading: Reading
    series: int | None = None

    def __post_init__(self):
        if (type(self.event) is not int or self.event <= 0 or self.decision not in DECISIONS
                or (self.series is not None and (type(self.series) is not int or self.series <= 0))):
            raise ValueError("Invalid example")


def _groups(rows):
    # Reuse the album's transitive links. Normalize to dense IDs for bincount.
    keys = [(i, r.event, r.reading.fingerprint) for i, r in enumerate(rows, 1)]
    links, _ = nearcopy_links(keys)
    cases = []
    for i, row in enumerate(rows, 1):
        ids = links.get(i, ())
        if row.series is not None:
            ids += (len(rows) + row.series,)
        cases.append(Case(i, i, row.event, 1, ids))
    plan = split(cases, seed=37)
    return np.unique([plan[i].block for i in range(1, len(rows) + 1)], return_inverse=True)[1]


def _folds(groups, hidden, count):
    # Greedy assignment balances large positive events and total workload.
    positives = np.bincount(groups, weights=hidden)
    sizes = np.bincount(groups)
    loads = np.column_stack((positives / max(1, hidden.sum()), sizes / len(hidden)))
    assigned = np.zeros(len(sizes), dtype=int)
    totals = np.zeros((count, 2))
    for group in np.argsort(-loads.sum(axis=1), kind="stable"):
        if sizes[group]:
            fold = int(np.argmin(totals @ loads[group] + totals.sum(axis=1) * 1e-8))
            totals[fold] += loads[group]
            assigned[group] = fold
    return assigned[groups]


def _fit(pictures, signals, groups, hidden):
    # Give a burst less influence than the same number of independent events.
    weights = np.where(hidden, 4., 1.) / np.sqrt(np.bincount(groups)[groups])
    weights /= weights.mean()
    center = pictures.mean(axis=0)
    mean = signals.mean(axis=0)
    scale = np.maximum(signals.std(axis=0), .01)
    x = np.column_stack([np.ones(len(hidden)), (pictures - center) * 12,
                         np.clip((signals - mean) / scale, -4, 4)])
    # Regularized logistic regression. The intercept has only a small penalty.
    penalty = np.full(x.shape[1], 40.)
    penalty[0] = .05
    theta = np.zeros(x.shape[1])
    for _ in range(15):
        p = 1 / (1 + np.exp(-np.clip(x @ theta, -32, 32)))
        h = x.T @ ((weights * p * (1 - p))[:, None] * x)
        h.flat[::h.shape[0] + 1] += penalty
        step = np.linalg.solve(h, x.T @ (weights * (p - hidden)) + penalty * theta)
        theta -= step
        if np.linalg.norm(step) < 1e-5:
            break
    if not np.isfinite(theta).all():
        raise ValueError("Invalid fit")

    def rank(views, cues):
        return (theta[0] + (views - center) @ theta[1:769] * 12
                + np.clip((cues - mean) / scale, -4, 4) @ theta[769:])
    return rank


def _threshold(scores, hidden, explicit, guard):
    # Aim for 98% of development hides, with zero allowed labelled exposure
    # misses. The outer fold is never used to choose this threshold.
    def limit(selection, allowed):
        free = np.sort(scores[selection & ~guard])
        return free[allowed] if len(free) > allowed else np.inf
    return min(limit(hidden, int(hidden.sum()) // 50), limit(explicit, 0))


def _calibrate(pictures, signals, groups, hidden, explicit, guard, train):
    # No learned relaxation without independent examples of both decisions.
    g, y = groups[train], hidden[train]
    if min(len(set(g[y])), len(set(g[~y]))) < 5:
        return None
    inner = _folds(g, y, 4)
    ranks = np.full(len(train), np.nan)
    for k in range(4):
        fit, validate = train[inner != k], train[inner == k]
        if len(set(hidden[fit])) < 2:
            return None
        score = _fit(pictures[fit], signals[fit], groups[fit], hidden[fit])
        ranks[inner == k] = score(pictures[validate], signals[validate])
    if not np.isfinite(ranks).all():
        raise ValueError("Incomplete calibration")
    cutoff = _threshold(ranks, y, explicit[train], guard[train])
    if not np.isfinite(cutoff):
        # If every positive was already protected there is no evidence for
        # choosing a learned cut point on the remaining cases.
        return None
    rank = _fit(pictures[train], signals[train], g, y)
    return rank, cutoff


def _predict(model, pictures, signals, guard):
    if model is None:
        return np.ones(len(guard), dtype=bool)
    rank, cutoff = model
    result = rank(pictures, signals)
    if not np.isfinite(result).all():
        raise ValueError("Invalid prediction")
    return guard | (result >= cutoff)


def _inputs(rows):
    if not rows:
        raise ValueError("No reviewed examples")
    signals = np.stack([r.reading.features() for r in rows])
    pictures = np.stack([r.reading.picture for r in rows]).astype(np.float64)
    guard = np.array([r.reading.guard() for r in rows])
    decisions = np.array([r.decision for r in rows])
    return pictures, signals, _groups(rows), decisions, guard


def learn(examples):
    """Train a temporary review predictor for *future*, independent cases.

    The callable can prioritize a private audit. Never treat its answer as
    permission to publish. It captures coefficients, not historical photos.
    """
    pictures, signals, groups, decisions, guard = _inputs(list(examples))
    model = _calibrate(pictures, signals, groups, decisions != "keep",
                       decisions == "exposure", guard, np.arange(len(groups)))

    def needs_review(reading):
        cues = reading.features()
        return bool(_predict(model, reading.picture[None], cues[None],
                             np.array([reading.guard()]))[0])

    return needs_review


def first_use(reading):
    """Uncalibrated first-use review suggestion, with no household history."""
    features = reading.features()
    return bool(reading.guard() or features[:3].max() >= 0 or features[3:6].max() >= .5)


def compare(examples):
    """Only summary counts escape. The input must be an authorized reviewed set."""
    rows = list(examples)
    pictures, signals, groups, decisions, guard = _inputs(rows)
    hidden = decisions != "keep"
    # First-use heuristic. Uncalibrated classifier outputs are not probabilities
    # of a household's choice. Compare separately with the personalized review.
    cold = np.array([first_use(r.reading) for r in rows])
    folds = _folds(groups, hidden, 5)
    learned = np.ones(len(rows), dtype=bool)
    fallback = 0
    for fold in np.unique(folds):
        train, test = np.flatnonzero(folds != fold), np.flatnonzero(folds == fold)
        model = _calibrate(pictures, signals, groups, hidden, decisions == "exposure",
                           guard, train)
        learned[test] = _predict(model, pictures[test], signals[test], guard[test])
        if model is None:
            fallback += len(test)

    def report(review):
        missed = hidden & ~review
        counts = {"reviews": int(review.sum()), "hide_caught": int((hidden & review).sum()),
                  "keep_held": int((~hidden & review).sum()), "hide_missed": int(missed.sum()),
                  "groups_with_misses": len(set(groups[missed]))}
        for reason in REASONS:
            marked = decisions == reason
            if marked.any():
                counts[reason] = {"marked": int(marked.sum()), "missed": int((marked & missed).sum())}
        return counts

    return {"photos": len(rows), "groups": len(set(groups)), "hide": int(hidden.sum()),
            "keep": int((~hidden).sum()), "groups_with_hide": len(set(groups[hidden])),
            "fallback_reviews": fallback, "first_use": report(cold), "personalized": report(learned)}
