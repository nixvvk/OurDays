#!/usr/bin/env python3
"""Export a self-contained static Our Days demo folder (plain files, no server needed).

Runs the real local album (`album/local_album.py`) with the invented demo family, seeds one short
demo video, one approved highlight with gentle music, waiting Sort imports photos, and starter
favourites, then saves every API response and referenced media file into one deterministic folder.

    python3 scripts/export-demo.py --out ./demo-out
    python3 scripts/export-demo.py --photos-dir /path/to/demo/part-0 --out ./demo-out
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
DEMO_ADMIN_LAYER = Path(__file__).resolve().parent / 'demo_admin_layer.js'

VIDEO_ID = '5' * 32
TRACK_ID = 'a' * 32
FIXED_STAMP = '2026-12-26T12:00:00Z'
MAX_PHOTO_WIDTH = 1600

HTML_REWRITE_RE = re.compile(r'((?:src|href)=["\'])/(?!/)([^"\']*)')
ASSET_REF_RE = re.compile(r'(?:src|href)=["\']\./(assets/[^"\'?#]+)["\']')

# City-center coordinates (2-decimal precision, matching demo_photos.py) for CSV-supplied demo photos.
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

CITY_UK = {
    'cascais': 'Кашкайш', 'sintra': 'Сінтра', 'porto': 'Порту', 'lisbon': 'Лісабон',
    'chamonix': 'Шамоні', 'annecy': 'Ансі', 'bordeaux': 'Бордо', 'amsterdam': 'Амстердам',
    'edinburgh': 'Единбург', 'london': 'Лондон', 'bristol': 'Брістоль', 'rome': 'Рим',
    'innsbruck': 'Інсбрук', 'lucerne': 'Люцерн', 'bergen': 'Берген', 'chania': 'Ханья',
    'marrakesh': 'Марракеш',
}


def dump_json(obj) -> bytes:
    return json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(',', ':')).encode('utf-8')


def write_bytes(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)


def generate_music_wav(seconds: float = 20.0, rate: int = 22050) -> bytes:
    """Synthesize a gentle deterministic acoustic chord progression (pure stdlib math)."""
    chords = (
        (261.63, 329.63, 392.00, 523.25),
        (220.00, 261.63, 329.63, 440.00),
        (174.61, 220.00, 261.63, 349.23),
        (196.00, 246.94, 293.66, 392.00),
    )
    total = int(seconds * rate)
    bar_samples = total // len(chords)
    samples = bytearray()
    for i in range(total):
        t = i / rate
        bar = min(len(chords) - 1, i // bar_samples)
        pos = (i % bar_samples) / bar_samples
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
    """Create a deterministic ~4s 640x360 H.264 MP4 clip and its poster JPEGs."""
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


def seed_waiting_held_photos(server) -> None:
    """Seed two guessed-date photos into Sort imports so the Admin demo has waiting items to decide on."""
    from PIL import Image, ImageDraw
    import local_album
    from hosting import uploads

    store = server.uploads
    members = server.store.site_settings()['members']
    first_member = members[0]['id'] if members else 'anna'
    bid = store.create_import({'source': 'local-album', 'library': 'demo-waiting'})['id']
    specs = (
        ('demo-wait-1', (78, 138, 186), (234, 198, 86), '2026-09-12T11:30:00'),
        ('demo-wait-2', (168, 122, 88), (82, 168, 124), '2026-09-14T16:45:00'),
    )
    for cid, bg, fg, ftime in specs:
        im = Image.new('RGB', (640, 420), bg)
        d = ImageDraw.Draw(im)
        d.ellipse((460, 40, 560, 140), fill=(252, 232, 164))
        d.rectangle((0, 260, 640, 420), fill=fg)
        buf = io.BytesIO()
        im.save(buf, 'JPEG', quality=86)
        raw = buf.getvalue()
        hints = {**uploads.clean_hints(cid, FIXED_STAMP), 'fileTime': ftime}
        store.receive(bid, cid, cid + '.jpg', io.BytesIO(raw), len(raw), hints)
    local_album.wait(
        lambda: not any(f['status'] in ('queued', 'processing') for f in store.batch(bid)['files']),
        'demo waiting photos',
    )
    server.admin.import_finish(bid, {
        'photos': [{'id': cid, 'members': [first_member], 'pet': False} for cid, *_ in specs],
    })


def seed_demo_extras(server, work: Path) -> dict:
    """Seed one short video, one approved highlight with music, waiting Sort imports photos, and starter favourites."""
    from hosting import highlights
    store = server.uploads
    extras = {'audio_ext': 'm4a', 'track_id': TRACK_ID, 'video_seeded': False}

    # 1. Seed one short playable video into a 2026 trip event.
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
                members = server.store.site_settings()['members']
                vid_people = [m['name'].get('en') or m['id'] for m in members[:2]]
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
                    'people': vid_people,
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
                    (VIDEO_ID, batch_id, 'demo-clip-1', 'seaside-clip.mp4',
                     hashlib.sha256(mp4_bytes).hexdigest(), len(mp4_bytes), len(mp4_bytes),
                     'published', json.dumps({'made': 1, 'seconds': seconds}), FIXED_STAMP, 0.0),
                )
                extras['video_seeded'] = True
        store.rebuild_index()

    # 2. Seed waiting photos for Sort imports in the Admin demo.
    seed_waiting_held_photos(server)

    # 3. Seed gentle original music track and create + approve one family highlight with year cards.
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
    all_ids = [m['id'] for m in server.store.site_settings()['members'] if m.get('kind') != 'pet']
    created = highlights.create(server.admin, {
        'people': all_ids,
        'minutes': 1,
        'yearCards': True,
        'ageCaptions': False,
        'tracks': [TRACK_ID],
        'title': 'Best moments · 2018–2026',
        'titleUk': 'Найкращі миті · 2018–2026',
    })
    approved = highlights.approve(server.admin, created['id'], {'revision': created['revision']})
    extras['highlight_id'] = approved['id']

    # 4. Seed 3 starter favourites deterministically so the Favourites chip has items immediately.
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


def rewrite_html(raw: str, audio_ext: str, *, is_admin: bool = False) -> str:
    """Adjust copied HTML in the exported demo folder to load demo-layer.js (and demo-admin-layer.js on Admin)."""
    out = HTML_REWRITE_RE.sub(lambda m: f'{m.group(1)}./{m.group(2)}', raw)
    icon = (
        '<link rel="icon" href="data:image/svg+xml,'
        '%3Csvg xmlns=%27http://www.w3.org/2000/svg%27 viewBox=%270 0 32 32%27%3E'
        '%3Crect width=%2732%27 height=%2732%27 rx=%278%27 fill=%27%23213b32%27/%3E'
        '%3Ctext x=%2716%27 y=%2722%27 text-anchor=%27middle%27 fill=%27%23fff%27 font-size=%2717%27 font-family=%27Georgia,serif%27%3Eo.%3C/text%3E%3C/svg%3E">'
    )
    admin_script = '<script src="./demo-admin-layer.js"></script>' if is_admin else ''
    inject = (
        icon +
        f'<script>window.__demoAudioMap={{"demo-track-1":".{audio_ext}"}};</script>'
        '<script src="./demo-layer.js"></script>' + admin_script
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
    ordered_ids = [m['id'] for m in members if m.get('kind') != 'pet']
    for m in members:
        mid = m['id']
        by_alias[mid.lower()] = mid
        for v in (m.get('name') or {}).values():
            if v:
                by_alias[str(v).strip().lower()] = mid
        for a in (m.get('aliases') or []):
            if a:
                by_alias[str(a).strip().lower()] = mid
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


def _csv_event_title(city: str, country: str, place: str) -> tuple[str, str, str]:
    """Build a natural person-style event title (EN & UK) and place string from photos.csv."""
    low_place = place.lower()
    low_city = city.lower()
    place_line = ', '.join(part for part in (city, country) if part)
    if 'grandma' in low_place and 'garden' in low_place:
        return "Grandma's garden", 'Бабусин сад', place_line
    if city:
        return city, CITY_UK.get(low_city, city), place_line
    return place or country or 'Family day', place or country or 'Сімейний день', place_line


def import_csv_photos_dirs(server, photos_dirs: list[Path]) -> int:
    """Import AI-generated demo photos from folders containing photos.csv (resizing <= 1600 px).

    Skips `00-character-sheet.*`. Reads date, city, country, place, people from photos.csv,
    injects EXIF DateTimeOriginal + city GPS coordinates, and gives each event a natural title
    from photos.csv (e.g. 'Cascais', 'Chamonix', "Grandma's garden").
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
    day_titles: dict[str, tuple[str, str, str]] = {}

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
                is_dup = 'dup' in fname.lower() or 'near-duplicate' in (row.get('notes') or '').lower()
                if is_dup and seq > 0:
                    when = f'{day}T14:00:{min(59, seq * 3):02d}'
                else:
                    when = f'{day}T{10 + (seq % 9):02d}:{(seq * 15) % 60:02d}:00'
                city = (row.get('city') or '').strip()
                country = (row.get('country') or '').strip()
                place = (row.get('place') or '').strip()
                day_titles.setdefault(day, _csv_event_title(city, country, place))
                coords = CITY_COORDS.get((city.lower(), country.lower()))
                with Image.open(img_path) as im:
                    im = ImageOps.exif_transpose(im).convert('RGB')
                    if im.width > MAX_PHOTO_WIDTH:
                        im = im.resize(
                            (MAX_PHOTO_WIDTH, round(im.height * MAX_PHOTO_WIDTH / im.width)),
                            Image.Resampling.LANCZOS,
                        )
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

    # Apply natural person-style titles from photos.csv (e.g. "Cascais", "Chamonix", "Grandma's garden").
    with closing(store.connect()) as db, db:
        for ev_id, raw_ev in db.execute('SELECT id, payload FROM upload_events').fetchall():
            ev = json.loads(raw_ev)
            start_day = str(ev.get('start') or '')[:10]
            end_day = str(ev.get('end') or '')[:10]
            chosen = day_titles.get(start_day) or day_titles.get(end_day)
            if not chosen:
                for p in ev.get('photos', []):
                    d = str(p.get('date') or '')[:10]
                    if d in day_titles:
                        chosen = day_titles[d]
                        break
            if chosen:
                title_en, title_uk, place_line = chosen
                ev['title'] = title_en
                ev['titleUk'] = title_uk
                ev['titleSource'] = 'auto'
                if place_line:
                    ev['place'] = place_line
                db.execute('UPDATE upload_events SET payload=? WHERE id=?', (json.dumps(ev), ev_id))
    store.rebuild_index()
    return len(imported)


def configure_demo_family(server, use_csv: bool) -> None:
    """Set the demo album caption to Lia's family album (EN/UK) and tidy demo member groups."""
    server.admin.save_settings({
        'caption': {'en': "Lia's family album", 'uk': 'Альбом родини Лії'},
    })
    cur = server.admin.members()
    members = [dict(m) for m in cur.get('members', [])]
    if use_csv:
        # Align member names to the site & photos.csv story (Mum, Dad, Lia, Grandma, Grandpa, and family dog).
        demo_members = [
            {'id': 'anna', 'group': 'family', 'name': {'en': 'Mum', 'uk': 'Мама'}, 'aliases': ['Anna', 'Mum']},
            {'id': 'ben', 'group': 'family', 'name': {'en': 'Dad', 'uk': 'Тато'}, 'aliases': ['Ben', 'Dad']},
            {'id': 'mia', 'group': 'family', 'name': {'en': 'Lia', 'uk': 'Лія'}, 'aliases': ['Lia', 'Mia']},
            {'id': 'leo', 'group': 'relatives', 'name': {'en': 'Grandma', 'uk': 'Бабуся'}, 'aliases': ['Grandma']},
            {'id': 'zoe', 'group': 'relatives', 'name': {'en': 'Grandpa', 'uk': 'Дідусь'}, 'aliases': ['Grandpa']},
            {'id': 'rex', 'kind': 'pet', 'group': 'pets', 'name': {'en': 'Rex', 'uk': 'Рекс'}},
        ]
        server.admin.save_members(demo_members, revision=cur.get('revision'))
    else:
        if len(members) >= 4:
            members[3]['group'] = 'relatives'
        if len(members) >= 5:
            members[4]['group'] = 'relatives'
        if not any(m.get('kind') == 'pet' for m in members):
            members.append({'id': 'rex', 'kind': 'pet', 'group': 'pets', 'name': {'en': 'Rex', 'uk': 'Рекс'}})
        server.admin.save_members(members, revision=cur.get('revision'))


def sanitize_ready(ready_raw: dict) -> dict:
    """Remove host-specific disk sizes and force HTTPS ready=done so the demo looks clean & deterministic."""
    points = []
    for p in (ready_raw or {}).get('points', []):
        if not isinstance(p, dict):
            continue
        item = dict(p)
        if item.get('id') == 'space':
            item['state'] = 'done'
            item['free'] = 250_000_000_000
        elif item.get('id') == 'secure':
            item['state'] = 'done'
        elif item.get('id') == 'backupDisk':
            item['state'] = 'done'
        points.append(item)
    return {'points': points}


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
        doc_check = lambda path: {'suspected': 'paper' in Path(path).stem.lower(), 'reason': 'document'}
        server, facts = local_album.build(
            work / 'album', family=family, port=0, empty=use_csv,
            full=full and not use_csv, document_check=doc_check,
        )
        if family is None:
            configure_demo_family(server, use_csv)
        csv_imported = import_csv_photos_dirs(server, photos_dirs) if use_csv else 0

        def processing_idle():
            try:
                with closing(server.uploads.connect()) as db:
                    n = db.execute("SELECT count(*) FROM processing_tasks WHERE state IN ('queued','running')").fetchone()[0]
                    return n == 0
            except sqlite3.OperationalError:
                return True
        local_album.wait(processing_idle, 'background processing', seconds=30)
        extras = seed_demo_extras(server, work)
        local_album.wait(processing_idle, 'post-seed processing', seconds=30)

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

            # Admin API snapshots for Step 4.
            login_req = urllib.request.Request(
                base + '/api/admin/login',
                data=json.dumps({'name': facts['admin'], 'password': facts['password']}).encode('utf-8'),
                headers={'Content-Type': 'application/json'},
            )
            with urllib.request.urlopen(login_req, timeout=15) as resp:
                cookie = resp.headers.get('Set-Cookie', '').split(';', 1)[0]
            admin_hdr = {'Cookie': cookie} if cookie else {}

            def admin_get(path, default):
                try:
                    return http_get_json(base, path, headers=admin_hdr)
                except Exception:
                    return default

            admin_inbox = admin_get('/api/admin/inbox', {'review': 0, 'held': {'copy': 0, 'frame': 0, 'unsure': 0}, 'total': 0})
            admin_held = admin_get('/api/admin/held?category=all&limit=24', {'available': True, 'unsure': []})
            admin_members = admin_get('/api/admin/members', {'languages': ['en', 'uk'], 'sourceLanguage': 'en', 'revision': 'demo-rev-1', 'members': []})
            admin_people = admin_get('/api/admin/people', {'available': False})
            admin_pets = admin_get('/api/admin/pets', {'revision': 'demo-1', 'photos': {}, 'pets': [], 'unavailable': {}, 'imports': [], 'groups': []})
            admin_rec_people = admin_get('/api/admin/recognition/results?kind=people', {'revision': 'demo-1', 'scan': {'state': 'done', 'done': 0, 'total': 0, 'finished': True, 'job': ''}, 'members': [], 'folds': {}})
            admin_rec_pets = admin_get('/api/admin/recognition/results?kind=pets', {'revision': 'demo-1', 'scan': {'state': 'done', 'done': 0, 'total': 0, 'finished': True, 'job': ''}, 'members': [], 'folds': {}})
            admin_training = admin_get('/api/admin/training', {'jobs': [], 'modules': []})
            admin_review = admin_get('/api/admin/review', {'kinds': {'document': {'total': 0, 'items': []}, 'sensitive': {'total': 0, 'items': []}}, 'page': 120})
            admin_settings = admin_get('/api/admin/settings', {'site': settings_json.get('site', {}), 'base': {}})
            if isinstance(admin_settings.get('base'), dict) and isinstance(settings_json.get('site'), dict):
                admin_settings['base']['caption'] = dict(settings_json['site'].get('caption', {}))
            admin_ready = sanitize_ready(admin_get('/api/admin/ready', {'points': []}))
            admin_homes = admin_get('/api/admin/homes', {'homes': [], 'grouping': {}})
            admin_counts = admin_get('/api/admin/photo-counts', {'total': library.get('totalPhotos', 0), 'breakdown': []})

            # Canonicalize all upload/held/event/stack/highlight IDs and export referenced media once.
            media_cache: dict[str, bytes] = {}

            def fetch_media(url: str, hdr: dict | None = None) -> bytes:
                if url not in media_cache:
                    media_cache[url] = http_get_bytes(base, url, headers=hdr)
                return media_cache[url]

            seen_uploads: dict[str, tuple[str, str, str, bool]] = {}
            for yr in sorted(years_data.keys()):
                for ev in years_data[yr].get('events', []):
                    ev_id = ev.get('id', '')
                    for p in ev.get('photos', []):
                        m = re.fullmatch(r'upload-([a-f0-9]{32})', str(p.get('id', '')))
                        if not m or m.group(1) in seen_uploads:
                            continue
                        tok = m.group(1)
                        full_url = p.get('src') or f'/api/upload-media/{tok}/full'
                        digest = hashlib.sha256(fetch_media(full_url)).hexdigest()[:12]
                        seen_uploads[tok] = (str(p.get('date') or ''), ev_id, digest, p.get('media') == 'video')

            photo_tokens = sorted([t for t, info in seen_uploads.items() if not info[3]], key=lambda t: seen_uploads[t])
            video_tokens = sorted([t for t, info in seen_uploads.items() if info[3]], key=lambda t: seen_uploads[t])
            id_map: dict[str, str] = {}
            for i, tok in enumerate(photo_tokens, 1):
                id_map[tok] = f'p{i:03d}'
            for i, tok in enumerate(video_tokens, 1):
                id_map[tok] = f'v{i:03d}'

            media_dir = out_dir / 'media'
            media_dir.mkdir(parents=True, exist_ok=True)
            for tok, slug in id_map.items():
                is_vid = seen_uploads[tok][3]
                for sz in ('thumb', 'preview', 'full'):
                    write_bytes(media_dir / f'{slug}-{sz}.jpg', fetch_media(f'/api/upload-media/{tok}/{sz}'))
                if is_vid:
                    write_bytes(media_dir / f'{slug}.mp4', fetch_media(f'/api/upload-media/{tok}/play'))

            # Export waiting held media deterministically as h001, h002, ...
            held_map: dict[str, str] = {}
            held_items = list(admin_held.get('unsure') or [])
            held_keys = []
            for item in held_items:
                hid = str(item.get('id') or '')
                if not hid:
                    continue
                full_url = item.get('full') or f'/api/admin/held-media/{hid}/full'
                digest = hashlib.sha256(fetch_media(full_url, admin_hdr)).hexdigest()[:12]
                held_keys.append((str(item.get('date') or ''), str(item.get('category') or ''), digest, hid))
            for idx, (_, _, _, hid) in enumerate(sorted(held_keys), 1):
                slug = f'h{idx:03d}'
                held_map[hid] = slug
                for sz in ('thumb', 'preview', 'full'):
                    write_bytes(media_dir / f'{slug}-{sz}.jpg', fetch_media(f'/api/admin/held-media/{hid}/{sz}', admin_hdr))

            # Deterministic event, stack, and highlight IDs.
            event_map: dict[str, str] = {}
            ev_n = 0
            for yr in sorted(years_data.keys()):
                for ev in sorted(years_data[yr].get('events', []), key=lambda e: (str(e.get('start') or ''), str(e.get('title') or ''))):
                    old_eid = ev.get('id')
                    if isinstance(old_eid, str) and old_eid not in event_map:
                        ev_n += 1
                        stem = re.sub(r'-[a-f0-9]{8}$', '', old_eid)
                        event_map[old_eid] = f'{stem}-{ev_n:03d}' if stem != old_eid else old_eid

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

            hl_map: dict[str, str] = {h['id']: f'demo-show-{i}' for i, h in enumerate(highlights_list_raw.get('highlights', []), 1)}

            def canon(obj):
                if isinstance(obj, str):
                    m = re.fullmatch(r'/api/upload-media/([a-f0-9]{32})/(thumb|preview|full|play)', obj)
                    if m and m.group(1) in id_map:
                        slug = id_map[m.group(1)]
                        return f'./media/{slug}.mp4' if m.group(2) == 'play' else f'./media/{slug}-{m.group(2)}.jpg'
                    mh = re.fullmatch(r'/api/admin/held-media/([^/]+)/(thumb|preview|full)', obj)
                    if mh and mh.group(1) in held_map:
                        return f'./media/{held_map[mh.group(1)]}-{mh.group(2)}.jpg'
                    m2 = re.fullmatch(r'upload-([a-f0-9]{32})', obj)
                    if m2 and m2.group(1) in id_map:
                        return f'upload-{id_map[m2.group(1)]}'
                    if obj in held_map:
                        return held_map[obj]
                    if obj in event_map:
                        return event_map[obj]
                    if obj in hl_map:
                        return hl_map[obj]
                    if obj == TRACK_ID:
                        return 'demo-track-1'
                    if obj in stack_map:
                        return stack_map[obj]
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
                        elif k in ('ticket', 'revision') and isinstance(v, str) and len(v) >= 16:
                            out[nk] = f'demo-{k}-1'
                        elif k == 'batch' and isinstance(v, str) and (re.fullmatch(r'[a-f0-9]{32}', v) or v.startswith('held-')):
                            out[nk] = 'demo-batch-1'
                        else:
                            out[nk] = canon(v)
                    return out
                return obj

            years_clean = {yr: canon(yobj) for yr, yobj in years_data.items()}
            trips_clean = canon(trips_raw)
            hl_list_clean = canon(highlights_list_raw)
            hl_full_clean = {hl_map[old_id]: canon(val) for old_id, val in highlights_full_raw.items()}
            fav_clean = canon(favourites_raw)
            edits_clean = {'edits': {}, 'photoRemoval': False, 'eventRemoval': False, 'downloads': False}
            library_clean = {k: v for k, v in library.items() if k != 'uploads'}

            # Real On this day event index (all exported events with exact-day photos, stripped of hiddenPhotos).
            otd_events = []
            for yr in sorted(years_clean.keys(), reverse=True):
                for ev in years_clean[yr].get('events', []):
                    if ev.get('deleted') or ev.get('shortTrip'):
                        continue
                    otd_events.append({k: v for k, v in ev.items() if k != 'hiddenPhotos'})

            # Build clean deterministic recent imports for Overview (using demo member names).
            m_list = admin_members.get('members', [])
            sender_0 = {'id': m_list[0]['id'], 'name': m_list[0]['name']} if len(m_list) > 0 else None
            sender_1 = {'id': m_list[1]['id'], 'name': m_list[1]['name']} if len(m_list) > 1 else None
            demo_imports = {
                'imports': [
                    {'batch': 'demo-batch-1', 'created': '2026-12-24T16:20:00Z', 'sender': sender_0, 'photos': max(1, library_clean.get('totalPhotos', 6) - 4), 'videos': 1 if extras['video_seeded'] else 0, 'undo': None},
                    {'batch': 'demo-batch-2', 'created': '2026-11-18T11:05:00Z', 'sender': sender_1, 'photos': 4, 'undo': None},
                ],
                'total': 2, 'hasMore': False, 'nextOffset': 2,
            }
            demo_backup = {
                'folder': '', 'otherCopy': True, 'running': False, 'startedAt': None,
                'stalled': False, 'progress': None, 'sameDisk': False, 'everyHours': 24,
                'last': {'ok': True, 'at': FIXED_STAMP},
            }

            # Write public API JSON & JS files.
            api_dir = out_dir / 'api'
            write_bytes(api_dir / 'library.json', dump_json(library_clean))
            write_bytes(api_dir / 'trips.json', dump_json(trips_clean))
            write_bytes(api_dir / 'settings.json', dump_json(settings_json))
            write_bytes(api_dir / 'settings.js', settings_js)
            write_bytes(api_dir / 'album-edits.json', dump_json(edits_clean))
            write_bytes(api_dir / 'favourites.json', dump_json(fav_clean))
            write_bytes(api_dir / 'on-this-day-events.json', dump_json(otd_events))
            write_bytes(api_dir / 'highlights.json', dump_json(hl_list_clean))
            for yr, yobj in years_clean.items():
                write_bytes(api_dir / 'years' / f'{yr}.json', dump_json(yobj))
            for show_id, show_obj in hl_full_clean.items():
                write_bytes(api_dir / 'highlights' / f'{show_id}.json', dump_json(show_obj))
                audio_path = api_dir / 'highlights' / show_id / 'audio' / f'demo-track-1.{extras["audio_ext"]}'
                write_bytes(audio_path, extras['music_bytes'])

            # Write Admin demo API snapshots under api/admin/.
            adm_dir = api_dir / 'admin'
            admin_held_clean = canon(admin_held)
            if isinstance(admin_held_clean.get('unsure'), list):
                admin_held_clean['unsure'].sort(key=lambda x: str(x.get('id') or ''))
            write_bytes(adm_dir / 'inbox.json', dump_json(canon(admin_inbox)))
            write_bytes(adm_dir / 'held.json', dump_json(admin_held_clean))
            write_bytes(adm_dir / 'members.json', dump_json(canon(admin_members)))
            write_bytes(adm_dir / 'people.json', dump_json(canon(admin_people)))
            write_bytes(adm_dir / 'pets.json', dump_json(canon(admin_pets)))
            write_bytes(adm_dir / 'recognition-people.json', dump_json(canon(admin_rec_people)))
            write_bytes(adm_dir / 'recognition-pets.json', dump_json(canon(admin_rec_pets)))
            write_bytes(adm_dir / 'training.json', dump_json(canon(admin_training)))
            write_bytes(adm_dir / 'review.json', dump_json(canon(admin_review)))
            write_bytes(adm_dir / 'settings.json', dump_json(canon(admin_settings)))
            write_bytes(adm_dir / 'imports.json', dump_json(demo_imports))
            write_bytes(adm_dir / 'backup.json', dump_json(demo_backup))
            write_bytes(adm_dir / 'ready.json', dump_json(admin_ready))
            write_bytes(adm_dir / 'unreadable.json', dump_json({'items': []}))
            write_bytes(adm_dir / 'homes.json', dump_json(canon(admin_homes)))
            write_bytes(adm_dir / 'photo-counts.json', dump_json(canon(admin_counts)))

            # Copy built assets referenced by all exported HTML pages + world.json.
            web_dir = work / 'album/web'
            shutil.copy2(DEMO_LAYER, out_dir / 'demo-layer.js')
            shutil.copy2(DEMO_ADMIN_LAYER, out_dir / 'demo-admin-layer.js')
            world_src = web_dir / 'world.json' if (web_dir / 'world.json').is_file() else ALBUM / 'dist/world.json'
            shutil.copy2(world_src, out_dir / 'world.json')
            for extra_static in ('favicon.svg', 'icon.png'):
                src_extra = web_dir / extra_static if (web_dir / extra_static).is_file() else ALBUM / 'dist' / extra_static
                if src_extra.is_file():
                    shutil.copy2(src_extra, out_dir / extra_static)
            referenced_assets: set[str] = set()
            index_assets: set[str] = set()
            for html_name in ('index.html', 'uk.html', 'tv.html', 'admin.html', 'admin-uk.html'):
                src_html = (web_dir / html_name if (web_dir / html_name).is_file() else ALBUM / 'dist' / html_name)
                rewritten = rewrite_html(
                    src_html.read_text(encoding='utf-8'), extras['audio_ext'],
                    is_admin=html_name.startswith('admin'),
                )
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
        out_dir / 'api/favourites.json', out_dir / 'api/highlights.json', out_dir / 'api/on-this-day-events.json',
        *[out_dir / a for a in index_assets],
    ]
    latest_year = str(library_clean['years'][0]['year']) if library_clean.get('years') else ''
    if latest_year:
        first_screen_files.append(out_dir / 'api/years' / f'{latest_year}.json')
        for ev in years_clean[latest_year].get('events', []):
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
        'waitingHeld': len(admin_held_clean.get('unsure', [])),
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
