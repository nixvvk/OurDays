---
title: "Preview 5 plan: videos, repeat imports and Docker"
summary: How Preview 5 will store, check, play and place videos, import a library again without duplicates, and run the album in Docker. Not in the album yet.
type: overview
audience: [developer, agent]
sources: [album/hosting/uploads.py, album/hosting/import_queue.py, album/hosting/shared_edits.py, album/hosting/highlight_video.py, album/hosting/music.py, album/home_album.py, album/setup_readers.py]
verified: c1a00c7
---

# Preview 5 plan: videos, repeat imports and Docker

**Planned, not built.** This page says how the parts fit, so several people can build them at once. The exchange between apps and album is in [the contract plan](preview-5-contract.md). Remove a section here when the page about that part describes it.

## Decided by the owner

- Families choose Photos only, Videos only, or Photos and videos.
- A photo edited after its import is not updated.
- A video is imported as it looks in Photos, with its edits.
- Videos that are only in iCloud are downloaded, after the app shows how many and how large.
- The same video in two libraries is kept once.
- Automatic naming in videos stays off for a person until that person passes a check on videos.
- Docker runs the album server only. The image is for Intel and ARM computers. It fetches its models on the first start.
- **Frames checked per video: up to 300**, so the distance stays 2 seconds in videos of up to 10 minutes.
- **FFmpeg:** the family installs it with one command, and the Docker image uses the package of its Linux distribution, listed in the notices. The way in must stay as easy as possible: photos work without it, and setup names the exact command.
- **Docker on Mac and Windows** cannot tell home from outside. That is accepted. The guide and the album say so plainly.

## Home servers can be weak

The album often runs on an old laptop or a small computer that does other things too. For every card:

- Heavy work runs in the background, one job at a time, at low priority. It can stop at any moment and go on after a restart.
- New photos go before videos. Browsing and the TV go before both.
- A slow computer takes longer. It never skips a check, and an unchecked video never becomes visible.
- Admin shows what is being done and how much is left.
- P5-B4 measures the time and memory for one minute of video, with one processor core as well, and writes the result into its pull request.

## 1. How a video is stored

| What | Where | Served to |
|---|---|---|
| The original, as received | `uploads/originals/<id>.<ext>` | nobody, as for photos |
| Poster in the three photo sizes | `uploads/images/<id>-full.jpg`, `-preview.jpg`, `-thumb.jpg` | the family |
| Copy for watching | `uploads/video/<id>.mp4` | the family |
| Unfinished transfer | `uploads/raw/<id>.video.part` | nobody |

**A new table, `video_files`.** Photos keep `upload_files`. A video has more states, an offset, and its own worker, and today's code writes `upload_files` rows by position. Columns: id, batch, client id, name, `sha256`, size, offset, status, details, created, last byte. A batch and client id are unique together. `upload_hints` holds the library id and edit time for both.

**The database version goes from 17 to 18.** Preview 4.3.1 then refuses the database instead of treating posters as photos. The update restores the old state by itself only when its own activation fails. Going back later needs a separate backup made before the update, and the release note must say so.

**In events,** a video is an item like a photo, with three more fields:

```json
{"src": "/api/upload-media/<id>/full", "media": "video", "seconds": 62.4, "play": "/api/upload-media/<id>/play"}
```

`src` is the poster, so an older TV app shows a still picture and does not fail.

### Photo features must not take posters for photos

Many features read every item of an event as a photo. One shared function decides what is a still photo, and these features use it: face reading and automatic naming, similar photos and stacks of bursts, event covers, turning, old photos, pet review, document and privacy rechecks, the "date and place" tools that read the file, highlights until P5-H1, printing, and downloads.

Card P5-B2 adds that function with a test that puts one video into an event and runs each feature. A video may be an event's cover only when the event has no photo.

Deleting a video for good removes all its files. It also records the file's `sha256`, so the same video stays out later.

## 2. From received to ready

A separate **video worker** handles one video at a time, at low priority. The photo worker never waits for it.

1. **Whole-file check** against `sha256`.
2. **Probe.** Accept MOV and MP4 containers with one usable picture track, at least 0.5 seconds long. Anything else is `format` or `unreadable`.
3. **Date and place**, below.
4. **Poster**: the first sharp frame that is not nearly black, within the first 10 seconds.
5. **Copies**, section 4.
6. **Frame checks**, section 3.
7. **Copy for watching**: H.264 and AAC in MP4, at most 1080p on the short side and 30 frames per second, ready to play before it has loaded in full. HDR becomes normal colour.
8. **Ready.** A video never shows before every step has passed.

If the album stops in the middle, it repeats the unfinished step. After three failures the video becomes `error` and appears in Sort imports.

**FFmpeg reads files strangers made**, so every call:

- names the container itself and allows local files only, never the network;
- has a time limit that grows with the length of the video, and is stopped at shutdown;
- drops every tag, data track, subtitle and chapter from the copy. No place, date or camera name may stay in it. A test looks for them.

**Date.** Use the first that exists:

1. Apple's creation date in the file. It has the local time and its offset.
2. The time the app sent.
3. The container's creation time. It is in UTC, so convert it with the album computer's time zone and mark the date as uncertain: a video from a trip can be hours off.

The album keeps the clock time as written, as for photos.

**Place.** The location in the file, then the one the app sent. `0,0` counts as missing.

**Space.** Before a transfer starts, the album needs room for the rest of every open transfer, about 60 MB for each minute of the copy for watching, and 2 GB in reserve. Otherwise the answer is `space`.

### Playing

`GET /api/upload-media/<id>/play` sends the copy for watching and supports byte ranges, which Safari and TVs need. Music already does this, and both use the same code. A held or hidden video follows the same rules as a held or hidden photo.

## 3. Privacy and documents

- Frames: one every 2 seconds plus the frames where the scene changes. At most 300 for one video. In a longer video they are spread evenly, so the distance grows.
- Each frame goes through the checks a photo goes through, with the same thresholds. **One frame that would hold a photo holds the video.**
- The review shows that frame, its time and a button to play from just before it. The frame is made when somebody opens it. It is not stored.
- When the check cannot run, the video waits. It is never let through.
- Sound is not checked. The guide says so.

## 4. Copies

- **Exact**: the same `sha256`. One video is kept, and the second library is recorded as another source of it.
- **Likely**: the length differs by at most 0.5 seconds, the start by at most 2 seconds as moments in time, and frames at a tenth, a half and nine tenths of the video all look alike. The later one goes behind the first and appears in Similar photos, where a parent can separate them.
- When a time is uncertain or missing, there is no automatic stack. The pair goes to Similar photos as a question.

## 5. Placement and repeat imports

**Placement (P5-R3).** No regroup runs.

1. A video joins the event that covers its time and place, by the rules for photos.
2. An event that a person renamed, merged, edited or made a trip keeps its title, dates, kind and cover.
3. A video without a place on the days of a trip goes to **Photos to decide**.
4. A new event is made only when no event covers the day.

**Videos without names.** The apps mark them `recognize`. They wait privately until faces in video are read (P5-C1), and until a parent confirms a name or the person passes the check on videos (P5-C2). In the first trial month most videos may wait there, so the app and the admin page say how many and why. The "at least two family members" rule (P5-A3) is applied after recognition.

**The family's run.** Update the album. On the first Mac: Videos only, one month, check the result, then the rest. Then the second Mac. Then the check on videos for each person.

**Undo.** Admin already lists each import and can hide it as a whole and bring it back. Videos must take part in that. It deletes nothing.

## 6. Faces in videos

A **track** is one person followed through neighbouring frames. For each track the album keeps one best face, its start and end, and a crop for review. Tracks have their own table. They do not enter the photo index, so today's face numbers and checks do not change. P5-C1 starts with generated clips and does not wait for the server.

## 7. Backup, space and highlights

- The backup includes `uploads/video`. The copy for watching could be made again, but that can take days, so it is saved too. The first backup with videos shows its size before it starts.
- **A full update copies the whole album beside itself first**, so today it needs as much free space again. With videos that can be hundreds of gigabytes. P5-B6 must leave out files that an update never changes, such as originals and copies for watching, and still check that they are intact. Until then the update refuses early when there is not enough space.
- Overview shows photos, videos and music separately, and warns before the disk is full.
- Highlights use at most 10 seconds of a video, without its sound when music plays.

## 8. Docker

**The image** holds the album, Python, FFmpeg and Tesseract. It does **not** hold the recognition models or the NudeNet package, whose licence is unclear. The first start fetches both with the checksums used today and stores them in a volume. The page of the album says that it is still preparing.

| Volume | Holds |
|---|---|
| `album` | database, originals, pictures, videos, the album's own certificate authority |
| `readers` | models and their Python packages. Can be fetched again. |
| `backup` | a folder of the host, better on another disk |

- The album runs as an ordinary user, with a read-only system and no extra rights.
- `config/family.json` is mounted from the host.
- The health check asks `/api/health`.
- The image never updates itself. A new version is a new tag, and the guide pins one.

**The network (P5-K2).** Inside a container the album sees Docker's addresses. Two things go wrong today:

- It would print and use the container's own address. So in a container `--address` is required, and the published port must be the same as the album's port.
- Docker's addresses count as home addresses. With published ports, every caller can look like home, and the check passes everyone without a word.

| Setup | What we recommend |
|---|---|
| Linux | Host networking. The album sees the real address of each caller, and the home check works as in a normal install. |
| Docker Desktop on Mac and Windows | Publish the port on the home address of the computer only. At start and in Admin, the album says that it cannot check where callers are. The check of the address typed in the browser stays on, but it stops only ordinary browsers. |
| Behind a proxy | `--proxy-url` trusts a proxy on the same computer only. A proxy in another container is outside Preview 5. |

The guide says in its first lines: never forward this port on the router.

**Update and going back.** Stop, back up, start the new tag. Going back past database version 18 needs that backup. CI (P5-K3) tries this from the previous image, and restores a backup into an empty container.

## 9. Who builds what

| Part | Cards | Builder | Needs first |
|---|---|---|---|
| Receive videos | P5-B1 | Neon | this page |
| Process, store and play videos | P5-B2 | Neon | P5-B1 |
| FFmpeg check | P5-B3 | od-dev | nothing |
| Frame checks | P5-B4 | Neon | P5-B2 |
| Web pages, TV | P5-B5a, P5-B5b | Neon, Astra | P5-B2 |
| Backup | P5-B6 | od-dev | P5-B2 |
| Mac and Windows apps | P5-A1, P5-A2, P5-R1, P5-R4 | Astra, Neon | the contract |
| Known, copies | P5-R2 | Neon | P5-B1 |
| Faces | P5-C1, P5-C2, P5-C3 | Astra | P5-B2 |
| Docker | P5-K1, P5-K2, P5-K3 | od-dev | this page |
| Placement, space, highlights, guide, release | P5-R3, P5-B7, P5-H1, P5-K4, P5-F1, P5-F2, P5-K5 | Claude | see the cards |

P5-B1 and P5-B2 hold up most of the rest, so they are reviewed first. `album/hosting/uploads.py` is where changes would collide: the video code goes into its own module, `album/hosting/videos.py`, with small calls from the old one.
