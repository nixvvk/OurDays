"""The review of videos that wait for an administrator: list them, show the picture that held one, and let an
administrator allow a video or set it aside. An allowed video is `ready`; `video_places.py` puts it into an event.

A video waits because the check of its pictures holds it, or because nobody has said who is in it (`awaitPeople`).
The page counts those whose import asked for two family members (`FEW`), and lists them only when somebody asks.

A decision is one step, with the receipt `details.held` in the form of a held photo: `batch` names the step and `as` is
the status before it. `UploadStore.held_return` takes a step back, for photos and videos. The files of a video that was
set aside are deleted after 30 days.
"""
from collections import Counter
from contextlib import closing
import datetime as dt
import json
import re
import shutil
import tempfile
import threading
import time
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

try:
    from . import video_album, video_copies, video_frames, video_groups, video_names, video_own, video_private
except ImportError:
    import video_album
    import video_copies
    import video_frames
    import video_groups
    import video_names
    import video_own
    import video_private

PAGE = 12
ASIDE_DAYS = 30                             # to undo; the page says this number too
# An import can ask for two family members in each video. Its videos without names wait for the names, not for a decision.
# An administrator can still add them: the list shows them after all others when the page asks.
FEW = """status='similar' AND json_type(details,'$.awaitPeople') IS NOT NULL AND
    EXISTS(SELECT 1 FROM upload_batches b WHERE b.id=video_files.batch AND json_extract(b.payload,'$.import.minimumMembers')>1)"""
ALL = "status IN ('similar','document')"
HELD = f"{ALL} AND NOT ({FEW})"
# Only the names are missing: the check found nothing, and it is no copy of a hidden video. The page can add many of these at once.
UNNAMED = """(status='similar' AND json_type(details,'$.awaitPeople') IS NOT NULL AND json_type(details,'$.likeHidden') IS NULL
    AND coalesce(json_extract(details,'$.privacy'),'')='clear' AND coalesce(json_extract(details,'$.date'),'')!='')"""
GONE = 'This video is no longer waiting. Refresh the page.'
showing = threading.Lock()                  # one picture at a time: each one starts FFmpeg


def waiting(db):
    return db.execute(f'SELECT count(*) FROM video_files WHERE {HELD}').fetchone()[0]


def listed(uploads, members, offset=0, few=False):
    """What waits, and the last step that can be undone. What needs a careful look comes first, then the oldest. With `few`
    also the videos that wait for two family members, after all others."""
    reader = getattr(uploads.processing_handlers.get('faces'), 'reader', None)
    people = {m['id'] for m in video_names.family(members) if m.get('kind') != 'pet'}
    with closing(uploads.connect()) as db:
        total = waiting(db)
        two = db.execute(f'SELECT count(*) FROM video_files WHERE {FEW}').fetchone()[0]
        offset = max(0, min(offset, total + (two if few else 0) - 1)) // PAGE * PAGE
        rows = db.execute(f"""SELECT id,batch,status,details,{UNNAMED} unnamed,({FEW}) few FROM video_files WHERE {ALL if few else HELD}
            ORDER BY few,unnamed,rowid LIMIT ? OFFSET ?""", (PAGE, offset)).fetchall()
        senders = {batch: uploads.import_sender(json.loads(said).get('import', {}), members) for batch in {row['batch'] for row in rows}
                   for said, in db.execute('SELECT payload FROM upload_batches WHERE id=?', (batch,))}
        groups = video_groups.counts(db)
        words = video_own.judge(db, people=people)
        own = {'reader': bool(reader), 'comparisonFailed': video_own.matching.failed(db), 'waits': dict(Counter(why for why, _ in words.values())),
               'asks': video_own.imports(db, words, lambda sent: uploads.import_sender(sent, members))}
        known = {row['id']: video_names.known(db, row, people, reader) for row in rows}
        last = db.execute("""SELECT json_extract(details,'$.held.batch') step,count(*) videos,sum(status!='dismissed') allowed FROM video_files
            WHERE status IN ('ready','dismissed','published') AND json_extract(details,'$.held.batch') IS NOT NULL GROUP BY step ORDER BY step DESC LIMIT 1""").fetchone()
    cards = []
    for row in rows:
        said, base = json.loads(row['details']), f"/api/admin/held-media/{row['id']}/"
        who = known[row['id']]
        cards.append({'id': row['id'], 'sender': senders.get(row['batch']), 'date': said.get('date', ''), **({'guess': said['guess']} if said.get('guess') and not said.get('date') else {}), 'seconds': said.get('seconds', 0),
                      'document': row['status'] == 'document', 'private': said.get('privacy', 'clear') != 'clear', 'likeHidden': bool(said.get('likeHidden')), 'unnamed': bool(row['unnamed']) and not (who['named'] or who['automatic']), 'few': bool(row['few']), 'who': who,
                      'found': said.get('found', []), 'preview': base + 'preview', 'play': f"/api/admin/upload-media/{row['id']}/play"})
    return {'total': total, 'offset': offset, 'page': PAGE, 'videos': cards, 'few': two, 'groups': groups, 'own': own, 'last': dict(last) if last else None,
            'members': video_names.choices(members)}


def names(db, ident):
    """The people that an administrator named in this video, on the page "Faces in videos"."""
    return [name for name, in db.execute('SELECT DISTINCT member FROM video_face WHERE video=? AND member IS NOT NULL ORDER BY member', (ident,))]


def picture(uploads, ident, at):
    """The JPEG of one picture that held the video. It is made now and not kept."""
    with closing(uploads.connect()) as db:
        row = db.execute(f'SELECT details FROM video_files WHERE id=? AND {ALL}', (ident,)).fetchone()
    play = uploads.videos.target(ident, 'play')
    if not row or at not in [item['at'] for item in json.loads(row['details']).get('found', [])] or not play.is_file():
        raise LookupError(GONE)
    tools = uploads.videos.tools()
    if tools['state'] == 'missing':
        raise ValueError('This picture cannot be shown now. Play the video instead.')
    work = Path(tempfile.mkdtemp(prefix='.work-', dir=play.parent))
    try:
        with showing:
            video_frames.picture(tools['ffmpeg'], play, at, work / 'frame.jpg', uploads.stop)
        return (work / 'frame.jpg').read_bytes()
    except (video_copies.Failed, video_copies.Stopped, OSError):
        raise ValueError('This picture cannot be shown now. Play the video instead.') from None
    finally:
        shutil.rmtree(work, ignore_errors=True)


def new_step():
    return 'held-' + dt.datetime.now(dt.timezone.utc).strftime('%Y%m%dT%H%M%S%f')


def receipt(step, before, **more):
    return {'batch': step, 'as': before, 'at': int(time.time()), **more}


def forget(db, ident):
    """The row of a video that was set aside, once its files go: it says only that this file stays out."""
    db.execute("UPDATE video_files SET status='removed',details='{}' WHERE id=?", (ident,))
    db.execute('UPDATE upload_hints SET taken=NULL,lat=NULL,lon=NULL WHERE file=?', (ident,))


def forget_old(uploads):
    """Delete the videos that were set aside long ago: a file can have 4 GB, and the backup holds it too. The row stays
    without place and date, so the same video stays out later. A held or allowed video is never touched."""
    old = "status='dismissed' AND json_extract(details,'$.held.at')<?"
    before = time.time() - ASIDE_DAYS * 86400
    with closing(uploads.connect()) as db, db:
        if not db.execute(f'SELECT 1 FROM video_files WHERE {old}', (before,)).fetchone():
            return
        db.execute('BEGIN IMMEDIATE')           # against Undo
        gone = [row['id'] for row in db.execute(f'SELECT id FROM video_files WHERE {old}', (before,)).fetchall()]
        for ident in gone:
            forget(db, ident)
    uploads.videos.unlink(gone)


class Refused(ValueError):
    """A held video cannot be allowed as asked. `reason` names why, for group decisions."""
    def __init__(self, reason, message):
        super().__init__(message)
        self.reason = reason


def apply(db, action, ident, row, step, *, checked=False, date='', named=(), allow_document=True):
    """Apply `allow` or `dismiss` to one waiting video row inside the caller's transaction."""
    details = json.loads(row['details'])
    details['held'] = receipt(step, row['status'])
    if action == 'allow':
        if row['status'] == 'document' and not allow_document:
            raise Refused('document', 'Review this video on its own card')
        if details.get('privacy', 'clear') != 'clear' and checked is not True:
            raise Refused('private', 'Watch this video and confirm it is safe to share')
        if db.execute('SELECT 1 FROM removed_photos WHERE sha=?', (row['sha256'],)).fetchone():
            raise Refused('removed', 'This video was deleted for good. Set it aside.')
        if not details.get('date'):
            try:
                day = dt.datetime.fromisoformat(date).replace(tzinfo=None).isoformat(timespec='seconds')
            except ValueError:
                raise Refused('date', 'Enter the day when this video was made') from None
            guess = details.get('guess', '')
            details['date'] = guess if guess[:10] == date else day      # a day that was right keeps its time
            details['dateFrom'], details['held']['dated'] = 'administrator', 1
        said = names(db, ident) if details.get('awaitPeople') else []
        if said:                        # they go into the album with the video, and out again with Undo
            details['held']['asked'], details['asked'] = details['asked'], {**details['asked'], 'members': said}
        if named:
            details['named'] = list(named)
    db.execute('UPDATE video_files SET status=?,details=? WHERE id=?', ('ready' if action == 'allow' else 'dismissed', json.dumps(details), ident))


def decide(uploads, action, ident, checked=False, date='', named=()):
    """Allow one held video or set it aside. Returns the step, for Undo. `named` are the people chosen on its card."""
    if action not in ('allow', 'dismiss') or not isinstance(ident, str) or not re.fullmatch('[a-f0-9]{32}', ident) or not isinstance(date, str):
        raise ValueError('Invalid request')
    step = new_step()
    with uploads.lock, closing(uploads.connect()) as db, db:
        db.execute('BEGIN IMMEDIATE')
        row = db.execute(f'SELECT status,sha256,details FROM video_files WHERE id=? AND {ALL}', (ident,)).fetchone()
        if not row:
            raise LookupError(GONE)
        apply(db, action, ident, row, step, checked=checked, date=date, named=named)
    uploads.videos.wake.set()
    return step


def set_aside(db, batch, step):
    """An administrator discards a whole import, inside that transaction. As for photos, a video that was ready comes back
    as a held one."""
    for row in db.execute("SELECT id,status,details FROM video_files WHERE batch=? AND status IN ('similar','document','ready')", (batch,)).fetchall():
        details = {**json.loads(row['details']), 'held': receipt(step, 'similar' if row['status'] == 'ready' else row['status'], discardedBatch=1)}
        db.execute("UPDATE video_files SET status='dismissed',details=? WHERE id=?", (json.dumps(details), row['id']))


def give_back(db, step, keep=()):
    """Take one step back, inside the transaction of `UploadStore.held_return`. Returns how many wait again, and which
    of them the caller has to take out of their events. One in `keep`, hidden by an administrator since, stays."""
    fields = ('id', 'batch', 'status', 'details')       # the caller's connection may give plain rows
    rows = [row for row in (dict(zip(fields, row)) for row in db.execute("""SELECT id,batch,status,details FROM video_files WHERE status IN ('dismissed','ready','published')
        AND json_extract(details,'$.held.batch')=?""", (step,)).fetchall()) if not (row['status'] == 'published' and 'upload-' + row['id'] in keep)]
    for row in rows:
        take_back(db, row['id'], row['batch'], json.loads(row['details']))
    return len(rows), {'upload-' + row['id'] for row in rows if row['status'] == 'published'}


def take_back(db, ident, batch, details):
    """The video waits as it did before the decision `details.held`."""
    held = details.pop('held')
    if details.get('frames') and details.get('found') and details.get('rule', 1) < video_private.RULE:
        # Undo is a decision to keep this video waiting, even after a restart.
        details['reviewUndone'] = True
    details.pop('named', None)
    if held.get('dated'):
        details.pop('date'), details.pop('dateFrom')
    if held.get('asked'):
        details['asked'] = held['asked']
    if held.get('discardedBatch'):
        db.execute("UPDATE upload_batches SET payload=json_remove(payload,'$.discarded') WHERE id=?", (batch,))
    db.execute('UPDATE video_files SET status=?,details=? WHERE id=?', (held['as'], json.dumps(details), ident))


def wait_again(db, batch):
    """An administrator hides the whole import, inside that transaction. A video that was still on its way into an event
    waits again, also when somebody had just allowed it or named the people in it: the last decision counts."""
    for ident, raw in db.execute("SELECT id,details FROM video_files WHERE batch=? AND status='ready'", (batch,)).fetchall():
        details = json.loads(raw)
        if 'held' in details:
            take_back(db, ident, batch, details)
        else:
            details['awaitPeople'] = True
            db.execute("UPDATE video_files SET status='similar',details=? WHERE id=?", (json.dumps(details), ident))


def doubt(uploads, ident):
    """The date of a video in the album when it is only the one that its file says, or nothing."""
    with closing(uploads.connect()) as db:
        row = db.execute("SELECT details FROM video_files WHERE id=? AND status='published'", (ident,)).fetchone()
    said = json.loads(row['details']) if row else {}
    return said.get('date', '') if said.get('dateUncertain') else ''


def route(handler, admin, method, path, payload, headers):
    """Everything below /api/admin/videos/. The caller has checked the sign-in and that it comes from home."""
    uploads = getattr(admin.store, 'uploads', None)
    frame = re.fullmatch('/api/admin/videos/([a-f0-9]{32})/frame', path)
    asked = parse_qs(urlsplit(handler.path).query)
    if not uploads:
        return handler.reply(404, {'error': 'Not found'}, headers)
    if method == 'GET' and path == '/api/admin/videos/held':
        offset = asked.get('offset', ['0'])[0]
        answer = listed(uploads, admin.store.site_settings()['members'], int(offset) if re.fullmatch('[0-9]{1,6}', offset) else 0, asked.get('few') == ['1'])
        if asked.get('again') != ['1']:     # the page asks again and again while the album looks for faces
            with closing(uploads.connect()) as db:
                answer['groups'].update((name, len(rows)) for name, rows in video_album.groups(admin, db).items())
        return handler.reply(200, answer, headers)
    dated = re.fullmatch('/api/admin/videos/([a-f0-9]{32})/date', path)
    if method == 'GET' and dated:
        return handler.reply(200, {'uncertain': doubt(uploads, dated[1])}, headers)
    if method == 'GET' and frame:
        at = asked.get('at', [''])[0]
        body = picture(uploads, frame[1], float(at) if re.fullmatch(r'\d{1,6}(\.\d{1,3})?', at) else -1)
        handler.send_response(200)
        for name, value in (('Content-Type', 'image/jpeg'), ('Content-Length', str(len(body))), ('Cache-Control', 'private, no-store'),
                            ('X-Content-Type-Options', 'nosniff'), *headers):
            handler.send_header(name, value)
        handler.end_headers()
        return handler._write_body(body)
    if method == 'GET' and path == '/api/admin/videos/group':
        offset = asked.get('offset', ['0'])[0]
        return handler.reply(200, video_groups.listed(uploads, asked.get('name', [''])[0], int(offset) if re.fullmatch('[0-9]{1,6}', offset) else 0), headers)
    if method == 'GET' and path == '/api/admin/videos/names':
        offset, video, group = (asked.get(name, [other])[0] for name, other in (('offset', '0'), ('video', ''), ('group', 'album')))
        if video and not re.fullmatch('[a-f0-9]{32}', video) or group not in ('album', 'hand'):
            raise ValueError('Invalid request')
        return handler.reply(200, video_album.listed(admin, group, int(offset) if re.fullmatch('[0-9]{1,6}', offset) else 0, video), headers)
    if method == 'POST' and path == '/api/admin/videos/names':
        ident = payload.get('video')
        video_album.correct(admin, ident, payload.get('members'))
        admin.log('video-names', 'upload-' + ident, '', 'video')
        return handler.reply(200, {'ok': True}, headers)
    if method == 'POST' and path == '/api/admin/videos/group':
        action = payload.get('action', 'dismiss')
        step, taken, reasons = video_groups.decide(uploads, payload.get('name'), payload.get('videos'), action)
        if taken:
            admin.log('video-allow' if action == 'allow' else 'held-dismiss', str(taken), '', 'video')
        return handler.reply(200, {'ok': True, 'batch': step, 'videos': taken, 'skipped': sum(reasons.values()), 'reasons': reasons}, headers)
    if method == 'POST' and path == '/api/admin/videos/keep-out':
        covered = video_own.answer(uploads, payload.get('imports'), payload.get('answer'))
        admin.log('video-keep-out', str(covered), '', payload['answer'])
        return handler.reply(200, {'ok': True}, headers)
    if method == 'POST' and path == '/api/admin/videos/decide':
        ident = payload.get('video')
        named = video_names.wanted(payload.get('members', []), admin.store.site_settings()['members'])
        step = decide(uploads, payload.get('action'), ident, payload.get('privacyChecked'), payload.get('date', ''), named)
        admin.log('video-' + payload['action'], 'upload-' + ident, '', 'video')
        return handler.reply(200, {'ok': True, 'batch': step}, headers)
    return handler.reply(404, {'error': 'Not found'}, headers)
