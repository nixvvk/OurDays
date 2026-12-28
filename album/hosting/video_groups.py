"""Three groups in "Videos to check" that an administrator can allow or set aside many at once: videos in which the album
found no face (`none`), those with only faces put aside as people outside the family (`outside`), and those with faces where
not all were put aside and the album is not sure of anybody (`faces`).

A video is in a group only when its faces were really read, and only while it waits for nothing but names. One that is not
read yet, could not be read, or lost its faces because somebody was forgotten is in none of them. The whole click is one step
for Undo.
"""
from collections import Counter
from contextlib import closing
import json
import re

try:
    from . import video_checks, video_review
except ImportError:
    import video_checks
    import video_review

PAGE = 48
WAITS = """status='similar' AND json_type(details,'$.awaitPeople') IS NOT NULL AND json_type(details,'$.likeHidden') IS NULL
    AND json_extract(details,'$.privacy')='clear'"""
GROUPS = {
    'none': f'{WAITS} AND id IN (SELECT video FROM video_read WHERE faces=0)',
    'outside': f"""{WAITS} AND id IN (SELECT video FROM video_read) AND id IN (SELECT video FROM video_face WHERE aside)
        AND id NOT IN (SELECT video FROM video_face WHERE NOT aside)""",
    'faces': f"""{WAITS} AND id IN (SELECT video FROM video_read WHERE faces>0)
        AND id IN (SELECT video FROM video_face WHERE NOT aside)
        AND id NOT IN (SELECT video FROM video_face WHERE member IS NOT NULL)
        AND id NOT IN (SELECT f.video FROM video_face f JOIN video_sure s ON s.face=f.id)
        AND id NOT IN (SELECT d.video FROM video_draw d JOIN video_check c ON c.id=d.round
                       JOIN video_face f ON f.id=d.face WHERE NOT f.aside AND {video_checks.ON})
        AND coalesce(json_array_length(details,'$.asked.members'),0)=0"""}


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


def decide(uploads, group, videos, action='dismiss'):
    """Allow or set aside the ticked videos in one step. Videos that left the group or cannot be allowed stay as they are.
    Returns (step or None, how many were taken, {reason: count} for those that stayed)."""
    if (group not in GROUPS or action not in ('allow', 'dismiss') or not isinstance(videos, list) or not 0 < len(videos) <= PAGE
            or len({*map(str, videos)}) != len(videos)
            or any(not isinstance(video, str) or not re.fullmatch('[a-f0-9]{32}', video) for video in videos)):
        raise ValueError('Invalid request')
    step, taken, reasons = video_review.new_step(), 0, Counter()
    with uploads.lock, closing(uploads.connect()) as db, db:
        db.execute('BEGIN IMMEDIATE')
        for video in videos:
            row = db.execute(f'SELECT status,sha256,details,({GROUPS[group]}) ok FROM video_files WHERE id=?', (video,)).fetchone()
            if not row or not row['ok']:
                if action == 'allow' and row and row['status'] in ('similar', 'document'):
                    if row['status'] == 'document':
                        reasons['document'] += 1
                        continue
                    if json.loads(row['details']).get('privacy', 'clear') != 'clear':
                        reasons['private'] += 1
                        continue
                reasons['gone'] += 1
                continue
            try:
                video_review.apply(db, action, video, row, step, allow_document=False)
                taken += 1
            except video_review.Refused as error:
                reasons[error.reason] += 1
        if not taken and not (action == 'allow' and set(reasons) - {'gone'}):
            raise LookupError('These videos are no longer waiting. Refresh the page.')
    if taken:
        uploads.videos.wake.set()
    return step if taken else None, taken, dict(reasons)


def set_aside(uploads, group, videos):
    """Set the ticked videos aside in one step."""
    step, taken, _ = decide(uploads, group, videos, 'dismiss')
    return step, taken
