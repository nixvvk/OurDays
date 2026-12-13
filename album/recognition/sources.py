"""Associate names with normalized upright positions. No service access."""
from collections import defaultdict
from math import isfinite
import numpy as np


def locate(items, hint):
    """Require one plausible box. Reject ambiguous overlaps rather than guessing."""
    x, y, d = (hint[k] for k in ("x", "y", "size"))
    if not all(isfinite(v) and 0 <= v <= 1 for v in (x, y, d)) or not d:
        return None
    fits = []
    for i, face in enumerate(items):
        if not .38 <= d / face["size"] <= 2.4:
            continue
        dx = (face["x"] - x) / face.get("width", face["size"])
        dy = (face["y"] - y) / face.get("height", face["size"])
        if dx*dx + dy*dy <= .55**2:
            fits.append(i)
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

    claims = defaultdict(set)
    for hint in hints:
        photo, member = hint["photo"], hint["person"]
        if photo not in photos or member not in family or member not in photos[photo]["names"]:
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
