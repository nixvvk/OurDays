#!/usr/bin/env python3
"""Measure SQLite query time and memory on an invented large album (default: 100,000 photos).

Uses only invented data in a temporary folder and cleans it up afterwards.
Run with a Python environment that has album/hosting/requirements.txt (Pillow):
    python3 scripts/measure-large-album.py
    python3 scripts/measure-large-album.py --photos 100000 --events 2000
"""
from __future__ import annotations

import argparse
import json
import resource
import shutil
import sqlite3
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'album'))

from hosting import import_history, shared_edits, uploads, videos  # noqa: E402


def rss_mb() -> float:
    val = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return val / (1024 * 1024) if sys.platform == 'darwin' else val / 1024.0


def timed(label: str, fn, runs: int = 3):
    times = []
    out = None
    for _ in range(runs):
        t0 = time.perf_counter()
        out = fn()
        times.append((time.perf_counter() - t0) * 1000.0)
    times.sort()
    med = times[len(times) // 2]
    print(f"  {label:46s}: median {med:8.1f} ms  (runs: {', '.join(f'{x:.1f}' for x in times)})")
    return med, out


def build_album(root: Path, n_photos: int, n_events: int, n_held: int, n_videos: int, n_batches: int) -> tuple[Path, Path]:
    webroot = root / 'web'
    (webroot / 'data').mkdir(parents=True, exist_ok=True)
    (webroot / 'index.html').write_text('<!doctype html><body data-album-url="data/index.json"></body>', encoding='utf-8')
    members = ['anna', 'ben', 'lia', 'max', 'grandma', 'grandpa']
    (webroot / 'data' / 'index.json').write_text(json.dumps({
        'events': [], 'years': [], 'members': [
            {'id': m, 'name': {'en': m.title()}, 'group': 'family' if i < 4 else 'relatives', 'kind': 'person'}
            for i, m in enumerate(members)
        ] + [{'id': 'milo', 'name': {'en': 'Milo'}, 'group': 'pets', 'kind': 'pet'}],
    }), encoding='utf-8')
    db_path = root / 'edits.sqlite'

    store = shared_edits.Store(webroot, db_path)
    ustore = uploads.UploadStore(webroot, db_path, start_worker=False)
    store.uploads = ustore
    with store.connect() as con:
        videos.create_table(con)
        con.commit()

    per_event = max(1, n_photos // n_events)
    t0 = time.perf_counter()
    with store.connect() as con:
        con.execute('PRAGMA synchronous=OFF')
        con.execute('BEGIN')
        con.executemany(
            'INSERT INTO upload_batches(id,created,payload,published) VALUES(?,?,?,?)',
            [(f'batch-{b:04d}', f'{2007 + (b % 20):04d}-{(b % 12) + 1:02d}-{(b % 28) + 1:02d}T10:00:00Z',
              json.dumps({'sender': {'id': members[b % 4], 'name': {'en': members[b % 4].title()}}}),
              f'{2007 + (b % 20):04d}-{(b % 12) + 1:02d}-{(b % 28) + 1:02d}T10:00:00Z')
             for b in range(n_batches)],
        )
        ev_rows, file_rows, qual_rows, focus_rows, stack_rows = [], [], [], [], []
        p_idx = 0
        for e in range(n_events):
            yr, mo, dy = 2007 + (e % 20), (e % 12) + 1, (e % 28) + 1
            date_s = f'{yr:04d}-{mo:02d}-{dy:02d}'
            eid = f'up-{yr:04d}-{e:04d}'
            is_trip = (e % 10 == 0)
            photos_list = []
            for k in range(per_event):
                pid = f'up-{p_idx:06d}'
                who = [members[(e + k) % 6], members[(e + k + 1) % 6]]
                taken = f'{date_s}T{(8 + (k % 12)):02d}:{(k % 60):02d}:00'
                photos_list.append({
                    'id': pid, 'thumb': f'/uploads/thumb/{pid}.jpg', 'full': f'/uploads/full/{pid}.jpg',
                    'w': 1600, 'h': 1200, 'taken': taken, 'people': who,
                    'lat': 48.2 + (0.5 if is_trip else 0.0), 'lon': 16.3 + (0.5 if is_trip else 0.0),
                })
                f_payload = json.dumps({
                    'id': pid, 'event': eid, 'members': who, 'taken': taken, 'date': date_s, 'dateSource': 'exif',
                    'fingerprint': {'hash': f'{p_idx:016x}', 'ratio': 1.333, 'rgb': [120] * 12},
                })
                file_rows.append((pid, f'batch-{p_idx % n_batches:04d}', f'c-{pid}', f'IMG_{p_idx:06d}.jpg', f'{p_idx:064x}', 'published', f_payload))
                qual_rows.append((pid, 0.75))
                focus_rows.append((pid, 0.5, 0.45))
                p_idx += 1
            ev_rows.append((eid, json.dumps({
                'id': eid, 'year': yr, 'start': date_s, 'date': date_s, 'end': date_s,
                'title': f'Trip {e}' if is_trip else f'Day {date_s}', 'kind': 'trip' if is_trip else 'home',
                'place': 'Alps' if is_trip else 'Home', 'cover': photos_list[0]['id'],
                'photos': photos_list, 'people': sorted({m for p in photos_list for m in p['people']}), 'count': per_event,
            })))
            if e < min(1500, n_events) and len(photos_list) >= 2:
                stack_rows.append((f'stk-{e:04d}', eid, photos_list[0]['id'], photos_list[1]['id'], 'batch-0000',
                                   json.dumps([photos_list[0]['id'], photos_list[1]['id']]), 0.9, f'{date_s}T12:00:00Z', photos_list[0]['id']))
        for h in range(n_held):
            pid = f'held-{h:05d}'
            f_payload = json.dumps({
                'id': pid, 'members': [], 'taken': '2026-06-15T10:00:00', 'date': '2026-06-15',
                'dateSource': 'estimated' if h % 3 == 0 else 'exif', 'awaitPeople': True,
                'document': {'suspected': True, 'screenshot': h % 5 == 0} if h % 4 == 0 else {'suspected': False},
                'private': {'suspected': True} if h % 7 == 0 else {'suspected': False},
            })
            file_rows.append((pid, f'batch-{n_batches - 1:04d}', f'c-{pid}', f'HELD_{h:05d}.jpg', f'ff{h:062x}', 'held', f_payload))

        con.executemany('INSERT INTO upload_events(id,payload) VALUES(?,?)', ev_rows)
        con.executemany('INSERT INTO upload_files(id,batch,client,name,sha,status,payload) VALUES(?,?,?,?,?,?,?)', file_rows)
        con.executemany('INSERT INTO photo_quality(photo,sharp) VALUES(?,?)', qual_rows)
        con.executemany('INSERT INTO photo_focus(photo,x,y) VALUES(?,?,?)', focus_rows)
        con.executemany('INSERT INTO photo_stacks(id,event,cover,alternate,batch,members,score,at,picked) VALUES(?,?,?,?,?,?,?,?,?)', stack_rows)
        con.executemany(
            'INSERT INTO review_items(kind,photo,score,source,state,created_at) VALUES(?,?,?,?,?,?)',
            [('document' if i % 2 == 0 else 'nudity', f'up-{i:06d}', 0.85, 'scan', 'open' if i < 200 else 'keep', '2026-06-15T12:00:00Z')
             for i in range(min(2000, p_idx))],
        )
        con.executemany(
            'INSERT INTO admin_log(at,action,photo,event,kind,admin) VALUES(?,?,?,?,?,?)',
            [('2026-06-15T12:00:00Z', 'hide' if i % 3 else 'dates-apply', f'up-{i % p_idx:06d}', f'up-2026-{i % min(100, n_events):04d}', 'manual', 'anna')
             for i in range(5000)],
        )
        con.executemany(
            'INSERT INTO video_files(id,batch,client,name,sha256,size,offset,status,details,created,touched) VALUES(?,?,?,?,?,?,?,?,?,?,?)',
            [(f'vid-{v:04d}', f'batch-{v % n_batches:04d}', f'c-vid-{v:04d}', f'MOV_{v:04d}.mp4', f'ee{v:062x}',
              25_000_000, 25_000_000, 'published' if v < int(n_videos * 0.9) else 'held',
              json.dumps({'taken': '2026-06-15T12:00:00', 'duration': 15.0, 'event': f'up-2026-{v % min(100, n_events):04d}'}),
              '2026-06-15T12:00:00Z', '2026-06-15T12:00:00Z')
             for v in range(n_videos)],
        )
        con.execute('COMMIT')
    print(f'Populated {p_idx:,} photos / {n_events:,} events / {n_held:,} held in {time.perf_counter() - t0:.1f}s | DB: {db_path.stat().st_size / (1024*1024):.1f} MB | RSS: {rss_mb():.1f} MB')
    return webroot, db_path


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description='Measure SQLite performance on an invented large album.')
    ap.add_argument('--photos', type=int, default=100_000)
    ap.add_argument('--events', type=int, default=2_000)
    ap.add_argument('--held', type=int, default=1_500)
    ap.add_argument('--videos', type=int, default=500)
    ap.add_argument('--batches', type=int, default=200)
    args = ap.parse_args(argv)

    tmp = Path(tempfile.mkdtemp(prefix='ourdays_large_'))
    try:
        webroot, db_path = build_album(tmp, args.photos, args.events, args.held, args.videos, args.batches)
        t0 = time.perf_counter()
        store = shared_edits.Store(webroot, db_path)
        ustore = uploads.UploadStore(webroot, db_path, start_worker=False)
        store.uploads = ustore
        admin = shared_edits.Admin(store)
        print(f"  {'Store+UploadStore+Admin init':46s}: {(time.perf_counter()-t0)*1000:8.1f} ms | RSS: {rss_mb():.1f} MB")

        t0 = time.perf_counter()
        evs = store.events()
        print(f"  {'Store.events() COLD':46s}: {(time.perf_counter()-t0)*1000:8.1f} ms  (events={len(evs)}) | RSS: {rss_mb():.1f} MB")
        timed('Store.events() WARM', store.events)
        t0 = time.perf_counter()
        cat_bytes = admin.cached_projection_bytes(('library',), lambda: {**ustore.catalog(admin.hidden_ids()), 'tripsUrl': '/api/library/trips'})
        print(f"  {'/api/library COLD':46s}: {(time.perf_counter()-t0)*1000:8.1f} ms  (JSON={len(cat_bytes)/1024:.1f} KB) | RSS: {rss_mb():.1f} MB")
        timed('/api/library WARM', lambda: admin.cached_projection_bytes(('library',), lambda: {**ustore.catalog(admin.hidden_ids()), 'tripsUrl': '/api/library/trips'}))
        timed('Admin.public_year(2026)', lambda: admin.public_year([e for e in evs if e.get('year') == 2026]))
        timed('Admin.inbox()', admin.inbox)
        timed('Admin.held_list(limit=24)', lambda: admin.held_list(offset=0, limit=24, category='all'))
        timed('Admin.photo_counts()', admin.photo_counts)
        timed('Admin.review_index()', admin.review_index)
        timed('Admin.cover_review()', admin.cover_review)
        with store.connect() as con:
            timed('import_history.results(3 batches)', lambda: import_history.results(con, [f'batch-{args.batches-1-i:04d}' for i in range(min(3, args.batches))]))
            timed(f'import_history.results({args.batches} batches)', lambda: import_history.results(con, [f'batch-{i:04d}' for i in range(args.batches)]))

        def invalidated():
            with store.connect() as con:
                con.execute("UPDATE settings SET value=CAST(value AS INT)+1 WHERE key='revision.uploads'")
                con.commit()
            return store.events()

        timed('Store.events() AFTER 1 write (cache miss)', invalidated)
        t0 = time.perf_counter()
        fps = ustore.fingerprints()
        print(f"  {'UploadStore.fingerprints()':46s}: {(time.perf_counter()-t0)*1000:8.1f} ms (n={len(fps)}) | RSS: {rss_mb():.1f} MB")
        return 0
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == '__main__':
    raise SystemExit(main())
