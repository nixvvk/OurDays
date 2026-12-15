"""Review-only retrieval for the interface-2 planner."""
from collections import defaultdict

from .guided import guided_round
from .named import batches, named_cards


def _nearby(photos, faces, labels, blocked, ranks, known, rows, limits):
    """A first confirmation can find neighbours, even with no other event.

    The gallery deliberately excludes the query event. This fallback may
    ask a question, never grant 'sure', change classification or supply an
    example. Preserve existing cross-event suggestions and ambiguous claims.
    """
    refs = defaultdict(list)
    present = set()
    for key, (member, source) in labels.items():
        p = key[0]
        present.add((p, member))
        if source == 'parent' and faces[key]['strong']:
            refs[photos[p]['event']].append((key, member))
    for key, row in rows.items():
        p = key[0]
        local = refs.get(photos[p]['event'])
        if not local or key in blocked or key in labels or not row['usable'] or row['suggestion']:
            continue
        scores = {}
        for ref, member in local:
            # A person already present can veto a close rival, but cannot win.
            value = float(faces[key]['vector'] @ faces[ref]['vector'])
            scores[member] = max(scores.get(member, 0), value)
        if not scores:
            continue
        member = max(scores, key=scores.get)
        best = scores[member]
        if (best < max(.53, limits.review) or (p, member) in present
                or member in photos[p]['names'] or member in photos[p].get('ineligible', ())):
            continue
        for r in ranks.get(key, ()):
            other = known[r.member-1]
            scores[other] = max(scores.get(other, 0), r.score)
        if any(other != member and best - value < limits.margin for other, value in scores.items()):
            continue
        yield key, member, best


def schedule(photos, faces, labels, blocked, ranks, known, rows, matches, limits):
    """Preserve the full pool separately from the service's short rounds."""
    by_key = {(r['photo'], r['index']): r for r in rows}
    choices = {}
    reserved = set()

    def consider(key, member, score):
        reserved.add(key)
        pair = key[0], member
        if pair not in choices or score > choices[pair][0]:
            choices[pair] = score, key

    for card in matches:
        for key in card['faces']:
            consider(key, card['person'], ranks[key][0].score)
    for key, member, score in _nearby(photos, faces, labels, blocked, ranks, known, by_key, limits):
        consider(key, member, score)

    # Don't use a tag on a group photo to overwrite another person's match.
    # Ask about the strongest face per photo/name, never its runner-up.
    named = named_cards(photos, faces, labels, blocked, ranks, known, reserved)
    for card in named:
        for key in card['faces']:
            by_key[key]['suggestion'] = None
    pools = defaultdict(list)
    quality = {}
    for (_, member), (score, key) in choices.items():
        row = by_key[key]
        if not row['suggestion']:
            row['suggestion'] = dict(person=member, strength='ask')
        pools[member].append(key)
        quality[key] = score
    ranked = []
    for member, keys in pools.items():
        keys.sort(key=lambda k: (-quality[k], k))
        for batch in batches(keys, faces):
            support = sum(quality[k] for k in batch)
            occasions = len({photos[p]['event'] for p, _ in batch})
            priority = (-support, -occasions, member, batch[0])
            card = dict(kind='match', person=member, faces=batch, why='possible_match')
            ranked.append((priority, card))
    cards = [card for _, card in sorted(ranked, key=lambda pair: pair[0])] + named
    # The full list starts with exactly the same questions as Quick setup.
    # The service calls guided_round to stop early and enforce the round cap.
    first = guided_round(cards, rows, photos, 1)
    chosen = {id(card) for card in first}
    return first + [c for c in cards if id(c) not in chosen], reserved
