---
title: "Preview 5 plan: import contract v2.2"
summary: The planned additions to the import contract for videos, resumable upload, single-kind batches and repeat imports. Partly built, not announced by the album yet.
type: reference
audience: [developer, agent]
sources: [album/IMPORT.md, album/hosting/uploads.py, album/hosting/import_queue.py, album/hosting/shared_edits.py]
verified: c1a00c7
---

# Preview 5 plan: import contract v2.2

**Planned, partly built.** The album does not announce any of this yet, so no app uses it. [album/IMPORT.md](../../album/IMPORT.md) describes what the album does now. Each pull request that builds a part of this page moves that part into `IMPORT.md` and removes it from here.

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

Two additions to `GET /api/import/info`. The field `video` is built and stays off until the album can also check and play a video (P5-B2):

```json
{"contract": 2, "knownDetails": true,
 "video": {"version": 1, "maxBytes": 4294967296, "maxBatch": 20, "chunkBytes": 8388608,
           "freeBytes": 812000000000, "formats": ["mov", "mp4", "m4v"]}}
```

| Field | Meaning |
|---|---|
| `knownDetails` | `known` also answers `older` and `refused` (section 2). |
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

Built, not announced yet: "Videos" in [album/IMPORT.md](../../album/IMPORT.md). Two rules for the apps stay here until they send videos:

- There is no `both`. **Photos and videos** in the app means photo batches and video batches in the same run. A batch is placed only when all its files are checked, so one long video in a mixed batch would hold back every photo beside it.
- Apps send photo batches first.

## 4. Sending one video

Built, not announced yet: "Videos" in [album/IMPORT.md](../../album/IMPORT.md), with the pieces, the refusal codes and what the app must do. Still missing is the check of the whole file against `sha256` after the last piece.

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
