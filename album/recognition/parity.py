"""Private comparison of two withheld replays. Only counts leave this module.

Supply the baseline's card face IDs translated into the saved-ID namespace.
The caller computes both baselines from one snapshot and excludes all parent
decisions from the old ranking. Never use the active review queue as truth.
"""
from collections import Counter
import math


def upper95(errors, n):
    """One-sided binomial bound. Conditional on independently sampled units."""
    if not 0 <= errors <= n:
        raise ValueError
    if n == 0:
        return None
    if errors == n:
        return 1.
    if not errors:
        return -math.expm1(math.log(.05)/n)
    lo, hi = 0., 1.
    for _ in range(52):
        p = (lo+hi)/2
        if p == 1:
            break
        terms = [math.lgamma(n+1)-math.lgamma(i+1)-math.lgamma(n-i+1)
                 + i*math.log(p)+(n-i)*math.log1p(-p) for i in range(errors+1)]
        peak = max(terms)
        if peak+math.log(sum(math.exp(t-peak) for t in terms)) > math.log(.05):
            lo = p
        else:
            hi = p
    return hi


def offers(cards):
    by_face = {}
    for card in cards:
        for key in card['faces']:
            key = tuple(key) if isinstance(key, list) else key
            if key in by_face:
                raise ValueError('A face has two questions')
            by_face[key] = card.get('person')
    return by_face


def compare(saved, placements, replay, baseline, unchanged, blocks, unresolved=0):
    """Compare by saved ID. A lost placement stays in the recall denominator."""
    ids = {s['id'] for s in saved}
    if (len(ids) != len(saved) or len(placements) != len(ids)
            or {p['id'] for p in placements} != ids or not set(unchanged) <= ids
            or type(unresolved) is not int or unresolved < 0):
        raise ValueError('Incomplete accounting')
    reasons = Counter()
    refs = {}
    rows = {(r['photo'], r['index']):r for r in replay['faces']}
    if len(rows) != len(replay['faces']) or any(r.get('saved') or r.get('source') == 'parent'
                                             for r in rows.values()):
        raise ValueError('Expected a replay without saved answers')
    for placement in placements:
        if ('ref' in placement) == ('unplaced' in placement):
            raise ValueError
        if 'ref' in placement:
            refs[placement['id']] = tuple(placement['ref'])
        else:
            why = placement['unplaced']
            if why not in ('not_in_plan','geometry','collision','ambiguous','missing'):
                raise ValueError
            reasons[why] += 1
    if (len(set(refs.values())) != len(refs) or not set(refs.values()) <= rows.keys()
            or any(refs[s['id']][0] != s['photo'] for s in saved if s['id'] in refs)):
        raise ValueError('Incompatible readings')
    current = replay['cards'] + replay['unknown']
    old, new = offers(baseline), offers(current)
    if not set(new) <= rows.keys():
        raise ValueError('Invalid question reference')
    confirmed = [s for s in saved if s['is'] is not None]
    result = dict(saved=len(ids), placed=len(refs), unresolved_before_planning=unresolved,
                  unchanged=len(unchanged), unchanged_placed=len(set(unchanged)&refs.keys()),
                  reasons=dict(reasons), confirmed=len(confirmed),
                  vetoes=sum(len(s['is_not']) for s in saved))
    for label, cards, lookup in [('previous',baseline,old),
                                 ('new',current,{k:new[v] for k,v in refs.items() if v in new})]:
        result[label] = dict(cards=len(cards), faces=sum(len(c['faces']) for c in cards),
                             offered=sum(s['id'] in lookup for s in confirmed),
                             correct_offer=sum(lookup.get(s['id'])==s['is'] for s in confirmed),
                             repeated_veto=sum(lookup.get(s['id']) in s['is_not'] for s in saved))
    sure, wrong = [], []
    for s in saved:
        if s['id'] not in refs:
            continue
        suggestion = rows[refs[s['id']]].get('suggestion')
        if not suggestion or suggestion['strength'] != 'sure':
            continue
        m = suggestion['person']
        if s['is'] is None and not s['nobody'] and m not in s['is_not']:
            continue
        sure.append(s['id'])
        if m != s['is']:
            wrong.append(s['id'])
    n = len({blocks[i] for i in sure})
    errors = len({blocks[i] for i in wrong})
    result['sure'] = dict(checked=len(sure), wrong=len(wrong), blocks=n, wrong_blocks=errors,
                          face_upper95=upper95(len(wrong),len(sure)), block_upper95=upper95(errors,n))
    return result


def measure(data, readings, dimensions, baseline, unchanged, blocks, unresolved=0, planner=None):
    """Use one frozen generation for both placement and the fully blinded replay."""
    if planner is None:
        from .plan import plan as planner
    if data['interface'] != 2 or 'answers' in data:
        raise ValueError
    placed = planner(data, readings, dimensions)
    replay = planner(dict(data, saved=[]), readings, dimensions)
    return compare(data['saved'], placed['placements'], replay, baseline,
                   unchanged, blocks, unresolved)
