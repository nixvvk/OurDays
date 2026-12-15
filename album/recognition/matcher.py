"""In-memory face matching for a private experiment. Requires optional NumPy.

Only compare embeddings made with the same model and preprocessing. Nothing
in this module reads or writes the library. IDs are local to one experiment.
"""
from dataclasses import dataclass
from math import isfinite

import numpy as np


@dataclass(frozen=True)
class Evidence:
    member: int
    score: float
    examples: tuple[int, ...]  # case IDs from up to three independent occasions


@dataclass(frozen=True)
class Rule:
    score: float
    margin: float
    review: float = .30

    def __post_init__(self):
        if not (0 <= self.review <= self.score <= 1 and 0 < self.margin <= 2):
            raise ValueError("Invalid similarity thresholds")


def decide(ranking, rule, *, good, rejected=()):
    """Return a tentative member ID, -1 (review) or 0 (unknown).

    A rejection blocks the top choice. Never silently promote the runner-up.
    A positive result is a trial prediction, never permission to publish.
    """
    if not ranking or ranking[0].score < rule.review:
        return 0
    best = ranking[0]
    runner = ranking[1].score if len(ranking) > 1 else 0
    if (good and best.member not in rejected and len(best.examples) == 3
            and best.score >= rule.score and best.score - runner >= rule.margin):
        return best.member
    return -1


def resolve_photo(results):
    """Two competing faces for one person both need review."""
    seen, conflicts = set(), set()
    for person in results:
        if person > 0 and person in seen:
            conflicts.add(person)
        seen.add(person)
    return [-1 if person in conflicts else person for person in results]


def _unit(values, dimension=None):
    a = np.asarray(values, dtype=np.float32)
    if a.ndim != 2 or not a.shape[0] or not a.shape[1] or (dimension and a.shape[1] != dimension):
        raise ValueError("Embeddings must be a non-empty matrix of the expected dimension")
    sizes = np.linalg.norm(a, axis=1, keepdims=True)
    if not np.all(np.isfinite(sizes)) or np.any(sizes <= 0):
        raise ValueError("Invalid embedding")
    return a / sizes


def _ids(values, n):
    if len(values) != n or any(not isinstance(i, (int, np.integer)) or i <= 0 for i in values):
        raise ValueError("Need one positive integer per example")
    return np.asarray(values, dtype=np.int64)


class Gallery:
    """Rank candidates by agreement across events, with a small date preference.

    A block joins related events, near copies and series. Only one example
    from each block can contribute to a person's score. Query blocks are
    excluded even if a caller accidentally includes the same event twice.
    """
    def __init__(self, features, *, members, cases, blocks, years):
        self.features = _unit(features)
        n = len(self.features)
        self.members = _ids(members, n)
        self.cases = _ids(cases, n)
        self.blocks = _ids(blocks, n)
        self.years = _ids(years, n)
        if len(set(self.cases)) != n:
            raise ValueError("Duplicate reference ID")
        self.columns = {int(m): np.flatnonzero(self.members == m) for m in np.unique(self.members)}

    def rank(self, features, *, blocks, years, year_weight=.04):
        if not isfinite(year_weight) or not 0 <= year_weight <= 1:
            raise ValueError("Invalid year preference")
        queries = _unit(features, self.features.shape[1])
        blocks, years = _ids(blocks, len(queries)), _ids(years, len(queries))
        # Bound temporary matrix size. Dot products never leave this process.
        batch = max(1, min(256, 2_000_000 // len(self.cases)))
        for start in range(0, len(queries), batch):
            part = slice(start, start + batch)
            scores = queries[part] @ self.features.T
            if year_weight:
                age = np.abs(years[part, None] - self.years)
                # The planner uses 1 for an unknown year. No time penalty in that case.
                dated = (years[part, None] > 1) & (self.years > 1)
                scores -= np.minimum(age / 8, 1) * year_weight * dated
            scores[blocks[part, None] == self.blocks] = -np.inf
            yield from self._rank_batch(scores)

    def _rank_batch(self, scores):
        rows = np.arange(len(scores))
        rankings = [[] for _ in rows]
        for member, columns in self.columns.items():
            subset = scores[:, columns]
            refs = self.blocks[columns]
            winners, values = [], []
            for _ in range(3):
                top = subset.argmax(axis=1)
                winners.append(self.cases[columns[top]])
                values.append(subset[rows, top])
                subset[refs == refs[top, None]] = -np.inf
            for i, ranking in enumerate(rankings):
                examples = tuple(int(ids[i]) for ids, vals in zip(winners, values) if np.isfinite(vals[i]))
                if examples:
                    weights = (.5, .3, .2)[:len(examples)]
                    score = sum(w * float(v[i]) for w, v in zip(weights, values)) / sum(weights)
                    ranking.append(Evidence(member, score, examples))
        for ranking in rankings:
            yield sorted(ranking, key=lambda e: (-e.score, e.member))
