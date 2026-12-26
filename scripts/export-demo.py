#!/usr/bin/env python3
"""Export a self-contained static Our Days demo folder (plain files, no server needed).

Runs the real local album (`album/local_album.py`) with the invented demo family, seeds one short
demo video, one approved highlight with gentle music, On this day memories, and favourites, then
saves every API response and referenced media file into one deterministic output folder.

    python3 scripts/export-demo.py --out ./demo-out
"""
from __future__ import annotations

import argparse
from contextlib import closing
import csv
import hashlib
import io
import json
import math
from pathlib import Path
import re
import shutil
import sqlite3
import struct
import subprocess
import sys
import tempfile
import threading
from urllib.parse import quote
import urllib.request
import wave

ROOT = Path(__file__).resolve().parents[1]
ALBUM = ROOT / 'album'
DEMO_LAYER = Path(__file__).resolve().parent / 'demo_layer.js'

# Deterministic IDs for synthetic demo video and highlight soundtrack.
VIDEO_ID = '5' * 32
TRACK_ID = 'a' * 32
FIXED_STAMP = '2026-12-26T12:00:00Z'

# Relative asset rewrites applied ONLY to the copied HTML files in the exported demo folder.
HTML_REWRITE_RE = re.compile(r'((?:src|href)=["\'])/(?!/)([^"\']*)')
ASSET_REF_RE = re.compile(r'(?:src|href)=["\']\./(assets/[^"\'?#]+)["\']')

# Fallback city-center coordinates (2-decimal precision, matching demo_photos.py) for CSV-supplied demo photos.
CITY_COORDS = {
    ('cascais', 'portugal'): (38.70, -9.42),
    ('sintra', 'portugal'): (38.80, -9.39),
    ('porto', 'portugal'): (41.16, -8.63),
    ('lisbon', 'portugal'): (38.72, -9.14),
    ('chamonix', 'france'): (45.92, 6.87),
    ('annecy', 'france'): (45.90, 6.13),
    ('bordeaux', 'france'): (44.84, -0.58),
    ('amsterdam', 'netherlands'): (52.37, 4.90),
    ('edinburgh', 'united kingdom'): (55.95, -3.19),
    ('london', 'united kingdom'): (51.51, -0.13),
    ('bristol', 'united kingdom'): (51.45, -2.59),
    ('rome', 'italy'): (41.90, 12.50),
    ('innsbruck', 'austria'): (47.27, 11.40),
    ('lucerne', 'switzerland'): (47.05, 8.31),
    ('bergen', 'norway'): (60.39, 5.32),
    ('chania', 'greece'): (35.51, 24.02),
    ('marrakesh', 'morocco'): (31.63, -8.00),
}
MAX_PHOTO_WIDTH = 1600


def dump_json(obj) -> bytes:
    return json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(',', ':')).encode('utf-8')


def write_bytes(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)


def generate_music_wav(seconds: float = 20.0, rate: int = 22050) -> bytes:
    """Synthesize a gentle deterministic acoustic chord progression (100% pure stdlib math)."""
    chords = (
        (261.63, 329.63, 392.00, 523.25),  # C major
        (220.00, 261.63, 329.63, 440.00),  # A minor
        (174.61, 220.00, 261.63, 349.23),  # F major
        (196.00, 246.94, 293.66, 392.00),  # G major
    )
    total = int(seconds * rate)
    bar_samples = total // len(chords)
    samples = bytearray()
    for i in range(total):
        t = i / rate
        bar = min(len(chords) - 1, i // bar_samples)
        pos = (i % bar_samples) / bar_samples
        # Gentle envelope per chord + overall fade in/out.
        env = math.sin(math.pi * min(1.0, pos / 0.08)) if pos < 0.08 else max(0.25, 1.0 - 0.55 * pos)
        if i < rate:
            env *= i / rate
        elif total - i < rate:
            env *= (total - i) / rate
        val = 0.0
        for k, freq in enumerate(chords[bar]):
            pluck = math.exp(-((pos * 4.0) - k * 0.12) * 1.4) if pos * 4.0 >= k * 0.12 else 0.0
            val += (0.45 + 0.55 * pluck) * math.sin(2.0 * math.pi * freq * t)
        val = max(-0.9, min(0.9, val * 0.12 * env))
        samples += struct.pack('<h', int(val * 32767))
    buf = io.BytesIO()
    with wave.open(buf, 'wb') as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(bytes(samples))
    return buf.getvalue()


def make_music_asset(work: Path) -> tuple[bytes, str, float]:
    """Return deterministic (bytes, ext_without_dot, seconds) for the highlight soundtrack."""
    seconds = 20.0
    wav_bytes = generate_music_wav(seconds)
    ffmpeg = shutil.which('ffmpeg')
    if not ffmpeg:
        return wav_bytes, 'wav', seconds
    wav_path = work / 'demo-music.wav'
    m4a_path = work / 'demo-music.m4a'
    wav_path.write_bytes(wav_bytes)
    done = subprocess.run(
        [
            ffmpeg, '-y', '-hide_banner', '-loglevel', 'error',
            '-i', str(wav_path),
            '-c:a', 'aac', '-b:a', '64k', '-movflags', '+faststart',
            '-fflags', '+bitexact', '-flags:a', '+bitexact',
            '-metadata', f'creation_time={FIXED_STAMP}',
            str(m4a_path),
        ],
        capture_output=True, text=True, encoding='utf-8', errors='replace',
    )
    if done.returncode == 0 and m4a_path.is_file():
        return m4a_path.read_bytes(), 'm4a', seconds
    return wav_bytes, 'wav', seconds


def make_short_video(work: Path) -> tuple[bytes, dict[str, bytes], float] | None:
    """Create a deterministic ~4s 640x360 H.264 MP4 clip and its poster JPEGs (matching demo_photos style)."""
    ffmpeg = shutil.which('ffmpeg')
    if not ffmpeg:
        return None
    from PIL import Image, ImageDraw
    w, h, fps, seconds = 640, 360, 12, 4.0
    frames_dir = work / 'vid_frames'
    frames_dir.mkdir(parents=True, exist_ok=True)
    poster_im = None
    for idx in range(int(fps * seconds)):
        t = idx / (fps * seconds)
        im = Image.new('RGB', (w, h))
        d = ImageDraw.Draw(im)
        # Warm seaside sky + sea + beach + gently bobbing sailboat.
        for y in range(180):
            r = int(85 + 115 * y / 180)
            g = int(160 + 65 * y / 180)
            b = int(225 + 20 * y / 180)
            d.line((0, y, w, y), fill=(r, g, b))
        sun_y = int(58 + 4 * math.sin(2 * math.pi * t))
        d.ellipse((490 - 28, sun_y - 28, 490 + 28, sun_y + 28), fill=(255, 236, 170))
        d.rectangle((0, 175, w, 255), fill=(48, 140, 180))
        d.rectangle((0, 215, w, 255), fill=(86, 182, 200))
        d.ellipse((-120, 240, w + 120, 480), fill=(240, 216, 164))
        bx = int(170 + 180 * t)
        by = int(198 + 4 * math.sin(4 * math.pi * t))
        d.polygon((bx - 32, by, bx + 32, by, bx + 20, by + 14, bx - 20, by + 14), fill=(200, 70, 60))
        d.rectangle((bx - 1, by - 52, bx + 1, by), fill=(90, 70, 54))
        d.polygon((bx + 3, by - 50, bx + 3, by - 6, bx + 30, by - 6), fill=(248, 246, 238))
        # Two waving family silhouettes on the sand.
        for px, tall, col in ((220, 115, (196, 70, 84)), (285, 86, (240, 178, 60))):
            d.rectangle((px - 18, h - tall, px + 18, h - 10), fill=col)
            d.ellipse((px - 16, h - tall - 34, px + 16, h - tall - 2), fill=(235, 200, 170))
        im.save(frames_dir / f'f{idx:03d}.png')
        if idx == int(fps * seconds // 2):
            poster_im = im.copy()

    mp4_path = work / 'demo-clip.mp4'
    done = subprocess.run(
        [
            ffmpeg, '-y', '-hide_banner', '-loglevel', 'error',
            '-framerate', str(fps), '-i', str(frames_dir / 'f%03d.png'),
            '-c:v', 'libx264', '-pix_fmt', 'yuv420p', '-crf', '26', '-preset', 'veryfast',
            '-movflags', '+faststart', '-threads', '1',
            '-fflags', '+bitexact', '-flags:v', '+bitexact',
            '-metadata', f'creation_time={FIXED_STAMP}',
            str(mp4_path),
        ],
        capture_output=True, text=True, encoding='utf-8', errors='replace',
    )
    if done.returncode != 0 or not mp4_path.is_file():
        return None

    posters = {}
    for size_name, max_w in (('full', 640), ('preview', 640), ('thumb', 400)):
        im_out = poster_im if max_w >= poster_im.width else poster_im.resize(
            (max_w, round(poster_im.height * max_w / poster_im.width))
        )
        buf = io.BytesIO()
        im_out.save(buf, 'JPEG', quality=85)
        posters[size_name] = buf.getvalue()
    return mp4_path.read_bytes(), posters, seconds


def seed_demo_extras(server, work: Path) -> dict:
    """Seed one short video, one approved highlight with music, and starter favourites into the live server."""
    from hosting import highlights
    store = server.uploads
    extras = {'audio_ext': 'm4a', 'track_id': TRACK_ID, 'video_seeded': False}

    # 1. Seed one short playable video into the August 2026 Bordeaux trip (so one 2026 trip has both a stack & a video).
    vid_pack = make_short_video(work)
    if vid_pack is not None:
        mp4_bytes, posters, seconds = vid_pack
        (store.root / 'images').mkdir(parents=True, exist_ok=True)
        (store.root / 'video').mkdir(parents=True, exist_ok=True)
        for sz, raw in posters.items():
            (store.root / f'images/{VIDEO_ID}-{sz}.jpg').write_bytes(raw)
        (store.root / f'video/{VIDEO_ID}.mp4').write_bytes(mp4_bytes)
        with closing(store.connect()) as db, db:
            row = db.execute(
                "SELECT id, payload FROM upload_events WHERE id LIKE '%2026-08-15%' ORDER BY id LIMIT 1"
            ).fetchone()
            if not row:
                row = db.execute("SELECT id, payload FROM upload_events ORDER BY id DESC LIMIT 1").fetchone()
            if row:
                ev_id, ev = row[0], json.loads(row[1])
                base = f'/api/upload-media/{VIDEO_ID}/'
                first_p = ev['photos'][0] if ev.get('photos') else {}
                vid_item = {
                    'id': 'upload-' + VIDEO_ID,
                    'src': base + 'full',
                    'preview': base + 'preview',
                    'thumb': base + 'thumb',
                    'media': 'video',
                    'seconds': seconds,
                    'play': base + 'play',
                    'width': 640,
                    'height': 360,
                    'date': str(ev.get('start') or '2026-08-15')[:10] + 'T16:15:00',
                    'people': ['Anna', 'Mia'],
                    'selections': [],
                    'country': first_p.get('country') or 'France',
                    'place': first_p.get('place') or ev.get('place') or '',
                }
                if first_p.get('lat') is not None and first_p.get('lon') is not None:
                    vid_item['lat'] = first_p['lat']
                    vid_item['lon'] = first_p['lon']
                ev['photos'].append(vid_item)
                db.execute('UPDATE upload_events SET payload=? WHERE id=?', (json.dumps(ev), ev_id))
                batch_row = db.execute('SELECT id FROM upload_batches ORDER BY created DESC LIMIT 1').fetchone()
                batch_id = batch_row[0] if batch_row else 'demo-video-batch'
                db.execute(
                    'INSERT OR REPLACE INTO video_files(id,batch,client,name,sha256,size,offset,status,details,created,touched) '
                    'VALUES(?,?,?,?,?,?,?,?,?,?,?)',
                    (VIDEO_ID, batch_id, 'demo-clip-1', 'bordeaux-sea.mp4',
                     hashlib.sha256(mp4_bytes).hexdigest(), len(mp4_bytes), len(mp4_bytes),
                     'published', json.dumps({'made': 1, 'seconds': seconds}), FIXED_STAMP, 0.0),
                )
                extras['video_seeded'] = True
        store.rebuild_index()

    # 2. Seed gentle original music track and create + approve one family highlight with year cards.
    music_bytes, ext, dur = make_music_asset(work)
    extras['audio_ext'] = ext
    extras['music_bytes'] = music_bytes
    music_dir = highlights.music_root(store)
    music_dir.mkdir(parents=True, exist_ok=True)
    (music_dir / f'{TRACK_ID}.{ext}').write_bytes(music_bytes)
    with closing(server.store.connect()) as db, db:
        highlights.migrate(db)
        db.execute(
            'INSERT OR REPLACE INTO music_track VALUES(?,?,?,?,?,?,?)',
            (TRACK_ID, 'Quiet morning', 'Demo melody', int(dur), len(music_bytes), ext, 0),
        )
    created = highlights.create(server.admin, {
        'people': ['anna', 'ben', 'mia', 'leo', 'zoe'],
        'minutes': 1,
        'yearCards': True,
        'ageCaptions': False,
        'tracks': [TRACK_ID],
        'title': 'Best moments · 2018–2026',
        'titleUk': 'Найкращі миті · 2018–2026',
    })
    approved = highlights.approve(server.admin, created['id'], {'revision': created['revision']})
    extras['highlight_id'] = approved['id']

    # 3. Seed 3 starter favourites (latest year photos) so the Favourites chip has items immediately.
    fav_ids = []
    for ev in sorted(
        server.uploads._events_readonly(),
        key=lambda e: (str(e.get('start') or ''), str(e.get('title') or '')),
        reverse=True,
    ):
        for p in sorted(ev.get('photos', []), key=lambda x: str(x.get('date') or '')):
            if p.get('media') != 'video' and p['id'] not in fav_ids:
                fav_ids.append(p['id'])
                break
        if len(fav_ids) >= 3:
            break
    with closing(server.store.connect()) as db, db:
        for pid in fav_ids:
            db.execute('INSERT OR REPLACE INTO favourites VALUES(?,?)', (pid, FIXED_STAMP))
    return extras


def http_get_bytes(base: str, path: str, headers: dict | None = None) -> bytes:
    req = urllib.request.Request(base + path, headers=headers or {})
    with urllib.request.urlopen(req, timeout=20) as resp:
        return resp.read()


def http_get_json(base: str, path: str, headers: dict | None = None):
    return json.loads(http_get_bytes(base, path, headers=headers).decode('utf-8'))


def rewrite_html(raw: str, audio_ext: str) -> str:
    """Adjust copied HTML in the exported demo folder to load demo-layer.js and relative paths."""
    out = HTML_REWRITE_RE.sub(lambda m: f'{m.group(1)}./{m.group(2)}', raw)
    # Keep root home link working inside /demo/ without jumping to site root.
    out = out.replace('href="./"', 'href="./"')
    icon = (
        '<link rel="icon" href="data:image/svg+xml,'
        '%3Csvg xmlns=%27http://www.w3.org/2000/svg%27 viewBox=%270 0 32 32%27%3E'
        '%3Crect width=%2732%27 height=%2732%27 rx=%278%27 fill=%27%23213b32%27/%3E'
        '%3Ctext x=%2716%27 y=%2722%27 text-anchor=%27middle%27 fill=%27%23fff%27 font-size=%2717%27 font-family=%27Georgia,serif%27%3Eo.%3C/text%3E%3C/svg%3E">'
    )
    inject = (
        icon +
        f'<script>window.__demoAudioMap={{"demo-track-1":".{audio_ext}"}};</script>'
        '<script src="./demo-layer.js"></script>'
    )
    if '<head>' in out:
        out = out.replace('<head>', '<head>' + inject, 1)
    else:
        out = inject + out
    return out


def _map_csv_people(raw_people: str, members: list[dict]) -> tuple[list[str], bool]:
    """Map semicolon/comma-separated CSV names (e.g. 'Lia; Mum; dog') to family member IDs + pet flag."""
    tokens = [t.strip() for t in re.split(r'[;,]', raw_people or '') if t.strip()]
    by_alias: dict[str, str] = {}
    ordered_ids = [m['id'] for m in members]
    for m in members:
        mid = m['id']
        by_alias[mid.lower()] = mid
        for v in (m.get('name') or {}).values():
            if v:
                by_alias[str(v).strip().lower()] = mid
        for a in (m.get('aliases') or []):
            if a:
                by_alias[str(a).strip().lower()] = mid
    # Conventional role fallbacks for the demo family when photos.csv uses role words.
    role_slots = {'mum': 0, 'mom': 0, 'dad': 1, 'lia': 2, 'grandma': 3, 'grandpa': 4}
    out_ids: list[str] = []
    has_pet = False
    for tok in tokens:
        low = tok.lower()
        if low in ('dog', 'cat', 'pet'):
            has_pet = True
            continue
        mid = by_alias.get(low)
        if not mid and low in role_slots and ordered_ids:
            mid = ordered_ids[role_slots[low] % len(ordered_ids)]
        if mid and mid not in out_ids:
            out_ids.append(mid)
    return out_ids, has_pet


def import_csv_photos_dirs(server, photos_dirs: list[Path]) -> int:
    """Import AI-generated demo photos from one or more folders containing photos.csv (resizing <= 1600 px).

    Skips any reference sheet (`00-character-sheet.*`). Reads date, city, country, place, people from photos.csv
    and injects EXIF DateTimeOriginal + city GPS coordinates so the real album server places and stacks them.
    """
    from PIL import Image, ImageOps
    import local_album
    from hosting import uploads

    csv_files: list[Path] = []
    for root in photos_dirs:
        root = Path(root)
        if (root / 'photos.csv').is_file():
            csv_files.append(root / 'photos.csv')
        else:
            csv_files.extend(sorted(root.glob('*/photos.csv')))
    if not csv_files:
        return 0

    store = server.uploads
    members = server.store.site_settings()['members']
    batch = store.create_import({'source': 'local-album', 'library': 'demo-promo'})['id']
    imported: list[tuple[str, list[str], bool]] = []
    day_seq: dict[str, int] = {}

    for csv_path in csv_files:
        folder = csv_path.parent
        with csv_path.open(encoding='utf-8-sig', newline='') as fh:
            for row in csv.DictReader(fh):
                fname = (row.get('file') or '').strip()
                if not fname or fname.lower().startswith('00-character-sheet'):
                    continue
                img_path = folder / fname
                if not img_path.is_file():
                    continue
                day = (row.get('date') or '').strip()[:10]
                if not re.fullmatch(r'\d{4}-\d{2}-\d{2}', day):
                    continue
                seq = day_seq.get(day, 0)
                day_seq[day] = seq + 1
                # Near-duplicate pairs stay seconds apart so similar-photo stacking groups them naturally.
                is_dup = 'dup' in fname.lower() or 'near-duplicate' in (row.get('notes') or '').lower()
                if is_dup and seq > 0:
                    when = f'{day}T14:00:{min(59, seq * 3):02d}'
                else:
                    when = f'{day}T{10 + (seq % 9):02d}:{(seq * 15) % 60:02d}:00'
                city = (row.get('city') or '').strip().lower()
                country = (row.get('country') or '').strip().lower()
                coords = CITY_COORDS.get((city, country))
                with Image.open(img_path) as im:
                    im = ImageOps.exif_transpose(im).convert('RGB')
                    if im.width > MAX_PHOTO_WIDTH:
                        im = im.resize((MAX_PHOTO_WIDTH, round(im.height * MAX_PHOTO_WIDTH / im.width)), Image.Resampling.LANCZOS)
                    raw = local_album.jpeg(im, when, coords)
                people_ids, has_pet = _map_csv_people(row.get('people') or '', members)
                client_id = re.sub(r'[^a-zA-Z0-9_-]', '-', f'csv-{folder.name}-{Path(fname).stem}')[:100]
                hints = uploads.clean_hints(client_id, FIXED_STAMP)
                store.receive(batch, client_id, fname, io.BytesIO(raw), len(raw), hints)
                imported.append((client_id, people_ids, has_pet))

    if not imported:
        return 0
    local_album.wait(
        lambda: not any(f['status'] in ('queued', 'processing') for f in store.batch(batch)['files']),
        'CSV demo photos',
    )
    server.admin.import_finish(batch, {
        'photos': [{'id': cid, 'members': pids, 'pet': pet} for cid, pids, pet in imported],
    })
    return len(imported)


def canonicalize_demo(years_data: dict[str, dict], trips_data: dict, highlights_list: dict,
                      highlights_full: dict[str, dict], favourites_data: dict,
                      base_url: str, out_dir: Path) -> tuple[dict[str, str], dict[str, str]]:
    """Map random upload/stack/highlight UUIDs to deterministic slugs and export referenced media files."""
    # Collect all unique upload media tokens in deterministic order by (date, event_id, sha256(full)).
    seen_uploads: dict[str, tuple[str, str, str, bool]] = {}
    media_cache: dict[str, bytes] = {}

    def fetch_media(url: str) -> bytes:
        if url not in media_cache:
            media_cache[url] = http_get_bytes(base_url, url)
        return media_cache[url]

    for yr in sorted(years_data.keys()):
        for ev in years_data[yr].get('events', []):
            ev_id = ev.get('id', '')
            for p in ev.get('photos', []):
                pid = str(p.get('id', ''))
                m = re.fullmatch(r'upload-([a-f0-9]{32})', pid)
                if not m:
                    continue
                tok = m.group(1)
                if tok in seen_uploads:
                    continue
                full_url = p.get('src') or f'/api/upload-media/{tok}/full'
                digest = hashlib.sha256(fetch_media(full_url)).hexdigest()[:12]
                is_vid = p.get('media') == 'video'
                seen_uploads[tok] = (str(p.get('date') or ''), ev_id, digest, is_vid)

    photo_tokens = sorted([t for t, info in seen_uploads.items() if not info[3]], key=lambda t: seen_uploads[t])
    video_tokens = sorted([t for t, info in seen_uploads.items() if info[3]], key=lambda t: seen_uploads[t])
    id_map: dict[str, str] = {}
    for i, tok in enumerate(photo_tokens, 1):
        id_map[tok] = f'p{i:03d}'
    for i, tok in enumerate(video_tokens, 1):
        id_map[tok] = f'v{i:03d}'

    # Export each referenced image/video file once under out_dir/media/.
    media_dir = out_dir / 'media'
    media_dir.mkdir(parents=True, exist_ok=True)
    for tok, slug in id_map.items():
        is_vid = seen_uploads[tok][3]
        for sz in ('thumb', 'preview', 'full'):
            raw = fetch_media(f'/api/upload-media/{tok}/{sz}')
            write_bytes(media_dir / f'{slug}-{sz}.jpg', raw)
        if is_vid:
            raw_mp4 = fetch_media(f'/api/upload-media/{tok}/play')
            write_bytes(media_dir / f'{slug}.mp4', raw_mp4)

    # Deterministic event IDs (strip random batch suffix on uploaded-event-trip-YYYY-MM-DD-<8hex>).
    event_map: dict[str, str] = {}
    ev_n = 0
    for yr in sorted(years_data.keys()):
        for ev in sorted(years_data[yr].get('events', []), key=lambda e: (str(e.get('start') or ''), str(e.get('title') or ''))):
            old_eid = ev.get('id')
            if isinstance(old_eid, str) and old_eid not in event_map:
                ev_n += 1
                stem = re.sub(r'-[a-f0-9]{8}$', '', old_eid)
                event_map[old_eid] = f'{stem}-{ev_n:03d}' if stem != old_eid else old_eid

    # Deterministic stack IDs (stacks is a list of {id, cover, photos} objects or a dict keyed by id).
    stack_map: dict[str, str] = {}
    stack_n = 0
    for yr in sorted(years_data.keys()):
        for ev in years_data[yr].get('events', []):
            stacks = ev.get('stacks') or []
            sids = sorted(stacks.keys()) if isinstance(stacks, dict) else [
                s.get('id') for s in stacks if isinstance(s, dict) and isinstance(s.get('id'), str)
            ]
            for old_sid in sids:
                if old_sid not in stack_map:
                    stack_n += 1
                    stack_map[old_sid] = f'stack-{stack_n}'

    # Deterministic highlight IDs.
    hl_map: dict[str, str] = {}
    for idx, h in enumerate(highlights_list.get('highlights', []), 1):
        hl_map[h['id']] = f'demo-show-{idx}'

    def map_str(s: str) -> str:
        m = re.fullmatch(r'/api/upload-media/([a-f0-9]{32})/(thumb|preview|full|play)', s)
        if m and m.group(1) in id_map:
            slug = id_map[m.group(1)]
            return f'./media/{slug}.mp4' if m.group(2) == 'play' else f'./media/{slug}-{m.group(2)}.jpg'
        m2 = re.fullmatch(r'upload-([a-f0-9]{32})', s)
        if m2 and m2.group(1) in id_map:
            return f'upload-{id_map[m2.group(1)]}'
        if s in event_map:
            return event_map[s]
        if s in hl_map:
            return hl_map[s]
        if s == TRACK_ID:
            return 'demo-track-1'
        if s in stack_map:
            return stack_map[s]
        return s

    def walk(obj):
        if isinstance(obj, str):
            return map_str(obj)
        if isinstance(obj, list):
            return [walk(x) for x in obj]
        if isinstance(obj, dict):
            out = {}
            for k, v in obj.items():
                nk = map_str(k) if isinstance(k, str) else k
                if k in ('createdAt', 'updatedAt', 'approvedAt', 'renderedAt', 'at') and isinstance(v, str) and 'T' in v:
                    out[nk] = FIXED_STAMP
                else:
                    out[nk] = walk(v)
            return out
        return obj

    for yr in list(years_data.keys()):
        years_data[yr] = walk(years_data[yr])
    trips_data.clear()
    trips_data.update(walk(trips_data) if trips_data else {})
    return id_map, hl_map, event_map


def build_on_this_day(years_data: dict[str, dict]) -> dict:
    """Choose 3 vivid past-year demo events so On this day always shows memories on every calendar date."""
    picked = []
    for yr, ago in (('2025', 1), ('2023', 3), ('2021', 5)):
        events = (years_data.get(yr) or {}).get('events', [])
        chosen = next((e for e in events if e.get('kind') == 'trip' and e.get('photos')), None) or (events[0] if events else None)
        if chosen:
            ev_copy = {k: v for k, v in chosen.items() if k != 'hiddenPhotos'}
            ev_copy['yearsAgo'] = ago
            picked.append(ev_copy)
    return {'date': '2026-12-26', 'near': False, 'events': picked}


def export_demo(out_dir: Path, *, family: Path | None = None, full: bool = True,
                photos_dirs: list[Path] | None = None) -> dict:
    """Build the local demo album and export a deterministic static folder to `out_dir`."""
    sys.path.insert(0, str(ALBUM))
    import local_album

    out_dir = Path(out_dir).resolve()
    if out_dir.exists():
        shutil.rmtree(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(prefix='ourdays-export-demo-', ignore_cleanup_errors=True) as tmp_str:
        work = Path(tmp_str)
        use_csv = bool(photos_dirs)
        server, facts = local_album.build(work / 'album', family=family, port=0, empty=use_csv, full=full and not use_csv)
        csv_imported = import_csv_photos_dirs(server, photos_dirs) if use_csv else 0
        # Wait for background processing (stacks, automatic covers) to settle before reading API responses.
        def processing_idle():
            try:
                with closing(server.uploads.connect()) as db:
                    n = db.execute("SELECT count(*) FROM processing_tasks WHERE state IN ('queued','running')").fetchone()[0]
                    return n == 0
            except sqlite3.OperationalError:
                return True
        local_album.wait(processing_idle, 'background processing', seconds=30)
        extras = seed_demo_extras(server, work)

        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            base = facts['address']
            library = http_get_json(base, '/api/library')
            settings_json = http_get_json(base, '/api/settings')
            settings_js = http_get_bytes(base, '/api/settings.js')
            trips_raw = http_get_json(base, '/api/library/trips')
            highlights_list_raw = http_get_json(base, '/api/highlights?watch=1')
            favourites_raw = http_get_json(base, '/api/favourites')
            years_data: dict[str, dict] = {}
            for y in library.get('years', []):
                years_data[str(y['year'])] = http_get_json(base, y['url'])
            highlights_full_raw: dict[str, dict] = {}
            for h in highlights_list_raw.get('highlights', []):
                highlights_full_raw[h['id']] = http_get_json(base, '/api/highlights/' + quote(h['id'], safe=''))

            # Admin numbers snapshot (step 1: saves admin numbers for future step 4).
            login_req = urllib.request.Request(
                base + '/api/admin/login',
                data=json.dumps({'name': facts['admin'], 'password': facts['password']}).encode('utf-8'),
                headers={'Content-Type': 'application/json'},
            )
            with urllib.request.urlopen(login_req, timeout=15) as resp:
                cookie = resp.headers.get('Set-Cookie', '').split(';', 1)[0]
            admin_hdr = {'Cookie': cookie} if cookie else {}
            admin_inbox = http_get_json(base, '/api/admin/inbox', headers=admin_hdr)

            # Canonicalize all upload/stack/highlight/event IDs and export referenced media once.
            id_map, hl_map, event_map = canonicalize_demo(
                years_data, {}, highlights_list_raw, highlights_full_raw, favourites_raw, base, out_dir
            )

            # Helper applying the exact same canonical mapping to trips, highlights, favourites, and library.
            def canon(obj):
                if isinstance(obj, str):
                    m = re.fullmatch(r'/api/upload-media/([a-f0-9]{32})/(thumb|preview|full|play)', obj)
                    if m and m.group(1) in id_map:
                        slug = id_map[m.group(1)]
                        return f'./media/{slug}.mp4' if m.group(2) == 'play' else f'./media/{slug}-{m.group(2)}.jpg'
                    m2 = re.fullmatch(r'upload-([a-f0-9]{32})', obj)
                    if m2 and m2.group(1) in id_map:
                        return f'upload-{id_map[m2.group(1)]}'
                    if obj in event_map:
                        return event_map[obj]
                    if obj in hl_map:
                        return hl_map[obj]
                    if obj == TRACK_ID:
                        return 'demo-track-1'
                    return obj
                if isinstance(obj, list):
                    return [canon(x) for x in obj]
                if isinstance(obj, dict):
                    out = {}
                    for k, v in obj.items():
                        nk = canon(k) if isinstance(k, str) else k
                        if k in ('createdAt', 'updatedAt', 'approvedAt', 'renderedAt', 'at') and isinstance(v, str) and 'T' in v:
                            out[nk] = FIXED_STAMP
                        elif k == 'watch' and isinstance(v, str):
                            out[nk] = 'demo-watch-1'
                        else:
                            out[nk] = canon(v)
                    return out
                return obj

            trips_clean = canon(trips_raw)
            # Reuse canonicalized stack IDs from years_data inside trips_clean so stack buttons match identically.
            stacks_by_event = {
                ev['id']: ev.get('stacks')
                for yobj in years_data.values()
                for ev in yobj.get('events', [])
                if ev.get('stacks')
            }
            for ev in trips_clean.get('events', []):
                if ev.get('id') in stacks_by_event:
                    ev['stacks'] = stacks_by_event[ev['id']]

            hl_list_clean = canon(highlights_list_raw)
            hl_full_clean = {hl_map[old_id]: canon(val) for old_id, val in highlights_full_raw.items()}
            fav_clean = canon(favourites_raw)
            otd_clean = build_on_this_day(years_data)
            edits_clean = {'edits': {}, 'photoRemoval': False, 'eventRemoval': False, 'downloads': False}
            library_clean = {k: v for k, v in library.items() if k != 'uploads'}

            # Write API JSON & JS files.
            api_dir = out_dir / 'api'
            write_bytes(api_dir / 'library.json', dump_json(library_clean))
            write_bytes(api_dir / 'trips.json', dump_json(trips_clean))
            write_bytes(api_dir / 'settings.json', dump_json(settings_json))
            write_bytes(api_dir / 'settings.js', settings_js)
            write_bytes(api_dir / 'album-edits.json', dump_json(edits_clean))
            write_bytes(api_dir / 'favourites.json', dump_json(fav_clean))
            write_bytes(api_dir / 'on-this-day.json', dump_json(otd_clean))
            write_bytes(api_dir / 'highlights.json', dump_json(hl_list_clean))
            write_bytes(api_dir / 'admin-numbers.json', dump_json({
                'totalPhotos': library_clean.get('totalPhotos', 0),
                'totalEvents': library_clean.get('totalEvents', 0),
                'years': len(library_clean.get('years', [])),
                'inbox': admin_inbox,
            }))
            for yr, yobj in years_data.items():
                write_bytes(api_dir / 'years' / f'{yr}.json', dump_json(yobj))
            for show_id, show_obj in hl_full_clean.items():
                write_bytes(api_dir / 'highlights' / f'{show_id}.json', dump_json(show_obj))
                audio_path = api_dir / 'highlights' / show_id / 'audio' / f'demo-track-1.{extras["audio_ext"]}'
                write_bytes(audio_path, extras['music_bytes'])

            # Copy built assets referenced by the exported HTML pages (byte-for-byte unchanged) + world.json.
            web_dir = work / 'album/web'
            shutil.copy2(DEMO_LAYER, out_dir / 'demo-layer.js')
            world_src = web_dir / 'world.json' if (web_dir / 'world.json').is_file() else ALBUM / 'dist/world.json'
            shutil.copy2(world_src, out_dir / 'world.json')
            referenced_assets: set[str] = set()
            index_assets: set[str] = set()
            for html_name in ('index.html', 'uk.html', 'tv.html'):
                src_html = (web_dir / html_name if (web_dir / html_name).is_file() else ALBUM / 'dist' / html_name)
                rewritten = rewrite_html(src_html.read_text(encoding='utf-8'), extras['audio_ext'])
                (out_dir / html_name).write_text(rewritten, encoding='utf-8')
                found = set(ASSET_REF_RE.findall(rewritten))
                referenced_assets |= found
                if html_name == 'index.html':
                    index_assets = found
            for rel_asset in sorted(referenced_assets):
                src_file = web_dir / rel_asset
                if src_file.is_file():
                    dest_file = out_dir / rel_asset
                    dest_file.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(src_file, dest_file)
        finally:
            server.shutdown()
            server.server_close()
            server.uploads.close()

    total_bytes = sum(p.stat().st_size for p in out_dir.rglob('*') if p.is_file())
    first_screen_files = [
        out_dir / 'index.html', out_dir / 'demo-layer.js',
        out_dir / 'api/settings.js', out_dir / 'api/library.json', out_dir / 'api/album-edits.json',
        out_dir / 'api/favourites.json', out_dir / 'api/highlights.json', out_dir / 'api/on-this-day.json',
        *[out_dir / a for a in index_assets],
    ]
    latest_year = str(library_clean['years'][0]['year']) if library_clean.get('years') else ''
    if latest_year:
        first_screen_files.append(out_dir / 'api/years' / f'{latest_year}.json')
        for ev in years_data[latest_year].get('events', []):
            if ev.get('photos'):
                t = ev['photos'][0].get('thumb', '')
                if t.startswith('./'):
                    first_screen_files.append(out_dir / t[2:])
    first_screen_bytes = sum(p.stat().st_size for p in set(first_screen_files) if p.is_file())
    return {
        'out': str(out_dir),
        'files': sum(1 for p in out_dir.rglob('*') if p.is_file()),
        'totalBytes': total_bytes,
        'firstScreenBytes': first_screen_bytes,
        'photos': library_clean.get('totalPhotos', 0),
        'events': library_clean.get('totalEvents', 0),
        'years': len(library_clean.get('years', [])),
        'videoSeeded': extras['video_seeded'],
        'audioExt': extras['audio_ext'],
        'csvImported': csv_imported,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description='Export a static Our Days demo folder (no server needed).')
    parser.add_argument('--out', required=True, help='Destination folder for the exported static demo')
    parser.add_argument('--family', default=None, help='Optional family settings JSON file')
    parser.add_argument('--photos-dir', action='append', default=[], help='Folder containing photos.csv (or part-* subdirs); keeps photos out of main')
    parser.add_argument('--short', action='store_true', help='Use only the short starting set (faster, for tests)')
    args = parser.parse_args(argv)
    photos_dirs = [Path(p) for p in args.photos_dir] if args.photos_dir else None
    summary = export_demo(
        Path(args.out), family=Path(args.family) if args.family else None,
        full=not args.short, photos_dirs=photos_dirs,
    )
    print(json.dumps(summary, indent=2, sort_keys=True))
    if summary['firstScreenBytes'] > 1_500_000:
        print(f'ERROR: first screen {summary["firstScreenBytes"]} B exceeds 1.5 MB limit', file=sys.stderr)
        return 1
    if summary['totalBytes'] > 60_000_000:
        print(f'ERROR: total folder {summary["totalBytes"]} B exceeds 60 MB limit', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
