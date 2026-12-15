"""Group recurring faces separately from the six examples shown to an administrator."""
from collections import defaultdict
import numpy as np


def recurring(keys, faces, photos, separate=()):
    if not keys:
        return []
    apart = defaultdict(set)
    for left,right in separate:
        apart[tuple(left)].add(tuple(right))
        apart[tuple(right)].add(tuple(left))

    def event(k):
        return photos[k[0]]['event']

    # Start with clear co-occurrences. Seeing two people in the same picture
    # supplies a stronger separation constraint than a similarity score.
    keys = sorted(keys, key=lambda k: (not faces[k]['strong'], -faces[k]['size'], k))
    vectors = np.asarray([faces[k]['vector'] for k in keys], dtype=np.float32)
    centres = []
    cores, sets, pictures, vetoes, names, impossible = [], [], [], [], [], []
    weak = set()

    def fits(a,b):
        return (not pictures[a] & pictures[b] and not vetoes[a] & sets[b]
                and len(names[a] | names[b]) <= 1
                and not (names[a] | names[b]) & (impossible[a] | impossible[b]))

    def join(a,b):
        sets[a].update(sets[b])
        pictures[a].update(pictures[b])
        names[a].update(names[b])
        impossible[a].update(impossible[b])
        vetoes[a].update(vetoes[b])
        sets[b].clear()

    # Each new face only compares with cores. Attached faces never become
    # bridges. Cap reference work independently of the size of the group.
    for start in range(0,len(keys),128):
        previous = len(centres)
        scores = vectors[start:start+128] @ vectors[centres].T
        for offset,row in enumerate(scores):
            n = start+offset
            k = keys[n]
            rivals = [centres[i] for i in np.flatnonzero(row >= .45)]
            rivals.extend(i for i in centres[previous:] if vectors[n] @ vectors[i] >= .45)
            who = faces[k].get('known')
            sets.append({k})
            pictures.append({k[0]})
            names.append({who} if who else set())
            impossible.append(set(photos[k[0]].get('ineligible',())))
            vetoes.append(apart[k])
            choices = []
            for g in rivals:
                if not sets[g] or not fits(n,g):
                    continue
                dots = vectors[cores[g]] @ vectors[n]
                dense = min(dots) >= .56
                support = {event(keys[t]) for t,d in zip(cores[g],dots) if d >= .56}
                if dense or len(support)>=3:
                    choices.append((float(dots.mean()),int(g),dense))
            choices.sort(reverse=True)
            cores.append([n])
            if not choices or len(choices)>1 and choices[0][0]-choices[1][0]<.05:
                centres.append(n)
                continue
            score,g,dense = choices[0]
            join(g,n)
            if dense and len(cores[g]) < 8 and event(k) not in {event(keys[t]) for t in cores[g]}:
                cores[g].append(n)
            if not dense or score<.62:
                weak.add(k)

    candidates = [i for i,group in enumerate(sets) if len(group)>=2]
    # Merge only mutual, well-separated best matches of dense cores.
    best = {}
    if candidates:
        matrix = vectors[candidates]
        for a in candidates:
            pairs = []
            for pos in np.flatnonzero(matrix @ vectors[a] >= .50):
                b = candidates[pos]
                if a == b or not fits(a,b):
                    continue
                dots = vectors[cores[a]] @ vectors[cores[b]].T
                if dots.min()>=.50 and dots.mean()>=.60:
                    pairs.append((float(dots.mean()),b))
            pairs.sort(reverse=True)
            if pairs and (len(pairs)==1 or pairs[0][0]-pairs[1][0]>=.05):
                best[a] = pairs[0][1]
    for a,b in best.items():
        if a<b and best.get(b)==a and fits(a,b):
            join(a,b)

    def card(group):
        ordered = sorted(group)
        shown, years, events = [],set(),set()
        for i in range(min(6,len(group))):
            def priority(k):
                return (i==5 and k in weak, photos[k[0]]['year'] not in years, event(k) not in events,
                        faces[k]['strong'], faces[k]['size'])
            k = max((k for k in ordered if k not in shown),key=priority)
            shown.append(k)
            years.add(photos[k[0]]['year'])
            events.add(event(k))
        return dict(members=ordered, faces=shown, uncertain=[k for k in shown if k in weak],
                    occasions=len({event(k) for k in group}))

    result = [card(g) for g in sets if len(g)>=2 and len({event(k) for k in g})>=2]
    return sorted(result,key=lambda g:(-len(g['members']),-g['occasions'],g['members'][0]))
