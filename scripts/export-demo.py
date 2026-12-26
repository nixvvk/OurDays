#!/usr/bin/env python3
"""Export a self-contained static Our Days demo folder (plain files, no server needed).

Runs the real local album (`album/local_album.py`) with the invented demo family, seeds one short
demo video, one approved highlight with gentle music, waiting Sort imports photos, starter
favourites, and invented Recognition/Training snapshots, then saves every API response and
referenced media file into one deterministic folder.

    python3 scripts/export-demo.py --out ./demo-out
    python3 scripts/export-demo.py --photos-dir /path/to/demo/part-0 --out ./demo-out
"""
from __future__ import annotations

import argparse
from contextlib import closing
import hashlib
import json
from pathlib import Path
import re
import shutil
import sqlite3
import sys
import tempfile
import threading
from urllib.parse import quote
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
ALBUM = ROOT / 'album'
SCRIPTS = Path(__file__).resolve().parent
DEMO_LAYER = SCRIPTS / 'demo_layer.js'
DEMO_ADMIN_LAYER = SCRIPTS / 'demo_admin_layer.js'

if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))
from demo_media import (  # noqa: E402
    DEMO_FAMILY_CONFIG,
    FIXED_STAMP,
    import_csv_photos_dirs,
    make_music_asset,
    make_short_video,
    seed_waiting_held_photos,
)
from demo_recognition import build_demo_recognition, compute_focus_point  # noqa: E402

VIDEO_ID = '5' * 32
TRACK_ID = 'a' * 32

HTML_REWRITE_RE = re.compile(r'((?:src|href)=["\'])/(?!/)([^"\']*)')
ASSET_REF_RE = re.compile(r'(?:src|href)=["\']\./(assets/[^"\'?#]+)["\']')


def dump_json(obj) -> bytes:
    return json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(',', ':')).encode('utf-8')


def write_bytes(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)


def seed_demo_extras(
    server,
    work: Path,
    photos_dirs: list[Path] | None = None,
    csv_videos: list[dict] | None = None,
) -> dict:
    """Seed demo video (real CSV clip when provided, else drawn fallback), highlight with music, waiting photos, and favourites."""
    from hosting import highlights
    store = server.uploads
    extras = {'audio_ext': 'm4a', 'track_id': TRACK_ID, 'video_seeded': False, 'video_count': 0, 'waiting_meta': []}

    # 1. Seed real CSV video(s) when provided; otherwise fall back to the short drawn clip.
    video_specs: list[dict] = list(csv_videos or [])
    if not video_specs:
        vid_pack = make_short_video(work)
        if vid_pack is not None:
            mp4_bytes, posters, seconds = vid_pack
            members = server.store.site_settings()['members']
            video_specs.append({
                'name': 'seaside-clip.mp4',
                'day': '2026-08-15',
                'date': '2026-08-15T16:15:00',
                'mp4_bytes': mp4_bytes,
                'posters': posters,
                'width': 640,
                'height': 360,
                'seconds': int(round(seconds)),
                'people': [m['name'].get('en') or m['id'] for m in members[:2]],
                'pet': False,
                'country': 'Portugal',
                'place': '',
                'coords': None,
            })

    if video_specs:
        (store.root / 'images').mkdir(parents=True, exist_ok=True)
        (store.root / 'video').mkdir(parents=True, exist_ok=True)
        with closing(store.connect()) as db, db:
            batch_row = db.execute('SELECT id FROM upload_batches ORDER BY created DESC LIMIT 1').fetchone()
            batch_id = batch_row[0] if batch_row else 'demo-video-batch'
            for v_idx, vspec in enumerate(video_specs):
                vid_id = VIDEO_ID if v_idx == 0 else f'{v_idx:032x}'
                for sz, raw in vspec['posters'].items():
                    (store.root / f'images/{vid_id}-{sz}.jpg').write_bytes(raw)
                (store.root / f'video/{vid_id}.mp4').write_bytes(vspec['mp4_bytes'])
                row = None
                target_day = vspec.get('day') or ''
                if target_day:
                    for cand_id, cand_raw in db.execute('SELECT id, payload FROM upload_events ORDER BY id DESC').fetchall():
                        cand = json.loads(cand_raw)
                        sday = str(cand.get('start') or '')[:10]
                        eday = str(cand.get('end') or sday)[:10]
                        if sday <= target_day <= eday:
                            row = (cand_id, cand_raw)
                            break
                if not row:
                    row = db.execute('SELECT id, payload FROM upload_events ORDER BY id DESC LIMIT 1').fetchone()
                if row:
                    ev_id, ev = row[0], json.loads(row[1])
                    base = f'/api/upload-media/{vid_id}/'
                    first_p = ev['photos'][0] if ev.get('photos') else {}
                    vid_item = {
                        'id': 'upload-' + vid_id,
                        'src': base + 'full',
                        'preview': base + 'preview',
                        'thumb': base + 'thumb',
                        'media': 'video',
                        'seconds': vspec['seconds'],
                        'play': base + 'play',
                        'width': vspec['width'],
                        'height': vspec['height'],
                        'date': vspec.get('date') or (str(ev.get('start') or '2026-06-13')[:10] + 'T16:15:00'),
                        'people': vspec['people'],
                        'selections': [],
                        'country': vspec.get('country') or first_p.get('country') or 'Portugal',
                        'place': vspec.get('place') or first_p.get('place') or ev.get('place') or '',
                    }
                    coords = vspec.get('coords')
                    if coords:
                        vid_item['lat'], vid_item['lon'] = coords
                    elif first_p.get('lat') is not None and first_p.get('lon') is not None:
                        vid_item['lat'] = first_p['lat']
                        vid_item['lon'] = first_p['lon']
                    ev['photos'].append(vid_item)
                    db.execute('UPDATE upload_events SET payload=? WHERE id=?', (json.dumps(ev), ev_id))
                    db.execute(
                        'INSERT OR REPLACE INTO video_files(id,batch,client,name,sha256,size,offset,status,details,created,touched) '
                        'VALUES(?,?,?,?,?,?,?,?,?,?,?)',
                        (vid_id, batch_id, f'demo-clip-{v_idx + 1}', vspec['name'],
                         hashlib.sha256(vspec['mp4_bytes']).hexdigest(), len(vspec['mp4_bytes']), len(vspec['mp4_bytes']),
                         'published', json.dumps({'made': 1, 'seconds': vspec['seconds']}), FIXED_STAMP, 0.0),
                    )
                    extras['video_seeded'] = True
                    extras['video_count'] += 1
        store.rebuild_index()

    # 2. Seed real family waiting photos for Sort imports in the Admin demo.
    extras['waiting_meta'] = seed_waiting_held_photos(server, photos_dirs)

    # 3. Seed gentle original music track and create + approve one family highlight with year cards.
    music_bytes, ext, dur = make_music_asset(work)
    extras['audio_ext'] = ext
    extras['music_bytes'] = music_bytes
    extras['music_seconds'] = int(dur)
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
    ev_years = sorted({int(str(e.get('start') or '')[:4]) for e in server.uploads._events_readonly() if str(e.get('start') or '')[:4].isdigit()})
    yr_span = f'{ev_years[0]}–{ev_years[-1]}' if len(ev_years) >= 2 else (str(ev_years[0]) if ev_years else '2024–2026')
    extras['highlight_title'] = f'Best moments · {yr_span}'
    created = highlights.create(server.admin, {
        'people': all_ids,
        'minutes': 1,
        'yearCards': True,
        'ageCaptions': False,
        'tracks': [TRACK_ID],
        'title': extras['highlight_title'],
        'titleUk': f'Найкращі миті · {yr_span}',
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


def enrich_waiting_held(held_clean: dict, members: list[dict], waiting_meta: list[dict]) -> dict:
    """Give every waiting Sort-imports card its real family sender and album-suggested names."""
    unsure = list(held_clean.get('unsure') or [])
    unsure.sort(key=lambda x: str(x.get('id') or ''))
    humans = [m for m in members if m.get('kind') != 'pet']
    by_id = {m['id']: m for m in members}
    senders = [by_id[k] for k in ('mum', 'dad') if k in by_id] or humans[:2]
    sender_objs = [{'id': m['id'], 'name': m['name']} for m in senders]
    valid_ids = {m['id'] for m in members}
    human_ids = [m['id'] for m in humans]

    meta_by_ftime = {m['ftime']: m for m in waiting_meta if m.get('ftime')}
    meta_by_day = {m['day']: m for m in waiting_meta if m.get('day')}
    has_explicit_csv = any(m.get('sender') or m.get('kind') in ('receipt', 'screenshot') or m.get('unsure') for m in waiting_meta)

    for idx, item in enumerate(unsure):
        item_ftime = str(item.get('guess') or item.get('date') or '')
        meta = meta_by_ftime.get(item_ftime) or meta_by_day.get(item_ftime[:10]) or (waiting_meta[idx] if idx < len(waiting_meta) else {})
        sid = meta.get('sender') or ''
        if sid and sid in by_id:
            item['sender'] = {'id': sid, 'name': by_id[sid]['name']}
        elif sender_objs:
            item['sender'] = sender_objs[idx % len(sender_objs)]

        kind = meta.get('kind') or 'photo'
        if kind in ('receipt', 'screenshot'):
            item['category'] = 'document'
            item['document'] = True
            item['reason'] = kind
            item['suggested'] = []
            item['awaitPeople'] = False
            item.pop('names', None)
            continue

        sug_raw = meta.get('suggested') if meta.get('suggested') is not None else meta.get('people', [])
        pids = [p for p in (sug_raw or []) if p in valid_ids and by_id.get(p, {}).get('kind') != 'pet']
        if meta.get('unsure'):
            item['suggested'] = []
            item['awaitPeople'] = True
            item['names'] = {'confirmed': [], 'sure': [], 'maybe': pids[:2], 'others': 0}
        elif has_explicit_csv:
            if pids:
                item['suggested'] = []
                item['awaitPeople'] = False
                item['names'] = {'confirmed': [], 'sure': pids[:3], 'maybe': [], 'others': 0}
            else:
                item['suggested'] = []
                item['awaitPeople'] = True
                item.pop('names', None)
        else:
            if not pids and human_ids:
                pids = [human_ids[0], human_ids[min(idx + 1, len(human_ids) - 1)]]
            if idx < max(1, len(unsure) - 1):
                item['suggested'] = []
                item['awaitPeople'] = False
                item['names'] = {'confirmed': [], 'sure': pids[:2], 'maybe': [], 'others': 0}
            else:
                item['suggested'] = []
                item['awaitPeople'] = True
                item.pop('names', None)

    held_clean['unsure'] = unsure
    held_clean['last'] = None  # No stale exported step: only show "Undo this step" after an action in this tab.
    held_clean['totals'] = {
        'document': sum(1 for x in unsure if x.get('document') or x.get('category') == 'document'),
        'match': sum(1 for x in unsure if x.get('category') == 'match'),
        'unmatched': sum(1 for x in unsure if x.get('category') == 'unmatched'),
    }
    held_clean['members'] = [{'id': m['id'], 'name': m['name'], 'kind': m.get('kind')} for m in members]
    return held_clean


def _prepare_out_dir(out_dir: Path) -> Path:
    """Validate and clear `out_dir` only if it does not exist, is empty, or is an earlier demo export."""
    raw = Path(out_dir).expanduser()
    if raw.is_symlink():
        raise ValueError(f'Refusing to write to a symbolic link: {raw}')
    resolved = raw.resolve()
    home = Path.home().resolve()
    repo = ROOT.resolve()
    if resolved == home:
        raise ValueError(f'Refusing to overwrite the home folder: {resolved}')
    if resolved == resolved.parent:
        raise ValueError(f'Refusing to overwrite the filesystem root: {resolved}')
    if repo == resolved or repo.is_relative_to(resolved):
        raise ValueError(f'Refusing to overwrite a folder that contains the repository: {resolved}')
    if raw.exists():
        if not resolved.is_dir():
            raise ValueError(f'Refusing to overwrite a non-directory path: {resolved}')
        has_entries = any(resolved.iterdir())
        is_demo_export = (resolved / 'demo-layer.js').is_file() and (resolved / 'api/library.json').is_file()
        if has_entries and not is_demo_export:
            raise ValueError(
                f'Refusing to delete {resolved}: folder is not empty and does not contain an Our Days demo export '
                f'(missing demo-layer.js and api/library.json).'
            )
        if has_entries:
            shutil.rmtree(resolved)
    resolved.mkdir(parents=True, exist_ok=True)
    return resolved


def export_demo(out_dir: Path, *, family: Path | None = None, full: bool = True,
                photos_dirs: list[Path] | None = None) -> dict:
    """Build the local demo album and export a deterministic static folder to `out_dir`."""
    sys.path.insert(0, str(ALBUM))
    import local_album

    out_dir = _prepare_out_dir(out_dir)

    with tempfile.TemporaryDirectory(prefix='ourdays-export-demo-', ignore_cleanup_errors=True) as tmp_str:
        work = Path(tmp_str)
        use_csv = bool(photos_dirs)
        effective_family = family
        if effective_family is None:
            effective_family = work / 'demo-family.json'
            effective_family.write_text(json.dumps(DEMO_FAMILY_CONFIG, ensure_ascii=False, indent=2), encoding='utf-8')
        doc_check = lambda path: {'suspected': 'paper' in Path(path).stem.lower(), 'reason': 'document'}
        server, facts = local_album.build(
            work / 'album', family=effective_family, port=0, empty=use_csv,
            full=full and not use_csv, document_check=doc_check,
        )
        if family is None:
            births = [(m['id'], m['born']) for m in DEMO_FAMILY_CONFIG['members'] if m.get('born')]
            if births:
                with closing(sqlite3.connect(server.store.db)) as db, db:
                    db.executemany('INSERT OR REPLACE INTO person_birthday VALUES(?,?)', births)
        if use_csv:
            csv_imported, csv_photo_meta, csv_videos = import_csv_photos_dirs(server, photos_dirs, work=work)
            focus_rows = []
            for pid, pinfo in csv_photo_meta.items():
                fp = compute_focus_point(pinfo.get('stem') or '', pinfo.get('faces'))
                if fp is not None:
                    focus_rows.append({'photo': pid, 'x': fp[0], 'y': fp[1]})
            if focus_rows:
                server.store.focus_add(focus_rows, apply=True)
        else:
            csv_imported, csv_photo_meta, csv_videos = 0, {}, []

        def processing_idle():
            try:
                with closing(server.uploads.connect()) as db:
                    n = db.execute("SELECT count(*) FROM processing_tasks WHERE state IN ('queued','running')").fetchone()[0]
                    return n == 0
            except sqlite3.OperationalError:
                return True
        local_album.wait(processing_idle, 'background processing', seconds=30)
        extras = seed_demo_extras(server, work, photos_dirs=photos_dirs, csv_videos=csv_videos)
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

            # Admin API snapshots.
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
            admin_review = admin_get('/api/admin/review', {'kinds': {'document': {'total': 0, 'items': []}, 'sensitive': {'total': 0, 'items': []}}, 'page': 120})
            admin_settings = admin_get('/api/admin/settings', {'site': settings_json.get('site', {}), 'base': {}})
            if isinstance(admin_settings.get('base'), dict) and isinstance(settings_json.get('site'), dict):
                admin_settings['base']['caption'] = dict(settings_json['site'].get('caption', {}))
            admin_ready = sanitize_ready(admin_get('/api/admin/ready', {'points': []}))
            admin_homes = admin_get('/api/admin/homes', {'homes': [], 'grouping': {}})
            admin_counts = admin_get('/api/admin/photo-counts', {'total': library.get('totalPhotos', 0), 'breakdown': []})
            admin_highlights = admin_get('/api/admin/highlights', {'highlights': []})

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
                    ma = re.fullmatch(r'/api/admin/media/upload-([a-f0-9]{32})/(thumb|preview|full)', obj)
                    if ma and ma.group(1) in id_map:
                        return f'./media/{id_map[ma.group(1)]}-{ma.group(2)}.jpg'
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
                        elif k in ('created', 'approved', 'updated') and isinstance(v, (int, float)) and v > 1_000_000_000:
                            out[nk] = 1798286400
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
            for container in list(years_clean.values()) + [trips_clean]:
                for ev in container.get('events', []):
                    stills = [p['id'] for p in ev.get('photos', []) if p.get('media') != 'video' and p.get('id')]
                    if stills:
                        ev['cover'] = stills[0]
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

            m_list = admin_members.get('members', [])
            by_id = {m['id']: m for m in m_list}
            sender_0_m = by_id.get('mum') or (m_list[0] if m_list else None)
            sender_1_m = by_id.get('dad') or (m_list[1] if len(m_list) > 1 else sender_0_m)
            sender_0 = {'id': sender_0_m['id'], 'name': sender_0_m['name']} if sender_0_m else None
            sender_1 = {'id': sender_1_m['id'], 'name': sender_1_m['name']} if sender_1_m else None
            demo_imports = {
                'imports': [
                    {'batch': 'demo-batch-1', 'created': '2026-12-24T16:20:00Z', 'sender': sender_0, 'photos': max(1, library_clean.get('totalPhotos', 6) - extras.get('video_count', 0) - 2), 'videos': extras.get('video_count', 0), 'undo': None},
                    {'batch': 'demo-batch-2', 'created': '2026-11-18T11:05:00Z', 'sender': sender_1, 'photos': 2, 'undo': None},
                ],
                'total': 2, 'hasMore': False, 'nextOffset': 2,
            }
            demo_backup = {
                'folder': '', 'otherCopy': True, 'running': False, 'startedAt': None,
                'stalled': False, 'progress': None, 'sameDisk': False, 'everyHours': 24,
                'last': {'ok': True, 'at': FIXED_STAMP},
            }

            admin_held_clean = enrich_waiting_held(canon(admin_held), m_list, extras['waiting_meta'])
            waiting_count = len(admin_held_clean.get('unsure') or [])

            # Build invented Recognition & Training snapshots from exported demo photos (with real single-face crops).
            canon_photo_meta = {canon(k): v for k, v in csv_photo_meta.items()}
            rec = build_demo_recognition(
                years_clean, m_list,
                waiting_held_count=waiting_count,
                total_photos=library_clean.get('totalPhotos', 0),
                photo_meta=canon_photo_meta,
                media_dir=media_dir,
            )
            admin_inbox_clean = {
                'held': {'copy': 0, 'frame': 0, 'unsure': waiting_count},
                'people': rec['waiting_people_count'],
                'review': admin_inbox.get('review') or 0,
                'total': (admin_inbox.get('review') or 0) + waiting_count,
            }

            demo_music = {
                'tracks': [{
                    'id': 'demo-track-1', 'title': 'Quiet morning', 'artist': 'Demo melody',
                    'seconds': extras.get('music_seconds', 20), 'format': extras['audio_ext'],
                }],
            }
            demo_activity = {
                'years': [],
                'removedEvents': [],
                'log': [
                    {'at': '2026-12-24T16:22:00Z', 'admin': 'Demo', 'action': 'highlight-approve', 'event': '', 'eventTitle': extras.get('highlight_title', 'Best moments · 2024–2026'), 'photo': ''},
                    {'at': '2026-12-24T16:20:00Z', 'admin': 'Demo', 'action': 'person-confirm', 'event': '', 'eventTitle': '', 'photo': 'Lia, Mum'},
                    {'at': '2026-11-18T11:10:00Z', 'admin': 'Demo', 'action': 'held-add', 'event': '', 'eventTitle': 'Cascais', 'photo': '2'},
                ],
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
            write_bytes(adm_dir / 'inbox.json', dump_json(admin_inbox_clean))
            write_bytes(adm_dir / 'held.json', dump_json(admin_held_clean))
            write_bytes(adm_dir / 'members.json', dump_json(canon(admin_members)))
            write_bytes(adm_dir / 'people.json', dump_json(rec['people']))
            write_bytes(adm_dir / 'pets.json', dump_json(rec['pets']))
            write_bytes(adm_dir / 'recognition-people.json', dump_json(rec['recognition_people']))
            write_bytes(adm_dir / 'recognition-pets.json', dump_json(rec['recognition_pets']))
            write_bytes(adm_dir / 'recognition-data.json', dump_json(rec['recognition_data']))
            write_bytes(adm_dir / 'auto-name.json', dump_json(rec['auto_name']))
            write_bytes(adm_dir / 'own-adds.json', dump_json(rec['own_adds']))
            write_bytes(adm_dir / 'training.json', dump_json(rec['training']))
            write_bytes(adm_dir / 'review.json', dump_json(canon(admin_review)))
            write_bytes(adm_dir / 'settings.json', dump_json(canon(admin_settings)))
            write_bytes(adm_dir / 'imports.json', dump_json(demo_imports))
            write_bytes(adm_dir / 'backup.json', dump_json(demo_backup))
            write_bytes(adm_dir / 'ready.json', dump_json(admin_ready))
            write_bytes(adm_dir / 'unreadable.json', dump_json({'items': []}))
            write_bytes(adm_dir / 'homes.json', dump_json(canon(admin_homes)))
            write_bytes(adm_dir / 'photo-counts.json', dump_json(canon(admin_counts)))
            write_bytes(adm_dir / 'music.json', dump_json(demo_music))
            write_bytes(adm_dir / 'highlights.json', dump_json(canon(admin_highlights)))
            write_bytes(adm_dir / 'activity.json', dump_json(demo_activity))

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
        'waitingHeld': waiting_count,
        'waitingPeople': rec['waiting_people_count'],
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
    try:
        summary = export_demo(
            Path(args.out), family=Path(args.family) if args.family else None,
            full=not args.short, photos_dirs=photos_dirs,
        )
    except ValueError as err:
        print(str(err), file=sys.stderr)
        return 1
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
