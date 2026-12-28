---
title: Data model of the album service
summary: The SQLite tables, JSON shapes, folders, upload statuses and settings keys that the album service creates and uses.
type: reference
audience: [developer, agent]
sources: [album/hosting/schema.py, album/hosting/library_names.py, album/hosting/own_adds.py, album/hosting/unreadable_files.py, album/hosting/tell_us.py, album/hosting/shared_edits.py, album/hosting/store.py, album/hosting/uploads.py, album/hosting/trip_questions.py, album/hosting/cover_evidence.py, album/hosting/cover_rounds.py, album/hosting/document_scores.py, album/hosting/face_audit.py, album/hosting/filter_audit.py, album/hosting/forget.py, album/hosting/forget_history.py, album/hosting/import_queue.py, album/hosting/import_update.py, album/hosting/other_faces.py, album/hosting/people_generation.py, album/hosting/people_live.py, album/hosting/people_worker.py, album/hosting/photo_turns.py, album/hosting/processing.py, album/hosting/training.py, album/hosting/training_journal.py, album/hosting/README.md, album/IMPORT.md, album/home_album.py, album/test_admin.py, album/test_admin_review.py, album/test_admin_inbox.py, album/test_admin_db.py, album/test_uploads.py]
verified: bdb664e
---

# Data model of the album service

The album service keeps all its own data in one SQLite file and one folder of uploaded photos. This page lists every table the service creates, the JSON shapes of an event and a photo, the folders on disk, the statuses of an uploaded file and the `settings` keys.

For the routes that read and write this data see [the HTTP API](http-api.md). For how the pieces work together see [the album service](../parts/album-service.md).

## Overview

| Store | Where | Who writes it |
|---|---|---|
| Album database | `<album folder>/album.sqlite3` (`home_album.py`) or `edits.sqlite3` (a managed server) | the service (`Store` in `store.py`, `UploadStore` in `uploads.py`, and the `album/hosting/*.py` modules), and the commands of `shared_edits.py` |
| Uploaded photos | `<folder of the database>/uploads/` | `UploadStore` |
| Screening cache (sidecar) | `<database path>.screening.sqlite3` | `Cache` in `hosting/document_scores.py` (`photo_score`); omitted from backups and rebuilt automatically |
| Face index and live generations (sidecars) | `<database path>.people.sqlite3` (standalone), `<database path>.people-v2-<32-hex>.sqlite3` (live generations), `<database path>.readings-v2.sqlite3`, `<database path>.readings-v2.links.sqlite3` | `hosting/people_live.py`, `people_worker.py`, `people_generation.py`, or standalone `album/recognition` (see [recognition](../parts/recognition.md)); permanent deletion and Forget scrub active and rollback sidecars |
| Sign-ins (sidecar) | `<database path>.sign-ins.sqlite3` | `hosting/sign_ins.py`; omitted from backups, thrown away when damaged |
| Certificate of the apps' port | `<database path>.apps-port.pem` | `hosting/own_certificate.py`; omitted from backups, made again when damaged |
| Private Forget ledger (sidecar) | `<folder of the database>/recognition-history/forget-<sha256>.sqlite3` | `hosting/forget_history.py` (attached as `ledger`); preserved outside backups to reconcile Forget requests after a restore |
| Highlight videos | `<folder of the database>/uploads/highlights/<id>-<revision>-<quality>.mp4` | `hosting/highlight_video.py`; written to a temporary name and renamed when complete; work files in `.work-<id>` are removed after each render and at start. Outside the backup: a video can be made again. Deleted with its highlight; at start the album also removes videos made before the highlight's last change. |
| The first archive | the site folder: `assets/*.json` (events) and `media/` (photos), or the table `archive_events` once folded in | a build outside the service. The service never writes these files. |

The database holds `PRAGMA user_version` = `18` (`SCHEMA_VERSION`). Step 1 creates the tables of `store.py`. Step 2 adds columns. Step 3 separates reasons for hiding photos. Existing hides are manual unless an import receipt, the latest event series choice or a completed series decision identifies the reason. Step 4 adds the processing queue. Step 5 adds administrator rounds and versioned training rules. Step 6 adds the reversible action journal. Step 7 records a pending cache rebuild and requires processing checks in new backups. Step 8 records the frozen candidate and verification sets for each filter rule. Step 9 stores a pointer to the current and previous private face plans and the revision of their inputs. Step 10 keeps recurring-face deferrals, follow-up targets and retry receipts. Step 11 records the per-person check and separate system labels. Step 12 records forget refusals across index rebuilds. Step 13 keeps a recoverable record of forget requests. Step 14 records versioned cover evidence. Step 15 separates automatic covers from manual choices. Step 16 records an independent administrator switch for each verified filter in `training_audit.enabled`. It starts off on upgrade and resets on restore. Step 17 records how often an album revision interrupted each face job and when it may resume. Existing jobs start with both values at zero. Step 18 adds the table for videos, `video_files`. A database with a higher number is refused at start and nothing is written. The tables of `uploads.py` are created with `CREATE TABLE IF NOT EXISTS` each time `UploadStore` starts.

Dates are text. `YYYY-MM-DD` is a day, `YYYY-MM-DDTHH:MM:SS` a capture time (local time, no offset), and times written by the service (`at`, `created`, `*_at`) are ISO 8601 in UTC.

## Tables

The `person_forgotten` table uses face number, photo and position together. Restoring an old index that reused a number preserves both refusals.

"Rebuild" says whether the table can be deleted and made again without losing a decision of a person. "Never" means it holds what people decided, or the only copy of data.

### Event edits and the first archive

| Table | Purpose | Key columns | Written by | Rebuild |
|---|---|---|---|---|
| `event_merge_undo` | The latest merge into an event, to separate it again. | `event` (merged event id, primary key), `payload` (JSON: the ids involved, their `upload_events`, `upload_folders`, `edits` and `photo_stacks` rows before the merge, and a fingerprint of the merged event right after), `at` | `UploadStore.merge_events`, `separate_events` |
| `edits` | What was saved for an event: title, place, `placeAt` (point of a place picked by name), notes, hidden photos, removal. | `id` (event id, primary key), `payload` (JSON), `revision` (integer, grows by 1 on each save), `updated_at` | `Store.save`, series and stack decisions, `stack_decide` | Never |
| `archive_events` | The events of the first archive after `archive-fold`. | `id` (primary key), `position` (their order), `payload` (JSON event) | `archive_fold` | Yes while the album files still exist: `archive-fold --undo` |
| `upload_events` | Events made or extended by uploads. One row per event. | `id`, `payload` (JSON event with its uploaded photos) | publish, move, merge, absorb, held adds, delete for good | Never |

### Uploads

| Table | Purpose | Key columns | Written by | Rebuild |
|---|---|---|---|---|
| `upload_batches` | A group of files published together. | `id` (32 hex digits), `created`, `payload` (JSON: `title`, `place`, `notes`, `target`, `kind`; for an import app also `import` {`source`, `library`, `newEvents`, and for videos `keepOut` and `keepOutOthers` from the app, or `keepOutAnswer` (`nobody`, `somebody`) from an administrator}; after publishing also `publication`, `publications`), `published` (0 or 1) | `create`, `create_import`, `_publish`, `import_finish` | Never |
| `upload_files` | One row per received file, with its checks. | `id` (32 hex digits), `batch`, `client` (the sender's id; unique within the batch), `name`, `sha` (SHA-256 of the bytes), `status` (see below), `payload` (JSON: what the checks found) | `receive`, the worker (`process_one`), publish, held steps, delete for good | Never |
| `video_face` | A private representative per track. Kept through placement and cleared on discard or deletion. | `id`, `video`, `track`, `question` (shared within one video), `play` (ms), `seen` (how long the face is in the picture, ms), `vector`, `crop`, `member`, `aside` (1 for no family member), `start` (when the face appears, ms), `strong` (1 when it is clear and large enough for an automatic name) | `hosting/video_people.py` |
| `video_read_failure` | Failed video reads and earliest retry time. | `video`, `attempts`, `retry` | `hosting/video_people.py` |
| `video_read` | Already read copies, including those without a usable face. | `video`, `faces` (how many were found), `version` (what the reading knows: an older one is repeated once in the background while the video waits) | `hosting/video_people.py` |
| `video_epoch` | Prevents late results after forgetting. | `id`, `revision` | `hosting/video_people.py` |
| `video_check` | The rounds of the independent accuracy test for videos, and the opt-in. A person can have several that passed and one that runs. | `id`, `member`, `state` (`running`, `passed`, `failed`, `paused`), `total`, `planned`, `enabled` | `hosting/video_checks.py` |
| `video_example` | The confirmed faces that a round learned from. | `round`, `face` | `hosting/video_checks.py` |
| `video_draw` | The faces of a round, in random order, and those it covered later. | `round`, `face`, `video`, `position`, `answer`, `score` | `hosting/video_checks.py` |
| `video_used` | Videos excluded from a repeat sample for this person. | `member`, `video` | `hosting/video_checks.py` |
| `video_suggestion` | Who a face could be. A question for the list, never a name. | `face`, `member`, `score` | `hosting/video_matching.py` | Made again in the background |
| `video_candidate` | The videos that a new check of this person can ask about, with one face each. | `member`, `video`, `face`, `score` | `hosting/video_matching.py` | Made again in the background |
| `video_learned` | The confirmed faces that these candidates were found with. | `member`, `face` | `hosting/video_matching.py` | Made again in the background |
| `video_sure` | The faces that the album is sure about, by the rule for photos. | `face`, `member` | `hosting/video_own.py` | Made again in the background |
| `video_doubt` | Who of the people to keep out cannot be ruled out for a face. A row for face 0 says that the matching looked for this person at all. | `face`, `member` | `hosting/video_own.py` | Made again in the background |
| `video_system` | The names that the album gave to a video when it added it by itself. They count only while automatic names are on for this person. | `video`, `member`, `face`, `at` | `hosting/video_own.py` | Never. Deleted with the video, with a forgotten person, or when an administrator corrects it |
| `video_match_failure` | Consecutive failed video comparisons for the same input. Sort imports reports the third failure. | `id`, `stamp`, `attempts` | `hosting/video_matching.py` | Cleared on success or reset |
| `video_match` | Whether the video revision, photo index or matching rule changed since the last comparison. | `id`, `revision`, `done` (what the last run started from) | triggers, `hosting/video_matching.py` | Set to 0 |
| `video_files` | One row per video of an import app, from the first byte on. The Mac app sends videos: see "Videos" in [IMPORT.md](../../album/IMPORT.md). | `id` (32 hex digits), `batch`, `client` (the sender's id; unique within the batch), `name`, `sha256` and `size` (what the app says about the file), `offset` (bytes that are safely on the disk), `status` (see below), `details` (JSON: `seconds`, `taken` with its offset, `fileTime` until the copy is made, `duplicateOf`, `code` of an error; after its copy is made also `made` (1), `kind` (`mov`, `mp4`, `avi`, `mkv`, `wmv`, `mpg`, `mts` or `dv`), `width`, `height`, `playBytes`, `date`, `dateFrom` (`sender` or `container`), `dateUncertain`, or `guess` when there is no sure date, `lat`, `lon`, `placeFrom`, `hdr`, `pale`; while its pictures are checked `look` (`times`, `next`, `found`), and afterwards `frames` (how many), `privacy` (`clear`, `hold` or `unavailable`) and `found` (a list of `at`, in seconds, and `why`: `document`, `screenshot`, `private`, `unavailable` or `small`); after finish `asked` (`members`, `pet` and `recognize`, as the app said) and `awaitPeople` when nobody named who is in it; `ownStep` (`at`, `log`, and `asked` as it was before) when the album added it by itself, and `sentBack` when somebody sent it back; after a decision `held`, as for a photo (`batch` of the step, `as` the status before it, `at` its Unix time, `dated` when the administrator gave the day, `discardedBatch`)), `created`, `touched` (Unix time of the last new byte) | `hosting/videos.py` | Never. A transfer that is still receiving is deleted after 7 days without a new byte, or at once when an administrator discards its import. A video that arrived is deleted when its batch is neither finished nor queued and gets no new byte for 30 days. The files of a video that was set aside are deleted after 30 days; its row stays. |
| `photo_dates`, `date_undo` | Date and event corrections above the original files | source, photo, destination, precise or partial day, one guarded Undo | Administrator date actions, year and backup reads | Older readers omit corrections. Undo before a downgrade. |
| `trip_questions` | Unresolved trip choices, including questions on events that later became protected | photo ID, option and reason JSON, deferred, visible and current flags | Saved album changes and explicit admin decisions | Resolved or removed photo. Hidden rows stay private. |
| `trip_question_state` | Private list freshness and undo for a deferral | singleton, source digest, list version and deferred receipt | Trip inbox | Replaced on regroup or placement |
| `home_undo` | Private restore point for the latest grouping change or trip placement | token, previous grouping values and questions, changed event rows, fingerprints of replacements | Administrator home settings | One step. A later edit to an affected event prevents Undo. |
| `trip_name_undo` | Private restore point for the latest "Update trip names" | token, time, and for each renamed trip its previous `title`, `titleUk`, `place` and `placeSource` (absent ones left out) with a fingerprint of the renamed row. No photos or coordinates | Administrator rename | One step, for 30 days. Refused once a renamed trip changes. An apply that renames nothing keeps it |
| `import_runs` | One app transfer, possibly many batches | SHA-256 digest of a random run key, source, library, start and closed flag | Import queue and status | Counts remain available after restart |
| `import_dispatch` | One durable instruction per batch | Batch key, run digest, immutable request digest, amount, manifest, attempts, retry time, completion time and result counts | App handoff and worker | Erase manifest after successful finish |
| `import_dispatch_error` | Sanitized failure reason for a failed background import batch handoff | `batch` (primary key), `code` (allowlisted token), `error_type` (allowlisted exception class), `at` (Unix seconds); never stores raw error strings, paths or photo IDs | `hosting/import_queue.py` (`step`) | Cleared automatically when dispatch succeeds |
| `import_hidden` | Private ownership of an import hide | batch, photo, Undo token | Administrator import actions, review decisions and manual returns | One outstanding hide per batch. Visibility uses ordinary edits. |
| `import_operations` | Private receipts for approved name and link changes | Generation and operation key, administrator, request digest, receipt, source, library, added names and links, Undo flag | `Checks.change` and `commit_page` in `hosting/import_update.py` | An exclusion takes precedence over that approved name on the same photo. Any administrator can undo the additions. The original actor stays on record. Older services ignore the extra table. |
| `import_code` | Codes that wait for an import app | Member, secret (PBKDF2 of the code, the album and the fingerprint of the apps' port), fingerprint, generation, created, end, connection that used it | `import_codes.py`, for the administrator routes and the apps' port | One row for each person at most, made with the first code. Never the code itself. Omitted from backups. Removed after 7 days, after a restore, with a new certificate, and when the person leaves the album's list |
| `import_connection` | Computers that send for one person | Id, member, SHA-256 of the key, app, the computer's name, fingerprint, generation, created, last used | `import_connect.py` | Never the key itself. `last used` is written at most every ten minutes. Kept in backups. After a restore each one waits for an administrator, or needs a new code when the album has a new certificate. Removed when the person leaves the album's list |
| `import_days` | Up to which day a person's library is in the album | Member, source, library, the days with `members`, `minimum` and the last import, and the library that took over | `import_history.py` | Kept in backups, so after a restore the older days count. Removed with the person |
| `import_report` | What the apps said about their imports | SHA-256 of the run, member, source, library, the report, when it was applied | `import_history.py` | Waits until all files of the run are checked. The last 500 of a person are kept, so that a repeated one changes nothing |
| `upload_folders` | Uploaded events without a day, private to the new reader on downgrade | `id`, event JSON with year-only or unknown dates | Upload and administrator actions via `upload_timeline` (union with `upload_events`) | The previous reader omits these folders. Reopen with this version to see them. |
| `upload_hints` | What an import app said about a file. | `file` (primary key; a photo or a video), `asset` (id in the sender's library), `rev` (edit time, UTC text), `taken`, `lat`, `lon`. Index `upload_hints_asset` on `asset`. | `receive`, `process_one` (clears `taken`, `lat`, `lon` after use), `adopt` | No: `/api/import/known` answers from it |
| `photo_fingerprints` | A small fingerprint of each photo of the first archive, for look-alike checks. | `id` (photo id), `source` (the image that was read), `payload` (JSON: `hash`, `rgb`, `ratio`, `pixels`, `id`, `src`, `eventId`, `date`) | `rebuild_index` (background thread) | Yes. The service reads the archive images again at the next start. Until it is done, uploads are not checked. |
| `removed_photos` | A permanent record of every photo deleted for good, so it cannot come back. | `id` (photo id), `sha` (file hash, or null), `fingerprint` (JSON: `hash`, `rgb`, `ratio`, `pixels`; no image data), `at` | `remove_photo` | Never |
| `privacy_gate` | Remembers that the local privacy check was switched on. | `enabled` (always 1) | `UploadStore.__init__` (inserts the row when the folder `privacy/` exists) | Never. Deleting it does not switch the check off while `privacy/` exists, and removing `privacy/` while the row exists holds every upload for review. |

### Photos: stacks, series, quality, focus, favourites

| Table | Purpose | Key columns | Written by | Rebuild |
|---|---|---|---|---|
| `photo_stacks` | A stack: one shown photo with its other photos behind it. | `id` (24 hex digits), `event`, `cover` (shown photo), `alternate` (the second photo), `batch` (which run made it: `auto-<time>`, `scene-<hex>`, `held-<time>`, `rendition-<hex>`, or a name given to the `stacks` command), `members` (JSON list, shown photo first), `score` (chance that more than one frame is wanted; automatic stacks only), `at`, `picked` (the frame the automatic choice showed first) | `stack_run`, `scene_run`, `held_add_behind`, `stack_cover`, `stack_relink`, `import_stacks`, `stacks_follow` | Never. Automatic stacks of one run can be opened again with `stacks/undo`. |
| `series` | The older queue of series found by `series/scan`, with the decision. | `id` (24 hex digits), `event`, `photos` (JSON), `state` (`open`, `done`, `skipped`, `gone`), `created_at`, `decided_at`, `admin`, `proposed` (JSON), `kept` (JSON) | `series_scan`, `series_decide`, `series_list` | Open rows: yes, by a new scan. Decided rows: never. |
| `event_series_choices` | Every decision about a group of look-alike photos, from the event page, the all-years review and stack decisions. | `id` (grows), `event`, `photos` (JSON), `kept` (JSON), `action` (`series-keep`, `series-hide`, `series-different`), `admin`, `revision`, `at`, `source` (`event`, `album`, `stack`) | `event_series_change`, `stack_decide` | Never. The learned "keep more than one frame" model is fitted from it. |
| `pet_visual` | Local pet evidence from screened imports or the administrator’s check of earlier uploads. | `file` (upload id), `candidate` (1 suggested, 0 reference only, −1 dismissed), `vector` (512 quantised CLIP values) | Pets review only. Deleted with removed or discarded uploads. | Losing the cache loses visual suggestions and dismissals. Confirmed labels are stored separately. |
| `photo_quality` | A cached sharpness number per photo. | `photo` (primary key), `sharp` | `Admin.sharp`, `scene_run` | Yes. It is measured again from the preview. |
| `scene_review` | The result of the last all-years compaction pass: groups left for a person to decide. One row at most. | `batch` (primary key), `pending` (JSON), `report` (JSON), `choice` (the highest `event_series_choices.id` at the time) | `scene_run`, album or training undo | Yes: run the pass again. Its decided groups are in `event_series_choices`. |
| `scene_restore` | A receipt for the latest pass that changed stacks. Later journal entries allow independent undo per group. | `batch` (primary key), `at`, `prior` (JSON rows of `photo_stacks`), `installed` (JSON) | `scene_run`, album or training undo | No: deleting it removes the undo |
| `photo_focus` | Where a crop of a photo should stay (the middle of its faces). | `photo` (primary key), `x`, `y` (fractions of the picture from the left and top edge) | `focus_add` (command `focus-add`) | Yes, from the face detector's output, by running `focus-add` again |
| `favourites` | The hearts on photos. One list for the whole family. | `photo` (primary key), `at` | `Favourites.change` | Never |
| `event_cover_vote` | A cover chosen on the admin page. | `id`, `event` (unique), `photo`, `delta` (JSON: four numbers that tune later suggestions), `actor` | `cover_review` | Never |
| `cover_examples` | Versioned candidate feature snapshot saved with an explicit cover vote. | `event` (primary key), `version`, `choices` (JSON) | `hosting/cover_evidence.py` (trigger `forget_cover_choices` clears it when its `event_cover_vote` is deleted) | Never |
| `cover_tone` | Cached lightness and contrast numbers per photo for cover ranking. | `photo` (primary key), `light`, `contrast` | `hosting/cover_evidence.py` | Yes, re-measured from the image |
| `automatic_cover` | Reversible event cover chosen by an automatic cover pass, kept separate from manual votes. | `event` (primary key), `photo`, `version` | `hosting/cover_rounds.py` (trigger `expire_automatic` clears it when a manual `event_cover_vote` is inserted) | Yes, by running or undoing a cover pass |

### People (face decisions made in this database)

The face index and its vectors live in the sidecar file, not here. These tables hold only the decisions and positions. Birthdays are never sent to album pages or import apps.

| Table | Purpose | Key columns | Written by | Rebuild |
|---|---|---|---|---|
| `person_birthday` | A member's birth year or date, to keep their name off photos taken before it. | `member` (primary key), `born` (`YYYY` or `YYYY-MM-DD`) | `Admin._save_members`, `grown_up.save` | Never |
| `person_grown_up` | Members marked as already grown-up from `since` onward, without inventing a birthday; photos before `since` are treated as without a birthday. Used by `library_exam.near`, `face_audit.eligible_age`, `recognition/plan.py` and `recognition/look.py`. | `member` (primary key), `since` (year integer) | `grown_up.save`, `Admin._save_members` (cleanup on delete) | Never |
| `person_choice` | An administrator's answer for one face. | `face` (primary key; the id in the sidecar), `photo`, `action` (`confirm`, `dismiss`, `later`, `next`), `member`, `batch` (the `admin_log` row of the step), `actor`, `at`, `prior` (the action before). A unique index `person_once` allows one `confirm` per (`photo`, `member`). | `PeopleReview.change` | Never |
| `person_exclusion` | "This is not that person": one rejected name for one face. | `face`, `photo`, `member`, `batch`. Primary key (`face`, `member`). | `PeopleReview.change` | Never |
| `person_face` | A saved position of a face, independent of the detector. | `id` (`f` and 16 hex digits), `photo`, `x`, `y`, `size`, `width`, `height` (of the upright picture), `revision` (`<size>-<mtime>` of the file), `convention` (`upright-center-long-v1`), `at` | `save_position` | Only by `people-faces --apply`, while the sidecar still holds the detections |
| `person_face_link` | Links a face id of the sidecar to a `person_face` row, or says why it has none. | `face` (primary key), `photo`, `saved`, `reason`. Exactly one of `saved` and `reason` is set. Indexes `person_face_photo`, `person_face_saved`. | `save_position` | As `person_face` |
| `people_generation` | Current and previous private review files and the input revision accepted by the reader | `id`, `revision`, `ready`, `active`, `previous` | Private recognition worker | Rebuild derived files from current decisions |
| `person_check_run` | The current "random check" draw. One row (`id` = 1). | `generation` (of the sidecar), `token`, `round` | the recognition planner (`recognition/prepare_checks.py`), `PeopleReview.change` (next round) | The planner can make a new draw |
| `person_check` | The faces of that draw and the answers. | `position` (primary key), `face` (unique), `photo`, `member`, `verify`, `stamp`, `batch`, `result` (`right`, `wrong`, `unsure`) | the planner (rows), `PeopleReview.change` (`batch`, `result`) | As `person_check_run` |
| `person_round_step` | One row per step of the guided "Confirm people" rounds. | `batch` (primary key), `round`, `action`, `target` | `PeopleReview.change` | Never |
| `person_focus_step` | The same for rounds about one person. | `batch` (primary key), `round`, `action`, `target` | `PeopleReview.change` | Never |
| `person_audit` | Per-person 100-sample blind check state and administrator opt-in switch for automatic naming. | `member`, `rule` (composite primary key), `started`, `total`, `planned`, `state`, `enabled` (`0`, `1`, or `2` for advance consent on an active draw). The rule `library-1` is the exam on library names: `total` is the number of occasions with a sure name of this person in the last exam that passed or ended the permission, `planned` is `1` while it allows new names, `state` is `passed`, `insufficient`, `paused` (a name was wrong) or `off` (switched off) | `hosting/face_audit.py`, `auto_name.py`, `library_names.py` | Never |
| `person_sample` | Fixed blind sample of candidate faces and answers for a `person_audit` draw. | `member`, `rule`, `face` (composite primary key), `photo`, `number`, `answer` (`yes`, `no`, `unsure`) | `hosting/face_audit.py` | Never |
| `person_system` | Automatic system face-name assignments, visible to family views only while the matching `(member, rule)` audit is `passed` and `enabled=1`. | `face` (primary key), `photo`, `member`, `rule`, `created`, `control`, unique (`photo`, `member`) | `hosting/auto_name.py`, `face_audit.py`, `library_names.py` (rule `library-1`, when it places a waiting photo) | Yes for audited rules. Names of `library-1` are not given again |
| `person_rejected` | System face assignments removed by an administrator or rejected during verification so they do not return automatically. | `face`, `member` (composite primary key), `photo` | `hosting/auto_name.py`, `face_audit.py` | Never |
| `recognition_undo` | One reversible "Not X" from People or Pets → Results: what it changed, before and after, so undo restores it exactly or refuses. | `batch` (primary key), `member`, `photo`, `face`, `before`, `after`, `at` | `hosting/recognition_results.py` | Removed by its undo, after 30 days, when the person is forgotten, the photo purged, or recognition reset or recovered |
| `highlight` | One highlight (Preview 4.3): settings, the chosen photos and the version family members see. | `id` (primary key), `revision`, `state` (`draft`, `approved`), `settings` (JSON), `items` (JSON list of `{"photo", "pinned"}` in show order; `photo` can be the id of a video), `excluded` (JSON photo ids), `cover`, `built`, `rebuild`, `published` (JSON `{"settings", "items", "cover", "approved"}` or null), `pending`, `render` (JSON), `created`, `updated`, `approved` | `hosting/highlights.py` | Deleted by an administrator |
| `highlight_undo` | One private snapshot of the previous working and approved selections per highlight. No files or render jobs. | `highlight` (primary key), `revision`, `action`, `snapshot` (JSON) | `hosting/highlights.py` | Replaced on the next edit, cleared by undo, deletion of a required track or deletion of the highlight |
| `highlight_ticket` | A previewed rebuild of a highlight, applied only if the album would still choose the same photos. | `ticket` (primary key), `highlight`, `revision`, `proposal` (JSON), `at` | `hosting/highlights.py` | When used, on the next preview of that highlight, after an hour, or with the highlight |
| `music_removed` | Created on the first track deletion. Allows the next backup to distinguish an intentional removal from a missing file. | `file` (opaque storage name, primary key) |
| `music_track` | Music for highlights. Files are in `<uploads>/music/<id>.<format>`. | `id` (primary key), `title`, `artist`, `seconds`, `bytes`, `format` (`mp3`, `m4a`, `aac`, `ogg`), `added` (Unix seconds) | `hosting/highlights.py` creates it; `hosting/music.py` writes it | Deleted by an administrator when no approved highlight uses it |
| `person_other` | Decisions, `later` deferrals, `not_relative` dismissals and `follow` markers for recurring unnamed face groups in "Other faces". | `face` (primary key), `photo`, `collection`, `action`, `member`, `batch` | `hosting/other_faces.py` | Never |
| `person_request` | Idempotent retry receipts for "Other faces", Forget and recognition recovery requests. | `actor`, `retry` (composite primary key, `WITHOUT ROWID`), `digest`, `result` (JSON) | `hosting/other_faces.py`, `forget.py`, `forget_history.py` | After recovery or clear |
| `person_forgotten` | Face positions erased by a Forget request so future or restored face scans mask those faces while leaving library tags untouched. | `face`, `photo`, `box` (composite primary key; migrated via transient `restored_marks` in Schema 13) | `hosting/forget.py`, `forget_history.py` | Never |
| `forget_applied` | Tokens of applied Forget operations. | `token` (primary key) | `hosting/forget.py` | Never |
| `restored_marks` | Transient Schema 13 migration table used to widen `person_forgotten` to composite primary key `(face, photo, box)` and immediately renamed to `person_forgotten`. | `face`, `photo`, `box` (composite primary key) | `hosting/forget_history.migrate` | Transient migration step only |
| `forget_history` | In-database log of Forget requests, compared at startup against the external `recognition-history/` ledger. | `token` (primary key), `member`, `created`, `scope` (JSON) | `hosting/forget_history.py` | Reconciled via `/api/admin/people/auto-name/recover` |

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
| `training_audit` | Frozen candidate pool, 60-group blind verification sample, upper error bound and independent administrator `enabled` switch for `documents` and `nudity` filter rules | `id` (primary key), `module`, `version`, `created`, `admin`, `candidates`, `sample`, `checked`, `errors`, `state`, `bound`, `reader`, `policy`, `enabled` | `hosting/filter_audit.py` | Never (`enabled` resets to `0` on restore) |
| `processing_rebuild` | A real restore requests fresh caches once. | `id`, `epoch` | Restore | Removed when queued. |
| `processing_epoch` | Identifies this restore. The next start after restore changes the value. | `id`, `value` | Backup initialization | Yes, on restore. |
| `processing_job` | Post-publication tasks. | Retry key, version, digest, predecessor, lease, attempts, next position, `revision_retries` and `resume_after` (Unix seconds). | Processing worker | Resume at the last committed portion. |
| `processing_error` | Sanitized failure reason for a failed background `processing_job` row | `job` (primary key), `code` (allowlisted token), `error_type` (allowlisted exception class), `at` (Unix seconds); never stores raw error text, paths or photo IDs | `hosting/processing.py` | Cleared when a portion succeeds, retries, goes stale or resets on restore |
| `processing_input` | Photo revisions for rejecting stale work after an edit or withdrawal. | Photo ID and revision. | Local change triggers and processing queue | No image data. |
| `processing_item` | Ordered photo IDs for each job. | Job, position and photo ID. | Publication and processing | No photo data or scores. |
| `photo_hold` | Independent reasons a photo stays hidden. | `photo`, `reason` (manual, documents, nudity, series or import), `source`, `at`, `released`. One active row per photo and reason. | `Store.hold` and `Store.release` | No. Restore from backup. |
| `review_items` | Proposals from the privacy and document checks, for an administrator to decide. They hide nothing. | `id`, `kind` (`document` or `sensitive`), `photo`, `score` (0 to 1), `source` (name of the check), `state` (`open`, `hidden`, `kept`, `gone`), `created_at`, `decided_at`, `admin`. Unique (`kind`, `photo`). | `Store.review_add` (command `review-add`), `review`, `review_decide` | Open rows: yes, by running `review-add` again. Decided rows: never (they stop a photo being proposed twice). |
| `settings` | Key and value pairs (see "Settings keys"). | `key` (primary key), `value` (JSON), `updated_at` | `Store.set_setting`, `Backup.write`, `archive_fold`, `save_homes` | Partly. See each key. |

The `admin_log.action` values written by the service are: `login`, `login-failed`, `logout`, `admin-added`, `admin-removed`, `password-changed`, `settings`, `settings-reset`, `import-code`, `import-code-cancel`, `import-connect`, `import-disconnect`, `import-confirm`, `backup-folder`, `backup-run`, `members`, `focus-add`, `archive-fold`, `archive-unfold`, `restore`, `restore-removed-event`, `delete`, `review-hide`, `review-keep`, `held-add`, `held-many`, `held-dismiss`, `held-stack`, `held-undo`, `video-allow`, `video-dismiss`, `video-names`, `video-keep-out`, `import-finish`, `stack-auto`, `stack-cover`, `stack-relink`, `stack-undo`, `scene-auto`, `scene-undo`, `series-scan`, `series-skip`, `series-hide`, `series-keep`, `series-return`, `series-different`, `series-undo`, `event-cover`, `event-cover-undo`, and `person-<action>` for each People step.

### Sidecar databases

These separate SQLite files live next to the main database (or inside `recognition-history/`) so disposable numeric caches, biometric vectors and external Forget ledgers stay out of `album.sqlite3`:

| Sidecar file | Tables inside it | Role and backup policy |
|---|---|---|
| `<database>.screening.sqlite3` | `photo_score` (`photo`, `module`, `model`, `stamp`, `scores`, `WITHOUT ROWID`) | WAL-mode numeric screening cache (`hosting/document_scores.py`) for `documents` and `nudity`. Omitted from backups and rebuilt automatically; permanent deletion scrubs the photo's rows. |
| `<database>.people.sqlite3` and `<database>.people-v2-<32-hex>.sqlite3` | `meta`, `image`, `face`, `edge`, `hint`, plus `proposal`, `sure` (faces on waiting photos that the exam on library names may name), `summary`, `snapshot` in `people-v2` generations | Offline (`recognition/build_index.py`) or live online (`hosting/people_generation.py`, `people_live.py`) face indexes. Active and rollback generation tokens live in `people_generation`. Omitted from backups; permanent deletion and Forget scrub active and rollback files. |
| `<database>.readings-v2.sqlite3` | `readings` (`photo`, `stamp`, `model`, `faces`, `width`, `height`) | Private disposable per-photo face detections and 128-float vectors (`hosting/people_worker.py`, `recognition/read.py`). Omitted from backups; permanent deletion and Forget mask or delete affected rows. |
| `.face-<8 characters>/list` and `new` beside the readings | `track`, `photo`, `ask`, `example`, `born`, `away`, `twice`; the answer has `suggestion`, `candidate`, `sure`, `doubt` | The private files of one matching of faces in videos (`hosting/video_matching.py`, `recognition/video_match.py`): vectors, member IDs, event IDs, months and birth months. Removed when it ends. |
| `<database>.readings-v2.links.sqlite3` | `ranking` | Private disposable similarity ranking cache (`hosting/people_worker.py`, `recognition/incremental.py`), holding rankings without face vectors. Omitted from backups. |
| `<database>.sign-ins.sqlite3` | `sign_in` (`digest`, `account`, `proof`, `started`, `ends`) | Named administrator sign-ins, kept through a restart (`hosting/sign_ins.py`). `digest` is the SHA-256 of the random token. `proof` is a SHA-256 of the stored password hash and the database generation, so a new password and a restored backup end the sign-in. Times are UTC seconds, 12 hours apart. Mode 0600. Omitted from backups. A missing, damaged or locked file never stops the album: people sign in again. |
| `recognition-history/forget-<sha256>.sqlite3` | `request` (`token`, `member`, `created`, `scope`), attached as `ledger` | Private Forget ledger (`hosting/forget_history.py`) stored outside backups and retained by `scripts/album-service.py erase`. If an older backup is restored, newer `ledger.request` rows pause recognition until reapplied or cleared. |

## Upload file statuses

`upload_files.status` says where a received file is in its life.

| Status | Meaning |
|---|---|
| `queued` | Received, waiting for the background worker. |
| `processing` | The worker has claimed it and is checking it. After a restart, or when the result could not be saved, it goes back to `queued`. |
| `ready` | Passed every check. It is placed into an event when the batch is published or finished. |
| `similar` | Held for a person: it looks like a photo that is already in the album or in another upload. With the privacy check on, also a photo held as private or without a capture date. |
| `document` | Held for a person: it looks like a document or a screenshot. |
| `duplicate` | The same bytes as an earlier file, or the same decoded pixels as a photo already in the album or uploads. Nothing is kept. |
| `removed` | The same picture, or a near copy, as one deleted for good. It can never be published. Nothing is kept. |
| `error` | Could not be read, its original or the result of its checks could not be saved, or was left without a capture date when an import finished. `payload.reason` says why. A file that failed its checks keeps no display pictures. |
| `published` | In an event of the album. |
| `dismissed` | Set aside by an administrator, or by an import that finished. The file stays on disk. It can be put back with the undo of that step. |
| `deleted` | Deleted for good by an administrator. The images and the original are erased. |

`GET /api/uploads/batches/<batch>` can also show two statuses that are not stored: `private` (held by the privacy check) and `undated` (a cleared look-alike without a date). The page [IMPORT.md](../../album/IMPORT.md) lists the statuses an import app sees. It does not list `deleted`.

`video_files.status` begins with two more:

| Status | Meaning |
|---|---|
| `receiving` | Bytes are missing. `offset` says how many are here. |
| `received` | All bytes are here. The thread of `hosting/videos.py` compares the file with `sha256`. |
| `queued` | The file is right. It waits for its copy, or, with `details.made`, for the check of its pictures. |
| `processing` | The thread makes the poster and the copy for watching, or checks the pictures. After a stop the copy begins again, and the check goes on. |
| `ready`, `similar`, `document` | As for photos. All its pictures are checked. |
| `dismissed` | Set aside. The files stay for 30 days after `details.held.at`, and until then the step can be undone. Then the video becomes `removed`. |
| `error` | `details.code`: `checksum` (the file is not the one that was announced), `storage` (it is gone, or could not be read or saved), `format` (not a video of a kind that the album reads), `length` (its length cannot be read), `unreadable` (damaged) or `failed` (its copy could not be made on this computer, after two or three tries). The file is removed. After the first two the sender can start again. |
| `deleted` | Deleted for good. All files go, `details` is emptied, and the date and place in `upload_hints` too. `removed_photos` keeps the `sha256`. |

`duplicate` and `removed` can come at the start of a transfer or after its last byte, when the same bytes are on the album or were deleted for good. Then no file is kept. A video set aside 30 days ago becomes `removed` too: its files go, `details` is emptied, and the date and place in `upload_hints` too, so the same video stays out later. A backup leaves out rows that are `receiving`, `received`, `queued` or `processing`, because it does not hold their bytes.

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
| `placeSource` | `gazetteer` when the trip's place was taken from the offline place list (a city, island or region). |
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
| `country`, `place` | The country (from the coordinates, or the last part of `place`) and the place. Without a place the text is "No location" or "Location not yet set". An event without a place shows the one of its visible located photos (`placeFrom` is then `photos`): the place of the home for most of them, else the city, island or region, else the country. This is worked out when the album is read. It is not stored, and photos without coordinates stay without them. |
| `lat`, `lon` | Coordinates. Left out when unknown. When the event has a `placeAt`, a photo without coordinates gets those, with `locatedBy: "event"`, at read time only. |
| `pet` | `true` for a photo kept for a pet that shows no person. |
| `onTrip` | `true` when an administrator or the uploader confirmed a photo the trip rule doubted. |
| `seriesHint` | `true` when look-alikes were found at upload, so the series review looks at the event again. |
| `dateFrom`, `placeFrom` | `sender` when an import app supplied the time or place. Archive photos may use `event`, `estimated`, `unknown`. |
| `focus` | A display point `[x, y]` in year and trip responses. A manual point takes priority over an estimate from the current local face index. Detections smaller than 15% of the largest face area are ignored for framing. Only the point travels with the photo. The page can also estimate a subject from the loaded cover and otherwise favours the upper third. |
| `favorite`, `favourite`, `caption`, `notes` | Not written by the service. If present, the automatic stacking keeps such a photo as the shown one. |

### Upload file payload (`upload_files.payload`)

After checking, the JSON holds: `date`, `dateFrom`, `lat`, `lon`, `placeFrom`, `people`, `selections`, `width`, `height`, `fingerprint` (`hash`, `rgb`, `ratio`, `pixels`), `src`, `preview`, `thumb`, `document` (`suspected`, `reason`, `screenshot`), `similar` (up to three look-alikes: `id`, `src`, `eventId`, `date`, `batch`), `privacy` (`clear`, `hold`, `unavailable`; only with the privacy check), `seriesHint`, `renditions` (ids of verified re-saves), `original` (the file type kept: `jpg`, `png`, `heic` or `webp`), and for a refused file `reason`, `duplicateOf`, `duplicateBatch`, `removedAs`. Later steps add `members`, `pet`, and `held` (`as` the earlier status, `batch`, `behind`, `manual`).

A photo that the album adds by itself gets `ownStep`: `at` (the time) and `log` (the last `admin_log` id at that time, to see whether somebody has worked on it since). When it goes back to Sort imports, `sentBack: true` replaces it, and only a person can add the photo again. Import apps see neither field.

When an administrator adds a waiting photo, `suggestedNames` lists the member IDs that the page had filled in from the album's own suggestion. Names given by a person are not in it. Recognition takes no examples from such a photo, except faces confirmed in Confirm people, and it asks no exam question about it. Undo removes the list.

## Folders on disk

### Next to the database (`<folder of the database>/`)

| Path | Content |
|---|---|
| `uploads/raw/<id>` | Received bytes awaiting checks. After a storage failure, the latest verified copy waits here for retry. A read failure preserves the staged file until it can be checked. A successful resend clears it. |
| `uploads/raw/<id>.video.part` | A video that is arriving, or waits for its copy. Then it moves to `originals`. When the album starts, it removes one that no waiting row of `video_files` needs. |
| `uploads/images/<id>-full.jpg`, `-preview.jpg`, `-thumb.jpg` | The three sizes the album shows. Fresh JPEGs without EXIF, profile or comment. Served through `/api/upload-media/`. |
| `uploads/originals/<id>.<jpg\|png\|heic\|webp\|mov\|mp4>` | The file as it was received. A video is kept once its copy is made, a photo is kept for photos that reached `ready`, `document` or `similar`. May hold location data. Never served as it is. Only a download for printing reads it, and strips it first. Photos uploaded before originals were kept have none. |
| `uploads/video/<id>.mp4` | The copy of a video for watching. No place, date or camera name in it. Work files are in `.work-<id>` and are removed after each video and at start. Not in the backup yet. |
| `recognition-history/forget-<sha256>.sqlite3` | Private ledger of requests to forget faces, stored separately from backups. This folder does not enable screening. |
| `privacy/` | Manual local privacy worker directory (`privacy_worker.py`, `venv/`, `clip/`); standard `setup_readers.py` installs keep the worker in `~/.ourdays-readers` via `OURDAYS_PRIVACY_DIR` instead. Either switches the privacy gate on permanently. |
| `<database>.screening.sqlite3` | Rebuildable `photo_score` cache. Photo id, module, model version, file stamp and numeric features only. Missing OCR evidence stays absent. The backup omits this cache. |
| `<database>.sign-ins.sqlite3` | Running administrator sign-ins. No tokens and no passwords. Keep outside the web root and backups. |
| `<database>.apps-port.pem` | Private key and certificate of the encrypted port for the import apps. Mode 0600. Keep outside the web root and backups. |
| `<database>.people.sqlite3`, `<database>.people-v2-<32-hex>.sqlite3` | Standalone face index or live immutable face-review generations (`active` and `previous` in `people_generation`). |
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
| `uploads/images/`, `uploads/originals/`, `uploads/video/`, `uploads/music/` | Copies of the upload folders, without the files of unfinished videos. |
| `site/media/`, `site/assets/` | Copies of the first archive (assets: JSON files only). |
| `private/family.json` | The private family settings, when configured. |
| `README.txt` | Restore steps. |

With full media checks enabled, `mediaSHA256` in the marker is a base64 encoding of sorted, concatenated 32-byte SHA-256 digests. Each covers the backup-relative UTF-8 path with forward slashes, one zero byte and the binary file digest. This preserves duplicate content under different paths without writing file names into the list.

## Settings keys

The `settings` table. Values are JSON text.

| Key | Value | Written by | Rebuild |
|---|---|---|---|
| `site.title`, `site.caption`, `site.uploadNote`, `site.oldPhotosTitle` | `{"<language>": "<text>"}` (`oldPhotosTitle` renames the unknown-year "Old photos" section, up to 80 characters) | admin page "Album settings" | Yes: `settings/reset` removes them, the family settings file (or default "Old photos" / "Старі фото") applies again |
| `site.festive` | `true` or `false` | admin page | Yes, as above |
| `site.design` | `light`, `dark` or `christmas` | admin page | Yes, together with the older switch |
| `members` | list of `{"id", "name": {language: text}, "aliases": [...], "group"?, "kind"?, "album"?}`; `"album": false` keeps a relative or friend out of the album's people filter and the TV | admin page "Family", `/api/admin/import/members`, `/api/admin/people/other-faces/decide` | Never: it replaces the family settings file's list |
| `photo.turn.<photo id>` | `'0'`, `'1'`, `'2'` or `'3'` (clockwise quarter-turns applied to display URLs `/api/rotated/<photo>/<turn>/<size>`; `'0'` keeps the original view and suppresses future rotation suggestions) | `hosting/photo_turns.py` (`POST /api/admin/turns`) | Never: explicit administrator orientation choices |
| `video.maxBytes` | the largest video in bytes; 4 GiB (4294967296) without the key | nothing yet: no page or command sets it | Yes: remove it |
| `grouping.homes` | list of `{"id", "name", "place", "lat", "lon", "from", "until"}`. Private: no route returns it to viewers. | `shared_edits.py homes-set`, `home_album.py` at start, `POST /api/admin/homes/apply` | Yes, by running `homes-set` again or updating on the admin page |
| `grouping.awayKm` | number of kilometres, 1 to 2000 (default 60): how far from home a photo counts as away | `homes-set`, `POST /api/admin/homes/apply` | Yes |
| `grouping.bridgeKm` | number, 0 to 20000 (default 300): trip days with one empty day between them join when closer than this | `homes-set`, `POST /api/admin/homes/apply` | Yes |
| `grouping.weeklyHomeGroups` | `true` or `false` (default `true`): photos taken at home go into one event per week | `homes-set`, `POST /api/admin/homes/apply` | Yes |
| `grouping.custom` | `true` once an administrator saves homes and grouping rules on the admin page, preventing `home_album.py` startup from overwriting them from `family.json` | `hosting/home_rules.py` (`POST /api/admin/homes/apply`) | Cleared by `shared_edits.py homes-set` |
| `archive.folded` | `{"at", "from", "events", "photos"}`: present when the first archive lives in `archive_events` | `archive-fold` | Yes: `archive-fold --undo` |
| `archive.manifest` | the archive manifest with `years` emptied | `archive-fold` | Yes, as above |
| `albumId` | Random identity saved with the first backup destination (or import discovery) and retained on restore | `Backup`, `Store` | No |
| `generation` | Integer restore generation counter incremented whenever a restored snapshot (`restore.pending`) starts; returned in `GET /api/import/info` | `Store` | Incremented on restore |
| `import.port` | Last port of the import apps, tried first at the next start | `AppsPort` | No |
| `restore.missingVideos` | Ids of the videos whose files are not in this backup. Written only into backup database snapshots, and kept by a restored album so that its own backups do not stop at these files and an app can send them again. A video that is back leaves the list | `video_backup.py` | Absent when every video is there |
| `restore.pending` | `'true'` written only into backup database snapshots and consumed on the first upload-enabled start of a restored copy | `Backup`, `Store` | Transient snapshot marker |
| `recognition.restore`, `recognition.note` | Snapshot timestamp marker (`recognition.restore`) consumed by `forget_history.inspect()` on restore, and warning JSON (`recognition.note`: `{"missing": true, "at": ...}`) when `recognition-history/` was absent on restore | `Backup`, `hosting/forget_history.py` | Cleared once Forget history is reconciled |
| `people.announced` | JSON list of member ids that an administrator has read about in the overview ("The album has learned these people"). While the key is absent, the album adds no photo because of its own test | `hosting/own_adds.py` | Grows; each person is announced once |
| `processing.retry` | JSON idempotency receipt for `POST /api/admin/processing/retry` | `hosting/processing.py` | Overwritten on the next retry action |
| `setup.finished` | `true` once the album has had an administrator. A one-time setup code is never made again | `SetupCode.finish` | No |
| `series.fallback` | `'1'` or `'0'`: whether the latest completed stack or scene pass kept the starter model | `Store`, `hosting/training.py` | Updated on each completed series pass |
| `backup.folder` | absolute path of the backup folder | admin page "Backup" | Yes, by saving the folder again |
| `backup.home` | `true` when the backup shared the database volume at setup. Prevents fallback to that volume after a disconnect | admin page | Yes |
| `backup.shared` | Last comparison with the database, uploads and site volumes. Absent on older installations until the next run or save | `Backup` | Yes |
| `backup.last` | the record of the last run: `at`, `ok`, `files`, `bytes`, `copied`, `removed`, `heldRemovals`, `databases`, `error`, `seconds`, `lastSuccess` and the private `drillProof` digest on success | `Backup` | Yes |
| `backup.otherCopy` | `true` when an administrator acknowledged keeping another backup copy outside this disk; hides the no-backup and same-disk reminders on Overview and can be turned back on in Settings → Backup | `hosting/unreadable_files.py` | Yes |
| `tellUs.done` | `true` once an administrator has answered "How did it go?" on Overview, with "Tell us" or "Not now". It is never asked again | `hosting/tell_us.py` | No |
| `unreadable.done` | JSON map of unreadable upload/video entries marked Done by an administrator; shared by all administrators and never deletes upload rows or files | `hosting/unreadable_files.py` | Grows as files are marked Done |

A key that the service does not list in `SETTING_KEYS` cannot be set through `Store.set_setting` (`site.title`, `site.caption`, `site.uploadNote`, `site.oldPhotosTitle`, `site.festive`, `site.design`, `members` only). The other keys are written by dedicated admin routes, commands or the service itself.

Settings that live outside the database: the shared setup password hashes (a text file, one per line, at `/etc/family-album/admin-password` or the path in `FAMILY_ALBUM_ADMIN_PASSWORD_FILE`), and the family settings file (`family-settings.json` in the site folder, or `config/family.json` in a checkout). See [settings](settings.md).

## Code and tests

- Table definitions: `Store._schema_1`, `Store._schema_2`, `face_tables` in `album/hosting/store.py`; `create_tables` and `save_homes` in `album/hosting/uploads.py`. `create` in `album/hosting/schema.py` makes the whole schema in the order of a real start; `album/test_schema.py` compares the two and refuses a table that nobody listed.
- Tests: `album/test_shared_edits.py` (`VersionTests`: both schema steps, refusal of a newer database), `album/test_admin.py` (`ArchiveFoldTests`), `album/test_admin_inbox.py` (`HeldInboxTests`), `album/test_admin_review.py` (`StackFollowsPhotoTests`), `album/test_admin_db.py` (`SqliteWalIndexesAndLocksTests`), `album/test_backup.py`, `album/test_uploads.py` (`UploadTests`, `TripRuleTests`), `album/test_import.py`.
