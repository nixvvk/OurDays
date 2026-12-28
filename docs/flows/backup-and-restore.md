---
title: Backup and restore
summary: What the album's backup copies, how it checks itself, how to rehearse a restore with restore_check.py, what a mismatch means and how a real restore works, with one command or by hand.
type: flow
audience: [family, developer, agent]
sources: [album/hosting/backup.py, album/hosting/video_backup.py, album/hosting/shared_edits.py, album/restore_check.py, album/restore.py, album/home_album.py, album/SETUP.md, album/hosting/README.md, docs/First-install.md, docs/Preview-3.md, album/test_home_album.py, album/hosting/processing_backup.py]
verified: a408428
---

# Backup and restore

The album copies its photos and its database into a folder the family chooses, once a day. A marker file in the copy records what was saved. The program `restore_check.py` opens a copy of the backup in a scratch folder and compares what it finds with the marker. It proves the backup can be restored; it does not restore anything. `home_album.py --restore` does that, with one command.

## Who and goal

- An administrator sets the backup folder and starts a backup.
- A person or agent with a second computer rehearses a restore before trusting the backup.
- After a loss, the owner restores into a new folder.

## Before you start

- A folder on a disk that is not the album's own disk, or a network folder that the album computer has connected. Only the family may be able to open it.
- The album runs from `home_album.py`, `scripts/album-service.py`, Docker, or a custom web-server setup (`album/hosting/README.md`). A custom web-server setup needs `OURDAYS_BACKUP_FAMILY` set (see [settings](../reference/settings.md#environment-variables)), or a new backup cannot complete.
- For the rehearsal: the same revision of the code and the setup Python of [setup](setup.md) on the second computer, and an empty private scratch folder outside the backup with room for the whole archive.

### If the album computer has only one disk

- **Use an external drive or another computer:** plug in a separate USB/external drive, or mount a private shared folder on another computer or NAS on your home network, and choose that folder in **Admin → Settings → Backup** (or `--backup-folder` during install).
- **What is lost on a single disk:** Our Days lets you save a backup folder on the album's own disk, but warns you in **Admin → Settings → Backup** and during `album-service.py install`. A same-disk copy protects against accidental deletion or a bad edit, **not** against a disk failure or a broken computer — if that disk fails, both the album and its backup are lost. Keep your original photo libraries until you have a tested backup on a separate disk or computer.

## What a backup holds and leaves out

The album writes only inside a folder named `album-backup` in the chosen folder.

| Path in `album-backup/` | Holds |
|---|---|
| `ALBUM-BACKUP.json` | The marker (see below). Written last. |
| `README.txt` | Restore notes, rewritten every run. |
| `database/edits-<time>.sqlite3` | Dated copies of the album database. The newest 7 are kept. Each was checked with SQLite's integrity check. |
| `uploads/images/` | Every uploaded photo in the sizes the album shows, hidden photos included. |
| `uploads/video/` | The copy for watching of every finished video. It could be made again, but that can take days. The posters are in `uploads/images/`, the videos as they were received in `uploads/originals/`. |
| `uploads/music/` | Music for highlights. Rendered videos can be rebuilt and stay out of the backup. |
| `uploads/originals/` | Every uploaded photo and video as it was received. It may hold location data. |
| `site/media/` | The photos of the first archive. |
| `site/assets/` | Only the `.json` album files of the first archive. |
| `private/family.json` | A copy of the private family settings file, in a folder that only the album's account can open. Only when the album knows the file. |

Left out:

- Videos that are still arriving, or whose poster, copy or check is not finished. The database copy does not name them either, so an app sends them again after a restore.
- The built pages. They come from the project.
- The HTTPS identity folder `https/` of a home album. A fresh restore needs a new certificate and new trust on devices, unless that folder is restored separately.
- The rebuildable people and screening caches (`.people.sqlite3`, `.screening.sqlite3`) and screening worker. Decisions, group changes, rule versions, questions, answers, journal entries and progress remain in the main database.
- Administrator sign-ins (`.sign-ins.sqlite3`). After a restore everybody signs in again.
- The certificate of the apps' port (`.apps-port.pem`) and waiting codes for import apps. The restored album makes new ones.
- Anything else in the album folder.

The copy holds every photo and the administrators' password hashes. Choose a private folder.

## The marker file

`ALBUM-BACKUP.json` is written after every successful run by writing a `.part` file and renaming it. Saving the folder on the admin page first writes a short marker with `album`, `albumId`, `at`, `files` 0 and `bytes` 0. A run never creates a marker. A missing marker means the backup disk is not connected.

| Key | Meaning |
|---|---|
| `album` | The text `family photo album backup`. |
| `albumId` | Random identity shared by this album database and its backup. When switching disks or upgrading from an older marker with no identity, preserve the old copy and choose a new empty folder. Never edit the marker. Older backups can still be rehearsed. |
| `missingVideos` | Number of videos whose files are not in this backup, because the disk was too small or an earlier restore did not have them. Absent when there are none. |
| `pendingUploads` | Number of unfinished transfers omitted from this copy. Resend them from the source library after recovery. |
| `missingOriginals` | Earlier uploads published without a recorded original. Their three display copies are still backed up. A recorded original or archive file missing from disk stops the backup. Restore missing files from a previous backup before trying again. Delete affected photos only if you intend to lose them. |
| `at` | Start time of the run. |
| `files`, `bytes` | Number and total size of the files in `uploads/images`, `uploads/originals`, `uploads/video`, `uploads/music`, `site/media` and `site/assets` at the time of the run. |
| `database` | Name of the database copy of this run. |
| `databaseSHA256` | SHA-256 digest of that copy. |
| `familySHA256` | Digest of `private/family.json`. Missing when no private file was saved. |
| `version` | Marker version, currently `2`. Markers of older runs have none. |
| `archive` | The archive choice: `{"mode": "database"}` when the first archive lives in the database, or `{"mode": "files", "path": ..., "sha256": ..., "years": {...}}` with the catalog path and the digest of the catalog and of every year file. |
| `counts` | Six numbers: `stacks`, `answers` (People answers), `administrators`, `birthdays`, `totalPhotos` (visible photos), `totalEvents` (events with at least one visible photo). |
| `mediaSHA256` | Optional list of file digests, including hidden pictures. An empty string represents a checked backup with no media. |
| `visibleSHA256` | Digest of the sorted ids of visible photos. |
| `hiddenSHA256` | Digest of the sorted ids of hidden photos, plus photos of removed events that are not visible elsewhere. |

The counts and digests come from the database copy, not from the running service.

### Processing checks

Version 2 of the marker includes a `processing` block at version 1 for databases from schema 7 onward. The checker reads the source schema before any upgrade. A missing block on an older snapshot is allowed. A required block that is absent or invalid stops the drill.

Preview 6 keeps the Preview 5 decision digest unchanged. It checks grown-up answers separately with `grownUpSHA256` before and after startup. Only a source without the grown-up table may omit that check.

The checker compares digests of current and released holds, decisions and work checkpoints before and after the scratch album opens. Replacing a decision with another can leave the totals unchanged and still fail the check. It uses the original version’s fields and logical keys even if a migration adds columns or reorders rows. The drill exercises recovery on its temporary copy with all processing workers stopped. The existing hidden and visible photo digests independently check what the family sees.

On a real restore, prior workers lose their leases. Committed work stays committed and the first unfinished portion can resume. The queue schedules one rebuild per supported cache for visible photos. Removing a photo lets the remaining work continue. New imports can proceed immediately. A training run waits for its own cache to recover. Until a module is available, the album keeps its holds. Do not copy caches from another installation.

## How files are compared and copied

1. The album takes a snapshot of its database with SQLite's backup function into a temporary folder beside the database, on the album's own disk. It needs free space of the database size plus 50 MB there.
2. In the temporary snapshot only, the album drops the receipts and source hints of queued, processing and retryable staging files. The live checker keeps working. Only complete upload files in the snapshot are copied. The album runs the integrity check on the snapshot, computes the marker's counts and digests from it, copies the snapshot to `database/` as a `.part` file, and compares the digest of the copy.
3. For each of the six photo, video, music and album folders it lists files in the album and in the backup. A file is copied when it is missing or different:
   - For photo and video files, equal size means equal.
   - For `.json` files, equal size and a modification time within 2 seconds mean equal.
   - Files that begin with `._` do not count, here and in a restore. A Mac makes them on an exFAT disk for the attributes of a file.
   - In `site/assets`, a catalog or year file with equal size and time but a different digest is copied again.
4. The database and new files stay under temporary `.part` names until the album has checked the sources again. New arrivals can wait for the next snapshot. An unavailable source or a missing required file stops the run before those files replace the previous copy or any photos are pruned. An empty mount point cannot authorize a removal. Reconnect the drive and try again. A new album can start with unused folders.
5. A missing required original, preview or archive photo fails the copy even if removals were approved. A recorded permanent deletion removes the backup copy. So does the end of the 30 days for a video that was set aside, and the deletion of set-aside photos and videos, whose number an administrator has confirmed; these files do not count for the limit below. Unexplained extra files stop the run for review. If more than 20 files and more than one twentieth of a folder would be removed at once, they stay and the run fails with "held removals". An administrator confirms "Remove them from the backup too" when the removal is intended.
6. After installing the files, the album checks the backup against the snapshot listing. A missing, different or extra file fails the run.
7. It writes `README.txt` and `private/family.json`, installs the staged database and replaces the marker last.
8. It deletes database copies beyond the newest 7.

After recovery, resend the unfinished files from their original libraries. The admin page shows their count separately from the copy time. Files that arrived after the snapshot belong to the next backup.

The backup is due 24 hours after the last good run. A failed run is repeated after 1 hour. The service checks every 5 minutes. "Back up now" starts a run at once.

**The first backup with videos** can need much space and many hours. As long as no backup in the folder holds a video, the admin page shows how many videos come and how large they are. The daily run does not wait for an answer. While files are copied the page shows the gigabytes, and a stopped album ends the run in the middle of a file.

**A disk that is too small for all videos** still gets the database, the photos and the posters. Of the videos it gets as many as fit, the smallest first. Videos leave some space free for the photos and database copies of the next months: 5 GB, or a twentieth of a disk below 100 GB, and eight times the database. The admin page, the overview and "Is everything ready?" say how many videos are not in the backup and how much space is missing. The next run tries them again. When there is not enough space for the photos, the run stops as before.

The saved database keeps the list of the videos that are missing. A restore with the command prints their names and days, and the restored album shows their posters. Its own backups do not stop at these files. When an app sends such a video again, the album takes it: size and SHA-256 must be the same. It makes the copy for watching again and puts both files in their old place, so the video keeps its id, date, event and hidden state. A held video stays held, and one that was deleted for good stays out. From then on a backup includes it again.

## What stops a backup

A run stops with a message on the admin page and writes nothing more. The overview task "Back up the album" then shows the label "Backup failed".

| Cause | What the page shows |
|---|---|
| Another run is active | A backup is already running. |
| A source used by the previous backup disappeared | An album source folder is unavailable. Reconnect the photo drive and try again. |
| The backup belongs to another album or has no album identity | Keep it and choose a new empty folder. |
| No folder set | No backup folder is set. |
| The folder is not connected (no marker, or the folder was on another disk when saved and is now on the album's disk) | The backup folder is not connected. To start a new backup there, save the folder again. |
| Folder inside the album's own folders, or an `album-backup` this album did not make, or not writable | Refused when the folder is saved. |
| Not enough free space on the album computer, or in the backup for the database and the photos | A message with the needed and free size. |
| The database copy fails the integrity check, or differs after copying | The backup was stopped. |
| The album catalog or a year file is missing, unreadable or changed during the run | A catalog message. Pause updates and try again. |
| The private family file cannot be read | Cannot back up the private family settings. |
| Files differ after copying | The backup is not complete. |
| The disk or network folder fails | The folder could not be read or written. |
| The service is stopping | The backup was stopped. |

After 15 minutes without progress the page shows "Backup stalled". The run keeps its lock, so two runs never overlap. Saving the folder and running a backup compare the backup volume with the database, uploaded photos and site data. A warning still lets you back up. Choose another physical disk for protection against a drive failure. Two volumes on one drive can look separate.

## Rehearse a restore

```mermaid
sequenceDiagram
    participant P as Person
    participant A as Album
    participant B as Backup folder
    participant R as restore_check.py
    P->>A: Back up now
    A->>B: files, database copy, marker
    P->>R: --live-db (album running)
    R-->>P: six counts
    P->>R: --backup and --scratch
    R->>B: read marker, copy to scratch
    R->>R: start album on a spare port
    R-->>P: counts or a mismatch
```

| Step | Person does | System does |
|---|---|---|
| 1 | Pauses uploads and edits. Presses "Back up now" and waits for success with no held removals. | Writes a complete backup and marker. |
| 2 | On the album computer, from `album/`, runs `restore_check.py --live-db DATABASE --port 8770` with the album running. | Opens the database read-only and reads `/api/library` on 127.0.0.1. Prints six counts as JSON. Writes nothing. Keep these numbers. |
| 3 | On the second computer, mounts the backup read-only and runs `restore_check.py --backup PATH --scratch FOLDER`, where `--backup` is the `album-backup` child folder (the folder holding `ALBUM-BACKUP.json`), not its parent. | See steps 4 to 9. |
| 4 | | Refuses a scratch folder inside the backup, a linked marker and any linked file or folder. |
| 5 | | Reads the marker and decides the archive choice (see "Older backups"). |
| 6 | | Copies the database and the private family file into a fresh folder under the scratch folder and checks both digests against the marker. Runs the integrity check. Deletes the `backup.*` settings in the copy so the copy never schedules backups. Refuses a database with queued or processing uploads. |
| 7 | | Copies the four photo and album folders. Counts files and bytes and compares with `files` and `bytes`. Checks the catalog and every year file by digest. The marker must be unchanged at the end. |
| 8 | | Starts a separate Python process that builds the pages and starts a loopback-only album on a spare port with the copy. It reads the totals from the copy's database and the library. The process ends before the copy is deleted. |
| 9 | | Compares the six counts and the two digests with the marker. Prints the six counts as JSON. Exits 0 for a verified match or 3 for an older copy without recorded counts. Removes the scratch copy. |
| 10 | Compares the counts of step 9 with those of step 2. | Nothing. |

Only counts are printed on success. The program never prints file names, photo ids or marker contents.

### Show the result in Backup

This step is optional. On the test computer, add `--report-dir DIR` to the backup check. Use a private local folder outside the backup and web root. The command replaces `.ourdays-drill.json` there. It contains the time, outcome, mismatched categories and a digest of the completion record. It contains no photo IDs, file names or paths.

On a separate test computer, copy just this report back through a private channel, including after a failed check. Put it beside the running album database or in the service's [private report directory](../reference/settings.md). Allow only the service account to read or replace it. Open Backup again. The page shows the last recorded result, so check the date. If the command could not read the marker or write the report, a previous result may still be there.

Before copying, the command tests access and free space in the scratch folder and any report folder. Allow room for the files, database, private settings and 50 MiB of working space. If a folder is missing, full or unwritable, fix the folder and retry. The previous report stays in place. If the check is interrupted later, the result is **incomplete**. Run it again. A **failed** result means the check found missing files, damage or a mismatch.

A pass applies only to the exact backup tested. A newer backup needs another restore check. Old installations without a saved marker digest need a new backup first. An older unverified copy never receives a pass. If any count or visibility check fails, keep the original and the last working copy.

## What a mismatch means

Exit 3 means the copy opened but could not be verified against a versioned record. Compare the six counts independently and keep the source. Never treat this as a verified recovery. On a mismatch the program exits with code 1 and prints one fixed message. Nothing was changed in the backup.

| Message | Meaning |
|---|---|
| `Restore mismatch in <names>.` | The restored copy differs from the marker. The names are any of `stacks`, `answers`, `administrators`, `birthdays`, `totalPhotos`, `totalEvents`, `visible photos`, `hidden photos`. |
| `Missing backup counts.` | The marker has no `counts` object. |
| `Older backup. Supply --catalog with the verified original /assets/ path.` | The marker has no `version` and no `--catalog` was given. |
| `Incomplete backup version.` | A marker without `version` holds `archive`, `counts` or digests. |
| `Unsupported backup version or catalog override.` | `version` is not 2, or `--catalog` was given with a version 2 marker. |
| `Invalid archive mode.` | `archive.mode` is neither `files` nor `database`. |
| `Archive mode mismatch.` | The database says the first archive is in the database but the marker says files, or the other way round. |
| `Conflicting database archive record.` | Database mode with extra archive fields. |
| `Catalog digest mismatch.` / `Year file digest mismatch.` | A copied album file differs from its recorded digest. |
| `Missing or invalid catalog or year file.` | A catalog file is missing or malformed. |
| `Check failed. Verify the local port, settings, space and completed backup. See hosting/README.md.` | Any other failure: a digest of the database or family file differs, the marker has no `familySHA256`, a file is missing, the scratch space is short, the restored album did not start, or `--live-db` could not reach the album. |

### Check every photo file

File counts and byte totals can match after a file is damaged. For a full comparison, start the service with `OURDAYS_BACKUP_MEDIA_DIGESTS=1` and make a fresh backup. On each enabled run the service checks every selected file in `site/media`, `uploads/images`, `uploads/originals` and `uploads/music` against its source. Unresolved removals stop the full check. Protect the entire backup, including the marker. Anyone who can replace both media and marker could rewrite both.

Run the rehearsal with `--verify-media`. Before copying, the checker estimates extra reading time at 100 MiB/s from the recorded byte total including assets. Many small files or slower storage can take longer. If the backup lacks a digest list, the checker asks for a fresh backup and leaves the previous report intact. A different file, a missing entry or a renamed file fails verification. Only the private report records `mediaRequested` and only when requested. A regular check can still pass with same-size damage. Remove the setting and restart the service to end the extra backup work.

If the drill fails, keep the original and the last working backup untouched, check space, mount, port and revision, and run a new backup and the drill again when the album is idle. A matching byte count cannot detect every kind of media damage; open a sample original on the isolated album as well.

## Older backups without a version

A marker without `version` was written before counts and digests were recorded.

- The drill needs `--catalog` with the original catalog path, for example `/assets/book.json`. The person must know it from another source. Never guess it from a file name, size or date.
- The drill still checks the database and family file digests, integrity, file counts and byte totals. It does not compare counts or photo visibility. It prints the six counts and, on standard error, `Older backup. No saved counts or visibility checks. Verify both independently.`
- The person compares the counts and the visible and hidden photos with the original album before trusting the backup.

## Restore for real

### With one command

For a home album, into a new, empty album folder:

| Where | Command |
|---|---|
| Without Docker, from `album/` | `.venv/bin/python home_album.py --restore BACKUP` (add `--folder DIR` for another album folder than `OurDaysAlbum`) |
| With the [automatic start](../Home-service.md#restore-a-backup), instead of the usual installation | `python3 scripts/album-service.py install --restore BACKUP` |
| [In Docker](../reference/commands.md#albumcontainerpy-dockerfile-and-composeyaml), before the first `docker compose up` | `docker compose run --rm album --restore /data/backup` |

`BACKUP` is the backup folder chosen on the admin page, or `album-backup` inside it. The command:

1. stops when the album folder holds anything, and changes nothing;
2. copies the backup into the hidden folder `.restoring` of the new album, and checks the copy against the marker, like `restore_check.py`. It opens the copy once as an album and compares the counts and the visible and hidden photos. When the copy does not open, the message ends with the reason and the line of our code. It can hold a private path, so read it before you send it to us;
3. puts the photos in place and then, as the last step, the database. An album without a database does not start, so a stop at any moment leaves no half album. Run the same command again: it removes what the stopped one left, and begins anew;
4. says how many photos and events came back, and how to start the album. With the automatic start the album then starts by itself.

The new disk needs room for the whole backup. The backup is only read. **The restored album has no backup folder**, so it writes nothing into the old backup by itself. When everything looks right, choose the folder again on the admin page. It may be the same one: the album recognises its own backup and continues it.

After the start, administrators sign in with their old passwords. An album that used HTTPS needs `--https` again (`OURDAYS_HTTPS=1` in Docker) and gets a new certificate, which every device has to trust. If this computer has its own `config/family.json`, the album uses that file and not the settings of the backup; the command says so. The automatic start always takes the settings of the backup.

The command does not restore a [managed server](../../album/hosting/README.md) or a backup from before the marker had a version. For those, restore by hand.

### By hand

Restoring by hand is a copy from `album-backup/` into a new, empty private folder. The drill (`restore_check.py`) is not the restore. Never overlay a running database, reuse its WAL files, or edit `ALBUM-BACKUP.json`.

| In the backup | In the new album folder |
| --- | --- |
| `database/<name from ALBUM-BACKUP.json>` | `album.sqlite3` (managed server: `edits.sqlite3`) |
| `uploads/images`, `uploads/originals`, `uploads/video`, `uploads/music` (when present) | `uploads/images`, `uploads/originals`, `uploads/video`, `uploads/music` |
| `site/assets`, `site/media` | `web/assets`, `web/media` |
| `private/family.json` | a private folder outside the album; start with `--family` |

1. Stop the album and create a new, empty private folder. Rehearse first with `restore_check.py` (exit 0 confirms a verified version 2 copy; exit 3 on an older unversioned copy is unverified and needs independent count and visibility checks).
2. Copy every row in the table above from `album-backup/`: the database named in `ALBUM-BACKUP.json`, the upload folders (`uploads/images`, `uploads/originals`, `uploads/video` and `uploads/music` when present), both site folders (`site/assets` and `site/media` into `web/assets` and `web/media`, or into the site root on a managed server), and `private/family.json` to a separate private folder outside the album. A site or upload folder that the backup does not contain was empty, so skip it; the database and `private/family.json` must be there, and in a files-mode album `site/assets` must also be there.
3. Disconnect the backup destination before the first start so restored backup settings cannot write to it.
4. The first upload-enabled start consumes a marker in the restored database. The album ID stays the same and a new generation tells clients to check their receipts again. Older copies without a generation receive one at startup. A rehearsal runs in its own scratch directory and leaves the original and the backup unchanged.
   Start the album pointing `--folder` at the new folder and `--family` at the restored private `family.json`:
   - **Files mode** (`archive.mode` is `"files"` in `ALBUM-BACKUP.json`): pass `home_album.py --catalog PATH` using the recorded `archive.path` (managed server: pass that path to `refresh_static_frontend.frontend` with the restored site as `OUT`). Later restarts keep the catalog choice without `--catalog`.
   - **Database mode** (`archive.mode` is `"database"`): omit `--catalog` (managed server: use `/api/library`).
5. With no original installation available, compare the six counts (`restore_check.py --live-db`), check photo visibility, open a sample photo and a sample original download, and restore optional helpers if used. Only then reconnect the backup destination or configure an empty folder for a new backup.

Short setup-specific notes: [`album/SETUP.md`](../../album/SETUP.md#where-everything-is-kept) (home album) and [`album/hosting/README.md`](../../album/hosting/README.md#rehearse-a-restore-on-another-computer) (managed server).

## What can go wrong

| What the person sees | Why |
|---|---|
| "The backup folder is not connected" after plugging the disk back in | The marker is missing or the folder moved to the album's own disk. Reconnect, or save the folder again to begin a new backup. |
| `Check failed...` with no detail | The program hides details on purpose. See the table above. |
| Backup stalled | A network folder does not answer. Check the connection before restarting. |
| Held removals | Many files left the album at once. Check that this was intended, then use "Remove them from the backup too". |

## Limits

- A backup on the album's own disk does not protect against a failed disk. The admin page warns about it.
- Daily backups lose up to a day of changes.
- A disconnected source during staging leaves the previous copy intact. The final replacement of several files is incremental. A power loss or a destination failure during that step can still interrupt the copy. Keep a second verified backup.
- The drill covers saved answers, not the optional people models or whether an index can be reused.
- TLS keys are not backed up.
- A managed server needs `OURDAYS_BACKUP_FAMILY` before making a new copy. Keep old backups and settings separately if they predate this check.

## How to undo

A backup is a copy and changes nothing in the album. A removed file can be copied again only from an older backup. Clearing the folder on the admin page stops backups and keeps the files already there. The drill removes only its own scratch copy.

## Code and routes involved

- `Backup`, `check_archive_copy`, `same_file`, `tree` in `album/hosting/backup.py`; `recovery_record`, `backup_archive` in `album/hosting/shared_edits.py`.
- Routes: `GET /api/admin/backup` (status), `POST /api/admin/backup` (set or clear the folder), `POST /api/admin/backup/run` (back up now; body `removals`: true also removes held files). All need an administrator.
- `archive_choice`, `check_catalog`, `compare`, `visibility`, `rehearse`, `inspect_copy`, `totals` in `album/restore_check.py`.
- `restore`, `staged`, `must_be_empty`, `only_one` in `album/restore.py`, with `take_copy` and `try_copy` of `restore_check.py`.
- `home_album.build`, `select_catalog` and the `--catalog` option in `album/home_album.py`.
- Tests: `test_automatic_backup_and_private_rehearsal`, `test_record_comparison_names_only_failed_checks`, `test_catalog_must_be_inside_assets_and_all_years_must_match` in `album/test_home_album.py`; `album/test_restore_guide.py` (follows the restore table above in files and database modes); `album/test_restore.py` (the command); `BackupTests` in `album/test_backup.py`; `AfterRestoreTests` and `RestoreFromBackupTests` in `album/test_backup_restore.py`.

Related: [setup](setup.md), [commands](../reference/commands.md#albumrestore_checkpy), [settings](../reference/settings.md), [checks](../reference/checks.md).
