"""Who could a face in a video be? Suggestions for an administrator, the candidates for the check of one person, and the
faces that the album is sure about.

None of them is a name yet: a suggestion waits for an answer, a candidate for the check of that person, and what happens to
a sure face is decided by the album (hosting/video_own.py). Reads a private input database and the saved readings of photos, and writes a new private result. Never opens the album."""
from collections import Counter, defaultdict
from contextlib import closing
from dataclasses import dataclass, field
import argparse
import json
import os
from pathlib import Path
import sqlite3

import numpy as np

from .matcher import Gallery, Rule, decide
from .pins import VERSION
from .shared_exam import sure_in_time, timely, unsettled

# The numbers of the rule for photos, see `people_input.snapshot`. The second one is for a face that nobody else is near.
SURE, ALONE = Rule(.68, .10, .40), Rule(.52, .20, .40)
SCORE, MARGIN = .6, .1                                  # of the check, as in `hosting/video_checks.py`
EXAMPLES = 64                                           # of one person, from photos and again from videos
BLOCK = 512
# From so many different events on, the album knows a person well enough to say that a face is somebody else.
# A starting value. On a public set with 10 examples of each person, no stranger got a name (measurement in #638).
OCCASIONS = 10


@dataclass(frozen=True)
class Faces:
    """Faces with their unit vectors in one matrix. `source` is the video, or the event of a photo."""
    vectors: np.ndarray = field(repr=False)
    ids: list
    sources: list
    names: list                                         # the confirmed name, or None
    years: list                                         # 1 where nobody knows it
    months: list = ()                                   # since year 0, and 0 where nobody knows it
    strong: list = ()                                   # clear and large enough for an automatic name


def chosen(faces, strong=False):
    """At most one example of a person for each event or video, and from all years when there are too many."""
    found = defaultdict(dict)
    for i, name in enumerate(faces.names):
        if name is not None and (not strong or faces.strong[i]):
            found[name].setdefault(faces.sources[i], i)
    for name, first in sorted(found.items()):
        rows = sorted(first.values(), key=lambda i: (faces.years[i], faces.sources[i], i))
        for k in np.linspace(0, len(rows) - 1, min(len(rows), EXAMPLES)).round().astype(int) if len(rows) > EXAMPLES else range(len(rows)):
            yield name, rows[k]


def spread(faces, prefix):
    for name, i in chosen(faces):
        yield name, (prefix, faces.sources[i]), faces.years[i], faces.vectors[i]


def suggest(tracks, photos):
    """{track id: (name, score)} for the faces without a name that the examples agree about."""
    examples = [*spread(photos, 'photo'), *spread(tracks, 'video')]
    asked = [i for i, name in enumerate(tracks.names) if name is None]
    if not examples or not asked:
        return {}
    names = sorted({name for name, *_ in examples})
    code = {name: i for i, name in enumerate(names, 1)}
    blocks = {}
    for source in [source for _, source, *_ in examples] + [('video', tracks.sources[i]) for i in asked]:
        blocks.setdefault(source, len(blocks) + 1)
    gallery = Gallery(np.stack([vector for *_, vector in examples]), members=[code[name] for name, *_ in examples],
                      cases=list(range(1, len(examples) + 1)), blocks=[blocks[source] for _, source, *_ in examples],
                      years=[year for _, _, year, _ in examples])
    ranks = gallery.rank(tracks.vectors[asked], blocks=[blocks['video', tracks.sources[i]] for i in asked], years=[tracks.years[i] for i in asked])
    found = {}
    for i, ranking in zip(asked, ranks):
        member = next((member for member in (decide(ranking, rule, good=True) for rule in (SURE, ALONE)) if member > 0), 0)
        if member:
            found[tracks.ids[i]] = names[member - 1], ranking[0].score
    return found


def own(tracks, photos, born, away, twice=()):
    """({track id: name}, {(track id, name)}): the faces that the album is sure about, and for the others who of `away`
    cannot be ruled out. `away` are the people whom somebody keeps out of an import, `born` {everybody in the family: month of birth, or None}.
    `twice`: the people whom the album found twice on one photo (shared_exam.twice). It keeps asking about them, here too.

    The rule is the one for photos that shared_exam.py tests, with the same clear examples from photos. A face that
    somebody named in a video only speaks against a name."""
    asked = [i for i, name in enumerate(tracks.names) if name is None]
    if not asked:
        return {}, set()
    known, rows = {}, list(chosen(photos, strong=True))
    names = sorted({name for name, _ in rows})
    vectors = tracks.vectors[asked]
    if rows:
        events = {event: n for n, event in enumerate(sorted({photos.sources[i] for _, i in rows}), 1)}
        gallery = Gallery(photos.vectors[[i for _, i in rows]], members=[names.index(name) + 1 for name, _ in rows], cases=list(range(1, len(rows) + 1)),
                          blocks=[events[photos.sources[i]] for _, i in rows], years=[photos.years[i] for _, i in rows])
        compared, seen = defaultdict(list), Counter(name for name, _ in rows)
        occasions = {name: seen[name] for name in born}

        def example(faces, i, block):
            return dict(vector=faces.vectors[i], year=faces.years[i], month=faces.months[i], block=block)
        for name, i in rows:
            compared[name].append(example(photos, i, events[photos.sources[i]]))
        named = [i for i, name in enumerate(tracks.names) if name is not None]
        others = vectors @ tracks.vectors[named].T if named else None
        ranks = gallery.rank(vectors, blocks=[len(events) + 1] * len(asked), years=[tracks.years[i] for i in asked])
        for n, (i, ranking) in enumerate(zip(asked, ranks)):
            if not tracks.strong[i] or not ranking:
                continue
            name, found = names[ranking[0].member - 1], []
            if name in twice:
                continue

            def best():
                found.append(timely(ranking, born.get(name), tracks.months[i], example(tracks, i, len(events) + 1), compared[name]))
                return found[0]
            if not sure_in_time(ranking, SURE, best) or unsettled(name, tracks.months[i], born, occasions):
                continue
            rival = max((float(others[n, k]) for k, j in enumerate(named) if tracks.names[j] != name), default=0)
            if found[0].score - rival > SURE.margin:
                known[tracks.ids[i]] = name
    doubt = set()
    for name in away:
        clear = [i for i, who in enumerate(photos.names) if who == name and photos.strong[i]]
        enough = len({photos.sources[i] for i in clear}) >= OCCASIONS
        alike = (vectors @ photos.vectors[clear].T).max(axis=1) if enough else None
        doubt.update((tracks.ids[i], name) for n, i in enumerate(asked) if tracks.ids[i] not in known
                     and (not enough or not tracks.strong[i] or alike[n] >= SURE.review))
    return known, doubt


def candidates(tracks, asks):
    """The rule that a check tests, for each of `asks`, {key: (person, track ids that a check learned from, or None for all)}.

    Two videos have to agree about the person, and everybody else has to be clearly further away. Photos do not count, nor
    does a video in which somebody has a name. Returns {key: {video: (score, track id)}} with one face for each video."""
    named = sorted((i for i, name in enumerate(tracks.names) if name is not None), key=lambda i: (tracks.names[i], tracks.sources[i]))
    taken = {tracks.sources[i] for i in named}
    asked = [i for i, name in enumerate(tracks.names) if name is None and tracks.sources[i] not in taken]
    found = {key: {} for key in asks}
    if not named or not asked:
        return found
    people = [tracks.names[i] for i in named]
    first = [k for k, name in enumerate(people) if not k or name != people[k - 1]]
    order = [people[k] for k in first]
    own = {}
    for key, (person, examples) in asks.items():
        columns = [k for k, i in enumerate(named) if people[k] == person and (examples is None or tracks.ids[i] in examples)]
        starts = [n for n, k in enumerate(columns) if not n or tracks.sources[named[k]] != tracks.sources[named[columns[n - 1]]]]
        if len(starts) >= 2:
            own[key] = person, np.asarray(columns), np.asarray(starts)
    gallery = tracks.vectors[named].T
    for start in range(0, len(asked), BLOCK):
        rows = asked[start:start + BLOCK]
        scores = tracks.vectors[rows] @ gallery
        nearest = np.maximum.reduceat(scores, first, axis=1)
        for key, (person, columns, starts) in own.items():
            videos = np.maximum.reduceat(scores[:, columns], starts, axis=1)
            second = np.partition(videos, -2, axis=1)[:, -2]
            others = [n for n, name in enumerate(order) if name != person]
            rival = np.maximum(nearest[:, others].max(axis=1), 0) if others else np.zeros(len(rows), np.float32)
            for k in np.flatnonzero((second >= SCORE) & (second - rival >= MARGIN)):
                video, score = tracks.sources[rows[k]], float(second[k])
                if score > found[key].get(video, (0,))[0]:
                    found[key][video] = score, tracks.ids[rows[k]]
    return found


def matrix(blobs):
    values = np.frombuffer(b''.join(blobs), dtype='<f4').reshape(-1, 128)
    if len(values) != len(blobs) or not np.isfinite(values).all() or (np.abs(np.linalg.norm(values, axis=1) - 1) > .001).any():
        raise ValueError('Unexpected vector')
    return values


def photo_faces(db, readings):
    """The confirmed faces of photos. Their place in the picture leads to the saved vector."""
    wanted = defaultdict(list)
    for photo, *row in db.execute('SELECT photo,x,y,name,event,year,month,strong FROM photo ORDER BY photo,x,y'):
        wanted[photo].append(row)
    blobs, rows = [], []
    if wanted and readings.is_file():
        with closing(sqlite3.connect(readings.resolve().as_uri() + '?mode=ro', uri=True)) as source:
            for photo, raw in source.execute('SELECT photo,faces FROM readings WHERE model=? ORDER BY photo', (VERSION,)):
                items = json.loads(raw) if photo in wanted else []
                for x, y, name, event, *when in wanted.get(photo, ()) if items else ():
                    near = min(items, key=lambda item: (item['x'] - x) ** 2 + (item['y'] - y) ** 2)
                    if abs(near['x'] - x) < .001 and abs(near['y'] - y) < .001:
                        blobs.append(bytes.fromhex(near['vector']))
                        rows.append((photo, event, name, *when))
    return Faces(matrix(blobs), *map(list, zip(*rows) if rows else ([],) * 6))


def execute(source, readings, output):
    with closing(sqlite3.connect(source.resolve().as_uri() + '?mode=ro', uri=True)) as db:
        rows = db.execute('SELECT id,video,name,year,month,strong,vector FROM track ORDER BY id').fetchall()
        tracks = Faces(matrix([row[6] for row in rows]), *([row[n] for row in rows] for n in range(6)))
        asks = {key: (person, None if whole else {face for face, in db.execute('SELECT face FROM example WHERE ask=?', (key,))})
                for key, person, whole in db.execute('SELECT id,person,whole FROM ask').fetchall()}
        born = dict(db.execute('SELECT name,month FROM born'))
        away = [name for name, in db.execute('SELECT name FROM away ORDER BY name')]
        twice = {name for name, in db.execute('SELECT name FROM twice')}
        photos = photo_faces(db, readings)
    known, doubt = own(tracks, photos, born, away, twice)
    os.close(os.open(output, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600))
    try:
        with closing(sqlite3.connect(output)) as db, db:
            db.execute('CREATE TABLE suggestion(face INTEGER PRIMARY KEY,name TEXT NOT NULL,score REAL NOT NULL)')
            db.execute('CREATE TABLE candidate(ask INTEGER NOT NULL,video TEXT NOT NULL,face INTEGER NOT NULL,score REAL NOT NULL,PRIMARY KEY(ask,video))')
            db.execute('CREATE TABLE sure(face INTEGER PRIMARY KEY,name TEXT NOT NULL)')
            db.execute('CREATE TABLE doubt(face INTEGER NOT NULL,name TEXT NOT NULL,PRIMARY KEY(face,name))')
            db.executemany('INSERT INTO sure VALUES(?,?)', known.items())
            db.executemany('INSERT INTO doubt VALUES(?,?)', sorted(doubt))
            db.executemany('INSERT INTO suggestion VALUES(?,?,?)', ((face, *found) for face, found in suggest(tracks, photos).items()))
            db.executemany('INSERT INTO candidate VALUES(?,?,?,?)', ((key, video, face, score) for key, found in candidates(tracks, asks).items()
                                                                     for video, (score, face) in found.items()))
    except BaseException:
        output.unlink(missing_ok=True)
        raise


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ('input', 'faces', 'output'):
        parser.add_argument('--' + key, type=Path, required=True)
    args = parser.parse_args()
    try:
        execute(args.input, args.faces, args.output)
    except (Exception, KeyboardInterrupt):
        return 3
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
