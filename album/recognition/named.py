"""Questions about photo-level tags. A proposed name is never training evidence."""
from collections import Counter, defaultdict


def named_cards(photos, faces, labels, blocked, ranks, known):
    """Cover missing periods first, taking one best example per person/event.

    Positions and answers already identify their subject. A provisional
    single-face label remains a useful question for a library without hints.
    """
    allowed = set(known)
    taken, counts, covered = set(), Counter(), set()
    for (p, _), (m, source) in labels.items():
        if source in ('parent', 'position'):
            taken.add((p, m))
            counts[m] += 1
            covered.add((m, photos[p]['year']//5))

    # Order candidates once. Dense bursts cannot exhaust the first pass.
    candidates = []
    for key, face in faces.items():
        p, _ = key
        photo = photos[p]
        if not photo['named'] or not face['usable'] or key in blocked:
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
        if key in used or (m, event) in events:
            continue
        events.add((m, event))
        used.add(key)
        pools[m, photos[p]['year']//5].append(key)

    # Keep a question visually coherent and cap work on very large albums.
    # A new plan may ask about the next event after an answer.
    questions = []
    for (m, era), keys in sorted(pools.items(), key=lambda item: (
            item[0] in covered, counts[item[0][0]], item[0][1], item[0][0])):
        anchor = faces[keys[0]]['vector']
        chosen = [keys[0]]
        for key in keys[1:]:
            if float(anchor @ faces[key]['vector']) >= .53:
                chosen.append(key)
                if len(chosen) == 12:
                    break
        questions.append(dict(kind='named', person=m, faces=chosen, why='named_in_library'))
    return questions


def combine(named, matches, rows):
    """A face with a library question cannot also get a speculative match."""
    used = {key for card in named for key in card['faces']}
    for row in rows:
        if (row['photo'], row['index']) in used:
            row['suggestion'] = None
    questions = list(named)
    for card in matches:
        keys = [key for key in card['faces'] if key not in used]
        if keys:
            questions.append(dict(card, faces=keys))
            used.update(keys)
    return questions
