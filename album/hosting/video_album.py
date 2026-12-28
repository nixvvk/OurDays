"""Names on videos that are in the album already: a list of the videos without any, a list of those with a name that an
administrator set by hand, and the correction of such a name.

Only those names change here (`details.named`, see video_names.py). A name from the import or from a face stays, because it
is corrected where it was made. The video keeps its event, its day and its place, whatever is said.
"""
from contextlib import closing
import json
import re

try:
    from . import recognition_results, video_names, video_people
except ImportError:
    import recognition_results
    import video_names
    import video_people

PAGE = 12
GONE = 'This video is no longer in the album. Refresh the page.'


def groups(admin, db):
    """The videos that the family can see, as [(event, item)] with the newest first: `album` names nobody, `hand` has a name
    that somebody chose by hand. The second list needs no face recognition, so such a name can always be corrected."""
    hand = {'upload-' + ident: bool(named) for ident, named in db.execute(
        "SELECT id,coalesce(json_array_length(details,'$.named'),0) FROM video_files WHERE status='published'")}
    found = {'album': [], 'hand': []}
    if not hand:            # before the events are read: many albums have no video at all
        return found
    automatic = {photo for photo, _ in video_people.origins(db)}        # laid over the event when it is read
    for ident, (event, item) in recognition_results.shown(admin, db).items():
        if hand.get(ident):
            found['hand'].append((event, item))
        elif ident in hand and ident not in automatic and not item.get('people'):
            found['album'].append((event, item))
    for rows in found.values():
        rows.sort(key=lambda row: (str(row[1].get('date', '')), row[1]['id']), reverse=True)
    return found


def card(db, row, event, item, people, reader, known):
    ident = row['id']
    return {'id': ident, 'date': str(item.get('date', '')), 'seconds': item.get('seconds', 0), 'event': event.get('title', ''),
            'preview': f'/api/admin/media/upload-{ident}/preview', 'play': f'/api/admin/upload-media/{ident}/play',
            'unnamed': not item.get('people'), 'who': video_names.published(db, row, item, people, reader, known)}


def listed(admin, group='album', offset=0, video=None):
    """One page of a list of `groups`, or the card of one video that the family can see."""
    uploads = admin.store.uploads
    reader = getattr(uploads.processing_handlers.get('faces'), 'reader', None)
    members, known = admin.store.site_settings()['members'], uploads.family_rules.members
    people = {m['id'] for m in video_names.family(members, known) if m.get('kind') != 'pet'}
    with closing(uploads.connect()) as db:
        if video:
            found = recognition_results.shown(admin, db).get('upload-' + video)
            rows, total = [found] if found else [], 1
        else:
            rows = groups(admin, db)[group]
            total = len(rows)
            offset = max(0, min(offset, total - 1)) // PAGE * PAGE
            rows = rows[offset:offset + PAGE]
        cards = []
        for event, item in rows:
            row = db.execute("SELECT id,details FROM video_files WHERE id=? AND status='published'", (item['id'][7:],)).fetchone()
            if row:
                cards.append(card(db, row, event, item, people, reader, known))
    if video and not cards:
        raise LookupError(GONE)
    return {'group': group, 'total': total, 'offset': 0 if video else offset, 'page': PAGE, 'videos': cards, 'members': video_names.choices(members, known)}


def correct(admin, video, names):
    """Say who is in a video that is in the album. `names` are those chosen by hand; what is sure stays as it is."""
    if not isinstance(video, str) or not re.fullmatch('[a-f0-9]{32}', video):
        raise ValueError('Invalid request')
    uploads = admin.store.uploads
    members, known = admin.store.site_settings()['members'], uploads.family_rules.members
    names = video_names.wanted(names, members, known)
    with admin.people.lock, uploads.lock, closing(uploads.connect()) as db, db:
        db.execute('BEGIN IMMEDIATE')
        if getattr(admin.store, 'recognition_block', None):
            raise FileExistsError
        row = db.execute("SELECT id,details FROM video_files WHERE id=? AND status='published'", (video,)).fetchone()
        entry = next(((key, event, item) for key, raw in db.execute('SELECT id,payload FROM upload_timeline WHERE instr(payload,?)', ('upload-' + video,))
                      for event in [json.loads(raw)] for item in event['photos'] if item['id'] == 'upload-' + video), None)
        if not row or not entry:
            raise LookupError(GONE)
        key, event, item = entry
        details = json.loads(row['details'])
        before = set(details.get('named', ()))
        sure = video_names.sure(db, details, item, known)
        # Somebody who has no button on the card is not taken out: sure for another reason too, or no longer shown in the album.
        kept = before & sure | before - {m['id'] for m in video_names.family(members, known)}
        after = set(names) | kept
        if after == before:
            return
        gone = {known.get(name) for name in before - after - sure}
        shown = [name for name in item.get('people', []) if name not in gone]
        item['people'] = shown + [known[name] for name in sorted(after - before) if known[name] not in shown]
        details['named'] = sorted(after)
        if not after:
            details.pop('named')
        db.execute('UPDATE video_files SET details=? WHERE id=?', (json.dumps(details), video))
        db.execute('UPDATE upload_timeline SET payload=? WHERE id=?', (json.dumps(event), key))
