"""Offline split and scoring for an album trial. Python 3.10+, standard library."""

from collections import Counter, defaultdict
from dataclasses import dataclass
from hashlib import sha256
from math import comb

MISSED, REVIEW, UNKNOWN = -2, -1, 0


@dataclass(frozen=True)
class Case:
    key: int  # one evaluation item, including a missed or spurious detection
    photo: int
    event: int
    era: int
    links: tuple[int, ...] = ()  # shared series, duplicate or other leakage groups


@dataclass(frozen=True)
class Assignment:
    part: str
    block: int
    era: int


def _rank(purpose, seed, key):
    if type(seed) is not int:
        raise ValueError("Use an integer seed")
    return int.from_bytes(sha256(f"{purpose}/{seed}/{key}".encode()).digest(), "big")


def split(cases, seed):
    """Keep connected cases together. The expected split by block is 60/20/20."""
    rows = list(cases)
    roots, seen = {}, {}

    def find(k):
        while roots[k] != k:
            roots[k] = roots[roots[k]]
            k = roots[k]
        return k

    for row in rows:
        fields = (row.key, row.photo, row.event, row.era, *row.links)
        if any(type(x) is not int or x <= 0 for x in fields) or row.key in roots:
            raise ValueError("Require positive numeric IDs and unique case keys")
        roots[row.key] = row.key
        groups = [("photo", row.photo), ("event", row.event)]
        groups.extend(("link", x) for x in row.links)
        for group in groups:
            a, b = find(row.key), find(seen.setdefault(group, row.key))
            roots[max(a, b)] = min(a, b)

    result = {}
    for row in rows:
        block = find(row.key)
        bucket = _rank("split", seed, block) % 5
        part = ("holdout", "validation", "train", "train", "train")[bucket]
        result[row.key] = Assignment(part, block, row.era)
    return result


def _check(plan, part, decisions, truth):
    if part not in ("validation", "holdout"):
        raise ValueError("Use validation or holdout")
    expected = {key for key, entry in plan.items() if entry.part == part}
    if not expected or set(decisions) != expected or not set(truth) <= expected:
        raise ValueError("Supply all decisions and only labels from the requested partition")
    if any(type(d) is not int or d < MISSED for d in decisions.values()):
        raise ValueError("Unknown decision code")
    if any(type(t) is not int or t < 0 for t in truth.values()):
        raise ValueError("Omit the label for unverified cases")


def _rate(num, denom):
    return num / denom if denom else None


def report(plan, part, decisions, truth):
    """All decisions count toward volume. Missing truth never counts as correct."""
    _check(plan, part, decisions, truth)
    groups, mistakes = defaultdict(list), Counter()
    for key, pred in decisions.items():
        actual, era = truth.get(key), plan[key].era
        groups["all"].append(key)
        groups[f"era/{era}"].append(key)
        if actual is not None:
            groups[f"actual/{actual}"].append(key)
            groups[f"actual/{actual}/era/{era}"].append(key)
        if pred > 0:
            groups[f"assigned/{pred}"].append(key)
            groups[f"assigned/{pred}/era/{era}"].append(key)
            if actual is not None and actual != pred:
                mistakes[f"{actual}->{pred}"] += 1

    def summarize(keys):
        counts = Counter(decisions[k] for k in keys)
        auto = [k for k in keys if decisions[k] > 0]
        verified = [k for k in auto if k in truth]
        wrong = sum(decisions[k] != truth[k] for k in verified)
        outsiders = sum(truth.get(k) == 0 for k in keys)
        members = len([k for k in keys if k in truth]) - outsiders
        false_accepts = sum(truth[k] == 0 for k in verified)
        return dict(cases=len(keys), blocks=len({plan[k].block for k in keys}),
                    auto=len(auto), review=counts[REVIEW], unknown=counts[UNKNOWN],
                    missed=counts[MISSED], unverified_auto=len(auto) - len(verified),
                    wrong=wrong, error_on_verified_auto=_rate(wrong, len(verified)),
                    verified_outsiders=outsiders, false_accepts=false_accepts,
                    false_accept_rate=_rate(false_accepts, outsiders),
                    verified_members=members, correct_auto=len(verified) - wrong,
                    member_coverage=_rate(len(verified) - wrong, members))

    return {"groups": {g: summarize(keys) for g, keys in groups.items()},
            "confusions": dict(mistakes)}


def audit_keys(plan, decisions, n, seed):
    """Uniform sample without replacement from frozen automatic holdout names."""
    _check(plan, "holdout", decisions, {})
    auto = [key for key, pred in decisions.items() if pred > 0]
    if type(n) is not int or not 1 <= n <= len(auto):
        raise ValueError("Choose a positive sample no larger than the automatic pool")
    return sorted(auto, key=lambda key: _rank("audit", seed, key))[:n]


def _upper_count(total, n, wrong):
    # Invert the hypergeometric lower tail. Keep the largest possible number
    # of errors with P(sample errors <= observed) >= 1/20. Integer arithmetic.
    low, high = wrong, total - n + wrong
    denominator = comb(total, n)
    while low < high:
        errors = (low + high + 1) // 2
        first = max(0, n - (total - errors))
        numerator = sum(comb(errors, i) * comb(total - errors, n - i)
                        for i in range(first, wrong + 1))
        if 20 * numerator >= denominator:
            low = errors
        else:
            high = errors - 1
    return low


def audit(plan, decisions, truth, n, seed):
    """One-sided 95% upper limit on error in this finite holdout pool only."""
    _check(plan, "holdout", decisions, truth)
    sample = audit_keys(plan, decisions, n, seed)
    if not set(sample) <= truth.keys():
        raise ValueError("Every sampled assignment needs independent verification")
    total = sum(v > 0 for v in decisions.values())
    wrong = sum(decisions[k] != truth[k] for k in sample)
    upper = _upper_count(total, n, wrong)
    return dict(auto=total, reviewed=n, wrong=wrong, upper_wrong_95=upper,
                upper_rate_95=upper / total, within_one_percent=100 * upper <= total)
