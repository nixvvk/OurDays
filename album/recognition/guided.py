"""Choose a short round from a full interface-2 plan. No model or storage imports."""
from collections import Counter, defaultdict

ROUND_SIZE = 10
NORMAL_ROUNDS = 3
MAX_ROUNDS = 5


def guided_round(cards, rows, photos, number):
    """Call on a fresh plan at the start of each round, using its photo lookup.

    The album owns the round number and the decision to continue. Rounds four
    and five are opt-in. The return value contains only cards from this plan.
    """
    if type(number) is not int or number < 1:
        raise ValueError
    if number > MAX_ROUNDS:
        return []
    covered, seen, sure = set(), defaultdict(set), set()
    for r in rows:
        photo = photos[r['photo']]
        if r['source'] in ('parent', 'position'):
            covered.add((r['person'], photo['year']//5))
            seen[r['person']].add(photo['event'])
        if r['suggestion'] and r['suggestion']['strength'] == 'sure':
            sure.add((r['photo'], r['index']))

    # One new era per seed card. Don't ask about a burst repeatedly just
    # because the largest source library contains more tagged photos.
    seeds, matches, turns = [], [], Counter()
    for i, card in enumerate(cards):
        member = card['person']
        keys = card['faces']
        if card['kind'] == 'named':
            band = member, photos[keys[0][0]]['year']//5
            if band not in covered and any(photos[p]['event'] not in seen[member] for p, _ in keys):
                seeds.append(card)
                covered.add(band)
        elif len(keys) >= 2 or tuple(keys[0]) in sure:
            # Give each person a turn among sizeable matches before returning
            # to the same person. Within a tier respect the worker's ranking.
            tier = len(keys) < 4
            matches.append(((tier, turns[member, tier], i), card))
            turns[member, tier] += 1
    ranked = [card for _, card in sorted(matches, key=lambda pair: pair[0])]
    # Most slots go to missing photo names. An import with no matches yet
    # can use the entire round to establish its first examples.
    take = min(len(ranked), ROUND_SIZE - min(len(seeds), 2))
    return (ranked[:take] + seeds[:ROUND_SIZE-take] + ranked[take:])[:ROUND_SIZE]


def setup_round(plan, photos, number, *, skipped=(), continue_after_three=False):
    """Prepare a service-side step without changing the worker file format.

    Ask for clear examples from different events before spending the first
    round on someone without references. A parent can skip any such prompt.
    Pass the current plan's photo lookup and explicit skip choices, never
    browser-provided labels. The service must still check the plan revision.
    """
    if plan['interface'] != 2 or type(number) is not int or number < 1:
        raise ValueError
    if number > MAX_ROUNDS or (number > NORMAL_ROUNDS and not continue_after_three):
        return dict(step='pause', examples=[], cards=[])
    if number == 1:
        seen = defaultdict(set)
        for row in plan['faces']:
            if row['source'] in ('parent', 'position', 'single'):
                seen[row['person']].add(photos[row['photo']]['event'])
        requests = []
        for member, info in sorted(plan['people'].items()):
            # A burst is one occasion. An unanswered prediction is never
            # evidence, even if the worker rates the suggestion as sure.
            events = sorted(seen[member])
            have = min(info['examples'], len(events))
            if member not in skipped and have < 3:
                requests.append(dict(person=member, needed=3-have, exclude_events=events))
        if requests:
            return dict(step='examples', examples=requests, cards=[])
    cards = guided_round(plan['cards'], plan['faces'], photos, number)
    return dict(step='review' if cards else 'pause', examples=[], cards=cards)
