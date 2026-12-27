"""Does a photo without names show the family? One word for each picture, from memory. Nothing is written, not even a log.

The import apps ask before they send such a photo (issue #629). `family` is no name: the photo is only sent, and every check
still follows. So the fixed limits for a face apply here, but not the exam on library names."""
from dataclasses import dataclass, field
import argparse
import contextlib
import json
import os
from pathlib import Path
import sys

import numpy as np

from .library_exam import near, sure
from .matcher import Gallery, decide
from .sources import anchors
from .video_match import OCCASIONS, SURE

FAMILY, UNSURE, NO, REFUSED = WORDS = 'family', 'unsure', 'no', 'refused'
# From which likeness on a photo is worth a look. On a public set with a family of 5 to 30 people, 1 to 2 of 100 strangers' faces reach
# 0.40, which is hundreds of photos in a real library. Almost none reach 0.50, and nearly all of the family's own faces still do.
ALIKE, HIGHEST, OTHERS = .50, .60, 50
SIDE, BYTES, PICTURES = 1600, 2_000_000, 8              # of a copy that an app sends, and of one request


@dataclass(frozen=True)
class Known:
    """What the album has learned. Months count from year 0, and 0 is an unknown one."""
    gallery: Gallery = field(repr=False)
    people: list
    months: list = field(repr=False)                    # of the examples
    occasions: dict                                     # {person: number}
    born: dict = field(repr=False)                      # {person: month}, without the unknown ones
    alike: dict = field(repr=False)                     # {person: likeness from which a face is worth a look}


@dataclass(frozen=True)
class Ask:
    wanted: frozenset                                   # the people this import is for
    keep_out: frozenset = frozenset()
    need: int = 1                                       # 2 for "At least two"
    month: int = 0
    guess: bool = False                                 # the month is only the day of saving


def learn(examples, born):
    """examples: (person, event, month, vector), at most one for each person and event."""
    faces = {n: dict(strong=True, vector=vector) for n, (*_, vector) in enumerate(examples)}
    # One photo with a wrong name must not decide. The planner leaves such examples out in the same way.
    kept = [examples[n] for n in sorted(anchors({n: (row[0], 'position') for n, row in enumerate(examples)}, faces))]
    people = sorted({person for person, *_ in kept})
    events = {event: n for n, event in enumerate(sorted({event for _, event, *_ in kept}), 1)}
    gallery = Gallery([vector for *_, vector in kept], members=[people.index(person) + 1 for person, *_ in kept],
                      cases=list(range(1, len(kept) + 1)), blocks=[events[event] for _, event, *_ in kept],
                      years=[max(1, month // 12) for *_, month, _ in kept])
    return Known(gallery, people, [month for *_, month, _ in kept],
                 {person: len({event for who, event, *_ in kept if who == person}) for person in people}, born, limits(gallery, people))


def limits(gallery, people):
    """{person: likeness}. The album's own names say how much other people look like this person: 98 of 100 of them must stay below.

    Relatives are among them, so the number is never above HIGHEST: `judge` compares the people of the album with each other anyway."""
    others = {person: [] for person in people}
    for member, ranking in zip(gallery.members, gallery.rank(gallery.features, years=gallery.years, blocks=gallery.blocks)):
        for e in ranking:
            if e.member != member:
                others[people[e.member - 1]].append(e.score)
    return {person: min(HIGHEST, max(ALIKE, float(np.quantile(found, .98)))) if len(found) >= OTHERS else ALIKE
            for person, found in others.items()}


def judge(faces, known, ask):
    """The word for one picture. `faces`: as `opencv.Extractor` finds them.

    `family`: a sure name of enough people this import is for. `no`: nobody of them is alike, or somebody to keep out is there.
    `unsure`: everything between. A person can look at those photos in the app."""
    if not faces:
        return NO
    dated = ask.month if not ask.guess else 0
    rankings = list(known.gallery.rank([face.vector for face in faces], years=[max(1, dated // 12)] * len(faces),
                                       blocks=[int(known.gallery.blocks.max()) + 1] * len(faces)))

    def fits(member, used):
        born = known.born.get(known.people[member - 1])
        # All ages count without a birthday: most of them are adults, and `family` only sends the photo. They count without a
        # real date too, because a person confirms the date later. Nobody is on a photo before the birth.
        if born is None or not ask.month:
            return True
        if isinstance(born, str) and born.startswith('adult:'):
            return near(born, dated, [known.months[n - 1] for n in used]) if dated else True
        return near(born, dated, [known.months[n - 1] for n in used]) if dated else born <= ask.month

    # To keep somebody out, the similarity alone is enough: neither the age nor the quality of the picture speaks for sending it.
    for ranking in rankings:
        member = decide(ranking, SURE, good=True)
        if member > 0 and known.people[member - 1] in ask.keep_out:
            return NO
    found, doubt, risk = [], False, False
    # Only a likeness makes a photo worth a look. A face that is too small or blurred to be sure still shows one.
    for face, ranking in zip(faces, rankings):
        member = sure(ranking, SURE, fits) if face.usable(reference=True) else 0
        person = known.people[member - 1] if member else None
        if person and (known.occasions[person] >= OCCASIONS or person not in ask.wanted):
            found.append(person)
            continue
        near_to = {known.people[e.member - 1]: e.score for e in ranking}
        # Whoever is clearly more like somebody else in the album is that person.
        best = max(near_to.values(), default=0) - SURE.margin
        risk = risk or any(near_to.get(person, 0) >= SURE.review for person in ask.keep_out)
        doubt = doubt or any(near_to.get(person, 0) >= max(best, known.alike[person]) for person in ask.wanted & near_to.keys())
    # One person twice on a photo means that at least one of the two names is wrong.
    twice = {person for person in found if found.count(person) > 1}
    named = (set(found) - twice) & ask.wanted
    if len(named) >= ask.need and not risk:
        return FAMILY
    # Somebody to keep out never makes a photo worth a look, only one of the people this import is for does.
    return UNSURE if named or doubt or twice & ask.wanted else NO


def size(data):
    """(width, height) in the header of a JPEG. A small file can hold a huge picture, so this is read before the picture is."""
    at = 2
    if data[:2] != b'\xff\xd8':
        raise ValueError('No JPEG')
    while at + 9 <= len(data) and data[at] == 0xff:
        mark, length = data[at + 1], int.from_bytes(data[at + 2:at + 4], 'big')
        if mark == 0xff:
            at += 1
        elif 0xc0 <= mark <= 0xcf and mark not in (0xc4, 0xc8, 0xcc):
            return int.from_bytes(data[at + 7:at + 9], 'big'), int.from_bytes(data[at + 5:at + 7], 'big')
        else:
            at += 2 + max(length, 2)
    raise ValueError('No size')


def picture(cv, data):
    """The picture on one of six outer sizes, or None. The detector keeps memory for each size that it has seen."""
    try:
        if len(data) > BYTES or not 0 < max(size(data)) <= SIDE or not min(size(data)):
            return None
        image = cv.imdecode(np.frombuffer(data, np.uint8), cv.IMREAD_COLOR)
    except (ValueError, cv.error):
        return None
    if image is None:
        return None
    high = image.shape[0] > image.shape[1]
    long, short = max(image.shape[:2]), min(image.shape[:2])
    side = next((n for n in (640, 1280) if long <= n and short <= n * 3 // 4), SIDE)
    scale = min(1, side / long, side * 3 / 4 / short)
    if scale < 1:
        image = cv.resize(image, None, fx=scale, fy=scale, interpolation=cv.INTER_AREA)
    h, w = image.shape[:2]
    height, width = (side, side * 3 // 4) if high else (side * 3 // 4, side)
    return cv.copyMakeBorder(image, 0, max(0, height - h), 0, max(0, width - w), cv.BORDER_CONSTANT)


def look(reader, data, known, ask):
    image = picture(reader.cv, data)
    if image is None:
        return REFUSED
    try:
        return judge(reader.extract(image)[1], known, ask)
    except reader.cv.error:
        return REFUSED


def serve(source, output, reader):
    """One request of the album: a line of JSON, then the bytes of the pictures. The answer is one word on a line for each."""
    data = json.loads(source.readline())
    pictures = data['pictures']
    if not 0 < len(pictures) <= PICTURES or data['need'] not in (1, 2):
        raise ValueError('Unexpected request')
    examples = [(person, event, month, np.frombuffer(bytes.fromhex(vector), dtype='<f4')) for person, event, month, vector in data['examples']]
    if any(vector.shape != (128,) for *_, vector in examples):
        raise ValueError('Unexpected vector')
    known = learn(examples, data['born'])
    for item in pictures:
        content = source.read(item['bytes'])
        if len(content) != item['bytes']:
            raise ValueError('The request ended early')
        ask = Ask(frozenset(data['wanted']), frozenset(data['keepOut']), data['need'], item['month'], item['guess'])
        print(look(reader, content, known, ask), file=output, flush=True)


def folder(reader, root):
    """Examples for a measurement: one folder for each person, one picture for each occasion, one clear face on each."""
    for path in sorted(root.glob('*/*')):
        image = picture(reader.cv, path.read_bytes())
        faces = [] if image is None else reader.extract(image)[1]
        if len(faces) == 1 and faces[0].usable(reference=True):
            yield path.parent.name, str(path), 0, faces[0].vector


def measure(args, reader):
    rows = list(folder(reader, args.examples))
    if not rows:
        raise SystemExit('No picture in the folder has one clear face.')
    known = learn(rows, {})
    print(json.dumps(known.occasions), file=sys.stderr)
    year, month = map(int, (args.month or '0-1').split('-'))
    ask = Ask(frozenset(args.wanted or known.people), frozenset(args.keep_out), args.need, year * 12 + month - 1 if year else 0, args.guess)
    for name in args.picture or (line.rstrip('\r\n') for line in sys.stdin):
        print(look(reader, Path(name).read_bytes(), known, ask), flush=True)


def main():
    parser = argparse.ArgumentParser(description='Does a picture show somebody of the family? Prints family, unsure, no or refused.')
    parser.add_argument('--models', type=Path, required=True)
    parser.add_argument('--examples', type=Path, help='for a measurement: a folder with one folder of pictures for each person')
    parser.add_argument('--wanted', action='append', help='a person this import is for. Without it: everybody in --examples')
    parser.add_argument('--keep-out', action='append', default=[])
    parser.add_argument('--need', type=int, choices=(1, 2), default=1)
    parser.add_argument('--month', help='when the photo was taken, as 2024-05')
    parser.add_argument('--guess', action='store_true', help='the month is only the day of saving')
    parser.add_argument('picture', nargs='*', help='JPEG files, at most 1600 pixels. Without any: one path on each line of the input')
    args = parser.parse_args()
    from .read import load_model, models
    reader = load_model(models(args.models))
    if args.examples:
        measure(args, reader)
        return 0
    if hasattr(os, 'nice'):
        with contextlib.suppress(OSError):
            os.nice(10)
    try:
        serve(sys.stdin.buffer, sys.stdout, reader)
    except (Exception, KeyboardInterrupt):
        return 3                                        # no words about the picture, not even in an error
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
