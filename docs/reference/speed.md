---
title: Speed measurements
summary: Measured timings for a home album at 1,000, 10,000 and 50,000 made-up photos, compared against the 10,000-photo target limits.
type: reference
audience: [developer, agent]
sources: [scripts/measure-speed.py, album/home_album.py, album/hosting/uploads.py, album/hosting/shared_edits.py]
verified: 0b7fde3
---

# Speed measurements

`scripts/measure-speed.py` seeds disposable home albums with 1,000, 10,000 and 50,000 made-up photos (25 photos per event across 10 years, using `album/config/family.example.json`) inside a temporary directory and measures six everyday operations against the real loopback HTTP service.

## Measured environment

- Commit: `0b7fde3`
- Machine: macOS (Darwin arm64, 10 CPUs)
- Python: 3.12.13 with Pillow and pillow-heif
- Document screening: Tesseract enabled (`documentCheck: on`), plus a comparison run with `--no-ocr` (`documentCheck: a stand-in`)
- One-more-photo input: a fresh synthetic 12 MP (`4000x3000`) JPEG
- Seeded album files: hardlinked small synthetic JPEGs (`160x120`) in `uploads/images/` and `uploads/originals/`, so backup timings isolate file-tree walking and SQLite copy overhead rather than multi-gigabyte disk bandwidth

## Results

### Default run (12 MP upload, Tesseract document check on)

| Photos | Events | One more photo (check / total) | Open a year (med) | TV first picture | TV All years | Admin overview (cold / warm) | Backup (initial / incremental) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 1,000 | 40 | 0.976s / 0.980s | 0.004s | 0.012s | 0.038s | 0.068s / 0.011s | 1.19s / 0.39s |
| 10,000 | 400 | 1.267s / 1.291s | 0.024s | 0.057s | 0.325s | 0.557s / 0.079s | 12.36s / 3.96s |
| 50,000 | 2,000 | 2.599s / 2.770s | 0.158s | 0.362s | 2.037s | 2.989s / 0.464s | 69.58s / 20.60s |

Cold admin overview breakdown (`/api/library`, `/api/admin/inbox`, `/api/admin/series/wider`, `/api/admin/backup` fetched in parallel as `album/dist/admin.js` does):

| Photos | `/api/library` | `/api/admin/inbox` | `/api/admin/series/wider` | `/api/admin/backup` |
| --- | --- | --- | --- | --- |
| 1,000 | 0.008s | 0.006s | 0.067s | 0.002s |
| 10,000 | 0.050s | 0.009s | 0.557s | 0.003s |
| 50,000 | 0.400s | 0.037s | 2.989s | 0.003s |

### Comparison without OCR (`--no-ocr`)

Running the same 12 MP upload with `--no-ocr` separates fixed Tesseract time from per-photo decode/resize and album-size scanning:

| Photos | One more photo (check / total) | Open a year (med) | TV first picture | TV All years | Admin overview (cold / warm) |
| --- | --- | --- | --- | --- | --- |
| 1,000 | 0.251s / 0.256s | 0.004s | 0.013s | 0.037s | 0.070s / 0.011s |
| 10,000 | 0.539s / 0.562s | 0.025s | 0.066s | 0.327s | 0.570s / 0.080s |

## Comparison with 10,000-photo target limits

| Operation | Proposed 10,000-photo limit | Measured at 10,000 (Apple Silicon) | Result |
| --- | --- | --- | --- |
| One more photo (upload, check, publish) | under 1.0s | 1.291s with OCR (0.562s without OCR) | **Misses limit** |
| Opening a year (`/api/library/year/YYYY`) | under 1.0s | 0.024s (cold 0.024s) | Passes |
| First picture on the TV (HTML + API + first preview JPEG) | under 3.0s | 0.057s (server and loopback only) | Passes |

## Scaling findings

1. **Adding one more photo misses the 10,000-photo limit (1.291s vs 1.0s) and grows linearly with album size.**
   - About 0.72s is fixed per-photo Tesseract OCR in `uploads.document_check` on the 12 MP upload, and about 0.22s is Pillow decode, resize and thumbnail creation in `UploadStore.process_one`.
   - Beyond that fixed cost, `UploadStore.process_one` queries every row of `upload_files` (`ready`, `document`, `similar`, `published`), parses each row's JSON payload and runs `similarity()` in Python. That scan adds roughly 0.31s at 10,000 photos and roughly 1.8s at 50,000 photos on Apple Silicon — and will be proportionally slower on a low-power home server.
2. **Opening a year and TV "All years" read the full event table on every request.**
   - In `shared_edits.py`, `GET /api/library/year/<YYYY>` calls `UploadStore.events()`, deserialises every event across all years, and filters by year prefix in Python. One year stays well under 1s at 10,000 photos (0.024s) and 50,000 photos (0.158s), but scales linearly with total album size rather than year size.
   - TV "All years" fetches all 10 years, reading the whole `upload_events` table once per year (0.325s at 10,000; 2.037s at 50,000).
3. **Cold admin overview is dominated by `/api/admin/series/wider`.**
   - On the first load after startup, `/api/admin/series/wider` takes 0.557s at 10,000 photos and 2.989s at 50,000 photos while populating `Admin.wider_cache`. Subsequent warm loads drop to 0.079s (10,000) and 0.464s (50,000), dominated by `/api/library`.
4. **Backup time scales linearly with file count.**
   - Even with tiny hardlinked sample JPEGs (four files per photo: original plus three sizes), an incremental no-change run takes 3.96s at 10,000 photos (40,000 files) and 20.60s at 50,000 photos (200,000 files) due to directory walking and database snapshotting. Real multi-megabyte originals will additionally scale with disk write speed on the initial backup.

## Limits of this measurement

- Measured on an Apple Silicon Mac on loopback, not on a slower home server or over Wi-Fi.
- TV timings cover server responses and preview image transfer, not JavaScript parsing or image decoding inside a television browser.
- The admin inbox had zero pending held items during the run.

## Reproducing

Run from the repository root with the album Python environment:

```sh
album/.venv/bin/python -B scripts/measure-speed.py --sizes 1000 10000 50000
```

Pass `--no-ocr` to stub out Tesseract or `--json` for machine-readable output.
