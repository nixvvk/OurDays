"""Associate names with normalized upright positions. No service access."""
from collections import defaultdict
from math import isfinite
import numpy as np


def candidates(items, hint):
    """Return all plausible overlaps for a normalized hint."""
    x, y, d = (hint[k] for k in ("x", "y", "size"))
    if not all(isfinite(v) and 0 <= v <= 1 for v in (x, y, d)) or not d:
        return []
    fits = []
    for i, face in enumerate(items):
        if not .38 <= d / face["size"] <= 2.4:
            continue
        dx = (face["x"] - x) / face.get("width", face["size"])
        dy = (face["y"] - y) / face.get("height", face["size"])
        if dx*dx + dy*dy <= .55**2:
            fits.append(i)
    return fits


def locate(items, hint):
    fits = candidates(items, hint)
    return fits[0] if len(fits) == 1 else None


def attribute(photos, readings, people, hints, answers):
    assigned, blocked, latest = {}, set(), {}
    family = {k for k, kind in people.items() if kind in ("member", "known")}
    for answer in sorted(answers, key=lambda a: a["at"]):
        photo = answer["photo"]
        if photo not in photos:
            continue
        if answer["kind"] not in ("is", "is_not", "nobody"):
            raise ValueError
        index = locate(readings[photo], answer)
        if index is None:
            # Never guess which current detection a previous veto belonged to.
            blocked.update((photo, i) for i in range(len(readings[photo])))
            continue
        latest[(photo, index)] = answer
    for key, a in latest.items():
        blocked.add(key)
        if a["kind"] == "is" and a.get("person") in family:
            assigned[key] = (a["person"], "parent")

    return library(photos, readings, family, hints, assigned, blocked)


def library(photos, readings, family, hints, assigned, blocked):
    claims = defaultdict(set)
    for hint in hints:
        photo, member = hint["photo"], hint["person"]
        if photo not in photos or member not in family or member not in photos[photo]["names"]:
            continue
        if photos[photo].get("suggested"):
            continue
        i = locate(readings[photo], hint)
        if i is not None:
            claims[photo, i].add(member)
        else:
            # Ambiguous positions must not turn into 'single' evidence.
            blocked.update((photo, j) for j in range(len(readings[photo])))
    taken = {(p, m) for (p, _), (m, _) in assigned.items()}
    duplicates = defaultdict(set)
    for key, names in claims.items():
        for m in names:
            duplicates[key[0], m].add(key)
    for key, names in claims.items():
        if key in blocked:
            continue
        p = key[0]
        if len(names) == 1:
            m = next(iter(names))
            if (p, m) not in taken and len(duplicates[p, m]) == 1:
                assigned[key] = (m, "position")
                continue
        blocked.add(key)
    for p, photo in photos.items():
        names = photo["names"]
        if photo.get("suggested"):
            continue  # the album proposed a name here: it must not learn from its own guess
        key = (p, 0)
        if (key not in assigned and key not in blocked and len(names) == 1 and
                names[0] in family and len(readings[p]) == 1 and readings[p][0]["usable"]):
            assigned[key] = (names[0], "single")
    return assigned, blocked


def assign_inside(names, scores, threshold, margin):
    """Optional experimental simultaneous match. No second choice on a collision."""
    edges = [(i, m, value) for i, ranks in scores.items()
             for m, value in ranks.items() if m in names]
    return {i: (m, "inside") for i, m, value in edges
            if value >= threshold and not any(
                other > value - margin for j, n, other in edges if (i == j) != (m == n))}


def anchors(assigned, faces):
    """Limit to sharp, coherent references. Never change the parent's labels."""
    pools = defaultdict(list)
    for key, (member, source) in assigned.items():
        if faces[key]["strong"] and source in ("parent", "position", "single"):
            pools[member].append(key)
    trusted = {}
    for member, keys in pools.items():
        # Require a neighbour when there is enough material. Work in bounded
        # chunks even when almost the whole library belongs to one person.
        sample = keys[:128]
        matrix = np.array([faces[k]["vector"] for k in sample])
        for start in range(0, len(keys), 512):
            part = keys[start:start+512]
            sims = np.array([faces[k]["vector"] for k in part]) @ matrix.T
            for i, key in enumerate(part):
                if start+i < len(sample):
                    sims[i, start+i] = -1
                if len(keys) < 4 or sims[i].max() >= .35:
                    trusted[key] = member
    return trusted


def saved_states(saved, family):
    """The service supplies final states. Reject inconsistent input as a unit."""
    if type(saved) is not list:
        raise ValueError
    ids, positives = set(), set()
    for entry in saved:
        key, photo = entry['id'], entry['photo']
        person, excluded, nobody = entry['is'], entry['is_not'], entry['nobody']
        if (not all(isinstance(s, str) and s.strip() for s in (key, photo)) or key in ids
                or type(nobody) is not bool or type(excluded) is not list
                or not all(isinstance(m, str) and m in family for m in excluded)
                or len(excluded) != len(set(excluded))
                or (person is not None and (not isinstance(person, str) or person not in family
                    or nobody or person in excluded or (photo, person) in positives))
                or any(type(entry[k]) is not int or entry[k] <= 0 for k in ('width', 'height'))
                or any(type(entry[k]) not in (int, float) or not 0 <= entry[k] <= 1
                       for k in ('x', 'y', 'size')) or not entry['size']):
            raise ValueError
        ids.add(key)
        if person is not None:
            positives.add((photo, person))
    return saved


def place(photos, readings, dimensions, people, hints, saved):
    """Keep immutable IDs outside the detector. A card reference lasts one plan."""
    family = {k for k, kind in people.items() if kind in ('member', 'known')}
    assigned, blocked, linked, placements = {}, set(), {}, []
    claims = defaultdict(list)
    disputed = set()
    for entry in saved_states(saved, family):
        p = entry['photo']
        result = dict(id=entry['id'])
        placements.append(result)
        if p not in photos:
            result['unplaced'] = 'not_in_plan'
            continue
        w, h = dimensions[p]
        if w is None and h is None and not readings[p]:
            result['unplaced'] = 'missing'
            continue
        if any(type(n) is not int or n <= 0 for n in (w, h)):
            raise ValueError
        if abs(w*entry['height'] - h*entry['width'])*100 > h*entry['width']:
            result['unplaced'] = 'geometry'
            continue
        hits = candidates(readings[p], entry)
        if len(hits) != 1:
            disputed.update((p, i) for i in hits)
            result['unplaced'] = 'ambiguous' if hits else 'missing'
            continue
        claims[p, hits[0]].append((entry, result))

    for key, entries in claims.items():
        p, i = key
        for entry, result in entries:
            if len(entries) != 1 or key in disputed:
                result['unplaced'] = 'collision'
                continue
            # A surviving neighbour can fall inside the broad hint radius.
            # Saved answers need a closer fit than library hints.
            w, h = dimensions[p]
            f = readings[p][i]
            distance2 = ((f['x']-entry['x'])*w)**2 + ((f['y']-entry['y'])*h)**2
            if (distance2 > (.25*entry['size']*max(w, h))**2 or
                    not .67 <= f['size']/entry['size'] <= 1.5):
                result['unplaced'] = 'missing'
                continue
            result['ref'] = [p, i]
            linked[key] = entry['id']
            blocked.add(key)
            if entry['is'] is not None:
                assigned[key] = (entry['is'], 'parent')

    # Unplaced vetoes cannot safely be associated with any particular face.
    # Preserve other parents' fixed labels, suppress inference on this photo.
    for entry, result in zip(saved, placements):
        p = entry['photo']
        if 'unplaced' in result and p in photos:
            blocked.update((p, i) for i in range(len(readings[p])))
    library(photos, readings, family, hints, assigned, blocked)
    return assigned, blocked, linked, placements
