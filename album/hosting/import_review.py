"""Preview and apply choices from the import history and Sort imports pages."""
import json
import re


def hide(db, batch, changed, token):
    try:
        from . import video_own
    except ImportError:
        import video_own
    db.executemany('INSERT INTO import_hidden VALUES(?,?,?)', ((batch, p, token) for p in changed))
    video_own.cancel_pending(db, batch=batch)
    # A previous build could leave a completed second look waiting for placement.
    rows = db.execute("""SELECT id,details FROM video_files WHERE batch=? AND status='ready'
                         AND json_type(details,'$.secondLook')='object'""", (batch,)).fetchall()
    for video, raw in rows:
        details = json.loads(raw)
        prior = details.pop('secondLook')
        details.pop('look', None)
        details.update(found=prior['found'], privacy=prior['privacy'])
        db.execute('UPDATE video_files SET status=?,details=? WHERE id=?', (prior['status'], json.dumps(details), video))


def waiting_count(db, batch):
    """Include automatic videos between the decision and placement."""
    photos = db.execute("SELECT count(*) FROM upload_files WHERE batch=? AND status IN ('similar','document')", (batch,)).fetchone()[0]
    videos = db.execute("""SELECT count(*) FROM video_files WHERE batch=? AND (status IN ('similar','document')
        OR (status='ready' AND json_type(details,'$.ownStep')='object'))""", (batch,)).fetchone()[0]
    return photos + videos


def shared_copies(db, batch, own):
    """Other imports that keep a published photo visible."""
    shared, hashes = set(), {}
    for photo, sha in own.items():
        if sha:
            hashes.setdefault(sha, set()).add(photo)
    for sha, other in db.execute("""SELECT f.sha,json_extract(f.payload,'$.duplicateOf')
            FROM upload_files f JOIN upload_batches b ON f.batch=b.id
            WHERE f.batch<>? AND b.published=1 AND f.status IN ('published','duplicate')
            AND NOT coalesce(json_extract(b.payload,'$.discarded'),0)""", (batch,)):
        shared.update(hashes.get(sha, ()))
        if other:
            shared.add('upload-' + other.removeprefix('upload-'))
    for raw, in db.execute('SELECT links FROM import_operations WHERE undone=0'):
        shared.update(link[2] for link in json.loads(raw))
    return shared


def matching_frames(items, photos):
    """Only frames counted on the page and still eligible when the user confirms."""
    if (not isinstance(photos, list) or not 1 <= len(photos) <= 500
            or not all(isinstance(i, str) and re.fullmatch('[a-f0-9]{32}', i) for i in photos)
            or len(set(photos)) != len(photos)):
        raise ValueError('Invalid photo list')
    approved = set(photos)
    return [(i['id'], i['twin']) for i in items if i['group'] == 'frame' and i['id'] in approved]
