"""What an import app learns before it sends: which items of a library the album has received before.

The answer is about the app's own ids and edit times. It never says what became of an item, only whether sending it
again is of use.
"""
from contextlib import closing
import json

try:
    from . import upload_hints as photos, video_backup
except ImportError:
    import upload_hints as photos
    import video_backup

MOST = 2000                                 # items in one question
PART = 400                                  # items in one query: SQLite limits the number of values
SEEN = {'upload_files': ('published', 'similar', 'document', 'duplicate', 'dismissed', 'removed', 'deleted'),
        # `ready` after its batch was finished: an administrator has allowed the video, and it waits for its place.
        'video_files': ('ready', 'published', 'similar', 'document', 'duplicate', 'dismissed', 'removed', 'deleted')}
# The same bytes cannot become usable, so sending them again is of no use. Other errors may pass.
FORMAT = ('Only JPEG, PNG, HEIC and WebP are supported', 'Animated images are not supported')
FINAL = ('format', 'length', 'unreadable', 'failed')


def asked_for(payload):
    """The checked question: item id -> edit time."""
    if not isinstance(payload, dict) or set(payload) - {'source', 'library', 'photos'} or not all(isinstance(payload.get(key), str) for key in ('source', 'library')):
        raise ValueError('Invalid request')
    items = payload.get('photos')
    if not isinstance(items, list) or len(items) > MOST:
        raise ValueError('Ask about at most 2,000 photos at a time')
    asked = {}
    for item in items:
        if not isinstance(item, dict) or not all(isinstance(item.get(key), str) and item[key] for key in ('id', 'rev')):
            raise ValueError('Invalid photo list')
        hint = photos.clean_hints(item['id'], item['rev'])
        asked[hint['asset']] = hint['rev']
    return asked


def answer(uploads, payload):
    """`known`: received before in the same or a newer edit. `older`: only an earlier edit was received. `refused`: this
    very edit arrived and can never be used. An item is in at most one list.

    An item counts once its batch was finished and its file was read: placed, waiting for a parent, a copy, or refused
    for good. One that failed in passing, or sits in a batch nobody finished, is in no list, so the app sends it again.
    So does a video that a restore could not bring back: whichever library has it may send it."""
    asked = asked_for(payload)
    library = (payload['source'], payload['library'])
    ids, have, refused = list(asked), {}, {}

    def rows(db, columns, table, part, where, *values):
        return db.execute(f"""SELECT {columns} FROM upload_hints h JOIN {table} f ON f.id=h.file JOIN upload_batches b ON b.id=f.batch
            WHERE h.asset IN ({','.join('?' * len(part))}) AND json_extract(b.payload,'$.import.source')=?
            AND json_extract(b.payload,'$.import.library')=? AND {where}""", (*part, *library, *values))

    with closing(uploads.connect()) as db:
        lost = video_backup.lost(uploads.videos, db)
        for start in range(0, len(ids), PART):
            part = ids[start:start + PART]
            for table, seen in SEEN.items():
                same = "json_extract(f.details,'$.duplicateOf')" if table == 'video_files' else 'NULL'
                for item, edit, ident, copy_of in rows(db, f'h.asset,h.rev,f.id,{same}', table, part, f"b.published=1 AND f.status IN ({','.join('?' * len(seen))})", *seen):
                    if not lost & {ident, copy_of}:
                        have[item] = max(edit, have.get(item, ''))
            for item, edit, reason in rows(db, "h.asset,h.rev,json_extract(f.payload,'$.reason')", 'upload_files', part, "f.status='error'"):
                if edit == asked[item] and reason in FORMAT:
                    refused[item] = 'format'
            for item, edit, code in rows(db, "h.asset,h.rev,json_extract(f.details,'$.code')", 'video_files', part, "f.status='error'"):
                if edit == asked[item] and code in FINAL:
                    refused[item] = code
        for links, in db.execute('SELECT links FROM import_operations WHERE undone=0 AND source=? AND library=?', library):
            for item, edit, _, _ in json.loads(links):
                if item in asked:
                    have[item] = max(edit, have.get(item, ''))
    known = {item for item in ids if have.get(item, '') >= asked[item]}
    return {'known': [item for item in ids if item in known],
            'older': [item for item in ids if item in have and item not in known and item not in refused],
            'refused': [{'id': item, 'reason': refused[item]} for item in ids if item in refused and item not in known]}
