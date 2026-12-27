"""Ask the face reader whether photos without names show the family. The pictures only pass through memory: see recognition/look.py.

Who may ask, how often, and when the reader is busy is in import_look.py."""
import contextlib
from contextlib import closing
import json
import re
import sqlite3
import subprocess
import threading
import time

if __package__:
    from . import people_generation, people_input
    from .library_names import GUESSED
else:
    import people_generation, people_input
    from library_names import GUESSED

WORDS = ('family', 'unsure', 'no', 'refused')
OCCASIONS = 10                                          # a starting value, the same as in recognition/look.py
RULE = 3                                                # one more when `unsure` gets another meaning: the apps then ask again
EXAMPLES = 64                                           # of one person, as in the planner
BYTES, PICTURES = 2_000_000, 8


def faces(admin):
    """{member: [(event, month, photo, x, y)]}: one clear face with a sure name for each occasion, from all years.

    The active index keeps such a face as an example. A name that the album gave by itself is never one."""
    if getattr(admin.store, 'recognition_block', None):
        return {}                                       # after a restore, until the Forgets are applied again
    with closing(admin.store.connect()) as db:
        active, = db.execute('SELECT active FROM people_generation').fetchone()
    path = people_generation.filename(admin.store.db, active) if active and re.fullmatch('[a-f0-9]{32}', active) else None
    if not path or path.is_symlink() or not path.is_file():
        return {}
    members = {m['id'] for m in admin.store.site_settings()['members'] if m.get('kind') != 'pet'}
    shown, found = admin.album_index(), {}
    with closing(sqlite3.connect(path.absolute().as_uri() + '?mode=ro', uri=True)) as index:
        rows = index.execute('SELECT photo,x+w/2,y+h/2,example FROM face WHERE example IS NOT NULL AND strong ORDER BY photo,id').fetchall()
    for photo, x, y, member in rows:
        event, item, hidden = shown.get(photo, (None, None, True))
        if hidden or member not in members:
            continue
        date = str(item.get('date') or '')
        month = 0 if len(date) < 10 or item.get('dateFrom') in GUESSED else people_input.month(date) or 0
        found.setdefault(member, {}).setdefault(event['id'], (event['id'], month, photo, x, y))
    return {member: spread(sorted(events.values(), key=lambda row: row[1:3])) for member, events in found.items()}


def spread(rows):
    """At most EXAMPLES of them, evenly over all years, so that a child is known at every age."""
    if len(rows) <= EXAMPLES:
        return rows
    return [rows[round(n * (len(rows) - 1) / (EXAMPLES - 1))] for n in range(EXAMPLES)]


def learned(found):
    """Who can be found: names from enough different occasions."""
    return {member for member, rows in found.items() if len(rows) >= OCCASIONS}


def examples(path, found):
    """The face prints that belong to `faces`, as the worker takes them."""
    # Only here: an album without the face reader has no recognition folder, and it must start all the same.
    if __package__:
        from .people_worker import VERSION
    else:
        from people_worker import VERSION
    wanted, rows = {}, []
    for member, items in found.items():
        for event, month, photo, x, y in items:
            wanted.setdefault(photo, []).append((member, event, month, x, y))
    if path.is_symlink() or not path.is_file():
        return rows
    with closing(sqlite3.connect(path.as_uri() + '?mode=ro', uri=True)) as db:
        for photo, items in sorted(wanted.items()):
            row = db.execute('SELECT faces FROM readings WHERE photo=? AND model=?', (photo, VERSION)).fetchone()
            for member, event, month, x, y in items if row else ():
                for face in json.loads(row[0]):
                    if abs(face['x'] - x) < .001 and abs(face['y'] - y) < .001:
                        rows.append((member, event, month, face['vector']))
                        break
    return rows


def ask(admin, reader, pictures, *, wanted, keep_out=(), need=1, stopped=lambda: False, found=None):
    """One word for each of `pictures`: (JPEG bytes, date or '', whether the date is only a guess).

    `found`: what `faces` returned, when the caller has it already. Raises LookupError when the album knows none of `wanted` well enough, InterruptedError after `stopped`."""
    if not 0 < len(pictures) <= PICTURES or need not in (1, 2) or any(len(data) > BYTES for data, *_ in pictures):
        raise ValueError
    found = faces(admin) if found is None else found
    if not learned(found) & set(wanted):
        raise LookupError
    known = examples(reader.path, found)
    born = {m: month for m, day in admin.store.birthdays().items() if (month := people_input.month(day, 12)) is not None}
    grown = getattr(admin.store, 'grown_ups', None)
    for m, since in (grown().items() if callable(grown) else ()):
        born.setdefault(m, f'adult:{since}')
    request = json.dumps(dict(
        examples=known, born=born, wanted=sorted(wanted), keepOut=sorted(keep_out), need=need,
        pictures=[dict(bytes=len(data), month=people_input.month(date or '') or 0, guess=bool(guess)) for data, date, guess in pictures]))
    command, options = reader.command('look', '--models', reader.models)
    # stderr goes nowhere: a native message could describe the picture.
    try:
        child = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, **options)
    except OSError:
        raise RuntimeError('Face worker unavailable') from None
    content = b''.join([request.encode(), b'\n', *(data for data, *_ in pictures)])

    def send():
        with contextlib.suppress(OSError, ValueError):   # the worker ended first
            with child.stdin:
                child.stdin.write(content)

    # A thread of its own: the worker reads one picture after the other, and `stopped` must not wait for that.
    sender, deadline = threading.Thread(target=send, daemon=True), time.monotonic() + 95 + 12 * len(pictures)
    sender.start()
    try:
        while child.poll() is None:
            if stopped():
                raise InterruptedError
            if time.monotonic() > deadline:
                raise RuntimeError('Face worker unavailable')
            time.sleep(.1)
    finally:
        if child.poll() is None:
            child.kill()
        child.wait()
        sender.join()
        with child.stdout:
            answer = child.stdout.read()                # a few words, so the worker never waits for this
    words = answer.decode('ascii', 'replace').split()
    if child.returncode or len(words) != len(pictures) or set(words) - set(WORDS):
        raise RuntimeError('Face worker unavailable')
    return words
