"""When the pictures of a video hold it as private, and the second look at videos that an older rule held.

A photo is held by one sign. A video has up to 300 pictures, and a beach or a pool looks private in one of them now and
then. So a video is held when a part of the body shows in two of its pictures, or when at least half of its pictures would
hold a photo. The price: a private moment
of a second or two can pass. See docs/parts/privacy-check.md.
"""
from contextlib import closing
import json

try:
    from . import screening
except ImportError:
    import screening

RULE = 2                                    # in the details of a video: the rule that decided. A higher number looks again
BODIES = 2                                  # pictures that show a part of the body
SHARE = .5                                  # of all pictures, when only the scene looks private
AGAIN = {'private', 'document', 'screenshot', 'small'}     # a video that waits for these alone is worth a second look


def signs(scores, admit=None):
    """What one picture says: `private`, and `scene` with it when no part of the body is the reason. The scores that only
    photos use (`bare`) are left out, because the rule for videos was measured without them."""
    admit = admit or screening.admission
    scores = {key: value for key, value in scores.items() if key not in ('bare', 'bare_small')}

    def held(values):
        said = admit(values)
        return said[0] if isinstance(said, tuple) else said

    said = held(scores)
    if said not in ('clear', 'hold'):
        return None                         # the check cannot run now
    if said == 'clear':
        return []
    return ['private'] if held({**scores, 'context': 0}) != 'clear' else ['private', 'scene']


def settle(found, frames):
    """The findings that count, as the page shows them. Without enough private pictures none of them is private."""
    private = [item for item in found if 'private' in item['why']]
    bodies = sum('scene' not in item['why'] for item in private)
    least = min(BODIES, frames)             # a video of a second has one picture
    held = bodies >= least or len(private) >= max(least, SHARE * frames)
    drop = {'scene'} if held else {'scene', 'private'}
    kept = [{**item, 'why': [why for why in item['why'] if why not in drop]} for item in found]
    return [item for item in kept if item['why']]


def verdict(details, found, small):
    """Apply the rule to the total frame count, including frames that did not need a second look."""
    look = details.pop('look')
    details.update(frames=look.get('of', len(look['times'])), rule=RULE)
    found = settle(found, details['frames'])
    why = {reason for item in found for reason in item['why']}
    if min(details.get('width', small), details.get('height', small)) < small:
        found, why = [*found, {'at': 0, 'why': ['small']}], why | {'small'}
    return found, why


def readers(uploads):
    return bool(uploads.screening and {'documents', 'nudity'} <= set(uploads.processing_handlers))


def copy_stamp(uploads, ident):
    path = uploads.videos.target(ident, 'play')
    try:
        if path.is_file() and not path.is_symlink():
            stat = path.stat()
            return [stat.st_size, stat.st_mtime_ns, stat.st_ino]
    except OSError:
        pass
    return None


def hidden(db, batch):
    return db.execute('SELECT 1 FROM import_hidden WHERE batch=?', (batch,)).fetchone() is not None


def stopped(db, uploads, row):
    """Return a second look to review if its evidence no longer applies. Never discard an existing original."""
    details = json.loads(row['details'])
    prior = details.get('secondLook')
    if not prior and 'of' not in (details.get('look') or {}):
        return False
    # A checkpoint from before the copy stamp was introduced has no evidence about this copy.
    ident = row['id']
    same = prior and prior['stamp'] == copy_stamp(uploads, ident)
    if same and readers(uploads) and not hidden(db, row['batch']):
        return False
    details.pop('look', None)
    details.pop('secondLook', None)
    if prior:
        details.update(found=prior['found'], privacy=prior['privacy'])
    if not same:
        details.update(privacy='unavailable', rule=RULE)
    db.execute("UPDATE video_files SET status=?,details=? WHERE id=? AND status IN ('processing','ready')",
               (prior['status'] if prior else 'similar', json.dumps(details), ident))
    return True


def look_again(uploads):
    """Videos that an older rule held get a second look, at the pictures that held them and no others. Returns how many,
    or None while a check is missing: without it nothing would be found, and the video would go free."""
    if not readers(uploads):
        return None
    count = 0
    with closing(uploads.connect()) as db, db:
        db.execute('BEGIN IMMEDIATE')
        for row in db.execute("""SELECT id,batch,status,details FROM video_files WHERE status IN ('document','similar')
                AND coalesce(json_extract(details,'$.rule'),1)<? AND json_extract(details,'$.found') IS NOT NULL""", (RULE,)).fetchall():
            details = json.loads(row['details'])
            found = details['found']
            times = sorted({item['at'] for item in found if set(item['why']) - {'small'}})
            if details.get('reviewUndone') or not times or not details.get('frames') or any(set(item['why']) - AGAIN for item in found):
                continue
            stamp = copy_stamp(uploads, row['id'])
            if not stamp or stamp[0] != details.get('playBytes', stamp[0]) or hidden(db, row['batch']):
                continue
            details['secondLook'] = dict(found=found, status=row['status'], privacy=details.get('privacy', 'hold'), stamp=stamp)
            del details['found']
            details['look'] = {'found': [], 'next': 0, 'times': times, 'of': details['frames']}
            db.execute("UPDATE video_files SET status='queued',details=? WHERE id=?", (json.dumps(details), row['id']))
            count += 1
    return count
