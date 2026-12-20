"""Private music library. Only audio from an approved snapshot has a family URL."""
import json
import math
import os
import re
import secrets
import subprocess
import tempfile
import threading
import time
from contextlib import closing
from email.message import Message
from email.parser import BytesHeaderParser
from pathlib import Path

try:
    from . import highlights
except ImportError:
    import highlights

MAX_BYTES = 50 * 1024 * 1024
MIME = {'mp3': 'audio/mpeg', 'm4a': 'audio/mp4', 'aac': 'audio/aac', 'ogg': 'audio/ogg'}
INPUT = ['-v', 'error', '-protocol_whitelist', 'file', '-format_whitelist', 'mp3,mov,aac,ogg,wav,flac']
IMPORTING = threading.Lock()
COLUMNS = ('id', 'title', 'artist', 'seconds', 'bytes', 'format', 'added')


def fields(handler):
    """Bound the whole request and number of fields. Never interpret a filename as a path or a title."""
    header = Message()
    header['Content-Type'] = handler.headers.get('Content-Type', '')
    boundary = header.get_boundary() or ''
    size = int(handler.headers.get('Content-Length', '0'))
    if not 0 < size <= MAX_BYTES + 16384:
        raise ValueError('Choose an audio file up to 50 MB')
    if header.get_content_type() != 'multipart/form-data' or not re.fullmatch(r"[a-zA-Z0-9'()+_,./:=?-]{1,70}", boundary):
        raise ValueError('Choose one audio file')
    sep = b'--' + boundary.encode('ascii')
    raw = handler._read_body(size)
    if len(raw) != size or not raw.startswith(sep + b'\r\n'):
        raise ValueError('Choose one audio file')
    start = len(sep) + 2
    data = {}
    for _ in range(3):
        pos = raw.find(b'\r\n\r\n', start, start + 4096)
        end = raw.find(b'\r\n' + sep, start)
        if pos < 0 or end < pos + 4:
            raise ValueError('Choose one audio file')
        part = BytesHeaderParser().parsebytes(raw[start:pos])
        field = part.get_param('name', header='Content-Disposition')
        if part.get_content_disposition() != 'form-data' or field not in ('file', 'title', 'artist') or field in data:
            raise ValueError('Choose one audio file')
        value = memoryview(raw)[pos + 4:end]
        if field == 'file':
            if not 0 < len(value) <= MAX_BYTES:
                raise ValueError('Choose an audio file up to 50 MB')
            data[field] = value
        else:
            if len(value) > 1024:
                raise ValueError('A field is too long or invalid')
            data[field] = bytes(value).decode('utf-8')
        start = end + 2 + len(sep)
        if raw[start:start + 2] == b'--':
            if len(raw) <= start + 4 and raw[start:] in (b'--', b'--\r\n') and 'file' in data:
                return data
            break
        if raw[start:start + 2] != b'\r\n':
            break
        start += 2
    raise ValueError('Choose one audio file')


def _binary(program):
    # A background service may have a shorter PATH than the installer.
    ffmpeg = Path(os.environ.get('OURDAYS_FFMPEG', ''))
    if ffmpeg.is_absolute() and ffmpeg.is_file():
        binary = ffmpeg if program == 'ffmpeg' else ffmpeg.with_name('ffprobe' + ('.exe' if os.name == 'nt' else ''))
        if binary.is_file() and os.access(binary, os.X_OK):
            return str(binary)
    return program


def _run(command):
    command = [_binary(command[0]), *command[1:]]
    try:
        return subprocess.run(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                              check=True, timeout=120).stdout
    except OSError:
        raise RuntimeError('Install ffmpeg and ffprobe on the album computer to add music') from None
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired):
        raise ValueError('The album could not read this audio file') from None


def _probe(path):
    raw = _run(['ffprobe', *INPUT, '-show_entries',
                'format=format_name,duration:stream=codec_type,codec_name:stream_disposition=attached_pic',
                '-of', 'json', str(path)])
    try:
        info = json.loads(raw)
        audio = [s for s in info['streams'] if s['codec_type'] == 'audio']
        if len(audio) != 1 or any(s['codec_type'] == 'video' and not s.get('disposition', {}).get('attached_pic')
                                  for s in info['streams']):
            raise ValueError
        duration = float(info['format']['duration'])
        if not math.isfinite(duration) or duration <= 0:
            raise ValueError
        fmt = info['format']['format_name'].split(',')[0]
        codec = audio[0]['codec_name']
        if (fmt, codec) in (('mp3', 'mp3'), ('aac', 'aac'), ('ogg', 'vorbis'), ('ogg', 'opus')):
            return fmt, duration
        if fmt == 'mov' and codec == 'aac':
            return 'm4a', duration
        if fmt in ('wav', 'flac') or (fmt == 'mov' and codec == 'alac'):
            return 'convert', duration
    except (KeyError, TypeError, ValueError):
        pass
    raise ValueError('The album could not read this audio file')


def prepare(folder, data):
    source = folder / 'source'
    source.write_bytes(data)
    kind, original_seconds = _probe(source)
    ext = 'm4a' if kind == 'convert' else kind
    target = folder / ('clean.' + ext)
    # Remux even supported tracks to discard cover art, original tags, chapters and extra streams.
    codec = ['-c:a', 'aac', '-b:a', '192k'] if kind == 'convert' else ['-c:a', 'copy']
    _run(['ffmpeg', '-nostdin', *INPUT, '-i', str(source), '-map', '0:a:0', '-vn',
          '-map_metadata', '-1', '-map_metadata:s:a', '-1', '-map_chapters', '-1',
          *codec, '-threads', '1', '-fs', str(MAX_BYTES + 1), str(target)])
    if not 0 < target.stat().st_size <= MAX_BYTES:
        raise ValueError('Choose an audio file up to 50 MB')
    actual, seconds = _probe(target)
    if actual != ext or (kind == 'convert' and seconds + 1 < original_seconds):
        raise ValueError('The album could not read this audio file')
    return target, ext, seconds


def _label(value, required=False):
    if (not isinstance(value, str) or len(value) > 120 or (required and not value.strip())
            or re.search(r'[\x00-\x1f\x7f\ud800-\udfff]', value)):
        raise ValueError('A field is too long or invalid')
    return value.strip()


def _root(store):
    uploads = getattr(store, 'uploads', None)
    if not uploads:
        raise RuntimeError('Music needs uploads enabled on the album computer')
    root = highlights.music_root(uploads)
    if root.is_symlink() or (hasattr(root, 'is_junction') and root.is_junction()):
        raise RuntimeError('Check the music folder on the album computer')
    return root


def _track(db, ident):
    row = db.execute('SELECT * FROM music_track WHERE id=?', (ident,)).fetchone()
    if not row or row[5] not in MIME:
        raise LookupError('Track not found')
    return dict(zip(COLUMNS, row))


def upload(store, handler):
    if not IMPORTING.acquire(blocking=False):
        raise RuntimeError('Another track is being checked. Try again shortly.')
    try:
        root = _root(store)
        data = fields(handler)
        title = _label(data.get('title', 'Track'), True)
        artist = _label(data.get('artist', ''))
        root.mkdir(mode=0o700, parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=root.parent, prefix='.audio-') as tmp:
            clean, ext, seconds = prepare(Path(tmp), data['file'])
            ident = secrets.token_hex(16)
            dest = root / (ident + '.' + ext)
            moved = False
            try:
                with highlights.lock, closing(store.connect()) as db, db:
                    highlights.migrate(db)
                    db.execute('INSERT INTO music_track VALUES(?,?,?,?,?,?,?)',
                               (ident, title, artist, seconds, clean.stat().st_size, ext, int(time.time())))
                    track = _track(db, ident)
                    clean.chmod(0o600)
                    os.replace(clean, dest)
                    moved = True
            except Exception:
                if moved:
                    dest.unlink(missing_ok=True)
                raise
            return {'track': track}
    except OSError:
        raise RuntimeError('Check the music folder on the album computer') from None
    finally:
        IMPORTING.release()


def request(store, method, ident, delete, body):
    with highlights.lock, closing(store.connect()) as db, db:
        highlights.migrate(db)
        if not ident and method == 'GET':
            return {'tracks': [dict(zip(COLUMNS, row)) for row in
                               db.execute('SELECT * FROM music_track ORDER BY added DESC,id')]}
        if not ident or method != 'POST':
            raise LookupError('Track not found')
        db.execute('BEGIN IMMEDIATE')
        track = _track(db, ident)
        if not delete:
            if not body or set(body) - {'title', 'artist'}:
                raise ValueError('Invalid request')
            db.execute('UPDATE music_track SET title=?,artist=? WHERE id=?',
                       (_label(body.get('title', track['title']), True), _label(body.get('artist', track['artist'])), ident))
            return {'track': _track(db, ident)}
        path = _root(store) / (ident + '.' + track['format'])
        busy = highlights.detach_music(db, ident)
        if busy:
            return {'error':'Remove this track from approved highlights and stop any active export first', 'usedBy': busy}
        db.execute('DELETE FROM music_track WHERE id=?', (ident,))
        # Only an explicit deletion may prune the final backed-up file. Keep no track names here.
        db.execute('CREATE TABLE IF NOT EXISTS music_removed(file TEXT PRIMARY KEY)')
        db.execute('INSERT INTO music_removed VALUES(?)', (path.name,))
    # A backup may still need the old snapshot. Do not remove its source until copying finishes.
    store.backup.unlink_music(path)
    return {'ok': True}


def _range(value, size):
    match = re.fullmatch(r'bytes=([0-9]{0,18})-([0-9]{0,18})', value.strip())
    if not match or not any(match.groups()):
        return None
    start, end = match.groups()
    if not start:
        return (max(0, size - int(end)), size - 1) if int(end) else None
    first = int(start)
    last = min(size - 1, int(end)) if end else size - 1
    return (first, last) if first <= last else None


def stream(handler, ident, highlight=None):
    store = handler.server.admin.store
    with closing(store.connect()) as db:
        highlights.migrate(db)
        db.execute('BEGIN')
        if highlight and ident not in (highlights.published_tracks(db, highlight) or ()):
            raise LookupError('Track not found')
        track = _track(db, ident)
    try:
        path = _root(store) / (ident + '.' + track['format'])
        if path.is_symlink() or not path.is_file() or path.stat().st_size != track['bytes']:
            raise LookupError('Track not found')
        source = path.open('rb')
    except (OSError, RuntimeError):
        raise LookupError('Track not found') from None
    with source:
        size = track['bytes']
        ranges = handler.headers.get_all('Range', [])
        section = _range(ranges[0], size) if len(ranges) == 1 else None
        status = 200 if not ranges else 206 if section else 416
        first, last = section or (0, size - 1)
        remaining = last - first + 1 if status != 416 else 0
        handler.send_response(status)
        handler.send_header('Accept-Ranges', 'bytes')
        handler.send_header('Content-Type', MIME[track['format']])
        handler.send_header('Content-Length', str(remaining))
        if ranges:
            handler.send_header('Content-Range', f'bytes {first}-{last}/{size}' if section else f'bytes */{size}')
        handler.send_header('Cache-Control', 'private, no-store')
        handler.send_header('X-Robots-Tag', 'noindex, nofollow')
        handler.end_headers()
        if handler.command == 'HEAD':
            return
        try:
            source.seek(first)
            while remaining:
                chunk = source.read(min(65536, remaining))
                if not chunk:
                    handler.close_connection = True
                    break
                handler.wfile.write(chunk)
                remaining -= len(chunk)
        except OSError:
            handler.close_connection = True
