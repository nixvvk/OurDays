"""Videos on their way to the album: one file of up to 4 GB in pieces, over a lost connection, a restart or some days.

An app starts a transfer or finds it again, sends pieces in order, and the album says how many bytes are safe. The
bytes wait in `uploads/raw/<id>.video.part`. The table `video_files` says what is known about them. Routes and answers
are in album/IMPORT.md.
"""
from contextlib import closing, suppress
from datetime import datetime, timezone
import errno
import hashlib
import json
import math
import os
from pathlib import Path
import re
import shutil
import sqlite3
import threading
import time
import uuid

try:
    from . import error_log, ffmpeg_tools, processing, ranges, video_backup, video_copies, video_frames, video_places, video_private, video_review, video_twins
except ImportError:
    import error_log
    import ffmpeg_tools
    import processing
    import ranges
    import video_backup
    import video_copies
    import video_frames
    import video_places
    import video_private
    import video_review
    import video_twins

MAX_BYTES = 4 * 1024 ** 3               # one video; `video.maxBytes` in the settings table replaces it
MAX_BATCH = 20
CHUNK = 8 * 1024 ** 2                   # the largest piece of one call
BLOCK = 256 * 1024                      # what is held in memory at a time
RESERVE = 2 * 1024 ** 3                 # stays free when a transfer starts
RESERVE_LATE = 512 * 1024 ** 2          # stays free while pieces arrive, as for photos
COPY_RATE = 1_000_000                   # bytes for each second of the copy for watching: about 60 MB a minute
KEEP_DAYS = 7                           # a transfer without new bytes
KEEP_UNFINISHED = 30                    # days for videos that arrived, when the app never finishes their batch
TRIES = 5                               # to read a file for its check, before the app has to send it again
MAKE_TRIES = 3                          # to make the poster and the copy
AT_ONCE = 60                            # seconds; a program that fails twice within them will fail a third time too
SMALL = 240                             # points of the shorter side; the checks see too little in a smaller picture
LONGEST = 48 * 3600                     # seconds an app may say
FORMATS = ('mov', 'mp4', 'm4v')
# A video in one of these states is on the album for good, or was removed for good. Its copy costs no upload.
SETTLED = ('ready', 'published', 'similar', 'document', 'dismissed', 'removed', 'deleted')
KEPT = ('ready', 'published', 'similar', 'document', 'dismissed')      # of these, the ones that have files
# Not settled yet: the bytes wait in `uploads/raw`, and a batch cannot be placed.
WAITING = ('receiving', 'received', 'queued', 'processing')
WAITING_SQL = "('" + "','".join(WAITING) + "')"
# Two reasons to delete a video that no batch has placed: an administrator discarded the import, or the app gave it up.
DISCARDED = "status='receiving' AND batch IN (SELECT id FROM upload_batches WHERE json_extract(payload,'$.discarded'))"
ABANDONED = """status IN ('received','queued','ready') AND batch IN (SELECT id FROM upload_batches b WHERE published=0
    AND NOT EXISTS(SELECT 1 FROM import_dispatch WHERE batch=b.id) AND (SELECT max(touched) FROM video_files WHERE batch=b.id)<?)
    AND json_extract(details,'$.held') IS NULL"""
# What the sender of a video reads. After the first two it can send the same file again.
REASONS = {'checksum': 'The video that arrived is not the one that was sent. Send it again.',
           'storage': 'The album could not read or save the video. Send it again.',
           'format': 'The album cannot play this kind of video.',
           'length': 'The length of this video cannot be read.',
           'unreadable': 'This video is damaged or cannot be read.',
           'failed': 'The album could not prepare this video on this computer.'}
AGAIN = ('checksum', 'storage')
FIELDS = {'client', 'name', 'size', 'sha256', 'id', 'rev', 'taken', 'location', 'seconds', 'fileTime'}


class Refusal(ValueError):
    """An answer an app can act on: `code` says what to do, the sentence is for the person."""

    def __init__(self, message, code, status=400, **more):
        super().__init__(message)
        self.status, self.answer = status, {'code': code, **more}


def create_table(db):
    """Database version 18. A photo stays in `upload_files`; a video has an offset and more states."""
    db.execute("""CREATE TABLE IF NOT EXISTS video_files(
        id TEXT PRIMARY KEY, batch TEXT NOT NULL, client TEXT NOT NULL, name TEXT NOT NULL,
        sha256 TEXT NOT NULL, size INTEGER NOT NULL, offset INTEGER NOT NULL DEFAULT 0,
        status TEXT NOT NULL, details TEXT NOT NULL DEFAULT '{}',
        created TEXT NOT NULL, touched REAL NOT NULL, UNIQUE(batch,client))""")
    try:
        from . import video_people
    except ImportError:
        import video_people
    video_people.create(db)
    db.execute('CREATE INDEX IF NOT EXISTS video_files_sha ON video_files(sha256)')
    db.execute('CREATE INDEX IF NOT EXISTS video_files_status ON video_files(status)')


def forget_unfinished(copy):
    """The files of unfinished transfers never travel with a backup, so its database must not promise their bytes."""
    if copy.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='video_files'").fetchone():
        waiting = f'status IN {WAITING_SQL}'
        copy.execute(f'DELETE FROM upload_hints WHERE file IN (SELECT id FROM video_files WHERE {waiting})')
        copy.execute(f'DELETE FROM video_files WHERE {waiting}')


def backup_files(copy):
    """What a backup needs of the videos: ({folder: file names}, ids deleted for good, {'count', 'bytes'} of the videos).
    `copy` is a database without unfinished videos, see above, or the bytes are only counted."""
    names, deleted, count, size = {'uploads/images': set(), 'uploads/originals': set(), 'uploads/video': set()}, set(), 0, 0
    if copy.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='video_files'").fetchone():
        for ident, status, original, details in copy.execute('SELECT id,status,size,details FROM video_files').fetchall():
            if status == 'deleted':
                deleted.add(ident)
            elif status in KEPT:
                details = json.loads(details)
                names['uploads/images'].update(f'{ident}-{label}.jpg' for label in ('full', 'preview', 'thumb'))
                names['uploads/originals'].add(f"{ident}.{details.get('kind') or 'mp4'}")
                names['uploads/video'].add(ident + '.mp4')
                count, size = count + 1, size + original + (details.get('playBytes') or 0)
    return names, deleted, {'count': count, 'bytes': size}


def removed_ids(copy):
    """Videos that the album deleted by itself, long after somebody set them aside. A backup removes them without a question."""
    if copy.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='video_files'").fetchone():
        return {row[0] for row in copy.execute("SELECT id FROM video_files WHERE status='removed'")}
    return set()


def disk_is_full(error):
    return (isinstance(error, OSError) and error.errno in (errno.ENOSPC, getattr(errno, 'EDQUOT', errno.ENOSPC))
            or isinstance(error, sqlite3.Error) and getattr(error, 'sqlite_errorcode', 0) & 255 == sqlite3.SQLITE_FULL)


class Body:
    """The bytes of one request. A refusal reads the rest first: an app that is still sending would lose the answer."""

    def __init__(self, reader, length):
        self.reader, self.left = reader, length

    def read(self):
        try:
            block = self.reader.read(min(BLOCK, self.left))
        except OSError:                     # a phone that left the Wi-Fi is no fault of the album
            block = b''
        if not block:
            self.left = 0
            raise ValueError('Upload interrupted. Please send the file again.')
        self.left -= len(block)
        return block

    def drain(self):
        with suppress(ValueError):
            while self.left:
                self.read()


class Videos:
    tools = staticmethod(ffmpeg_tools.status)

    def __init__(self, uploads):
        self.uploads = uploads              # the UploadStore: its database and folder
        self.guard = threading.Lock()
        self.face_idle = None
        self.own_seen = None                # what the last look for videos that the album may add started from
        self.match_after = [0, 0]           # when the faces may be compared again: usually, and while videos wait to be read
        self.turns = {}                     # video id -> [lock, the request that may write now]
        self.wake = threading.Event()       # a file has arrived in full
        self.looked_again = False           # at the videos that an older rule held
        self.gave_up = {}                   # video id -> how its program failed at once
        self.postponed = {}                 # video id -> [failed tries, when to try again]
        self.thread = None
        self.unlink = uploads.unlink_deleted_files      # the album waits here while a backup copies these files

    # --- what the album tells ---------------------------------------------------------------------------------------

    def info(self):
        """For GET /api/import/info: what an app may send, or why the album takes no videos now."""
        reason = self.lacks()
        if reason:
            return {'videoUnavailable': reason}
        with closing(self.uploads.connect()) as db:
            free = shutil.disk_usage(self.uploads.root).free - RESERVE - self.promised(db)
            return {'video': {'version': 1, 'maxBytes': self.limit(db), 'maxBatch': MAX_BATCH, 'chunkBytes': CHUNK,
                              'freeBytes': max(0, free), 'formats': [*FORMATS, *self.tools().get('old', ())], 'fileTime': True, 'keepOut': True}}

    def screened(self):
        """Whether this album has the local privacy check. An album from before it takes photos without one, never videos."""
        return bool(self.uploads.screening)

    def lacks(self):
        if not self.screened():
            return 'This album needs its privacy check to take videos. See the setup page.'
        if self.tools()['state'] == 'missing':
            return 'This album needs FFmpeg to take videos. See the setup page.'
        return ''

    def point(self):
        """For "Is everything ready?": the state and its facts, from the same answer that the apps get."""
        try:
            told = self.info()
        except OSError:                     # the disk of the uploads does not answer: the other lines still count
            return 'unknown', {}
        if 'videoUnavailable' in told:
            return 'off', {'reason': told['videoUnavailable']}
        if not told['video']['freeBytes']:
            return 'needs', {}
        return 'done', {'paleHdr': True} if self.tools()['state'] == 'no-hdr' else {}

    @staticmethod
    def limit(db):
        try:
            row = db.execute("SELECT value FROM settings WHERE key='video.maxBytes'").fetchone()
        except sqlite3.OperationalError:    # an upload store on its own has no settings
            row = None
        return json.loads(row[0]) if row else MAX_BYTES

    @staticmethod
    def copy_size(size, seconds):
        """Room for the copy for watching. Without a length, as much as the original."""
        return int(seconds * COPY_RATE) if seconds else size

    @staticmethod
    def unfinished(db):
        """Videos that are still arriving, or that the album still prepares and checks."""
        return db.execute(f'SELECT count(*) FROM video_files WHERE status IN {WAITING_SQL}').fetchone()[0]

    def promised(self, db):
        """Bytes that open transfers and unfinished copies still need."""
        return sum(row['size'] - row['offset'] + self.copy_size(row['size'], json.loads(row['details']).get('seconds'))
                   for row in db.execute(f"SELECT size,offset,details FROM video_files WHERE status IN {WAITING_SQL} AND json_extract(details,'$.made') IS NULL"))

    def check_on(self):
        if self.lacks():
            raise Refusal('This album does not take videos now', 'off')

    # --- batches of one kind ----------------------------------------------------------------------------------------

    def batch_kind(self, payload):
        """The kind of a new batch. Without the field it is a photo batch, as before."""
        kind = payload.get('media', 'photo')
        if kind not in ('photo', 'video'):
            raise ValueError('Invalid batch')
        if kind == 'video':
            self.check_on()
        return kind

    @staticmethod
    def kept_out(payload):
        try:
            from . import uploads, video_own
        except ImportError:
            import uploads
            import video_own
        return video_own.kept_out(payload, set(uploads.MEMBERS))

    @staticmethod
    def photo_only(spec):
        """A photo cannot go into a video batch. `spec` is the payload of the batch."""
        if spec.get('import', {}).get('media') == 'video':
            raise Refusal('This batch takes videos only', 'kind')

    # --- transfers --------------------------------------------------------------------------------------------------

    def path(self, ident):
        return self.uploads.root / 'raw' / f'{ident}.video.part'

    def start(self, batch, payload):
        """Start a transfer or find it again. Returns (HTTP status, answer)."""
        self.check_on()
        row, hints = self.checked(payload)
        self.expire()
        ident, made = uuid.uuid4().hex, None
        try:
            with closing(self.uploads.connect()) as db, db:
                db.execute('BEGIN IMMEDIATE')      # against finish and the queue, and a second app with the same client id
                self.open_batch(db, batch)
                prior = db.execute('SELECT * FROM video_files WHERE batch=? AND client=?', (batch, row['client'])).fetchone()
                if prior:
                    if (prior['size'], prior['sha256']) != (row['size'], row['sha256']):
                        raise Refusal('This video has changed since the transfer began. Send it as a new one.', 'changed')
                    if json.loads(prior['details']).get('code') not in AGAIN:
                        return 200, self.answer(prior['id'], prior['status'], prior['offset'])
                    # The file arrived wrong or was lost. It begins again, with an id of its own.
                    db.execute('DELETE FROM upload_hints WHERE file=?', (prior['id'],))
                    db.execute('DELETE FROM video_files WHERE id=?', (prior['id'],))
                if db.execute('SELECT count(*) FROM video_files WHERE batch=?', (batch,)).fetchone()[0] >= MAX_BATCH:
                    raise ValueError('A batch can contain up to 20 videos')
                if row['size'] > self.limit(db):
                    raise Refusal('This video is larger than the album allows', 'size')
                status, details = self.known_copy(db, row)
                if not status:
                    status = 'receiving'
                    needed = row['size'] + self.copy_size(row['size'], row['details'].get('seconds')) + self.promised(db)
                    if shutil.disk_usage(self.uploads.root).free < needed + RESERVE:
                        raise Refusal('The album does not have enough free space for this video', 'space')
                    made = self.path(ident)
                    made.open('xb').close()
                offset = 0 if status == 'receiving' else row['size']
                db.execute('INSERT INTO video_files(id,batch,client,name,sha256,size,offset,status,details,created,touched) VALUES(?,?,?,?,?,?,?,?,?,?,?)',
                           (ident, batch, row['client'], row['name'], row['sha256'], row['size'], offset, status,
                            json.dumps({**row['details'], **details}), datetime.now(timezone.utc).isoformat(), time.time()))
                if hints:
                    db.execute('INSERT OR REPLACE INTO upload_hints(file,asset,rev,taken,lat,lon) VALUES(?,?,?,?,?,?)',
                               (ident, *(hints.get(key) for key in ('asset', 'rev', 'taken', 'lat', 'lon'))))
        except BaseException as error:
            if made:
                made.unlink(missing_ok=True)
            if disk_is_full(error):
                raise Refusal('The album does not have enough free space for this video', 'space') from None
            raise
        return 201, self.answer(ident, status, offset)

    @staticmethod
    def answer(ident, status, offset):
        """Every state after the last byte is `received`. So the answer never tells what a private review decided."""
        return {'video': ident, 'state': 'receiving' if status == 'receiving' else 'received', 'offset': offset}

    @staticmethod
    def checked(payload):
        """The fields of a new transfer as (row, hints for `upload_hints`)."""
        try:
            from .uploads import clean_hints
        except ImportError:
            from uploads import clean_hints
        if not isinstance(payload, dict) or set(payload) - FIELDS:
            raise ValueError('Unknown fields')
        client, name, size, sha = (payload.get(key) for key in ('client', 'name', 'size', 'sha256'))
        said = [payload.get(key) for key in ('id', 'rev', 'taken', 'location')]
        seconds, changed = payload.get('seconds'), payload.get('fileTime')
        if (not isinstance(client, str) or not re.fullmatch('[a-zA-Z0-9_-]{1,100}', client)
                or not isinstance(name, str) or not name.strip() or type(size) is not int or size < 1
                or not isinstance(sha, str) or not re.fullmatch('[a-f0-9]{64}', sha)
                or any(value is not None and not isinstance(value, str) for value in said)
                or seconds is not None and (type(seconds) not in (int, float) or not math.isfinite(seconds) or not 0 <= seconds <= LONGEST)
                or changed is not None and not (isinstance(changed, str) and getattr(video_copies.moment(changed), 'tzinfo', None))):
            raise ValueError('Check the details of the video')
        hints = clean_hints(*said)
        # The hint keeps the clock time only. The offset is needed to compare two recordings as moments in time.
        details = {key: payload[key] for key in ('seconds', 'taken', 'fileTime') if payload.get(key)}
        return {'client': client, 'name': Path(name).name[:200], 'size': size, 'sha256': sha, 'details': details}, hints

    @staticmethod
    def open_batch(db, batch):
        row = db.execute('SELECT published,payload FROM upload_batches WHERE id=?', (batch,)).fetchone()
        spec = json.loads(row['payload']) if row else {}
        if 'import' not in spec or spec.get('discarded'):
            raise LookupError('Batch not found')
        if spec['import'].get('media') != 'video':
            raise Refusal('This batch takes photos only', 'kind')
        if row['published'] or db.execute('SELECT 1 FROM import_dispatch WHERE batch=?', (batch,)).fetchone():
            raise ValueError('This batch has already been published. Create a new one.')

    def lost_copy(self, db, row):
        """The id of the same video when a restore did not bring its files back. Otherwise ''."""
        found = db.execute(f"SELECT id FROM video_files WHERE sha256=? AND size=? AND status IN ({','.join('?' * len(KEPT))})",
                           (row['sha256'], row['size'], *KEPT)).fetchone()
        return found['id'] if found and found['id'] in video_backup.lost(self, db) else ''

    def known_copy(self, db, row):
        """(status, details) when the same bytes are on the album, or were removed for good. Otherwise ('', {}), also
        for a video that lost its files in a restore: its bytes are welcome."""
        if self.lost_copy(db, row):
            return '', {}
        found = db.execute(f"SELECT id,status FROM video_files WHERE sha256=? AND size=? AND status IN ({','.join('?' * len(SETTLED))}) ORDER BY rowid LIMIT 1",
                           (row['sha256'], row['size'], *SETTLED)).fetchone()
        if found and found['status'] not in ('removed', 'deleted'):
            return 'duplicate', {'duplicateOf': found['id']}
        if found or db.execute('SELECT 1 FROM removed_photos WHERE sha=?', (row['sha256'],)).fetchone():
            return 'removed', {}
        return '', {}

    def find(self, db, batch, ident):
        row = db.execute(f'SELECT * FROM video_files WHERE id=? AND batch=? AND NOT ({DISCARDED})', (ident, batch)).fetchone()
        if not row:
            raise Refusal('This transfer has expired. Start it again.', 'gone', 404)
        return row

    # --- pieces -----------------------------------------------------------------------------------------------------

    def receive(self, batch, ident, content_range, reader, length):
        """One piece. The answer is given when its bytes are on the disk and the database says so."""
        span = re.fullmatch(r'bytes (\d{1,15})-(\d{1,15})/(\d{1,15})', content_range or '')
        first, last, total = (int(value) for value in span.groups()) if span else (0, -1, 0)
        if not 0 < length <= CHUNK or last - first + 1 != length or last >= total:
            raise ValueError('Check the size and the Content-Range of this piece')
        body = Body(reader, length)
        try:
            return self.write_piece(batch, ident, first, length, total, body)
        except Refusal:
            body.drain()
            raise
        except (OSError, sqlite3.Error) as error:
            if not disk_is_full(error):
                raise
            body.drain()
            raise Refusal('The album does not have enough free space for this video', 'space') from None

    def write_piece(self, batch, ident, first, length, total, body):
        self.check_on()
        with closing(self.uploads.connect()) as db:
            row = self.find(db, batch, ident)
            if total != row['size']:
                raise Refusal('This video has changed since the transfer began. Send it as a new one.', 'changed')
            if row['status'] != 'receiving':
                body.drain()                # the answer to the last piece was lost
                return self.piece_answer(row['status'], row['offset'])
            self.check_offset(first, row)
        if shutil.disk_usage(self.uploads.root).free < length + RESERVE_LATE:
            raise Refusal('The album does not have enough free space for this video', 'space')
        # A request that waits for a phone that has gone must not hold up the same phone when it is back. The newer
        # request takes over, and the older one can no longer write.
        lock, turn = self.take_turn(ident)
        try:
            with lock, closing(self.uploads.connect()) as db:
                self.check_offset(first, self.find(db, batch, ident))       # the older request may just have finished
            with self.path(ident).open('r+b') as file:
                file.seek(first)
                while body.left:
                    block = body.read()
                    with lock:
                        self.check_turn(ident, turn)
                        file.write(block)
                        file.flush()
                with lock:
                    self.check_turn(ident, turn)
                    os.fsync(file.fileno())
                    offset = first + length
                    status = 'received' if offset == total else 'receiving'
                    with closing(self.uploads.connect()) as db, db:
                        if db.execute("UPDATE video_files SET offset=?,status=?,touched=? WHERE id=? AND status='receiving'",
                                      (offset, status, time.time(), ident)).rowcount != 1:
                            raise Refusal('This transfer has expired. Start it again.', 'gone', 404)
            if status == 'received':
                self.wake.set()
            return self.piece_answer(status, offset)
        except FileNotFoundError:           # the row without its file, for example after files were cleaned up by hand
            self.drop([ident])
            raise Refusal('This transfer has expired. Start it again.', 'gone', 404) from None
        finally:
            with self.guard:
                if self.turns.get(ident, (None, None))[1] is turn:
                    del self.turns[ident]

    @staticmethod
    def piece_answer(status, offset):
        return {'state': 'receiving' if status == 'receiving' else 'received', 'offset': offset}

    @staticmethod
    def check_offset(first, row):
        if first != row['offset'] or row['status'] != 'receiving':
            raise Refusal('Continue the video from the place the album names', 'offset', 409, offset=row['offset'])

    def take_turn(self, ident):
        with self.guard:
            entry = self.turns.setdefault(ident, [threading.Lock(), None])
            entry[1] = turn = object()
            return entry[0], turn

    def check_turn(self, ident, turn):
        with self.guard:
            if self.turns.get(ident, (None, None))[1] is not turn:
                raise ValueError('Upload interrupted. Please send the file again.')

    # --- the end of a transfer --------------------------------------------------------------------------------------

    def cancel(self, batch, ident):
        """The person took the video out of the import. Its bytes go at once."""
        with closing(self.uploads.connect()) as db:
            if self.find(db, batch, ident)['status'] != 'receiving':
                raise ValueError('This video has already arrived. It can no longer be cancelled.')
        self.drop([ident])
        return {'ok': True}

    def drop(self, idents, where="status='receiving'", *values):
        """Forget videos and their bytes. `where` is asked again for each one: it may have moved on meanwhile."""
        for ident in idents:
            lock, turn = self.take_turn(ident)
            try:
                with lock:
                    with closing(self.uploads.connect()) as db, db:
                        db.execute('BEGIN IMMEDIATE')
                        gone = db.execute(f'DELETE FROM video_files WHERE id=? AND {where}', (ident, *values)).rowcount
                        if gone:
                            db.execute('DELETE FROM upload_hints WHERE file=?', (ident,))
                    if gone:
                        self.remove_files(ident)
            finally:
                with self.guard:
                    if self.turns.get(ident, (None, None))[1] is turn:
                        del self.turns[ident]

    def remove_files(self, ident):
        self.uploads.unlink_deleted_files([ident])
        with suppress(OSError):             # Windows keeps a file that a stopped request still has open; see recover()
            self.path(ident).unlink(missing_ok=True)

    def expire(self):
        """Delete transfers without a new byte for seven days, and videos whose app never came back to finish. The
        family's library still has them, and `known` does not name them, so a later import sends them again."""
        self.sweep("status='receiving' AND touched<?", time.time() - KEEP_DAYS * 86400)
        self.sweep(ABANDONED, time.time() - KEEP_UNFINISHED * 86400)
        video_review.forget_old(self.uploads)

    def sweep(self, where=DISCARDED, *values):
        with closing(self.uploads.connect()) as db:
            found = [row['id'] for row in db.execute(f'SELECT id FROM video_files WHERE {where}', values)]
        self.drop(found, where, *values)

    def recover(self):
        """At the start of the album, when nothing arrives yet: rows and files must agree. A piece that was cut off is
        simply written again from the offset in its row."""
        raw = self.uploads.root / 'raw'
        with suppress(OSError):
            if self.uploads.root.is_symlink() or raw.is_symlink() or raw.resolve().parent != self.uploads.root.resolve():
                return
            self.expire()
            self.sweep()
            with closing(self.uploads.connect()) as db:         # the copy for watching is the last file to go
                self.unlink([row['id'] for row in db.execute("SELECT id FROM video_files WHERE status='removed'")
                             if self.target(row['id'], 'play').is_file()])
            sizes = {path.name[:32]: path.stat().st_size for path in raw.glob('*.video.part')
                     if re.fullmatch(r'[0-9a-f]{32}\.video\.part', path.name) and path.is_file() and not path.is_symlink()}
            for work in (self.uploads.root / 'video').glob('.work-*'):
                shutil.rmtree(work, ignore_errors=True)
            with closing(self.uploads.connect()) as db, db:
                with suppress(sqlite3.OperationalError):        # an upload store on its own has no settings
                    video_backup.update_list(self, db)
                rows = {row['id']: row for row in db.execute(f"SELECT id,offset,status,json_extract(details,'$.made') made FROM video_files WHERE status IN {WAITING_SQL}")}
            for ident in sizes:
                if ident in rows and rows[ident]['made']:
                    try:
                        self.keep_original(ident)
                    except (OSError, video_copies.Unusable) as error:       # one bad file never stops the album
                        error_log.report(error)
                        if not isinstance(error, OSError):                  # its first bytes have changed on the disk
                            self.settle(ident, rows[ident]['status'], 'storage')
            short = [ident for ident, row in rows.items() if sizes.get(ident, -1) < row['offset'] and not (row['made'] and self.original(ident))]
            self.drop([ident for ident in short if rows[ident]['status'] == 'receiving'])
            for ident in short:
                if rows[ident]['status'] != 'receiving':
                    self.settle(ident, rows[ident]['status'], 'storage')
            for ident in set(sizes) - set(rows):        # no row, or a row that needs its bytes no more
                with suppress(OSError):
                    self.path(ident).unlink()

    # --- the check of the whole file --------------------------------------------------------------------------------

    def open(self):
        """At the start of the album. One thread, one video at a time: photos never wait for a video."""
        self.recover()
        self.thread = threading.Thread(target=self.worker, daemon=True)
        self.thread.start()

    def close(self):
        self.wake.set()                     # `uploads.stop` is set already
        if self.thread:
            self.thread.join(timeout=70)

    def worker(self):
        tidy = time.monotonic() + 3600
        try:
            self.lacks()                    # the first check of FFmpeg can take a while: before an app asks for it
        except Exception as error:
            error_log.report(error)
        while not self.uploads.stop.is_set():
            try:
                if time.monotonic() >= tidy:
                    tidy = time.monotonic() + 3600
                    self.expire()
                if self.check_next() or video_places.place_next(self.uploads) or self.look_next() or self.make_next():
                    continue
            except Exception as error:
                error_log.report(error)
            self.wake.wait(60)
            self.wake.clear()

    def check_next(self):
        """Compare one video that arrived with the `sha256` its app named. Returns whether there was one to check."""
        with closing(self.uploads.connect()) as db:
            rows = db.execute("SELECT id,sha256 FROM video_files WHERE status='received' ORDER BY rowid").fetchall()
        row = next((row for row in rows if self.postponed.get(row['id'], (0, 0))[1] <= time.monotonic()), None)
        if not row:
            return False
        try:
            found = self.digest(row['id'])
            if found:                       # not when the album stops: the check begins again at the next start
                self.settle(row['id'], 'received', '' if found == row['sha256'] else 'checksum')
            self.postponed.pop(row['id'], None)
        except Exception as error:
            tries = self.postponed.get(row['id'], (0, 0))[0] + 1
            self.postponed[row['id']] = [tries, time.monotonic() + min(3600, 30 * 2 ** tries)]
            if isinstance(error, FileNotFoundError) or isinstance(error, OSError) and tries >= TRIES:
                self.settle(row['id'], 'received', 'storage')
                del self.postponed[row['id']]
            error_log.report(error)
        return True

    def digest(self, ident):
        """The SHA-256 of a stored file, or '' when the album stops. It rests as long as it reads, so a weak computer
        can go on showing photos."""
        total = hashlib.sha256()
        with self.path(ident).open('rb') as file:
            while True:
                began = time.monotonic()
                block = file.read(4 * BLOCK)
                if not block:
                    return total.hexdigest()
                total.update(block)
                if self.uploads.stop.wait(min(.1, time.monotonic() - began)):
                    return ''

    def settle(self, ident, before, code):
        """Write down what the check found. Without a `code` the file is right and waits for the next step, unless the
        same video was added or removed while this one was on its way."""
        with closing(self.uploads.connect()) as db, db:
            db.execute('BEGIN IMMEDIATE')
            row = db.execute('SELECT * FROM video_files WHERE id=? AND status=?', (ident, before)).fetchone()
            if not row:
                return
            status, more = ('error', {'code': code}) if code else self.known_copy(db, row)
            status = status or 'queued'
            db.execute('UPDATE video_files SET status=?,details=? WHERE id=?',
                       (status, json.dumps({**json.loads(row['details']), **more}), ident))
        if status != 'queued':
            self.remove_files(ident)

    # --- poster and copy for watching -------------------------------------------------------------------------------

    def original(self, ident):
        """The file as it arrived: beside the originals of the photos once the copy is made, before that in `raw`."""
        return next(iter(sorted((self.uploads.root / 'originals').glob(ident + '.*'))), None)

    def keep_original(self, ident):
        os.replace(self.path(ident), self.uploads.root / 'originals' / f'{ident}.{video_copies.container(self.path(ident))}')

    def photos_wait(self):
        with closing(self.uploads.connect()) as db:
            return bool(db.execute("SELECT 1 FROM upload_files WHERE status IN ('queued','processing')").fetchone())

    def next_to_make(self):
        """New photos go first. A second copy of the same bytes waits: when the first one is settled, it needs no work."""
        if self.photos_wait():
            return None
        with closing(self.uploads.connect()) as db:
            rows = db.execute("""SELECT * FROM video_files v WHERE status IN ('queued','processing') AND json_extract(details,'$.made') IS NULL
                AND NOT EXISTS(SELECT 1 FROM video_files e WHERE e.sha256=v.sha256 AND e.size=v.size AND e.rowid<v.rowid
                AND e.status IN ('queued','processing')) ORDER BY rowid""").fetchall()
        return next((row for row in rows if self.postponed.get(row['id'], (0, 0))[1] <= time.monotonic()), None)

    def make_next(self):
        """Make what the album needs of one video. It stays `queued` and hidden until `look_next` has checked its
        pictures. Returns whether there was one to make."""
        row = self.next_to_make()
        if not row:
            return False
        ident, tries = row['id'], self.postponed.get(row['id'], (0, 0))[0]
        tools = self.tools()
        details = json.loads(row['details'])
        needed = self.copy_size(row['size'], details.get('seconds')) + RESERVE_LATE
        if tools['state'] == 'missing' or shutil.disk_usage(self.uploads.root).free < needed:
            self.postponed[ident] = [tries, time.monotonic() + 600]     # not the fault of this video
            return True
        with closing(self.uploads.connect()) as db, db:
            db.execute('BEGIN IMMEDIATE')
            known, _ = self.known_copy(db, row)
            lost = self.lost_copy(db, row)
            hint = db.execute('SELECT lat,lon FROM upload_hints WHERE file=?', (ident,)).fetchone()
            if not known:
                db.execute("UPDATE video_files SET status='processing' WHERE id=?", (ident,))
        if known:
            self.settle(ident, row['status'], '')
            return True
        work, began = self.uploads.root / 'video' / f'.work-{ident}', time.monotonic()
        try:
            shutil.rmtree(work, ignore_errors=True)
            work.mkdir(parents=True)
            # A copy can take hours. New photos must not wait for it, unless both do not fit into memory.
            held_slot = False
            if processing.low_memory(processing.ONE_HELPER_BYTES):
                while not self.uploads.model_slot.acquire(timeout=1):
                    if self.uploads.stop.is_set():
                        raise video_copies.Stopped
                held_slot = True
            try:
                processing.release_screening(self.uploads)
                made = video_copies.make(tools, self.path(ident), lambda label: work / f'done-{label}' if lost else self.target(ident, label),
                                         work, {**details, 'old': Path(row['name']).suffix.lower() in ('.3gp', '.3g2')}, dict(hint) if hint else None, self.uploads.stop)
            finally:
                if held_slot:
                    self.uploads.model_slot.release()
            if lost:
                video_backup.bring_back(self, row, made, work)
                self.postponed.pop(ident, None)
                return True
            with closing(self.uploads.connect()) as db, db:
                db.execute("UPDATE video_files SET status='queued',details=? WHERE id=?", (json.dumps({**{key: said for key, said in details.items() if key != 'fileTime'}, **made, 'made': 1}), ident))
            self.uploads.processing_rates.record('video-copy', made['seconds'], time.monotonic() - began)
            self.keep_original(ident)       # recover() repeats this when the album stops right here
            self.postponed.pop(ident, None)
            self.gave_up.pop(ident, None)
        except video_copies.Stopped:
            pass                            # recover() puts it back
        except video_copies.Unusable as error:
            self.settle(ident, 'processing', error.code)
            self.postponed.pop(ident, None)
        except Exception as error:
            self.failed(ident, error, time.monotonic() - began)
        finally:
            shutil.rmtree(work, ignore_errors=True)
        return True

    def failed(self, ident, error, took=AT_ONCE):
        """Back into the queue, with a limit. A full disk or a busy database says nothing about the video, so then it waits
        without one. A program that fails at once, twice in the same way, gets no third try."""
        error_log.report(error)
        blameless = disk_is_full(error) or isinstance(error, sqlite3.Error)
        tries = self.postponed.get(ident, (0, 0))[0] + (not blameless)
        how = str(error) if isinstance(error, video_copies.Failed) and str(error) in ('exit', 'crash') and took < AT_ONCE else None
        if how and self.gave_up.get(ident) == how:
            tries = MAKE_TRIES
        self.gave_up[ident] = how
        self.postponed[ident] = [tries, time.monotonic() + (600 if blameless else 30 * 2 ** tries)]
        if tries >= MAKE_TRIES:
            self.settle(ident, 'processing', 'storage' if isinstance(error, OSError) else 'failed')
            del self.postponed[ident], self.gave_up[ident]
            return
        with closing(self.uploads.connect()) as db, db:
            db.execute("UPDATE video_files SET status='queued' WHERE id=? AND status='processing'", (ident,))

    # --- the check of its pictures -----------------------------------------------------------------------------------

    def look_next(self):
        """Check the pictures of one video for private things and documents. After each picture the place is written down,
        so a stop costs one picture. New photos go first. Returns whether there was one to check."""
        if not self.uploads.index_ready or self.photos_wait():
            return False
        with closing(self.uploads.connect()) as db:
            rows = db.execute("""SELECT * FROM video_files WHERE status IN ('queued','processing')
                AND json_extract(details,'$.made')=1 ORDER BY rowid""").fetchall()
        row = next((row for row in rows if self.postponed.get(row['id'], (0, 0))[1] <= time.monotonic()), None)
        if not row:
            again = None if rows or self.looked_again else video_private.look_again(self.uploads)
            self.looked_again |= again is not None
            return bool(again)
        ident = row['id']
        if self.tools()['state'] == 'missing':
            self.postponed[ident] = [self.postponed.get(ident, (0, 0))[0], time.monotonic() + 600]
            return True
        with closing(self.uploads.connect()) as db, db:
            db.execute("UPDATE video_files SET status='processing' WHERE id=? AND status='queued'", (ident,))
        work = self.uploads.root / 'video' / f'.work-{ident}'
        try:
            shutil.rmtree(work, ignore_errors=True)
            work.mkdir()
            details = json.loads(row['details'])
            if self.look(ident, details, work / 'frame.jpg'):
                self.decide(ident, details['look']['found'], self.prints(ident, details, work / 'frame.jpg'))
                self.postponed.pop(ident, None)
                return True
        except video_copies.Stopped:
            pass
        except Exception as error:          # says nothing about the video, so it waits as long as it takes
            error_log.report(error)
            self.postponed[ident] = [self.postponed.get(ident, (0, 0))[0], time.monotonic() + 600]
        finally:
            shutil.rmtree(work, ignore_errors=True)
        with closing(self.uploads.connect()) as db, db:
            db.execute("UPDATE video_files SET status='queued' WHERE id=? AND status='processing'", (ident,))
        return True

    def look(self, ident, details, frame):
        """Go on with the pictures of one video. Returns True when all are checked, and False when something else goes
        first or a check cannot run now."""
        ffmpeg, play, stop = self.tools().get('ffmpeg'), self.target(ident, 'play'), self.uploads.stop
        if not play.is_file():
            self.settle(ident, 'processing', 'storage')
            return False
        look = details.get('look')
        if not look:
            look = details['look'] = {'found': [], 'next': 0}
            try:
                look['times'] = video_frames.moments(details['seconds'], video_frames.changes(ffmpeg, play, details['seconds'], stop))
            except video_copies.Failed as error:
                if not self.give_up(ident, look, error):
                    return False
                look['found'].append({'at': 0, 'why': ['unavailable']})
                look['times'] = video_frames.moments(details['seconds'], [])
        while look['next'] < len(look['times']):
            if self.photos_wait():
                return False
            at, began = look['times'][look['next']], time.monotonic()
            try:
                video_frames.picture(ffmpeg, play, at, frame, stop)
                why = self.judge(frame)
            except (video_frames.Unavailable, video_copies.Failed) as error:
                if not self.give_up(ident, look, error):
                    return False
                why = ['unavailable']
            if why:
                look['found'].append({'at': at, 'why': why})
            look['next'] += 1
            self.uploads.processing_rates.record('video-frames', 1, time.monotonic() - began)
            self.postponed.pop(ident, None)
            with closing(self.uploads.connect()) as db, db:
                if not db.execute("UPDATE video_files SET details=? WHERE id=? AND status='processing'", (json.dumps(details), ident)).rowcount:
                    return False            # deleted in the meantime
        return True

    def judge(self, frame):
        """One picture at a time on this computer, together with the photos and the other models."""
        while not self.uploads.model_slot.acquire(timeout=1):
            if self.uploads.stop.is_set():
                raise video_copies.Stopped
        try:
            return video_frames.reasons(self.uploads, frame)
        finally:
            self.uploads.model_slot.release()

    def give_up(self, ident, look, error):
        """A picture could not be checked. Try again later, as long as the checks do not work at all. When only this
        picture fails, an administrator has to look: then the answer is True."""
        error_log.report(error)
        tries = self.postponed.get(ident, (0, 0))[0] + 1
        known = any('unavailable' in item['why'] for item in look['found'])
        with self.uploads.model_slot:
            if (known or tries >= MAKE_TRIES) and video_frames.readers_work(self.uploads):
                return True
        self.postponed[ident] = [tries, time.monotonic() + min(600, 30 * 2 ** tries)]
        return False

    def prints(self, ident, details, frame):
        """What the video looks like, to find a likely copy of it. Without that it only is not compared."""
        try:
            return video_twins.prints(self.tools().get('ffmpeg'), self.target(ident, 'play'), details['seconds'], frame, self.uploads.stop)
        except (video_copies.Failed, OSError):
            return None

    def decide(self, ident, found, prints=None):
        """All pictures are checked. One document holds the video; for private pictures video_private.py counts them."""
        with closing(self.uploads.connect()) as db, db:
            db.execute('BEGIN IMMEDIATE')
            row = db.execute("SELECT * FROM video_files WHERE id=? AND status='processing'", (ident,)).fetchone()
            if not row:
                return
            details = json.loads(row['details'])
            look = details.pop('look')
            details.update(frames=look.get('of', len(look['times'])), rule=video_private.RULE)
            found = video_private.settle(found, details['frames'])
            why = {reason for item in found for reason in item['why']}
            if min(details.get('width', SMALL), details.get('height', SMALL)) < SMALL:
                found, why = [*found, {'at': 0, 'why': ['small']}], why | {'small'}
            if prints:
                details['prints'] = prints
            status, more = self.known_copy(db, row)         # the same video may have been added or removed since
            if not status:
                more = {'privacy': 'hold' if 'private' in why else 'unavailable' if why & {'unavailable', 'small'} else 'clear', **({'found': found} if found else {})}
                status = 'document' if why & {'document', 'screenshot'} else 'similar' if why or not details.get('date') else 'ready'
            db.execute('UPDATE video_files SET status=?,details=? WHERE id=?', (status, json.dumps({**details, **more}), ident))
        if status in ('duplicate', 'removed'):
            self.remove_files(ident)

    # --- how far it is ---------------------------------------------------------------------------------------------

    def progress(self, db, run=None):
        """The stage `video` of `import_queue.processing_status`, as (stage, seconds left or None), or None without videos.
        For one run it counts its own videos. For the whole album it counts the imports that still have work."""
        if run is None:
            rows = db.execute("""SELECT id,status,details FROM video_files WHERE status!='receiving'
                AND batch IN (SELECT batch FROM video_files WHERE status IN ('received','queued','processing'))""").fetchall()
        else:
            rows = db.execute("SELECT f.id,f.status,f.details FROM import_dispatch d JOIN video_files f ON f.batch=d.batch WHERE d.run=?", (run,)).fetchall()
        if not rows:
            return None
        left = [(ident, status, json.loads(details)) for ident, status, details in rows if status in WAITING]
        stage = {'module': 'video', 'total': len(rows), 'done': len(rows) - len(left),
                 'active': any(status in ('received', 'processing') for _, status, _ in left), 'failed': False}
        copy = frames = 0                   # seconds of video to convert, and pictures to check
        for ident, _, details in left:
            seconds, look = details.get('seconds'), details.get('look')
            if not seconds or self.postponed.get(ident, (0, 0))[1] > time.monotonic():
                return stage, None          # nobody knows how long it is, or how long it waits
            copy += 0 if details.get('made') else seconds
            frames += len(look['times']) - look['next'] if look else min(video_frames.MOST, math.ceil(seconds / video_frames.EVERY))
        return stage, self.uploads.processing_rates.estimate([{'module': 'video-copy', 'total': copy, 'done': 0},
                                                              {'module': 'video-frames', 'total': frames, 'done': 0}])

    # --- what pages get ----------------------------------------------------------------------------------------------

    def media(self, ident, size, *, admin=False, visible=False, held=False):
        """The poster in one size, or the copy for watching (`play`). The rule is the one of `UploadStore.upload_media`:
        the family gets what is in the album and not hidden, an administrator also what waits for a decision. A video
        whose pictures are not checked yet is for nobody."""
        with closing(self.uploads.connect()) as db:
            row = db.execute('SELECT status FROM video_files WHERE id=?', (ident,)).fetchone()
        status = row['status'] if row else ''
        waiting = status in ('ready', 'similar', 'document')
        if size not in ('full', 'preview', 'thumb', 'play') or not (
                waiting or not held and status in ('published', 'dismissed') if admin else status == 'published' and visible):
            raise LookupError('Photo not found')
        path = self.target(ident, size)
        if not path.is_file():
            raise LookupError('Photo not found')
        return path

    def play(self, handler, ident, admin=False):
        viewer = handler.server.admin
        viewer.hidden_ids()                 # brings `live_photos` up to date
        path = self.media(ident, 'play', admin=admin, visible='upload-' + ident in viewer.live_photos)
        with path.open('rb') as file:
            ranges.send(handler, file, os.fstat(file.fileno()).st_size, 'video/mp4')

    @staticmethod
    def forget(db, ident):
        """Deleted for good, inside the transaction of `UploadStore.remove_photos_db`. Returns the SHA-256 to remember,
        so the same video stays out later. The details and what the app said go: they hold its place and date."""
        row = db.execute('SELECT sha256 FROM video_files WHERE id=?', (ident,)).fetchone()
        if not row:
            return None
        db.execute("UPDATE video_files SET status='deleted',details='{}' WHERE id=?", (ident,))
        db.execute('UPDATE upload_hints SET taken=NULL,lat=NULL,lon=NULL WHERE file=?', (ident,))
        return row[0]          # the caller's connection may give plain tuples

    def target(self, ident, label):
        if label == 'play':
            return self.uploads.root / 'video' / f'{ident}.mp4'
        return self.uploads.root / 'images' / f'{ident}-{label}.jpg'

    # --- the batch --------------------------------------------------------------------------------------------------

    def listed(self, batch, published):
        """The videos of a batch as their sender sees them. Only what the sender may know."""
        with closing(self.uploads.connect()) as db:
            rows = db.execute('SELECT * FROM video_files WHERE batch=? ORDER BY rowid', (batch,)).fetchall()
        items = []
        for row in rows:
            item = {'id': row['client'], 'file': row['id'], 'status': row['status']}
            if not published and row['status'] not in ('duplicate', 'dismissed', 'removed', 'deleted'):
                item['name'] = row['name']
            if row['status'] == 'receiving':
                item['offset'] = row['offset']
            code = json.loads(row['details']).get('code')
            if row['status'] == 'error' and code:
                item.update(code=code, reason=REASONS.get(code, 'The album cannot use this video.'))
            items.append(item)
        return items

    @staticmethod
    def arrived(db, batch):
        """The client ids of a batch of videos. Refuses while bytes of one are missing: then the batch is not complete."""
        rows = db.execute('SELECT client,status FROM video_files WHERE batch=?', (batch,)).fetchall()
        if any(row['status'] == 'receiving' for row in rows):
            raise ValueError('Wait until all videos have arrived')
        return {row['client'] for row in rows}

    def finish(self, batch, asked):
        """The app is done with a batch of videos: each one that passed the checks goes into an event."""
        with self.uploads.lock:
            with closing(self.uploads.connect()) as db, db:
                db.execute('BEGIN IMMEDIATE')       # against a transfer that starts now
                self.arrived(db, batch)
                if db.execute(f'SELECT 1 FROM video_files WHERE batch=? AND status IN {WAITING_SQL}', (batch,)).fetchone():
                    raise ValueError('Wait until all files have been checked')
                video_places.remember(db, batch, asked)
            video_places.place(self.uploads, batch)
            with closing(self.uploads.connect()) as db, db:
                db.execute('UPDATE upload_batches SET published=1 WHERE id=?', (batch,))
        return self.uploads.import_summary(batch, list(asked))

    def received(self, batch):
        """The videos of a batch by the id their app gave them, for `UploadStore.import_summary`."""
        with closing(self.uploads.connect()) as db:
            return {row['client']: {'id': row['id'], 'status': row['status']}
                    for row in db.execute('SELECT id,client,status FROM video_files WHERE batch=?', (batch,))}

    # --- routes -----------------------------------------------------------------------------------------------------

    def request(self, handler, path, size, reader):
        """POST /api/import/batches/<batch>/videos and what is below it."""
        match = re.fullmatch('/api/import/batches/([a-f0-9]{32})/videos(?:/([a-f0-9]{32})/(bytes|cancel))?', path)
        if not match:
            return handler.reply(404, {'error': 'Not found'})
        batch, ident, action = match.groups()
        kind = handler.headers.get('Content-Type', '').split(';')[0]
        if action == 'bytes':
            if kind != 'application/octet-stream':
                return handler.reply(415, {'error': 'Send the bytes as application/octet-stream'})
            handler.connection.settimeout(45)
            return handler.reply(202, self.receive(batch, ident, handler.headers.get('Content-Range'), reader, size))
        if kind != 'application/json':
            return handler.reply(415, {'error': 'JSON required'})
        if not 0 < size <= 65536:
            raise ValueError('Invalid request size')
        payload = json.loads(reader.read(size))
        if action == 'cancel':
            return handler.reply(200, self.cancel(batch, ident))
        return handler.reply(*self.start(batch, payload))
