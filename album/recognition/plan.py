"""Standalone, deterministic planning. No network, service import, or writes to readings."""
import argparse
from collections import Counter, defaultdict
from contextlib import closing
import json
import os
from pathlib import Path
import sqlite3
import tempfile

import numpy as np

from .matcher import Gallery, Rule, decide, resolve_photo
from .read import VERSION
from .sources import attribute, anchors, assign_inside, place


def groups(keys, faces, photos, threshold):
    """Bounded anchor comparisons. A face belongs to one group at most."""
    clusters, centers, used = [], [], []
    for key in keys:
        v = faces[key]['vector']
        found = False
        if centers:
            score = np.asarray(centers[-32:]) @ v
            for i in np.argsort(-score, kind='stable'):
                if score[i] < threshold:
                    break
                j = int(i) - len(score)
                if key[0] not in used[j] and len(clusters[j]) < 12:
                    clusters[j].append(key)
                    used[j].add(key[0])
                    found = True
                    break
            if found:
                continue
        centers.append(v)
        clusters.append([key])
        used.append({key[0]})
    for cluster in clusters:
        occasions = len({photos[p]['event'] for p, _ in cluster})
        yield dict(faces=cluster, occasions=occasions)


def pet_links(unknown, faces, linked, saved, photos):
    """Match only unassigned boxes against explicit pet examples. Never emit a name."""
    pets = {item['id']: item['pet'] for item in saved if 'pet' in item}
    if not pets or not unknown:
        return []
    # One example per event first. Bound both the gallery and the query matrix.
    pools = defaultdict(list)
    for key, ident in linked.items():
        if ident in pets and faces[key]['usable']:
            pools[pets[ident]].append(key)
    refs, owners = [], []
    for pet, keys in sorted(pools.items()):
        first = {}
        for key in sorted(keys):
            first.setdefault(photos[key[0]]['event'], key)
        sample = list(dict.fromkeys([*first.values(), *sorted(keys)]))[:32]
        refs.extend(sample)
        owners.extend([pet] * len(sample))
    if not refs:
        return []
    matrix = np.asarray([faces[k]['vector'] for k in refs])
    result = []
    for start in range(0, len(unknown), 256):
        block = unknown[start:start+256]
        scores = np.asarray([faces[k]['vector'] for k in block]) @ matrix.T
        for key, row in zip(block, scores):
            best = int(row.argmax())
            score = float(row[best])
            # Ambiguity is a question for the administrator. Never substitute
            # the runner-up when the closest pet is already in this picture.
            if score < .65 or any(ref[0] == key[0] and owner == owners[best]
                                 for ref, owner in zip(refs, owners)):
                continue
            if any(owners[j] != owners[best] for j in np.flatnonzero(row > score - .10)):
                continue
            result.append([list(key), linked[refs[best]], score])
    return result


def unique(items, field):
    result = {v[field]: v for v in items if isinstance(v[field], str) and v[field]}
    if len(result) != len(items):
        raise ValueError
    return result


def plan(data, readings, dimensions=None, *, links=None):
    version = data['interface']
    if type(version) is not int or version not in (1, 2):
        raise ValueError
    photos = unique(data['photos'], 'photo')
    people = {k: v['kind'] for k, v in unique(data['people'], 'id').items()}
    # A missing read must not be reported as a picture with no faces.
    if not set(photos) <= readings.keys():
        raise ValueError
    known = sorted(k for k in people if people[k] in ('known', 'member'))
    members = [k for k in known if people[k] == 'member']
    code = {k: i+1 for i, k in enumerate(known)}
    events = {e: i+1 for i, e in enumerate(sorted({p['event'] for p in photos.values()}))}
    faces = {(p, i): face for p in photos for i, face in enumerate(readings[p])}
    present = defaultdict(set)
    if version == 2:
        if 'answers' in data:
            raise ValueError
        photos = {p: dict(photo, names=[name for name in photo['names']
                                        if name not in photo.get('ineligible', ())])
                  for p,photo in photos.items()}
        labels, veto, linked, placements = place(
            photos, readings, dimensions, people, data['hints'], data['saved'])
        for answer in data['saved']:
            if answer['is'] is not None:
                present[answer['photo']].add(answer['is'])
    else:
        labels, veto = attribute(photos, readings, people, data['hints'], data['answers'])
    examples = anchors(labels, faces)
    rule = data['rule']
    limits = Rule(rule['score'], rule['margin'], rule['line'])
    # A wider gap can support a review suggestion at a lower similarity.
    # This never relaxes the original gate for eligibility below.
    wide = Rule(*rule['wideReview'], limits.review) if version == 2 and 'wideReview' in rule else None
    personal, agreement, exams, doubtful = {}, {}, {}, {}
    if version == 2 and rule.get('calibrate'):
        from .calibration import calibrate
        from .shared_exam import TWICE, examine, sure_in_time, timely, twice, unsettled
        born = {p['id']: (p['born'] if p.get('born') is not None else f"adult:{p['adultSince']}")
                for p in data['people'] if p.get('born') is not None or p.get('adultSince') is not None}
        personal, agreement = calibrate(photos, faces, labels, known, limits)
        exams, doubtful = examine(photos, faces, labels, known, limits, born, {
            (s['photo'], m) for s in data['saved'] for m in ([*photos[s['photo']]['names']] if s['nobody'] else s['is_not'])
            if s['photo'] in photos})

    def decision(key):
        ranked = ranks.get(key, [])
        chosen = personal.get(known[ranked[0].member-1], limits) if ranked else limits
        result = decide(ranked, chosen, good=True)
        if result == -1 and wide and chosen == limits:
            return decide(ranked, wide, good=True)
        return result

    # Bound one person's gallery and keep examples from different events.
    selected, counts = [], Counter()
    seen = set()
    for key, m in sorted(examples.items(), key=lambda item: (labels[item[0]][1] != 'parent', item[0])):
        pair = m, photos[key[0]]['event']
        if pair not in seen and counts[m] < 64:
            selected.append(key)
            counts[m] += 1
            seen.add(pair)
    references = set(selected)

    def example(key):
        photo = photos[key[0]]
        return dict(vector=faces[key]['vector'], year=photo['year'], month=photo.get('month', 0), block=events[photo['event']])
    compared = defaultdict(list)
    for key in selected if exams else ():
        compared[examples[key]].append(example(key))
    seen = Counter(m for m, _ in {(m, photos[p]['event']) for (p, _), m in examples.items()})
    occasions = {m: seen[m] for m in members}
    alike = defaultdict(set)    # child -> the others because of whom the album still asks
    queries = [k for k, f in faces.items() if f['usable'] and k not in veto and k not in labels]
    ranks = {}
    if selected and queries and links is not None:
        ranks = links.rank(queries, selected, examples, faces, photos, events, code)
    elif selected and queries:
        def features(keys):
            return [faces[k]['vector'] for k in keys]
        def meta(keys):
            return dict(years=[max(1,photos[p]['year']) for p, _ in keys],
                        blocks=[events[photos[p]['event']] for p, _ in keys])
        gallery = Gallery(features(selected), members=[code[examples[k]] for k in selected],
                          cases=list(range(1, len(selected)+1)), **meta(selected))
        ranks = dict(zip(queries, gallery.rank(features(queries), **meta(queries))))

    def named_alike(key):
        """The rule for a sure name, with the fixed limits of the exam."""
        ranking, photo = ranks[key], photos[key[0]]
        who = known[ranking[0].member-1]
        return faces[key]['strong'] and sure_in_time(ranking, limits, lambda: timely(
            ranking, born.get(who), photo.get('month', 0), example(key), compared[who]))
    doubled = {m: len(blocks) for m, blocks in twice(photos, faces, labels, {
        k: known[r[0].member-1] for k, r in ranks.items() if r}, named_alike).items() if len(blocks) >= TWICE} if exams else {}

    cards, unknown, classification, rows = defaultdict(list), [], {}, []
    for p, photo in photos.items():
        keys = [(p, i) for i in range(len(readings[p]))]
        taken = present[p] | {labels[k][0] for k in keys if k in labels}
        if photo['named'] and rule.get('inside'):
            params = rule['inside']
            choices = {k: {known[r.member-1]: r.score for r in ranks.get(k, []) if len(r.examples) == 3}
                       for k in keys if k not in veto and k not in labels}
            labels.update(assign_inside(set(photo['names']) - taken, choices, params['score'], params['margin']))
            taken.update(labels[k][0] for k in keys if k in labels)
        decisions = resolve_photo([decision(k) for k in keys])
        state = 2 if present[p].intersection(members) else 0
        for key, result in zip(keys, decisions):
            face = faces[key]
            who, source = labels.get(key, (None, None))
            suggestion = None
            if who in members:
                state = 2
            if key not in veto and not who and face['usable']:
                ranking = ranks.get(key, [])
                if result and ranking:
                    top = known[ranking[0].member-1]
                    if top not in taken and top not in photo.get('ineligible', ()):
                        strength = 'sure' if result > 0 else 'ask'
                        suggestion = dict(person=top, strength=strength)
                        if top in members:
                            state = max(state, 2 if result > 0 else 1)
                        if not photo['named'] or (version == 2 and top not in photo['names']):
                            cards[top].append(key)
                    elif version == 2:
                        unknown.append(key)  # never promote a runner-up by removing the first choice
                elif version == 2 or not photo['named']:
                    unknown.append(key)
            rows.append(dict(photo=p, x=face['x'], y=face['y'], size=face['size'],
                             person=who, source=source, suggestion=suggestion))
            if version == 2:
                eligible = None
                if suggestion and result > 0 and face['strong'] and top in members and top not in photo['names']:
                    best = ranking[0].score
                    runner = ranking[1].score if len(ranking)>1 else 0
                    threshold = personal.get(top,limits)
                    if best > threshold.score and best-runner > threshold.margin:
                        eligible = top
                rows[-1].update(index=key[1], usable=bool(face['usable']), saved=linked.get(key),
                                reference=key in references,eligible=eligible)
                # The exam tests the fixed limits, so its permission needs them too. Tuned ones can only add to them.
                if eligible and exams and named_alike(key):
                    others = unsettled(eligible, photo.get('month', 0), born, occasions)
                    if not others and eligible not in doubled:
                        rows[-1]['sure'] = eligible
                    elif others and photo['event'].startswith('pending-'):
                        alike[eligible].update(others)
        if not photo['named']:
            classification[p] = ('sure' if state == 2 else 'confirm' if state else
                                 'no_family' if keys else 'no_people')
    questions = []
    for name in sorted(cards):
        for g in groups(cards[name], faces, photos, .53):
            questions.append(dict(person=name, faces=g['faces'], why='possible_match'))
            if version == 2:
                questions[-1]['kind'] = 'match'
    questions.sort(key=lambda c: (-len(c['faces']), c['person'], c['faces'][0]))
    if data['interface'] == 2:
        from .questions import schedule
        questions, reserved = schedule(
            photos, faces, labels, veto, ranks, known, rows, questions, limits)
        unknown = [k for k in unknown if k not in reserved]
    if version == 2:
        from .recurring import recurring as collect
        recurring = collect(unknown, faces, photos, data.get('separate', ()))
    else:
        recurring = [g for g in groups(unknown, faces, photos, .57) if g['occasions'] >= 2]
    summary = {}
    for member in known:
        years = Counter(photos[p]['year']//5*5 for (p, _), v in examples.items() if v == member)
        summary[member] = dict(examples=sum(years.values()), thin=[y for y in sorted(years) if years[y] < 5],
                               automatic='off', record=None)
        if member in agreement:
            summary[member]['agreement'] = agreement[member]
        if member in exams:
            # Also when no photo waits: what the family reads is about the latest photo with this name.
            latest = max((photos[p].get('month', 0) for (p, _), (m, _) in labels.items() if m == member), default=0)
            others = alike[member].union(unsettled(member, latest, born, occasions) if member in occasions else ())
            summary[member]['exam'] = dict(exams[member], unknown=sorted(others), unknownAge=sorted(o for o in others if o not in born),
                                           twice=doubled.get(member, 0))
    # No automatic publication until the household has chosen the audit rule.
    result = dict(interface=version, rule=rule['version'], faces=rows, cards=questions, unknown=recurring,
                names=[], groups=classification, people=summary)
    if version == 2:
        result['placements'] = placements
        # A name of the library that looks like a mistake: one question for the family, no change by itself.
        result['doubts'] = [dict(photo=p, index=i, person=m, other=o) for (p, i), (m, o) in sorted(doubtful.items()) if m in members]
        if any('pet' in s for s in data['saved']):
            result['petLinks'] = pet_links(unknown, faces, linked, data['saved'], photos)
    return result


def execute(faces, source, output, cache=None):
    if output.resolve() in (faces.resolve(), source.resolve()):
        raise ValueError
    data = json.loads(source.read_text(encoding="utf-8"))
    wanted = {p['photo'] for p in data['photos']}
    readings, dimensions = {}, {}
    with closing(sqlite3.connect(faces.resolve().as_uri() + '?mode=ro', uri=True)) as db:
        columns = 'photo,faces,width,height' if data['interface'] == 2 else 'photo,faces'
        for key, raw, *shape in db.execute(f'SELECT {columns} FROM readings WHERE model=?', (VERSION,)):
            if key not in wanted:
                continue
            if shape:
                dimensions[key] = shape
            items = json.loads(raw)
            for item in items:
                v = np.frombuffer(bytes.fromhex(item['vector']), dtype='<f4')
                if v.shape != (128,) or not np.isfinite(v).all() or abs(np.linalg.norm(v)-1) > .001:
                    raise ValueError
                item['vector'] = v
            readings[key] = items
    if cache is None:
        result = plan(data, readings, dimensions)
    else:
        from .incremental import Links
        if cache.resolve() in (faces.resolve(), source.resolve(), output.resolve()):
            raise ValueError
        with Links(cache) as links:
            result = plan(data, readings, dimensions, links=links)
    tmp = None
    try:
        with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=output.parent, delete=False) as f:
            tmp = Path(f.name)
            json.dump(result, f, allow_nan=False, sort_keys=True, separators=(',', ':'))
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, output)
    finally:
        if tmp is not None:
            tmp.unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser()
    for option in ('faces', 'input', 'output'):
        parser.add_argument('--' + option, type=Path, required=True)
    parser.add_argument('--links', type=Path)
    args = parser.parse_args()
    try:
        execute(args.faces, args.input, args.output, args.links)
    except (Exception, KeyboardInterrupt):
        return 3
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
