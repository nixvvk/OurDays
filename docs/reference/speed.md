---
title: Speed measurements
summary: Measured timings for a home album at 1,000, 10,000 and 50,000 made-up photos, compared against the 10,000-photo target limits, and the time and memory that a video needs.
type: reference
audience: [developer, agent]
sources: [scripts/measure-speed.py, scripts/check-videos.py, album/home_album.py, album/hosting/uploads.py, album/hosting/shared_edits.py]
verified: 68b8a48
---

# Speed measurements

`scripts/measure-speed.py` seeds disposable home albums with 1,000, 10,000 and 50,000 made-up photos (25 photos per event across 10 years, using `album/config/family.example.json`) inside a temporary directory and measures seven everyday operations against the real loopback HTTP service.

## Measured environment

- Commit: `68b8a48` (Preview 4.3.1 code)
- Machine: Mac with an Apple M5 Pro, 18 CPUs. Python 3.12.16
- Text check (Tesseract): not installed on this Mac, so all numbers are from `--no-ocr`. Its time depends on the picture and not on the size of the album, see [below](#time-of-the-text-check)
- One-more-photo inputs: three different made-up 12 MP (`4000x3000`) JPEGs: solid areas (`shapes`), fine foliage-like texture (`texture`) and a smooth colour gradient (`gradient`)
- Seeded album files: hardlinked small JPEGs (`160x120`) in `uploads/images/` and `uploads/originals/`. Backup times therefore show the walk through the files and the database copy, not the speed of a disk

## Results

One more photo (check / total):

| Photos | Shapes | Fine texture | Smooth gradient |
| --- | --- | --- | --- |
| 1,000 | 0.178s / 0.182s | 0.229s / 0.233s | 0.220s / 0.223s |
| 10,000 | 0.178s / 0.197s | 0.227s / 0.247s | 0.198s / 0.236s |
| 50,000 | 0.180s / 0.338s | 0.251s / 0.411s | 0.216s / 0.379s |

Other album, TV, admin and backup operations:

| Photos | Events | Open a year (first / again) | TV first picture | TV All years | Admin overview (cold / warm) | Backup (initial / incremental) |
| --- | --- | --- | --- | --- | --- | --- |
| 1,000 | 40 | 0.007s / 0.001s | 0.022s | 0.164s | 0.143s / 0.044s | 1.0s / 0.4s |
| 10,000 | 400 | 0.011s / 0.002s | 0.037s | 0.205s | 0.881s / 0.052s | 10.3s / 3.7s |
| 50,000 | 2,000 | 0.129s / 0.002s | 0.169s | 1.096s | 4.728s / 0.144s | 59.0s / 18.1s |

"On this day" (`/api/on-this-day`), measured later on the same Mac, for a day with 8 to 10 events and 200 to 250 photos in earlier years. The answer has 86 to 108 KB. Every request here does the whole search; the answer for today's date is kept in memory:

| Photos | On this day |
| --- | --- |
| 1,000 | 0.007s |
| 10,000 | 0.008s |
| 50,000 | 0.011s |

Cold admin overview, by request (fetched in parallel as `album/dist/admin.js` does):

| Photos | `/api/library` | `/api/admin/inbox` | `/api/admin/series/wider` | `/api/admin/backup` |
| --- | --- | --- | --- | --- |
| 1,000 | 0.016s | 0.079s | 0.143s | 0.025s |
| 10,000 | 0.015s | 0.186s | 0.880s | 0.028s |
| 50,000 | 0.015s | 0.970s | 4.727s | 0.158s |

### Time of the text check

An earlier run at `7925b6e`, on a Mac with 10 CPUs, had Tesseract on. At 1,000 photos `uploads.ocr` took roughly 0.13s for the shapes, 0.40s for the fine texture and 0.71s for the gradient. Add this to the times above. It was not measured again.

### Videos

`check-videos.py --measure` sends one invented minute in 1080p and one in 4K with the engine of the Mac app, to an album with the real privacy check, text recognition and FFmpeg. FFmpeg gets 2 threads, as on a computer with little memory. Measured on the Mac named above:

| One minute of video | Size | Copy for watching | Check of its pictures |
| --- | --- | --- | --- |
| 1080p | 78 MB | 22s to 28s | 15s to 20s |
| 4K | 299 MB | 55s to 69s | 16s to 19s |

**Looking for faces.** The same command measures the face reader, with its real models (YuNet and SFace), inside the running album. A third film has two drawn people who move for the whole minute. The reader works in the background, one video at a time, with one thread, and gives way to photos. It looks at two pictures of each second:

| One minute of video | Time to look for faces | Faces found |
| --- | --- | --- |
| 1080p, two people | 7s | 2 |
| 1080p, nobody | 9s to 10s | 0 |
| 4K, nobody | 8s to 10s | 0 |

The reader opens the copy for watching, which has at most 1080p, so the size of the original does not matter. The film with people has a calm background and is a third as large, which is probably why it takes less time. A crowd takes longer, because each face is read.

Largest memory use, with one video at a time:

- FFmpeg: 370 to 385 MB, with the 4K video.
- The face reader: 355 to 415 MB.
- The album with every program that it starts: about 1,400 MB. That is the album, FFmpeg and the privacy check with its models, each counted in full.

The limit on threads is the only thing here that is like a small computer. Its processor and disk are slower, and nobody has measured how much. The pictures repeat every six seconds, so a real video can take longer or shorter.

## Comparison with 10,000-photo target limits

| Operation | Proposed 10,000-photo limit | Measured at 10,000, without the text check | Result |
| --- | --- | --- | --- |
| One more photo (upload, check, publish) | under 1.0s | 0.197s to 0.247s | Passes. With the text check times above the slowest picture stays close to 1.0s |
| Opening a year (`/api/library/year/YYYY`) | under 1.0s | 0.011s the first time, 0.002s again | Passes |
| First picture on the TV (HTML + API + first preview JPEG) | under 3.0s | 0.037s (server and loopback only) | Passes |

## Scaling findings

1. **Adding a photo hardly depends on the size of the album.** The check takes the same time at 1,000 and at 50,000 photos. `UploadStore.match_candidates` finds possible copies through an index of picture hashes instead of comparing with every photo. Publishing adds about 0.16s at 50,000 photos. An earlier version of this page described a scan that added 0.3s for each 10,000 photos. That scan is gone.
2. **The first opening of Admin is the slowest page, and it grows with the album.** `/api/admin/series/wider` takes 0.9s at 10,000 photos and 4.7s at 50,000 while it fills `Admin.wider_cache`. At `7925b6e` it took 0.6s and 3.0s, on a different Mac. Later openings take 0.052s and 0.144s.
3. **"All years" on the TV** takes 1.1s at 50,000 photos.
4. **Backup time grows with the number of files.** An incremental run without changes takes 3.7s at 10,000 photos (40,000 files) and 18.1s at 50,000 (200,000 files). With real originals the first backup also depends on the disk.

## Limits of this measurement

- Measured on a fast Mac on loopback, not on a slower home server or over Wi-Fi. A small home server takes longer; how much is not measured.
- TV timings cover server responses and preview image transfer, not JavaScript parsing or image decoding inside a television browser.
- The admin inbox had zero pending held items during the run.

## Reproducing

Run from the repository root with the album Python environment:

```sh
album/.venv/bin/python -B scripts/measure-speed.py --sizes 1000 10000 50000
```

Pass `--no-ocr` to pass a stand-in `document_check` to `home_album.build` instead of running `uploads.ocr`, or `--json` for machine-readable output.

For the videos, on a Mac with the readers from `album/setup_readers.py`:

```sh
album/.venv/bin/python -B scripts/check-videos.py --measure
```
