"""Fast paths and read-only caches for /api/admin/inbox and Sort imports (/api/admin/held)."""
import contextlib
import json

if __package__:
    from . import home_refs, home_rules, trip_questions
else:
    import home_refs, home_rules, trip_questions


def ensure_indexes(con):
    """Partial expression indexes used by /api/admin/inbox and Sort imports (/api/admin/held)."""
    con.executescript("""
        CREATE INDEX IF NOT EXISTS idx_upload_files_held_batch
          ON upload_files(json_extract(payload,'$.held.batch'))
          WHERE json_extract(payload,'$.held.batch') IS NOT NULL;
        CREATE INDEX IF NOT EXISTS idx_upload_files_trip_meta
          ON upload_files(status)
          WHERE json_extract(payload,'$.cameraKey') IS NOT NULL
             OR json_extract(payload,'$.gpsErrorM') IS NOT NULL;
        CREATE INDEX IF NOT EXISTS idx_upload_files_published_hash
          ON upload_files(status,json_extract(payload,'$.fingerprint.hash'),id)
          WHERE status='published' AND json_extract(payload,'$.fingerprint.hash') IS NOT NULL;
    """)


def held_unsorted(con, album):
    """Non-screening held upload classification with batched candidate fingerprint lookup."""
    import datetime as dt
    if __package__:
        from .uploads import COPY_SCORE, FRAME_SECONDS, similarity
    else:
        from uploads import COPY_SCORE, FRAME_SECONDS, similarity

    def moment(value):
        try:
            return dt.datetime.fromisoformat(str(value)[:19])
        except ValueError:
            return None

    rows = con.execute(
        "SELECT id,batch,status,json_extract(payload,'$.fingerprint'),json_extract(payload,'$.similar'),"
        "json_extract(payload,'$.date'),json_extract(payload,'$.petFound'),json_extract(payload,'$.awaitPeople'),"
        "json_extract(payload,'$.guess') FROM upload_files WHERE status IN ('similar','document') ORDER BY rowid"
    ).fetchall()
    prints = prefetch_held(con, rows, album)
    out = []
    for ident, batch, status, fp, similar, date, pet, awaiting, guess in rows:
        if pet or awaiting or (guess and not date):
            out.append(dict(id=ident, batch=batch, status=status, date=date or '', group='unsure', twin='', score=None,
                            petFound=bool(pet), **({'guess': guess} if guess and not date else {})))
            continue
        fp = json.loads(fp) if fp else None
        taken = moment(date)
        near = []
        for c in json.loads(similar) if fp and similar else []:
            key = 'upload-' + c['id'] if 'batch' in c else c['id']
            if key not in album or not prints.get(key):
                continue
            score = similarity(fp, prints[key])
            if score is None:
                continue
            other = moment(album[key][1].get('date'))
            near.append((score, abs((taken - other).total_seconds()) if taken and other else None, key, album[key][2]))
        near.sort(key=lambda n: n[0])
        copy = next((n for n in near if n[0] < COPY_SCORE), None)
        frame = next((n for n in near if not n[3] and n[1] is not None and n[1] <= FRAME_SECONDS), None)
        twin = copy or frame or next((n for n in near if not n[3]), None)
        out.append({'id': ident, 'batch': batch, 'status': status, 'date': date or '',
                    'group': 'copy' if copy else 'frame' if frame else 'unsure',
                    'twin': twin[2] if twin else '', 'score': round(twin[0], 2) if twin else None})
    return out


def prefetch_held(con, rows, album):
    """Batch-load candidate twin fingerprints referenced by held upload rows."""
    needed = {
        'upload-' + c['id'] if 'batch' in c else c['id']
        for _, _, _, fp, similar, _, pet, awaiting, _ in rows
        if not pet and not awaiting and fp and similar
        for c in json.loads(similar)
    } & album.keys()
    return held_batch_prints(con, needed) if needed else {}


def album_index(admin):
    """Read-only {photo id: (event, photo, hidden)} cached per album fingerprint without cloning all photo dicts."""
    uploads = getattr(admin.store, 'uploads', None)
    if uploads is None:
        hidden = admin.hidden_ids()
        index = {}
        for event in admin.store.events():
            if event.get('deleted'):
                continue
            for photo in event['photos']:
                index.setdefault(photo['id'], (event, photo, photo['id'] in hidden))
        return index
    events = uploads._events_readonly()
    key = (admin.fingerprint(), id(events))
    cached = getattr(admin, '_album_index_cache', None)
    if cached is not None and cached[0] == key:
        return cached[1]
    hidden = admin.hidden_ids()
    index = {}
    for event in events:
        if event.get('deleted'):
            continue
        for photo in event['photos']:
            index.setdefault(photo['id'], (event, photo, photo['id'] in hidden))
    admin._album_index_cache = (key, index)
    return index


def held_batch_prints(con, keys):
    """Batch-load fingerprints for candidate twins referenced by held uploads."""
    prints = {}
    upload_ids = sorted({k[7:] for k in keys if k.startswith('upload-')})
    static_ids = sorted({k for k in keys if not k.startswith('upload-')})
    for start in range(0, len(upload_ids), 500):
        chunk = upload_ids[start:start + 500]
        marks = ','.join('?' * len(chunk))
        for ident, raw in con.execute(
            f"SELECT id,json_extract(payload,'$.fingerprint') FROM upload_files WHERE status='published' AND id IN ({marks})",
            chunk,
        ):
            prints['upload-' + ident] = json.loads(raw) if raw else None
    for start in range(0, len(static_ids), 500):
        chunk = static_ids[start:start + 500]
        marks = ','.join('?' * len(chunk))
        for ident, raw in con.execute(f"SELECT id,payload FROM photo_fingerprints WHERE id IN ({marks})", chunk):
            prints[ident] = json.loads(raw) if raw else None
    for k in keys:
        prints.setdefault(k, None)
    return prints


def current_matches(admin, rows, index):
    """Two-stage look-alike recheck: scan only 64-bit hashes first, then load full RGB fingerprints only for
    Hamming-distance <= 8 candidates. Returns identical ({held_id: photo_id}, seen_count) as scanning full payloads."""
    missing = [i['id'] for i in rows if i['status'] == 'similar' and (i['twin'] not in index or index[i['twin']][2])]
    if not missing:
        return {}, 0
    key = (admin.held_key(), tuple(missing))
    cache = getattr(admin, 'match_cache', None)
    if cache and cache[0] == key:
        return cache[1]
    if __package__:
        from .uploads import similarity
    else:
        from uploads import similarity

    seen = set()
    queries = {}
    buckets = [{} for _ in range(9)]
    candidates = {}
    with contextlib.closing(admin.store.uploads.connect()) as db:
        for ident in missing:
            row = db.execute("SELECT json_extract(payload,'$.fingerprint') FROM upload_files WHERE id=? AND status='similar'", (ident,)).fetchone()
            if not row or not row[0]:
                continue
            fp = json.loads(row[0])
            bits = int(fp['hash'], 16)
            queries[ident] = (bits, fp)
            b = bits
            for j in range(8):
                buckets[j].setdefault(b & 127, []).append(ident)
                b >>= 7
            buckets[8].setdefault(b & 255, []).append(ident)
        # Stage 1: scan hashes only (separate queries so SQLite uses covering index idx_upload_files_published_hash).
        b0, b1, b2, b3, b4, b5, b6, b7, b8 = buckets
        for query in (
            "SELECT id,json_extract(payload,'$.hash') FROM photo_fingerprints",
            "SELECT 'upload-'||id,json_extract(payload,'$.fingerprint.hash') FROM upload_files "
            "WHERE status='published' AND json_extract(payload,'$.fingerprint.hash') IS NOT NULL",
        ):
            for other, h in db.execute(query):
                if not h or other not in index or index[other][2]:
                    continue
                seen.add(other)
                bits = int(h, 16)
                near = None
                for hits in (
                    b0.get(bits & 127), b1.get((bits >> 7) & 127), b2.get((bits >> 14) & 127),
                    b3.get((bits >> 21) & 127), b4.get((bits >> 28) & 127), b5.get((bits >> 35) & 127),
                    b6.get((bits >> 42) & 127), b7.get((bits >> 49) & 127), b8.get((bits >> 56) & 255),
                ):
                    if hits:
                        if near is None:
                            near = set(hits)
                        else:
                            near.update(hits)
                if near is None:
                    continue
                hit = None
                for ident in near:
                    if (bits ^ queries[ident][0]).bit_count() <= 8:
                        if hit is None:
                            hit = candidates.setdefault(other, [])
                        hit.append(ident)
        # Stage 2: load full fingerprints ONLY for Hamming-close candidates.
        matches = {}
        if candidates:
            prints = held_batch_prints(db, candidates.keys())
            for other, idents in candidates.items():
                candidate = prints.get(other)
                if not candidate:
                    continue
                for ident in idents:
                    score = similarity(queries[ident][1], candidate)
                    if score is not None and (ident not in matches or score < matches[ident][0]):
                        matches[ident] = (score, other)
    result = ({k: p for k, (_, p) in matches.items()}, len(seen))
    admin.match_cache = key, result
    return result


def short_home_offer_cached(admin, db):
    """Cache Overview's one-time short-home-events count until relevant settings, events or references change."""
    if not getattr(admin.store, 'uploads', None):
        return 0
    if db.execute("SELECT 1 FROM settings WHERE key='overview.shortHomeOfferDone' AND value='true'").fetchone():
        return 0
    ref_counts = tuple(
        db.execute(f'SELECT count(*) FROM {table}').fetchone()[0]
        if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)).fetchone() else 0
        for table in ('photo_stacks', 'series', 'event_series_choices', 'event_cover_vote')
    )
    key = (
        trip_questions.source(db),
        home_rules.digest(db.execute(
            "SELECT key,value FROM settings WHERE key IN ('homes','overview.shortHomeOfferDone') ORDER BY key"
        ).fetchall()),
        db.execute('SELECT count(*),coalesce(max(updated_at),""),coalesce(sum(revision),0) FROM edits').fetchone(),
        ref_counts,
        admin.fingerprint(db),
    )
    cached = getattr(admin, '_short_home_cache', None)
    if cached is not None and cached[0] == key:
        return cached[1]
    count = home_refs.short_home_offer(db, admin.store.uploads, admin.hidden_ids())
    admin._short_home_cache = (key, count)
    return count


def inbox_new(admin):
    """Lightweight subset of /api/admin/inbox for the New photos badge (?part=new): only review + held + video."""
    with contextlib.closing(admin.store.connect()) as db:
        review = db.execute("SELECT count(*) FROM review_items WHERE state='open'").fetchone()[0]
    held = {'copy': 0, 'frame': 0, 'unsure': 0}
    for item in admin.held_for_review() or []:
        held[item['group']] += 1
    if getattr(admin.store, 'uploads', None):
        if __package__:
            from . import video_review
        else:
            import video_review
        with contextlib.closing(admin.store.uploads.connect()) as db:
            films = video_review.waiting(db)
        if films:
            held['video'] = films
    return {'review': review, 'held': held, 'total': review + sum(held.values())}
