"""Videos in the MP4 of a highlight (highlight_video.py): the same part the pages play, cut from the copy for watching.

Each part becomes a file of its own first, one after another, so however many videos a show has, one is read at a time.
A video that cannot be read is no failure: its picture stands there, as in the show on the page.
"""
from contextlib import closing
import os
import shutil
import subprocess
import time

try:
    from . import video_copies
except ImportError:
    import video_copies

RATE, WIDTH = 48000, 4      # samples a second, bytes of one stereo sample
SOFT = .5                   # its own sound comes and goes within this time, as in highlight-film.js
PATIENCE = 1800             # seconds one export waits in all. A first import can take days on a weak computer


def gently(command):
    """(command, creationflags) for a program at low priority, like the work on new videos."""
    if os.name == 'nt':
        return command, subprocess.BELOW_NORMAL_PRIORITY_CLASS | subprocess.CREATE_NO_WINDOW
    return (['nice', '-n', '15', *command] if shutil.which('nice') else command), 0


def few():
    """The limit on threads for one command, before its first input."""
    n = str(video_copies.threads())
    return ['-filter_threads', n, '-filter_complex_threads', n]


def importing(uploads):
    """Photos or videos that just arrived are being worked on, or can be at once."""
    videos = uploads.videos
    if videos.photos_wait() or videos.next_to_make():
        return True
    with closing(uploads.connect()) as db:
        return bool(db.execute("SELECT 1 FROM video_files WHERE status='processing' LIMIT 1").fetchone())


def give_way(uploads, job, stopped):
    """Wait before a step of the export while new photos and videos need the computer.
    All steps share PATIENCE; after it the export goes on beside the other work, at low priority."""
    if not uploads:
        return
    start, waited = time.monotonic(), job.get('waited', 0)
    before = job['render'].get('stage')
    while job.get('waited', 0) < PATIENCE and importing(uploads):
        job['tick'](job['progress'], 'waiting')
        if job['stop'].wait(1):
            raise stopped
        job['waited'] = waited + time.monotonic() - start
    if job['render'].get('stage') == 'waiting':
        job['tick'](job['progress'], before)


def clip_command(ffmpeg, seg, size, seconds, words, tags, rate, out):
    """The part on black at the size of the MP4, with its caption. After its last picture it stands still until
    `seconds` are over: the next item fades in over it."""
    w, h = size
    n = str(video_copies.threads())
    fit = (f'[0:v:0]fps={rate}:start_time=0,scale={w}:{h}:force_original_aspect_ratio=decrease:force_divisible_by=2,'
           f'pad={w}:{h}:(ow-iw)/2:(oh-ih)/2,setsar=1,format=yuv420p,tpad=stop_mode=clone:stop_duration={seconds:.3f}')
    return [ffmpeg, '-y', '-nostdin', '-hide_banner', '-loglevel', 'error', *few(), '-threads', n,
            '-ss', f"{seg['from']:.3f}", '-t', f"{seg['seconds']:.3f}", *video_copies.INPUT, '-i', seg['play'],
            *(['-i', words] if words else []),
            '-filter_complex', fit + ('[p];[p][1:v]overlay=format=auto,format=yuv420p[out]' if words else '[out]'),
            '-map', '[out]', '-an', '-frames:v', str(round(seconds * rate)), '-threads', n, '-c:v', 'libx264', '-preset', 'veryfast',
            '-crf', '14', *tags, '-map_metadata', '-1', '-map_chapters', '-1', '-f', 'mp4', out]


def sound_command(ffmpeg, seg, out):
    """Its own sound for exactly its seconds, as bare samples."""
    seconds = seg['seconds']
    return [ffmpeg, '-y', '-nostdin', '-hide_banner', '-loglevel', 'error', *few(), '-ss', f"{seg['from']:.3f}", '-t', f'{seconds:.3f}',
            *video_copies.INPUT, '-i', seg['play'], '-map', '0:a:0', '-vn',
            '-af', f'aresample={RATE}:first_pts=0,aformat=sample_fmts=s16:channel_layouts=stereo,afade=t=in:d={SOFT},'
                   f'afade=t=out:st={seconds - SOFT:.3f}:d={SOFT},apad', '-t', f'{seconds:.3f}', '-f', 's16le', out]


def sound_track(sounds, seconds, out):
    """One file of samples for the whole show: silence, and `sounds` as (start, file) at their places."""
    with open(out, 'wb') as track:
        for start, path in sounds:
            track.seek(round(start * RATE) * WIDTH)
            with open(path, 'rb') as part:
                shutil.copyfileobj(part, track)
        track.truncate(round(seconds * RATE) * WIDTH)
    return out
