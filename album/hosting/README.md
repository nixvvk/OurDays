# Our Days album service

Two Python files make the service: `shared_edits.py` (the album's shared edits, the admin page, backups, downloads) and `uploads.py` (receiving, checking and publishing uploaded photos). They run on the home server as one process that listens on 127.0.0.1:8767, behind the web server that serves the pages. Python packages are listed in `requirements.txt`.

## Running it on a home server

**Starting an album for your family:** follow [`../SETUP.md`](../SETUP.md). It uses `home_album.py`, which runs this service and hands out the pages from one command, for devices on the home network, over plain HTTP.

A lasting installation puts a web server with a certificate in front of the service. There is no install script for that yet. The layout the examples below assume is:

- code in `/opt/family-album` with its own Python environment in `/opt/family-album/venv`;
- the built pages in `/srv/family-photos/current/`;
- the database and uploaded photos in `/var/lib/family-album/`;
- a dedicated account that owns only those folders, and a systemd unit that runs `shared_edits.py`.

After an update, check the service: `curl -fsS http://127.0.0.1:8767/api/health` and `curl -fsS http://127.0.0.1:8767/api/uploads/status`. Expected health flags: `photoRemoval: true`, `eventRemoval: true`, `uploads: true`. Upload status should become `enabled: true, indexReady: true`. Back up the database before replacing the code.

The web server, the service unit, the firewall and system packages belong to whoever administers the home server. Code changes never touch them.

## Data and backups

Preserve `/var/lib/family-album/edits.sqlite3` and `/var/lib/family-album/uploads/`. The API stays on 127.0.0.1:8767. Static deployment to `/srv/family-photos/current/` does not touch shared edits or uploaded photos. Photo and event removal is reversible: the database stores `hiddenPhotos` and `deleted`. Whole events can be restored in the album UI. Hidden photos are returned only on the password-protected admin page (see below).

## Backup to a second folder

The admin page has a **Backup** section: an administrator types the full path of a folder, and the album keeps a second copy of itself there, once a day and on "Back up now".

- **Where:** a folder on the computer that runs the album: another disk, a disk plugged into it, or a network folder that computer has connected. Nothing is sent to an outside service. The album writes only inside `album-backup/` in that folder, and refuses a folder inside its own data or one that holds an `album-backup/` it did not make.
- **What:** `database/` (the last 7 dated copies, each checked), `uploads/images/` (every uploaded photo, hidden ones too), `site/media/` and `site/assets/*.json` (the first archive), and a `README.txt` with the restore steps. The pages come from the project and are not copied.
- **How:** only new and changed files are copied; afterwards the backup is compared with the album. A photo deleted for good leaves the backup at the next run. When more than 20 files and more than 5% of a part are gone at once, they are kept and the admin page asks.
- **Privacy:** the copy holds every photo and the database with the administrators' password hashes. Choose a folder only the family can open. The folder is known to administrators only; no public address returns it, and the log records that it changed, never where it is.
- **Failures:** the admin page shows why the last run failed; a failed run is tried again after an hour. A warning shows when the folder is on the same disk as the album.
- **A folder that is not connected:** saving the folder puts a mark in it (`album-backup/ALBUM-BACKUP.json`), and every run looks for that mark and never makes one. So when a disk is unplugged or a network folder is not mounted, the run fails with “The backup folder is not connected” and writes nothing; it does not start a new backup in the empty place left behind, which would be on the album's own disk. The same happens when the folder was on another disk when it was saved and is on the album's disk now. When the disk is back the backup goes on by itself. To start a new backup in the same place on purpose, save the folder again on the admin page. On a network folder it is still worth making the bare mount point unwritable for the album user.
- **Restore:** stop the service; copy the newest `database/edits-*.sqlite3` to `/var/lib/family-album/edits.sqlite3`; copy `uploads/images/` and `uploads/originals/` to `/var/lib/family-album/uploads/`; copy `site/media/` and `site/assets/` into the site folder; start the service. A test restores an album this way and compares it with the original.
- **On this family's server:** the service may write only to `/var/lib/family-album` (`ProtectSystem=strict`). Before a folder can be used, the administrator connects the disk or network folder and adds it to `ReadWritePaths=` of the service unit. Until then the admin page answers "The album cannot write to this folder".

## Admin page for hidden photos

`/admin.html` (English; Ukrainian at `/admin-uk.html`) lists every hidden photo by year and event. A signed-in administrator can return one photo or all hidden photos of an event to the album, delete an uploaded photo for good, or hide an archive photo for good. Each action, login and failed login is written to the `admin_log` table (IDs and times only). The API is `/api/admin/*` in `shared_edits.py`, behind the same nginx `/api/` proxy.

- **Administrators:** each signs in with a name and a password. They are kept in the `admins` table of the album database as PBKDF2-SHA256 hashes; passwords are never stored or logged. On the admin page an administrator changes their own password, adds another administrator or removes one (never the last); each of these asks for their current password again. The log says who did what.
- **Setting up the first administrator** (run on the server as the service user; the password is typed there and never passes through an assistant):
  `/opt/family-album/venv/bin/python /opt/family-album/shared_edits.py add-admin NAME`
  The running service sees it at once, no restart. The same command sets a new password for an existing name: that is the way back after a forgotten password. `list-admins` and `remove-admin NAME` are the other two commands; all take `--db FILE`.
  An album started with `home_album.py`: `.venv/bin/python home_album.py add-admin NAME` does the same, for a new administrator and after a forgotten password (`../SETUP.md`, "Day to day").
- **Shared setup password (older installations):** hashes, one per line, in `/etc/family-album/admin-password` (or the path in `FAMILY_ALBUM_ADMIN_PASSWORD_FILE`), made with `shared_edits.py hash-password`. It opens the page only while there are no named administrators; creating the first one on the page switches it off and signs everyone out. If every administrator is removed with `remove-admin`, it works again.
- **Sessions** last 12 hours and end on a service restart. Changing a password signs that administrator's other devices out.
- **Lockout is global:** five wrong passwords within 15 minutes, from any device, in the sign-in form or in a form that asks for the current password, lock sign-in for everyone until the oldest of them is 15 minutes old. Acceptable on the home network; a restart of the service also clears it.
- **Use HTTPS for the password:** over plain HTTP the password crosses the home network unencrypted. Once the HTTPS site is set up, open the page through the HTTPS address. The cookie gets `Secure` when nginx sends `X-Forwarded-Proto: https`.
- **Public side:** hidden photos are left out of `/api/library/year/*`, and `/api/upload-media/*` answers 404 for them. Only their IDs stay in `hiddenPhotos` so the editor can save. A public save can hide photos but not unhide them (403).
- **Delete for good, uploaded photo:** the service removes it from its event, deletes its three JPEG files under `uploads/images/` and marks its upload record `deleted`. Not reversible; uploaded JPEGs are not in the nightly backup.
- **"Hide for good", archive photo:** the service never writes to the static site, and an update of the pages never touches `media/` or the album data, so there is no route yet to remove archive files. The photo stays hidden in every event permanently (no restore, a public save cannot unhide it), copies inside uploaded events are removed, and its ID is listed at `/api/admin/album-deletions` for a future server-side step to be designed with the administrator. Its files stay on the server until then.
- **The first archive in the database:** the album started from album files a computer built once (`assets/*.json`, named by the published page). `shared_edits.py archive-fold` copies those events into the service database (table `archive_events`, settings `archive.manifest` and `archive.folded`), every event and photo ID kept; from then on the service reads them there and no longer needs the album files. Without `--apply` it only checks: the album is computed both ways on a private copy of the database and must come out identical. With `--apply` it writes a copy of the database next to it first (`edits-before-archive-fold.sqlite3`), checks again after writing and takes the step back on any difference. `--undo` goes back to the album files while they are still there. The photos stay in the site's `media/` folder. The running service notices the change at its next request; no restart is needed.
- **Originals:** the file of every new upload is kept as it was received in `uploads/originals/<id>.<jpg|png|heic|webp>`, next to the three sizes the album shows. It may hold location and camera data, so no address serves it: only a download for printing reads it, and what it hands out is the picture at full size without any descriptive data (a plain JPEG is not recompressed; other formats are redrawn as JPEG). A duplicate, a refused file and a file that cannot be read leave no original. Deleting a photo for good erases its original; the backup holds originals and drops them the same way. Photos uploaded before this was deployed (December 2026) have no original and download as the album's 2000 px copy.
- **Removed photos cannot come back:** every photo deleted or hidden for good is recorded in the `removed_photos` table (upload file hash and pixel fingerprint, no image data). A new upload with the same file, the same pixels or a near-identical copy (re-saved or resized) gets status `removed`; it cannot be published, and `differentPhoto` does not override it.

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

## "Waiting for you" and "Held at upload"

The top of the admin page lists what waits for an administrator: open "Needs review" proposals and uploads that were held back when they were checked ("looks like a photo that is already here" or "looks like a document") and that nobody decided since. `GET /api/admin/session` gives the same total as `waiting` to a signed-in administrator; the album page shows it as a mark on the admin link. Nobody else gets the number.

"Held at upload" sorts the held uploads into three groups, from the look-alikes the upload check stored for each of them:

- **The same picture is already in the album** (shown or hidden): "Set them aside" marks them `dismissed`. Nothing in the album changes and the files stay on the server. The same file uploaded again is skipped as a duplicate.
- **Another frame of a moment the album shows** (taken within a minute of a visible album photo it resembles): "Add them behind their photos" puts each frame into that photo's event, behind that photo as a stack, with that photo's people, place and country. The album keeps showing the same photo. A frame whose look-alike sits in a group the family already decided is not added this way, and a frame that matches a picture deleted for good is refused.
- **To decide one by one** (everything else): the administrator ticks who is in the photo and adds it, or sets it aside. The photo goes to the event of its day and place; when there is none, or the trip rule refuses it, it gets a day event of its own.

Nothing here runs by itself and nothing is erased. "Undo this step" takes back the last group step: added frames leave the album and wait again (a frame somebody hid since stays where it is), and photos set aside wait again. Every step is one line in the activity log. The sorting is remembered until uploads, hidden photos, stacks or series decisions change.

## "Similar frames" review

The admin page opens a wider review across all years. Within each live event the matcher compares visible photos with the same family tags and similar aspect ratios. It allows more visual variation within ten seconds and a closer match up to a minute apart. Every group shares a matching reference frame. All frames start selected to stay. Opening or refreshing the review only suggests groups. The administrator chooses which photos to hide, can defer a group and can undo the latest eligible decision.

The main and event pages share choices in `event_series_choices`. The wider review rechecks the visible remainder of the older main queue in `series` and preserves the event pilot decisions. Its in-memory cache holds candidate groups. Restarting the service rebuilds the queue from visible photos and saved decisions.

## Languages and uploads

The website defaults to English and provides Ukrainian. The chosen language is remembered on the device. Source IDs, people tags, geography filter values and saved edits remain unchanged. Translate display labels without rewriting existing records.

An import app on a family member's computer sends photos through the routes in `../IMPORT.md`; the album then places them into events by itself and settles plain repeats.

Instructions for a family member's assistant: `/upload-guide.txt`. The helper `/agent_upload.py` runs on that person's device, uploads through HTTP(S), proposes events and publishes reviewed plans. It does not need SSH. It supports `--server https://album.local --ca-file /path/to/family-album-ca.crt`; certificate validation is always enabled.

## HTTPS

The service hands out the home certificate authority's PUBLIC certificate at `/api/tls/ca` once the administrator has set HTTPS up on the web server; device steps are in `/https-guide.txt`. The set-up scripts for the web server are not part of this repository yet.
