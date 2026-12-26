"""Highlight videos (Preview 4.3, H5): an approved highlight exported as one MP4 file with ffmpeg.

The video is made from the album's web copies, never the originals. Every frame is drawn again with Pillow and saved
without metadata, and ffmpeg writes the file with no global metadata, so no date, place or camera data reaches it.
One video is made at a time for the whole album, at low priority and with few threads, and new photos and videos go first. A video is offered for download only while the highlight is at the
revision it was made from and shows exactly the same visible photos; a change or a photo hidden later withdraws it.
Videos live in `<uploads>/highlights`, outside the backup: they can be made again from the album.
"""
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
from contextlib import closing
from pathlib import Path

try:
    from . import ffmpeg_tools, highlight_clips, highlight_films, highlights, video_copies
except ImportError:
    import ffmpeg_tools
    import highlight_clips
    import highlight_films
    import highlights
    import video_copies

SIZES = {'1080p': (1920, 1080), '4k': (3840, 2160)}
FPS = 30
# Frames are JPEGs, which decode as full-range BT.601. Videos are limited-range BT.709 yuv420p, tagged as such,
# so every player shows the same colours.
TAGS = ['-pix_fmt', 'yuv420p', '-color_range', 'tv', '-colorspace', 'bt709', '-color_primaries', 'bt709',
        '-color_trc', 'bt709']
# Items of one first-pass part. FFmpeg opens all of them at once, so this is what decides how much memory an export needs.
CHUNK = {'1080p': 8, '4k': 4}
FADE = highlights.TIMING['crossfade']
MUSIC_FADE = 2
ZOOM = 0.06          # a slow push in over each photo
FONTS = ('/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf', '/usr/share/fonts/dejavu/DejaVuSans.ttf',
         '/usr/share/fonts/truetype/noto/NotoSans-Regular.ttf', '/System/Library/Fonts/Supplemental/Arial.ttf',
         '/Library/Fonts/Arial Unicode.ttf', 'C:/Windows/Fonts/segoeui.ttf', 'C:/Windows/Fonts/arial.ttf')
_made = threading.Lock()


class Busy(FileExistsError):
    """Another video is being made. Carries its highlight id for the 409 reply."""
    def __init__(self, ident):
        super().__init__('Another video is being made. Wait for it to finish or stop it.')
        self.ident = ident


class Stopped(Exception):
    pass


class Unreadable(RuntimeError):
    """No photo of the highlight could be made into a frame; the page shows this message."""


class Outdated(Stopped):
    """The highlight or its visible photos changed while the video was made."""


def ffmpeg_path():
    """The ffmpeg the album uses, found the same way as for music and setup."""
    return ffmpeg_tools.find()[0]


def video_root(admin):
    return Path(admin.store.db).parent / 'uploads' / 'highlights'


def video_path(admin, ident, revision, quality):
    return video_root(admin) / f'{ident}-{revision}-{quality}.mp4'


def mark(photos):
    return hashlib.sha256(json.dumps(list(photos)).encode('utf-8')).hexdigest()


def digest(h, index):
    """The visible photos of the published version, in order. A video belongs to exactly this list."""
    items = (h.get('published') or h).get('items', [])
    return mark(i['photo'] for i in items if i['photo'] in index)


def valid(h, index, family=False):
    r = h['render']
    approved = h['state'] == 'approved' and h['published'] is not None
    private = not family and h['state'] == 'draft' and r.get('matches') == h['revision']
    return (r.get('state') == 'done' and r.get('matches', r.get('revision')) == h['revision'] and (approved or private)
            and not h['pending'] and r.get('digest') == digest(h, index))


def describe(renderer, h, index, family=False):
    """The render state as the pages see it: a finished video that no longer matches is stale and offers no download;
    a render that is not running in this process (the album restarted) has failed."""
    r = dict(h['render'])
    if r.get('state') in ('queued', 'running') and (renderer is None or not renderer.making(h['id'])):
        r.update(state='failed', progress=0, error='The album restarted while the video was being made.')
    if r.get('state') == 'done':
        admin = renderer.admin if renderer else None
        if admin and not video_path(admin, h['id'], r.get('revision'), r.get('quality')).is_file():
            r.update(state='none', bytes=0)
        elif valid(h, index, family):
            r['download'] = f"/api/highlights/{h['id']}/video" if family else f"/api/admin/highlights/{h['id']}/video"
        else:
            r.update(state='stale', bytes=0)
    r.pop('digest', None)
    r.pop('matches', None)
    return r


def renderer(admin):
    with _made:
        found = getattr(admin, 'highlight_video', None)
        if found is None:
            found = admin.highlight_video = Renderer(admin)
        return found


def video_file(admin, ident, family):
    """(path, download name) of a highlight's video, or LookupError: none yet, or it no longer matches the highlight."""
    with closing(admin.store.connect()) as db:
        highlights.migrate(db)
        h = highlights._row(db, ident)
        index = highlights.visible_index(admin, db)
    r = h['render']
    path = video_path(admin, ident, r.get('revision'), r.get('quality'))
    if not valid(h, index, family) or not path.is_file():
        raise LookupError('There is no video for this highlight yet')
    live = admin.store.site_settings()
    s = (h['published'] or h)['settings']
    title = s['titleUk'] if live['site'].get('sourceLanguage') == 'uk' and s['titleUk'] else s['title']
    name = re.sub(r'[\\/:*?"<>|\x00-\x1f]+', ' ', title).strip() or 'Highlight'
    return path, name[:80] + '.mp4'


# ---------------------------------------------------------------- frames

def font(px):
    from PIL import ImageFont
    for path in FONTS:
        if Path(path).is_file():
            try:
                return ImageFont.truetype(path, px)
            except OSError:
                continue
    try:
        return ImageFont.load_default(px)
    except TypeError:
        return ImageFont.load_default()


def wrap(draw, text, px, width, most=3):
    """(font, lines) for text in at most `most` lines no wider than `width`, shrinking the font when it must."""
    floor = max(10, px // 3)
    while True:
        f = font(px)
        measure = lambda s: draw.textlength(s, font=f)
        lines, line = [], ''
        for word in text.split():
            while measure(word) > width and len(word) > 1:
                # A word wider than the frame is broken where it must be.
                cut = len(word)
                while cut > 1 and measure(word[:cut]) > width:
                    cut -= 1
                if line:
                    lines.append(line)
                    line = ''
                lines.append(word[:cut])
                word = word[cut:]
            joined = f'{line} {word}' if line else word
            if measure(joined) <= width:
                line = joined
            else:
                lines.append(line)
                line = word
        if line:
            lines.append(line)
        if len(lines) <= most or px <= floor:
            return f, lines[:most]
        px = max(floor, int(px * 0.85))


def _centred(draw, size, lines):
    """Draw lines of (text, height share) centred on the frame, one under the other; long ones wrap in up to 3 lines."""
    w, h = size
    rows = []
    for text, share in lines:
        if text:
            f, parts = wrap(draw, text, max(12, int(h * share)), int(w * 0.88))
            rows += [(part, f) for part in parts]
    boxes = [draw.textbbox((0, 0), t, font=f) for t, f in rows]
    gap = int(h * 0.025)
    total = sum(b[3] - b[1] for b in boxes) + gap * (len(boxes) - 1)
    y = (h - total) // 2
    for (text, f), b in zip(rows, boxes):
        draw.text(((w - (b[2] - b[0])) // 2 - b[0], y - b[1]), text, font=f, fill=(255, 255, 255))
        y += b[3] - b[1] + gap


def card(path, size, lines):
    from PIL import Image, ImageDraw
    img = Image.new('RGB', size, (0, 0, 0))
    _centred(ImageDraw.Draw(img), size, lines)
    img.save(path, 'JPEG', quality=92)


def photo_frame(path, source, size, caption):
    """The photo fitted on black at the video size, with its caption. Pillow writes no EXIF, ICC or comment here."""
    from PIL import Image, ImageDraw, ImageOps
    with Image.open(source) as raw:
        img = ImageOps.exif_transpose(raw).convert('RGB')
    img = ImageOps.contain(img, size, Image.LANCZOS)
    frame = Image.new('RGB', size, (0, 0, 0))
    frame.paste(img, ((size[0] - img.width) // 2, (size[1] - img.height) // 2))
    if caption:
        words(ImageDraw.Draw(frame, 'RGBA'), size, caption)
    frame.save(path, 'JPEG', quality=92)


def words(draw, size, caption):
    f = font(int(size[1] * 0.04))
    box = draw.textbbox((0, 0), caption, font=f)
    pad = int(size[1] * 0.02)
    x, y = int(size[0] * 0.04), size[1] - int(size[1] * 0.06) - (box[3] - box[1])
    draw.rectangle((x - pad, y - pad + box[1], x + box[2] + pad, y + box[3] + pad), fill=(0, 0, 0, 140))
    draw.text((x, y), caption, font=f, fill=(255, 255, 255, 255))


def words_alone(path, size, caption):
    """The caption of a video as a picture of its own, clear around it."""
    from PIL import Image, ImageDraw
    frame = Image.new('RGBA', size, (0, 0, 0, 0))
    words(ImageDraw.Draw(frame), size, caption)
    frame.save(path, 'PNG')


def year_of(photo):
    """The year a photo is shown under, as the player and the length count it: 'unknown' without a date."""
    return str(photo.get('date') or '')[:4] or 'unknown'


def year_cards(years):
    """Where year cards go: one the first time each distinct year appears in show order, 'unknown' included."""
    seen, out = set(), []
    for n, y in enumerate(years):
        if y not in seen:
            seen.add(y)
            out.append(n)
    return out


def age_text(years, language, pairs):
    """'7 years old' in English; in Ukrainian with the plural form a number takes."""
    if language != 'uk':
        return 'Under a year old' if years == 0 else '1 year old' if years == 1 else f'{years} years old'
    if years == 0:
        return pairs.get('Under a year old', 'Under a year old')
    if years % 10 == 1 and years % 100 != 11:
        key = '{n} year old'
    elif 2 <= years % 10 <= 4 and not 12 <= years % 100 <= 14:
        key = '{n} years old (2-4)'
    else:
        key = '{n} years old'
    return pairs.get(key, '{n} years old').replace('{n}', str(years))


def plan(admin, h, quality):
    """The show as segments: the title card, a year card before each new year, every visible photo, the end card."""
    try:
        from . import trip_places
    except ImportError:
        import trip_places
    ctx = highlights.context(admin)
    live = ctx['live']
    language = live['site'].get('sourceLanguage', 'en')
    pairs = trip_places.terms()[0] if language == 'uk' else {}
    s = h['published']['settings']
    items = [i for i in h['published']['items'] if i['photo'] in ctx['index']]
    if not items:
        raise ValueError('There are no photos to show')
    names = {m['id']: m['name'].get(language) or next(iter(m['name'].values()), '') for m in live['members']}
    title = s['titleUk'] if language == 'uk' and s['titleUk'] else s['title']
    years = [year_of(ctx['index'][i['photo']][1]) for i in items]
    known = sorted(y for y in set(years) if y != 'unknown')
    span = (known[0] if known[0] == known[-1] else f'{known[0]} – {known[-1]}') if known else ''
    segments = [dict(kind='card', seconds=highlights.TIMING['title'], lines=[(title, 0.07), (span, 0.035)])]
    cards = set(year_cards(years)) if s['yearCards'] else set()
    unknown = pairs.get('Year unknown', 'Year unknown') if language == 'uk' else 'Year unknown'
    for n, (item, year) in enumerate(zip(items, years)):
        if n in cards:
            segments.append(dict(kind='card', seconds=highlights.TIMING['year'],
                                 lines=[(unknown if year == 'unknown' else year, 0.12)]))
        photo = ctx['index'][item['photo']][1]
        c = highlights.caption(s, ctx['births'], photo)
        text = f"{names.get(c['person'], '')}, {age_text(c['years'], language, pairs)}" if c else ''
        film = highlight_films.export(admin, item['photo'], photo)
        segments.append(dict(kind='photo', seconds=film.get('seconds') or s['secondsPerPhoto'], photo=item['photo'],
                             source=str(admin.file_of(photo, 'full')), caption=text, zoom=s['zoom'] and not film,
                             **{key: film[key] for key in ('from', 'play') if key in film}))
    segments.append(dict(kind='card', seconds=highlights.TIMING['end'], lines=[(title, 0.05), ('Our Days', 0.03)]))
    root = highlights.music_root(admin.store.uploads) if getattr(admin.store, 'uploads', None) else Path(admin.store.db).parent / 'uploads' / 'music'
    with closing(admin.store.connect()) as db:
        rows = {t: (f, sec) for t, f, sec in db.execute('SELECT id,format,seconds FROM music_track')}
    tracks = [(root / f'{t}.{rows[t][0]}', rows[t][1]) for t in s['tracks'] if t in rows and (root / f'{t}.{rows[t][0]}').is_file()]
    return dict(size=SIZES[quality], quality=quality, segments=segments, photos=[i['photo'] for i in items],
                seconds=sum(x['seconds'] for x in segments), tracks=[str(p) for p, _ in tracks],
                musicSeconds=sum(sec for _, sec in tracks), musicEnd=s['musicEnd'])


# ---------------------------------------------------------------- ffmpeg commands

def _xfade(labels, nominal, out):
    """Chain inputs with a crossfade that sits inside each segment's own time: every input but the last is FADE longer,
    so the total is the sum of the nominal lengths."""
    if len(labels) == 1:
        return f'{labels[0]}null{out}'
    parts, current, offset = [], labels[0], 0.0
    for n, label in enumerate(labels[1:], 1):
        offset += nominal[n - 1]
        target = out if n == len(labels) - 1 else f'[x{n}]'
        parts.append(f'{current}{label}xfade=transition=fade:duration={FADE}:offset={offset:.3f}{target}')
        current = target
    return ';'.join(parts)


def chunk_command(ffmpeg, frames, nominal, lengths, size, out, skip=0):
    """One part: each frame looped for its length, zoomed slowly when asked, crossfaded into the next. The part of a video
    is a file of its own already. The last frame is only there for the crossfade into it when it is as short as that; the
    next part then leaves out its first `skip` seconds, so the parts follow each other without a seam."""
    w, h = size
    cmd = [ffmpeg, '-y', '-nostdin', '-hide_banner', '-loglevel', 'error', *highlight_clips.few()]
    filters, labels = [], []
    for n, (frame, seconds, length) in enumerate(zip(frames, nominal, lengths)):
        labels.append(f'[v{n}]')
        if frame.get('clip'):
            cmd += ['-threads', '1', '-t', f'{length:.3f}', '-i', frame['clip']]
            filters.append(f'[{n}:v]fps={FPS},setsar=1,format=yuv420p[v{n}]')
            continue
        cmd += ['-threads', '1', '-loop', '1', '-framerate', str(FPS), '-t', f'{length:.3f}', '-i', frame['path']]
        if frame.get('zoom'):
            count = round((seconds + FADE) * FPS)
            step = f'zoompan=z=\'1+{ZOOM}*on/{count}\':x=\'iw/2-(iw/zoom/2)\':y=\'ih/2-(ih/zoom/2)\':d=1:s={w}x{h}:fps={FPS}'
        else:
            step = f'fps={FPS}'
        filters.append(f'[{n}:v]{step},scale=w={w}:h={h}:in_range=full:out_range=tv:in_color_matrix=bt601:'
                       f'out_color_matrix=bt709,setsar=1,format=yuv420p[v{n}]')
    filters.append(_xfade(labels, nominal, '[all]'))
    filters.append(f'[all]trim=start_frame={round(skip * FPS)},setpts=PTS-STARTPTS[out]')
    cmd += ['-filter_complex', ';'.join(filters), '-map', '[out]', '-an', '-threads', str(video_copies.threads()), '-c:v', 'libx264',
            '-preset', 'veryfast', '-crf', '14', *TAGS, '-r', str(FPS), '-map_metadata', '-1', out]
    return cmd


def music_command(ffmpeg, tracks, out):
    """The chosen tracks one after another as one file."""
    cmd = [ffmpeg, '-y', '-nostdin', '-hide_banner', '-loglevel', 'error']
    for t in tracks:
        cmd += ['-i', t]
    filters = [f'[{n}:a]aresample=48000,aformat=sample_rates=48000:channel_layouts=stereo[a{n}]' for n in range(len(tracks))]
    filters.append(''.join(f'[a{n}]' for n in range(len(tracks))) + f'concat=n={len(tracks)}:v=0:a=1[out]')
    return cmd + ['-filter_complex', ';'.join(filters), '-map', '[out]', '-vn', '-c:a', 'aac', '-b:a', '192k',
                  '-map_metadata', '-1', out]


def final_command(ffmpeg, parts, music, p, out):
    """Read the parts one after another (`parts` is their list), lay the music or the sound of the videos under them, and
    write the MP4 with no metadata."""
    total = p['seconds']
    cmd = [ffmpeg, '-y', '-nostdin', '-hide_banner', '-loglevel', 'error', *highlight_clips.few(),
           '-threads', str(video_copies.threads()), '-f', 'concat', '-i', parts]
    filters, a = [f'[0:v]fps={FPS},format=yuv420p[v]'], 1
    if music:
        loop = p['musicEnd'] == 'loop'
        if loop:
            cmd += ['-stream_loop', '-1']
        cmd += ['-i', music]
        end = total if loop else min(total, p['musicSeconds'])
        fade = max(0.0, end - MUSIC_FADE)
        filters.append(f'[{a}:a]apad,atrim=0:{total:.3f},asetpts=N/SR/TB,afade=t=out:st={fade:.3f}:d={MUSIC_FADE}[a]')
    elif p.get('sound'):
        cmd += ['-f', 's16le', '-ar', '48000', '-ac', '2', '-i', p['sound']]
        filters.append(f'[{a}:a]apad,atrim=0:{total:.3f}[a]')
    else:
        cmd += ['-f', 'lavfi', '-t', f'{total:.3f}', '-i', 'anullsrc=r=48000:cl=stereo']
        filters.append(f'[{a}:a]atrim=0:{total:.3f}[a]')
    cmd += ['-filter_complex', ';'.join(filters), '-map', '[v]', '-map', '[a]', '-t', f'{total:.3f}',
            '-threads', str(video_copies.threads()), '-c:v', 'libx264', '-preset', 'medium', '-crf', '20', *TAGS, '-r', str(FPS),
            '-c:a', 'aac', '-b:a', '192k', '-ar', '48000', '-ac', '2',
            '-map_metadata', '-1', '-map_chapters', '-1', '-fflags', '+bitexact', '-flags:v', '+bitexact',
            '-flags:a', '+bitexact', '-movflags', '+faststart', '-f', 'mp4', out]
    return cmd


def run_ffmpeg(cmd, seconds, job, tick):
    """Run one ffmpeg command, reporting progress from -progress, and stop it at once when asked."""
    log = Path(job['work']) / 'ffmpeg.log'
    cmd, flags = highlight_clips.gently(cmd[:-1] + ['-progress', 'pipe:1', '-nostats', cmd[-1]])
    with open(log, 'ab') as err:
        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=err, stdin=subprocess.DEVNULL, creationflags=flags)
        job['proc'] = proc
        if job['stop'].is_set():
            proc.kill()
        try:
            with proc.stdout:
                for line in proc.stdout:
                    if job['stop'].is_set():
                        proc.kill()
                        break
                    m = re.match(rb'out_time_(?:us|ms)=(\d+)', line)
                    if m and seconds:
                        tick(min(1.0, int(m[1]) / 1e6 / seconds))
            proc.wait()
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait()
            job['proc'] = None
    if job['stop'].is_set():
        raise Stopped
    if proc.returncode:
        tail = log.read_bytes()[-2000:].decode('utf-8', 'replace')
        print(f'highlight video: ffmpeg failed ({proc.returncode}): {tail}', file=sys.stderr, flush=True)
        raise RuntimeError('The video could not be made. Try again.')


# ---------------------------------------------------------------- the renderer

# Share of the progress bar for turning the photos into frames, before ffmpeg starts.
PHOTOS = 0.25


class Renderer:
    """Makes one video at a time in a background thread. `run(cmd, seconds, job, tick)` runs one ffmpeg command and
    reports progress from 0 to 1 through `tick`; tests swap it."""

    def __init__(self, admin, run=None, ffmpeg=None):
        self.admin = admin
        self.run = run or run_ffmpeg
        self.ffmpeg = ffmpeg
        self.lock = threading.Lock()
        self.job = None
        self.thread = None
        self.recover()

    def making(self, ident):
        job = self.job
        return bool(job and job['id'] == ident)

    def recover(self):
        """After a restart nothing is being made: a render left running has failed, and its work files go. Videos of
        deleted highlights, and videos made before the highlight's last change, go too: they can never be offered."""
        root = video_root(self.admin)
        keep = set()
        with highlights.lock, closing(self.admin.store.connect()) as db, db:
            highlights.migrate(db)
            for ident, revision, raw in db.execute('SELECT id,revision,render FROM highlight').fetchall():
                r = json.loads(raw)
                if r.get('state') in ('queued', 'running'):
                    r.update(state='failed', progress=0, error='The album restarted while the video was being made.')
                    db.execute('UPDATE highlight SET render=? WHERE id=?', (json.dumps(r), ident))
                elif r.get('state') == 'done' and r.get('matches', r.get('revision')) == revision:
                    keep.add(f"{ident}-{r['revision']}-{r.get('quality')}.mp4")
        if root.is_dir():
            for path in root.iterdir():
                if path.name.startswith('.work-') or path.name.endswith('.part.mp4'):
                    shutil.rmtree(path, ignore_errors=True) if path.is_dir() else path.unlink(missing_ok=True)
                elif path.suffix == '.mp4' and path.name not in keep:
                    path.unlink(missing_ok=True)

    def _set(self, ident, render, revision=None):
        """Write only the render column; with a revision, only while the highlight is still at it."""
        with highlights.lock, closing(self.admin.store.connect()) as db, db:
            if revision is None:
                db.execute('UPDATE highlight SET render=? WHERE id=?', (json.dumps(render), ident))
            else:
                db.execute('UPDATE highlight SET render=? WHERE id=? AND revision=?', (json.dumps(render), ident, revision))

    def _checked(self, ident, body, keys):
        if not isinstance(body, dict) or set(body) - keys or type(body.get('revision')) is not int:
            raise ValueError('Invalid request')
        ctx = highlights.context(self.admin)
        with closing(self.admin.store.connect()) as db:
            highlights.migrate(db)
            h = highlights._row(db, ident)
        highlights._check(body, h, ctx)
        return h

    def start(self, ident, body):
        if not isinstance(body, dict) or body.get('quality') not in highlights.QUALITIES:
            raise ValueError('Invalid request')
        h = self._checked(ident, body, {'revision', 'quality'})
        if self.job:
            raise Busy(self.job['id'])
        if h['state'] != 'approved':
            raise ValueError('Approve the highlight before making a video')
        if h['pending']:
            raise ValueError('Approve the changes before making a video')
        ffmpeg = self.ffmpeg or ffmpeg_path()
        if not ffmpeg:
            raise RuntimeError('Video export needs ffmpeg on the album computer. See the setup guide.')
        quality = body['quality']
        p = plan(self.admin, h, quality)
        # The video belongs to exactly the photos in this plan; publication checks them again at the end.
        made = mark(p['photos'])
        with self.lock:
            if self.job:
                raise Busy(self.job['id'])
            root = video_root(self.admin)
            root.mkdir(parents=True, exist_ok=True)
            work = root / f'.work-{ident}'
            shutil.rmtree(work, ignore_errors=True)
            work.mkdir(mode=0o700)
            job = dict(id=ident, revision=h['revision'], quality=quality, digest=made, stop=threading.Event(),
                       proc=None, work=str(work), progress=0.0, saved=0.0)
            # stage: photos (each photo made into a frame, `step` of `steps`), video, music, finish.
            render = dict(state='running', quality=quality, progress=0, bytes=0, revision=h['revision'], digest=made,
                          started=time.time(), stage='photos', step=0, steps=len(p['segments']))
            job['render'] = render
            def tick(share, stage=None, step=None, job=job):
                job['progress'] = share
                moved = stage is not None and stage != job['render'].get('stage')
                if stage is not None:
                    job['render'] = dict(job['render'], stage=stage, **({'step': step} if step is not None else {}))
                elif step is not None:
                    job['render'] = dict(job['render'], step=step)
                if moved or time.time() - job['saved'] >= 1:
                    job['saved'] = time.time()
                    self._set(ident, dict(job['render'], progress=round(job['progress'], 3)), job['revision'])
            job['tick'] = tick
            self._set(ident, render, h['revision'])
            self.job = job
            self.thread = threading.Thread(target=self._work, args=(job, p, ffmpeg), daemon=True,
                                           name=f'highlight-video-{ident}')
            self.thread.start()
        return highlights.one(self.admin, ident)

    def _current(self, job):
        """(revision, digest) of the highlight now, or None when it is gone."""
        with closing(self.admin.store.connect()) as db:
            try:
                h = highlights._row(db, job['id'])
            except LookupError:
                return None
            if h['state'] != 'approved' or h['pending']:
                return (h['revision'], None)
            return (h['revision'], digest(h, highlights.visible_index(self.admin, db)))

    def _give_way(self, job):
        highlight_clips.give_way(getattr(self.admin.store, 'uploads', None), job, Stopped)

    def _clip(self, job, p, seg, n, ffmpeg):
        """{'clip', 'sound'?} of a video, or nothing for a photo and for a video that cannot be read: its picture stays."""
        if not seg.get('play'):
            return {}
        self._give_way(job)
        path = Path(job['work']) / f'clip-{n:05d}'
        try:
            words = str(path.with_suffix('.png')) if seg['caption'] else ''
            if words:
                words_alone(words, p['size'], seg['caption'])
            made = {'clip': str(path.with_suffix('.mp4'))}
            self.run(highlight_clips.clip_command(ffmpeg, seg, p['size'], seg['seconds'] + FADE, words, TAGS, FPS, made['clip']),
                     seg['seconds'], job, lambda x: None)
        except (OSError, RuntimeError):
            return {}
        if not p['tracks']:
            try:
                self.run(highlight_clips.sound_command(ffmpeg, seg, str(path.with_suffix('.pcm'))), seg['seconds'], job, lambda x: None)
                made['sound'] = str(path.with_suffix('.pcm'))
            except (OSError, RuntimeError):
                pass                    # a video without sound
        return made

    def _work(self, job, p, ffmpeg):
        ident, work = job['id'], Path(job['work'])
        final = video_path(self.admin, ident, job['revision'], job['quality'])
        part = final.with_name(final.stem + '.part.mp4')
        outcome = None
        try:
            frames, kept, skipped = [], [], 0
            for n, seg in enumerate(p['segments']):
                if job['stop'].is_set():
                    raise Stopped
                path = str(work / f'frame-{n:05d}.jpg')
                if seg['kind'] == 'card':
                    card(path, p['size'], seg['lines'])
                else:
                    try:
                        photo_frame(path, seg['source'], p['size'], seg['caption'])
                    except Exception as e:
                        # One photo that cannot be read must not cost the whole video: it is left out and counted.
                        print(f'highlight video {ident}: photo {seg.get("photo")} left out: {type(e).__name__}: {e}',
                              file=sys.stderr, flush=True)
                        skipped += 1
                        job['tick'](PHOTOS * (n + 1) / len(p['segments']), 'photos', n + 1)
                        continue
                frames.append(dict(path=path, zoom=seg.get('zoom', False), **self._clip(job, p, seg, n, ffmpeg)))
                kept.append(seg)
                job['tick'](PHOTOS * (n + 1) / len(p['segments']), 'photos', n + 1)
            if skipped and not any(seg['kind'] == 'photo' for seg in kept):
                raise Unreadable('None of the photos in this highlight could be read.')
            segments = kept
            if skipped:
                job['render'] = dict(job['render'], skipped=skipped)
                p = dict(p, seconds=sum(seg['seconds'] for seg in segments))
            nominal = [seg['seconds'] for seg in segments]
            count = CHUNK[p['quality']]
            groups = [list(range(i, min(i + count, len(segments)))) for i in range(0, len(segments), count)]
            starts = [sum(nominal[:i]) for i in range(len(nominal))]
            sounds = [(start, frame['sound']) for start, frame in zip(starts, frames) if frame.get('sound')]
            if sounds:
                p = dict(p, sound=highlight_clips.sound_track(sounds, p['seconds'], str(work / 'sound.pcm')))
            parts, done, whole = [], 0.0, sum(nominal)
            for g, group in enumerate(groups):
                last, span = g == len(groups) - 1, sum(nominal[i] for i in group)
                shown = group if last else [*group, group[-1] + 1]
                lengths = [nominal[i] + (FADE if i < len(segments) - 1 else 0) for i in group] + ([] if last else [FADE])
                parts.append(f'part-{g:03d}.mp4')
                def share(x, base=done, span=span):
                    job['tick'](PHOTOS + (0.85 - PHOTOS) * (base + x * span) / whole, 'video')
                share(0)
                self._give_way(job)
                self.run(chunk_command(ffmpeg, [frames[i] for i in shown], [nominal[i] for i in shown], lengths, p['size'],
                                       str(work / parts[-1]), skip=FADE if g else 0), span, job, share)
                done += span
                if self._current(job) != (job['revision'], job['digest']):
                    raise Outdated
            listing = work / 'parts.txt'
            listing.write_text(''.join(f"file '{name}'\n" for name in parts), encoding='utf-8')
            music = None
            if p['tracks']:
                music = str(work / 'music.m4a')
                job['tick'](0.85, 'music')
                self.run(music_command(ffmpeg, p['tracks'], music), p['musicSeconds'], job, lambda x: None)
            job['tick'](0.85, 'finish')
            self._give_way(job)
            self.run(final_command(ffmpeg, str(listing), music, p, str(part)), p['seconds'],
                     job, lambda x: job['tick'](0.85 + 0.15 * x))
            if job['stop'].is_set():
                raise Stopped
            # Publish only what still matches: the same revision and the same visible photos as at the start.
            with self.lock:
                if self._current(job) != (job['revision'], job['digest']):
                    raise Outdated
                os.replace(part, final)
                for old in video_root(self.admin).glob(f'{ident}-*.mp4'):
                    if old != final:
                        old.unlink(missing_ok=True)
                outcome = dict(job['render'], state='done', progress=1, bytes=final.stat().st_size, finished=time.time())
                self._set(ident, outcome)
        except Stopped as e:
            part.unlink(missing_ok=True)
            if isinstance(e, Outdated) or (not job['stop'].is_set() and self._current(job) != (job['revision'], job['digest'])):
                outcome = dict(job['render'], state='stale', progress=0, bytes=0)
            else:
                outcome = highlights.no_render()
            self._set(job['id'], outcome)
        except Exception as e:
            part.unlink(missing_ok=True)
            print(f'highlight video {ident}: {type(e).__name__}: {e}', file=sys.stderr, flush=True)
            self._set(ident, dict(job['render'], state='failed', progress=0, bytes=0,
                                  error=str(e) if isinstance(e, Unreadable) else 'The video could not be made. Try again.'))
        finally:
            shutil.rmtree(work, ignore_errors=True)
            with self.lock:
                if self.job is job:
                    self.job = None

    def _halt(self, ident, wait=60):
        job, thread = self.job, self.thread
        if job and job['id'] == ident:
            job['stop'].set()
            proc = job.get('proc')
            if proc:
                try:
                    proc.kill()
                except OSError:
                    pass
            if thread:
                thread.join(wait)

    def close(self, wait=3):
        """Stop any video being made when the album stops, without holding shutdown for long."""
        job = self.job
        if job:
            self._halt(job['id'], wait=wait)

    def stop(self, ident, body):
        self._checked(ident, body, {'revision'})
        self._halt(ident)
        return highlights.one(self.admin, ident)

    def remove(self, ident, body):
        self._checked(ident, body, {'revision'})
        self._halt(ident)
        self.forget(ident)
        self._set(ident, highlights.no_render())
        return highlights.one(self.admin, ident)

    def forget(self, ident):
        """Stop a render of a deleted highlight and remove its videos."""
        self._halt(ident)
        for path in video_root(self.admin).glob(f'{ident}-*.mp4'):
            path.unlink(missing_ok=True)
