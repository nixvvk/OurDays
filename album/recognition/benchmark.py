"""Simulate a locked recognition policy on a separate validation and test set."""
from collections import Counter
from dataclasses import dataclass
from itertools import product

from .matcher import Rule, decide


@dataclass(frozen=True)
class Probe:
    # "expected" can be a provisional photo tag. Agreement is not ground truth.
    expected: int
    ranking: tuple
    good: bool


def count(probes, rule):
    """Also test a missing identity by removing its whole gallery from the ranking."""
    c = Counter(total=len(probes), correct=0, wrong=0, review=0, unknown=0, impostors=0)
    for probe in probes:
        chosen = decide(probe.ranking, rule, good=probe.good)
        if chosen < 1:
            c['review' if chosen == -1 else 'unknown'] += 1
        else:
            c['correct' if chosen == probe.expected else 'wrong'] += 1
        alternatives = [e for e in probe.ranking if e.member != probe.expected]
        if decide(alternatives, rule, good=probe.good) > 0:
            c['impostors'] += 1
    return dict(c)


def choose(validation, *, error_percent):
    """Pick a provisional rule by coverage, subject to two empirical constraints.

    The caller must keep the holdout sealed. A feasible rule is not proof of
    precision. A missing-family-member stress test cannot replace known outsiders.
    """
    if not (0 < error_percent <= 100):
        raise ValueError('Specify a positive percentage')
    candidates = []
    for threshold, gap in product(range(38, 71, 2), (3, 5, 8, 10, 12, 15, 20)):
        rule = Rule(threshold / 100, gap / 100)
        c = count(validation, rule)
        auto = c['correct'] + c['wrong']
        if (auto >= 100 and 100 * c['wrong'] <= error_percent * auto
                and 100 * c['impostors'] <= error_percent * c['total']):
            candidates.append(((c['correct'], -c['wrong'], -c['impostors'], threshold, gap), rule))
    return max(candidates)[1] if candidates else None
