# Importing photos from an app

How an import app on a family member's computer sends photos to the album, and what the album does with them. This is contract **2**, the one the Mac app in this repository (`../Sources`) speaks. The app picks the photos and says who is in them; the album checks each file, decides which event each photo belongs to, and answers with counts. Nobody types titles or places.

The routes live in `hosting/shared_edits.py`, `hosting/uploads.py` and `hosting/videos.py`; `test_import.py` and `test_videos.py` show every case below.

## Who may call

The same callers as the site: anything on the home network that reaches the album by one of its own names (`server` in the family settings). A request with another `Host`, or from a page of another site (`Origin`), gets `403`. There is no sign-in for importing, as for the upload page.

Every refusal is JSON, `{"error": "<a plain sentence>"}`, with `400` (the request is wrong, or the album cannot do it now), `403` (not allowed from there) or `404` (no such batch). The sentence is English; the app may show it as it is.

## The exchange

### 1. `GET /api/import/info`

```json
{"contract": 2, "album": "Our Days", "recordsSenders": true, "knownDetails": true,
 "members": [{"id": "anna", "name": "Anna", "aliases": ["Anna", "Hanna"], "kind": "person"},
             {"id": "rex",  "name": "Rex",  "aliases": ["Rex"],          "kind": "pet"}]}
```

Only when `recordsSenders` is true may an app ask who is sending. Offer people and an option to leave it blank. A choice is a private label for the administrator. It grants no permissions and has no bearing on the people in the photo or on duplicate checks.

On either transport, `albumId` identifies this album independently of its address. `generation` is an integer that changes when starting a recovered database. Scope local history to the album. If either value differs or is missing, check all eligible records again. Even with unchanged values, skip an image only upon confirmation from the album during this run. An address or a local receipt is insufficient.

Two optional top-level fields help a returning importer offer a date range. For example, `"photos": 42, "newest": "2025-03-01"`. `photos` counts distinct visible photos, including expandable frames. `newest` is the latest visible capture day in the album, in YYYY-MM-DD format without a time or location. Neither field includes held, hidden or removed photos. An empty album sends `"photos": 0` and omits `newest`. A nonempty album with no usable dates also omits `newest`. Older services may omit both. Omission means unknown. A client must never use these fields as proof that any particular file was imported.

The album's name and its members, in the album's main language. `aliases` are the names the family's photo libraries use for that member, so the app can match its own people to members. `kind` is `person` or `pet`.

### Documents and screenshots

The album looks for screenshot markers in the incoming file before removing metadata. It also checks native PNG dimensions and looks for a phone clock or home indicator in resized screen captures. A photo used as wallpaper may have family members in it. That does not clear a screen capture. Files cropped or stripped of these clues can still slip through. A matching aspect ratio alone does not trigger a hold.

When the optional visual worker is installed, it also compares the picture with document, screen and ordinary photo examples. This helps with cropped identity cards and lock screens where OCR finds little text. Document and screenshot prompts are scored separately from the sensitive-content prompts. Visual decisions can only add holds. The thresholds are heuristics, not probabilities. Update the worker file along with the service and restart it so the new checks apply.

The text check uses Tesseract TSV locally. Independent document fields and machine-readable identity lines can trigger a hold even on a small card. A generic page of text needs readable words spread across lines. OCR text is discarded. The upload status for both types remains `document`. Confirm a false positive only after inspecting the picture. An additional privacy hold takes precedence over any document decision. Previously reviewed pictures are left as they were.

Measure precision as confirmed documents or screenshots divided by all reviewed flags, including false alarms. Check a random sample of unflagged files for misses too. A decision to set a photo aside can have many reasons, so agreement with past choices is only a proxy.

### 2. `GET /api/uploads/status`

`enabled`, `indexReady` and `keepsOriginals` must all be `true` before sending; `error` is a sentence (empty when all is well). `maxFileBytes` and `maxBatch` are the limits for one file and for the number of files in one batch; `formats` lists what the album reads.

### Optional local privacy check

The album host (macOS, Linux or Windows with 64-bit CPython 3.12, 3.13 or 3.14) screens new uploads locally before they reach the album. Standard setup (`album/setup_readers.py` or `scripts/album-service.py install`) provisions this worker automatically into `~/.ourdays-readers`; for manual or custom server recovery see [installation, recovery and model verification](hosting/README.md#restore-or-install-local-upload-screening). No model is ever downloaded by the running service. Check the licenses and provenance of each dependency and weight before installation (`../THIRD-PARTY-NOTICES.md`). With the scored reader, privacy review starts at a score of 0.60 for directly detected exposed genitals or exposed female breasts. Poses, settings and other region labels cannot trigger it by themselves. A score measures the detector response. It cannot prove how much is exposed. This narrower rule can miss private pictures. Check your selection before sharing. Document and screenshot checks are independent.

The service applies this rule to future scored imports. A legacy reader that returns a single word keeps its conservative checks. Earlier holds stay private. Use **Sort imports → Recheck private photos** to compare saved readings without releasing anything. See [thresholds and limitations](../docs/parts/privacy-check.md#recheck-earlier-imports).

For a manual `<data>/privacy` installation without `setup_readers.py`:

1. Prepare a private directory outside the web root, alongside the service database. Assemble it under a temporary name while imports are paused. Keep it accessible only to the service account. Never allow uploaders to write executable files there.
2. Place the reviewed [privacy_worker.py](privacy_worker.py) at its root. Provide an isolated 64-bit Python 3.12, 3.13 or 3.14 virtual environment at `venv` with NumPy, OpenCV headless, ONNX Runtime CPU, Tokenizers and NudeNet 3.4.2 with its packaged 320n model. The adapter depends on that package's internal labels and preprocessing. Supply matching CLIP ViT-B/32 exports at `clip/vision_model.onnx` plus either precomputed `clip/prompts.f32` or `clip/text_model.onnx` and `clip/tokenizer.json`. Incompatible outputs block release.
3. Before activation, run `venv/bin/python -I -B privacy_worker.py clip` inside the staged directory with test input. Each request is a big-endian four-byte length and one JPEG. The worker returns one line per image, one of `clear`, `hold`, `document`, `screenshot` or `unavailable`. A blank colour sample should yield `clear`, invalid bytes should yield `unavailable`. Check with a disposable album and simulated holds before using real uploads. Restrict network access to this worker at the host level where possible.
4. Back up the database, rename the directory to `privacy` next to the database and restart the service. Verify `privacyGate` in upload status. This indicates enforcement, not a model health check. Activation persists across restarts. A missing runtime, timeout, invalid response or undecodable input holds the file for an administrator. Restore a working runtime and restart to recover. When rolling back to older code without enforcement, pause all imports first.

The worker receives only the album-sized JPEG through a pipe. The service stores the decision privately. A hold blocks upload previews, publication and bulk approval. An administrator can reveal a photo, set it aside or confirm it individually. After individual confirmation, several reviewed photos can be added together. Administrators can enter missing dates. Existing album photos remain visible until a person decides to hide them. For a retrospective check, use a separate authorized, local scan and the private review queue with kind `sensitive` and source `local-privacy-v1`. Recheck visibility and content before inserting proposals. Never export a list of private candidates to the website or repository. Pre-existing unchecked uploads need separate screening or individual review.

With the gate enabled, only identical bytes or identical decoded pixel fingerprints count as duplicates. A near match with a valid date, confirmed mapping and clear privacy and document checks can join an event at app finish. A web upload still requires its sender to choose to publish. The Similar photos view checks affected events even after a saved grouping pass. It preserves stacks and previous answers. Unscreened installations retain the earlier import settlement rules.

### What the family sees after import

1. **Sort imports** shows private holds, document and screenshot checks, missing names and dates. Exact copies are skipped. A normal second shot goes to Similar photos once it clears the checks. The separate **Privacy check** is for pictures already visible. A flag there never hides a picture by itself.
2. **Confirm people** uses existing library tags and approved examples. Choose the whole family or one person in Quick setup. A family round with a question answered for someone counts toward that person's limit of five short rounds, including their individual rounds. All groups remains optional. Face checks are separate measurements. Neither setup nor checks turn on automatic naming. With the live background face reader (`setup_readers.py`), new imports are indexed automatically while the album stays online (`waitingIndex` counts visible imports not yet in the active generation); on manual `--manual-readers` servers, [refresh the local index](recognition/README.md) after import. A scan that found zero faces still counts as complete.
3. **Similar photos** has two views. Review groups is for uncertain sets. Groups and covers lets you change the visible frame or show every shot separately. With local screening enabled, the importer can put a verified resize or re-encode behind its matching frame during publication. It keeps both files. This is separate from the later pass for bursts.
4. **Event covers** changes the picture on an event card. Events and trips still follow the placement rules below.

The copy check is deliberately conservative. It compares up to four close candidates outside the database write. The pictures must share an event, mapped people, a capture time down to the second other than midnight, and nearly the same proportions. It checks normalized RGB differences after resampling. A mean difference of at most 1.5% is necessary but insufficient. A concentrated local change can veto a match even when the average error is tiny. These are image comparisons, not expression recognition or a calibrated probability. Crops, compression artifacts or missing data can leave copies apart. Inspect a stack and show its photos separately if a real difference was missed. The check leaves earlier stacks and manual decisions alone.

### 3. `POST /api/import/known`

```json
{"source": "apple-photos", "library": "8E1C6A0C-…",
 "photos": [{"id": "A1B2…/L0/001", "rev": "2026-07-04T18:30:00Z"}]}
```

At most 2,000 photos a call. `source` names the kind of library (small latin letters, digits, hyphens); `library` is an id the app made up for this one library and keeps (letters, digits, `. _ : -`). `id` is the photo's id in that library (printable ASCII without spaces, up to 200 characters) and `rev` the time it was last edited there.

Answer: `{"known": ["A1B2…/L0/001"]}`: the photos of **that library** the album received before in the same or a newer edit. A photo counts once its batch was finished and its file was read, whatever became of it: placed, waiting for a parent, a copy of a picture the album has, or refused for good by a parent. A photo that failed, or that sits in a batch nobody finished, is not known, so the app sends it again. An edited photo (newer `rev`) is not known either; without the next paragraph it arrives as a new picture.

When discovery advertises `"knownDetails": true`, the question takes photos and videos alike, and the answer has two more lists:

```json
{"known": ["A1/L0/001"], "older": ["B2/L0/001"], "refused": [{"id": "C3/L0/001", "reason": "format"}]}
```

- `older`: the album received only an **earlier edit** of this item. Do not send it: a photo edited after its import is not updated, and it would become a second picture. This is for ids that stay with one picture, as in Apple Photos. Where the id stands for a file name, as in the Windows app, a newer file can be another picture: send it. The album recognises an exact copy.
- `refused`: this very edit arrived in full and the album can never use it. `reason` is `format`, `length`, `unreadable` or `failed`. Do not send it again unless the person asks. A newer edit is in no list, because it may work.

An item is in at most one list. One that is in none is new to the album, or its transfer never finished: send it. An older album answers with `known` alone.

### 4. `POST /api/import/batches`

`{"source": "apple-photos", "library": "8E1C6A0C-…"}` → `201 {"id": "<32 hex digits>"}`. A batch holds up to `maxBatch` files. The upload page does not list these batches.

An app may include `"sender":"anna"` in the create request when advertised. Use a current member ID with kind `person`. Unknown, missing, malformed and pet IDs leave the field blank without interrupting the import. Only the ID is saved. The administrator sees the current name after a rename, or a removed-member indicator if the ID has gone away. The batch reply and viewer pages omit this label. Uploads from the browser upload page (`/upload.html`) or the upload helper (`agent_upload.py`) record no sender and do not appear in the admin Imports list.

### 5. `POST /api/uploads/batches/<batch>/files`

The file's bytes as the body, one file a call, answered with `202`.

| Header | Meaning |
|---|---|
| `Content-Type: application/octet-stream` | required |
| `X-Upload-Id` | The app's id for this file within the batch: letters, digits, `-`, `_`, up to 100. Sending the same id again is safe: the first copy stays. |
| `X-File-Name` | The file's name, percent-encoded. Only its extension matters. |
| `X-Source-Id`, `X-Source-Rev` | The photo's id and edit time in the library, as in step 3. Sent together, or not at all. Without them the album cannot answer step 3 for this photo later. |
| `X-Taken-At` | Optional. The capture time the library records, ISO 8601. |
| `X-File-Time` | Optional, only when step 1 returns `fileTime: true`. The time when the file was saved, ISO 8601 with an offset, for a photo whose capture time nobody knows. Send it instead of `X-Taken-At`. The album keeps it as a guess and never as a date. |
| `X-Location` | Optional. `lat,lon` in degrees, as the library records it. |

A photo with only a guessed date waits in **Sort imports**, also when its people are known for certain. A person accepts or changes the day. Our apps send `X-File-Time` only for photos without a name (`recognize: true`): the picture itself has no date, and Apple Photos, Google (`photoTakenTime` equal to `creationTime`) or the folder knows only the day of saving. The album ignores the first of January 1970, 1980 and 2000, days before 1990 and days to come.

The album reads time and place from the file first. For location it tries EXIF GPS and then a complete pair of EXIF latitude and longitude fields in embedded UTF-8 XMP. It treats exactly `0,0` as missing. Valid points near zero and points on either axis are accepted. Dates and people never supply coordinates. When a map is empty, the album has no usable coordinates for the displayed selection. The original source may have more information. `X-Taken-At` and `X-Location` only fill what the file lacks (the batch state then says `"dateFrom": "sender"` or `"placeFrom": "sender"`). The album keeps the **clock time as written** and ignores the offset, because photos in the album carry local time. So send local time with its offset when the library knows it (`2026-07-04T20:30:00-05:00` is stored as 20:30). A time sent in UTC is stored as that UTC clock time, and an evening photo may land on the next day.

A malformed header is refused with `400` and the file is not taken. A batch that was finished takes no more files (`400`).

### 6. `GET /api/uploads/batches/<batch>`

`{"files": [{"id": "<X-Upload-Id>", "file": "<the album's id>", "name": "…", "status": "…", …}], …}`. In a batch an import app opened, `id` is the app's `X-Upload-Id` and `file` is the album's file id (`upload` is omitted). `name` and check details appear while the batch is open for non-duplicate files; for `duplicate`, `dismissed`, `removed` or `deleted` files, and after finish, only `id`, `file`, `status` and (when present) `reason` and `members` remain (`name` is omitted). Poll until no file is `queued` or `processing`.

| Status | Meaning |
|---|---|
| `queued`, `processing` | Not checked yet. |
| `ready` | Passed the checks; will be placed at finish. |
| `duplicate` | The same file bytes or decoded pixels as a previous image. |
| `similar` | Waiting for review. With local screening this can be a private hold or a file awaiting folder placement. A sender must never infer that it is safe to show. |
| `document` | Looks like a document or a screenshot. |
| `removed` | A parent deleted this picture for good; it stays out. |
| `error` | The file could not be read, or its original or the result of the checks could not be stored. See `reason`. |
| `published` | In the album (after finish). |
| `dismissed` | Set aside as a copy of a picture the album has (after finish, or by a parent). |

### 7. `POST /api/import/batches/<batch>/finish`

```json
{"photos": [{"id": "<X-Upload-Id>", "members": ["anna"], "pet": false}]}
```

When step 1 returns `unlabelledImport: true`, a client may explicitly include an unlabelled photo with `{"id":"scan","members":[],"pet":false,"recognize":true}`. This option is per file and cannot be combined with a member, `pet: true` or `petFound: true`. An empty list alone is still invalid. Check compatibility before sending bytes. Keep all existing exclusions in effect.

A new unlabelled file enters `waiting` privately. Copies and failures keep their usual results. `faceReader` reports whether local face processing is configured and available for this path. Without it, use **Sort imports**. A confirmed name or a verified, individually enabled automatic match may admit a photo after screening. A suggestion alone cannot. A retry of the original receipt is not a request to publish.

**At least two family members.** The app checks this rule itself for photos with names. For photos without names the album has to apply it after recognition. When step 1 returns `minimumMembers: true`, open the batch with `"minimumMembers": 2` beside `source` and `library`. The only value is `2`; leave the field out for no rule. A file sent with `recognize: true` is then added by itself only when at least two different members in it are named, by an administrator or by automatic naming that is switched on for them. Pets do not count. With fewer names it stays private in **Sort imports** with a note about the rule, where an administrator can still add it. Without the announcement do not send the field: an app with this rule chosen then sends no photos without names, and says why.

An album that supports private review of dog and cat detections advertises `petScanReview: true` in step 1. A selected named pet uses the existing member fields and needs no search. When an optional search is the reason a picture qualifies, send `X-Pet-Found: 1` with its file and `"petFound": true` on its finish entry. This includes an animal needed to meet the minimum alongside a named person. Use `"pet": true` on an animal-only file. Leave the extra matches out if the capability is absent.

The hold starts on receipt and survives retries. These files count as waiting and appear in Admin with **Pet found by the app**. Ordinary privacy and document checks still apply. The marker supplies no animal identity.

`members` are member ids from step 1: the family members in the photo. A named photo needs at least one, unless `pet` is `true` (the photo is there for the family's dog or cat; a pet that is itself a member goes into `members`). An id the album does not know is refused with `400`: the member list changed, so the app should read step 1 again. The call is refused while files are still being checked.

```json
{"added": 7, "alreadyInAlbum": 1, "waiting": 1, "failed": 1,
 "events": [{"id": "uploaded-event-week-porto-2026-07-06", "title": "Porto · 6–12 July 2026", "new": true, "photos": 5}]}
```

The four counts are about the photos named in this call and always add up to their number.

- `added`: in the album now, including a frame that went behind the photo it repeats.
- `alreadyInAlbum`: the album has this picture, or a parent deleted it for good.
- `waiting`: on the parents' list on the admin page ("Held at upload"), with the people the app named.
- `failed` includes unreadable files, originals the service could not verify and missing uploads.

When discovery advertises `"scans":true`, an app can send `"scans":{"year":1975,"folder":"Rainy days"}` in the create request or on an individual finish photo. Use `"year":null` for an unknown year. A photo choice replaces the entire batch choice. Each overrides both the scanner date and any sender time. With neither option, the existing capture-date rules apply. Send just a short title, never a path. Photos still pass all the checks. The chosen year also applies if an administrator later admits a held file. Repeating finish cannot change a published date.

An app import without a capture day keeps its original and passes the same privacy, document, duplicate and membership checks. A year-only picture joins its folder in that year. A picture without a year appears under **Old photos**. The service never invents January 1. Earlier versions could reject files without dates.

`events` lists the events that received photos; `new` marks events this batch created. Calling finish again changes nothing and gives the same answer; each photo is placed once.

## Optional background handoff

When `GET /api/import/info` advertises `backgroundImport: true`, one press of Send can transfer many batches without waiting between them. The original finish route remains available for clients that do not opt in. Never change protocols midway through a submitted run.

1. Generate a fresh private `run` value (32 lowercase hex digits from a random UUID). Keep it in the local checkpoint alongside the approved revisions. Never place it in a URL, logs or public pages. Reuse it only for the same source, library and album.
2. Upload each batch as before. After the last file of that batch, post `{"run":"…","photos":[…]}` to `/api/import/batches/<batch>/queue`. Use the same choices as finish for exactly the files received, excluding local skips. A 202 reply gives `accepted`, the count for the batch. It authorizes the server to finish that batch independently, even before later batches arrive. The batch cannot accept additional bytes or a separate interactive finish. Retrying the identical request is safe. Continue sending the next batch immediately.
3. All status calls are JSON POSTs to `/api/import/runs/status`. After a lost acknowledgement ask with `{"run":"…","batch":"…"}`. The response gives the accepted count or zero. After sending all batches, use `{"run":"…","seal":601}` with the actual number of submitted files. The server checks the count and closes the run to further batches. Repeating the same seal is safe. Only now tell the sender they can close the app. No run is needed when nothing was transferred.
4. Ask with `{"run":"…"}` for `state` (`receiving`, `processing`, `complete` or `attention`), `total`, `checked`, `added`, `alreadyInAlbum`, `waiting`, `failed`, `blocked`, `started`, `finished` and `secondsRemaining`. Times are Unix seconds. The estimate can be null and covers checks only. The final four outcome counts add up to `total` on completion. Fetch individual receipts from the usual batch route if needed.

If `processingProgress` is true, send `includeProcessing: true` on the run status request (without `batch`). The file receipt is unchanged. Once its state is `complete`, the reply also contains `processing` with `state` (`processing`, `attention` or `complete`), `stages` and `secondsRemaining`. Continue polling until this second state is complete. An attention result needs administrator help. Do not send files again. A run with videos looks different while it is still `processing`: see "The progress of a run with videos". Each stage reports `module`, `done`, `total`, `active` and `failed` for work on files from this run only. Manual decisions do not keep a run open. Estimated seconds use recent measured time per item per stage and can be null during warm-up or a pause. They exclude unrelated jobs that may share the worker.

The server continues across restarts without a connected sender. It checks every file using the same rules as interactive finish, including private holds and document checks. An interrupted finish can be replayed. Repeated placement failures produce `attention`, never false success. Check the server configuration and family mappings, then restart the service to retry blocked placement. A sender who stops before sealing may already have approved earlier batches. Resume with the same selection to close the run.

## What the album does at finish

**Places every `ready` photo into an event** (`UploadStore.auto_groups`), by the rules the family's regrouping follows:

- Classify each located photo using the home for its capture date. At or inside the configured radius, it belongs with nearby everyday photos or in the home week (day if weekly grouping is off).
- A single photo beyond the radius starts a trip. Separate same-day stops more than 35 km apart. Use the existing bridge distance across one empty day.
- For a photo without GPS, two located neighbours from the same camera can establish an event when they bracket that photo within 30 minutes on either side and are within 1 km of one another. On a day split between home and travel, a camera linked to exactly one event can place its other frames there. The service uses a private hash of camera make and EXIF body serial when available. Model, sender and library alone are insufficient. No coordinates are inferred.
- A single away photo appears as a short trip only under Trips until confirmed in the home preview. A reported location error above 1 km disqualifies a lone point.
- A face or a matching date never puts a photo without coordinates into a trip. Keep uncertain frames separate on travel dates. Manual additions to a GPS-backed trip need confirmation when there is no location.
- Without a dated home, use an existing nearby event or start an ordinary event.

Homes and distances come from the family settings, stored in the service with `shared_edits.py homes-set` (see `hosting/README.md`). Parents can rename, move and merge afterwards as with any event.

**Without the optional gate, settles plain repeats** (`Admin.import_settle`), the way a parent does with the two group buttons of "Held at upload": a `similar` file that is a copy of a picture the album has is set aside (`dismissed`), and another frame of a moment the album shows, taken within a minute of it, goes behind that photo as a stack (`published`). Each is one step a parent can take back on the admin page. Everything else that is `similar`, and every `document`, waits for a parent.

**Rescues photos of an import nobody finished.** If the same file was sent before in a batch that was never finished, the earlier copy is taken over instead of calling the new one a duplicate of a photo that is in no event. This holds for a file that passed the checks and for one that was held back as `similar` or `document`: the held one is then settled, or waits for a parent, with the people this finish names. So a file that is `duplicate` before finish can be `published`, `dismissed`, `similar` or `document` after it, and `waiting` in the answer can be larger than the number of files the app saw held. The counts in the answer are what happened; an app that keeps a result for each photo reads the batch once more after finish. A file that already waits for a parent after a finished import stays where it is: its repeat counts as `alreadyInAlbum`.

## Videos

An app sends videos only when `GET /api/import/info` has the field `video`. Without it the album refuses all of this with code `off`. An older album refuses unknown fields.

```json
"video": {"version": 1, "maxBytes": 4294967296, "maxBatch": 20, "chunkBytes": 8388608,
          "freeBytes": 812000000000, "formats": ["mov", "mp4", "m4v", "3gp", "3g2", "avi", "divx", "wmv", "asf", "mpg", "mpeg", "mts", "m2ts", "dv", "mkv", "webm"],
          "fileTime": true}
```

`formats` has the endings of the files that this album takes. `mov`, `mp4` and `m4v` are always there. The others depend on its FFmpeg, and an older album names none of them. An app offers only files with an ending from this list. The album itself goes by the first bytes of a file and not by its name. `fileTime` says that the album knows the field of that name below. An older album refuses it.

`maxBytes` is the limit for one video, `maxBatch` the number of videos in one batch and `chunkBytes` the largest piece of one call. `freeBytes` estimates the space for new videos after the album's own reserve and the transfers that have already begun. Without a working FFmpeg, or in an album without the local privacy check, the field is absent, and `videoUnavailable` has one sentence for the app to show.

A **video** here is one standalone video. The moving part of a Live Photo is not one; apps never send it.

### A batch of videos

`POST /api/import/batches` with `"media": "video"`. Without the field, or with `"photo"`, the batch takes photos. A photo in a video batch and a video in a photo batch are refused with code `kind`, before the album takes any bytes.

**People to keep out.** When `video.keepOut` is true in step 1, send with every video batch whom somebody keeps out of this import: `"keepOut": ["<member id>"]`, and `"keepOutOthers": true` beside it when one of them is not a member of the album. Send `"keepOut": []` when nobody is kept out. The app still leaves out every video in which it knows such a person. With the list the album can add a video by itself when it surely recognises somebody of the family: with an empty list at once, and otherwise only when it can rule out these people. Without the field a video waits until an administrator has answered the question in **Videos to check**. An album that does not say `video.keepOut` refuses the field.

### Start or find a transfer

`POST /api/import/batches/<batch>/videos`

```json
{"client": "v-0001", "name": "clip.mov", "size": 734003200, "sha256": "<64 hex digits>",
 "id": "D4/L0/001", "rev": "2026-07-04T18:30:00Z",
 "taken": "2026-07-04T20:30:00-05:00", "location": "0.5000,-30.5000", "seconds": 62.4}
```

| Field | Rule |
|---|---|
| `client`, `name`, `size`, `sha256` | Required. `client` is the app's own id for the file, by the rule of `X-Upload-Id`. `size` and `sha256` (lower case) describe the exact file the app will send. |
| `id`, `rev` | The library id and edit time. Sent together, or not at all. |
| `taken`, `location` | Optional, as `X-Taken-At` and `X-Location`. |
| `fileTime` | Optional, only when `info` has `"fileTime": true` and the app knows no `taken`: when the file was last changed, with an offset. The album takes it as a guess, because copying a file often changes it. |
| `seconds` | Optional, the length. The album uses it to estimate the space for the copy for watching. Without it, the estimate is the size of the original. |

The answer is `201` for a new transfer and `200` for one the album already has:

```json
{"video": "<32 hex digits>", "state": "receiving", "offset": 0}
```

- `state` is `receiving`, or `received` when no bytes are needed.
- The same call with the same `client`, `size` and `sha256` returns the current `offset`. This is how an app resumes.
- **An exact copy costs no upload.** If a finished video with the same `sha256` and `size` is on the album, or was deleted for good, the answer is `received` at once. The answer does not say which, so it tells the sender nothing about a private review.
- **A video that a restore could not bring back is sent again.** A backup on a small disk can lack the files of some videos. For such a video the answer is `receiving`, as for a new one. When the bytes are checked and the copy is made, the video is back in its old place, with its id, date and hidden state. The new transfer becomes `duplicate`. A video that was deleted for good stays out.

### Send the bytes

`POST /api/import/batches/<batch>/videos/<video>/bytes`, body `application/octet-stream`:

```
Content-Range: bytes 8388608-16777215/734003200
```

- Pieces go in order, one at a time, each at most `chunkBytes`.
- `202 {"state": "receiving", "offset": 16777216}`. An offset in an answer is safely on the album's disk. It survives a restart.
- A piece that starts anywhere else gets `409` with the right `offset`. The app continues from there.
- A lost answer is harmless: the app sends the piece again, gets `409` with the next offset, and goes on. After the last piece the repeated call answers `202` with `received`.
- When the connection is lost in the middle of a piece, the whole piece is sent again. The new call does not wait for the old one.
- The last piece answers `"state": "received"`.

### After the last piece

The album compares the whole file with `sha256` in the background, one video at a time. `GET /api/uploads/batches/<batch>` lists the videos of the batch in `files`, each with `id` (the app's `client`), `file`, `status` and, while the batch is open, `name`:

| Status | Meaning |
|---|---|
| `receiving` | Bytes are missing. `offset` says how many arrived. |
| `received` | All bytes arrived. The check of the whole file is next. |
| `queued` | The file is right. It waits for the next step. New photos go first. |
| `processing` | The album makes the poster and the copy for watching, or checks the pictures for private things and documents. This can take longer than the video itself. |
| `ready` | Every check has passed. |
| `similar`, `document` | Held for an administrator, as for photos. |
| `duplicate`, `removed` | As for photos. The same video can also be added or deleted while this one is on its way. |
| `error` | `code` says what to do, `reason` is a sentence. |

The code of an `error`:

- `checksum`: the bytes are not the ones the app named. `storage`: the album could not read or save the file. For both, the app starts the transfer again with the same `client`. The answer has a new `video` and `offset` 0.
- `format`: not a video of at least half a second in one of the `formats`. `length`: its length cannot be read, not even from its pictures. `unreadable`: the video is damaged. `failed`: three tries to make its copy did not work on this computer, which can be too slow or have too little memory. When FFmpeg fails at once and twice in the same way, there is no third try. The app does not send these files again by itself.

Finish and the background queue take the same request as for photos, and the list keeps the name `photos`. Both answer `400` while a video of the batch is still `receiving`. Finish also waits for the checks. The queue takes the batch as soon as every video has arrived and finishes it after the checks. A batch that was finished or queued takes no more videos.

**Which date a video gets.** In this order: Apple's date in the file, `taken`, the date of recording in the file, `fileTime`. The last one is a guess. In an old format (all `formats` but `mov`, `mp4` and `m4v`) the date of recording is a guess too. A guess never puts a video into an event: the video waits in **Videos to check** with the day filled in, and an administrator keeps or changes it. 1 January 2000, a day before 1990 and a day in the future count as no date in the file and in `fileTime`: that is a camera without a set clock. `taken` is used as it is.

**Where a video goes.** At finish, each `ready` video goes into an event by the rules for photos ("What the album does at finish"). The answer has the same counts and `events`. A video without names (`recognize`) counts as `waiting` and stays out of sight until an administrator adds it in **Videos to check**, or until the album surely recognises somebody of the family and adds it by itself. With `"minimumMembers": 2` it waits until two members are named in it, or until an administrator adds it by hand after **Show them**. An administrator names people in it under **Faces in videos**. A video that an administrator allows after finish goes into its event by itself, with the people that finish named. Two copies that waited together become one video.

### The progress of a run with videos

Preparing and checking a video can take longer than the video itself. So a status request with `includeProcessing: true` gets `processing` for a run with videos also while the run itself is `processing`, and not only when it is `complete`. **Only a run with at least one video looks like this.** A run of photos answers as before.

```json
{"state": "processing", "total": 2, "checked": 1, "added": 0, "alreadyInAlbum": 0, "waiting": 0, "failed": 0, "blocked": 0,
 "started": 1782000000, "finished": 0, "secondsRemaining": null,
 "processing": {"state": "processing", "secondsRemaining": 340,
                "stages": [{"module": "video", "total": 2, "done": 1, "active": true, "failed": false}]}}
```

- The stage `video` comes first and counts videos. `done` are those with a result, also a held, refused or duplicate one. The result of each is in the batch.
- `failed` is always `false` for this stage. A video that cannot be used counts as `failed` in the run.
- `secondsRemaining` of `processing` comes from the length of the videos and the measured speed of this computer. It is `null` until the album has measured both steps, while a check does not work, and when the app did not send `seconds`. The one of the run itself is `null` while videos are being checked.
- `done` can equal `total` while the run is still `processing`: then the album places the batch. Ask until both states are `complete`.
- An app that sends videos must know the stage `video`. An app that does not send them never gets it.

### Give up

`POST /api/import/batches/<batch>/videos/<video>/cancel` with `{}` deletes the partial file and answers `{"ok": true}`. Use it when the person removes a video from an import that is still sending. A video that has arrived in full cannot be cancelled this way (`400`).

### Refusals

The body keeps `error` and adds a `code` an app can act on:

| Code | Status | What the app does |
|---|---|---|
| `offset` | 409 | Continue from `offset` in the answer. |
| `changed` | 400 | The size or `sha256` is not the one the transfer began with. Start again with a new client id. |
| `space` | 400 | Stop sending videos, show the sentence, keep the queue. Photos may continue. The bytes that arrived stay. |
| `size` | 400 | Larger than `maxBytes`. Skip the video and list it. |
| `kind` | 400 | A fault in the app: wrong batch for this file. |
| `off` | 400 | The album takes no videos now, or has no working FFmpeg. Read `info` again. |
| `gone` | 404 | The transfer expired, or its import was discarded. Start it again from zero. |

A refusal without a `code` is a fault in the request, such as a missing field or a piece that is too large.

### What the app must do

- **Keep the exported file until the album says `received`,** and if possible until its `status` is `queued`. Exporting the same video again can give different bytes, and then the transfer cannot continue.
- Never hold a whole video in memory. Read and hash it from disk.
- Send one video at a time. Wait 5, 10, 20, 40 and then 60 seconds between tries when the connection is lost.

A transfer with no new bytes for **7 days** is deleted. Photo uploads keep their 24 hours.

Videos that arrived in full wait for finish or the queue. When neither comes and the batch gets no new bytes for **30 days**, the album deletes them. Nobody has seen them yet, and `known` does not name them, so a later import sends them again. A transfer into an import that an administrator discarded is deleted at once, and its next piece gets code `gone`.

## What the album keeps about a file

Beside each received file: the photo's id in the sender's library and its edit time, so step 3 can be answered. The time and place sent in headers are used once, when the file is checked, and are then stored only as part of a photo the album keeps; for a file the album does not keep they are dropped. Originals stay on the server and are never served as they are.

## Trying an app against a real album

`python3 local_album.py` starts this service with its pages on `127.0.0.1`, with a made-up family and drawn pictures, and prints the address to connect to. `--empty` starts without photos.

For the drawn weekend in `../demo`, start it with that weekend's family: `python3 local_album.py --family fixtures/lantern-bay-family.json --empty`. Ivy, Kit and the pet Pip live at Acorn Quay; home days are single events there, so the two home days of the weekend stay apart from the trip. The real album holds one of the nine drawings back: the two pictures taken at home on different days look alike to it, and a look-alike that is not another frame of the same minute waits for a parent. A check that expects every picture to be added at once has to allow for that.

## Hidden items skipped by import apps

Before offering or sending photos, import apps skip hidden items by default:

- **Apple Photos (Mac):** items in the **Hidden** album are never offered or sent.
- **Google Takeout (Mac and Windows):** items marked `trashed: true` are never offered or sent; items marked `archived: true` are skipped by default in Release 1 (a duplicate copy marked trashed or archived applies that restriction to the merged photo). Google Photos Locked Folder is not exported in Google Takeout.
- **OS and archive hidden flags:** hidden files and folders exposed by the operating system or archive metadata (such as Windows `Hidden`/`System` file and ZIP attributes, and dot-prefixed hidden names) are skipped automatically.

## Known limits

- A new trip is named at country level unless the album already knows a place nearby.
- Nearby destinations can still require a manual split.
- An edited photo arrives as a second picture; the earlier one stays until a parent removes it.
- A member's `kind` (`person` or `pet`) can be set in the family settings file or when adding a pet on the admin page (`POST /api/admin/members` with `kind: "pet"`, `group: "pets"`); existing members keep their `kind`.

## Checking an existing album without sending photos

On direct HTTPS this service supports a read-only comparison and a separate administrator approval. It advertises `update:1`, `updateModes` and the page fields there. An app must wait for that flag before offering an approval. Sending new photos stays a separate choice. An import still finishes using the rules above, including the usual holds for photos requiring review.

### What the album can prove today

`UploadStore.receive` stores the SHA-256 of the bytes received in `upload_files.sha` for new files accepted by `POST /api/uploads/batches/{batch}/files`. This includes the web uploader and import apps that use that route. A digest covers exactly the file submitted, which may be an exported version. The album might have a hash even if the image was subsequently held or dismissed.

A source receipt from `known` alone does not establish a visible match. A record without a verified source link or an eligible received-file digest answers `unverified`. This includes ordinary first-archive files with no verified links. Pixel fingerprints, similar scenes, filenames, capture times and matching people cannot substitute for a digest. A missing match gives no permission to send bytes.

### Discovery and authorization

Keep `GET /api/import/info` at `"contract":2`. A server that implements this extension also advertises these optional fields. Values in examples are fictional. Opaque identifiers are abbreviated.

```json
{"update":1,"updateModes":["names","exact"],"albumId":"demo","generation":4,"catalogRevision":8,"pageSize":2000}
```

- `albumId` is stable for the album. A verified restore raises the integer `generation` before serving clients. Ordinary edits change `catalogRevision`. Clients discard any outstanding selection on a generation or album change. The counter alone cannot prove freshness following a rollback.
- Without support for this exchange, stop the names flow. Continue to offer ordinary contract 2 imports only as a separate user choice. Never turn a failed check into a file transfer.
- Changing existing photos requires the album administrator's session over direct HTTPS. Use same-origin JSON POST under `/api/admin/import/update/` so the administrator cookie stays within `/api/admin/`. A sender label grants no rights. Limit each request to 2 MiB and at most the advertised page size, capped at 2,000 rows. Reject malformed requests with 400, an absent session with 401, a forbidden origin with 403 and a stale or conflicting selection with 409. Errors disclose no protected photo, hidden name or other administrator’s choices.

### Check for changes

Resolve local exclusions first. A Keep out match excludes the whole photo. Confirm those decisions before sharing identifiers. Include only permitted names and pets. Local receipts must not remove possible updates. On a replacement computer, display **Not checked yet** until there is an answer.

`preview` is read-only. It writes no records, profiles, links, job or progress. A short-lived authenticated token binds the returned choices to this session, the album, generation, request and current target versions. A lost session or an expired token requires checking again. No durable resume. Example request and reply follow.

```json
{
  "albumId":"demo","generation":4,"catalogRevision":8,"source":"apple-photos","library":"library1",
  "photos":[{"id":"B","rev":"2025-01-03T10:00:00Z","members":["p","new-1"],
             "sha":"aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"}],
  "newMembers":[{"ref":"new-1","name":"Biscuit","kind":"pet"}]
}
```

```json
{"token":"page1","lifetime":1800,"results":[{"index":0,"status":"add","ref":"r1","members":["new-1"],"link":true}]}
```

Return one result per input, in order. With `names`, accept an unchanged, verified source link to a unique eligible visible photo. With `exact` and separate consent, the client can also supply `sha`, the lowercase SHA-256 of a locally available file. Avoid downloading an original just to check. A unique, eligible byte match can propose a new source link. Never accept a link based only on a client assertion.

- `add` lists only missing members and indicates whether approval also creates a link. Show the proposed link and the names together. A verified match needing only a link can return an empty member list with `link:true`.
- `unchanged` needs no action. `review` means an ambiguous match, changed revision or disputed identification needs an administrator's decision. Never override an explicit rejection.
- `unverified` also covers unavailable, private, deleted, dismissed or otherwise protected targets. Do not return their identifiers, rejection history or details. Only `add` supplies an actionable reference.

Treat each proposed member as a page-local reference. The server generates an ID and validates the whole proposed family with the **same validator as Admin → Family**, both when checking and immediately before applying. This includes the member limit, language, name length, characters, kind, alias collisions and protection of existing names and birthdays. Reject duplicate references or collisions with existing IDs. Only create a member when an approved addition needs it. Use the returned real ID on subsequent pages.

### Approving names and links together

After explicit administrator approval, POST to `apply` with the selected references and a unique operation ID. The client must retain the exact approved request in memory for retries.

```json
{"albumId":"demo","generation":4,"token":"page1","refs":["r1"],"operation":"op1"}
```

```json
{"operation":"op1","photos":1,"names":1,"links":1,"created":[{"ref":"new-1","id":"pet-b","name":"Biscuit","kind":"pet"}]}
```

Authenticate and check the album and generation first. For an identical committed operation in that scope by the same administrator return the original receipt, including the created member, even if the original preview has since expired. Reject a changed request reusing that ID. A new operation needs an unexpired selection (30 minutes), fresh authorization and revalidation of all affected inputs, targets, versions and vetoes. Reject the entire page on any conflict. Save additions, verified links and the receipt atomically. Never publish or unhide a photo, change source tags, or add training examples in this operation.

A second check proposes only changes still missing. Successful pages remain independently undoable if a later page fails. `history` lists recent operations across administrators and their current state. Only the original administrator may replay an apply. Another signed-in administrator can see operation IDs, counts and Undo status, and can undo the changes even if the first account is gone. After a lost response check history before starting again. No image route is used in this exchange.

### Undo and separate approvals

```json
{"albumId":"demo","generation":4,"operation":"op1"}
```

Post this request to `undo`. Return the actual changes, for example `{"names":1,"links":1,"undone":true}`. Remove only names and source links created together by this operation. Preserve pre-existing links, later independent confirmations, profiles, and original library tags. Repeated Undo removes nothing further. Retrying an already undone apply must never recreate its effects. The [offline archive check](ARCHIVE-LINKS.md) has its own approval and Undo.

Send the current `albumId` and `generation` to `history`. It returns `operations`, up to 50 receipts in this generation, newest first, with an `undone` flag. Earlier names and links in a recovered backup still apply. A restored generation requires a new comparison. A new-file send always needs its own explicit choice.


## Member suggestions on a home network

When plain HTTP info advertises `suggestMembers`, an explicit action can POST `/api/import/suggestions` with `albumId`, `generation` and `entries`. Each entry contains only `name`, `kind` and `group`. People use family or relatives, pets use pets. Normal family name and alias validation applies, up to 40 characters and 40 members in total. Success returns only `{"ok":true}`. No login, member, identifier or photo rights are issued.

One list lives in memory until a newer valid list, administrator decision, restart or seven days, whichever comes first. Backups never contain the queue. Only a signed-in administrator gets the list on the Family page. Approval sends the displayed list ID, family revision and edited entries to `/api/admin/import/suggestions`. An empty list dismisses it. A stale decision requires reloading. Existing HTTPS creation is unchanged.
