"""Test the album on the names that a photo library already gave. No service access, no permission: only counts."""
from collections import Counter, defaultdict
from math import exp, lgamma, log

from . import evaluation
from .calibration import number
from .matcher import Gallery, decide

ROUNDS = 5
# Of the names given to family faces, at most this share may be wrong (one-sided 95% upper limit).
WRONG = .02
# A new photo can hold several people who are not in the family for each face that is. With four of them to one
# family face, half a percent each adds two wrong names to a hundred right ones, as many as WRONG allows.
STRANGERS = .005


def tail(n, wrong, share):
    """How likely are this few errors in n independent cases, if the true share of errors is this high?"""
    return sum(exp(lgamma(n+1) - lgamma(k+1) - lgamma(n-k+1) + k*log(share) + (n-k)*log(1-share))
               for k in range(wrong+1))


def within(n, wrong, limit):
    """The exact one-sided 95% upper limit is not above `limit`."""
    return n > 0 and wrong < n*limit and tail(n, wrong, limit) <= .05


def upper(n, wrong):
    """That upper limit itself, for the report."""
    if not n:
        return None
    if wrong >= n:
        return 1.0
    low, high = wrong/n, 1.0
    for _ in range(40):
        middle = (low+high)/2
        if middle < 1 and tail(n, wrong, middle) > .05:
            low = middle
        else:
            high = middle
    return round(high, 5)


def sure(ranking, limits):
    """The member that automatic naming would name with the fixed limits, or 0. Used by the exam and by the planner."""
    member = decide(ranking, limits, good=True)
    if member <= 0:
        return 0
    runner = ranking[1].score if len(ranking) > 1 else 0
    return member if ranking[0].score > limits.score and ranking[0].score-runner > limits.margin else 0


def examine(photos, faces, labels, members, limits):
    """Every named single face is a question once, answered from examples of other occasions only.

    limits: the fixed starter rule. Never pass limits that were tuned on the same labels.
    Many photos of one occasion are one case, for each person whose name was given there."""
    examples = {p: m for (p, i), (m, source) in labels.items()
                if source == 'single' and m in members and faces[p, i]['strong'] and photos[p]['year'] > 0}
    codes = {m: n for n, m in enumerate(members, 1)}
    ids = {p: number('photo', p) for p in examples}
    split = evaluation.split([evaluation.Case(key, key, number('event', photos[p]['event']),
                              max(1, photos[p]['year']//5), tuple(number('related', x)
                              for x in photos[p].get('links', []))) for p, key in ids.items()], seed=37)
    block = {p: split[key].block for p, key in ids.items()}
    numbers = {b: n for n, b in enumerate(sorted(set(block.values())), 1)}
    turn = {b: number('exam', b) % ROUNDS for b in numbers}
    order = sorted(examples, key=ids.get)

    def inputs(keys):
        return dict(features=[faces[p, 0]['vector'] for p in keys], years=[photos[p]['year'] for p in keys],
                    blocks=[numbers[block[p]] for p in keys])

    named, wrong, tried, mistaken = (defaultdict(set) for _ in range(4))
    for current in range(ROUNDS):
        train, questions, count, seen = [], [], Counter(), set()
        for p in order:
            m, b = examples[p], block[p]
            if turn[b] == current:
                questions.append(p)
            elif count[m] < 64 and (m, b) not in seen:
                train.append(p)
                count[m] += 1
                seen.add((m, b))
        if not train or not questions:
            continue
        gallery = Gallery(**inputs(train), members=[codes[examples[p]] for p in train],
                          cases=list(range(1, 1+len(train))))
        for p, ranking in zip(questions, gallery.rank(**inputs(questions))):
            b, truth = block[p], codes[examples[p]]
            given = sure(ranking, limits)
            if given:
                named[given].add(b)
                if given != truth:
                    wrong[given].add(b)
            # Members are scored independently: without the true person this is the ranking of a stranger's face.
            others = [e for e in ranking if e.member != truth]
            for e in others:
                tried[e.member].add(b)
            given = sure(others, limits)
            if given:
                mistaken[given].add(b)
    result = {}
    for m, n in codes.items():
        checked, errors, strangers, false = (len(x[n]) for x in (named, wrong, tried, mistaken))
        result[m] = dict(checked=checked, wrong=errors, upper=upper(checked, errors),
                         strangers=strangers, mistaken=false, strangerUpper=upper(strangers, false),
                         # Too few cases to pass even without an error: that is no exam yet.
                         enough=within(checked, 0, WRONG) and within(strangers, 0, STRANGERS),
                         passed=within(checked, errors, WRONG) and within(strangers, false, STRANGERS))
    return result
