"""The same video from two libraries, when its bytes differ: one was made smaller or saved again. Exact copies are the
work of `videos.py`.

Two videos are likely the same when their lengths, their starts and three of their pictures agree. The later one goes
behind the first in a stack, as a similar photo does. Nothing is hidden, and an administrator can separate them.
"""
from contextlib import closing
import datetime as dt
import hashlib
import json

from PIL import Image

try:
    from . import photo_prints as photos, video_frames
except ImportError:
    import photo_prints as photos
    import video_frames

PLACES = (.1, .5, .9)                       # the pictures to compare, as parts of the length
LENGTH = .5                                 # seconds that the lengths may differ
START = 2                                   # seconds that the starts may differ


def prints(ffmpeg, play, seconds, frame, stop):
    """What the three pictures look like. The numbers of `photo_prints.fingerprint`, with the colours in a short form."""
    found = []
    for part in PLACES:
        video_frames.picture(ffmpeg, play, round(seconds * part, 2), frame, stop)
        with Image.open(frame) as image:
            seen = photos.fingerprint(image)
        found.append({'hash': seen['hash'], 'rgb': bytes(seen['rgb']).hex(), 'ratio': round(seen['ratio'], 4)})
    return found


def alike(one, two):
    """Whether two videos have the same length and show the same pictures. Says nothing about when they were made."""
    if abs(one['seconds'] - two['seconds']) > LENGTH or not one.get('prints') or not two.get('prints'):
        return False
    return all(photos.similarity({**a, 'rgb': bytes.fromhex(a['rgb'])}, {**b, 'rgb': bytes.fromhex(b['rgb'])}) is not None
               for a, b in zip(one['prints'], two['prints'], strict=True))


def start(details):
    """The moment when a video begins, or None when it is not known for sure."""
    if details.get('dateUncertain') or not details.get('taken'):
        return None
    try:
        moment = dt.datetime.fromisoformat(details['taken'])
    except ValueError:
        return None
    return moment if moment.tzinfo else None


def same(one, two):
    first, second = start(one), start(two)
    return bool(first and second and abs((first - second).total_seconds()) <= START and alike(one, two))


def in_events(uploads):
    """{video id: (event, hidden)} for the videos in events that take new ones."""
    dated, found = uploads.date_events(), {}
    for event in uploads.events():
        if event.get('deleted') or event['id'] in dated:
            continue
        hidden = set(event.get('hiddenPhotos', ()))
        for item in event['photos']:
            if item.get('media') == 'video':
                found[item['id'].removeprefix('upload-')] = (event['id'], item['id'] in hidden)
    return found


def earlier(uploads, rows):
    """{video id: (the video it repeats, its event, hidden)} for new videos, oldest first. The event is '' when the first
    one is new too. A video that shows wins over a hidden one."""
    known, found, new = in_events(uploads), {}, []
    with closing(uploads.connect()) as db:
        for row in rows:
            details = json.loads(row['details'])
            if start(details) is None or not details.get('prints'):
                continue
            near = db.execute("""SELECT id,details FROM video_files WHERE status='published' AND id!=? AND json_type(details,'$.prints') IS NOT NULL
                AND abs(json_extract(details,'$.seconds')-?)<=? ORDER BY rowid""", (row['id'], details['seconds'], LENGTH)).fetchall()
            twins = [(twin['id'], *known[twin['id']]) for twin in near if twin['id'] in known and same(details, json.loads(twin['details']))]
            twins += [(ident, '', False) for ident, other in new if same(details, other)]
            if twins:
                found[row['id']] = min(twins, key=lambda twin: twin[2])
            else:
                new.append((row['id'], details))
    return found


def together(groups, behind):
    """Put each new video of `behind` into the event of the video it repeats. `groups` is what `auto_groups` answered."""
    for ident, (first, event, _) in behind.items():
        for group in groups:
            group['photoIds'] = [other for other in group['photoIds'] if other != ident]
        group = next((group for group in groups if (group.get('target') == event if event else first in group['photoIds'])), None)
        if group is None:
            group = {'target': event, 'photoIds': []}
            groups.append(group)
        group['photoIds'].append(ident)
    return [group for group in groups if group['photoIds']]


def separated(db, members):
    """Whether an administrator has decided about the shown video of a stack and another one of it."""
    return any(members[0] in chosen and chosen.intersection(members[1:])
               for chosen in (set(json.loads(row[0])) for row in db.execute('SELECT photos FROM event_series_choices')))


def stack(db, behind, events):
    """Show the first video of each pair and keep the new one behind it. `events`: every event by its id, with the new
    videos in place. Inside the transaction that places them."""
    home = {item['id']: event for event in events.values() if not event.get('deleted') for item in event['photos']}
    for ident, (first, _, _) in behind.items():
        ident, first = 'upload-' + ident, 'upload-' + first
        event = home.get(first)
        if not event or event is not home.get(ident) or first in event.get('hiddenPhotos', ()):
            raise ValueError('The videos of this import have changed. Finish it again.')
        rows = db.execute('SELECT id,cover,alternate,members FROM photo_stacks WHERE event=?', (event['id'],)).fetchall()
        for number, cover, alternate, members in rows:
            members = json.loads(members) if members else [cover, alternate]
            if first in members and not separated(db, members):
                db.execute('UPDATE photo_stacks SET members=? WHERE id=?', (json.dumps([*members, ident]), number))
                break
        else:
            number = hashlib.sha256(f'video|{first}|{ident}'.encode()).hexdigest()[:24]
            db.execute('INSERT INTO photo_stacks(id,event,cover,alternate,batch,members,score,at,picked) VALUES(?,?,?,?,?,?,?,?,?)',
                       (number, event['id'], first, ident, 'video-' + number, json.dumps([first, ident]), 0.0,
                        dt.datetime.now(dt.timezone.utc).isoformat(), first))
