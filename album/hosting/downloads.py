"""Photos and videos as files a person saves: one photo, or a set of them in one archive. Only what the album shows.

A photo goes out as a print (`print_copy` in shared_edits.py). A video goes out as its copy for watching, and only when
the person asked for videos: they are large."""
import datetime
import re
import secrets
import struct
import threading
import time
import unicodedata
import zlib
from pathlib import Path

if __package__:
    from . import stills
else:
    import stills

ITEMS = 2000                    # photos and videos in one archive
PHOTO_BYTES = 3 * 1024 ** 3     # the photos of one archive, as estimated beforehand
MINUTES = 10                    # how long a prepared archive can be fetched
PENDING = 50                    # prepared archives remembered at a time
PIECE = 1024 * 1024
LARGE = 0xFFFFFFFF              # from here on a size or a position needs the ZIP64 form
FULL = 0xFFFF                   # the same for the number of files


def archive_title(text):
    """A safe file name for a downloaded archive, from the title the page shows."""
    text = ''.join(c if c.isalnum() or c in '-_.,()·–' else ' ' for c in unicodedata.normalize('NFC', str(text)))
    return ' '.join(text.split())[:80].strip(' .') or 'photos'


def stamp(item):
    """(file name without extension, time) from the capture time: 2024-06-01_10-00-00."""
    digits = re.sub('[^0-9]', '', str(item.get('date', '')))
    clock = len(digits) >= 14
    try:
        at = datetime.datetime(int(digits[:4]), int(digits[4:6]), int(digits[6:8]),
                               *(int(digits[k:k + 2]) for k in (8, 10, 12) if clock))
    except ValueError:
        return 'photo', (1980, 1, 1, 0, 0, 0)
    return at.strftime('%Y-%m-%d_%H-%M-%S' if clock else '%Y-%m-%d'), at.timetuple()[:6]


def measure(file):
    """(checksum, size) of an open file, read in pieces."""
    crc = size = 0
    while piece := file.read(PIECE):
        crc, size = zlib.crc32(piece, crc), size + len(piece)
    return crc, size


def zip_stream(write, files):
    """Write a zip archive to `write`, stored and not compressed: photos and videos do not shrink.

    `files` gives (name, bytes or the path of a file, (year, month, day, hour, minute, second)). A file from the disk is
    read twice, in pieces: first for its checksum, then to send it. So every header is complete and the archive opens
    everywhere. An archive that stays below 4 GB is a plain zip; a larger one uses ZIP64 where it must."""
    entries, offset = [], 0
    for name, source, moment in files:
        if isinstance(source, bytes):
            offset += _entry(write, entries, offset, name, moment, zlib.crc32(source), len(source), [source])
            continue
        try:
            file = source.open('rb')
        except OSError:
            continue                        # gone since the archive was prepared
        with file:
            try:
                crc, size = measure(file)
                file.seek(0)
            except OSError:
                continue
            offset += _entry(write, entries, offset, name, moment, crc, size, iter(lambda: file.read(PIECE), b''))
    start = offset
    for raw, crc, size, clock, day, at in entries:
        wide = [value for value in (size, size, at) if value >= LARGE]
        more = struct.pack(f'<HH{len(wide)}Q', 1, 8 * len(wide), *wide) if wide else b''
        need = 45 if wide else 20
        record = struct.pack('<4sHHHHHHIIIHHHHHII', b'PK\x01\x02', need, need, 0x0800, 0, clock, day, crc, min(size, LARGE), min(size, LARGE),
                             len(raw), len(more), 0, 0, 0, 0, min(at, LARGE)) + raw + more
        write(record)
        offset += len(record)
    count, length = len(entries), offset - start
    if count >= FULL or length >= LARGE or start >= LARGE:
        write(struct.pack('<4sQHHIIQQQQ', b'PK\x06\x06', 44, 45, 45, 0, 0, count, count, length, start)
              + struct.pack('<4sIQI', b'PK\x06\x07', 0, offset, 1))
    write(struct.pack('<4sHHHHIIH', b'PK\x05\x06', 0, 0, min(count, FULL), min(count, FULL), min(length, LARGE), min(start, LARGE), 0))


def _entry(write, entries, offset, name, moment, crc, size, pieces):
    """One file with its header. Returns how many bytes that were."""
    year, month, day, hour, minute, second = moment
    raw, clock = name.encode(), hour << 11 | minute << 5 | second // 2
    date = (min(max(year, 1980), 2107) - 1980) << 9 | month << 5 | day
    more = struct.pack('<HHQQ', 1, 16, size, size) if size >= LARGE else b''
    write(struct.pack('<4sHHHHHIIIHH', b'PK\x03\x04', 45 if more else 20, 0x0800, 0, clock, date, crc, min(size, LARGE), min(size, LARGE),
                      len(raw), len(more)) + raw + more)
    sent = 0
    for piece in pieces:
        write(piece)
        sent += len(piece)
    if sent != size:
        raise OSError('a file changed while it was sent')
    entries.append((raw, crc, size, clock, date, offset))
    return 30 + len(raw) + len(more) + size


class Downloads:
    """The archives that pages asked for, remembered for a few minutes. `admin` is the `Admin` of the album."""

    def __init__(self, admin, print_copy):
        self.admin, self.print_copy = admin, print_copy
        self.lock, self.prepared = threading.Lock(), {}

    def photo(self, ident):
        """(file name, JPEG) of one photo."""
        found = self.admin.album_index().get(ident)
        if not found or found[2] or not stills.is_still(found[1]):
            raise LookupError('Photo not found')
        return stamp(found[1])[0] + '.jpg', self.print_copy(self.print_file(found[1]))

    def print_file(self, item):
        """The best file a photo can be printed from: the original as it was uploaded when the album kept it, else the
        album's largest copy."""
        match = re.fullmatch('/api/upload-media/([a-f0-9]{32})/full', item['src'])
        uploads = getattr(self.admin.store, 'uploads', None)
        return (match and uploads and uploads.original(match[1])) or self.admin.file_of(item, 'full')

    def play_file(self, item):
        """The copy for watching of a video that the album shows."""
        match = re.fullmatch('/api/upload-media/([a-f0-9]{32})/play', str(item.get('play')))
        uploads = getattr(self.admin.store, 'uploads', None)
        if not match or not uploads:
            raise LookupError('Photo not found')
        return uploads.videos.media(match[1], 'play', visible=True)

    def prepare(self, payload):
        """Remember a list for a few minutes and answer with the address its archive is fetched from."""
        photos, title, wanted = payload.get('photos'), payload.get('title', ''), payload.get('videos', False)
        if not isinstance(photos, list) or not photos or not isinstance(title, str) or len(title) > 300 or not isinstance(wanted, bool) \
                or not all(isinstance(i, str) and 0 < len(i) <= 200 for i in photos):
            raise ValueError('Invalid request')
        if len(photos) > ITEMS:
            raise ValueError('Too many photos for one download')
        index, chosen, count, size = self.admin.album_index(), [], {True: 0, False: 0}, {True: 0, False: 0}
        for ident in dict.fromkeys(photos):
            if ident not in index or index[ident][2]:
                continue
            item = index[ident][1]
            still = stills.is_still(item)
            try:
                file = self.print_file(item) if still else self.play_file(item)
                # Another format grows when it is redrawn as a JPEG.
                size[still] += file.stat().st_size * (3 if still and file.suffix != '.jpg' else 1)
            except (LookupError, OSError):
                continue
            count[still] += 1
            if still or wanted:
                chosen.append(ident)
        if not chosen:
            raise LookupError('Photo not found')
        if size[True] > PHOTO_BYTES:
            raise ValueError('Too many photos for one download')
        token, clock = secrets.token_urlsafe(18), time.time()
        with self.lock:
            self.prepared = {k: v for k, v in self.prepared.items() if v[0] > clock}
            while len(self.prepared) >= PENDING:
                self.prepared.pop(next(iter(self.prepared)))
            self.prepared[token] = (clock + MINUTES * 60, chosen, archive_title(title))
        return {'url': '/api/download/' + token, 'photos': count[True], 'bytes': size[True], 'videos': count[False], 'videoBytes': size[False]}

    def files(self, token):
        """(archive name, the files of a prepared archive). What was hidden since then is left out."""
        with self.lock:
            entry = self.prepared.get(token)
        if not entry or entry[0] < time.time():
            raise LookupError('This download is no longer available. Start it again')

        def files():
            index, used = self.admin.album_index(), {}
            for ident in entry[1]:
                found = index.get(ident)
                if not found or found[2]:
                    continue
                item = found[1]
                still = stills.is_still(item)
                try:
                    source = self.print_copy(self.print_file(item)) if still else Path(self.play_file(item))
                except (LookupError, OSError):
                    continue
                name, moment = stamp(item)
                used[name] = used.get(name, 0) + 1
                yield (name if used[name] == 1 else f'{name}_{used[name]}') + ('.jpg' if still else '.mp4'), source, moment
        return entry[2], files()
