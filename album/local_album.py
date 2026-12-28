"""A local album to try things on: the real album service and its pages on this computer, with a made-up family
and drawn pictures. It listens on 127.0.0.1 only and holds nothing real.

    python3 local_album.py                  the example family with a few made-up events
    python3 local_album.py --empty          the same family, no photos yet
    python3 local_album.py --family FILE    another family settings file (see config/README.md)
    python3 local_album.py --folder DIR     keep the album in DIR between runs
                                            (default: a temporary folder, removed when the album stops)
    python3 local_album.py --port 8770

Open the address it prints in a browser; connect an import app to the same address (IMPORT.md). Stop with Ctrl+C.
The starting photos go in through the import routes, so the album places them the way it places any import.
"""
import argparse, collections, copy, gzip, io, json, mimetypes, os, random, re, secrets, shutil, signal, subprocess, sys, tempfile, threading, time
from pathlib import Path
from urllib.parse import unquote, urlsplit

ROOT = Path(__file__).resolve().parent
PORT = 8770
ADMIN = 'test'


def picture(seed, when, place=None, people=2, shift=0, positions=None):
    """A drawn picture with a capture time and, when `place` is given, coordinates: sky, sun, ground, a few shapes
    and `people` figures. `shift` moves one figure a little, which makes another frame of the same moment."""
    from PIL import Image, ImageDraw
    r = random.Random(seed); w, h = 1200, 800
    im = Image.new('RGB', (w, h)); d = ImageDraw.Draw(im)
    top = [r.randrange(40, 200) for _ in range(3)]; low = [min(255, c + r.randrange(30, 90)) for c in top]
    horizon = r.randrange(300, 560)
    for y in range(horizon): d.line((0, y, w, y), fill=tuple(top[i] + (low[i] - top[i]) * y // horizon for i in range(3)))
    x, y, size = r.randrange(100, w - 100), r.randrange(60, horizon - 80), r.randrange(40, 90)
    d.ellipse((x - size, y - size, x + size, y + size), fill=(250, r.randrange(190, 250), r.randrange(90, 200)))
    ground = [r.randrange(30, 150), r.randrange(90, 190), r.randrange(40, 170)]
    d.rectangle((0, horizon, w, h), fill=tuple(ground))
    for _ in range(r.randrange(2, 6)):
        a, b, c = r.randrange(0, w), r.randrange(120, 420), r.randrange(60, 260)
        shade = tuple(max(0, v - r.randrange(10, 70)) for v in ground)
        if r.random() < .5: d.polygon((a - b, horizon + 40, a, horizon - c, a + b, horizon + 40), fill=shade)
        else: d.rectangle((a, horizon - c, a + b // 2, horizon + 40), fill=shade)
    for n in range(people):
        px = r.randrange(150, w - 150) + (shift if n == 0 else 0); tall = r.randrange(220, 320)
        d.rectangle((px - 45, h - tall, px + 45, h - 20), fill=tuple(r.randrange(40, 240) for _ in range(3)))
        if positions is not None: positions.append(dict(x=px/w, y=(h-tall-45)/h, size=80/w, width=80/w, height=80/h))
        d.ellipse((px - 40, h - tall - 85, px + 40, h - tall - 5), fill=(235, 200, 170))
    return jpeg(im, when, place)


def paper(when, place=None):
    """A picture that looks like a document, so the album holds it back for a parent to look at."""
    from PIL import Image, ImageDraw, ImageFont
    im = Image.new('RGB', (1000, 1400), 'white'); d = ImageDraw.Draw(im); font = ImageFont.load_default(size=44)
    lines = ('INVOICE', 'Made-up Supplies Ltd', 'Invoice number 0000', 'Account number 0000 0000', 'IBAN XX00 0000 0000 0000', 'Total 0.00')
    for n, line in enumerate(lines): d.text((80, 100 + n * 110), line, fill='black', font=font)
    return jpeg(im, when, place)


def jpeg(im, when, place):
    from PIL import Image
    exif = Image.Exif(); exif[36867] = when.replace('-', ':').replace('T', ' ')
    if place: exif[34853] = {1: 'N' if place[0] >= 0 else 'S', 2: (abs(place[0]), 0.0, 0.0), 3: 'E' if place[1] >= 0 else 'W', 4: (abs(place[1]), 0.0, 0.0)}
    out = io.BytesIO(); im.save(out, 'JPEG', quality=90, exif=exif); return out.getvalue()


def starting_photos(family, geometry=None, draw=None):
    """What a local album starts with: a week at home, a trip with one photo taken at home meanwhile, a second trip
    with three frames of one moment, and a paper. Returns [(name, bytes, member ids)]. `draw(name, seed, people, shift)`
    draws them in another way; `people` are places in the list of members."""
    home = family.homes[-1] if family.homes else {'lat': 41.15, 'lon': -8.61}
    here = (home['lat'], home['lon']); away = (here[0] - 0.75, here[1] + 4.9); second = (here[0] + 3.69, here[1] + 8.03)
    ids = [m['id'] for m in family.members]; who = lambda *n: sorted({ids[i % len(ids)] for i in n})
    plan = [('week-1', 11, '2026-06-02T10:15:00', here, who(0, 2)), ('week-2', 12, '2026-06-02T17:40:00', here, who(1)),
            ('week-3', 13, '2026-06-04T12:05:00', here, who(2, 3)), ('week-4', 14, '2026-06-06T09:30:00', here, who(0, 1, 2, 3, 4)),
            ('week-5', 15, '2026-06-07T19:10:00', None, who(4)),                      # no place in the file
            ('trip-1', 21, '2026-07-10T11:00:00', away, who(0, 2)), ('trip-2', 22, '2026-07-10T16:20:00', away, who(3)),
            ('trip-3', 23, '2026-07-11T10:45:00', away, who(0, 2, 3)), ('trip-4', 24, '2026-07-11T18:30:00', away, who(2)),
            ('trip-5', 25, '2026-07-12T13:15:00', away, who(0, 3)),
            ('stayed-home', 26, '2026-07-11T12:00:00', here, who(1, 4)),              # taken at home during the trip
            ('garden', 32, '2026-08-16T11:20:00', second, who(0))]
    def render(name, seed, when, place, people, shift=0):
        points = []
        content = jpeg(draw(name, seed, [ids.index(m) for m in people], shift), when, place) if draw else picture(seed, when, place, len(people), shift, points)
        if geometry is not None:
            geometry.append(dict(photo=name, event=when[:10], faces=[dict(pt, person=m) for pt,m in zip(points,people)]))
        return name, content, people
    out = [render(*row) for row in plan]
    for n, shift in enumerate((0, 14, 30)):                                           # three frames, seconds apart
        out.append(render(f'jump-{n + 1}', 31, f'2026-08-15T15:00:0{n * 4}', second, who(2, 4), shift))
    out.append(('paper', paper('2026-08-17T09:00:00', here), who(1)))
    if geometry is not None: geometry.append(dict(photo='paper', event='2026-08-17', faces=[]))
    return out


HASHED_ASSET = re.compile(r'^(?:.+[.-])?[0-9a-f]{8,64}\.(?:js|css|woff2?|svg|png|jpg|webp)$')
COMPRESSIBLE_ASSET_SUFFIXES = frozenset({'.js', '.css', '.svg'})
GZIP_CACHE_MAX_BYTES = 4 * 1024 * 1024
GZIP_MAX_FILE_BYTES = 2 * 1024 * 1024


def _accepts_gzip(header):
    if not header:
        return False
    best = None
    for part in header.split(','):
        pieces = [p.strip() for p in part.split(';') if p.strip()]
        if not pieces or pieces[0].lower() not in ('gzip', 'x-gzip'):
            continue
        q = 1.0
        for param in pieces[1:]:
            k, sep, v = param.partition('=')
            if sep and k.strip().lower() == 'q':
                try:
                    q = float(v.strip())
                except ValueError:
                    q = 0.0
        best = q if best is None else max(best, q)
    return bool(best and best > 0)


class _GzipAssetCache:
    """Bounded in-memory cache of gzip-compressed public text assets, keyed by (path, mtime_ns, size)."""
    def __init__(self, max_bytes=GZIP_CACHE_MAX_BYTES):
        self.max_bytes = max_bytes
        self._lock = threading.Lock()
        self._entries = collections.OrderedDict()
        self._bytes = 0

    def get(self, path, st):
        if st.st_size <= 0 or st.st_size > GZIP_MAX_FILE_BYTES or self.max_bytes <= 0:
            return None
        key = (str(path), st.st_mtime_ns, st.st_size)
        with self._lock:
            hit = self._entries.get(key)
            if hit is not None:
                self._entries.move_to_end(key)
                return hit
        raw = path.read_bytes()
        if len(raw) != st.st_size:
            return None
        compressed = gzip.compress(raw, compresslevel=6, mtime=0)
        size = len(compressed)
        if size > self.max_bytes:
            return None
        with self._lock:
            hit = self._entries.get(key)
            if hit is not None:
                self._entries.move_to_end(key)
                return hit
            while self._entries and self._bytes + size > self.max_bytes:
                _, old = self._entries.popitem(last=False)
                self._bytes -= len(old)
            self._entries[key] = compressed
            self._bytes += size
        return compressed


def _media_rel(web, url):
    if not isinstance(url, str) or not url.lower().startswith('/media/'): return None
    try:
        target = (web / unquote(url.split('?', 1)[0]).lstrip('/')).resolve()
        if web in target.parents: return target.relative_to(web).as_posix().lower()
    except (OSError, ValueError):
        pass
    return None


_DIR_LIST_CACHE = {}
_DIR_LIST_LOCK = threading.Lock()


def _exact_dir_contains(directory, name):
    try:
        mtime = directory.stat().st_mtime_ns
    except OSError:
        return False
    key = str(directory)
    with _DIR_LIST_LOCK:
        cached = _DIR_LIST_CACHE.get(key)
    if cached is not None and cached[0] == mtime and name in cached[1]:
        return True
    try:
        names = frozenset(os.listdir(directory))
    except OSError:
        return False
    with _DIR_LIST_LOCK:
        if len(_DIR_LIST_CACHE) > 256:
            _DIR_LIST_CACHE.clear()
        _DIR_LIST_CACHE[key] = (mtime, names)
    return name in names


def _exact_web_target(web, raw_rel):
    """Resolve `raw_rel` inside `web` only when every path segment matches on-disk letter case."""
    if not raw_rel or '\\' in raw_rel:
        return None, ''
    parts = [seg for seg in raw_rel.split('/') if seg]
    if not parts or any(seg in ('.', '..') for seg in parts):
        return None, ''
    target = (web / '/'.join(parts)).resolve()
    if web not in target.parents or not target.is_file():
        return None, ''
    cur = web
    for seg in parts:
        if not _exact_dir_contains(cur, seg):
            return None, ''
        cur = cur / seg
    if cur.resolve() != target:
        return None, ''
    return target, '/'.join(parts)


def local_handler(base, web, *, gzip_cache_bytes=GZIP_CACHE_MAX_BYTES):
    web = web.resolve()
    assets_dir = web / 'assets'
    gate_lock = threading.RLock()
    gate_state = {'fp': None, 'assets_mark': None, 'disk_refs': frozenset(), 'blocked': frozenset()}
    json_cache = {'stamp': None, 'entries': {}}
    gzip_cache = _GzipAssetCache(gzip_cache_bytes)
    etag_matches = getattr(sys.modules.get(base.__module__), 'etag_matches', None)
    if etag_matches is None:
        from hosting.shared_edits import etag_matches

    def current_assets_mark():
        try:
            if not assets_dir.is_dir(): return ()
            return tuple(sorted(
                (p.name, p.stat().st_mtime_ns, p.stat().st_size)
                for p in assets_dir.iterdir()
                if p.name.lower().endswith('.json') and p.is_file()
            ))
        except OSError:
            return ()

    def disk_media_refs(mark):
        if gate_state['assets_mark'] == mark: return gate_state['disk_refs']
        refs = set()
        for name, _, _ in mark:
            try: raw = json.loads((assets_dir / name).read_text(encoding='utf-8'))
            except (OSError, ValueError): continue
            if isinstance(raw, dict) and isinstance(raw.get('events'), list):
                for ev in raw['events']:
                    if not isinstance(ev, dict): continue
                    for p in ev.get('photos', ()):
                        if not isinstance(p, dict): continue
                        for field in ('src', 'preview', 'thumb'):
                            rel = _media_rel(web, p.get(field, ''))
                            if rel: refs.add(rel)
        return frozenset(refs)

    def blocked_media(admin):
        fp = admin.fingerprint()
        mark = current_assets_mark()
        if gate_state['fp'] == fp and gate_state['assets_mark'] == mark:
            return gate_state['blocked']
        with gate_lock:
            fp = admin.fingerprint()
            mark = current_assets_mark()
            if gate_state['fp'] == fp and gate_state['assets_mark'] == mark:
                return gate_state['blocked']
            disk_refs = disk_media_refs(mark)
            hidden = admin.hidden_ids()
            uploads = getattr(admin.store, 'uploads', None)
            events = uploads._events_readonly() if uploads and hasattr(uploads, '_events_readonly') else admin.store.events()
            referenced = set(disk_refs); visible = set()
            for ev in admin.store.base_events:
                for p in ev.get('photos', ()):
                    for field in ('src', 'preview', 'thumb'):
                        rel = _media_rel(web, p.get(field, ''))
                        if rel: referenced.add(rel)
            for ev in events:
                deleted = bool(ev.get('deleted'))
                ev_hidden = set(ev.get('hiddenPhotos', ())) | hidden
                for p in ev.get('photos', ()):
                    shown = (not deleted) and (p['id'] not in ev_hidden)
                    for field in ('src', 'preview', 'thumb'):
                        rel = _media_rel(web, p.get(field, ''))
                        if rel:
                            referenced.add(rel)
                            if shown: visible.add(rel)
            blocked = frozenset(referenced - visible)
            gate_state['disk_refs'] = disk_refs
            gate_state['assets_mark'] = mark
            gate_state['blocked'] = blocked
            gate_state['fp'] = fp
            return blocked

    def filter_year_events(admin, raw_events):
        edits = admin.store.all()
        uploads = getattr(admin.store, 'uploads', None)
        live_list = uploads._events_readonly() if uploads and hasattr(uploads, '_events_readonly') else admin.store.events()
        live_map = {e['id']: e for e in live_list}
        prepared = []
        for raw_e in raw_events:
            if not isinstance(raw_e, dict) or 'id' not in raw_e: continue
            eid = raw_e['id']
            edit = edits.get(eid, {})
            live_e = live_map.get(eid)
            if raw_e.get('deleted') or edit.get('deleted') or (live_e is not None and live_e.get('deleted')):
                continue
            ev = copy.deepcopy(raw_e)
            if edit:
                admin.store.apply_title(ev, edit)
                for field in ('place', 'notes'):
                    if field in edit: ev[field] = edit[field]
            ev_hidden = set(ev.get('hiddenPhotos', ())) | set(edit.get('hiddenPhotos', ()))
            if live_e is not None: ev_hidden.update(live_e.get('hiddenPhotos', ()))
            if ev_hidden: ev['hiddenPhotos'] = sorted(ev_hidden)
            prepared.append(ev)
        projected = admin.public_year(prepared) if prepared else []
        out = []
        for ev in projected:
            if ev.get('deleted'): continue
            ev = dict(ev); ev.pop('hiddenPhotos', None)
            out.append(ev)
        return out

    def filtered_archive_bytes(admin, target, rel):
        db_stamp = (admin.projection_stamp() if hasattr(admin, 'projection_stamp') else None) or admin.fingerprint()
        stamp = (db_stamp, current_assets_mark())
        st = target.stat(); file_mark = (rel, st.st_mtime_ns, st.st_size)
        with gate_lock:
            if json_cache['stamp'] != stamp:
                json_cache['entries'].clear(); json_cache['stamp'] = stamp
            hit = json_cache['entries'].get(file_mark)
        if hit is not None: return hit
        try: data = json.loads(target.read_text(encoding='utf-8'))
        except (OSError, ValueError): return None
        if not isinstance(data, dict): return None
        if isinstance(data.get('events'), list):
            data = {**data, 'events': filter_year_events(admin, data['events'])}
        elif isinstance(data.get('years'), list):
            uploads = getattr(admin.store, 'uploads', None)
            new_years = []
            for y in data['years']:
                if not isinstance(y, dict) or not isinstance(y.get('url'), str):
                    new_years.append(y); continue
                ypath = (web / unquote(y['url']).lstrip('/')).resolve()
                if web not in ypath.parents or not ypath.is_file():
                    new_years.append(y); continue
                try: yraw = json.loads(ypath.read_text(encoding='utf-8'))
                except (OSError, ValueError): new_years.append(y); continue
                evs = filter_year_events(admin, yraw.get('events', ())) if isinstance(yraw, dict) else []
                facets = {}; places = {}; count = 0; ev_count = 0; trip_count = 0
                for ev in evs:
                    photos = ev.get('photos', ())
                    if photos:
                        ev_count += 1
                        if ev.get('kind') == 'trip': trip_count += 1
                    for p in photos:
                        place = p.get('country') or 'No location'
                        key = (','.join(uploads.family_rules.family(p)) if uploads else '') or (':pet' if p.get('pet') is True else '')
                        places[place] = places.get(place, 0) + 1
                        grp = facets.setdefault(place, {}); grp[key] = grp.get(key, 0) + 1
                        count += 1
                ny = dict(y, photos=count, events=ev_count, trips=trip_count)
                if 'facets' in ny: ny['facets'] = facets
                if 'places' in ny: ny['places'] = places
                new_years.append(ny)
            data = {**data, 'years': new_years}
            if 'totalPhotos' in data: data['totalPhotos'] = sum(y.get('photos', 0) for y in new_years if isinstance(y, dict))
            if 'totalEvents' in data: data['totalEvents'] = sum(y.get('events', 0) for y in new_years if isinstance(y, dict))
            data['totalTrips'] = sum(y.get('trips', 0) for y in new_years if isinstance(y, dict))
        body = json.dumps(data, ensure_ascii=False).encode('utf-8')
        with gate_lock:
            if json_cache['stamp'] == stamp: json_cache['entries'][file_mark] = body
        return body

    class Local(base):
        """The album service, which here also hands out the pages. At home a web server in front of it does that."""
        protocol_version = 'HTTP/1.1'
        asset_gzip_cache = gzip_cache
        def _stream_gzip_asset(self, path, content_type, cache):
            try:
                st = path.stat()
            except OSError:
                return False
            if st.st_size <= 0 or st.st_size > GZIP_MAX_FILE_BYTES:
                return False
            tag = f'"{st.st_mtime_ns:x}-{st.st_size:x}-gzip"'
            if etag_matches(self.headers.get('If-None-Match'), tag):
                self.send_response(304)
                self.send_header('Cache-Control', cache)
                self.send_header('ETag', tag)
                self.send_header('Vary', 'Accept-Encoding')
                self.end_headers()
                return True
            try:
                gz = gzip_cache.get(path, st)
            except OSError:
                return False
            if gz is None:
                return False
            self.send_response(200)
            self.send_header('Content-Type', content_type)
            self.send_header('Content-Encoding', 'gzip')
            self.send_header('Content-Length', str(len(gz)))
            self.send_header('Cache-Control', cache)
            self.send_header('ETag', tag)
            self.send_header('Vary', 'Accept-Encoding')
            self.send_header('X-Content-Type-Options', 'nosniff')
            self.end_headers()
            if self.command != 'HEAD':
                self._write_body(gz)
            return True

        def do_HEAD(self):
            # The signed TV launcher probes its page before navigating. Never
            # dispatch a HEAD request to the API, downloads or media handlers.
            if urlsplit(self.path).path != '/tv.html':
                return self.send_error(501, "Unsupported method ('HEAD')")
            self.do_GET()

        def do_GET(self):
            path = urlsplit(self.path).path
            if path.startswith('/api/'): return super().do_GET()
            if not self.allowed(): return
            target, rel = _exact_web_target(web, unquote(path).lstrip('/') or 'index.html')
            if target is None: return self.reply(404, {'error': 'Not found'})
            rel_low = rel.lower()
            admin = getattr(self.server, 'admin', None)
            kind = mimetypes.guess_type(target.name)[0] or 'application/octet-stream'
            if kind.startswith('text/') or kind.endswith(('json', 'javascript')): kind += '; charset=utf-8'
            if rel_low.startswith('media/'):
                if admin is not None and rel_low in blocked_media(admin):
                    if not (self.from_lan() and admin.valid(self.admin_token())):
                        return self.reply(404, {'error': 'Not found'})
                    return self.stream_file(target, kind, 'private, no-store', headers=[('X-Robots-Tag', 'noindex, nofollow')])
                return self.stream_file(target, kind, 'no-store', use_etag=True)
            if rel_low.startswith('assets/') and rel_low.endswith('.json') and admin is not None and not (self.from_lan() and admin.valid(self.admin_token())):
                filtered = filtered_archive_bytes(admin, target, rel)
                if filtered is not None:
                    self.send_response(200); self.send_header('Content-Type', kind); self.send_header('Content-Length', str(len(filtered)))
                    self.send_header('Cache-Control', 'no-store'); self.end_headers()
                    self._write_body(filtered)
                    return
            if rel_low.startswith('assets/') and HASHED_ASSET.fullmatch(target.name):
                cache = 'public, max-age=31536000, immutable'
                if target.suffix.lower() in COMPRESSIBLE_ASSET_SUFFIXES:
                    if not self.headers.get('Range') and _accepts_gzip(self.headers.get('Accept-Encoding', '')):
                        if self._stream_gzip_asset(target, kind, cache):
                            return
                    return self.stream_file(target, kind, cache, use_etag=True, headers=[('Vary', 'Accept-Encoding')])
                return self.stream_file(target, kind, cache, use_etag=True)
            self.stream_file(target, kind, 'no-store')
    return Local


def build_pages(work, web, family, catalog='/assets/manifest.json'):
    """Build the pages for `family` into `web`, the way a home server's build does. The build writes the family's
    names into the page sources, so it runs on a copy in `work` and leaves this checkout as it is."""
    shutil.rmtree(work, ignore_errors=True); (work / 'config').mkdir(parents=True); (work / 'hosting').mkdir()
    for name in ('dist', 'locales'): shutil.copytree(ROOT / name, work / name)
    for name in ('refresh_static_frontend.py', 'build_locales.py', 'album_config.py', 'hosting/home_rules.py', 'hosting/edit_rules.py', 'hosting/agent_upload.py', 'config/family.example.json'): shutil.copy2(ROOT / name, work / name)
    code = 'import sys, pathlib, refresh_static_frontend as pages; pages.OUT = pathlib.Path(sys.argv[1]); pages.frontend(sys.argv[2])'
    done = subprocess.run([sys.executable, '-X', 'utf8', '-B', '-c', code, str(web), catalog], cwd=work, env={**os.environ, 'ALBUM_CONFIG': str(family)}, capture_output=True, text=True, encoding='utf-8', errors='replace')
    if done.returncode: raise RuntimeError('The pages could not be built: ' + done.stderr.strip()[-600:])
    shutil.rmtree(work, ignore_errors=True)


def build(folder, family=None, empty=False, port=PORT, document_check=None, full=False, bind='127.0.0.1'):
    """Build the album in `folder` (pages, settings, database, starting photos) and return (server, facts). The server
    is ready but not yet serving: call serve_forever(). `document_check`: a stand-in for text recognition, given a
    picture's path; left out, the album uses tesseract, or holds nothing back as a document where it is not installed.
    `full`: also the invented years of demo_photos.py, for people who look at the demo; tests start with the short set.
    `bind`: only the demo in a container (container.py) listens elsewhere, because its callers come through a published port."""
    folder = Path(folder); web = folder / 'web'; db = folder / 'album.sqlite3'
    family = Path(family).resolve() if family else ROOT / 'config/family.example.json'
    sys.path.insert(0, str(ROOT))
    import album_config
    from hosting import shared_edits, uploads
    settings = album_config.load(family); raw = json.loads(family.read_text(encoding='utf-8-sig'))
    (web / 'assets').mkdir(parents=True, exist_ok=True); (web / 'media').mkdir(exist_ok=True)
    if not (web / 'assets/manifest.json').exists(): (web / 'assets/manifest.json').write_text(json.dumps({'schema': 2, 'years': []}), encoding='utf-8')
    build_pages(folder / 'pages-build', web, family)
    server = shared_edits.serve(web, db, port, hosts={'127.0.0.1', 'localhost'}, uploads=True, bind=bind)
    server.RequestHandlerClass = local_handler(shared_edits.Handler, web)
    store = server.uploads; uploads.save_homes(db, raw, startup=True)
    checks = 'a stand-in' if document_check else 'on (tesseract)' if store.available else 'off (optional; the demo works without it, and documents are not held back in the demo)'
    if document_check or not store.available:
        store.ocr_function = document_check or (lambda path: {'suspected': False, 'reason': ''}); store.available = True; store.wake.set()
    password = secrets.token_urlsafe(9); stamp = shared_edits.now()
    with server.store.connect() as con:      # a test administrator, with a new password every start
        if con.execute('UPDATE admins SET hash=?,updated_at=? WHERE key=?', (shared_edits.hash_password(password), stamp, ADMIN)).rowcount == 0:
            con.execute('INSERT INTO admins VALUES(?,?,?,?,?)', (ADMIN, ADMIN, shared_edits.hash_password(password), stamp, stamp))
    wait(lambda: store.index_ready, 'the album index')
    with store.connect() as con: fresh = con.execute('SELECT count(*) FROM upload_files').fetchone()[0] == 0
    if fresh and not empty:
        batch = store.create_import({'source': 'local-album', 'library': 'made-up'})['id']; photos = []
        if full:
            import demo_photos
            photos = starting_photos(settings, draw=demo_photos.first_look) + demo_photos.more_photos(settings, jpeg)
        else: photos = starting_photos(settings)
        for name, content, people in photos:
            store.receive(batch, name, name + '.jpg', io.BytesIO(content), len(content), uploads.clean_hints(name + '/made-up', '2026-09-01T00:00:00Z'))
        wait(lambda: not any(f['status'] in ('queued', 'processing') for f in store.batch(batch)['files']), 'the starting photos')
        # A known test invoice must never become the front cover on machines without OCR.
        held = {f['upload'] for f in store.batch(batch)['files'] if f['status'] == 'document'}
        server.admin.import_finish(batch, {'photos': [{'id': name, 'members': people, 'pet': False}
                                                      for name, _, people in photos if name != 'paper' or name in held]})
    totals = store.catalog()
    facts = {'address': f'http://127.0.0.1:{server.server_address[1]}', 'album': settings.title[settings.source_language],
             'members': [album_config.primary_name(m['name'], settings.source_language) for m in settings.members], 'photos': totals['totalPhotos'], 'events': totals['totalEvents'],
             'waiting': len(server.admin.held_sorted(fresh=True) or []), 'documentCheck': checks, 'admin': ADMIN, 'password': password}
    return server, facts


def wait(done, what, seconds=180):
    limit = time.monotonic() + seconds
    while not done():
        if time.monotonic() > limit: raise RuntimeError(f'Gave up waiting for {what}')
        time.sleep(.05)


def plain_output():
    """A letter the console cannot show is printed as \\uXXXX instead of stopping the program: a Windows console with
    output sent to a file, for a family whose names are not in its alphabet."""
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, 'reconfigure'): stream.reconfigure(errors='backslashreplace')


def startup_lines(facts, folder, kept=False):
    """Lines printed when the interactive demo starts."""
    return [
        f"Local album \"{facts['album']}\" is running: {facts['address']}/   (opens directly, no sign-in needed)",
        f"  TV view: {facts['address']}/tv.html   (arrow keys, Enter, Esc/Backspace)",
        f"  made-up family: {', '.join(facts['members'])}",
        f"  {facts['photos']} photos in {facts['events']} events; {facts['waiting']} waiting on the admin page",
        f"  document check: {facts['documentCheck']}",
        f"  admin page (optional, only for /admin.html): {facts['address']}/admin.html   name: {facts['admin']}   password: {facts['password']}",
        f"  import app: connect it to {facts['address']}",
        f"  kept in: {folder}" + ('' if kept else '   (removed when the album stops)'),
        'Stop with Ctrl+C.',
    ]


def main(argv=None, bind='127.0.0.1'):
    plain_output()
    p = argparse.ArgumentParser(description='A local album to try things on, with a made-up family. 127.0.0.1 only.')
    p.add_argument('--family', help='a family settings file; default: the example family')
    p.add_argument('--folder', help='keep the album here between runs; default: a temporary folder, removed at the end')
    p.add_argument('--empty', action='store_true', help='start without photos')
    p.add_argument('--port', type=int, default=PORT)
    p.add_argument('--demo-positions', type=Path, help='write the fictional geometry only, without starting a server')
    a = p.parse_args(argv)
    if a.demo_positions:
        import album_config
        if a.family or a.folder or a.empty: p.error('Choose the built-in demo only')
        geometry = []
        starting_photos(album_config.load(ROOT/'config/family.example.json'), geometry)
        with a.demo_positions.open('x', encoding='utf-8') as out:
            json.dump(geometry, out)
        return
    folder = Path(a.folder).resolve() if a.folder else Path(tempfile.mkdtemp(prefix='ourdays-local-album-'))
    folder.mkdir(parents=True, exist_ok=True)
    def stop(*_): raise KeyboardInterrupt      # a plain stop request ends it as Ctrl+C does, so the folder is removed
    signal.signal(signal.SIGTERM, stop)
    try:
        try: server, facts = build(folder, a.family, a.empty, a.port, full=True, bind=bind)
        except OSError as e:
            if e.errno in (48, 98): sys.exit(f'Port {a.port} is taken. Stop the other album, or pass --port with another number.')
            raise
        for line in startup_lines(facts, folder, kept=bool(a.folder)):
            print(line, flush=True)
        try: server.serve_forever()
        except KeyboardInterrupt: print()
        finally:
            video = getattr(getattr(server, 'admin', None), 'highlight_video', None)
            if video: video.close()
            server.server_close(); server.uploads.close()
    finally:
        if not a.folder: shutil.rmtree(folder, ignore_errors=True)


if __name__ == '__main__':
    main()
