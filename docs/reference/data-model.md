---
title: Data model of the album service
summary: The SQLite tables, JSON shapes, folders, upload statuses and settings keys that the album service creates and uses.
type: reference
audience: [developer, agent]
sources: [album/hosting/shared_edits.py, album/hosting/uploads.py, album/hosting/README.md, album/IMPORT.md, album/home_album.py, album/test_admin.py, album/test_uploads.py]
verified: f4e97d8
---

# Data model of the album service

The album service keeps all its own data in one SQLite file and one folder of uploaded photos. This page lists every table the service creates, the JSON shapes of an event and a photo, the folders on disk, the statuses of an uploaded file and the `settings` keys.

For the routes that read and write this data see [the HTTP API](http-api.md). For how the pieces work together see [the album service](../parts/album-service.md).

## Overview

| Store | Where | Who writes it |
|---|---|---|
| Album database | `<album folder>/album.sqlite3` (`home_album.py`) or `edits.sqlite3` (a managed server) | the service (`Store` in `shared_edits.py`, `UploadStore` in `uploads.py`), and the commands of `shared_edits.py` |
| Uploaded photos | `<folder of the database>/uploads/` | `UploadStore` |
| Face index (sidecar) | `<database path>.people.sqlite3` | the recognition worker (see [recognition](../parts/recognition.md)). The service opens it read-only, except that "delete for good" removes the rows of that photo. |
| The first archive | the site folder: `assets/*.json` (events) and `media/` (photos), or the table `archive_events` once folded in | a build outside the service. The service never writes these files. |

The database holds `PRAGMA user_version` = `17` (`SCHEMA_VERSION`). Step 1 creates the tables of `shared_edits.py`. Step 2 adds columns. Step 3 separates reasons for hiding photos. Existing hides are manual unless an import receipt, the latest event series choice or a completed series decision identifies the reason. Step 4 adds the processing queue. Step 5 adds administrator rounds and versioned training rules. Step 6 adds the reversible action journal. Step 7 records a pending cache rebuild and requires processing checks in new backups. Step 8 records the frozen candidate and verification sets for each filter rule. Step 9 stores a pointer to the current and previous private face plans and the revision of their inputs. Step 10 keeps recurring-face deferrals, follow-up targets and retry receipts. Step 11 records the per-person check and separate system labels. Step 12 records forget refusals across index rebuilds. Step 13 keeps a recoverable record of forget requests. Step 14 records versioned cover evidence. Step 15 separates automatic covers from manual choices. Step 16 records an independent administrator switch for each verified filter in `training_audit.enabled`. It starts off on upgrade and resets on restore. Step 17 records how often an album revision interrupted each face job and when it may resume. Existing jobs start with both values at zero. A database with a higher number is refused at start and nothing is written. The tables of `uploads.py` are created with `CREATE TABLE IF NOT EXISTS` each time `UploadStore` starts.

Dates are text. `YYYY-MM-DD` is a day, `YYYY-MM-DDTHH:MM:SS` a capture time (local time, no offset), and times written by the service (`at`, `created`, `*_at`) are ISO 8601 in UTC.

## Tables

The `person_forgotten` table uses face number, photo and position together. Restoring an old index that reused a number preserves both refusals.

"Rebuild" says whether the table can be deleted and made again without losing a decision of a person. "Never" means it holds what people decided, or the only copy of data.

### Event edits and the first archive

| Table | Purpose | Key columns | Written by | Rebuild |
|---|---|---|---|---|
| `edits` | What was saved for an event: title, place, notes, hidden photos, removal. | `id` (event id, primary key), `payload` (JSON), `revision` (integer, grows by 1 on each save), `updated_at` | `Store.save`, series and stack decisions, `stack_decide` | Never |
| `archive_events` | The events of the first archive after `archive-fold`. | `id` (primary key), `position` (their order), `payload` (JSON event) | `archive_fold` | Yes while the album files still exist: `archive-fold --undo` |
| `upload_events` | Events made or extended by uploads. One row per event. | `id`, `payload` (JSON event with its uploaded photos) | publish, move, merge, absorb, held adds, delete for good | Never |

### Uploads

| Table | Purpose | Key columns | Written by | Rebuild |
|---|---|---|---|---|
| `upload_batches` | A group of files published together. | `id` (32 hex digits), `created`, `payload` (JSON: `title`, `place`, `notes`, `target`, `kind`; for an import app also `import` {`source`, `library`, `newEvents`}; after publishing also `publication`, `publications`), `published` (0 or 1) | `create`, `create_import`, `_publish`, `import_finish` | Never |
| `upload_files` | One row per received file, with its checks. | `id` (32 hex digits), `batch`, `client` (the sender's id; unique within the batch), `name`, `sha` (SHA-256 of the bytes), `status` (see below), `payload` (JSON: what the checks found) | `receive`, the worker (`process_one`), publish, held steps, delete for good | Never |
| `photo_dates`, `date_undo` | Date and event corrections above the original files | source, photo, destination, precise or partial day, one guarded Undo | Administrator date actions, year and backup reads | Older readers omit corrections. Undo before a downgrade. |
| `home_undo` | Private restore point for the latest grouping change | token, previous grouping values and changed event rows, fingerprints of replacements | Administrator home settings | One step. A later edit to an affected event prevents Undo. |
| `import_runs` | One app transfer, possibly many batches | SHA-256 digest of a random run key, source, library, start and closed flag | Import queue and status | Counts remain available after restart |
| `import_dispatch` | One durable instruction per batch | Batch key, run digest, immutable request digest, amount, manifest, attempts, retry time, completion time and result counts | App handoff and worker | Erase manifest after successful finish |
| `import_hidden` | Private ownership of an import hide | batch, photo, Undo token | Administrator import actions, review decisions and manual returns | One outstanding hide per batch. Visibility uses ordinary edits. |
| `import_operations` | Private receipts for approved name and link changes | Generation and operation key, administrator, request digest, receipt, source, library, added names and links, Undo flag | `Checks.change` and `commit_page` in `hosting/import_update.py` | An exclusion takes precedence over that approved name on the same photo. Any administrator can undo the additions. The original actor stays on record. Older services ignore the extra table. |
| `upload_folders` | Uploaded events without a day, private to the new reader on downgrade | `id`, event JSON with year-only or unknown dates | Upload and administrator actions via `upload_timeline` (union with `upload_events`) | The previous reader omits these folders. Reopen with this version to see them. |
| `upload_hints` | What an import app said about a file. | `file` (primary key), `asset` (id in the sender's library), `rev` (edit time, UTC text), `taken`, `lat`, `lon`. Index `upload_hints_asset` on `asset`. | `receive`, `process_one` (clears `taken`, `lat`, `lon` after use), `adopt` | No: `/api/import/known` answers from it |
| `photo_fingerprints` | A small fingerprint of each photo of the first archive, for look-alike checks. | `id` (photo id), `source` (the image that was read), `payload` (JSON: `hash`, `rgb`, `ratio`, `pixels`, `id`, `src`, `eventId`, `date`) | `rebuild_index` (background thread) | Yes. The service reads the archive images again at the next start. Until it is done, uploads are not checked. |
| `removed_photos` | A permanent record of every photo deleted for good, so it cannot come back. | `id` (photo id), `sha` (file hash, or null), `fingerprint` (JSON: `hash`, `rgb`, `ratio`, `pixels`; no image data), `at` | `remove_photo` | Never |
| `privacy_gate` | Remembers that the local privacy check was switched on. | `enabled` (always 1) | `UploadStore.__init__` (inserts the row when the folder `privacy/` exists) | Never. Deleting it does not switch the check off while `privacy/` exists, and removing `privacy/` while the row exists holds every upload for review. |

### Photos: stacks, series, quality, focus, favourites

| Table | Purpose | Key columns | Written by | Rebuild |
|---|---|---|---|---|
| `photo_stacks` | A stack: one shown photo with its other photos behind it. | `id` (24 hex digits), `event`, `cover` (shown photo), `alternate` (the second photo), `batch` (which run made it: `auto-<time>`, `scene-<hex>`, `held-<time>`, `rendition-<hex>`, or a name given to the `stacks` command), `members` (JSON list, shown photo first), `score` (chance that more than one frame is wanted; automatic stacks only), `at`, `picked` (the frame the automatic choice showed first) | `stack_run`, `scene_run`, `held_add_behind`, `stack_cover`, `stack_relink`, `import_stacks`, `stacks_follow` | Never. Automatic stacks of one run can be opened again with `stacks/undo`. |
| `series` | The older queue of series found by `series/scan`, with the decision. | `id` (24 hex digits), `event`, `photos` (JSON), `state` (`open`, `done`, `skipped`, `gone`), `created_at`, `decided_at`, `admin`, `proposed` (JSON), `kept` (JSON) | `series_scan`, `series_decide`, `series_list` | Open rows: yes, by a new scan. Decided rows: never. |
| `event_series_choices` | Every decision about a group of look-alike photos, from the event page, the all-years review and stack decisions. | `id` (grows), `event`, `photos` (JSON), `kept` (JSON), `action` (`series-keep`, `series-hide`, `series-different`), `admin`, `revision`, `at`, `source` (`event`, `album`, `stack`) | `event_series_change`, `stack_decide` | Never. The learned "keep more than one frame" model is fitted from it. |
| `pet_visual` | Local pet evidence from screened imports. | `file` (upload id), `candidate` (1 suggested, 0 reference only, −1 dismissed), `vector` (512 quantised CLIP values) | Pets review only. Deleted with removed or discarded uploads. | Losing the cache loses visual suggestions and dismissals. Confirmed labels are stored separately. |
| `photo_quality` | A cached sharpness number per photo. | `photo` (primary key), `sharp` | `Admin.sharp`, `scene_run` | Yes. It is measured again from the preview. |
| `scene_review` | The result of the last all-years compaction pass: groups left for a person to decide. One row at most. | `batch` (primary key), `pending` (JSON), `report` (JSON), `choice` (the highest `event_series_choices.id` at the time) | `scene_run`, album or training undo | Yes: run the pass again. Its decided groups are in `event_series_choices`. |
| `scene_restore` | A receipt for the latest pass that changed stacks. Later journal entries allow independent undo per group. | `batch` (primary key), `at`, `prior` (JSON rows of `photo_stacks`), `installed` (JSON) | `scene_run`, album or training undo | No: deleting it removes the undo |
| `photo_focus` | Where a crop of a photo should stay (the middle of its faces). | `photo` (primary key), `x`, `y` (fractions of the picture from the left and top edge) | `focus_add` (command `focus-add`) | Yes, from the face detector's output, by running `focus-add` again |
| `favourites` | The hearts on photos. One list for the whole family. | `photo` (primary key), `at` | `Admin.favourite` | Never |
| `event_cover_vote` | A cover chosen on the admin page. | `id`, `event` (unique), `photo`, `delta` (JSON: four numbers that tune later suggestions), `actor` | `cover_review` | Never |

### People (face decisions made in this database)

The face index and its vectors live in the sidecar file, not here. These tables hold only the decisions and positions. Birthdays are never sent to album pages or import apps.

| Table | Purpose | Key columns | Written by | Rebuild |
|---|---|---|---|---|
| `person_birthday` | A member's birth year or date, to keep their name off photos taken before it. | `member` (primary key), `born` (`YYYY` or `YYYY-MM-DD`) | `Admin._save_members` | Never |
| `person_choice` | An administrator's answer for one face. | `face` (primary key; the id in the sidecar), `photo`, `action` (`confirm`, `dismiss`, `later`, `next`), `member`, `batch` (the `admin_log` row of the step), `actor`, `at`, `prior` (the action before). A unique index `person_once` allows one `confirm` per (`photo`, `member`). | `PeopleReview.change` | Never |
| `person_exclusion` | "This is not that person": one rejected name for one face. | `face`, `photo`, `member`, `batch`. Primary key (`face`, `member`). | `PeopleReview.change` | Never |
| `person_face` | A saved position of a face, independent of the detector. | `id` (`f` and 16 hex digits), `photo`, `x`, `y`, `size`, `width`, `height` (of the upright picture), `revision` (`<size>-<mtime>` of the file), `convention` (`upright-center-long-v1`), `at` | `save_position` | Only by `people-faces --apply`, while the sidecar still holds the detections |
| `person_face_link` | Links a face id of the sidecar to a `person_face` row, or says why it has none. | `face` (primary key), `photo`, `saved`, `reason`. Exactly one of `saved` and `reason` is set. Indexes `person_face_photo`, `person_face_saved`. | `save_position` | As `person_face` |
| `people_generation` | Current and previous private review files and the input revision accepted by the reader | `id`, `revision`, `ready`, `active`, `previous` | Private recognition worker | Rebuild derived files from current decisions |
| `person_check_run` | The current "random check" draw. One row (`id` = 1). | `generation` (of the sidecar), `token`, `round` | the recognition planner (`recognition/prepare_checks.py`), `PeopleReview.change` (next round) | The planner can make a new draw |
| `person_check` | The faces of that draw and the answers. | `position` (primary key), `face` (unique), `photo`, `member`, `verify`, `stamp`, `batch`, `result` (`right`, `wrong`, `unsure`) | the planner (rows), `PeopleReview.change` (`batch`, `result`) | As `person_check_run` |
| `person_round_step` | One row per step of the guided "Confirm people" rounds. | `batch` (primary key), `round`, `action`, `target` | `PeopleReview.change` | Never |
| `person_focus_step` | The same for rounds about one person. | `batch` (primary key), `round`, `action`, `target` | `PeopleReview.change` | Never |

### Administration

| Table | Purpose | Key columns | Written by | Rebuild |
|---|---|---|---|---|
| `admins` | Named administrators. Only password hashes. | `key` (primary key; the name lower-cased), `name`, `hash` (`pbkdf2_sha256$<rounds>$<salt hex>$<digest hex>`), `created_at`, `updated_at` | the admin page, `add-admin`, `remove-admin` | Never |
| `admin_log` | What administrators and imports did: ids, actions and times, never contents. | `id`, `at`, `action`, `photo`, `event`, `kind`, `admin` (name; empty for the shared setup password and for imports) | everything that changes data | Never |
| `admin_purged` | Photos deleted for good. | `photo` (primary key), `event`, `kind` (`album` or `upload`), `at` | `Admin.delete` | Never |
| `training_module`, `training_rule` | Current revision and versioned rules | `module`, `revision`, `version` | Training | Never |
| `training_round`, `training_question` | One open round per module. Questions hold identifiers and numeric evidence only. | `id`, `round`, `position`, `subject` | Training | Never |
| `training_answer` | Decisions | `question`, `admin`, `retry` | Training | Never |
| `training_receipt` | Idempotent administrator responses | `admin`, `retry`, `created` | Training | After 30 days on a subsequent write |
| `training_applying` | Transaction-local marker for automatic writes. Empty at rest | `module` | Training | Cleared in the same transaction |
| `training_action` | A series `partition` holds one connected set of stack changes. A private `checkpoint` saves prior review and receipt rows. Per-object versions for decisions, inverses and the latest edit marker per object for holds, stacks, series, face choices, exclusions and cover votes | `run`, `object_type`, `object_id`, `actor`, `version_after`, `undo_of` | Training and manual actions | Never |
| `training_run` | Reports of background and manual passes. Undo appends undone, restored, skipped and laterUndo while keeping the original counts | `id`, `module`, `version`, `state`, `report` | Training | Never |
| `processing_rebuild` | A real restore requests fresh caches once. | `id`, `epoch` | Restore | Removed when queued. |
| `processing_epoch` | Identifies this restore. The next start after restore changes the value. | `id`, `value` | Backup initialization | Yes, on restore. |
| `processing_job` | Post-publication tasks. | Retry key, version, digest, predecessor, lease, attempts, next position, `revision_retries` and `resume_after` (Unix seconds). | Processing worker | Resume at the last committed portion. |
| `processing_input` | Photo revisions for rejecting stale work after an edit or withdrawal. | Photo ID and revision. | Local change triggers and processing queue | No image data. |
| `processing_item` | Ordered photo IDs for each job. | Job, position and photo ID. | Publication and processing | No photo data or scores. |
| `photo_hold` | Independent reasons a photo stays hidden. | `photo`, `reason` (manual, documents, nudity, series or import), `source`, `at`, `released`. One active row per photo and reason. | `Store.hold` and `Store.release` | No. Restore from backup. |
| `review_items` | Proposals from the privacy and document checks, for an administrator to decide. They hide nothing. | `id`, `kind` (`document` or `sensitive`), `photo`, `score` (0 to 1), `source` (name of the check), `state` (`open`, `hidden`, `kept`, `gone`), `created_at`, `decided_at`, `admin`. Unique (`kind`, `photo`). | `Store.review_add` (command `review-add`), `review`, `review_decide` | Open rows: yes, by running `review-add` again. Decided rows: never (they stop a photo being proposed twice). |
| `settings` | Key and value pairs (see "Settings keys"). | `key` (primary key), `value` (JSON), `updated_at` | `Store.set_setting`, `Backup.write`, `archive_fold`, `save_homes` | Partly. See each key. |

The `admin_log.action` values written by the service are: `login`, `login-failed`, `logout`, `admin-added`, `admin-removed`, `password-changed`, `settings`, `settings-reset`, `backup-folder`, `backup-run`, `members`, `focus-add`, `archive-fold`, `archive-unfold`, `restore`, `restore-removed-event`, `delete`, `review-hide`, `review-keep`, `held-add`, `held-many`, `held-dismiss`, `held-stack`, `held-undo`, `import-finish`, `stack-auto`, `stack-cover`, `stack-relink`, `stack-undo`, `scene-auto`, `scene-undo`, `series-scan`, `series-skip`, `series-hide`, `series-keep`, `series-return`, `series-different`, `series-undo`, `event-cover`, `event-cover-undo`, and `person-<action>` for each People step.

### Tables of the recognition worker

The sidecar file `<database path>.people.sqlite3` holds tables made by the code in `album/recognition` (`meta`, `image`, `face`, `edge`, `hint`, and more). They are described with [the recognition part](../parts/recognition.md). The album service only reads them, attached under the name `people`. It deletes the `image` row of a photo that is deleted for good.

## Upload file statuses

`upload_files.status` says where a received file is in its life.

| Status | Meaning |
|---|---|
| `queued` | Received, waiting for the background worker. |
| `processing` | The worker has claimed it and is checking it. After a restart, rows in this status go back to `queued`. |
| `ready` | Passed every check. It is placed into an event when the batch is published or finished. |
| `similar` | Held for a person: it looks like a photo that is already in the album or in another upload. With the privacy check on, also a photo held as private or without a capture date. |
| `document` | Held for a person: it looks like a document or a screenshot. |
| `duplicate` | The same bytes as an earlier file, or the same decoded pixels as a photo already in the album or uploads. Nothing is kept. |
| `removed` | The same picture, or a near copy, as one deleted for good. It can never be published. Nothing is kept. |
| `error` | Could not be read, or was left without a capture date when an import finished. `payload.reason` says why. |
| `published` | In an event of the album. |
| `dismissed` | Set aside by an administrator, or by an import that finished. The file stays on disk. It can be put back with the undo of that step. |
| `deleted` | Deleted for good by an administrator. The images and the original are erased. |

`GET /api/uploads/batches/<batch>` can also show two statuses that are not stored: `private` (held by the privacy check) and `undated` (a cleared look-alike without a date). The page [IMPORT.md](../../album/IMPORT.md) lists the statuses an import app sees. It does not list `deleted`.

```mermaid
stateDiagram-v2
    [*] --> queued: file received
    queued --> processing: worker claims it
    processing --> queued: service restarts
    processing --> ready: all checks passed
    processing --> similar: look-alike or private hold
    processing --> document: document or screenshot
    processing --> duplicate: same bytes or pixels
    processing --> removed: copy of a deleted photo
    processing --> error: unreadable
    ready --> similar: finish, privacy hold
    ready --> error: finish, no date
    ready --> published: publish or finish
    similar --> published: publish or admin adds it
    document --> published: publish or admin adds it
    similar --> dismissed: set aside
    document --> dismissed: set aside
    similar --> removed: frame of a deleted photo
    document --> removed: frame of a deleted photo
    dismissed --> similar: undo
    dismissed --> document: undo
    removed --> similar: undo
    published --> similar: undo of a held add
    published --> deleted: delete for good
    duplicate --> [*]
    removed --> [*]
    error --> [*]
    deleted --> [*]
```

A file whose bytes were received before in a batch that was never finished is taken over by the new batch (`adopt`). Its status then follows the arrows above.

## Event and photo shapes

The first archive is built outside the service. The service reads it and adds to it. These are the fields the service reads or writes. An archive may carry others, which the service passes on unchanged.

### Catalog

`GET /api/library` answers the archive manifest with its `years` list replaced:

```json
{"schema": 2, "title": "Our Days",
 "eventRedirects": {"old-trip": {"id": "trip", "year": "2020"}},
 "years": [{"year": "2026", "url": "/api/library/year/2026", "photos": 12, "events": 3,
            "facets": {"Portugal": {"anna,ben": 4}}, "places": {"Portugal": 4}}],
 "totalPhotos": 12, "totalEvents": 3, "uploads": true}
```

In files mode the archive manifest is a JSON file under `/assets/` that `index.html` names in `data-album-url`. Each year entry has a `url` of a JSON file `{"events": [...]}`. `facets` counts photos by place and by the family members shown (their ids, joined by commas).

### Event

```json
{"id": "uploaded-event-week-porto-2026-07-06",
 "title": "Porto · 6–12 July 2026", "place": "Porto", "notes": "",
 "kind": "day", "start": "2026-07-06", "end": "2026-07-12",
 "cover": "upload-3f9a...", "hiddenPhotos": [], "deleted": false,
 "titleSource": "auto", "titleUk": "...",
 "photos": [ ... ]}
```

| Field | Meaning |
|---|---|
| `id` | Event id. Uploaded events start with `uploaded-event-`. A week group is `uploaded-event-week-<home id>-<first day>`, a trip `uploaded-event-trip-<first day>-<batch prefix>`. |
| `title`, `place`, `notes` | Text. A saved edit replaces them at read time. |
| `kind` | `day` or `trip`. A trip holds only photos taken on the trip. |
| `start`, `end` | First and last capture day of its photos, `YYYY-MM-DD`. |
| `cover` | Photo id shown on the event card. A cover chosen on the admin page wins. |
| `hiddenPhotos` | Ids of photos hidden in this event. They are removed from public answers. |
| `deleted` | `true` when the event is removed. An administrator can restore it. |
| `titleSource` | `person` when a person wrote the title, `auto` when the service did. A title without this field counts as automatic only if it equals the standard "place · dates" text. |
| `titleUk` | The Ukrainian automatic title. Only with `titleSource` `auto`. |
| `absorbed` | On a week or trip group: the events folded into it, `{"id", "title", "base", "photos"}`. |
| `stacks` | Only in `/api/library/year/<year>`: `[{"id", "cover", "alternate", "photos"}]`. |

At read time `UploadStore.events` merges the archive events, the `upload_events` rows (photos of an archive event that were uploaded later are added to it) and the `edits` rows (title, `deleted`, `hiddenPhotos`). Events are sorted by `start` and `end`, newest first.

### Photo

```json
{"id": "upload-3f9a8c0d1e2b4a5f8c7d6e5f4a3b2c1d", "date": "2026-07-04T18:30:00",
 "src": "/api/upload-media/3f9a.../full", "preview": "/api/upload-media/3f9a.../preview",
 "thumb": "/api/upload-media/3f9a.../thumb", "width": 2000, "height": 1333,
 "people": ["Anna", "Leo"], "selections": [], "country": "Portugal", "place": "Porto",
 "lat": 41.15, "lon": -8.61}
```

| Field | Meaning |
|---|---|
| `id` | `upload-<32 hex digits>` for an upload; the archive's own id otherwise. |
| `date` | Capture time, `YYYY-MM-DDTHH:MM:SS`. An archive photo may have a shorter date. |
| `src`, `preview`, `thumb` | URLs of the full (2000 px), preview (800 px) and thumbnail (400 px) images. For an upload they are `/api/upload-media/<id>/<size>`. |
| `width`, `height` | Pixels of the full image. |
| `people` | Display names (in the main language) of the family members in the photo. |
| `selections` | More names from the photo library. Together with `people` they are matched to members through each member's aliases. |
| `country`, `place` | The country (from the coordinates, or the last part of `place`) and the place. Without a place the text is "No location" or "Location not yet set". |
| `lat`, `lon` | Coordinates. Left out when unknown. |
| `pet` | `true` for a photo kept for a pet that shows no person. |
| `onTrip` | `true` when an administrator or the uploader confirmed a photo the trip rule doubted. |
| `seriesHint` | `true` when look-alikes were found at upload, so the series review looks at the event again. |
| `dateFrom`, `placeFrom` | `sender` when an import app supplied the time or place. Archive photos may use `event`, `estimated`, `unknown`. |
| `focus` | Only in public year answers: `[x, y]`, from `photo_focus`. |
| `favorite`, `favourite`, `caption`, `notes` | Not written by the service. If present, the automatic stacking keeps such a photo as the shown one. |

### Upload file payload (`upload_files.payload`)

After checking, the JSON holds: `date`, `dateFrom`, `lat`, `lon`, `placeFrom`, `people`, `selections`, `width`, `height`, `fingerprint` (`hash`, `rgb`, `ratio`, `pixels`), `src`, `preview`, `thumb`, `document` (`suspected`, `reason`, `screenshot`), `similar` (up to three look-alikes: `id`, `src`, `eventId`, `date`, `batch`), `privacy` (`clear`, `hold`, `unavailable`; only with the privacy check), `seriesHint`, `renditions` (ids of verified re-saves), `original` (the file type kept: `jpg`, `png`, `heic` or `webp`), and for a refused file `reason`, `duplicateOf`, `duplicateBatch`, `removedAs`. Later steps add `members`, `pet`, and `held` (`as` the earlier status, `batch`, `behind`, `manual`).

## Folders on disk

### Next to the database (`<folder of the database>/`)

| Path | Content |
|---|---|
| `uploads/raw/<id>` | Received bytes awaiting checks. After a storage failure, the latest verified copy waits here for retry. A read failure preserves the staged file until it can be checked. A successful resend clears it. |
| `uploads/images/<id>-full.jpg`, `-preview.jpg`, `-thumb.jpg` | The three sizes the album shows. Fresh JPEGs without EXIF, profile or comment. Served through `/api/upload-media/`. |
| `uploads/originals/<id>.<jpg\|png\|heic\|webp>` | The file as it was received, kept for photos that reached `ready`, `document` or `similar`. May hold location data. Never served as it is. Only a download for printing reads it, and strips it first. Photos uploaded before originals were kept have none. |
| `recognition-history/` | Private requests to forget faces, stored separately from backups. This folder does not enable screening. |
| `privacy/` | The optional local privacy worker: `privacy_worker.py`, `venv/`, `clip/`. Its existence switches the privacy check on. |
| `<database>.screening.sqlite3` | Rebuildable `photo_score` cache. Photo id, module, model version, file stamp and numeric features only. Missing OCR evidence stays absent. The backup omits this cache. |
| `<database>.people.sqlite3` | The face index sidecar (recognition worker). |
| `<database>.readings-v2.sqlite3` | Private, disposable detections and face prints per photo revision and model. Keep outside the web root and backups. |
| `<database>.readings-v2.links.sqlite3` | Private, disposable rankings for the current photos and examples. No face prints. Exclude from backups. |
| `edits-before-archive-fold.sqlite3` | A copy of the database made by `archive-fold --apply`. |
| `.backup-*` | A temporary folder used while a backup copies the database. |

The service has no `quarantine` folder. A file that is held, set aside or refused stays in `uploads/` or is erased as the statuses above say.

### The site folder (`web/` with `home_album.py`, `/srv/family-photos/current/` on a managed server)

| Path | Content |
|---|---|
| `index.html` and the other pages | Built pages. `index.html` names the archive in `data-album-url`. |
| `assets/` | Page scripts and styles, and the first archive's JSON files. |
| `media/` | The photos of the first archive. |
| `family-settings.json` | The family settings without homes. |
| `world.json` | Country outlines, read by the service to name countries. |

The service reads this folder and never writes to it. "Delete for good" of an archive photo leaves its files here.

### The backup folder

The service writes only inside `<folder>/album-backup/`. It requests owner-only access for new folders (`0700`) and files (`0600`) on systems that support these modes. Existing copies and the chosen parent keep their permissions. Check access on older backups and shared drives separately.

| Path | Content |
|---|---|
| `ALBUM-BACKUP.json` | The album identity, file counts, database copy, pending transfers and counts for the restore check. Written last. |
| `database/edits-<time>.sqlite3` | The newest 7 database copies, each checked. |
| `uploads/images/`, `uploads/originals/` | Copies of the upload folders. |
| `site/media/`, `site/assets/` | Copies of the first archive (assets: JSON files only). |
| `private/family.json` | The private family settings, when configured. |
| `README.txt` | Restore steps. |

With full media checks enabled, `mediaSHA256` in the marker is a base64 encoding of sorted, concatenated 32-byte SHA-256 digests. Each covers the backup-relative UTF-8 path with forward slashes, one zero byte and the binary file digest. This preserves duplicate content under different paths without writing file names into the list.

## Settings keys

The `settings` table. Values are JSON text.

| Key | Value | Written by | Rebuild |
|---|---|---|---|
| `site.title`, `site.caption`, `site.uploadNote` | `{"<language>": "<text>"}` | admin page "Album settings" | Yes: `settings/reset` removes them, the family settings file applies again |
| `site.festive` | `true` or `false` | admin page | Yes, as above |
| `site.design` | `light`, `dark` or `christmas` | admin page | Yes, together with the older switch |
| `members` | list of `{"id", "name": {language: text}, "aliases": [...], "kind"?}` | admin page "Family" | Never: it replaces the family settings file's list |
| `grouping.homes` | list of `{"id", "name", "place", "lat", "lon", "from", "until"}`. Private: no route returns it. | `shared_edits.py homes-set`, `home_album.py` at start | Yes, by running `homes-set` again |
| `grouping.awayKm` | number of kilometres, 1 to 1000 (default 60): how far from home a photo counts as away | `homes-set` | Yes |
| `grouping.bridgeKm` | number, 0 to 20000 (default 300): trip days with one empty day between them join when closer than this | `homes-set` | Yes |
| `grouping.weeklyHomeGroups` | `true` or `false` (default `true`): photos taken at home go into one event per week | `homes-set` | Yes |
| `archive.folded` | `{"at", "from", "events", "photos"}`: present when the first archive lives in `archive_events` | `archive-fold` | Yes: `archive-fold --undo` |
| `archive.manifest` | the archive manifest with `years` emptied | `archive-fold` | Yes, as above |
| `albumId` | Random identity saved with the first backup destination and retained on restore | `Backup` | No |
| `backup.folder` | absolute path of the backup folder | admin page "Backup" | Yes, by saving the folder again |
| `backup.home` | `true` when the backup shared the database volume at setup. Prevents fallback to that volume after a disconnect | admin page | Yes |
| `backup.shared` | Last comparison with the database, uploads and site volumes. Absent on older installations until the next run or save | `Backup` | Yes |
| `backup.last` | the record of the last run: `at`, `ok`, `files`, `bytes`, `copied`, `removed`, `heldRemovals`, `databases`, `error`, `seconds`, `lastSuccess` and the private `drillProof` digest on success | `Backup` | Yes |

A key that the service does not list in `SETTING_KEYS` cannot be set from the admin page (`site.title`, `site.caption`, `site.uploadNote`, `site.festive`, `site.design`, `members` only). The other keys are written by commands or by the service itself.

Settings that live outside the database: the shared setup password hashes (a text file, one per line, at `/etc/family-album/admin-password` or the path in `FAMILY_ALBUM_ADMIN_PASSWORD_FILE`), and the family settings file (`family-settings.json` in the site folder, or `config/family.json` in a checkout). See [settings](settings.md).

## Code and tests

- Table definitions: `Store._schema_1`, `Store._schema_2`, `face_tables` in `album/hosting/shared_edits.py`; `UploadStore.__init__` and `save_homes` in `album/hosting/uploads.py`.
- Tests: `album/test_shared_edits.py` (`VersionTests`: both schema steps, refusal of a newer database), `album/test_admin.py` (`ArchiveFoldTests`, `BackupTests`, `HeldInboxTests`, `StackFollowsPhotoTests`), `album/test_uploads.py` (`UploadTests`, `TripRuleTests`), `album/test_import.py`.
