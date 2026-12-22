"""Measure Our Days home-album speed on made-up libraries of 1,000, 10,000 and 50,000 photos.

    album/.venv/bin/python -B scripts/measure-speed.py [--sizes 1000 10000 50000] [--no-ocr] [--json]

Uses only made-up photos and album/config/family.example.json inside a temporary directory
that is removed on exit. Never touches any real album or network outside 127.0.0.1."""
import argparse, concurrent.futures, datetime as dt, hashlib, http.client, io, json, os
import platform, sqlite3, statistics, sys, tempfile, threading, time
from contextlib import closing
from pathlib import Path
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
ALBUM = ROOT / 'album'
sys.path.insert(0, str(ALBUM))

import home_album
from hosting import shared_edits

FAMILY = ALBUM / 'config' / 'family.example.json'
YEARS = [str(y) for y in range(2017, 2027)]
PHOTOS_PER_EVENT = 25
MEMBERS = ['Anna', 'Ben', 'Mia', 'Leo', 'Zoe']
PLACES = [
    ('Porto', 'Portugal', 41.15, -8.61),
    ('Braga', 'Portugal', 41.55, -8.42),
    ('Faro', 'Portugal', 37.02, -7.93),
    ('Girona', 'Spain', 41.98, 2.82),
    ('Bristol', 'United Kingdom', 51.45, -2.59),
]
LIMITS_10K = {'one_more_photo_s': 1.0, 'open_year_s': 1.0, 'tv_first_picture_s': 3.0}


def make_jpeg(size, color):
    buf = io.BytesIO()
    small_w, small_h = min(size[0], 400), min(size[1], 300)
    im = Image.new('RGB', (small_w, small_h), color)
    px = im.load()
    r0, g0, b0 = color
    for x in range(0, small_w, 2):
        for y in range(0, small_h, 2):
            px[x, y] = ((r0 + x) % 256, (g0 + y) % 256, (b0 + x + y) % 256)
    if (small_w, small_h) != size:
        im = im.resize(size, Image.Resampling.BICUBIC)
    im.save(buf, 'JPEG', quality=86)
    return buf.getvalue()


def make_test_photos():
    """Three distinct 12 MP (4000x3000) made-up JPEGs exercising different OCR workloads."""
    w, h = 4000, 3000
    out = {'gradient': make_jpeg((w, h), (240, 20, 90))}

    # 2. Shapes with solid colour areas (sky, meadow, sun, house, trees).
    im = Image.new('RGB', (w, h), (135, 206, 235))
    draw = ImageDraw.Draw(im)
    draw.rectangle((0, 1750, w, h), fill=(88, 152, 74))
    draw.ellipse((2900, 250, 3550, 900), fill=(255, 224, 102))
    draw.rectangle((650, 1150, 1950, 2150), fill=(244, 236, 216))
    draw.polygon([(550, 1150), (1300, 620), (2050, 1150)], fill=(196, 77, 52))
    draw.rectangle((1150, 1620, 1450, 2150), fill=(72, 52, 42))
    draw.ellipse((2350, 1120, 2980, 1820), fill=(45, 106, 79))
    draw.rectangle((2610, 1750, 2720, 2220), fill=(92, 64, 51))
    buf = io.BytesIO()
    im.save(buf, 'JPEG', quality=86)
    out['shapes'] = buf.getvalue()

    # 3. Fine texture across the full 12 MP frame (deterministic foliage-like grain).
    tile = 250
    raw = bytearray(tile * tile * 3)
    state = 0x12345678
    for i in range(0, len(raw), 3):
        state = (state * 1103515245 + 12345) & 0x7fffffff
        v = (state >> 16) & 0xff
        raw[i] = 60 + (v % 110)
        raw[i + 1] = 85 + ((v * 3) % 120)
        raw[i + 2] = 45 + ((v * 7) % 90)
    patch = Image.frombytes('RGB', (tile, tile), bytes(raw))
    tex = Image.new('RGB', (w, h))
    for x in range(0, w, tile):
        for y in range(0, h, tile):
            tex.paste(patch, (x, y))
    buf = io.BytesIO()
    tex.save(buf, 'JPEG', quality=86)
    out['texture'] = buf.getvalue()
    return out


def seed_album(folder, count):
    """Build an empty home album, then populate `count` realistic uploaded photos and events."""
    stub = lambda p: {'suspected': False, 'reason': ''}
    server, _ = home_album.build(folder, FAMILY, port=0, this_computer_only=True, document_check=stub)
    try:
        pass
    finally:
        server.server_close()
        server.uploads.close()

    images_dir, orig_dir = folder / 'uploads' / 'images', folder / 'uploads' / 'originals'
    seed_file = folder / 'uploads' / '_seed.jpg'
    seed_file.write_bytes(make_jpeg((160, 120), (120, 140, 160)))

    batch_id, created = 'a' * 32, '2026-01-01T10:00:00+00:00'
    n_events = max(1, count // PHOTOS_PER_EVENT)
    base_rgb = [(i * 17) % 256 for i in range(768)]
    file_rows, event_rows, photo_idx = [], [], 0

    for ev_i in range(n_events):
        year = YEARS[ev_i % len(YEARS)]
        day = dt.date(int(year), 1, 1) + dt.timedelta(days=(ev_i // len(YEARS)) * 3 % 340)
        day_str = day.isoformat()
        city, country, lat, lon = PLACES[ev_i % len(PLACES)]
        ev_id = f'uploaded-event-bench-{ev_i:05d}'
        per_event = count - photo_idx if ev_i == n_events - 1 else PHOTOS_PER_EVENT
        photos = []
        for j in range(per_event):
            fid = f'{photo_idx + 1:032x}'
            sha = hashlib.sha256(f'seed-sha-{photo_idx}'.encode('ascii')).hexdigest()
            pix = hashlib.sha256(f'seed-pix-{photo_idx}'.encode('ascii')).hexdigest()
            dhash = (photo_idx * 2654435761) & ((1 << 64) - 1)
            shift = photo_idx % 251
            rgb = [(v + shift) % 256 for v in base_rgb]
            minute = j * 3
            ts = f'{day_str}T{10 + minute // 60:02d}:{minute % 60:02d}:00'
            who = [MEMBERS[photo_idx % len(MEMBERS)]]
            if j % 3 == 0:
                who.append(MEMBERS[(photo_idx + 1) % len(MEMBERS)])
            fp = {'hash': f'{dhash:016x}', 'rgb': rgb, 'ratio': 1.3333, 'pixels': pix}
            fpayload = {
                'date': ts, 'lat': lat, 'lon': lon, 'place': city, 'country': country,
                'width': 1600, 'height': 1200, 'fingerprint': fp,
                'src': f'/api/upload-media/{fid}/full',
                'preview': f'/api/upload-media/{fid}/preview',
                'thumb': f'/api/upload-media/{fid}/thumb',
                'document': {'suspected': False, 'reason': ''}, 'similar': [], 'original': 'jpg',
            }
            file_rows.append((fid, batch_id, f'c-{photo_idx}', f'photo-{photo_idx}.jpg', sha, 'published', json.dumps(fpayload)))
            photos.append({
                'id': f'upload-{fid}', 'date': ts, 'lat': lat, 'lon': lon, 'place': city, 'country': country,
                'width': 1600, 'height': 1200, 'src': fpayload['src'], 'preview': fpayload['preview'],
                'thumb': fpayload['thumb'], 'people': who, 'selections': [],
            })
            for size in ('full', 'preview', 'thumb'):
                os.link(seed_file, images_dir / f'{fid}-{size}.jpg')
            os.link(seed_file, orig_dir / f'{fid}.jpg')
            photo_idx += 1

        event_rows.append((ev_id, json.dumps({
            'id': ev_id, 'title': f'{city} · {day_str}', 'place': f'{city}, {country}',
            'start': day_str, 'end': day_str, 'kind': 'trip' if ev_i % 5 == 0 else 'day',
            'cover': photos[0]['id'], 'photos': photos, 'hiddenPhotos': [],
        })))

    seed_file.unlink()
    with closing(sqlite3.connect(folder / 'album.sqlite3')) as con, con:
        con.execute('INSERT INTO upload_batches VALUES(?,?,?,1)', (batch_id, created, json.dumps({'title': 'Seed', 'place': 'Porto', 'kind': 'day'})))
        con.executemany('INSERT INTO upload_files VALUES(?,?,?,?,?,?,?)', file_rows)
        con.executemany('INSERT INTO upload_events VALUES(?,?)', event_rows)
        con.execute('INSERT OR REPLACE INTO admins VALUES(?,?,?,?,?)',
                    ('bench', 'bench', shared_edits.hash_password('bench-password-123'), created, created))


def req(port, method, path, body=None, headers=None):
    with closing(http.client.HTTPConnection('127.0.0.1', port, timeout=600)) as conn:
        conn.request(method, path, body=body, headers=headers or {})
        resp = conn.getresponse()
        return resp.status, dict(resp.getheaders()), resp.read()


def measure_size(count, *, no_ocr=False):
    with tempfile.TemporaryDirectory(prefix=f'ourdays-m1-{count}-') as tmp:
        base = Path(tmp)
        album_dir, backup_dir = base / 'album', base / 'backup'
        backup_dir.mkdir()

        t0 = time.perf_counter()
        seed_album(album_dir, count)
        seed_s = time.perf_counter() - t0
        print(f'  [{count:,}] seeded in {seed_s:.2f}s', file=sys.stderr, flush=True)

        doc_check = (lambda p: {'suspected': False, 'reason': ''}) if no_ocr else None
        t0 = time.perf_counter()
        server, facts = home_album.build(album_dir, FAMILY, port=0, this_computer_only=True, document_check=doc_check)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        port, startup_s = server.server_port, time.perf_counter() - t0

        try:
            # 1. Opening a year (cold + median of 5 runs).
            year_times = []
            for _ in range(5):
                s0 = time.perf_counter()
                st, _, _ = req(port, 'GET', '/api/library/year/2026')
                assert st == 200, st
                year_times.append(time.perf_counter() - s0)

            # 2. First picture on the TV (tv.js startup sequence).
            t0 = time.perf_counter()
            assert req(port, 'GET', '/tv.html')[0] == 200
            with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
                f_lib, f_set = pool.submit(req, port, 'GET', '/api/library'), pool.submit(req, port, 'GET', '/api/settings')
                st_lib, _, lib_raw = f_lib.result()
                st_set, _, _ = f_set.result()
                assert st_lib == 200 and st_set == 200
            lib = json.loads(lib_raw)
            with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
                f_ed, f_yr = pool.submit(req, port, 'GET', '/api/album-edits'), pool.submit(req, port, 'GET', lib['years'][0]['url'])
                st_ed, _, _ = f_ed.result()
                st_yr, _, yr_raw = f_yr.result()
                assert st_ed == 200 and st_yr == 200
            first_photo = json.loads(yr_raw)['events'][0]['photos'][0]
            st, _, img_bytes = req(port, 'GET', first_photo.get('preview') or first_photo['src'])
            assert st == 200 and img_bytes.startswith(b'\xff\xd8')
            tv_first_s = time.perf_counter() - t0

            # 3. "All years" on the TV (tv.js loadEvents(ALL)).
            t0 = time.perf_counter()
            with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
                futs = [pool.submit(req, port, 'GET', '/api/album-edits')] + [pool.submit(req, port, 'GET', y['url']) for y in lib['years']]
                for f in futs:
                    assert f.result()[0] == 200
            tv_all_years_s = time.perf_counter() - t0

            # This day in earlier years, for the album's first page and the TV: a day that has photos, in a year when
            # the answer is not kept in memory, so every request does the whole search.
            memory_day = f"2100-{first_photo['date'][5:10]}"
            memory_times = []
            for _ in range(5):
                s0 = time.perf_counter()
                st, _, memory_raw = req(port, 'GET', f'/api/on-this-day?date={memory_day}')
                assert st == 200 and json.loads(memory_raw)['events'], st
                memory_times.append(time.perf_counter() - s0)

            # 4. Admin page overview (cold + warm parallel fetches from admin.js).
            st, hdrs, _ = req(port, 'POST', '/api/admin/login',
                              body=json.dumps({'name': 'bench', 'password': 'bench-password-123'}).encode(),
                              headers={'Content-Type': 'application/json'})
            assert st == 200, st
            auth = {'Cookie': next(v for k, v in hdrs.items() if k.lower() == 'set-cookie').split(';', 1)[0]}
            admin_paths = ['/api/library', '/api/admin/inbox', '/api/admin/series/wider', '/api/admin/backup']

            def run_admin_overview():
                breakdown, s_all = {}, time.perf_counter()
                with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
                    def timed_get(p):
                        s0 = time.perf_counter()
                        code, _, _ = req(port, 'GET', p, headers=auth)
                        assert code == 200, (p, code)
                        return p, time.perf_counter() - s0
                    for p, dt_s in [f.result() for f in [pool.submit(timed_get, p) for p in admin_paths]]:
                        breakdown[p] = round(dt_s, 3)
                return time.perf_counter() - s_all, breakdown

            admin_page_s, admin_breakdown = run_admin_overview()
            admin_page_warm_s, _ = run_admin_overview()

            # 5. One more photo: measure three distinct 12 MP pictures (gradient, shapes, fine texture).
            one_more = {}
            for idx, (kind, jpg) in enumerate(make_test_photos().items()):
                t0 = time.perf_counter()
                st, _, b_raw = req(port, 'POST', '/api/uploads/batches',
                                   body=json.dumps({'title': f'One more ({kind})', 'place': 'Porto', 'kind': 'day'}).encode(),
                                   headers={'Content-Type': 'application/json'})
                assert st == 201, st
                bid = json.loads(b_raw)['id']
                st, _, f_raw = req(port, 'POST', f'/api/uploads/batches/{bid}/files', body=jpg,
                                   headers={'Content-Type': 'application/octet-stream', 'X-Upload-Id': f'one-more-{kind}', 'X-File-Name': f'one-more-{kind}.jpg'})
                assert st == 202, st
                fid = json.loads(f_raw)['id']
                while True:
                    st, _, v_raw = req(port, 'GET', f'/api/uploads/batches/{bid}')
                    assert st == 200
                    file_view = json.loads(v_raw)['files'][0]
                    if file_view['status'] not in ('queued', 'processing'):
                        break
                    time.sleep(0.01)
                process_s = time.perf_counter() - t0
                assert file_view['status'] == 'ready', (kind, file_view)
                st, _, _ = req(port, 'POST', f'/api/uploads/batches/{bid}/publish',
                               body=json.dumps({'photos': [{'id': fid, 'members': ['anna'], 'date': f'2026-12-{10 + idx:02d}'}]}).encode(),
                               headers={'Content-Type': 'application/json'})
                assert st == 200, st
                total_s = time.perf_counter() - t0
                one_more[kind] = {'check_s': round(process_s, 3), 'total_s': round(total_s, 3)}

            # 6. Backup run (initial full copy + second incremental run).
            server.backup.set_folder(str(backup_dir))
            t0 = time.perf_counter()
            r1 = server.backup.run()
            backup_initial_s = time.perf_counter() - t0
            assert r1['ok'], r1
            t0 = time.perf_counter()
            r2 = server.backup.run()
            backup_incremental_s = time.perf_counter() - t0
            assert r2['ok'], r2

            return {
                'photos': count, 'events': lib['totalEvents'], 'years': len(lib['years']),
                'document_check': facts['documentCheck'],
                'seed_s': round(seed_s, 2), 'startup_s': round(startup_s, 3),
                'one_more_photos': one_more,
                'open_year_cold_s': round(year_times[0], 3), 'open_year_s': round(statistics.median(year_times), 3),
                'on_this_day_s': round(statistics.median(memory_times), 3), 'on_this_day_kb': round(len(memory_raw) / 1024, 1),
                'tv_first_picture_s': round(tv_first_s, 3), 'tv_all_years_s': round(tv_all_years_s, 3),
                'admin_page_s': round(admin_page_s, 3), 'admin_page_warm_s': round(admin_page_warm_s, 3),
                'admin_breakdown_s': admin_breakdown,
                'backup_initial_s': round(backup_initial_s, 3), 'backup_incremental_s': round(backup_incremental_s, 3),
            }
        finally:
            server.shutdown()
            thread.join(timeout=15)
            server.server_close()
            server.uploads.close()


def format_table(rows):
    headers = ['Photos', 'One more: shapes / texture / gradient (total)', 'Open a year (med)',
               'TV first picture', 'TV All years', 'On this day', 'Admin overview (cold / warm)', 'Backup (initial / incremental)']
    lines = ['| ' + ' | '.join(headers) + ' |', '| ' + ' | '.join(['---'] * len(headers)) + ' |']
    for r in rows:
        om = r['one_more_photos']
        lines.append('| ' + ' | '.join([
            f"{r['photos']:,}",
            f"{om['shapes']['total_s']:.3f}s / {om['texture']['total_s']:.3f}s / {om['gradient']['total_s']:.3f}s",
            f"{r['open_year_s']:.3f}s", f"{r['tv_first_picture_s']:.3f}s", f"{r['tv_all_years_s']:.3f}s", f"{r['on_this_day_s']:.3f}s",
            f"{r['admin_page_s']:.3f}s / {r['admin_page_warm_s']:.3f}s",
            f"{r['backup_initial_s']:.2f}s / {r['backup_incremental_s']:.2f}s",
        ]) + ' |')
    return '\n'.join(lines)


def main():
    parser = argparse.ArgumentParser(description='Measure Our Days speed at 1,000, 10,000 and 50,000 made-up photos.')
    parser.add_argument('--sizes', nargs='+', type=int, default=[1000, 10000, 50000])
    parser.add_argument('--no-ocr', action='store_true', help='Stub out document text recognition instead of running tesseract')
    parser.add_argument('--json', action='store_true', help='Print raw JSON results')
    args = parser.parse_args()
    if any(n < 1 for n in args.sizes):
        parser.error('--sizes values must be at least 1')

    meta = {'python': platform.python_version(), 'machine': platform.machine(),
            'system': platform.system(), 'cpu_count': os.cpu_count()}
    rows = []
    for n in args.sizes:
        print(f'Measuring {n:,} photos...', file=sys.stderr, flush=True)
        rows.append(measure_size(n, no_ocr=args.no_ocr))

    if args.json:
        print(json.dumps({'environment': meta, 'limits_10k': LIMITS_10K, 'results': rows}, indent=2))
    else:
        print(f"Environment: {meta['system']} {meta['machine']}, Python {meta['python']}, {meta['cpu_count']} CPUs")
        print()
        print(format_table(rows))
        print()
        for r in rows:
            print(f"{r['photos']:,} one more photo:", json.dumps(r['one_more_photos']))
            print(f"{r['photos']:,} admin breakdown:", json.dumps(r['admin_breakdown_s']))
            if r['photos'] == 10000:
                misses = [f'one_more:{k}' for k, v in r['one_more_photos'].items() if v['total_s'] > LIMITS_10K['one_more_photo_s']]
                for k in ('open_year_s', 'tv_first_picture_s'):
                    if r[k] > LIMITS_10K[k]:
                        misses.append(k)
                print('10,000-photo limit check:', 'ALL PASS' if not misses else 'MISSED ' + ', '.join(misses))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
