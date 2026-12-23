"""Two groups in "Videos to check" that an administrator can set aside many at once: the videos in which the album found
no face (`none`), and those with only faces that somebody put aside as people outside the family (`outside`).

A video is in a group only when its faces were really read, and only while it waits for nothing but names. One that is not
read yet, could not be read, or lost its faces because somebody was forgotten is in neither. The whole group is one step
for Undo.
"""
from contextlib import closing
import json
import re

try:
    from . import video_review
except ImportError:
    import video_review

PAGE = 48
WAITS = """status='similar' AND json_type(details,'$.awaitPeople') IS NOT NULL AND json_type(details,'$.likeHidden') IS NULL
    AND json_extract(details,'$.privacy')='clear'"""
GROUPS = {
    'none': f'{WAITS} AND id IN (SELECT video FROM video_read WHERE faces=0)',
    'outside': f"""{WAITS} AND id IN (SELECT video FROM video_read) AND id IN (SELECT video FROM video_face WHERE aside)
        AND id NOT IN (SELECT video FROM video_face WHERE NOT aside)"""}


def counts(db):
    return {name: db.execute(f'SELECT count(*) FROM video_files WHERE {which}').fetchone()[0] for name, which in GROUPS.items()}


def listed(uploads, group, offset=0):
    """One page of a group, the oldest first."""
    if group not in GROUPS:
        raise ValueError('Invalid request')
    with closing(uploads.connect()) as db:
        total = counts(db)[group]
        offset = max(0, min(offset, total - 1)) // PAGE * PAGE
        rows = db.execute(f"""SELECT id,json_extract(details,'$.date') date,json_extract(details,'$.seconds') seconds FROM video_files
            WHERE {GROUPS[group]} ORDER BY date IS NULL,date,rowid LIMIT ? OFFSET ?""", (PAGE, offset)).fetchall()
    return {'group': group, 'total': total, 'offset': offset, 'page': PAGE, 'videos': [
        {'id': row['id'], 'date': row['date'] or '', 'seconds': row['seconds'] or 0, 'thumb': f"/api/admin/held-media/{row['id']}/thumb",
         'play': f"/api/admin/upload-media/{row['id']}/play"} for row in rows]}


def set_aside(uploads, group, videos):
    """Set the ticked videos aside in one step. One that left the group since the page was read stays as it is.
    Returns the step and how many it took."""
    if (group not in GROUPS or not isinstance(videos, list) or not 0 < len(videos) <= PAGE or len({*map(str, videos)}) != len(videos)
            or any(not isinstance(video, str) or not re.fullmatch('[a-f0-9]{32}', video) for video in videos)):
        raise ValueError('Invalid request')
    step, taken = video_review.new_step(), 0
    with uploads.lock, closing(uploads.connect()) as db, db:
        db.execute('BEGIN IMMEDIATE')
        for video in videos:
            row = db.execute(f'SELECT status,details FROM video_files WHERE id=? AND {GROUPS[group]}', (video,)).fetchone()
            if row:
                details = {**json.loads(row['details']), 'held': video_review.receipt(step, row['status'])}
                db.execute("UPDATE video_files SET status='dismissed',details=? WHERE id=?", (json.dumps(details), video))
                taken += 1
        if not taken:
            raise LookupError('These videos are no longer waiting. Refresh the page.')
    return step, taken
