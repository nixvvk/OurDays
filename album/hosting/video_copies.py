"""What the album makes from one video: its facts, a poster in the three photo sizes, and a copy every browser can play.

The files come from strangers' cameras. So every call names the container, may open local files only, has a time limit
and stops with the album. Nothing the camera wrote about a place, a time or itself goes into the copy.
"""
from contextlib import suppress
import ctypes
import datetime as dt
import errno
import json
import math
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import time

from PIL import Image, ImageFilter, ImageStat

INPUT = ('-protocol_whitelist', 'file', '-f', 'mov')      # the album's own copies; never the network
# What an original can be: the ending of its name in `originals`, and the one reader of FFmpeg that may open it. The list is
# closed. A reader that opens other files or addresses (playlists, concat, HLS, DASH, image sequences) never gets on it.
READERS = {'mov': 'mov', 'mp4': 'mov', 'avi': 'avi', 'mkv': 'matroska', 'wmv': 'asf', 'mpg': 'mpeg', 'mts': 'mpegts', 'dv': 'dv'}
SHORTEST = .5                               # seconds
SHORT_SIDE, LONG_SIDE, RATE = 1080, 1920, 30
BITS = 7_500_000                            # with the sound about 60 MB a minute, as videos.COPY_RATE promises
HDR = {'smpte2084': 'smpte2084', 'arib-std-b67': 'arib-std-b67'}
POSTER_SECONDS, POSTER_RATE = 10, 2
DARK = 20                                   # mean brightness, 0 to 255
ROOMY = 4 * 1024 ** 3                    # bytes of memory; a computer sold with 4 GB reports less
SIZES = (('full', 2000), ('preview', 800), ('thumb', 400))      # as for photos


class Unusable(ValueError):
    """This file can never become a video of the album. `code` is `format` or `unreadable`."""

    def __init__(self, code):
        super().__init__(code)
        self.code = code


class Stopped(Exception):
    """The album stops. The step is repeated after the next start."""


class Failed(RuntimeError):
    """A program failed or took too long. Another try may work."""


def run(command, seconds, stop, tail=0):
    """Run one program at low priority and return what it printed, or the last `tail` bytes of it. `stop` is an Event."""
    flags = 0
    if os.name == 'nt':
        flags = subprocess.BELOW_NORMAL_PRIORITY_CLASS | subprocess.CREATE_NO_WINDOW
    elif shutil.which('nice'):
        command = ['nice', '-n', '15', *command]
    # A file and not a pipe: nobody has to read it while the program runs.
    with tempfile.TemporaryFile() as out:
        process = subprocess.Popen([str(part) for part in command], stdin=subprocess.DEVNULL, stdout=out,
                                   stderr=subprocess.DEVNULL, creationflags=flags)
        try:
            end = time.monotonic() + seconds
            while True:
                try:
                    process.wait(timeout=.2)
                    break
                except subprocess.TimeoutExpired:
                    if stop.is_set():
                        raise Stopped from None
                    if time.monotonic() > end:
                        raise Failed('time') from None
        finally:
            if process.poll() is None:
                process.kill()
                process.wait()
        if process.returncode:              # -9: killed, as Linux does when the memory runs out
            raise Failed('killed' if process.returncode == -9 else 'exit' if process.returncode > 0 else 'crash')
        out.seek(max(0, out.seek(0, os.SEEK_END) - tail) if tail else 0)
        return out.read(4 * 1024 ** 2)


def memory():
    """The bytes of memory of this computer, or of the container around the album. 0 when nobody can tell."""
    found = []
    with suppress(OSError, ValueError, AttributeError):
        if os.name == 'nt':
            size = ctypes.c_ulonglong()     # in KB
            if ctypes.windll.kernel32.GetPhysicallyInstalledSystemMemory(ctypes.byref(size)):
                found.append(size.value * 1024)
        else:
            found.append(os.sysconf('SC_PHYS_PAGES') * os.sysconf('SC_PAGE_SIZE'))
    for limit in ('/sys/fs/cgroup/memory.max', '/sys/fs/cgroup/memory/memory.limit_in_bytes'):
        with suppress(OSError, ValueError):         # the word `max` when there is no limit
            found.append(int(Path(limit).read_text(encoding='ascii')))
    return min(found, default=0)


def threads():
    """How many threads each step of FFmpeg gets. Every thread holds pictures of its own: with one for each core, a 4K
    video needs more memory than a small home server has."""
    return min(os.cpu_count() or 1, 4 if memory() >= ROOMY else 2)


# --- the facts ------------------------------------------------------------------------------------------------------

def container(path):
    """One of `READERS`, from the first bytes. A name says nothing. 3GP is an MP4 of a phone."""
    with path.open('rb') as file:
        head = file.read(400)
    if head[4:8] == b'ftyp':
        return 'mov' if head[8:12] == b'qt  ' else 'mp4'
    if head[4:8] in (b'moov', b'mdat', b'wide', b'free', b'skip'):      # QuickTime before `ftyp`
        return 'mov'
    if head[:4] == b'RIFF' and head[8:12] in (b'AVI ', b'AVIX'):
        return 'avi'
    for kind, start in (('mkv', b'\x1aE\xdf\xa3'), ('wmv', b'0&\xb2u\x8ef\xcf\x11'), ('mpg', b'\0\0\1\xba')):
        if head.startswith(start):
            return kind
    # A transport stream repeats its sign every 188 bytes. A camcorder puts four bytes of time before each part.
    if head[:1] == head[188:189] == head[376:377] == b'G' or head[4:5] == head[196:197] == head[388:389] == b'G':
        return 'mts'
    if head[:3] == b'\x1f\x07\0' and head[80:82] == b'\x3f\x07':      # the first two blocks of a frame of tape
        return 'dv'
    raise Unusable('format')


def reading(kind):
    """The arguments before `-i` for an original."""
    return ('-protocol_whitelist', 'file', '-f', READERS[kind])


def number(value):
    try:
        value = float(value)
    except (TypeError, ValueError):
        return 0.0
    return value if math.isfinite(value) else 0.0


def fraction(value):
    top, _, bottom = str(value or '').partition('/')
    return number(top) / (number(bottom) or 1.0)


def length(ffprobe, path, kind, picture, stop):
    """The seconds of a film whose header is silent, as in a live recording or a film that was cut off: up to its last
    picture. It reads the whole file, without decoding anything."""
    try:
        said = run([ffprobe, '-v', 'error', *reading(kind), '-select_streams', str(picture['index']), '-show_entries', 'packet=pts_time,dts_time,duration_time',
                    '-of', 'csv=print_section=0', path], 300 + path.stat().st_size / 2e6, stop, tail=20_000)
    except Failed as error:
        if str(error) in ('time', 'killed'):
            raise
        raise Unusable('length') from None
    ends = []
    for line in said.decode('ascii', 'replace').splitlines()[-200:]:    # pictures are not stored in the order they are shown
        shown, stored, lasts, *_ = [*line.split(','), '', '', '']
        ends.append((number(shown) or number(stored)) + number(lasts))
    return max(ends, default=0) - number(picture.get('start_time'))


def probe(ffprobe, path, stop):
    """The facts of a file as {kind, seconds, width, height, rate, hdr, video, audio, tags}. Width and height are those
    of the picture as it is shown. `video` and `audio` are the numbers of the tracks to use; `audio` may be None."""
    kind = container(path)
    try:
        said = json.loads(run([ffprobe, '-v', 'error', *reading(kind), '-show_format', '-show_streams', '-of', 'json', path], 120, stop))
    except (Failed, ValueError) as error:
        if str(error) in ('time', 'killed'):        # a busy computer, not a damaged file
            raise
        raise Unusable('unreadable') from None
    streams = said.get('streams', [])
    if not streams:                         # cut off, so not even its tracks are known
        raise Unusable('unreadable')
    pictures = [s for s in streams if s.get('codec_type') == 'video' and number(s.get('width')) > 0 and number(s.get('height')) > 0
                and s.get('codec_name') not in (None, 'unknown') and not s.get('disposition', {}).get('attached_pic')]
    if not pictures:
        raise Unusable('format')
    picture = pictures[0]
    seconds = number(picture.get('duration')) or number(said.get('format', {}).get('duration'))
    if not seconds and (seconds := length(ffprobe, path, kind, picture, stop)) <= 0:
        raise Unusable('length')
    if seconds < SHORTEST:
        raise Unusable('format')
    # Newer iPhones add a second sound track that only Apple can read.
    sounds = [s for s in streams if s.get('codec_type') == 'audio' and s.get('codec_name') not in (None, 'unknown', 'apac')
              and number(s.get('channels')) > 0]
    width, height = int(picture['width']), int(picture['height'])
    pixel = fraction(str(picture.get('sample_aspect_ratio', '')).replace(':', '/'))
    if pixel > 0:
        width = round(width * pixel)
    turned = next((number(side['rotation']) for side in picture.get('side_data_list', []) if 'rotation' in side), 0)
    if round(turned) % 180 == 90:
        width, height = height, width
    return {'kind': kind, 'seconds': round(seconds, 2), 'width': width, 'height': height,
            'rate': fraction(picture.get('avg_frame_rate')), 'hdr': HDR.get(picture.get('color_transfer'), ''),
            # Tape and DVD hold two half pictures in one. Shown together, everything that moves has teeth.
            'halves': picture.get('codec_name') == 'dvvideo' or picture.get('field_order') in ('tt', 'bb', 'tb', 'bt'),
            'video': picture['index'], 'audio': sounds[0]['index'] if sounds else None,
            'tags': {**picture.get('tags', {}), **said.get('format', {}).get('tags', {})}}


def moment(text):
    try:
        return dt.datetime.fromisoformat(str(text).strip())
    except ValueError:
        return None


def believable(made, now=None):
    """Whether a camera with a set clock can have written this. One without begins at 1 January 1970, 1980 or 2000, and no
    camera wrote such a file before 1990."""
    now = now or dt.datetime.now(dt.timezone.utc)
    zoned = made if made.tzinfo else made.replace(tzinfo=dt.timezone.utc)
    if not 1990 <= made.year <= now.year + 1 or zoned > now + dt.timedelta(days=1):
        return False
    # The clock may have been turned into UTC before it was written.
    return not any((day.month, day.day, day.year) == (1, 1, 2000) for day in (made, zoned.astimezone()))


def taken(tags, sent='', changed='', old=False):
    """When the video was made, as {date, taken?, dateFrom?, dateUncertain?} or {guess}. `date` is the clock time where it
    was made. `taken` keeps the offset, to compare two videos as moments. A `guess` is no date: a person has to confirm it.
    `changed` is the last change of the file. In an `old` format the date of recording is a guess too."""
    apple = moment(tags.get('com.apple.quicktime.creationdate'))
    if apple and believable(apple):
        return {'date': apple.replace(tzinfo=None).isoformat(timespec='seconds'), **({'taken': apple.isoformat(timespec='seconds')} if apple.tzinfo else {})}
    app = moment(sent)
    if app:
        return {'date': app.replace(tzinfo=None).isoformat(timespec='seconds'), 'dateFrom': 'sender',
                **({'taken': app.isoformat(timespec='seconds')} if app.tzinfo else {})}
    made = moment(tags.get('creation_time'))
    if made and believable(made):
        made = made if made.tzinfo else made.replace(tzinfo=dt.timezone.utc)
        # Only the moment is known. Where it was made is not, so the clock is the one of this computer.
        date = made.astimezone().replace(tzinfo=None).isoformat(timespec='seconds')
        return {'guess': date} if old else {'date': date, 'dateFrom': 'container', 'dateUncertain': True, 'taken': made.isoformat(timespec='seconds')}
    last = moment(changed)
    if last and believable(last):
        return {'guess': last.replace(tzinfo=None).isoformat(timespec='seconds')}
    return {}


def place(tags, sent=None):
    """{lat, lon, placeFrom?}, or {} when nobody knows. 0,0 is what a camera without a fix writes."""
    for key in ('com.apple.quicktime.location.ISO6709', 'location', 'location-eng'):
        found = re.match(r'([+-]\d{1,2}(?:\.\d+)?)([+-]\d{1,3}(?:\.\d+)?)(?![\d.])', str(tags.get(key, '')))
        if found:
            lat, lon = float(found[1]), float(found[2])
            if abs(lat) <= 90 and abs(lon) <= 180 and (lat or lon):
                return {'lat': lat, 'lon': lon}
    if sent and sent.get('lat') is not None and sent.get('lon') is not None:
        return {'lat': sent['lat'], 'lon': sent['lon'], 'placeFrom': 'sender'}
    return {}


# --- the pictures ---------------------------------------------------------------------------------------------------

def colours(facts, tools):
    """Filters that turn an HDR picture into normal colours. Without them HLG, the HDR of phones, still looks right
    enough to watch: it is made for that. So a computer without the filters makes a paler copy and not none.
    White is at 203 nits, where phones put it, so a face is as bright as in the original."""
    if not facts['hdr'] or tools['state'] != 'ready':
        return []
    return [f"zscale=tin={facts['hdr']}:min=bt2020nc:pin=bt2020:rin=limited:t=linear:npl=203", 'format=gbrpf32le',
            'zscale=p=bt709', 'tonemap=tonemap=mobius:param=.5:desat=0', 'zscale=t=bt709:m=bt709:r=limited']


def fit(facts, short, long):
    """Even width and height within both limits. Never larger than the picture."""
    small, large = sorted((facts['width'], facts['height']))
    share = min(1, short / small, long / large)
    return tuple(max(2, round(side * share / 2) * 2) for side in (facts['width'], facts['height']))


def filters(facts, tools, size, *more):
    # Smaller first: turning colours is the slowest step. FFmpeg has turned the picture upright before the first filter.
    normal = colours(facts, tools)
    scale = 'scale={}:{}'.format(*size) + ('' if normal else ':out_color_matrix=bt709:out_range=limited')
    whole = [tools['joins'] + '=mode=send_frame'] if facts.get('halves') and tools.get('joins') else []
    return ','.join([*whole, *more, scale, 'setsar=1', *normal, 'format=yuv420p', 'setparams=color_primaries=bt709:color_trc=bt709:colorspace=bt709'])


def sharpness(picture):
    small = picture.convert('L')
    small.thumbnail((480, 480))
    return ImageStat.Stat(small.filter(ImageFilter.FIND_EDGES)).stddev[0]


def choose(frames):
    """The first frame that is neither nearly black nor blurred. When all are dark, the brightest."""
    looked = []
    for path in frames:
        with Image.open(path) as picture:
            looked.append((path, ImageStat.Stat(picture.convert('L')).mean[0], sharpness(picture)))
    if not looked:
        raise Failed('no picture')
    bright = [item for item in looked if item[1] >= DARK]
    if not bright:
        return max(looked, key=lambda item: item[1])[0]
    best = max(item[2] for item in bright)
    return next(item[0] for item in bright if item[2] >= best * .6)


def poster(tools, source, facts, work, target, stop):
    """Write the poster in the three sizes. `target(label)` names each file."""
    size, few = fit(facts, 2000, 2000), ['-threads', threads()]
    run([tools['ffmpeg'], '-v', 'error', '-nostdin', '-filter_threads', threads(), *few, *reading(facts['kind']), '-i', source, *few, '-t', POSTER_SECONDS, '-map', f"0:{facts['video']}",
         '-vf', filters(facts, tools, size, f'fps={POSTER_RATE}:start_time=0:round=up'), '-q:v', '2', '-map_metadata', '-1',
         '-f', 'image2', work / 'poster-%03d.jpg'], 300 + 60 * POSTER_SECONDS, stop)
    with Image.open(choose(sorted(work.glob('poster-*.jpg')))) as picture:
        picture = picture.convert('RGB')
    for label, limit in SIZES:
        small = picture.copy()
        small.thumbnail((limit, limit), Image.Resampling.LANCZOS)
        clean = Image.new('RGB', small.size)            # fresh, without anything FFmpeg may have written
        clean.paste(small)
        clean.save(target(label), 'JPEG', quality=84, optimize=True, exif=b'', icc_profile=None)


def copy(tools, source, facts, out, stop):
    """Write the copy for watching and return its length in seconds."""
    encoder = tools['h264Works'][0]
    if encoder == 'libx264':
        quality = ['-preset', 'veryfast', '-crf', '21', '-maxrate', BITS, '-bufsize', 2 * BITS, '-profile:v', 'high']
    else:                                   # the encoders of a chip or of a build without x264 know a bit rate only
        quality = ['-b:v', round(BITS * .8), '-maxrate', BITS, '-bufsize', 2 * BITS]
    size = fit(facts, SHORT_SIDE, LONG_SIDE)
    slower = [f'fps={RATE}'] if facts['rate'] > RATE + .5 else []
    sound = ['-map', f"0:{facts['audio']}", '-c:a', 'aac', '-b:a', '160k', '-ar', '48000', '-ac', '2'] if facts['audio'] is not None else ['-an']
    few = ['-threads', threads()]           # before the file for reading it, after it for writing the copy
    run([tools['ffmpeg'], '-v', 'error', '-nostdin', '-y', '-filter_threads', threads(), *few, *reading(facts['kind']), '-i', source, *few,
         '-map', f"0:{facts['video']}", '-vf', filters(facts, tools, size, *slower), '-c:v', encoder, *quality,
         '-force_key_frames', 'expr:gte(t,n_forced*2)', *sound, '-sn', '-dn',
         '-map_metadata', '-1', '-map_metadata:s', '-1', '-map_chapters', '-1', '-write_tmcd', '0', '-fflags', '+bitexact',
         '-flags:v', '+bitexact', '-flags:a', '+bitexact', '-movflags', '+faststart', '-f', 'mp4', out],
        # An old laptop needs a minute for a second of 4K.
        600 + 60 * facts['seconds'], stop)
    try:
        return probe(tools['ffprobe'], out, stop)['seconds']
    except Unusable:                        # nothing of the picture could be read
        raise Unusable('unreadable') from None


def make(tools, source, target, work, details, hint, stop):
    """Everything for one video. Returns what the album keeps about it. `target` names the files: `full`, `preview`,
    `thumb` and `play`. They appear complete or not at all."""
    facts = probe(tools['ffprobe'], source, stop)
    new = {'full': work / 'full.jpg', 'preview': work / 'preview.jpg', 'thumb': work / 'thumb.jpg', 'play': work / 'play.mp4'}
    poster(tools, source, facts, work, new.get, stop)
    try:
        seconds = copy(tools, source, facts, new['play'], stop)
    except Failed:
        if shutil.disk_usage(work).free < 256 * 1024 ** 2:
            raise OSError(errno.ENOSPC, 'no space for the copy') from None
        raise
    for label, path in new.items():
        with path.open('rb+') as file:
            os.fsync(file.fileno())
        os.replace(path, target(label))
    size = fit(facts, SHORT_SIDE, LONG_SIDE)
    return {'kind': facts['kind'], 'seconds': seconds, 'width': size[0], 'height': size[1], 'playBytes': Path(target('play')).stat().st_size,
            **({'hdr': True} if facts['hdr'] else {}), **({'pale': True} if facts['hdr'] and not colours(facts, tools) else {}),
            **taken(facts['tags'], details.get('taken', ''), details.get('fileTime', ''), details.get('old') or facts['kind'] not in ('mov', 'mp4')),
            **place(facts['tags'], hint)}
