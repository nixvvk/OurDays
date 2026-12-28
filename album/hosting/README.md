# Our Days album service

The service uses `shared_edits.py` (the album's shared edits, the admin page, backups), `downloads.py` (photos and videos as files), `import_update.py` (private comparison and reversible name updates) and `uploads.py` (receiving, checking and publishing uploaded photos). They run on the home server as one process that listens on 127.0.0.1:8767, behind the web server that serves the pages. Python packages are listed in `requirements.txt`.

Before testing a branch, follow the [isolated demo guide](STAGING.md). Keep production on a reviewed main revision.
## Check the running version

Look at the bottom of the admin page or the `version` and `schema` fields of `/api/health`. A `-dev` suffix means a development build. Record the exact git revision separately. Stop edits and verify a restorable backup before updating. The service upgrades unnumbered databases at startup in one transaction. Step 1 establishes the original tables and step 2 adds admin and stack columns. Later launches skip completed steps. A newer database requires compatible code. Never lower `PRAGMA user_version` by hand. Keep the newer data intact if testing recovery in another directory.

## Running it on a home server

**Starting an album for your family:**
- For an **automatic background service** at sign-in or boot on macOS, Linux (`systemd --user`) or Windows (Task Scheduler) — including built-in HTTPS, custom certificates or a local reverse proxy (`--proxy-url`) — follow [`../../docs/Home-service.md`](../../docs/Home-service.md) (`python3 scripts/album-service.py install` on a fresh destination folder).
- For a **foreground manual run** from one terminal command, follow [`../SETUP.md`](../SETUP.md) (`album/setup_readers.py` + `home_album.py`).

For a **custom multi-directory Linux server** where an administrator manages nginx/caddy and a system-wide `systemd` unit by hand (`shared_edits.py` directly on `127.0.0.1:8767`), the examples below assume this layout:

- code in `/opt/family-album` with its own Python environment in `/opt/family-album/venv`;
- the built pages in `/srv/family-photos/current/`;
- the database and uploaded photos in `/var/lib/family-album/`;
- a dedicated account that owns only those folders, and a systemd unit that runs `shared_edits.py`;
- nginx or Caddy running on the **same host** and forwarding over loopback (`127.0.0.1` / `::1`) with `X-Forwarded-Proto: https` and a home-network `X-Real-IP` or `X-Forwarded-For` (forwarded headers from a non-loopback peer, such as a bridge-networked container or another LAN machine, are refused with `403`).

After an update, check the service: `curl -fsS http://127.0.0.1:8767/api/health` and `curl -fsS http://127.0.0.1:8767/api/uploads/status`. Expected health flags: `photoRemoval: true`, `eventRemoval: true`, `uploads: true`. Upload status should become `enabled: true, indexReady: true`. Back up the database before replacing the code.

The web server, the service unit, the firewall and system packages belong to whoever administers the home server. Code changes never touch them.

## Experimental features

**Standard installations (`album/setup_readers.py` and `scripts/album-service.py install`)** provision both local upload screening and the live online background face reader (`hosting/people_live.py`) automatically across macOS, Linux and Windows (64-bit CPython 3.12, 3.13 or 3.14) into `~/.ourdays-readers`, verifying every SHA-256 hash once during setup and running 100% offline afterwards. Check **Admin → Settings → Is everything ready?** to confirm **Documents**, **Privacy** and **Faces** report `done`.

On a `--manual-readers` or custom `shared_edits.py` installation without `ourdays-readers.json`, both sensitive-image screening and People suggestions start off and no models download automatically. Open **Album settings → Experimental tools** to see whether a face index is present and the screening worker files are installed (a file-presence check, separate from OCR and screenshot checks). On those manual hosts, set up [People](../recognition/README.md) (`OURDAYS_FACE_PYTHON` + `OURDAYS_FACE_MODELS`, or offline `recognition.build_index`) only at the household's request, or follow the manual screening procedure below while the service is stopped. Creating a `<data>/privacy` directory (or activating `setup_readers.py`) permanently records enforcement in `privacy_gate`: once activated, missing worker files hold new uploads for review rather than failing open.

## Restore or install local upload screening

On a standard `home_album.py` or `scripts/album-service.py` installation, simply rerun `.venv/bin/python setup_readers.py` (or `python3 scripts/album-service.py update`) to provision or repair the screening worker cross-platform (macOS, Linux or Windows, 64-bit CPython 3.12, 3.13 or 3.14); `setup_readers.py` precomputes fixed prompt vectors into `clip/prompts.f32` and the optional companion tables (`pets.f32`, `id_card.f32`, `outdoor.f32`, `private_scene.f32`, `bare.f32`, `bare_small.f32`) alongside `clip/vision_model.onnx` so runtime workers do not load the 254 MB text encoder.

Use the manual procedure below **only** for a custom managed server (`shared_edits.py` without `setup_readers.py`) placing `<data>/privacy` beside `edits.sqlite3`. This worker runs separately from the service and holds incoming private pictures for a signed-in administrator. A model can miss content or flag an ordinary photo; see [the review rules](../IMPORT.md#optional-local-privacy-check). Installing it does not scan the existing album.

**Before starting** ask the owner before obtaining packages or models. Review [NudeNet 3.4.2 on PyPI](https://pypi.org/project/nudenet/3.4.2/), the [CLIP export](https://huggingface.co/Xenova/clip-vit-base-patch32/tree/6b7c523703ae26e39be4b03774966f8571c7f523) and their licensing terms (`../../THIRD-PARTY-NOTICES.md`). The four downloaded runtime files occupy about 620 MB before dependencies (or `clip/vision_model.onnx` + precomputed `clip/prompts.f32` at runtime). Use 64-bit CPython 3.12, 3.13 or 3.14, venv and curl. Keep the environment and models outside the web root and inaccessible to uploaders.

Pause imports and stop the album using the host's normal service controls. Make a separate restorable backup of the album and database. Record the service and worker revisions together. The album database remembers that screening was enabled. A restored database with no worker will keep new uploads waiting. Rebuild the worker separately, even if the website and service are already restored.

From the reviewed checkout's `album/` directory, work as the account that runs the album. Set `data` to the actual directory **containing** the edits database. The example uses the managed layout above. The commands create a fresh worker and stop if a worker directory already exists. On replacement, with the service still stopped, move the previous directory intact to a private backup first. Keep the final venv path stable.

```sh
set -eu
umask 077
data=/var/lib/family-album
test -f "$data/edits.sqlite3"
worker="$data/privacy"
mkdir -m 700 "$worker"
mkdir -m 700 "$worker/clip"
install -m 600 privacy_worker.py "$worker/privacy_worker.py"
python3.12 -m venv "$worker/venv"
py="$worker/venv/bin/python"
"$py" -m pip install --only-binary=:all: nudenet==3.4.2 numpy==2.5.5 \
  opencv-python-headless==5.1.0.95 onnxruntime==1.32.0 tokenizers==0.23.3
"$py" -m pip check
base=https://huggingface.co/Xenova/clip-vit-base-patch32/resolve/6b7c523703ae26e39be4b03774966f8571c7f523
for file in onnx/text_model.onnx onnx/vision_model.onnx tokenizer.json
do
  curl -fsSL --proto '=https' --proto-redir '=https' --retry 2 \
    "$base/$file" -o "$worker/clip/${file##*/}"
done
"$py" -I -B "$worker/privacy_worker.py" --verify "$worker/clip"
"$py" -I -B "$worker/privacy_worker.py" --self-test "$worker/clip"
```

For offline recovery, install from a trusted local wheelhouse and copy the three pinned CLIP files from a private backup instead. The detector comes from the NudeNet wheel. The [worker](../privacy_worker.py) pins byte lengths and SHA-256 digests for the tokenizer, both full-precision ONNX exports and the packaged `320n.onnx`. It checks them before loading a model at every worker start. Keep a reviewed copy of the script with the backup. A web or service deployment alone does not update that copy. The worker needs no network access at runtime.

The worker sets `ORT_DISABLE_TELEMETRY=1` before importing ONNX Runtime and calls the runtime opt-out API. Use a fresh process. For older installed copies set this variable in the worker's launch environment before startup. See [Microsoft's telemetry controls](https://github.com/microsoft/onnxruntime/blob/main/docs/Privacy.md#disabling-telemetry). Keep runtime network restrictions in place.

**If either command fails**, keep imports paused. Check the directory, package versions, hashes and ownership. Restore the previous worker at its original path or rebuild from the reviewed sources. Never bless a mismatch by updating the expected digest to the file in hand. Never clear the enforcement record to get uploads moving.

**Before reopening imports** verify both commands as the service user. The second runs a gray JPEG and an invalid input. Use a disposable album to test that an unavailable worker and simulated holds prevent publication. Start the service, check `/api/health` and check that `/api/uploads/status` has `privacyGate` true. That field proves enforcement only. Check a synthetic upload on the disposable album before processing a real batch. If rolling back, match the service with its reviewed worker and rerun both checks. Do not start an older service without the gate against a screened album.

## Data and backups

Preserve `/var/lib/family-album/edits.sqlite3` and `/var/lib/family-album/uploads/`. The API stays on 127.0.0.1:8767. Static deployment to `/srv/family-photos/current/` does not touch shared edits or uploaded photos. Photo and event removal is reversible: the database stores `hiddenPhotos` and `deleted`. Whole events can be restored in the album UI. Hidden photos are returned only on the password-protected admin page (see below).

## Backup to a second folder

In **Backup**, enter the full path of a folder. The album keeps a second copy there, once a day and on "Back up now".

After 15 minutes without progress, **Backup stalled** appears in the dashboard and one item is counted in the admin inbox. Status reads stay local even when a network drive stops responding. The warning clears when progress resumes. The current run keeps its lock to prevent overlapping copies. Check the connection and the backup destination before considering a restart. The start time of the current attempt is held in memory. The last completed result remains available separately.

- **Where:** a folder on the computer that runs the album: another disk, a disk plugged into it, or a network folder that computer has connected. Nothing is sent to an outside service. The album writes only inside `album-backup/` in that folder, and refuses a folder inside its own data or one that holds an `album-backup/` it did not make.
- **What:** `database/` (the last 7 dated copies, each checked), `uploads/images/` (every uploaded photo, hidden ones too), `site/media/` and `site/assets/*.json` (the first archive), and a `README.txt` with the restore steps. The pages come from the project and are not copied.
- **How:** only new and changed files are copied; afterwards the backup is compared with the album. A photo deleted for good leaves the backup at the next run. When more than 20 files and more than 5% of a part are gone at once, they are kept and the admin page asks.
- **Privacy:** the copy holds every photo and the database with the administrators' password hashes. Choose a folder only the family can open. The folder is known to administrators only; no public address returns it, and the log records that it changed, never where it is.
- **Failures:** the admin page shows why the last run failed; a failed run is tried again after an hour. A warning shows when the folder is on the same disk as the album.
- **A folder that is not connected:** saving the folder puts a mark in it (`album-backup/ALBUM-BACKUP.json`), and every run looks for that mark and never makes one. So when a disk is unplugged or a network folder is not mounted, the run fails with “The backup folder is not connected” and writes nothing; it does not start a new backup in the empty place left behind, which would be on the album's own disk. The same happens when the folder was on another disk when it was saved and is on the album's disk now. When the disk is back the backup goes on by itself. To start a new backup in the same place on purpose, save the folder again on the admin page. On a network folder it is still worth making the bare mount point unwritable for the album user.
- **Restore** — Rehearse on a copy first. Use the database named by the completion marker, with its matching private settings and media. Older copies without these fields require a separately saved family file.
- **On this family's server:** the service may write only to `/var/lib/family-album` (`ProtectSystem=strict`). Before a folder can be used, the administrator connects the disk or network folder and adds it to `ReadWritePaths=` of the service unit. Until then the admin page answers "The album cannot write to this folder".

For a network drive, the service creates the SQLite snapshot beside the active database on local storage. Allow space for another database there. It checks integrity locally, copies and flushes the file to the destination and checks the copied digest before renaming it. The network folder only needs ordinary file operations. Keep the active album and restore scratch directory on local disks. A failed backup adds one item to the administrator inbox. Check Backup for the attempt time, reason and last successful run in that folder.

## Rehearse a restore on another computer

The quick start includes the active family file. For a managed installation set `OURDAYS_BACKUP_FAMILY` to the absolute path of the private `family.json` and restart the service before copying. A new copy requires these settings. Keep any older backup without an album identity and select a fresh folder on upgrade. See [the backup guide](../../docs/flows/backup-and-restore.md) for files to resend after a restore. The web copy omits homes. Save the original configuration, optional archive source list, service revision, private face index and worker setup separately on encrypted storage. The drill checks saved answers, not the optional model environment or the ability to reuse an index.

### Optional full media check

To check for damage that leaves file sizes unchanged, use both steps. Each is off by default.

1. For a fresh backup, set `OURDAYS_BACKUP_MEDIA_DIGESTS=1` in the album service environment and restart the service. Run **Back up now**. The service reads and compares every source and saved photo file, including unchanged and hidden photos. This increases disk traffic on every backup. Protect the previous copy and investigate any difference before trying a new destination.
2. On the rehearsal computer add `--verify-media` to the backup command below. The checker prints a rough extra time estimate before copying, then reads each restored photo file again. A missing list stops this mode. A mismatch fails the check. Standard output still holds counts only. The optional private report records `mediaRequested` for this mode.

To return to normal backups, remove the setting and restart. Omit the drill flag to check counts, membership and catalogs without hashing every picture.

### Rehearsal steps

To show the result on the admin page, add `--report-dir DIR` to the drill in step 3. Use a private local folder outside the backup and web root. Follow [Show the result in Backup](../../docs/flows/backup-and-restore.md#show-the-result-in-backup) to return the report to the album computer. For managed installations, set `OURDAYS_DRILL_DIR` to an absolute private directory outside the site if the database directory is unsuitable.

1. Pause uploads and edits. On a private volume **outside** the server, choose an empty folder accessible only to the household and the service. Keep the parent mount point unwritable when disconnected. Run **Back up now**. Wait for success with no pending removals or transfers. Leave the backup untouched during the drill.
2. On the host, in `album/` with the setup Python, run `.venv/bin/python restore_check.py --live-db "$HOME/OurDaysAlbum/album.sqlite3" --port 8770`. Use the actual database and loopback service port for managed installations. Keep the six counts privately. This reads the library totals and opens SQLite read-only.
3. On another trusted computer, use the same reviewed revision and [setup environment](../SETUP.md). Mount the backup read-only and choose an existing, private, unsynced scratch directory outside the backup. Allow room for the entire archive. From `album/` run `.venv/bin/python restore_check.py --backup "/path/to/album-backup" --scratch "/path/to/private-scratch"`. Windows uses `.venv\Scripts\python.exe` and Windows paths.
4. Use the archive choice in ALBUM-BACKUP.json. In files mode, rebuild both pages with archive.path. In database mode, keep the archive in the database and ignore stale catalog files. For an older record, supply the independently verified original path to the drill with --catalog /assets/book.json (example only). Never guess from a file name, size or date. If the path is unknown, stop. A completed legacy check prints counts and exits with code 3 (unverified).
5. The command checks the completion record, hashes of the database and settings, SQLite integrity, file counts and byte totals. It clears backup scheduling in the temporary copy, rebuilds pages, starts a loopback-only album on a spare port, reads the library and closes and removes the copy. A matching byte count cannot detect every kind of media corruption. After an interrupted check, remove only the temporary copy you created.
6. Version 2 compares visible photos, events, stacks, People answers, administrators and birthdays plus separate SHA-256 digests of the visible and hidden photo IDs. Only counts are printed on success. A mismatch names the failing checks and exits unsuccessfully. An older record still needs database and settings digests. With an explicit catalog the older drill can print counts, but you must independently compare both counts and visibility before recovery. Any difference, missing settings, incomplete uploads or failed check means the drill is incomplete. Keep the original and the last working backup intact. Check space, port, mount and release, then repeat when idle. Record only the date, revision, totals and result.

For real recovery, follow the full restore table and steps in [Backup and restore](../../docs/flows/backup-and-restore.md#restore-for-real). On a managed server, what differs from the standalone layout is: restore the marked database as `edits.sqlite3`, copy `site/assets` and `site/media` into the managed site root, pass `archive.path` (files mode) or `/api/library` (database mode) to `refresh_static_frontend.frontend` with the restored site as `OUT`, keep `OURDAYS_BACKUP_FAMILY` pointing at the restored private `family.json`, and rebuild optional helpers separately before reconnecting the backup destination.

## Admin page for hidden photos

`/admin.html` (English; Ukrainian at `/admin-uk.html`) lists every hidden photo by year and event. A signed-in administrator can return one photo or all hidden photos of an event to the album, delete an uploaded photo for good, or hide an archive photo for good. Each action, login and failed login is written to the `admin_log` table (IDs and times only). The API is `/api/admin/*` in `shared_edits.py`, behind the same nginx `/api/` proxy.

- **Administrators:** each signs in with a name and a password. They are kept in the `admins` table of the album database as PBKDF2-SHA256 hashes; passwords are never stored or logged. On the admin page an administrator changes their own password, adds another administrator or removes one (never the last); each of these asks for their current password again. The log says who did what.
- **Setting up the first administrator** (run on the server as the service user; the password is typed there and never passes through an assistant):
  `/opt/family-album/venv/bin/python /opt/family-album/shared_edits.py add-admin NAME`
  The running service sees it at once, no restart. The same command sets a new password for an existing name: that is the way back after a forgotten password. `list-admins` and `remove-admin NAME` are the other two commands; all take `--db FILE`.
  A new album started with `home_album.py` prints a one-time setup code for the admin page instead. For such an album, `.venv/bin/python home_album.py add-admin NAME` does the same, for a new administrator and after a forgotten password (`../SETUP.md`, "Day to day").
- **Shared setup password (older installations):** hashes, one per line, in `/etc/family-album/admin-password` (or the path in `FAMILY_ALBUM_ADMIN_PASSWORD_FILE`), made with `shared_edits.py hash-password`. It opens the page only while there are no named administrators; creating the first one on the page switches it off and signs everyone out. If every administrator is removed with `remove-admin`, it works again.
- **Sessions** last 12 hours and end on a service restart. Changing a password signs that administrator's other devices out.
- **Lockout is global:** five wrong passwords within 15 minutes, from any device, in the sign-in form or in a form that asks for the current password, lock sign-in for everyone until the oldest of them is 15 minutes old. Acceptable on the home network; a restart of the service also clears it.
- **Use HTTPS for the password:** over plain HTTP the password crosses the home network unencrypted. Once the HTTPS site is set up, open the page through the HTTPS address. The cookie gets `Secure` when a local loopback proxy (`127.0.0.1` / `::1`) sends `X-Forwarded-Proto: https` alongside a home-network `X-Real-IP` or `X-Forwarded-For` (proxies in a separate container network or on another LAN host cannot inject forwarded headers).
- **Public side:** hidden photos are left out of `/api/library/year/*`, and `/api/upload-media/*` answers 404 for them. Only their IDs stay in `hiddenPhotos` so the editor can save. A public save can hide photos but not unhide them (403).
- **Delete for good, uploaded photo:** the service removes it from its event, deletes its three JPEG files under `uploads/images/` and marks its upload record `deleted`. Not reversible; uploaded JPEGs are not in the nightly backup.
- **"Hide for good", archive photo:** the service never writes to the static site, and an update of the pages never touches `media/` or the album data, so there is no route yet to remove archive files. The photo stays hidden in every event permanently (no restore, a public save cannot unhide it), copies inside uploaded events are removed, and its ID is listed at `/api/admin/album-deletions` for a future server-side step to be designed with the administrator. Its files stay on the server until then.
- **The first archive in the database:** the album started from album files a computer built once (`assets/*.json`, named by the published page). `shared_edits.py archive-fold` copies those events into the service database (table `archive_events`, settings `archive.manifest` and `archive.folded`), every event and photo ID kept; from then on the service reads them there and no longer needs the album files. Without `--apply` it only checks: the album is computed both ways on a private copy of the database and must come out identical. With `--apply` it writes a copy of the database next to it first (`edits-before-archive-fold.sqlite3`), checks again after writing and takes the step back on any difference. `--undo` goes back to the album files while they are still there. The photos stay in the site's `media/` folder. The running service notices the change at its next request; no restart is needed.
- **Originals:** the file of every new upload is kept as it was received in `uploads/originals/<id>.<jpg|png|heic|webp>`, next to the three sizes the album shows. It may hold location and camera data, so no address serves it: only a download for printing reads it, and what it hands out is the picture at full size without any descriptive data (a plain JPEG is not recompressed; other formats are redrawn as JPEG). A duplicate, a refused file and a file that cannot be read leave no original. Deleting a photo for good erases its original; the backup holds originals and drops them the same way. Photos uploaded before this was deployed (December 2026) have no original and download as the album's 2000 px copy.
- **Removed photos cannot come back:** every photo deleted or hidden for good is recorded in the `removed_photos` table (upload file hash and pixel fingerprint, no image data). A new upload with the same file, the same pixels or a near-identical copy (re-saved or resized) gets status `removed`; it cannot be published, and `differentPhoto` does not override it. A set-aside photo that is deleted for good is recorded with its file hash only: it is often a copy, and its fingerprint would shut out the album's own photo.

### After installing this change

The new tables are created when the service starts. Then create the first administrator.

The nightly 03:30 job keeps 14 days of database copies. Uploaded photo files are not included in that database-only backup; the backup to a second folder (above) holds them, originals included. Use the existing server backup/restore procedures, not the legacy installer.

## Homes for the trip rule

A trip holds only photos taken on the trip; photos taken at home stay in the home event of their day. The service applies this when photos are published or moved into a trip, and lists existing offenders at `GET /api/uploads/trips/review`. The rule itself is described in `skills/album-organize-events/SKILL.md`.

For this the service must know where home is. Homes are deliberately absent from the web root, so they are stored once in the album database, from the family settings file on the maintainer's computer:

`/opt/family-album/venv/bin/python /opt/family-album/shared_edits.py homes-set - < config/family.json` (on the server)

Only `homes` and the `grouping` values `awayKm`, `bridgeKm` and `weeklyHomeGroups` are read; the command answers with the number of homes and never repeats where they are. It writes four rows of the `settings` table. The last two are for placing photos that an app imports (`../IMPORT.md`). Run it again when those settings change. A file with an empty `homes` list turns the rule off. `GET /api/uploads/status` tells whether the rule is on (`tripRule`), nothing more.

## Crops that keep faces

A photo cropped to a card or a tile is held at its "focus": the middle of its faces, stored as two numbers per photo (fractions of the picture from its left and top edge) in the `photo_focus` table and sent with the photo as `focus`. A photo without one leans to its upper part. Nothing about the photo files changes.

To store points, on the server as the album user (without `--apply` it only checks and counts):

`/opt/family-album/venv/bin/python /opt/family-album/shared_edits.py focus-add FILE --apply`

`FILE` holds one JSON object per line: `{"photo":"<photo id>","x":0.5,"y":0.2}`. A later line for the same photo replaces the earlier one. The command writes only to the `photo_focus` table and one line of the log. The points come from a face detector that runs on the home server and writes numbers only; photos never leave the server.

## "Needs review" list

Checks that run on the home server (document and intimate-photo detectors) do not hide anything. They queue photo IDs with a score, and an administrator decides on the admin page under "Needs review": hide, or keep in the album. A decided photo is not proposed again for the same kind of concern.

To queue proposals, on the server as the album user:

`/opt/family-album/venv/bin/python /opt/family-album/shared_edits.py review-add FILE --source NAME`

`FILE` holds one JSON object per line: `{"kind":"document","photo":"<photo id>","score":0.87}`. `kind` is `document` or `sensitive`; `score` is between 0 and 1. The command writes only to the `review_items` table of the album database (IDs, kinds, scores, times; never images or what a photo shows). If any line is malformed, nothing is added. A proposal for a photo that is not in the album is dropped when the list is next opened.

## Organize your album

The signed-in overview offers five tasks. There is no requirement to finish every possible review. The family list and backup settings remain available under Manage. Face tools require the optional local index described in [People setup](../recognition/README.md).

1. **Sort imports** compares incoming files with the visible album. See below for the difference between names on imports and face review. The privacy check also covers photos already in the album.
2. **Similar photos** places repetitive shots in expandable stacks. After ten decisions on uncertain groups, the browser asks the service to recalculate and pauses at a summary. Three full rounds complete guided setup. You may continue in batches of ten. Decisions about an individual event still teach the matcher without spending the guided budget. Unchecking a frame and confirming hides it.
3. **Confirm people** uses earlier face confirmations. The album suggests up to ten groups per round, with a stopping point after three rounds and up to two optional rounds.
4. **Event covers** offers alternatives for an event when another photo scores close to or above the current cover. It avoids suggesting multiple frames from one active stack. Pick a photo or keep the current cover. Skip spends no answer. After every five choices the page pauses. After three rounds, further comparisons are optional. Reload the album or TV to see a change. Stack covers control which frame appears inside an event.
5. **Find a relative** shows recurring faces without a suggested name. Select a group, check every face and use an existing name or add someone to Family. Adding someone and confirming their photos are separate steps. Follow-up rounds for one person can be resumed here at any time.

The event cover ranker uses the number of people tagged, landscape orientation, favourites and cached sharpness. Each explicit vote stores the event and chosen photo, the difference between its features and those of the alternatives, and the administrator who chose it. Votes adjust the order of future suggestions. The service never changes another event's cover in response. An administrator can undo their choice while it is still the latest vote. Hidden photos, removed events and inactive matches are excluded from suggestions. The workload limits say nothing about accuracy.

### Sort imports

Uploads in this list are private. Their names become album tags only when published. Only decisions in the People tools confirm individual faces. Check **Match library names** to add aliases. The upload page can handle missing capture dates.

- **Same picture** indicates a close copy. Setting it aside keeps the file on the server.
- **Another frame** is a similar shot taken within a minute of a visible photo. Add these behind the matching pictures to keep them in expandable stacks.
- **Similar photo in album** offers a visible comparison. If the original three candidates disappear, the list checks unresolved uploads against currently visible photo fingerprints. Fresh matches are for comparison only.
- **No visible match** means the checks could not show a comparison. Unindexed photos, edits and crops can still be duplicates.
- **Possible documents** require a separate check even when they match an existing photo. They cannot be swept into the bulk frame or copy actions.

Select a few photos, mark who appears in all of them and adjust names on each photo before confirming. The service uses date and place to pick an event or create a day of its own. Set aside leaves files outside the shared album. Undo reverses the most recent batch action. No action runs just by opening the list.

## "Similar frames" review

The admin page opens a wider review across all years. Within each live event the matcher compares visible photos with the same family tags and similar aspect ratios. It allows more visual variation within ten seconds and a closer match up to a minute apart. Every group shares a matching reference frame. All frames start selected to stay. Opening or refreshing the review only suggests groups. The administrator chooses which photos to hide, can defer a group and can undo the latest eligible decision.

The main and event pages share choices in `event_series_choices`. The wider review rechecks the visible remainder of the older main queue in `series` and preserves the event pilot decisions. Its in-memory cache holds candidate groups. Restarting the service rebuilds the queue from visible photos and saved decisions.

## Event title ownership

The family editor writes a literal title with `titleSource=person`. It discards any previous automatic wording. Changing notes, hidden photos or place alone leaves that choice untouched. If an older event lacks a marker, the suggestion writer accepts only an exact old place-and-dates title or the corresponding Family day or Family days title. A title in a legacy edit is protected. Ambiguous cases stay as written.

The internal `store_suggestion(db, event, suggestion, revision)` helper accepts a trusted suggestion from the local naming function. The caller must pass the current visible event and hold the transaction that validated the facts. The helper checks the event revision and ownership. It keeps one recipe in the edit record, plus the rendered English `title` and Ukrainian `titleUk` for display without re-evaluating the event on page loads. The client never supplies the recipe. A browser reading the public edit sees labels and ownership only. The TV can keep reading the English field.

There is no background rename or public suggestion endpoint. A later refresh tool must preview first, bind the operation to the exact snapshot and save an undo record in the same transaction. Changing the recipe format or switching off optional personal wording requires a controlled refresh of any affected titles.

## Languages and uploads

The website defaults to English and provides Ukrainian. The chosen language is remembered on the device. Source IDs, people tags, geography filter values and saved edits remain unchanged. Translate display labels without rewriting existing records.

An import app on a family member's computer sends photos through the routes in `../IMPORT.md`; the album then places them into events by itself and settles plain repeats.

Instructions for a family member's assistant: `/upload-guide.txt`. The helper `/agent_upload.py` runs on that person's device, uploads through HTTP(S), proposes events and publishes reviewed plans. It does not need SSH. It supports `--server https://album.local --ca-file /path/to/family-album-ca.crt`; certificate validation is always enabled.

## HTTPS

The service hands out the home certificate authority's PUBLIC certificate at `/api/tls/ca` once the administrator has set HTTPS up on the web server; device steps are in `/https-guide.txt`. The set-up scripts for the web server are not part of this repository yet.

### Preserve existing People answers across reader changes

The service records a private upright position for each new face decision in the same transaction. The saved ID identifies an answer independently of any detector row. These positions are sensitive. Protect the album database and its backups accordingly. The existing review tables remain authoritative. Nothing here starts a new worker or assigns a name.

To count existing answers before a migration, run the following from the album directory with its Python environment. Supply the actual database and the folder containing the served index page.

```sh
python hosting/shared_edits.py people-faces --db "$database" --webroot "$web"
```

This opens the album and current sidecar read-only. Compare the sum of placed, already accounted for and the four failure reasons with the distinct old faces in the decision and exclusion tables. A missing detection, photo mismatch, changed file or missing file is recorded without guessing a position. Investigate unexpected counts before proceeding. A changed timestamp alone can cause a refusal. The procedure reads dimensions and orientation from headers. Do not rebuild or replace the index during a migration.

Only after an owner-approved migration and a verified restorable backup, repeat the command with `--apply`. A single transaction adds links, including explicit unplaced reasons. Run the preview again and check that all answers are accounted for. The procedure leaves the current queue and answers in place. To stop here, leave the original index and service in use. No cutover is implied.
