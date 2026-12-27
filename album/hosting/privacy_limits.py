"""What the family's answers teach the check for private photos. Pure arithmetic: no photos, no database.

The numbers are in screening.py. The rules, in short:
- a limit rises only as far as several Safe answers reach, and one click on many photos is worth a few of them,
- a Hide holds its limit down at once, until many newer Safe answers on photos with the same or a higher score,
- the limits for exposed genitals never rise: only a Hide moves them, and no Safe answer outweighs it,
- the scene limit needs answers of both kinds, about photos that no body zone held.
Only steps of .05 are saved, never a score."""
from collections import Counter
from math import floor
from typing import NamedTuple

try:
    from . import screening
except ImportError:
    import screening


STEPS = 20
LOWEST = 4  # .20: a Hide below it is a miss of the reader and says nothing about a limit.
LABELS = dict(zip(('female', 'male', 'breast'), screening.ZONES))


class Example(NamedTuple):
    scores: dict
    answer: str
    reason: str = None
    order: int = None   # later answers have a higher number
    click: str = None   # the same for all photos of one decision


def step(value):
    return floor(value*STEPS)


def signals(scores):
    return [k for k in screening.ZONES if step(scores[k]) >= LOWEST]


def cause(example):
    """The body zone a Hide is about. Without a reason: the zone that stands out most, so the photo stays held."""
    zone = LABELS.get(example.reason)
    found = signals(example.scores)
    if zone or not found:
        return zone
    return max(found, key=lambda k: example.scores[k]-screening.START[k])


def quiet(scores, limits):
    """No sign of genitals from their shipped start on. Only then an answer may be about clothes or the scene."""
    return all(scores[k] < min(limits[k], screening.START[k]) for k in screening.GENITALS)


def about(example, zone, limits):
    """Whether this Safe answer says something about the limit of the zone."""
    if zone in screening.GENITALS or step(example.scores[zone]) < LOWEST:
        return False
    return LABELS.get(example.reason, zone) == zone and quiet(example.scores, limits)


def counted(rows):
    """[(step, order)] from the highest step down. One click never fills the number by itself."""
    clicks, result = Counter(), []
    for level, order, click in sorted(rows, key=lambda r: (-r[0], -r[1])):
        if click is not None:
            clicks[click] += 1
            if clicks[click] > screening.ONE_CLICK:
                continue
        result.append((level, order))
    return result


def standing(hides, safe):
    """The Hide answers that newer Safe answers have not outweighed."""
    return [level for level, order in hides
            if len(counted(r for r in safe if r[0] >= level and r[1] > order)) < screening.OUTWEIGH]


def reach(safe, needed):
    """The limit that lets the photo pass which `needed` answers reach, or None."""
    rows = counted(safe)
    return rows[needed-1][0]+1 if len(rows) >= needed else None


def fit(examples, prior=None, *, lost=None, gone=False):
    """The next rule. `lost` is the number of the last Hide whose photo can no longer be read: its guard stays in
    `prior`. `gone` says the same of a Safe answer, and keeps the limits it may have raised."""
    prior = prior or {}
    rows = [Example(*e) for e in examples]
    rows = [e if e.order is not None else e._replace(order=n) for n, e in enumerate(rows)]
    hides = [(e, cause(e)) for e in rows if e.answer == 'hide']
    safe = [e for e in rows if e.answer == 'keep']
    current = prior.get('ruleVersion') == screening.RULE_VERSION
    before = prior.get('thresholds', {}) if current else {}
    # Limits of a version that raised them after one answer. They stay, below every guard and bound.
    inherited = prior.get('inherited', before)
    inherited = {k: min(inherited.get(k, .20), screening.TOP[k]) for k in screening.ZONES}
    base = screening.limits({})
    thresholds, ceilings, misses = {}, {}, 0
    for zone in screening.ZONES:
        told = [(step(e.scores[zone]), e.order, e.click) for e in safe if about(e, zone, base)]
        guards = [(step(e.scores[zone]), e.order) for e, k in hides if k == zone]
        misses += sum(level < LOWEST for level, _ in guards)
        guards = [g for g in guards if g[0] >= LOWEST]
        known = step(prior.get('ceilings', {}).get(zone, .70))
        if lost is not None and known < 14:
            guards.append((known, lost))
        ceiling = min([14, *standing(guards, told)])
        level = max(step(screening.START[zone]), step(inherited[zone]), reach(told, screening.SAFE_ANSWERS) or 0,
                    step(before.get(zone, 0)) if gone else 0)
        ceilings[zone] = ceiling/STEPS
        thresholds[zone] = min(level, ceiling, step(screening.TOP[zone]))/STEPS
    result = dict(thresholds=thresholds, ceilings=ceilings, inherited=inherited, ruleVersion=screening.RULE_VERSION,
                  misses=max(misses, prior.get('misses', 0)))
    return dict(result, **scene(safe, hides, prior, screening.limits(result), lost, gone))


def _scene_safe_eligible(example, limits, low):
    if example.reason or not quiet(example.scores, limits):
        return False
    if screening.has_scene_scores(example.scores):
        if any(example.scores[k] >= cut for k, cut in screening.DIRECT_EXTRA):
            return False
        if example.scores[screening.ZONES[2]] >= screening.breast_limit(limits):
            return False
        # Safe answers on outdoor photos already cleared by the second sign do not loosen indoor scene holds.
        if not screening.scene_confirmed(example.scores):
            return False
    elif any(example.scores[k] >= limits[k] for k in screening.ZONES):
        return False
    return step(example.scores['context']) >= low


def scene(safe, hides, prior, limits, lost, gone):
    low, high = map(step, screening.SCENE_RANGE)
    start = step(screening.START['context'])
    told = [(step(e.scores['context']), e.order, e.click) for e in safe if _scene_safe_eligible(e, limits, low)]
    guards = [(step(e.scores['context']), e.order) for e, zone in hides
              if not zone and step(e.scores['context']) >= low]
    enough = len(guards) >= screening.SCENE_HIDE
    earlier = prior.get('context')
    known = step(prior.get('contextCeiling', high/STEPS))
    if lost is not None and known < high:
        guards.append((known, lost))
    left = sorted(standing(guards, told))
    ceiling = min([high, *left])
    level = reach([r for r in told if r[0] >= start], screening.SCENE_SAFE)
    if level is None and gone and earlier is not None:
        level = step(earlier)
    if level is None or not (enough or lost is not None and earlier is not None):
        return dict(context=None, contextCeiling=ceiling/STEPS)
    if not enough:
        level = min(level, step(earlier))
    below = [n for n in left if n < start]
    if len(below) >= screening.SCENE_HIDE:
        level = below[-screening.SCENE_HIDE]
    elif below:
        level = min(level, start)
    else:
        level = min(level, ceiling)
    return dict(context=max(low, min(level, high))/STEPS, contextCeiling=ceiling/STEPS)
