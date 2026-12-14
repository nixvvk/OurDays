---
title: Speed measurements
summary: Measured timings for a home album at 1,000, 10,000 and 50,000 made-up photos, compared against the 10,000-photo target limits.
type: reference
audience: [developer, agent]
sources: [scripts/measure-speed.py, album/home_album.py, album/hosting/uploads.py, album/hosting/shared_edits.py]
verified: 7925b6e
---

# Speed measurements

`scripts/measure-speed.py` seeds disposable home albums with 1,000, 10,000 and 50,000 made-up photos (25 photos per event across 10 years, using `album/config/family.example.json`) inside a temporary directory and measures six everyday operations against the real loopback HTTP service.

## Measured environment

- Commit: `7925b6e`
- Machine: macOS (Darwin arm64, 10 CPUs)
- Python: 3.12.13 with Pillow and pillow-heif
- Document screening: Tesseract enabled (`documentCheck: on`), plus a comparison run with `--no-ocr` (passing a stand-in via `home_album.build`'s `document_check` parameter)
- One-more-photo inputs: three distinct synthetic 12 MP (`4000x3000`) JPEGs measured separately — solid-area shapes (`shapes`), fine foliage-like texture (`texture`), and a smooth colour gradient (`gradient`)
- Seeded album files: hardlinked small synthetic JPEGs (`160x120`) in `uploads/images/` and `uploads/originals/`, so backup timings isolate file-tree walking and SQLite copy overhead rather than multi-gigabyte disk bandwidth

## Results

### Default run (Tesseract text check on)

One more photo (check / total) for each of the three 12 MP test pictures:

| Photos | Shapes (check / total) | Fine texture (check / total) | Smooth gradient (check / total) |
| --- | --- | --- | --- |
| 1,000 | 0.349s / 0.354s | 0.677s / 0.680s | 0.968s / 0.972s |
| 10,000 | 0.665s / 0.690s | 1.033s / 1.074s | 1.272s / 1.299s |
| 50,000 | 1.910s / 2.110s | 2.251s / 2.412s | 2.529s / 2.713s |

Other album, TV, admin and backup operations:

| Photos | Events | Open a year (med) | TV first picture | TV All years | Admin overview (cold / warm) | Backup (initial / incremental) |
| --- | --- | --- | --- | --- | --- | --- |
| 1,000 | 40 | 0.004s | 0.011s | 0.037s | 0.068s / 0.010s | 1.24s / 0.39s |
| 10,000 | 400 | 0.026s | 0.071s | 0.324s | 0.573s / 0.078s | 12.37s / 3.91s |
| 50,000 | 2,000 | 0.157s | 0.342s | 2.066s | 2.952s / 0.424s | 66.91s / 19.92s |

Cold admin overview breakdown (`/api/library`, `/api/admin/inbox`, `/api/admin/series/wider`, `/api/admin/backup` fetched in parallel as `album/dist/admin.js` does):

| Photos | `/api/library` | `/api/admin/inbox` | `/api/admin/series/wider` | `/api/admin/backup` |
| --- | --- | --- | --- | --- |
| 1,000 | 0.009s | 0.005s | 0.068s | 0.002s |
| 10,000 | 0.071s | 0.010s | 0.573s | 0.003s |
| 50,000 | 0.353s | 0.028s | 2.952s | 0.002s |

### Comparison without OCR (`--no-ocr`)

Running the same three 12 MP uploads with `--no-ocr` separates picture-dependent `uploads.ocr` time from per-photo decode/resize and album-size scanning:

| Photos | Shapes (check / total) | Fine texture (check / total) | Smooth gradient (check / total) | Open a year (med) | TV first picture | Admin overview (cold / warm) |
| --- | --- | --- | --- | --- | --- | --- |
| 1,000 | 0.216s / 0.221s | 0.273s / 0.277s | 0.253s / 0.257s | 0.004s | 0.014s | 0.074s / 0.011s |
| 10,000 | 0.493s / 0.515s | 0.557s / 0.593s | 0.518s / 0.541s | 0.027s | 0.073s | 0.591s / 0.084s |

## Comparison with 10,000-photo target limits

| Operation | Proposed 10,000-photo limit | Measured at 10,000 (Apple Silicon) | Result |
| --- | --- | --- | --- |
| One more photo — shapes (upload, check, publish) | under 1.0s | 0.690s with OCR (0.515s without OCR) | Passes |
| One more photo — fine texture | under 1.0s | 1.074s with OCR (0.593s without OCR) | Borderline / misses with OCR |
| One more photo — smooth gradient | under 1.0s | 1.299s with OCR (0.541s without OCR) | Misses with OCR |
| Opening a year (`/api/library/year/YYYY`) | under 1.0s | 0.026s (cold 0.036s) | Passes |
| First picture on the TV (HTML + API + first preview JPEG) | under 3.0s | 0.071s (server and loopback only) | Passes |

## Scaling findings

1. **The part of "one more photo" that grows with the album is the real scaling finding; text-check time depends on the picture.**
   - Across all three 12 MP pictures, `uploads.ocr` in `album/hosting/uploads.py` varies widely with image content (roughly 0.13s on solid-area shapes, 0.40s on fine texture, and 0.71s on a smooth gradient at 1,000 photos), while Pillow decode, resize and thumbnail creation in `UploadStore.process_one` take roughly 0.20s–0.25s. Whether a single upload crosses 1.0s at 10,000 photos therefore depends on the picture.
   - What holds across **all three** pictures is the linear `O(N)` scan in `UploadStore.process_one`: each upload queries every row of `upload_files` (`ready`, `document`, `similar`, `published`), parses its JSON payload and runs `similarity()` in Python, adding roughly 0.3s per 10,000 known photos (and about 1.7s at 50,000 photos) on Apple Silicon.
   - During a first import, that per-photo scan accumulates quadratically: at about 0.3s per 10,000 known photos it adds roughly 25 minutes over the first 10,000 photos and roughly 1.7 hours over 20,000 photos on this Mac (and proportionally more on a slower home server).
2. **Opening a year and TV "All years" read the full event table on every request.**
   - In `shared_edits.py`, `GET /api/library/year/<YYYY>` calls `UploadStore.events()`, deserialises every event across all years, and filters by year prefix in Python. One year stays well under 1s at 10,000 photos (0.026s) and 50,000 photos (0.157s), but scales linearly with total album size rather than year size.
   - TV "All years" fetches all 10 years, reading the whole `upload_events` table once per year (0.324s at 10,000; 2.066s at 50,000).
3. **Cold admin overview is dominated by `/api/admin/series/wider`.**
   - On the first load after startup, `/api/admin/series/wider` takes 0.573s at 10,000 photos and 2.952s at 50,000 photos while populating `Admin.wider_cache`. Subsequent warm loads drop to 0.078s (10,000) and 0.424s (50,000), dominated by `/api/library`.
4. **Backup time scales linearly with file count.**
   - Even with tiny hardlinked sample JPEGs (four files per photo: original plus three sizes), an incremental no-change run takes 3.91s at 10,000 photos (40,000 files) and 19.92s at 50,000 photos (200,000 files) due to directory walking and database snapshotting. Real multi-megabyte originals will additionally scale with disk write speed on the initial backup.

## Limits of this measurement

- Measured on an Apple Silicon Mac on loopback, not on a slower home server or over Wi-Fi.
- TV timings cover server responses and preview image transfer, not JavaScript parsing or image decoding inside a television browser.
- The admin inbox had zero pending held items during the run.

## Reproducing

Run from the repository root with the album Python environment:

```sh
album/.venv/bin/python -B scripts/measure-speed.py --sizes 1000 10000 50000
```

Pass `--no-ocr` to pass a stand-in `document_check` to `home_album.build` instead of running `uploads.ocr`, or `--json` for machine-readable output.
