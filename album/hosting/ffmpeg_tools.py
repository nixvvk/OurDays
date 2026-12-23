"""The one place that finds ffmpeg and ffprobe and checks what they can do with family videos.

Setup (`readers.py`), highlight videos and music share it. Standard library only, no network: every check reads the
program's own lists or works on a tiny clip it generates. Nothing here installs ffmpeg or refuses a build.
"""
import copy
import os
import re
import shutil
import subprocess
import tempfile
import threading
import time
from pathlib import Path

# Folders a background service may not have on its PATH. Homebrew keeps ffmpeg-full, the build with the HDR filters,
# out of PATH on purpose. On Windows only folders of this account: any account may create a folder in the root of the
# drive or in ProgramData, and a program put there must not run with the album's rights.
if os.name == 'nt':
    USUAL = tuple(str(Path(os.environ[base], *rest)) for base, *rest in (
        ('LOCALAPPDATA', 'Microsoft', 'WinGet', 'Links'), ('USERPROFILE', 'scoop', 'shims')) if os.environ.get(base))
else:
    USUAL = ('/opt/homebrew/bin', '/usr/local/bin', '/usr/bin',
             '/opt/homebrew/opt/ffmpeg-full/bin', '/usr/local/opt/ffmpeg-full/bin')
SUFFIX = '.exe' if os.name == 'nt' else ''
HDR = ('zscale', 'tonemap')
STATES = ('ready', 'no-hdr', 'missing')
TIMEOUT = 10         # seconds for one short command
BUDGET = 40          # after this many seconds no further H.264 encoder is tried
RETRY = 600          # a 'missing' answer may come from a busy computer: look again after this many seconds
_lock = threading.Lock()
_known = {}


# ---------------------------------------------------------------- finding

def _usable(path):
    return path.is_file() and os.access(path, os.X_OK)


def _lasting(path):
    """Homebrew's `Cellar/<name>/<version>` folder goes away with an upgrade; `opt/<name>` always leads to the
    current one. Setup used to record the first."""
    lasting = re.sub(r'/Cellar/([^/]+)/[^/]+/', r'/opt/\1/', path.as_posix(), count=1)
    return Path(lasting) if lasting != path.as_posix() and _usable(Path(lasting)) else path


def _search(program):
    """Every `program` on PATH or in the usual folders, best first."""
    found = shutil.which(program)
    paths = [Path(os.path.abspath(found))] if found else []
    return paths + [p for p in (Path(folder, program + SUFFIX) for folder in USUAL) if _usable(p)]


def candidates():
    """The ffmpeg programs of this computer: the recorded one, then PATH, then the usual folders."""
    recorded = Path(os.environ.get('OURDAYS_FFMPEG', ''))
    paths = [_lasting(recorded)] if recorded.is_absolute() else []
    seen, out = set(), []
    for path in [p for p in paths if _usable(p)] + _search('ffmpeg'):
        real = os.path.realpath(path)
        if real not in seen:
            seen.add(real)
            out.append(str(path))
    return out


def probe_of(ffmpeg):
    """The ffprobe that belongs to this ffmpeg: beside it, beside the file it links to, else any other."""
    if ffmpeg:
        for path in (Path(ffmpeg), Path(os.path.realpath(ffmpeg))):
            name = re.sub('ffmpeg', 'ffprobe', path.name, count=1, flags=re.I)
            if name != path.name and _usable(path.with_name(name)):
                return str(path.with_name(name))
    return next((str(p) for p in _search('ffprobe')), None)


def find():
    """(ffmpeg, ffprobe) the album uses, each an absolute path or None. Runs nothing."""
    ffmpeg = next(iter(candidates()), None)
    return ffmpeg, probe_of(ffmpeg)


# ---------------------------------------------------------------- checking

# Old family videos beside MOV and MP4: (endings, the reader of FFmpeg, the decoders that nearly every such file needs).
OLD = ((('3gp', '3g2'), 'mov', ('h263', 'mpeg4', 'amrnb')),
       (('avi', 'divx'), 'avi', ('mjpeg', 'mpeg4', 'msmpeg4')),
       (('wmv', 'asf'), 'asf', ('wmv1', 'wmv2', 'wmv3', 'wmav2')),
       (('mpg', 'mpeg'), 'mpeg', ('mpeg1video', 'mpeg2video')),
       (('mts', 'm2ts'), 'mpegts', ('h264', 'mpeg2video', 'ac3')),
       (('dv',), 'dv', ('dvvideo',)),
       (('mkv', 'webm'), 'matroska', ('h264', 'vp8', 'vp9')))


def _run(*command):
    """What the command printed, or None when it failed or took too long."""
    # A file and not a pipe: a Windows launcher can leave its child holding a pipe open long after the timeout.
    with tempfile.TemporaryFile() as out:
        try:
            subprocess.run(command, stdin=subprocess.DEVNULL, stdout=out, stderr=subprocess.DEVNULL, check=True,
                           timeout=TIMEOUT)
        except (OSError, subprocess.SubprocessError):
            return None
        out.seek(0)
        return out.read().decode('utf-8', 'replace')


def _names(ffmpeg, what):
    """{name: description} from `ffmpeg -encoders`, `-decoders` or `-filters`."""
    rows = re.findall(r'^ *[A-Z.|]{2,6} +([\w-]+) +(\S.*)$', _run(ffmpeg, '-hide_banner', what) or '', flags=re.M)
    return dict(rows)


def _readers(ffmpeg):
    rows = re.findall(r'^ *D[ d]* +([\w,]+) ', _run(ffmpeg, '-hide_banner', '-demuxers') or '', flags=re.M)
    return {name for row in rows for name in row.split(',')}


def _make(ffmpeg, source, out, *codec):
    """Half a second of a generated picture or tone, encoded to `out`."""
    done = _run(ffmpeg, '-v', 'error', '-nostdin', '-y', '-f', 'lavfi', '-i', source, '-t', '0.5', *codec, str(out))
    return done is not None and out.is_file() and out.stat().st_size > 0


def check(ffmpeg, ffprobe):
    """What this pair can do:

    state         'ready'; 'no-hdr' (all but turning HDR into normal colours); 'missing' (not enough for family videos)
    missing       what is not there: 'ffmpeg', 'ffprobe', 'h264-decode', 'h264-encode', 'hevc-decode', 'aac-encode',
                  'zscale', 'tonemap'. 'ffmpeg' means absent or not running, and then its parts are not listed.
    ffmpeg, ffprobe   the paths that were checked, or None
    h264Encoders  every H.264 encoder the build offers
    h264Works     those that really encoded a clip on this computer
    old           the endings of old video files that this build can read, see OLD
    joins         the filter that joins the half pictures of tape and DVD, or None
    """
    result = dict(state='missing', missing=[], ffmpeg=ffmpeg, ffprobe=ffprobe, h264Encoders=[], h264Works=[], old=[], joins=None)
    missing = result['missing']
    if not ffmpeg or _run(ffmpeg, '-hide_banner', '-version') is None:
        missing.append('ffmpeg')
    if not ffprobe or _run(ffprobe, '-hide_banner', '-version') is None:
        missing.append('ffprobe')
    if 'ffmpeg' in missing:
        return result
    started = time.monotonic()
    encoders, decoders, filters = (_names(ffmpeg, what) for what in ('-encoders', '-decoders', '-filters'))
    offered = [n for n, about in encoders.items() if '(codec h264)' in about and n != 'libx264rgb']
    readers = _readers(ffmpeg)
    result['old'] = [ending for endings, reader, codecs in OLD if reader in readers and all(name in decoders for name in codecs) for ending in endings]
    result['joins'] = next((name for name in ('bwdif', 'yadif') if name in filters), None)
    # libx264 first: highlight videos are made with it.
    result['h264Encoders'] = offered = sorted(offered, key=lambda n: n != 'libx264')
    plays = 'h264' in decoders or 'libopenh264' in decoders
    # A launcher stopped by the timeout can leave a child that still holds its clip.
    with tempfile.TemporaryDirectory(prefix='ourdays-video-', ignore_cleanup_errors=True) as tmp:
        for name in offered:
            clip = Path(tmp, name + '.mp4')
            if time.monotonic() - started < BUDGET and _make(
                    ffmpeg, 'testsrc2=size=320x240:rate=30', clip, '-c:v', name, '-pix_fmt', 'yuv420p'):
                if not result['h264Works']:
                    plays = _run(ffmpeg, '-v', 'error', '-nostdin', '-xerror', '-i', str(clip), '-f', 'null', '-') is not None
                result['h264Works'].append(name)
        sound = _make(ffmpeg, 'sine=frequency=440', Path(tmp, 'tone.m4a'), '-c:a', 'aac')
    missing += [part for part, there in (('h264-decode', plays), ('h264-encode', result['h264Works']),
                                         ('hevc-decode', 'hevc' in decoders), ('aac-encode', sound),
                                         *((name, name in filters) for name in HDR)) if not there]
    result['state'] = 'ready' if not missing else 'no-hdr' if set(missing) <= set(HDR) else 'missing'
    return result


def choose():
    """For setup: the check of the most capable ffmpeg here. The usual order decides between equals."""
    best = None
    for ffmpeg in candidates():
        result = check(ffmpeg, probe_of(ffmpeg))
        rank = STATES.index(result['state']), 'ffmpeg' in result['missing'], len(result['missing'])
        if best is None or rank < best[0]:
            best = rank, result
        if result['state'] == 'ready':
            break
    return best[1] if best else check(None, probe_of(None))


def _stamp(path):
    try:
        stat = os.stat(path) if path else None
    except OSError:
        stat = None
    return path, stat and (stat.st_size, stat.st_mtime_ns)


def status():
    """For the service: `check` of the pair the album uses now. The first call can take some seconds; the answer is
    kept until either program changes, so an ffmpeg installed or upgraded later is noticed without a new setup."""
    pair = find()
    key = tuple(map(_stamp, pair))
    with _lock:
        old = _known.get('result')
        if (_known.get('key') != key
                or (old['state'] == 'missing' and time.monotonic() - _known['at'] > RETRY)):
            _known.update(key=key, result=check(*pair), at=time.monotonic())
        return copy.deepcopy(_known['result'])
