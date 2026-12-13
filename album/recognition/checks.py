"""Private, read-only corroboration and blinded question selection.

The service needs neither NumPy nor the model. No prediction can name a face.
"""
from collections import Counter, defaultdict
from secrets import SystemRandom

from .matcher import Gallery


def screen(plan, people, photos, blocks, readings, feedback):
    """Return only primary sure matches, split by support from parent answers."""
    if plan['interface'] != 2 or plan['names']:
        raise ValueError('Expected a review-only plan')
    codes = {name: n for n, name in enumerate(sorted(people), 1)}
    disputed = {feedback[x['id']]['photo'] for x in plan['placements'] if 'unplaced' in x}
    rows = {(r['photo'], r['index']): r for r in plan['faces']}
    refs, negative, present, claims = [], defaultdict(list), set(), Counter()

    def face(key):
        return readings[key[0]][key[1]]

    def features(keys):
        return dict(features=[face(k)['vector'] for k in keys],
                    blocks=[blocks[p] for p, _ in keys], years=[photos[p]['year'] for p, _ in keys])

    for key, row in rows.items():
        p = key[0]
        if row['person']:
            present.add((p, row['person']))
        if row['suggestion']:
            claims[p, row['suggestion']['person']] += 1
        if p in disputed or row['saved'] is None:
            continue
        a = feedback[row['saved']]
        if a['photo'] != p:
            raise ValueError('Stale answer')
        if (row['source'] == 'parent' and row['person'] == a['is']
                and row['usable'] and face(key)['strong']):
            refs.append(key)
        if a['nobody']:
            negative[None].append(face(key)['vector'])
        for name in a['is_not']:
            negative[name].append(face(key)['vector'])

    proposals, candidates = {}, []
    for card in plan['cards']:
        if card['kind'] != 'match':
            continue
        m = card['person']
        for k in card['faces']:
            key = tuple(k)
            p, row = key[0], rows[key]
            if (m not in codes or m in photos[p]['names'] or m in photos[p].get('ineligible', ())
                    or (p, m) in present or p in disputed
                    or row['saved'] is not None or not row['usable'] or row['person'] is not None
                    or row['suggestion'] != dict(person=m, strength='sure')):
                continue
            proposals[key] = m
            if face(key)['strong'] and claims[p, m] == 1:
                candidates.append(key)

    verified = set()
    if refs and candidates:
        parents = Gallery(**features(refs), members=[codes[rows[k]['person']] for k in refs],
                          cases=list(range(1, len(refs)+1)))
        for key, ranks in zip(candidates, parents.rank(**features(candidates))):
            m = proposals[key]
            if (len(ranks) < 2 or ranks[0].member != codes[m] or len(ranks[0].examples) < 3
                    or ranks[0].score < .60 or ranks[0].score - ranks[1].score < .10):
                continue
            # A high individual rival can be concealed by a weak average.
            v = face(key)['vector']
            if any(float(v @ face(k)['vector']) >= ranks[0].score - .10 for k in refs
                   if blocks[k[0]] != blocks[key[0]] and rows[k]['person'] != m):
                continue
            if any(float(v @ other) >= .60 for group in (None, m) for other in negative[group]):
                continue
            verified.add(key)
    return proposals, verified


def draw(proposals, verified, rng=None):
    """Up to four short rounds, reserving ten slots for random checks.

    Sample uniformly within each person, visiting people in random order
    before taking second examples. Never pick controls by appearance.
    """
    rng = rng or SystemRandom()
    uncertain = sorted(set(proposals) - verified)
    rng.shuffle(uncertain)
    uncertain = uncertain[:30]
    by_person = defaultdict(list)
    for k in sorted(verified):
        by_person[proposals[k]].append(k)
    for pool in by_person.values():
        rng.shuffle(pool)
    controls = []
    while by_person and len(controls) < 10:
        names = sorted(by_person)
        rng.shuffle(names)
        for name in names:
            pool = by_person[name]
            controls.append(pool.pop())
            if not pool:
                del by_person[name]
            if len(controls) == 10:
                break
    # Mix at random within each round so verification looks like review.
    batches = max(1, (len(uncertain) + len(controls) + 9)//10)
    mixed = [[] for _ in range(batches)]
    for i, key in enumerate(uncertain + controls):
        mixed[i % batches].append(key)
    for part in mixed:
        rng.shuffle(part)
    # Distribute controls over ten-question boundaries even in a short last round.
    return [(key, proposals[key], key in verified) for part in mixed for key in part]
