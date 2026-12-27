"""The exam for automatic names that an ordinary family can pass, and the rule it tests. Only counts, no permission.

The rule for a sure name is the same for everybody, so its evidence is shared: the sure names of the whole family show
that at most 2% are wrong. Each person needs only a few occasions of their own. Two people whom the album confuses are
both left out, and nobody else.

plan.py takes the exam from `examine` and asks `timely` and `sure_in_time` about each new face, video_match.py about each
face in a video. scripts/measure-names.py also shows the other variants."""
from collections import Counter, defaultdict
from dataclasses import dataclass, field

from . import evaluation
from .calibration import number
from .library_exam import ADULT, EACH, OTHERS as STRANGERS, PEOPLE, ROUNDS, WRONG, named_alone, near, needed, sure, within
from .matcher import Gallery, resolve_photo

OWN = 10        # occasions with a sure name that each person needs
OTHERS = 2      # other people who were asked on so many occasions. Without them no wrong name could show
PAIR = .02      # of the sure names of two people: so many wrong ones between them are a confusion, not a chance
APART = 3       # years: children born so close together can look the same on one photo
TWICE = 2       # occasions with one person twice on a photo: somebody else looks like this person
ALIKE = .02     # share of a person's occasions on which somebody else is named as soon as the person is unknown


@dataclass(frozen=True)
class Variant:
    name: str
    groups: bool = False     # count photos of several people, where the names allow a clear answer
    share: bool = False      # a pair stops from PAIR on, and not for a single photo that looks like a wrong label. Else at once
    own: int = OWN


VARIANTS = (Variant('A: shared evidence'), Variant('B: A and groups', groups=True),
            Variant('C: B, pairs from 2%', groups=True, share=True),
            Variant('D: C, 20 of their own', groups=True, share=True, own=20))
CHOSEN = VARIANTS[2]


@dataclass
class Answers:
    """What the album said on photos whose names it did not see. An occasion counts once for each person."""
    named: dict = field(default_factory=lambda: defaultdict(set))       # (group?, person) -> occasions with this sure name
    wrong: dict = field(default_factory=lambda: defaultdict(set))       # the same, where the name was wrong
    confused: dict = field(default_factory=lambda: defaultdict(set))    # (group?, looks like a wrong label?, pair)
    alike: dict = field(default_factory=lambda: defaultdict(set))       # (person, who was named without them)
    asked: dict = field(default_factory=lambda: defaultdict(set))       # (group?, person) -> occasions with a clear answer
    beside: dict = field(default_factory=lambda: defaultdict(set))      # (person, somebody else who is alone there) -> occasions
    doubtful: dict = field(default_factory=dict)    # (photo, face) -> (name of the library, who it looks like): to ask the family


def clear_groups(photos, faces, members, refused=()):
    """{photo: names} where each face has exactly one name, so that a name from outside is wrong.

    A wrong name can still be the name of somebody else on the photo, and nobody would notice. So at least as many people
    of the family have to be missing as there are others on the photo. refused: (photo, person) where somebody said that
    this is not the person, so the names no longer say who is there."""
    count = Counter(p for p, _ in faces)
    result = {}
    for p, photo in photos.items():
        names = set(photo['names'])
        if (2 <= len(names) == count[p] and names <= set(members) and not photo.get('suggested') and photo['year'] > 0
                and not any((p, m) in refused for m in names)
                and len(members)-len(names) >= len(names)-1 and all(faces[p, i]['strong'] for i in range(count[p]))):
            result[p] = names
    return result


def timely(ranking, born, taken, query, examples):
    """The best person of a ranking, judged only by examples from the right time, or None with fewer than three of them.

    The three examples that decide are picked among those that `near` accepts, so a good example from another time takes
    nobody's name away. The others in the ranking keep the examples of all their years, so the margin gets no weaker: a face
    that looks like a brother years ago stays a question.
    query and examples: dicts with vector, year, month and block, the examples those of the best person only."""
    kept = [e for e in examples if near(born, taken, [e['month']])]
    if not kept:
        return None

    def inputs(items):
        return dict(features=[e['vector'] for e in items], years=[max(1, e['year']) for e in items],
                    blocks=[e['block'] for e in items])
    row = next(iter(Gallery(**inputs(kept), members=[ranking[0].member]*len(kept), cases=list(range(1, 1+len(kept))))
                    .rank(**inputs([query]))))
    return row[0] if row and len(row[0].examples) == 3 else None


def sure_in_time(ranking, limits, best):
    """library_exam.sure with the answer of `timely` in the first place. best() is only asked when all years are sure enough:
    with fewer examples to pick from, nobody gets a higher score."""
    if not sure(ranking, limits, lambda *_: True):
        return 0
    evidence = best()
    return sure([evidence, *ranking[1:]], limits, lambda *_: True) if evidence else 0


def unsettled(member, taken, born, known):
    """The others in the family who may be this child on a photo of this month, and whom the album does not know well enough.

    A face like Leo is not surely Leo while hardly any photo shows how his sister looks. The exam cannot see that: nobody
    can be confused with her. known: {everybody in the family: occasions with a clear photo that has their name}.
    born as for `near`. Somebody without a birthday may be a child too, unless the family said "grown-up"."""
    def years(m):
        """(year of birth or None, under 16 on this photo, or None when that is unknown)"""
        value = born.get(m)
        if isinstance(value, str):
            return None, False if taken >= int(value.removeprefix('adult:'))*12 else None
        return (None, None) if value is None else (value//12, taken-value < ADULT)
    mine, child = years(member)
    result = []
    for other, occasions in known.items():
        if other == member or occasions >= OWN or not taken or mine is None:
            continue
        theirs, young = years(other)
        # A year alone is a possible birthday, so whole years are compared.
        if (child and young is None if theirs is None else
                (child or young) and abs(mine-theirs) <= APART and theirs <= taken//12):
            result.append(other)
    return sorted(result)


def twice(photos, faces, labels, first, surely):
    """{person: {occasion: photos}} where two faces of one photo both surely are this person, for example a child and a sister
    whom nobody ever named. The exam cannot see her: nobody can be confused with somebody who has no name.

    first: {face without a name: the person whom it looks like most}. surely(face): whether the album would name it by itself.
    An answer that one of the two is not this person, or is nobody to ask about, ends it. One occasion proves little, because
    a mirror, a collage or a picture on the wall can also show somebody twice. See TWICE."""
    together = defaultdict(list)
    for (p, i), (m, _) in labels.items():
        together[p, m].append(((p, i), True))
    for (p, i), m in first.items():
        together[p, m].append(((p, i), False))

    def apart(a, b):
        """Not one face that the reader found twice."""
        a, b = faces[a], faces[b]
        return any(abs(a[at]-b[at]) > (a.get(size, a['size'])+b.get(size, b['size']))/4 for at, size in (('x', 'width'), ('y', 'height')))
    found = defaultdict(set)
    for (p, m), keys in together.items():
        if len(keys) > 1 and not all(named for _, named in keys):
            sure_ = [(key, named) for key, named in keys if named or surely(key)]
            if any(not named and other != key and apart(key, other) for key, named in sure_ for other, _ in sure_):
                found[m].add(p)
    ids = {p: number('photo', p) for p in set().union(*found.values())}
    # The copies of one collage, or a series over midnight, are one occasion.
    split = evaluation.split([evaluation.Case(key, key, number('event', photos[p]['event']), 1, tuple(
        number('related', x) for x in photos[p].get('links', []))) for p, key in ids.items()], seed=37)
    result = {}
    for m, shots in found.items():
        blocks = result[m] = defaultdict(list)
        for p in sorted(shots):
            blocks[split[ids[p]].block].append(p)
    return result


def ask(photos, faces, labels, members, limits, born, refused=(), right_time=True):
    """Every clear photo is a question once, answered from examples of other occasions only, as in library_exam.examine.
    Takes the same input, and `refused` as in clear_groups. right_time: with the rule of `timely`, as the album names faces."""
    single = named_alone(photos, faces, labels, members)
    # A name of the library that somebody confirmed stays a question for the album, and is no longer in doubt.
    confirmed = {key for key, (_, source) in labels.items() if source == 'parent'}
    known = sorted(set(single.values()))
    groups = clear_groups(photos, faces, known, refused)
    codes = {m: n for n, m in enumerate(known, 1)}
    ids = {p: number('photo', p) for p in [*single, *groups]}
    split = evaluation.split([evaluation.Case(key, key, number('event', photos[p]['event']), 1, tuple(
        number('related', x) for x in photos[p].get('links', []))) for p, key in ids.items()], seed=37)
    block = {p: split[key].block for p, key in ids.items()}
    numbers = {b: n for n, b in enumerate(sorted(set(block.values())), 1)}
    order, result = sorted(ids, key=ids.get), Answers()

    def inputs(keys):
        return dict(features=[faces[k]['vector'] for k in keys], years=[photos[p]['year'] for p, _ in keys],
                    blocks=[numbers[block[p]] for p, _ in keys])

    def example(key):
        photo = photos[key[0]]
        return dict(vector=faces[key]['vector'], year=photo['year'], month=photo.get('month', 0), block=numbers[block[key[0]]])

    for current in range(ROUNDS):
        train, questions, count, seen = [], [], Counter(), set()
        for p in order:
            b = block[p]
            if number('exam', b) % ROUNDS == current:
                questions.append(p)
            elif p in single and count[single[p]] < 64 and (single[p], b) not in seen:
                train.append(p)
                count[single[p]] += 1
                seen.add((single[p], b))
        if not train or not questions:
            continue
        gallery = Gallery(**inputs([(p, 0) for p in train]), members=[codes[single[p]] for p in train],
                          cases=list(range(1, 1+len(train))))
        keys = [(p, i) for p in questions for i in range(len(groups.get(p, 'x')))]
        ranks = dict(zip(keys, gallery.rank(**inputs(keys))))
        known_as = defaultdict(list)
        for p in train:
            known_as[single[p]].append(example((p, 0)))
        for p in questions:
            taken, b, group = photos[p].get('month', 0), block[p], p in groups
            truth = groups.get(p) or {single[p]}
            rankings = [ranks[p, i] for i in range(len(truth))]

            def fits(member, used):
                return near(born.get(known[member-1]), taken, [photos[train[n-1]].get('month', 0) for n in used])

            def best(ranking, i):
                m = known[ranking[0].member-1]
                return timely(ranking, born.get(m), taken, example((p, i)), known_as[m])

            def name(ranking, i):
                return sure_in_time(ranking, limits, lambda: best(ranking, i)) if right_time else sure(ranking, limits, fits)

            def label(ranking, i, expected):
                """The face is nothing like the people whom the library names, although good examples of them exist."""
                scores = {known[e.member-1]: e for e in ranking}
                return all(m in scores and len(scores[m].examples) == 3 and scores[m].score < limits.review
                           and (best([scores[m]], i) if right_time else fits(codes[m], scores[m].examples)) for m in expected)

            given = [known[n-1] if n > 0 else None for n in resolve_photo([name(r, i) for i, r in enumerate(rankings)])]
            names = {m for m in given if m}
            for m in truth:
                result.asked[group, m].add(b)
            for i, (m, ranking) in enumerate(zip(given, rankings)):
                if m and m not in truth:
                    missing = truth-names
                    doubt = len(missing) == 1 and (p, i) not in confirmed and label(ranking, i, missing)
                    result.named[group, m].add(b)
                    result.wrong[group, m].add(b)
                    if doubt:
                        result.doubtful[p, i] = (*missing, m)
                    if len(missing) == 1:
                        result.confused[group, doubt, frozenset((m, *missing))].add(b)
                    else:
                        result.confused[group, doubt, frozenset((m,))].add(b)
            if names == truth:
                # On a group only a complete answer is right: a name can be there and still sit on the wrong face.
                for m in names:
                    result.named[group, m].add(b)
            if not group:
                m = single[p]
                others = [e for e in rankings[0] if known[e.member-1] != m]
                for e in others:
                    result.beside[known[e.member-1], m].add(b)
                other = name(others, 0)
                if other:
                    result.alike[m, known[other-1]].add(b)
    return result


def proven(answers, m):
    """Whether the evidence of this person alone is enough, by the numbers of library_exam.examine.

    That was the only exam once. It is far stricter, so whoever passed it does not lose the names to the shared one."""
    checked, wrong = len(answers.named.get((False, m), ())), len(answers.wrong.get((False, m), ()))
    seen = {other: blocks for (person, other), blocks in answers.beside.items() if person == m}
    occasions = len(set().union(*seen.values()))
    mistaken = len(set().union(*(blocks for (_, named), blocks in answers.alike.items() if named == m)))
    return (within(checked, wrong, WRONG) and within(occasions, mistaken, STRANGERS)
            and sum(len(blocks) >= EACH for blocks in seen.values()) >= PEOPLE)


def examine(photos, faces, labels, members, limits, born, refused=()):
    """({member: result}, the doubtful names of the library): what the album uses."""
    answers = ask(photos, faces, labels, members, limits, born, refused)
    return decide(answers, members, CHOSEN)[0], answers.doubtful


def decide(answers, members, variant):
    """({member: result}, shared result). A result has the fields that library_names.record reads (`passed`, `proven`), and
    `why`, with what the family has to know about it: the confused people, the occasions needed for the person and for all."""
    def total(found, m):
        return {(kind, b) for kind in ((False, True) if variant.groups else (False,)) for b in found.get((kind, m), ())}

    sure_, wrong, asked = ({m: total(found, m) for m in members} for found in (answers.named, answers.wrong, answers.asked))
    certain, wrong_pair = defaultdict(set), defaultdict(set)
    for (group, doubt, pair), blocks in answers.confused.items():
        if not group or variant.groups:
            wrong_pair[pair] |= blocks
            if not doubt:
                certain[pair] |= blocks

    def confused(pair, blocks):
        return not variant.share or (len(blocks) > PAIR*sum(len(sure_[m]) for m in pair) and (len(blocks) > 1 or certain[pair]))

    pairs = {pair for pair, blocks in wrong_pair.items() if confused(pair, blocks)}
    stopped = pairs | {frozenset(pair) for pair, blocks in answers.alike.items()
                       if len(blocks) > 1 and len(blocks) > ALIKE*len(answers.asked[False, pair[0]])}
    out = set().union(*stopped)
    # Only a pair that was confused twice leaves the shared evidence. If one wrong name were enough, a large family could
    # lose its wrong names one by one and pass with what is left. Tried with made-up families of 3 to 25 people whose sure
    # names are wrong in just over 2%: in this way at most 5% of them pass, the other way more than half of the largest.
    apart = set().union(*(pair for pair in pairs if len(wrong_pair[pair]) > 1))
    count = sum(len(sure_[m]) for m in members if m not in apart)
    errors = sum(len(wrong[m]) for m in members if m not in apart)
    shared = dict(checked=count, wrong=errors, passed=within(count, errors, WRONG), pairs=len(stopped))
    result = {}
    for m in members:
        others = sum(len(asked[o]) >= OWN for o in members if o != m)
        why = ('confused' if m in out else 'few' if len(sure_[m]) < variant.own else 'alone' if others < OTHERS else
               'passed' if shared['passed'] else 'shared')
        mixed = sorted({o for pair in stopped if m in pair for o in pair} - {m})
        result[m] = dict(checked=len(sure_[m]), wrong=len(wrong[m]), passed=why == 'passed', why=why, proven=proven(answers, m),
                         mixed=mixed, own=variant.own, family=count, familyNeeds=needed(errors, WRONG))
    return result, shared
