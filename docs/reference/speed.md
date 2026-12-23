---
title: Speed measurements
summary: Measured timings for a home album at 1,000, 10,000 and 50,000 made-up photos, compared against the 10,000-photo target limits, and the time and memory that a video needs.
type: reference
audience: [developer, agent]
sources: [scripts/measure-speed.py, scripts/check-videos.py, album/home_album.py, album/hosting/uploads.py, album/hosting/people_worker.py, album/hosting/video_copies.py, album/hosting/video_frames.py, album/hosting/shared_edits.py]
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
| 1080p | 78 MB | 14s to 16s | 14s to 20s |
| 4K | 299 MB | 23s to 27s | 14s to 19s |

Earlier versions of this page gave 22s to 28s and 55s to 69s for the copy. Those times also held the wait for the video before it.

**Looking for faces.** The same command measures the face reader, with its real models (YuNet and SFace), inside the running album. A third film has two drawn people who move for the whole minute. The reader works in the background, one video at a time, with one thread, and gives way to photos. It looks at two pictures of each second:

| One minute of video | Time to look for faces | Faces found |
| --- | --- | --- |
| 1080p, two people | 5s to 7s | 2 |
| 1080p, nobody | 8s to 10s | 0 |
| 4K, nobody | 8s to 10s | 0 |

The reader opens the copy for watching, which has at most 1080p, so the size of the original does not matter. The film with people has a calm background and is a third as large, which is probably why it takes less time. A crowd takes longer, because each face is read.

Largest memory use, with one video at a time:

- FFmpeg: 370 to 385 MB, with the 4K video.
- The face reader: 355 to 415 MB.
- The album with every program that it starts: about 1,400 MB. That is the album, FFmpeg and the privacy check with its models, each counted in full.

The pictures repeat every six seconds, so a real video can take longer or shorter.

### On a slow computer

`check-videos.py --slow` measures the same while the album and every program that it starts run as background work of macOS, as after `taskpolicy -b`: on the slower cores, at a low clock and with slow access to the disk. **This is not a small computer.** The processor is still a new one, the memory is not short and the disk is an SSD. It is only nearer to one: FFmpeg needs about three to four times as long as above. The films are 20 seconds long, to keep the run short, and the times are for one minute. Two runs:

| One minute of video | Copy for watching | Check of its pictures | Looking for faces | Together |
| --- | --- | --- | --- | --- |
| 1080p | 40s to 58s | 33s to 58s | 18s to 32s | 1.5 to 2.5 minutes |
| 1080p, two people | 29s to 38s | 21s to 33s | 14s to 18s | 1 to 1.5 minutes |
| 4K | 91s to 115s | 35s to 49s | 25s to 33s | 2.5 to 3.5 minutes |

**DVD and tape.** Their pictures hold two half pictures, which the album joins. One minute with 720×576 pixels, on the same slower cores, only the poster and the copy, two runs:

| One minute | Joined | Left as they are |
| --- | --- | --- |
| DVD (MPEG-2), 44 MB | 15s to 21s | 17s to 18s |
| Tape (DV), 205 MB | 23s to 28s | 20s to 28s |

Joining takes at most 3 seconds a minute, less than the difference between two runs.

**Photos at the same time.** Ten photos of 12 MP were in the album after 21 seconds when nothing else ran, and after 27 to 33 seconds while the copy of the 4K video was made. The list of years and one year of the album were asked for again and again meanwhile, and the slowest answer took 0.2 seconds.

**Memory.** FFmpeg and the face reader need as much as above. The album with every program took about 2,100 MB while it checked photos and made the copy together.

**Time limits.** Each program is stopped after a time, so that one that hangs does not block the rest. A computer four times slower than these slower cores must stay below each limit, or a good video would look broken. The longest times of the two runs, and of three pages of small text:

| Step | Longest time | Four times slower | Limit |
| --- | --- | --- | --- |
| Copy for watching, 20s of 4K | 28s | 114s | 1,800s |
| First pictures, for the poster | 9s | 34s | over 900s |
| Changes of the scene, 20s | 4s | 15s | 800s |
| One picture of a video | 1.4s | 6s | 300s |
| Looking for faces, one hour | 33 minutes | 2.2 hours | 10 hours (was 2 hours) |
| Text in one photo of 12 MP full of small print | 17s | 69s | 300s (was 60s) |
| Privacy check, first picture with the start of its program | 0.8s | 3s | 120s (was 30s) |
| Privacy check, one picture | 0.4s | 2s | 30s |
| Who a face could be: 20,000 faces in videos, 50,000 photos | 10s | 38s | 480s |
| One short command when FFmpeg is checked | 0.4s | 2s | 10s |

Two limits were too short and are longer now: looking for faces, and text in a photo. The start of the privacy check is longer as a precaution, because its models were already in memory here and an old disk needs time to read them. So is the first question to Tesseract when the album starts (5s before, 30s now), because uploads stay off until the next start when it gets no answer. One more limit was found by reading: when the pictures of a video end long before its sound, the last picture is searched from an earlier point, and that search now gets time for each second that it reads.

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

- Measured on a fast Mac on loopback, not on a slower home server or over Wi-Fi. A small home server takes longer. For videos see [On a slow computer](#on-a-slow-computer); a real small computer is still not measured.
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
album/.venv/bin/python -B scripts/check-videos.py --slow
```
