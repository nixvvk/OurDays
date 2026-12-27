"""What the exam for automatic names rests on: the limits, the age rule and the first exam, for one person at a time.

The album uses the shared exam in shared_exam.py. `examine` is the first one: whoever has passed it stays passed
(shared_exam.proven), and scripts/measure-names.py shows it beside the others. No service access, no permission: only counts."""
from collections import Counter, defaultdict
from math import exp, lgamma, log

from . import evaluation
from .calibration import number
from .matcher import Gallery, decide

ROUNDS = 5
# Of the names given to family faces, at most this share may be wrong (one-sided 95% upper limit).
WRONG = .02
# A new photo can hold several people who are not in the family for each face that is. With four of them to one
# family face, half a percent each adds two wrong names to a hundred right ones, as many as WRONG allows.
# Here only the other family members play those people. Their many occasions are not many different faces, so this
# limit says how well a person is told apart from them. It is no limit for strangers: see docs/parts/recognition.md.
OTHERS = .005
PEOPLE, EACH = 3, 20    # at least so many other people, on so many occasions each
ADULT = 16*12           # months


def tail(n, wrong, share):
    """How likely are this few errors in n independent cases, if the true share of errors is this high?"""
    return sum(exp(lgamma(n+1) - lgamma(k+1) - lgamma(n-k+1) + k*log(share) + (n-k)*log(1-share))
               for k in range(wrong+1))


def within(n, wrong, limit):
    """The exact one-sided 95% upper limit is not above `limit`."""
    return n > 0 and wrong < n*limit and tail(n, wrong, limit) <= .05


def needed(wrong, limit):
    """The smallest number of cases that passes with so many wrong ones."""
    low, high = wrong, 1
    while not within(high, wrong, limit):
        low, high = high, high*2
    while high-low > 1:
        middle = (low+high)//2
        low, high = (low, middle) if within(middle, wrong, limit) else (middle, high)
    return high


def upper(n, wrong):
    """That upper limit itself, for the report."""
    if not n:
        return None
    if wrong >= n:
        return 1.0
    low, high = wrong/n, 1.0
    for _ in range(40):
        middle = (low+high)/2
        if middle < 1 and tail(n, wrong, middle) > .05:
            low = middle
        else:
            high = middle
    return round(high, 5)


def near(born, taken, examples):
    """Whether examples from these months may decide on a face. Months count from year 0, 0 is an unknown one.

    A child changes, and a new baby looks like the baby photos of an older one. So the examples have to be from at most
    half the child's age away, and from two years at most. Without a birthday a child is possible: one year."""
    if not taken:
        return False
    if isinstance(born, str) and born.startswith('adult:'):
        if taken >= int(born[6:]) * 12:
            return True
        born = None
    age = None if born is None else taken-born
    if age is not None and (age < 0 or age >= ADULT):
        return age >= ADULT
    window = 12 if age is None else min(24, max(3, age//2))
    return all(month and abs(taken-month) <= window for month in examples)


def sure(ranking, limits, fits):
    """The member that is sure enough with the fixed limits, or 0. shared_exam.sure_in_time asks it with the examples of the right time.

    fits(member, examples): `near` for the examples that decided."""
    member = decide(ranking, limits, good=True)
    if member <= 0 or not fits(member, ranking[0].examples):
        return 0
    runner = ranking[1].score if len(ranking) > 1 else 0
    return member if ranking[0].score > limits.score and ranking[0].score-runner > limits.margin else 0


def named_alone(photos, faces, labels, members):
    """{photo: person} for clear faces that stand alone on a photo with one name of the library.

    An answer of an administrator that agrees with the library changes nothing here: a name that the album would get wrong
    must not leave the exam because somebody confirmed it."""
    count = Counter(p for p, _ in faces)
    return {p: m for (p, i), (m, source) in labels.items()
            if m in members and faces[p, i]['strong'] and photos[p]['year'] > 0
            and (source == 'single' or source == 'parent' and count[p] == 1 and photos[p].get('names') == [m]
                 and not photos[p].get('suggested'))}


def examine(photos, faces, labels, members, limits, born):
    """Every named single face is a question once, answered from examples of other occasions only.

    limits: the fixed starter rule. Never pass limits that were tuned on the same labels.
    born: {member: month of birth}, without the people whose birthday is unknown.
    Many photos of one occasion are one case, for each person whose name was given there."""
    examples = named_alone(photos, faces, labels, members)
    codes = {m: n for n, m in enumerate(members, 1)}
    ids = {p: number('photo', p) for p in examples}
    split = evaluation.split([evaluation.Case(key, key, number('event', photos[p]['event']),
                              max(1, photos[p]['year']//5), tuple(number('related', x)
                              for x in photos[p].get('links', []))) for p, key in ids.items()], seed=37)
    block = {p: split[key].block for p, key in ids.items()}
    numbers = {b: n for n, b in enumerate(sorted(set(block.values())), 1)}
    turn = {b: number('exam', b) % ROUNDS for b in numbers}
    order = sorted(examples, key=ids.get)

    def inputs(keys):
        return dict(features=[faces[p, 0]['vector'] for p in keys], years=[photos[p]['year'] for p in keys],
                    blocks=[numbers[block[p]] for p in keys])

    named, wrong, mistaken = (defaultdict(set) for _ in range(3))
    tried = defaultdict(lambda: defaultdict(set))    # member -> other person -> occasions
    for current in range(ROUNDS):
        train, questions, count, seen = [], [], Counter(), set()
        for p in order:
            m, b = examples[p], block[p]
            if turn[b] == current:
                questions.append(p)
            elif count[m] < 64 and (m, b) not in seen:
                train.append(p)
                count[m] += 1
                seen.add((m, b))
        if not train or not questions:
            continue
        gallery = Gallery(**inputs(train), members=[codes[examples[p]] for p in train],
                          cases=list(range(1, 1+len(train))))
        for p, ranking in zip(questions, gallery.rank(**inputs(questions))):
            b, truth, taken = block[p], codes[examples[p]], photos[p].get('month', 0)

            def fits(member, used):
                return near(born.get(members[member-1]), taken, [photos[train[n-1]].get('month', 0) for n in used])

            given = sure(ranking, limits, fits)
            if given:
                named[given].add(b)
                if given != truth:
                    wrong[given].add(b)
            # Members are scored independently: without the true person this is the ranking of an unknown face.
            others = [e for e in ranking if e.member != truth]
            for e in others:
                tried[e.member][truth].add(b)
            given = sure(others, limits, fits)
            if given:
                mistaken[given].add(b)
    result = {}
    for m, n in codes.items():
        checked, errors, false = (len(x[n]) for x in (named, wrong, mistaken))
        occasions = len(set().union(*tried[n].values()))
        people = sum(len(seen) >= EACH for seen in tried[n].values())
        # Too few cases to pass even without an error: that is no exam yet.
        enough = within(checked, 0, WRONG) and within(occasions, 0, OTHERS) and people >= PEOPLE
        result[m] = dict(checked=checked, wrong=errors, upper=upper(checked, errors),
                         others=occasions, otherPeople=people, mistaken=false, othersUpper=upper(occasions, false),
                         enough=enough,
                         passed=enough and within(checked, errors, WRONG) and within(occasions, false, OTHERS))
    return result
