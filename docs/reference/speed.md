---
title: Speed measurements
summary: Measured timings for a home album at 1,000, 10,000 and 50,000 made-up photos, compared against the 10,000-photo target limits, the time and memory that a video needs, updating an album with 20,000 photos, looking for the family in photos without names (`POST /api/import/look`) on 1 and 2 cores, and running Preview 5 and Preview 6 with approved recognition models on 1 GB and 2 GB small-computer limits (first import, upgrade second reading, quiet evening, and mid-run restarts).
type: reference
audience: [developer, agent]
sources: [scripts/measure-speed.py, scripts/measure-weak-host.py, scripts/weak_host_parts.py, scripts/check-videos.py, album/home_album.py, album/hosting/uploads.py, album/hosting/processing.py, album/hosting/people_worker.py, album/hosting/import_look.py, album/hosting/people_look.py, album/recognition/look.py, album/hosting/videos.py, album/hosting/video_people.py, album/hosting/video_copies.py, album/hosting/video_frames.py, album/hosting/shared_edits.py]
verified: a1749a86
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

## Updating a large album

Measured on 23 December 2026 for the update from Preview 4.4 to the code of Preview 5 at `ef2dc13c`, with an invented album:

- **Computer:** a Linux container (arm64, ext4) with 2 processors and 4 GB of memory, on the Mac named above. Its processor and SSD are fast, so a small home server needs longer.
- **Album:** 20,000 small drawn photos, sent in 400 imports. After the sorting it had 17,436 photos in 390 events, 603 of them hidden, 1,170 hearts and 3,695 stacks. Another 2,214 photos waited in Sort imports. It took 3.7 GB in about 80,000 files. The local readers were installed and the faces were read.
- **Videos:** the 600 videos were written into the database and never processed. They only test the lists.

**The update**

| What | Measured |
| --- | --- |
| The whole update | 24s |
| Of it, the album did not answer | 6s |
| Space that it asked for, and the most it used | 2.7 GB, 2.8 GB |
| Space that it kept | 99 MB |
| Memory of the album before | 595 MB |
| Most memory during the update, with the old and the new version | 1,156 MB |
| Most memory in the five minutes after | 374 MB |

No background work started by itself after the update.

**On a slow disk** the album is closed longer, because the update waits until its copy is really on the disk. With the disk held to 120 operations and 100 MB a second, like an old hard disk, the pause took about 100 seconds. It grows with the number of photos. The update gives the new version 7 minutes to answer. After that it brings the old version back.

**Backup**

| Backup | Time | Copied |
| --- | --- | --- |
| First one in Preview 4.4 | 32s | everything, 3.7 GB |
| Again in Preview 4.4, nothing new | 9s | nothing |
| First one after the update | 7s | no photo again, only the database (342 MB written) |
| Again in Preview 5, nothing new | 7s | nothing |

**Pages.** The requests of each page, six at a time as in a browser, without the time for drawing. The first number is the middle of several runs, the one in brackets is the first run:

| Page | Preview 4.4 | Preview 5 |
| --- | --- | --- |
| First page | 0.21s (0.41s) | 0.11s (0.29s) |
| One year with its events | under 0.01s | under 0.01s |
| TV | 0.09s | 0.06s |
| Admin, Overview | 2.07s (2.82s) | 1.23s (1.68s) |
| Admin, Sort imports | 4.41s | 2.40s, and 0.33s after a correction |

The 600 videos did not change these times, and each of their lists took 0.05s. Sort imports asked the database again for every waiting document. That is corrected in Preview 5. The slowest request that is left is the list of pets on the Overview, with 0.8s.

**While the album works.** 200 new photos were in the album after 55 seconds. The album used at most 1.1 GB meanwhile. The slowest answers took 0.12s for the list of years and 0.37s for one year.

**The way back to Preview 4.4,** from the backup made before the update, as described in [Restore a backup](../Home-service.md#restore-a-backup):

- **Half a minute** until the album answered again: 0.6s for `remove`, 30s for the installation, which copied and checked 3.7 GB in 78,601 files. The readers were installed already. With real photos the copy decides, because the whole backup is read and written once.
- **All 16,833 visible photos in 390 events were back.** What was added after the backup was missing, as the guide says.
- **It needs the space of the whole album once more,** 3.9 GB here, because the album of Preview 5 is only set aside.
- **Then the album checks all photos again in the background,** because the results of the readers are not in a backup. The photos stay visible meanwhile. The text check did about 290 photos a minute, so it needs about an hour for this album. The privacy check and the faces come after it and were not measured. The album used 1.0 GB, and the slowest answer took 0.4s.

## Looking for the family in photos without names

Measured on 25 December 2026 against the code at `096af35d` (`POST /api/import/look` over the album's encrypted apps port), using invented photos only:

- **Album:** 10,000 made-up photos (400 events across 2016–2025) with 14 confirmed occasions each for two made-up family members and the real YuNet and SFace models.
- **Small copies:** 1,000 invented `1600x1200` JPEGs (~435 KB each, half with one drawn face and half with two drawn faces), sent in 125 requests of 8 copies each (`people_look.PICTURES = 8`).
- **Environments:** a Linux container (`arm64`, 2 GB memory) on the Mac named above limited to **1 processor core** (`--cpus=1`) and to **2 processor cores** (`--cpus=2`), plus the same run on the Mac's slower cores (`taskpolicy -b`, as in [On a slow computer](#on-a-slow-computer)).

| Environment | 1,000 copies (125 POSTs × 8) | Per copy | Copies / min | Per POST (median / max) | 20,000 copies (estimated) | Peak memory (total / child) |
| --- | --- | --- | --- | --- | --- | --- |
| Linux container, 1 core, 2 GB | 145.9s | 146 ms | 411 | 1.13s / 2.08s | ~49 min (0.81 h) | 519 MB RSS (497 MB cgroup) / 261 MB |
| Linux container, 2 cores, 2 GB | 136.4s | 136 ms | 440 | 1.09s / 1.96s | ~46 min (0.76 h) | 518 MB RSS (496 MB cgroup) / 261 MB |
| macOS slower cores (`taskpolicy -b`) | 355.7s | 356 ms | 169 | 2.86s / 5.03s | ~119 min (2.0 h) | 683 MB RSS / 298 MB |

**Why 1 core and 2 cores take nearly the same time.** `recognition/read.py` (`load_model`) caps OpenCV to one thread (`cv.setNumThreads(1)`), and `recognition/look.py` lowers the child's priority (`os.nice(10)`). On a 2-core server the second core stays free for the album while the reader uses one core. Starting the child process and loading the models takes about 184–188 ms per 8-copy request in Linux (465 ms on macOS slower cores), or roughly 16% of each request; the remaining ~84% is decoding and inference (~94 ms per copy in Linux, ~236 ms on slower cores). In isolation on 2 Linux cores, allowing OpenCV 2 threads (`cv.setNumThreads(2)`) ran extraction 1.8× faster (43.5 ms vs 78.3 ms per single-face copy), at the cost of sharing both cores with the album.

**What 20,000 photos would take.** For 20,000 small copies, expect roughly **46 to 49 minutes** on a fast 1–2 core processor, about **2 hours** on the slower cores, and roughly **6 to 8 hours** on an older low-clock home server three to four times slower than those slower cores. In practice two rules shape the wall time: on a Mac, Apple Vision skips photos with no face before sending anything, so 20,000 library photos send fewer than 20,000 copies; and the daily limit of 10,000 copies per computer in 24 hours (`import_look.DAY`) spreads 20,000 copies across at least two days. Each 8-copy request stayed far below both the server deadline (191 s for 8 copies in `people_look.ask`) and the Mac app's 300 s request timeout.

**Album pages while looking.** Four album routes were requested continuously throughout each 1,000-copy run against the 10,000-photo album (over 6,400 requests in all, zero errors, and **zero answers over 1 second**):

| Environment | `/` (median / max) | `/api/library` (median / max) | `/api/library/year/2025` (median / max) | `/api/on-this-day` (median / max) |
| --- | --- | --- | --- | --- |
| Linux container, 1 core | 0.7 ms / 30 ms | 2.1 ms / 87 ms | 2.1 ms / 55 ms | 9.1 ms / 70 ms |
| Linux container, 2 cores | 0.7 ms / 3 ms | 2.0 ms / 56 ms | 2.0 ms / 43 ms | 8.8 ms / 58 ms |
| macOS slower cores (`taskpolicy -b`) | 2.5 ms / 29 ms | 8.5 ms / 917 ms | 8.5 ms / 168 ms | 38.9 ms / 568 ms |

**Stopping and continuing:**

- **New photos arrive mid-request:** when `uploads.videos.photos_wait()` became true 0.20 s into a `POST /api/import/look`, the album killed the child process, returned `503` (`code: "busy"`, `Retry-After: 10`) in **0.28–0.31 s** in Linux (0.63 s on slower cores), refunded all 8 copies to the daily limit, and answered the next request normally (`200`).
- **Client disconnects mid-request:** when the client closed its socket 0.20 s into a request, the in-flight 8-copy child finished and freed `Looks.turn` (~1.1 s in Linux, ~2.9 s on slower cores), after which the next request succeeded (`200`). Because the Mac app appends each answered batch to its local look list immediately (`FamilyLook`), stopping at any time resumes on the next import without re-asking answered photos.
- **Idle video checks:** in an album with no videos, `video_people.read_next` runs every second and briefly takes `uploads.model_slot` while checking the empty video tables; during measurement this occasionally caused a spurious `503 busy` (about once per 100–200 requests). `import_look.py` now waits up to 2 seconds for `uploads.model_slot` and checks `busy()` again after the wait, so idle checks no longer interrupt a search while new photos and active video scans still take priority.

## On a small computer with recognition on

Measured on 25 December 2026 against the code at `df731ecd` inside a Linux `arm64` Docker container (`--memory` equal to `--memory-swap`, so no swap hides memory peaks) on the Mac named above, with all approved local readers enabled (YuNet, SFace, CLIP ViT-B/32, NudeNet 3.4.2, Tesseract, and FFmpeg):

- **Album:** 5,000 invented photos (200 events across 2017–2026, `26.6 MB` SQLite database) with drawn faces (`scripts/drawn_people.py`) and an existing 5,000-photo face index (`10.1 MB` readings file).
- **100-photo import:** 100 distinct `1200x900` camera-grain drawn-face JPEGs (~438 KB each, 100/100 passing CLIP as `ready`) imported with `recognize=True` so screening (Tesseract + NudeNet/CLIP), background face reading (YuNet + SFace), and the full 5,100-photo `plan()` all run while a background loop continuously browses `/`, `/api/library`, `/api/library/year/2026`, and `/api/on-this-day`.
- **Two 60-second videos at 1 GB RAM (`1 CPU`):** one 60-second old SD film (`720x576` PAL MPEG-2, 5.9 MB) and one 60-second 4K film (`3840x2160` H.264, 58.7 MB), each with a drawn face overlay, cleared after screening so background video face scanning (`video_people`) also runs.
- **CPU limit note:** `--cpus=0.25` approximates a slow home-server CPU budget on a fast Apple Silicon core, while SSD disk I/O remains fast; a real single-board or older x86 server with spinning disk can take longer.

**100-photo import with recognition on (5,000-photo album):**

| Limit | Alive / OOM kills | Peak memory (cgroup) | Screening / background face rate | 100 photos ready (upload + screen + faces/names) | Album browse p95 (median / max, errors) |
| --- | --- | --- | --- | --- | --- |
| 1 GB, 1 CPU | Alive / 0 | 808 MB (980 MB before fix) | ~5,770 / ~37,000 photos/hr | 73.2s (62.4s screen + 9.7s faces/plan) | 15 ms (3 ms / 104 ms, 0 errors) |
| 1 GB, 0.25 CPU | Alive / 0 | 989 MB (before fix) | ~689 / ~5,070 photos/hr | 609.3s / 10.2 min (522.5s screen + 70.9s faces/plan) | 306 ms (75 ms / 994 ms, 0 errors) |
| 2 GB, 1 CPU | Alive / 0 | 979 MB (before fix) | ~5,770 / ~37,000 photos/hr | 73.2s (62.4s screen + 9.7s faces/plan) | 18 ms (3 ms / 79 ms, 0 errors) |
| 2 GB, 0.25 CPU | Alive / 0 | 987 MB (before fix) | ~688 / ~5,120 photos/hr | 608.7s / 10.1 min (522.9s screen + 70.3s faces/plan) | 292 ms (74 ms / 883 ms, 0 errors) |

All four cells stayed alive with zero failed jobs, zero retries, zero browse errors, and updated the live face generation (`5,098` detected faces across the 5,100 photos).

**60-second videos at 1 GB RAM (`1 CPU`):**

| 60-second video at 1 GB RAM | State | Alive / OOM kills | Peak memory (cgroup) | Copy + frame check | Total with face scan |
| --- | --- | --- | --- | --- | --- |
| Old SD (`720x576` PAL MPEG-2, 5.9 MB) | Cold privacy worker (before fix) | Alive / 0 | 829 MB | 16.4s | 23.0s (1 face found) |
| Old SD (`720x576` PAL MPEG-2, 5.9 MB) | Warm privacy worker (after fix) | Alive / 0 | 707 MB | 15.2s | 21.7s (1 face found) |
| 4K (`3840x2160` H.264, 58.7 MB) | Cold privacy worker (before fix) | Alive / 0 | 974 MB | 72.5s | 83.2s (1 face found) |
| 4K (`3840x2160` H.264, 58.7 MB) | Warm privacy worker (before fix) | **Child OOM-killed (`oom_kill=1`)** | **1,024 MB** | 132.8s (stalled & retried) | 143.6s (1 face found) |
| 4K (`3840x2160` H.264, 58.7 MB) | Warm privacy worker (after fix) | Alive / 0 | 816 MB | 71.3s | 82.1s (1 face found) |
| 4K + 10 photos uploaded mid-transcode | Warm privacy worker (after fix) | Alive / 0 | 824 MB | — | 132.1s (both finished) |

**What failed at 1 GB before the fix, and the change made.** After checking even one photo, `PrivacyGate` kept its CLIP/NudeNet child resident (~650–675 MB). When a 4K video later started FFmpeg (~400 MB) on a 1 GB container, the two helpers together exceeded 1,024 MB and triggered the kernel OOM killer (`oom_kill=1`, Docker `OOMKilled=true`), stalling the video until its retry. Photo face jobs and video face scans also peaked at 974–989 MB while the idle privacy worker stayed in RAM. When the effective memory limit (smallest of OS RAM and Linux cgroup limit, `processing.low_memory()`) is **2 GiB or less**, the album now closes the idle privacy worker before face jobs, video face scans, look requests, and video copying. Below **1.5 GiB** it also holds `model_slot` while copying a video, so only one heavy helper lives in memory at once, and new photos wait until the copy is finished. With more memory they are checked beside the copy (at 2 GB about 980 MB with every reader, and about 400 MB for FFmpeg). At 1 GB this lowered peaks to **707–824 MB** with zero OOM kills and no slowdown on 100-photo batches. On 4 GB+ computers behavior is unchanged.

Because the readers alone peak around **808–824 MB** even with serialized helpers (leaving under 200 MB at 1 GB for the OS, container overhead, and larger albums), **2 GB of RAM or more** is recommended when recognition is on.

### Preview 6 on a constrained Linux host (1 CPU, 2 GB and 1 GB, no swap)

Measured on 27 December 2026 with `scripts/measure-weak-host.py` on GitHub Actions `ubuntu-latest` (`x86_64` Docker container, `--cpus=1`, `--memory` equal to `--memory-swap`, no swap) against Preview 6 code (`1cbc5ef`–`43a18da`) with all approved local readers enabled (YuNet, SFace, CLIP ViT-B/32, NudeNet 3.4.2, Tesseract, and FFmpeg), using invented drawn-face photos (`1600x1200`) and synthetic 8-second `1280x720` H.264 videos only.

**First import (300 named photos + 10 short videos, while browsing `/`, `/api/library`, `/api/library/year/2026`, `/api/on-this-day?date=2026-05-02`):**

| Limit | First photo visible | Photos settled | Videos + faces settled | All done | Peak memory (cgroup) | OOM kills | Browse max (median / p95, errors) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| 2 GB, 1 CPU | 150.5s | 1,005.2s | 1,166.6s | 1,181.4s | 1,216.9 MB | 0 | 194.3 ms (3.9 / 27.4 ms, 0 errors, n=1,460) |
| 1 GB, 1 CPU | 151.0s | 1,008.1s | 1,163.4s | 1,178.1s | 1,024.0 MB | 0 | 947.7 ms (4.0 / 28.2 ms, 0 errors, n=1,455) |

Compare with the Preview 5 runs directly above (100 photos in 73.2s, 808–824 MB peak at 1 GB after the low-memory fix, browse max 79–104 ms, 0 errors, on faster Apple Silicon arm64 cores).

**Second reading after an update (313 waiting photos — 156 document-held and 157 privacy-held — plus 10 waiting videos downgraded to Preview 5 state):**

| Limit | Photos rescored | Videos re-read | All done | Peak memory (cgroup) | OOM kills | Browse max (median / p95, errors) |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| 2 GB, 1 CPU | 413.8s | 430.6s | 432.8s | 741.6 MB | 0 | 182.9 ms (4.1 / 19.8 ms, 0 errors, n=536) |
| 1 GB, 1 CPU | 415.8s | 432.6s | 434.8s | 736.7 MB | 0 | 182.5 ms (4.0 / 24.6 ms, 0 errors, n=539) |

**Quiet evening (30 minutes idle after settling, measured directly from host cgroup files with zero probe overhead inside the container):**

| Limit | Duration | CPU time (% of 1 core) | Memory start → end (max) | Growth | OOM kills | Quiet? |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| 2 GB, 1 CPU | 30m (1,800.0s) | 21.81s (1.21%) | 136.5 → 137.6 MB (max 138.8 MB) | +1.1 MB | 0 | Yes |
| 1 GB, 1 CPU | 30m (1,800.0s) | 22.16s (1.23%) | 136.9 → 137.8 MB (max 138.1 MB) | +0.9 MB | 0 | Yes |

**Restarts in the middle of work (`docker restart -t 10` mid-first-import and mid-second-reading):**

| Scenario & limit | All done | Peak memory (cgroup) | OOM kills | Nothing lost? | Nothing done twice? | Browse max (errors during restart) |
| --- | ---: | ---: | ---: | --- | --- | --- |
| Mid-first-import (2 GB, 1 CPU) | 914.0s | 1,183.2 MB | 0 | Yes | Yes | 111.2 ms (5 errors) |
| Mid-second-reading (2 GB, 1 CPU) | 594.4s | 737.4 MB | 0 | Yes | Yes | 404.2 ms (7 errors) |
| Mid-first-import (1 GB, 1 CPU) | 944.6s | 1,024.0 MB | 0 | Yes | Yes | 568.8 ms (6 errors) |
| Mid-second-reading (1 GB, 1 CPU) | 590.1s | 739.0 MB | 0 | Yes | Yes | 374.5 ms (6 errors) |

The four parts ran on different GitHub computers, which are not equally fast. Compare 1 GB with 2 GB inside one table, not the seconds of one table with another: the import with a restart did not really take less time than the one without.

**What these runs show.** At **1 GB** with no swap, Preview 6 finished all four parts with zero OOM kills, flat idle memory, and nothing lost or done twice, but peak memory during initial import reached the full **1,024 MB** container limit (leaving no headroom and producing a 947.7 ms browse spike under page-cache pressure). **The recommendation therefore stays 2 GB of RAM or more** when local recognition is on. During a container restart, the album does not answer for a few seconds (~4 seconds here, which accounts for the 5–7 browse errors above) before resuming pending uploads, rescore rounds, and video face scans automatically.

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

- Measured on a fast Mac on loopback, not on a slower home server or over Wi-Fi. A small home server takes longer. For videos see [On a slow computer](#on-a-slow-computer), and for 1 GB and 2 GB containers with all recognition models on see [On a small computer with recognition on](#on-a-small-computer-with-recognition-on); a real low-power home server with a spinning disk is still not measured. The [update of a large album](#updating-a-large-album) ran with 2 processors and 4 GB of memory, and the [photos-without-names search](#looking-for-the-family-in-photos-without-names) ran with 1 and 2 processors and 2 GB of memory, all on the same fast processor (plus `taskpolicy -b` slower cores).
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

For the constrained Docker weak-host suite (Parts 1–4 at `2g` and `1g`, `1 CPU`, no swap):

```sh
python3 -B scripts/measure-weak-host.py --part all --memory 2g,1g --cpus 1
```
