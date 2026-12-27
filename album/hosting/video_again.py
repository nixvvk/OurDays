"""The second look at videos that an older rule held (video_private.RULE).

Such a video keeps its status and its findings while its pictures are looked at again. Only the finished decision is
written, in one step. So a stop, a backup, a hidden import, Undo and an older version of the album meet a video that waits,
as before."""
from contextlib import closing
import json
import shutil
import time

try:
    from . import error_log, video_copies, video_frames, video_private
except ImportError:
    import error_log
    import video_copies
    import video_frames
    import video_private

AGAIN = {'private', 'document', 'screenshot', 'small'}     # a video that waits for these alone is worth a second look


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


def times(row):
    """The pictures of this waiting video that are worth a second look, or nothing."""
    details = json.loads(row['details'])
    found = details['found']
    if details.get('reviewUndone') or not details.get('frames') or any(set(item['why']) - AGAIN for item in found):
        return []
    return sorted({item['at'] for item in found if set(item['why']) - {'small'}})


def look_again(videos):
    """Look at one waiting video again, at the pictures that held it and no others. Returns True, False when none is left,
    or None when it has to try later. Without its checks nothing would be found, and the video would go free."""
    uploads = videos.uploads
    if not readers(uploads):
        return None
    with closing(uploads.connect()) as db:
        rows = db.execute("""SELECT * FROM video_files WHERE status IN ('document','similar') AND coalesce(json_extract(details,'$.rule'),1)<?
            AND json_extract(details,'$.found') IS NOT NULL AND batch NOT IN (SELECT batch FROM import_hidden) ORDER BY rowid""", (video_private.RULE,)).fetchall()
    rows = [row for row in rows if row['id'] not in videos.left_alone and times(row)]
    if not rows:
        return False
    row = next((row for row in rows if videos.postponed.get(row['id'], (0, 0))[1] <= time.monotonic()), None)
    if not row:
        return None
    ident = row['id']
    try:
        if check_again(videos, row):
            videos.again.pop(ident, None)
            videos.postponed.pop(ident, None)
    except video_copies.Stopped:
        pass
    except Exception as error:                  # it says nothing about the video, which goes on waiting
        error_log.report(error)
        videos.postponed[ident] = [videos.postponed.get(ident, (0, 0))[0], time.monotonic() + 600]
    return True


def check_again(videos, row):
    """Returns whether this video is done, with a new decision or without one."""
    uploads, ident, ffmpeg = videos.uploads, row['id'], videos.tools().get('ffmpeg')
    stamp, moments = copy_stamp(uploads, ident), times(row)
    look = videos.again.get(ident)              # in memory only: a stop costs the few pictures of one video
    if not look or look['times'] != moments:
        look = videos.again[ident] = {'stamp': stamp, 'times': moments, 'next': 0, 'found': []}
    if not stamp or stamp != look['stamp'] or stamp[0] != json.loads(row['details']).get('playBytes', stamp[0]):
        videos.left_alone.add(ident)            # not the copy that was checked, or none
        return True
    work = uploads.root / 'video' / f'.work-{ident}'
    try:
        shutil.rmtree(work, ignore_errors=True)
        work.mkdir()
        while look['next'] < len(moments):
            if videos.photos_wait():
                return False
            at = moments[look['next']]
            try:
                video_frames.picture(ffmpeg, videos.target(ident, 'play'), at, work / 'frame.jpg', uploads.stop)
                why = videos.judge(work / 'frame.jpg')
            except (video_frames.Unavailable, video_copies.Failed) as error:
                if not videos.give_up(ident, look, error):
                    return False
                videos.left_alone.add(ident)    # this picture cannot be checked, so the old decision stays
                return True
            if why:
                look['found'].append({'at': at, 'why': why})
            look['next'] += 1
    finally:
        shutil.rmtree(work, ignore_errors=True)
    return write(videos, row, look)


def write(videos, row, look):
    """The new decision, if everything is still as it was when the look began."""
    uploads, ident = videos.uploads, row['id']
    with closing(uploads.connect()) as db, db:
        db.execute('BEGIN IMMEDIATE')
        now = db.execute("SELECT * FROM video_files WHERE id=? AND status IN ('document','similar')", (ident,)).fetchone()
        if not now or hidden(db, now['batch']):
            return True
        if copy_stamp(uploads, ident) != look['stamp']:
            videos.left_alone.add(ident)        # another copy: only the old pictures were looked at, so a person decides
            return True
        if now['details'] != row['details'] or not readers(uploads):
            return False
        if db.execute("SELECT 1 FROM video_files WHERE sha256=? AND size=? AND id!=? AND status IN ('published','removed','deleted')",
                      (now['sha256'], now['size'], ident)).fetchone() or db.execute(
                          'SELECT 1 FROM removed_photos WHERE sha=?', (now['sha256'],)).fetchone():
            # The same video is in the album, or was removed: a person decides.
            videos.left_alone.add(ident)
            return True
        details = json.loads(now['details'])
        prior = dict(found=details.pop('found'), status=now['status'], privacy=details.get('privacy', 'hold'), stamp=look['stamp'], rule=details.get('rule', 1))
        status, more = video_private.outcome(details, *video_private.verdict(details, look['found']))
        if status == 'ready':
            details['secondLook'] = prior       # until an event shows it, see stopped()
        db.execute('UPDATE video_files SET status=?,details=? WHERE id=?', (status, json.dumps({**details, 'rule': video_private.RULE, **more}), ident))
    return True


def stopped(db, uploads, row):
    """Between the decision and the event: let the video wait again when the copy changed, a check is missing or its import
    was hidden. Never discards a file."""
    prior = json.loads(row['details']).get('secondLook')
    if not prior:
        return False
    same = prior['stamp'] == copy_stamp(uploads, row['id'])
    if same and readers(uploads) and not hidden(db, row['batch']):
        return False
    wait_again(db, row['id'], row['details'], same)
    return True


def wait_again(db, ident, raw, same=True):
    """Take the decision back: the video waits with its old findings. `same`: its copy is still the one that was checked."""
    details = json.loads(raw)
    prior = details.pop('secondLook')
    details.update(found=prior['found'], privacy=prior['privacy'] if same else 'unavailable')
    if same:
        details['rule'] = prior.get('rule', 1)      # so it gets its second look later
    db.execute("UPDATE video_files SET status=?,details=? WHERE id=? AND status='ready'", (prior['status'], json.dumps(details), ident))


def cancel(db, batch):
    """In the step that hides an import, so that also an older version of the album finds these videos waiting."""
    for ident, raw in db.execute("""SELECT id,details FROM video_files WHERE batch=? AND status='ready'
            AND json_type(details,'$.secondLook')='object'""", (batch,)).fetchall():
        wait_again(db, ident, raw)
