"""Calibrate against library labels, independently of any permission to publish names."""
from collections import Counter, defaultdict
from hashlib import sha256
from . import benchmark, evaluation
from .matcher import Gallery, decide


def number(kind, value):
    return int.from_bytes(sha256(f'{kind}/{value}'.encode()).digest()[:8], 'big') + 1


def independent(holdout):
    distinct = {}
    for probe in holdout:
        if probe.block is not None:
            distinct.setdefault(probe.block, probe)
    return list(distinct.values())


def improve(candidate, baseline, holdout):
    """Use only independent cases to decide whether to switch the review rule."""
    if not candidate or candidate == baseline:
        return False
    checked = independent(holdout)
    if len(checked) < 100:
        return False
    new, old = (benchmark.count(checked, rule) for rule in (candidate, baseline))
    accepted = new['correct'] + new['wrong']
    return (accepted >= 100 and new['wrong'] * 100 <= accepted
            and new['impostors'] * 100 <= len(checked)
            and new['impostors'] <= old['impostors'] and new['wrong'] <= old['wrong']
            and new['correct'] >= old['correct']
            and (new['correct'] > old['correct'] or new['wrong'] < old['wrong']))


def calibrate(photos, faces, labels, members, starter):
    # Only use a single reliable label and detection. Never tune on a system suggestion.
    examples = {p: m for (p,i),(m,source) in labels.items()
                if source == 'single' and m in members and faces[p,i]['strong'] and photos[p]['year'] > 0}
    names = {m:n for n,m in enumerate(members,1)}
    ids = {p:number('photo',p) for p in examples}
    split = evaluation.split([evaluation.Case(key, key, number('event',photos[p]['event']),
                             max(1,photos[p]['year']//5), tuple(number('related',x)
                             for x in photos[p].get('links', []))) for p,key in ids.items()], seed=37)
    parts = {p:split[key] for p,key in ids.items()}
    train, queries = [], []
    count, seen = Counter(), set()
    for p in sorted(examples, key=ids.get):
        m, row = examples[p], parts[p]
        if row.part != 'train':
            queries.append(p)
        elif count[m] < 64 and (m,row.block) not in seen:
            train.append(p)
            count[m] += 1
            seen.add((m,row.block))

    def inputs(keys):
        return dict(features=[faces[p,0]['vector'] for p in keys],
                    years=[photos[p]['year'] for p in keys],
                    blocks=[blocks[parts[p].block] for p in keys])

    validation, holdout = [], []
    by_winner = defaultdict(list)
    if train and queries:
        blocks = {b:n for n,b in enumerate(sorted({a.block for a in parts.values()}),1)}
        gallery = Gallery(**inputs(train), members=[names[examples[p]] for p in train],
                          cases=list(range(1,1+len(train))))
        for p, ranking in zip(queries,gallery.rank(**inputs(queries))):
            probe = benchmark.Probe(names[examples[p]],tuple(ranking),True,parts[p].block)
            if parts[p].part == 'validation':
                validation.append(probe)
                if ranking:
                    by_winner[ranking[0].member].append(probe)
            else:
                holdout.append(probe)

    def choose(probes):
        return benchmark.choose(probes[:2500],error_percent=1) if len(probes)>=100 else None

    household = choose(validation)
    if not improve(household, starter, holdout):
        household = None
    tests = defaultdict(list)
    for probe in holdout:
        if probe.ranking:
            tests[probe.ranking[0].member].append(probe)
    selected, reports = {}, {}
    samples, errors = Counter(), Counter()
    for m in members:
        personal = choose(by_winner[names[m]])
        if not improve(personal, household or starter, tests[names[m]]):
            personal = None
        selected[m] = personal or household or starter
        policy = 'person' if personal else 'family' if household else 'starter'
        reports[m] = dict(policy=policy, score=selected[m].score, margin=selected[m].margin)
        for probe in independent(tests[names[m]]):
            decision = decide(probe.ranking,selected[m],good=True)
            if decision > 0:
                samples[m] += 1
                errors[m] += int(decision != probe.expected)
    for m, result in reports.items():
        result.update(checked=samples[m], wrong=errors[m],
                      per100=round(errors[m]*100/samples[m],1) if samples[m] else None)
    return selected, reports
