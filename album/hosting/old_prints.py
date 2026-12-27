"""Private suggestions for undated, finished imports. Only an administrator can publish."""
from contextlib import closing
import hashlib
import hmac
import json
import sqlite3

if __package__:
    from . import people_generation, people_input
else:
    import people_generation, people_input


def appearance(rgb):
    """Use the existing 16 by 16 colour sample. No originals, age estimates or new model."""
    if not isinstance(rgb, list) or len(rgb) != 768 or not all(type(v) is int and 0 <= v <= 255 for v in rgb):
        return ''
    # Ignore the outside edge (scanner bed, border). A soft or blurry picture
    # alone is weak evidence. Require detail and consistently low chroma or
    # warm paper tones, as well as a face checked separately.
    samples = [rgb[k:k+3] for k in range(0, 768, 3) if 0 < k//48 < 15 and 0 < (k//3)%16 < 15]
    levels = sorted((r + 2*g + b)//4 for r,g,b in samples)
    if levels[-10] - levels[9] < 38:
        return ''
    chroma = sorted(max(p) - min(p) for p in samples)
    if chroma[-10] <= 12:
        return 'mono'
    if chroma[-10] <= 62 and sum(8 <= r-b <= 72 and r >= g >= b for r,g,b in samples) >= 160:
        return 'sepia'
    return ''


def faces(admin, db, ids):
    if not ids or getattr(admin.store, 'recognition_block', None):
        return {}
    # A decision on page one dirties the identity plan. Keep using only the
    # last published face presence for unchanged files while that plan catches
    # up. Never read a suggested name or infer permission to publish from it.
    row = db.execute('SELECT active FROM people_generation').fetchone()
    if not row or not row[0]:
        return {}
    try:
        path = people_generation.filename(admin.store.db, row[0])
        if path.is_symlink() or not path.is_file():
            return {}
        with closing(sqlite3.connect(path.absolute().as_uri()+'?mode=ro', uri=True)) as index:
            return dict(index.execute("""SELECT DISTINCT image.photo,stamp FROM image JOIN face USING(photo)
                       WHERE strong=1 AND image.photo IN (SELECT value FROM json_each(?))""",
                       (json.dumps(['upload-'+i for i in ids]),)))
    except (OSError, sqlite3.Error, ValueError):
        return {}  # Keep the manual undated list available during rebuilds.


def available(admin, db, ids, *, documents=False, chosen=False):
    """Keep the two review paths disjoint. Both require all independent checks.

    `chosen`: an administrator ticked these pictures as old photos. Then a recorded date (the day somebody photographed the
    print again), a look-alike, a pet or an earlier decision about documents does not matter. A private picture never
    passes here, and neither does a hidden or reported one."""
    uploads = admin.store.uploads
    if not ids or not uploads.screening:
        return {}
    rows = db.execute("""SELECT f.id,f.batch,f.payload FROM upload_files f JOIN upload_batches b ON b.id=f.batch
        WHERE f.id IN (SELECT value FROM json_each(?)) AND f.status=? AND b.published=1
        AND json_type(b.payload,'$.import')='object' AND NOT coalesce(json_extract(b.payload,'$.discarded'),0)
        AND json_extract(f.payload,'$.privacy')='clear' AND json_extract(f.payload,'$.privacyReview') IS NULL
        AND ((?=1 AND coalesce(json_extract(f.payload,'$.documentReview'),'ordinary')='ordinary')
          OR ?=1 OR (?=0 AND coalesce(json_extract(f.payload,'$.date'),'')=''
              AND json_type(f.payload,'$.document.suspected')='false'
              AND NOT coalesce(json_extract(f.payload,'$.document.screenshot'),0)
              AND json_extract(f.payload,'$.documentReview') IS NULL))
        AND (?=1 OR NOT coalesce(json_extract(f.payload,'$.petFound'),0))
        AND NOT EXISTS(SELECT 1 FROM photo_hold WHERE photo='upload-'||f.id AND released IS NULL)
        AND NOT EXISTS(SELECT 1 FROM import_hidden WHERE batch=f.batch)
        AND NOT EXISTS(SELECT 1 FROM admin_purged WHERE photo='upload-'||f.id)
        AND NOT EXISTS(SELECT 1 FROM review_items WHERE photo='upload-'||f.id AND state='open')
        ORDER BY f.id""", (json.dumps(sorted(ids)), 'document' if documents else 'similar',
                            int(documents), int(chosen), int(documents), int(chosen)))
    result = {}
    for ident,batch,raw in rows:
        try:
            stamp = people_input.stamp(uploads.media(ident,'full'))
            preview = people_input.stamp(uploads.media(ident,'thumb'))
        except (OSError, LookupError):
            continue
        data = json.loads(raw)
        if not chosen and (data.get('pet') or data.get('similar') or (not documents and data.get('date') not in ('',None))):
            continue
        sample = data.get('fingerprint') or {}
        visual = appearance(sample.get('rgb')) if 'lat' not in data and 'lon' not in data else ''
        # What the administrator has seen and decided about. Other notes of the album in `raw` change by themselves, and the
        # conditions above are asked again before anything is added.
        seen = [data.get(key) for key in ('date', 'guess', 'document', 'privacy')]
        proof = hmac.new(admin.recheck_key, json.dumps([documents,ident,batch,seen,stamp,preview]).encode(), hashlib.sha256).hexdigest()
        result[ident] = (stamp, visual, proof)
    return result


def suggest(admin, db, ids):
    rows = available(admin, db, ids)
    seen = faces(admin, db, [i for i,(_,visual,_) in rows.items() if visual])
    return {i:(visual if seen.get('upload-'+i)==stamp else '',proof)
            for i,(stamp,visual,proof) in rows.items()}


def unchanged(admin, db, proofs, *, documents=False, chosen=False):
    current = available(admin, db, proofs, documents=documents, chosen=chosen)
    return bool(proofs) and all(i in current and current[i][2] == token for i,token in proofs.items())
