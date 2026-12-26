"""Media, character-sheet family config, CSV photo import, and Sort-imports waiting photo helpers for `export-demo.py`."""
from __future__ import annotations

from contextlib import closing
import csv
import io
import json
import math
from pathlib import Path
import re
import shutil
import struct
import subprocess
import wave

FIXED_STAMP = '2026-12-26T12:00:00Z'
MAX_PHOTO_WIDTH = 1600

# Character-sheet demo family (Lia, Mum, Dad, Grandma, and Dog) — no legacy example names anywhere.
DEMO_FAMILY_CONFIG = {
    'site': {
        'title': {'en': 'Our Days', 'uk': 'Наші дні'},
        'oldPhotosTitle': {'en': 'Old photos', 'uk': 'Старі фото'},
        'caption': {'en': "Lia's family album", 'uk': 'Альбом родини Лії'},
        'uploadNote': {
            'en': 'Lia, Mum, Dad, Grandma and their dog.',
            'uk': 'Лія, Мама, Тато, Бабуся та їхній собака.',
        },
        'sourceLanguage': 'en',
        'languages': ['en', 'uk'],
        'festive': True,
    },
    'members': [
        {'id': 'lia', 'group': 'family', 'name': {'en': 'Lia', 'uk': 'Лія'}, 'aliases': ['Lia', 'Лія'], 'birthday': '2018-04-12'},
        {'id': 'mum', 'group': 'family', 'name': {'en': 'Mum', 'uk': 'Мама'}, 'aliases': ['Mum', 'Мама'], 'birthday': '1987-09-05'},
        {'id': 'dad', 'group': 'family', 'name': {'en': 'Dad', 'uk': 'Тато'}, 'aliases': ['Dad', 'Тато'], 'birthday': '1985-11-18'},
        {'id': 'grandma', 'group': 'relatives', 'name': {'en': 'Grandma', 'uk': 'Бабуся'}, 'aliases': ['Grandma', 'Бабуся'], 'birthday': '1958-03-22'},
        {'id': 'dog', 'kind': 'pet', 'group': 'pets', 'name': {'en': 'Dog', 'uk': 'Собака'}, 'aliases': ['Dog', 'Собака']},
    ],
    'homes': [
        {'id': 'bristol', 'name': 'Bristol', 'place': 'Bristol and surroundings, United Kingdom', 'lat': 51.45, 'lon': -2.59, 'from': None, 'until': '2019-06-30'},
        {'id': 'porto', 'name': 'Porto', 'place': 'Porto and surroundings, Portugal', 'lat': 41.15, 'lon': -8.61, 'from': '2019-09-01', 'until': None},
    ],
    'grouping': {'awayKm': 60, 'bridgeKm': 300, 'coastKm': 25, 'weeklyHomeGroups': True},
}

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


def map_csv_people(raw_people: str, members: list[dict]) -> tuple[list[str], bool]:
    """Map semicolon/comma-separated CSV names (e.g. 'Lia; Mum; dog') to family member IDs + pet flag."""
    tokens = [t.strip() for t in re.split(r'[;,]', raw_people or '') if t.strip()]
    by_alias: dict[str, str] = {}
    pet_ids = {m['id'] for m in members if m.get('kind') == 'pet'}
    for m in members:
        mid = m['id']
        by_alias[mid.lower()] = mid
        for v in (m.get('name') or {}).values():
            if v:
                by_alias[str(v).strip().lower()] = mid
        for a in (m.get('aliases') or []):
            if a:
                by_alias[str(a).strip().lower()] = mid
    out_ids: list[str] = []
    has_pet = False
    for tok in tokens:
        low = tok.lower()
        mid = by_alias.get(low)
        if low in ('dog', 'cat', 'pet') or (mid and mid in pet_ids):
            has_pet = True
            if mid and mid not in out_ids:
                out_ids.append(mid)
            continue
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


def parse_csv_faces(raw_faces: str) -> dict[str, tuple[float, float, float]]:
    """Parse optional CSV `faces` column (`lia:49,40,17; mum:31,18,13`, percent or 0..1)."""
    out: dict[str, tuple[float, float, float]] = {}
    for chunk in re.split(r'[;|]', raw_faces or ''):
        chunk = chunk.strip()
        if ':' not in chunk:
            continue
        who, coords = chunk.split(':', 1)
        parts = [p.strip() for p in coords.split(',')]
        if len(parts) != 3:
            continue
        try:
            cx, cy, sz = float(parts[0]), float(parts[1]), float(parts[2])
        except ValueError:
            continue
        out[who.strip().lower()] = (cx, cy, sz)
    return out


def import_csv_photos_dirs(server, photos_dirs: list[Path]) -> tuple[int, dict[str, dict]]:
    """Import AI-generated demo photos from folders containing photos.csv (resizing <= 1600 px)."""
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
        return 0, {}

    store = server.uploads
    members = server.store.site_settings()['members']
    batch = store.create_import({'source': 'local-album', 'library': 'demo-promo'})['id']
    imported: list[tuple[str, list[str], bool]] = []
    photo_meta_by_client: dict[str, dict] = {}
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
                people_ids, has_pet = map_csv_people(row.get('people') or '', members)
                client_id = re.sub(r'[^a-zA-Z0-9_-]', '-', f'csv-{folder.name}-{Path(fname).stem}')[:100]
                hints = uploads.clean_hints(client_id, FIXED_STAMP)
                store.receive(batch, client_id, fname, io.BytesIO(raw), len(raw), hints)
                imported.append((client_id, people_ids, has_pet))
                photo_meta_by_client[client_id] = {
                    'stem': Path(fname).stem.lower(),
                    'faces': parse_csv_faces(row.get('faces') or ''),
                }

    if not imported:
        return 0, {}
    local_album.wait(
        lambda: not any(f['status'] in ('queued', 'processing') for f in store.batch(batch)['files']),
        'CSV demo photos',
    )
    server.admin.import_finish(batch, {
        'photos': [{'id': cid, 'members': pids, 'pet': pet} for cid, pids, pet in imported],
    })

    # Map upload-<hex32> IDs back to CSV source stems & optional face boxes.
    photo_meta: dict[str, dict] = {}
    with closing(store.connect()) as db, db:
        for row_id, client in db.execute('SELECT id, client FROM upload_files WHERE batch=?', (batch,)).fetchall():
            if client in photo_meta_by_client:
                photo_meta['upload-' + row_id] = photo_meta_by_client[client]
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
    return len(imported), photo_meta


def _waiting_sources_from_dirs(photos_dirs: list[Path] | None, members: list[dict]) -> list[tuple[str, bytes, list[str], str]]:
    """Collect waiting Sort-imports photos from a sibling `waiting/` folder, or copies from `--photos-dir`."""
    from PIL import Image, ImageOps
    if not photos_dirs:
        return []
    waiting_dirs: list[Path] = []
    seen_dirs: set[Path] = set()
    for pdir in photos_dirs:
        p = Path(pdir).resolve()
        for cand in (p.parent / 'waiting', p / 'waiting'):
            if cand.is_dir() and cand not in seen_dirs:
                seen_dirs.add(cand)
                waiting_dirs.append(cand)

    entries: list[tuple[Path, str, list[str], str]] = []
    for wdir in waiting_dirs:
        csv_file = wdir / 'photos.csv'
        if csv_file.is_file():
            with csv_file.open(encoding='utf-8-sig', newline='') as fh:
                for row in csv.DictReader(fh):
                    fname = (row.get('file') or '').strip()
                    if not fname or fname.lower().startswith('00-character-sheet'):
                        continue
                    img_path = wdir / fname
                    if not img_path.is_file():
                        continue
                    pids, _ = map_csv_people(row.get('people') or '', members)
                    day = (row.get('date') or '').strip()[:10]
                    ftime = f'{day}T11:30:00' if re.fullmatch(r'\d{4}-\d{2}-\d{2}', day) else '2026-09-12T11:30:00'
                    entries.append((img_path, f'wait-{img_path.stem}', pids, ftime))
        else:
            for img_path in sorted(wdir.glob('*.jpg')) + sorted(wdir.glob('*.jpeg')) + sorted(wdir.glob('*.png')):
                if img_path.name.lower().startswith('00-character-sheet'):
                    continue
                entries.append((img_path, f'wait-{img_path.stem}', [], '2026-09-12T11:30:00'))

    if not entries:
        csv_rows: list[tuple[Path, list[str], str]] = []
        for pdir in photos_dirs:
            root = Path(pdir)
            csvs = [root / 'photos.csv'] if (root / 'photos.csv').is_file() else sorted(root.glob('*/photos.csv'))
            for csv_path in csvs:
                with csv_path.open(encoding='utf-8-sig', newline='') as fh:
                    for row in csv.DictReader(fh):
                        fname = (row.get('file') or '').strip()
                        if not fname or fname.lower().startswith('00-character-sheet'):
                            continue
                        img_path = csv_path.parent / fname
                        if not img_path.is_file():
                            continue
                        pids, _ = map_csv_people(row.get('people') or '', members)
                        day = (row.get('date') or '').strip()[:10]
                        ftime = f'{day}T15:20:00' if re.fullmatch(r'\d{4}-\d{2}-\d{2}', day) else '2026-09-12T15:20:00'
                        csv_rows.append((img_path, pids, ftime))
        picked = [csv_rows[i] for i in (1, 3, 5) if i < len(csv_rows)] or csv_rows[:3]
        for idx, (img_path, pids, ftime) in enumerate(picked, 1):
            entries.append((img_path, f'wait-sample-{idx}', pids, ftime))

    out: list[tuple[str, bytes, list[str], str]] = []
    for img_path, cid, pids, ftime in entries[:6]:
        with Image.open(img_path) as im:
            im = ImageOps.exif_transpose(im).convert('RGB')
            if im.width > MAX_PHOTO_WIDTH:
                im = im.resize(
                    (MAX_PHOTO_WIDTH, round(im.height * MAX_PHOTO_WIDTH / im.width)),
                    Image.Resampling.LANCZOS,
                )
            buf = io.BytesIO()
            im.save(buf, 'JPEG', quality=87)
            out.append((re.sub(r'[^a-zA-Z0-9_-]', '-', cid)[:80], buf.getvalue(), pids, ftime))
    return out


def seed_waiting_held_photos(server, photos_dirs: list[Path] | None = None) -> list[dict]:
    """Seed real demo family photos into Sort imports so Admin has waiting items with known senders & suggestions."""
    import demo_photos
    import local_album
    from hosting import uploads

    store = server.uploads
    members = server.store.site_settings()['members']
    human_ids = [m['id'] for m in members if m.get('kind') != 'pet']
    bid = store.create_import({'source': 'local-album', 'library': 'demo-waiting'})['id']

    sources = _waiting_sources_from_dirs(photos_dirs, members)
    if not sources:
        scenes = (
            ('demo-wait-1', 'beach', 701, [0, 1], human_ids[:2], '2026-09-12T11:30:00'),
            ('demo-wait-2', 'alps', 702, [0, 2], [human_ids[0], human_ids[2]] if len(human_ids) > 2 else human_ids[:1], '2026-09-14T16:45:00'),
            ('demo-wait-3', 'garden', 703, [0, 3], [human_ids[3]] if len(human_ids) > 3 else human_ids[:1], '2026-09-16T14:15:00'),
        )
        for cid, scene_name, seed, slots, pids, ftime in scenes:
            im = demo_photos.photo(scene_name, seed, slots, 0)
            buf = io.BytesIO()
            im.save(buf, 'JPEG', quality=87)
            sources.append((cid, buf.getvalue(), pids, ftime))

    meta_out: list[dict] = []
    for idx, (cid, raw, pids, ftime) in enumerate(sources):
        hints = {**uploads.clean_hints(cid, FIXED_STAMP), 'fileTime': ftime}
        store.receive(bid, cid, cid + '.jpg', io.BytesIO(raw), len(raw), hints)
        meta_out.append({'client': cid, 'people': pids, 'day': ftime[:10], 'index': idx})
    local_album.wait(
        lambda: not any(f['status'] in ('queued', 'processing') for f in store.batch(bid)['files']),
        'demo waiting photos',
    )
    server.admin.import_finish(bid, {
        'photos': [{'id': cid, 'members': pids[:1], 'pet': False} for cid, _, pids, _ in sources],
    })
    return meta_out
