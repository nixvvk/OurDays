---
title: "Preview 5 plan: import contract v2.2"
summary: The planned additions to the import contract for videos, resumable upload, single-kind batches and repeat imports. Not in the album yet.
type: reference
audience: [developer, agent]
sources: [album/IMPORT.md, album/hosting/uploads.py, album/hosting/import_queue.py, album/hosting/shared_edits.py]
verified: c1a00c7
---

# Preview 5 plan: import contract v2.2

**Planned, not built.** The album does none of this today. [album/IMPORT.md](../../album/IMPORT.md) describes what the album does now. Each pull request that builds a part of this page moves that part into `IMPORT.md` and removes it from here.

The reasons and the server side are in [the Preview 5 design notes](preview-5-design.md).

## What stays the same

- The contract number stays **2**. Every addition is announced by a field in `GET /api/import/info`. An app that sees no field must behave as it does today.
- An older app keeps working against a Preview 5 album. A Preview 5 app keeps working against an older album: it offers photos only and says why.
- Who may call, the refusal format, member ids, `recognize`, `scans`, `sender`, runs and sealing are unchanged.

## Words used here

- **Video**: one standalone video. The moving part of a Live Photo is not a video here. Apps never send it.
- **Transfer**: one video on its way to the album, possibly over several days.
- **Client id**: the app's own id for a file in a batch, today's `X-Upload-Id`.

## 1. What the album announces

Three additions to `GET /api/import/info`:

```json
{"contract": 2, "knownDetails": true, "minimumMembers": true,
 "video": {"version": 1, "maxBytes": 4294967296, "maxBatch": 20, "chunkBytes": 8388608,
           "freeBytes": 812000000000, "formats": ["mov", "mp4", "m4v"]}}
```

| Field | Meaning |
|---|---|
| `knownDetails` | `known` also answers `older` and `refused` (section 2). |
| `minimumMembers` | A batch may carry the rule "at least two family members" for photos without names (section 3). |
| `video` | Present only when the album can take videos now: FFmpeg passed its check, the privacy check is on, and originals can be kept. |
| `video.maxBytes` | Limit for one video. 4 GiB by default, set by the administrator. |
| `video.maxBatch` | Videos in one batch. |
| `video.chunkBytes` | The largest piece the album takes in one call. |
| `video.freeBytes` | Space the album can still use for new videos, after its own reserve. For the check before sending. It is an estimate. |

When `video` is absent, `videoUnavailable` may give the reason as one plain sentence for the app to show.

## 2. Which items the album already has

`POST /api/import/known` takes photos and videos alike, by library id and edit time. With `knownDetails` the answer has two more lists:

```json
{"known": ["A1/L0/001"], "older": ["B2/L0/001"], "refused": [{"id": "C3/L0/001", "reason": "format"}]}
```

- `known`: as today.
- `older`: the album received an **earlier edit** of this item. Preview 5 apps do not send it. The family's rule is that a photo edited after its import is not updated.
- `refused`: this same edit arrived in full and the album can never use it, for example an unsupported format. Apps do not send it again unless the person asks. A newer edit is not in this list.

An item is in at most one list. A transfer that never finished is in none.

**Why `older` is needed:** today an edited photo counts as new, so a repeat import sends it as a second picture.

## 3. Batches of one kind

`POST /api/import/batches` takes an optional `media`:

```json
{"source": "apple-photos", "library": "8E1C6A0C-…", "media": "video"}
```

- `photo` or `video`. Without the field the batch is `photo`, as today.
- The album refuses a photo in a `video` batch and a video in a `photo` batch, before it takes any bytes.
- There is no `both`. **Photos and videos** in the app means photo batches and video batches in the same run. A batch is placed only when all its files are checked, so one long video in a mixed batch would hold back every photo beside it.
- Apps send photo batches first.
- Send `media` only when `video` is announced. An older album refuses unknown fields.

### At least two family members

The apps check this rule themselves for photos with names. A photo without names has nobody to count until the album has looked at its faces, so the batch carries the rule:

```json
{"source": "apple-photos", "library": "8E1C6A0C-…", "minimumMembers": 2}
```

- The only value is `2`. Without the field the batch has no such rule, as today.
- It applies only to files sent with `recognize: true`. Pets do not count.
- Such a file is published only when at least two different members in it are confirmed, by a person or by automatic naming that is switched on for them.
- With fewer it stays private under **Sort imports**, in a group of its own, "Fewer than two family members". An administrator may still add it. Nothing is deleted.
- Send the field only when `minimumMembers` is announced. Without the announcement an app that has "At least two" chosen sends no photos without names, and says why in one sentence.

## 4. Sending one video

### Start or find a transfer

`POST /api/import/batches/<batch>/videos`

```json
{"client": "v-0001", "name": "clip.mov", "size": 734003200, "sha256": "<64 hex digits>",
 "id": "D4/L0/001", "rev": "2026-07-04T18:30:00Z",
 "taken": "2026-07-04T20:30:00-05:00", "location": "0.5000,-30.5000", "seconds": 62.4}
```

| Field | Rule |
|---|---|
| `client`, `name`, `size`, `sha256` | Required. `sha256` and `size` describe the exact file the app will send. |
| `id`, `rev` | The library id and edit time. Sent together, or not at all. |
| `taken`, `location`, `seconds` | Optional. `taken` is local time with its offset. |

The answer is `201` for a new transfer and `200` for one the album already has:

```json
{"video": "<32 hex digits>", "state": "receiving", "offset": 0}
```

- `state` is `receiving`, or `received` when no bytes are needed.
- **An exact copy costs no upload.** If a finished video with the same `sha256` and `size` is already on the album, the answer is `received` at once. The answer is the same whether that video is visible, waiting or removed, so it tells the sender nothing about a private review.
- The same call with the same `client`, `size` and `sha256` returns the current `offset`. This is how an app resumes.
- The same `client` with a different `size` or `sha256` is refused with code `changed`. The app uses a new client id for a new export.

### Send the bytes

`POST /api/import/batches/<batch>/videos/<video>/bytes`, body `application/octet-stream`:

```
Content-Range: bytes 8388608-16777215/734003200
```

- Pieces go in order, one at a time, each at most `chunkBytes`.
- `202 {"state": "receiving", "offset": 16777216}`. An offset in an answer is safely on the album's disk. It survives a restart.
- A piece that starts anywhere else gets `409` with the right `offset`. The app continues from there.
- A lost answer is harmless: the app sends the piece again, gets `409` with the next offset, and goes on.
- The last piece answers `"state": "received"`. The album then checks the whole file against `sha256`.

### Give up

`POST /api/import/batches/<batch>/videos/<video>/cancel` deletes the partial file. Use it when the person removes a video from an import that is still sending. A received video cannot be cancelled this way.

### Refusals

The body keeps `error` and adds a `code` an app can act on:

| Code | Status | What the app does |
|---|---|---|
| `offset` | 409 | Continue from `offset` in the answer. |
| `changed` | 400 | Start again with a new client id. |
| `space` | 400 | Stop sending videos, show the sentence, keep the queue. Photos may continue. |
| `size` | 400 | Skip the video and list it. |
| `kind` | 400 | A fault in the app: wrong batch for this file. |
| `off` | 400 | Videos were turned off or FFmpeg is missing. Read `info` again. |
| `gone` | 404 | The transfer expired. Start it again from zero. |

### What the app must do

- **Keep the exported file until the album says `received`.** Exporting the same video again can give different bytes, and then the transfer cannot continue.
- Never hold a whole video in memory. Read and hash it from disk.
- Send one video at a time. Wait 5, 10, 20, 40 and then 60 seconds between tries when the connection is lost.

A transfer with no new bytes for **7 days** is deleted. Photo uploads keep today's 24 hours.

## 5. State of a batch and finish

`GET /api/uploads/batches/<batch>` lists videos beside photos, with the same fields and two more states before `queued`:

| Status | Meaning |
|---|---|
| `receiving` | Bytes are missing. `offset` says how many arrived. |
| `received` | All bytes arrived. The whole-file check is next. |
| `queued`, `processing` | Waiting for, or in, the checks. |
| `ready` | The checks passed **and** the copy for watching is made. |
| `duplicate`, `similar`, `document`, `removed`, `error`, `published`, `dismissed` | As for photos. |

An `error` has a `code`: `checksum` (send it again), `format`, `unreadable` or `storage`. `format` and `unreadable` are what `known` later lists as `refused`.

Finish and the background queue take the same request as today. The list keeps the name `photos`, also for videos. The album refuses both calls while a file of the batch is still `receiving`.

A sealed run is safe to leave: the app can close, and the album goes on with checks and copies. In a run status that asks for processing, a new stage `video` reports its own progress and time.

## 6. What the apps offer

The first choice in Rules, for every import: **Photos only**, **Videos only**, **Photos and videos**. New families start with **Photos and videos**.

- **Videos only** lists no photos. It does not compare or send them, whatever their edit time.
- Before Start, the app shows: videos, minutes and size; how many the album already has; how many are longer than 10 minutes (skipped unless allowed); how many must first come from iCloud, with their size; and the free space on the album.
- Nothing is sent before Start.
- A date range limits the import, so a family can try one month first.
- Hidden, trashed and archived items stay out, by the same rules as photos.
- Google Takeout stores the moving part of a Live Photo as a separate file beside the picture. Apps pair them by name and leave the video out.

## 7. Tests every side writes

All with generated clips and invented names.

| Case | Server | Mac | Windows |
|---|---|---|---|
| Old app with new album, new app with old album | yes | yes | yes |
| Album restarts in the middle of a piece | yes | | |
| App quits and resumes on the next day | | yes | yes |
| Lost answer, repeated piece, piece out of order | yes | yes | yes |
| Wrong `sha256` | yes | | |
| No space at the start, and running out later | yes | yes | yes |
| Photo in a video batch, and the reverse | yes | | |
| The same file from two libraries | yes | | |
| `older` and `refused` items are not sent | | yes | yes |
| Live Photo parts are not sent | | yes | yes |
