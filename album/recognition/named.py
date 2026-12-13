"""Questions about photo-level tags. A proposed name is never training evidence."""
from collections import Counter, defaultdict

import numpy as np


def batches(keys, faces):
    """Keep dissimilar and overflow examples for a later card."""
    # Bounded batches avoid comparing a long list of unrelated faces pairwise.
    for offset in range(0, len(keys), 256):
        part = keys[offset:offset+256]
        vectors = np.asarray([faces[k]['vector'] for k in part])
        free = np.ones(len(part), dtype=bool)
        for i, key in enumerate(part):
            if not free[i]:
                continue
            free[i] = False
            near = np.flatnonzero(free & ((vectors @ vectors[i]) >= .53))[:11]
            free[near] = False
            yield [key] + [part[j] for j in near]


def named_cards(photos, faces, labels, blocked, ranks, known, reserved=()):
    """Ask one best example per person/event first. Keep other examples in reserve."""
    allowed = set(known)
    taken, counts, covered = set(), Counter(), set()
    for (p, _), (m, source) in labels.items():
        if source in ('parent', 'position'):
            taken.add((p, m))
            counts[m] += 1
            covered.add((m, photos[p]['year']//5))

    candidates = []
    for key, face in faces.items():
        p, _ = key
        photo = photos[p]
        if not photo['named'] or not face['usable'] or key in blocked or key in reserved:
            continue
        label, source = labels.get(key, (None, None))
        if source in ('parent', 'position'):
            continue
        scores = {known[r.member-1]: r.score for r in ranks.get(key, ())}
        for m in set(photo['names']) & allowed:
            if (p, m) in taken or (label and label != m):
                continue
            priority = (source != 'single', -scores.get(m, -1), not face['strong'], -face['size'])
            candidates.append((priority, counts[m], m, key))
    used, events = set(), set()
    pools = defaultdict(list)
    for _, _, m, key in sorted(candidates):
        p = key[0]
        event = photos[p]['event']
        if key in used or (p, m) in taken:
            continue
        repeat = (m, event) in events
        events.add((m, event))
        used.add(key)
        taken.add((p, m))
        pools[repeat, m, photos[p]['year']//5].append(key)

    questions = []
    for (repeat, m, era), keys in pools.items():
        for i, group in enumerate(batches(keys, faces)):
            order = (repeat, i > 0, (m, era) in covered, counts[m], era, m, i)
            card = dict(kind='named', person=m, faces=group, why='named_in_library')
            questions.append((order, card))
    return [card for _, card in sorted(questions, key=lambda pair: pair[0])]
