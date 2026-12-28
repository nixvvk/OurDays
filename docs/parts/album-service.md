---
title: The album service
summary: What the album service is responsible for, how it handles a request, how it merges the first archive with uploads and edits, and how it protects family photos.
type: part
audience: [family, developer, agent]
sources: [album/hosting/shared_edits.py, album/hosting/admin_routes.py, album/hosting/versions.py, album/hosting/edit_rules.py, album/hosting/family_rules.py, album/hosting/store.py, album/hosting/admin_log.py, album/hosting/accounts.py, album/hosting/archive.py, album/hosting/people_review.py, album/hosting/face_positions.py, album/hosting/admin_cookies.py, album/hosting/backup.py, album/hosting/video_backup.py, album/hosting/database.py, album/hosting/uploads.py, album/hosting/photo_prints.py, album/hosting/trip_rules.py, album/hosting/upload_hints.py, album/hosting/scenes.py, album/hosting/known.py, album/hosting/videos.py, album/hosting/video_copies.py, album/hosting/video_frames.py, album/hosting/video_review.py, album/hosting/video_names.py, album/hosting/video_groups.py, album/hosting/video_album.py, album/hosting/video_places.py, album/hosting/video_twins.py, album/hosting/ranges.py, album/hosting/stills.py, album/hosting/error_log.py, album/hosting/setup_code.py, album/hosting/sign_ins.py, album/hosting/import_update.py, album/hosting/README.md, album/IMPORT.md, album/home_album.py, album/local_album.py, album/AGENTS.md, album/test_admin.py, album/test_admin_cookies.py, album/test_admin_pages.py, album/test_admin_highlights.py, album/test_admin_db.py, album/test_uploads.py, album/test_shared_edits.py, album/test_import.py, scripts/home_service/native.py, scripts/check-proxy-and-headless.py]
verified: bdb664e
---

# The album service

The album service is one Python process that holds everything the family changes: edits to events, uploaded photos, favourites, administrators, backups and decisions. It answers the album pages, the upload page, import apps, the admin page and the TV view through an HTTP API on the home network.

The service uses `album/hosting/shared_edits.py` (edits, admin, the HTTP handler), `album/hosting/downloads.py` (photos and videos as files), `album/hosting/backup.py` (the backup), `album/hosting/import_update.py` (private comparison and reversible name updates) and `album/hosting/uploads.py` (receiving, checking and publishing uploaded photos). The routes are listed in [the HTTP API](../reference/http-api.md). The tables are listed in [the data model](../reference/data-model.md).

## Choosing the family address

- On either launcher, `--proxy-url https://photos.example.org` binds only loopback HTTP. The independent backend `--port` defaults to 8770. Only a proxy on that machine may forward requests. Preserve Host, overwrite X-Forwarded-Proto with https and X-Forwarded-For with one home client IP. Strip Forwarded. Strip X-Real-IP or set it to the same IP. The proxy must restrict clients to the home network too. A successful local health check still needs a second device to check the proxy.
- For direct HTTPS use `--https --address https://photos.example.org:8770 --cert-file fullchain.pem --key-file private.pem`. Add `--lan` on the service installer. Keep the key readable only by the service account and both files outside the album. Restart after renewing both files. Local probes verify the configured name against the supplied certificate over loopback. Check the complete chain and device trust from a separate device.
- An omitted HTTPS port means 443. For the unprivileged installer choose the proxy or an explicit high port. Direct `--port` must agree with the URL. A proxy and direct HTTPS are mutually exclusive.
- The explicit origin becomes `server.url` and its authority becomes `server.host`. List any additional trusted names in `server.otherHosts` without ports. They do not redirect, allow other proxy machines or add names to a certificate. An implicit local address keeps the old host as a local alias.
- With `--proxy-url`, both `home_album.py` and `scripts/album-service.py` print that family HTTPS origin for browsers and import apps (not `127.0.0.1`).

### Reverse proxy examples (nginx and Caddy)

Start the album with `--proxy-url https://photos.example.org` (or move an existing loopback service with `python3 scripts/album-service.py update --proxy-url https://photos.example.org`). The backend listens on IPv4 loopback (`127.0.0.1:8770` by default). Forward to `127.0.0.1` explicitly — not `localhost`, which can resolve to `::1` — and restrict clients to your home network at the proxy as well.

`album/home_album.py` (`proxy_request`) requires a single home-network `X-Forwarded-For` value (overwrite, do not append), `X-Forwarded-Proto: https`, matching `Host`, and no `Forwarded` header. Photo uploads accept up to 40 MiB per file (`MAX_FILE` in `album/hosting/uploads.py`; videos are sent in 8 MiB pieces per `CHUNK` in `album/hosting/videos.py`), so allow at least `45m` in nginx. Both examples below are extracted from this page and tested against live nginx and Caddy in [`proxy-and-headless.yml`](../../.github/workflows/proxy-and-headless.yml) (`scripts/check-proxy-and-headless.py`).

**nginx** (replace `photos.example.org` and the certificate paths with your own; test with `nginx -t` before reloading):

```nginx
server {
    listen 443 ssl;
    listen [::]:443 ssl;
    server_name photos.example.org;

    ssl_certificate     /path/to/fullchain.pem;
    ssl_certificate_key /path/to/privkey.pem;

    # Allow only this computer and your home network (replace with your
    # router's private RFC 1918 / ULA subnet, within 10/8, 172.16/12, 192.168/16 or fc00::/7).
    allow 127.0.0.1;
    allow ::1;
    allow <YOUR-LAN-SUBNET>;
    allow fe80::/10;
    deny all;

    client_max_body_size 45m;

    location / {
        proxy_pass http://127.0.0.1:8770;
        proxy_http_version 1.1;
        proxy_set_header Host $http_host;
        proxy_set_header X-Forwarded-Proto https;
        proxy_set_header X-Forwarded-For $remote_addr;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-Host "";
        proxy_set_header Forwarded "";
    }
}
```

**Caddy** (use an existing certificate so port 80 does not need to open to the internet; Caddy keeps the incoming `Host` header including any non-443 port by default, and overwrites forwarding headers with `header_up`):

```caddy
photos.example.org {
    tls /path/to/fullchain.pem /path/to/privkey.pem

    @outside not remote_ip private_ranges
    abort @outside

    reverse_proxy 127.0.0.1:8770 {
        header_up X-Forwarded-Proto https
        header_up X-Forwarded-For {remote_host}
        header_up -X-Real-IP
        header_up -X-Forwarded-Host
        header_up -Forwarded
    }
}
```

### Home-network firewall

Allow only your home network subnet to reach the album port — `8770/tcp` for direct `--lan --https`, or `443/tcp` when nginx or Caddy fronts it. Never forward the port from your router to the internet.

| System | Allow from your home network (replace `<YOUR-LAN-SUBNET>` with your router's private subnet, e.g. your `/24` inside `192.168/16`, `10/8` or `172.16/12`) |
| --- | --- |
| Ubuntu / Debian (`ufw`) | `sudo ufw allow from <YOUR-LAN-SUBNET> to any port 8770 proto tcp` (or port `443` behind a local proxy) |
| Fedora / RHEL (`firewalld`) | `sudo firewall-cmd --permanent --add-rich-rule='rule family="ipv4" source address="<YOUR-LAN-SUBNET>" port port="8770" protocol="tcp" accept'` then `sudo firewall-cmd --reload` |
| macOS | Click **Allow** when the firewall asks about incoming connections for Python (or nginx/Caddy) |
| Windows | Allow Python on **Private networks** only when Windows Defender Firewall asks (not Public networks) |

On Linux, a code for an import app also needs the port `8780/tcp` from your home network: repeat the line with that number. On macOS and Windows the permission for Python should cover both ports. We have not tried this with two computers yet.

### Dedicated headless Linux account

To run the automatic service under its own non-login Linux account (without a desktop session):

1. Create a regular user account that owns only the checkout, `~/.ourdays-service`, `~/.ourdays-readers`, and the album folder.
2. As an administrator, enable lingering for that account once so systemd starts its user service manager (`/run/user/<uid>/bus`) at boot: `sudo loginctl enable-linger ALBUMUSER`.
3. Switch to that account and run `python3 scripts/album-service.py install --boot ...` (add `--admin NAME --password-stdin` to supply the first administrator password from a pipe without waiting at the terminal). `scripts/home_service/native.py` sets `XDG_RUNTIME_DIR` and `DBUS_SESSION_BUS_ADDRESS` from `/run/user/<uid>` automatically when invoking `systemctl --user`.

## What it does

- Stores shared edits to events (title, place, notes, hidden photos, removal) with a version number, so two editors cannot overwrite each other.
- On worker startup, clears unfinished transfers older than a day from the private receiving folder. Files waiting to be processed or retried stay in place. Opening a database for an offline check skips cleanup.
- Receives photos from the upload page and from import apps. It checks each file, makes clean copies, keeps the original, finds look-alikes and holds back documents and screenshots.
- Places photos into events, by the day and place of each photo, and keeps the trip rule: a trip holds only photos taken on the trip.
- Merges the first archive, the uploaded events and the saved edits into the one album the pages see. It leaves hidden photos and removed events out of everything public.
- Gives administrators a password-protected side: return hidden photos, delete for good, decide held uploads and look-alike photos, manage family members, administrators and settings.
- Keeps hearts on photos, prepares downloads for printing, and makes a second copy of the album in a folder the family chose.
- Hands out the album's public settings (name, caption, members) to every page.

## What it does not do

- It does not serve the pages. `local_album.py` and `home_album.py` add that for a single computer. A lasting installation can serve HTTPS directly or sit behind a reverse proxy on the same machine.
- It does not build the first archive. A separate build made it once, and the service only reads it.
- It does not recognise faces. The recognition worker in `album/recognition` makes the face index. The service reads it and stores the decisions of administrators.
- It does not send anything outside the home. There is no cloud service, no analytics and no outside call.
- It does not sign family members in. Only administrators sign in. Everyone else on the home network is trusted.
- It does not write to the site folder or to the photos of the first archive.
- It does not limit the number of requests. The only limit is on wrong passwords.

## How it works

### The process and its objects

`serve()` builds one `ThreadingHTTPServer` (one thread per request) and attaches these objects to it.

| Object | Class | File | Role |
|---|---|---|---|
| `server.store` | `Store` | `store.py` | The database: edits with versions, settings, review proposals, focus points, the catalog of the first archive. Upgrades the schema at start. |
| `server.uploads` | `UploadStore` | `uploads.py` | Uploaded files, their checks, events made by uploads, the merge of everything into events. Runs the background worker. Present only when started with uploads. |
| `server.admin.journal` | `AdminLog` | `admin_log.py` | Who acts in this thread, and the log of the admin page. `Admin.log` and `Admin.actor` are the same two things under their old names. |
| `server.admin.accounts` | `Accounts` | `accounts.py` | Administrators, their passwords and who is signed in. |
| `server.admin` | `Admin` | `shared_edits.py` | Everything behind `/api/admin/`, and favourites and downloads. |
| `admin.people` | `PeopleReview` | `people_review.py` | The review of faces: suggestions, rounds and checks, built from the face index and the saved answers. |
| `server.backup` | `Backup` | `backup.py` | The second copy of the album, its settings and its daily run. |
| `uploads.screening` | `PrivacyGate` | `uploads.py` | A child process that checks each upload for private content. Present when `OURDAYS_PRIVACY_DIR` (from `setup_readers.py`) or the folder `privacy/` is configured. |
| the request | `Handler` | `shared_edits.py` | Routes, Host and Origin checks, sign-in cookie, JSON replies. For the admin page the table in `admin_routes.py` says who may ask an address, how large the request may be and which function answers. |

Other functions of note: `archive_key` and `archive_load` (where the first archive is read from), `archive_fold` (move it into the database), `print_copy` (a photo without descriptive data), `migrate_faces` (count or save face positions), `hash_password` and `check_password` (PBKDF2-SHA256, 600,000 rounds), `family_hosts` (the names the album answers to).

### Request lifecycle

1. The handler thread reads the request line and headers.
2. `allowed()` checks `Host` and `Origin`. The wrapper in `home_album.py` first checks that the caller's address is a home-network address.
3. Routing by method and path (see [the HTTP API](../reference/http-api.md)):
   - `/api/admin/*`: the caller's address is checked again (`from_lan`). The cookie is read, and the administrator's name is put in a thread-local (`admin.actor`) so the log lines carry it. Unsigned callers get `401`, except on the three sign-in routes.
   - upload and import routes: handed to `upload_request`.
   - other public routes: handled in `do_GET` and `do_POST`.
4. A `POST` body is read only after its `Content-Type` and `Content-Length` pass. A body over the route's limit is refused before it is read. A file upload is streamed to disk in 1 MB pieces.
5. The route calls the `Store`, `UploadStore` or `Admin` method. Each method opens its own short database connection.
6. Errors map to status codes by exception type: `LookupError` is 404, `ValueError` and `TypeError` are 400, `PermissionError` is 403, `FileExistsError` is 409 (a change made by someone else), `TimeoutError` is 429, `RuntimeError` is 503. Anything else is 500 (503 when a page only reads) with a generic sentence, and a line in the server log.
7. The reply is JSON with `Cache-Control: no-store`, or a JPEG, a zip, a script or a certificate.

### How a file becomes a photo in an event

1. `receive` writes the bytes to `uploads/raw/<id>`, takes their SHA-256 and adds an `upload_files` row with status `queued`. It answers `202` at once.
2. The background worker claims the oldest `queued` row (`process_one`) and sets `processing`.
3. It refuses at once a file whose hash matches a photo deleted for good (`removed`) or a file received before (`duplicate`).
4. It opens the image. Only JPEG, MPO, PNG, HEIC and WebP are read. Animated images and images over 60 million pixels are refused (`error`). It reads time, place and tagged names from the file. An import app's time and place fill only what the file lacks.
5. It makes three clean JPEGs (2000, 800 and 400 px) with no EXIF, profile or comment, and a small fingerprint.
6. It reads the text in the picture with Tesseract. A screenshot marker, a phone screen shape or document words mark it `document`.
7. It compares the fingerprint with the photos of the archive and with other uploads. The same pixels as a known photo is `duplicate`. A copy of a deleted photo is `removed`. Other look-alikes make it `similar`.
8. With the privacy check on, the picture goes to the child process. The answer can add a hold (`document`, `similar`) and is stored as `privacy`. With the check on, a photo is `ready` only when the check cleared it and it has a capture date.
9. The original is moved to `uploads/originals/<id>.<type>` for `ready`, `document` and `similar` files. Every other file is erased. If this result cannot be saved, for example on a full disk, `release_unsaved` puts the photo back to `queued` as soon as the database accepts writes, and other photos go on meanwhile. The waits are 5, 10, 20 and 40 seconds. After the fifth failed try the photo becomes `error`, its received file is kept, and sending it again continues from there.
10. A person (the upload page) or an import app (`finish`) publishes `ready` files. `publish` checks the people, the dates, the trip rule and the removed list again, writes the events into `upload_events` and sets the files `published`, in one transaction.

Held files (`similar`, `document`) wait on the admin page. An administrator adds them, sets them aside, or stacks frames behind the photo they repeat. Each step can be undone.

### Where a new photo goes

`UploadStore.auto_groups` places photos for an import app, by the rules in IMPORT.md ("What the album does at finish"). In short:

- Classify each located photo using the home for its capture date. At or inside the configured radius, it belongs with nearby everyday photos or in the home week (day if weekly grouping is off).
- A single photo beyond the radius starts a trip. Separate same-day stops more than 35 km apart. Use the existing bridge distance across one empty day.
- Camera evidence can place an unlocated frame without adding a pin. Single-photo trips await confirmation before appearing on the main feed or TV. A face or a matching date never puts a photo without coordinates into a trip. Keep uncertain frames separate on travel dates. Manual additions to a GPS-backed trip need confirmation when there is no location.
- Without a dated home, use an existing nearby event or start an ordinary event.

Homes come from the `settings` table (`grouping.homes`). No route returns them. The upload page asks a person to choose the events, with a proposal from `plan`.

### How the album is merged

The album that pages see is computed on each request from three sources. Nothing is copied.

1. **The first archive.** `archive_key` says where it is read from: the database when `archive.folded` is set (`archive_events` and `archive.manifest`), else the JSON file that `index.html` names in `data-album-url`. `load_base` reads it again when that key changes. A change also clears `index_ready`, and the worker fingerprints the archive's photos again. A picture that cannot be read is left out and counted in `index_skipped`, which administrators see in the readiness list. When more than 5 pictures and more than 1 in 20 cannot be read, the folder itself is probably missing, so uploads keep waiting (`index_held`), the readiness list says so, and the worker looks again every minute. Until it is done no upload is checked, and publishing is refused ("The existing album index is still being prepared").
2. **Uploaded events.** `UploadStore.events` starts from the archive events by id, then reads every `upload_events` row. A row with the id of an archive event adds its photos to that event (sorted by date; hidden lists joined; `start` and `end` widened). Any other row is a new event. A country missing from a photo is filled from its place.
3. **Saved edits.** `Store.all` reads `edits`. For each event that exists, a saved title (and its Ukrainian automatic title), `deleted` and `hiddenPhotos` replace what the event had. The hidden list the upload row carries stays in force next to the edit. Only the admin page takes a photo out of both.
4. **Covers.** `Store.events` replaces an event's `cover` with the one chosen on the admin page.
5. **Public year.** `Admin.public_year` removes every hidden photo and every photo deleted for good, adds `focus` points and `stacks`, and adds the names an administrator confirmed on faces (`confirmed_names`) at read time. It never changes the stored photo. `catalog` counts only what is left.
6. **Redirects.** An old event id that the archive redirects is mapped to its new id on save.

A photo deleted for good is listed in `admin_purged` and stays hidden wherever it exists, whatever a page sends.

### Background work

| Task | Thread | When |
|---|---|---|
| Fingerprint the archive, check queued uploads | `UploadStore.worker`, one daemon thread | From start. It wakes when a file arrives or the archive changes, and every 3 seconds. A row left `processing` by a stopped service goes back to `queued` at start. |
| Compare an upload with the others | the worker | Inside `process_one` |
| Resume face processing after a concurrent publication | `hosting/processing.py` | An album revision change during a face read or index swap discards the stale result and pauses face work for 60 seconds. Other stages can run. |
| Private content check | child process of `PrivacyGate` | One image at a time, 30 seconds at most (120 for the first one, while the models load), then it is killed and the file is held as "unavailable" |
| Text recognition | a `tesseract` process | 300 seconds at most per file |
| All-years compaction of similar photos | `Admin.scene_worker`, started by `POST /api/admin/stacks/compact` | One at a time. Progress is read with `GET /api/admin/stacks/compact`. |
| Backup run | a thread from `Backup.begin` | When an administrator asks. |
| Daily backup | `Backup.watch`, one daemon thread | Every 5 minutes it asks whether a run is due: 24 hours after the last good run, 1 hour after a failed one. Started by `shared_edits.py` and `home_album.py`. |
| Prepared downloads | the memory of `Downloads` | Forgotten after 10 minutes. |

### Concurrency and locking

- Each method opens its own SQLite connection. The service does not share a connection between threads.
- Changes that must not interleave begin with `BEGIN IMMEDIATE`, which takes the write lock at once: saving an event (`Store.save` checks the `revision` inside it), publish, merge, move, held steps, restore, delete for good and the stack and series decisions.
- `UploadStore.lock` (re-entrant) guards load of the archive, receiving a file, publishing and every upload-event change, so two of them cannot run together. The worker checks files outside the write transaction and uses the lock only to claim and to write the result.
- Face work resumes automatically at the same position after a revision change. Earlier reader failures still count toward the three-attempt limit. Training reports the number of interruptions for each affected job. For a job already marked failed, use Retry in Training.
- Two threads that see the same queued file race on an `UPDATE ... WHERE status='queued'`. Only the one whose update changed the row checks the file.
- `Store.lock` guards settings writes. `Admin.lock` guards sessions and the wrong-password list. `PeopleReview.lock` guards the face review and the family list. `Backup.lock` is taken without waiting: a second run is refused ("A backup is already running"). `Downloads.lock` guards the prepared downloads. `PrivacyGate.lock` makes one image go through the child process at a time.
- Stale pages are detected by version numbers rather than by locks: an event `revision`, the `revision` token of the people review and the cover review, the `ticket` of the held list, and a fingerprint of the stack and decision tables checked before the compaction writes. A mismatch answers `409`.
- Caches in memory (hidden ids, favourites, held list, look-alike groups, learned model, focus points) are keyed by a fingerprint of the tables they depend on, and are rebuilt when it changes.
- Named sign-ins are in memory and in a small file beside the database (`sign_ins.py`), so a restart keeps them. Each request compares the sign-in with the account as it is now. `SignIns.lock` guards them. The file is only a convenience: what cannot be written is removed, and a sign-in with the shared setup password is never in it.
- **The apps' port** (`apps_port.py`) is a second, encrypted listener for `/api/import/` and `/api/uploads/`, for an album without HTTPS. It opens with the first code for an import app and closes when no code waits and no computer is connected (`import_codes.py`, `import_connect.py`; the days of a person's libraries are in `import_history.py`, the question about photos without names in `import_look.py`). `AppsServer` borrows everything from the album's server, also its request handler at that moment, so the checks of the home network and the pause during an update hold there too. The runner and `home_album.serve` open it, never `build`. The certificate is the album's own (`own_certificate.py`), and an app knows it by its fingerprint. `AppsPort.sending` asks for the key of a connection with every call, before the album does anything with it. Connected Mac and Windows import apps use this port when the album runs without HTTPS.
- The database is opened with a wait of 10 seconds (`Store`) or 30 seconds (`UploadStore`) for a lock. `opened()` closes a connection at the end of its block, so Windows can move the file.

### Security model

- **Home network only.** The service binds to `127.0.0.1` behind a web server, or (`home_album.py`) to the home network address, and refuses a caller that is not on a home-network range. The `Host` header must be an album name. This also stops another website's page from making a visitor's browser call the album (`Origin` must match `Host`).
- **No internet.** Nothing in the service calls out. `/api/tls/ca` serves only the public certificate.
- **Two kinds of caller.** Anyone on the home network may view, upload, favourite, download and edit event texts. Only a signed-in administrator may see hidden or held photos, return a hidden photo, restore a removed event, delete for good, or change members, settings, accounts and backup.
- **Passwords.** PBKDF2-SHA256, 600,000 rounds, random salt. Only hashes are stored. A wrong name takes as long as a wrong password. Five wrong passwords in 15 minutes lock sign-in for everyone. Passwords are never logged.
- **Setup code.** Anyone at home can open a new album first, so the page alone does not make an administrator. `home_album.py` prints eight random digits; the service keeps only their SHA-256 hash, in memory. Each wrong code waits one second, ten cancel it, and a restart makes a new one. The setting `setup.finished` is written together with the first administrator, so the code never returns, also when every administrator is removed. The automatic start (`runner.py`) makes no code: its output is not shown, and its installer asks in the terminal.
- **Sessions.** A random token in an `HttpOnly`, `SameSite=Strict` cookie scoped to `/api/admin/`. 12 hours. The service stores a hash of the token.
- **What the public never gets.** A hidden photo, a removed event and a photo held for review are never served to the album pages: the year routes and `/api/upload-media/` leave them out. After completion, held and hidden pictures require an administrator. During an upload the sender can preview its own batch subject to private screening. For older archives served as static files, a managed host must protect those files separately. The service controls only requests that reach it. A new empty album has no legacy static archive. The home places (`grouping.homes`) and birthdays are never sent to a browser. The original file of an upload is never served. Downloads are redrawn or stripped of place, camera and date.
- **Deleted for good is erased.** The upload's three images and original, a video's copy for watching, its favourite mark, face points, cover votes and `person_*` rows go. A record of its hash and fingerprint (no pixels) stays so the same picture cannot be added again.
- **Uploads are re-encoded.** The album shows fresh JPEGs without metadata. Names, comments and OCR text are never kept.
- **An unexpected error leaves one line on the error output, with no private text.** `error_log.report` writes the type of the error and the file and line in the album's code, never the message, because a message can hold a path or a name. The same error at the same place is written once in 10 minutes, with a count. The request handlers and both background workers use it. The automatic start keeps these lines, and nothing else of this output, in [`recent-errors.txt`](../Home-service.md#when-status-cannot-reach-the-album).
- **The log holds ids, not content.** `admin_log` records the action, the ids and the administrator's name. It never records texts, folder names or where home is.
- **Trust inside the home.** The public routes for merging, moving and absorbing events need no sign-in. A person on the home network can reorganise uploaded events and mark archive events removed. An administrator can reverse a removal.

### The first archive in the database

`shared_edits.py archive-fold` copies the events of the first archive into `archive_events`. Before it writes anything it computes the whole album both ways on a private copy of the database, and the two must be identical. With `--apply` it keeps a copy (`edits-before-archive-fold.sqlite3`), writes, checks again, and undoes the step if anything differs. `--undo` goes back to the album files while they exist.

### Backup

An administrator sets a folder on this computer or on a network folder this computer has connected. A run copies the database safely (a snapshot, checked and compared by hash), copies new and changed upload and archive files, and compares the copy with the album. It writes only inside `<folder>/album-backup/`. It refuses a folder inside the album's own folders, and a folder that already holds an `album-backup/` it did not make. Saving the folder writes a mark file. A run looks for the mark and never makes one, so a disconnected disk is not mistaken for an empty backup. A photo that leaves the album leaves the backup too, unless more than 20 files and more than 5% of a part are gone at once. Then an administrator must say so (`removals`). The newest 7 database copies are kept. After 15 minutes without progress the admin page and its inbox show "Backup stalled". A completed run writes `ALBUM-BACKUP.json` with counts and digests for `restore_check.py`.

## Its functions

### For everyone on the home network

| Function | Route or command | What it does |
|---|---|---|
| Read the album | `GET /api/library`, `GET /api/library/year/<year>` | Years with counts, then the events of one year, without hidden photos. |
| See photos | `GET /api/upload-media/<id>/<size>` | The three clean sizes of an uploaded photo. |
| Watch a video | `GET /api/upload-media/<id>/play` | The copy of a video, whole or in byte ranges. |
| Read the album's name and members | `GET /api/settings`, `GET /api/settings.js` | What every page needs before it draws. |
| Read and save event edits | `GET /api/album-edits`, `POST /api/admin/events/<id>` | Title, place, notes, hide photos, remove an event, each with a version check. |
| Favourite a photo | `GET`/`POST /api/favourites` | One heart list for the family. |
| Download for printing | `POST /api/download`, `GET /api/download/<token>`, `GET /api/download/photo/<id>` | One photo or a zip of up to 2,000, without descriptive data. Videos only when asked for. |
| Upload photos | `POST /api/uploads/batches`, `.../files`, `.../publish`, `GET .../plan`, `GET /api/uploads/batches/<id>` | Create a batch, send files, review the checks, publish into events. |
| Tag people on uploaded photos | `POST /api/uploads/people` | Add members to published uploads. |
| Reorganise uploaded events | `POST /api/uploads/events/<id>/merge`, `/move`, `/absorb`, `GET /api/uploads/events` | Merge events, move photos, fold events into a week or trip group. |
| Review trips | `GET /api/uploads/trips/review` | Lists photos in a trip that do not look taken on it. |
| Import from an app | `GET /api/import/info`, `POST /api/import/known`, `POST /api/import/batches`, `POST /api/import/batches/<id>/finish` | The import exchange. |
| Check readiness | `GET /api/health`, `GET /api/uploads/status` | Version, schema, flags, limits. |
| Trust the home certificate | `GET /api/tls/ca` | The public certificate of the home authority. |

### For administrators

| Function | Route | What it does |
|---|---|---|
| Sign in and out | `/api/admin/session`, `/login`, `/logout` | Named administrators, or the shared setup password while there are none. |
| First administrator | `/api/admin/setup` | With the one-time setup code of a new album (`setup_code.py`). Closed for good once an administrator exists. |
| Manage administrators | `/api/admin/accounts`, `/accounts/add`, `/accounts/password`, `/accounts/remove` | Each action asks for the acting administrator's password again. |
| Family members | `/api/admin/members`, `/people/relative` | Names, aliases, birthdays, pets. A name that photos carry cannot be dropped. |
| Album texts | `/api/admin/settings`, `/settings/reset` | Name, caption, upload note, decoration. |
| Hidden photos | `/api/admin/hidden`, `/media/...`, `/restore`, `/restore-event`, `/restore-many`, `/delete`, `/delete-many`, `/album-deletions` | Look, return, delete for good. |
| Removed events | `/api/admin/restore-removed-event` | Put a removed event back. |
| Needs review | `/api/admin/review`, `/review/decide` | Hide or keep photos that checks proposed. |
| Held uploads | `/api/admin/inbox`, `/held`, `/held-media/...`, `/held/decide`, `/held/add`, `/held/add-many`, `/held/undo` | Set aside copies, stack frames behind the photo they repeat, add a held photo. |
| Similar photos | `/api/admin/series/wider*`, `/event-series/*`, `/stacks*`, `/series*` | Review groups, stack, choose the shown photo, hide, undo. |
| Event covers | `/api/admin/event-covers` | Choose between close candidates. |
| People | `/api/admin/people*` | Confirm, reject or postpone face suggestions. Needs the face index. |
| Backup | `/api/admin/backup`, `/backup/run` | Set the folder, run now, read the status. |
| Optional tools | `/api/admin/optional-tools` | Whether a face index and the privacy check are configured. |

### Commands of `shared_edits.py`

Run as `python shared_edits.py <command>` by whoever runs the album. Commands with `--apply` only count and change nothing without it. They take `--db FILE` (default `/var/lib/family-album/edits.sqlite3`) and, where listed, `--webroot DIR`.

| Command | What it does |
|---|---|
| (none) | Serves the API. `--webroot`, `--db`, `--port` (8767), `--uploads` (enables uploads). Starts the daily backup watcher. |
| `add-admin NAME`, `remove-admin NAME`, `list-admins` | Manage administrators. `add-admin` also sets a new password for an existing name. The password is typed in the terminal. |
| `hash-password` | Prints a hash for the shared setup password file. |
| `homes-set FILE` | Stores homes and the grouping distances for the trip rule (`-` reads standard input). Never prints where home is. |
| `focus-add FILE [--apply]` | Stores crop points that keep faces. |
| `review-add FILE --source NAME` | Queues photos for an administrator's review. Hides nothing. |
| `archive-fold [--apply] [--undo]` | Folds the first archive into the database, or back. |
| `stacks-auto [--apply]`, `scenes-auto [--apply]` | Stack near-identical photos automatically. |
| `stacks-relink [--apply]` | Puts stacks back with photos that moved to another event. |
| `stacks BATCH --before-year YEAR [--apply\|--withdraw]` | Installs or withdraws a prepared list of exact stack pairs, read from standard input. |
| `people-faces [--apply]` | Counts, and with `--apply` saves, the positions of faces already answered. |

## How it connects to other parts

- **Album pages, upload page, TV view and admin page** (`album/dist`) call this API. See [album pages](album-pages.md), [admin page](admin-page.md) and [TV](tv.md).
- **Import apps** (the Mac and Windows apps, `agent_upload.py`) use the import and upload routes. See [Mac app](mac-app.md) and [Windows app](windows-app.md).
- **The recognition worker** writes the face index next to the database. The service reads it. See [recognition](recognition.md).
- **The privacy check** (`privacy_worker.py`) is a child process the service starts. See [privacy check](privacy-check.md).
- **`home_album.py` and `local_album.py`** start the service, build the pages, add static serving and the home-network check. See [scripts and demo](scripts-and-demo.md).
- **The settings** it reads are described in [settings](../reference/settings.md).

## What the album makes from a video

Not announced to apps yet. A thread of its own (`Videos.worker`) takes one video at a time. FFmpeg runs at low priority, and new photos go first.

- **Accepted:** MOV, MP4 and 3GP, AVI, WMV, MPG, camcorder files (MTS), tape (DV), MKV and WebM, by their first bytes, with one picture track that can be read and at least 0.5 seconds. Every call of FFmpeg has a time limit and stops with the album.
- **One reader for each kind:** `READERS` in `video_copies.py` is a closed list. FFmpeg gets the reader by name and may open local files only. A reader that opens other files or addresses (playlists, `concat`, HLS, DASH, image sequences) must never get on it. The pictures and the faces are read from the album's own MP4 copy.
- **What this FFmpeg reads:** `ffmpeg_tools.OLD` names the reader and the decoders of each old kind. An album without them does not offer that kind to the apps (`formats`).
- **Half pictures:** tape and DVD hold two half pictures in one, and what moves gets teeth. The poster and the copy have them joined (`bwdif`, or `yadif`). The original stays as it is.
- **Length:** from the header. A live recording or a film that was cut off has none there: then `ffprobe` reads the time stamps of all pictures once, without decoding them.
- **Date:** Apple's creation date in the file, else the time the app sent, else the creation time of the container. The last one is in UTC: it is shown in the time zone of the album's computer and marked `dateUncertain`. An administrator then reads "Date from the file, may be wrong" in the viewer.
- **A guess is no date:** the creation time of an old format, and the last change of the file that the app sent (`fileTime`), are kept as `guess`. The video waits, and an administrator confirms the day.
- **A camera without a set clock:** 1 January 2000, a day before 1990 and a day in the future count as nothing (`video_copies.believable`), except in what the app sent as `taken`.
- **Place:** the location in the file, else the one the app sent. 0,0 is no place.
- **Poster:** the first frame of the first 10 seconds that is neither nearly black nor blurred, in the three sizes of a photo.
- **Copy for watching:** H.264 and AAC in MP4, at most 1080 pixels on the short side, 1920 on the long side and 30 frames a second, about 60 MB a minute at most. It starts before it has loaded in full. It carries no tag, data track, subtitle or chapter of the original.
- **HDR** becomes normal colour. When FFmpeg lacks the filters for that (`no-hdr`), the copy is paler and `details.pale` says so.
- **Memory:** FFmpeg gets at most 4 threads for each step, and 2 when the computer or the container has less than 4 GB. Each thread holds pictures of its own.
- **Failures:** three tries, then `error` with the code `failed`. A program that fails within a minute, twice in the same way, gets no third try. A full disk, a busy database and a missing FFmpeg are not the fault of a video, so it waits without a limit.
- **Not a photo:** an event lists photos and videos together, and `src` of a video is its poster. Faces and names, similar photos, covers, turning, document and privacy rechecks and printing leave videos out. A download has them only when the person asks. They ask `hosting/stills.py`, or use `Admin.live_stills`. A new feature that opens pictures must do the same. A video is the cover of an event only when the event shows no photo. Dates, places and favourites work for both. Highlights take both and decide in `hosting/highlight_films.py` how many videos, and which part of each, a show has. The MP4 cuts that part with `hosting/highlight_clips.py`. FFmpeg opens few items at a time (`CHUNK` in `hosting/highlight_video.py`) and has the same limit on threads as the copies for watching, so the memory an export needs does not grow with the length of the show.
- **Afterwards** the video stays `queued`, and no page gets its poster or copy, until its pictures are checked.

### The check of its pictures

How far the videos are is the stage `video` of the import progress (`Videos.progress`). The time left comes from the length of the videos and the measured speed of the two steps.

- **Frames:** one every 2 seconds and one at each change of the scene, taken from the copy for watching. At most 300 for one video. A video with more is cut into 300 equal parts, and each part gives its first change of scene, or else its beginning. What is seen for less than 2 seconds without a change of scene can be missed.
- **Rules:** each frame goes through the readers, thresholds and learned rules of a photo (`video_frames.reasons`). One frame that would hold a photo as a document or a screenshot holds the video, as `document`. Private frames are counted (`video_private.settle`): the video waits, as `similar`, when a part of the body shows in two frames, or when at least half of all frames are private. The two `bare` scores are for photos only. A waiting video that an older rule held gets one second look by itself, only at the frames that held it (`video_again.look_again`). It keeps its status and its findings the whole time, and only the finished decision is written, in one step. So a stop, a backup and an older version meet a video that waits. If the playback copy changes or disappears, the readers are missing, or the import is hidden, the video stays in review and the original is kept. Undoing a manual decision keeps the old video waiting across restarts. For documents there is one exception (`video_frames.readable`): a frame that only looks like a page or a screen counts from 8 words on, or with a sign such as the lines of a passport. Blurred frames without a word look like a screen too often, and a video has a hundred of them. All frames are checked also after the first one that holds, and `details.found` lists their times and reasons. A video without a date is held as well. So is every video with less than 240 pixels on its short side (`small`): the readers see too little in it, so a person has to look.
- **Sound** is not checked.
- **A stop** costs one frame. The place is written down after each frame. New photos go first, and a frame waits its turn for the recognition models.
- **When a check does not work,** the video waits without a limit and is never let through. When a check fails three times on one frame but works on an empty picture, the frame is held as `unavailable`: then a person has to look.

### Its event

`video_places.py` puts a ready video into an event when its app finishes the import. `UploadStore.auto_groups` chooses the event and `UploadStore._into_events` writes it, both for photos and videos, so the rules are the same. No other photo moves, and an event that a person changed keeps its title, dates, kind and cover.

- **Later:** a video that an administrator allows after its import was finished is placed by the worker of `videos.py`. An import that fails there is reported and tried again, and holds up no other.
- **Who is in it** comes from the app and is kept with the video (`details.asked`), also while it waits. Names given under "Faces in videos" are kept with the faces (`video_people.py`) and written into the event. On a person's page they count as confirmed and not as a library tag. A video without names waits as `similar` with `awaitPeople` until an administrator allows it. It then goes into its event without names. A video that the check held and an administrator allowed does not wait again: one decision is enough. When the import asked for two family members (`minimumMembers`), its videos without names are only counted, and listed when the page asks (`few=1`). An administrator can add them by hand, without the rule.
- **A likely copy** (`video_twins.py`) goes behind the first video, in a stack in the event of the first. The lengths differ by at most 0.5 seconds, the starts by at most 2 seconds as moments in time, and the pictures at a tenth, a half and nine tenths of the video look alike, by the rule for uploaded photos. Nothing is hidden, and an administrator separates them under Similar photos, "Groups and covers". What the pictures look like is noted at the end of the check (`details.prints`).
- **No stack without a sure time:** when a time has no time zone, is only the creation time of the file, or is missing, both videos stay visible.
- **A likely copy of a hidden video** does not appear by itself. It waits as `similar` with `likeHidden` until an administrator allows it or sets it aside.
- **Undo** of "allow" takes the video out of its event again. "Hide everything from this import" and its undo include videos.

## Limits

| Limit | Value |
|---|---|
| One uploaded file | 40 MB; a decoded size of 60 million pixels |
| Files in one batch | 300 photos, or 20 videos |
| One video | 4 GB in pieces of up to 8 MB; at the start its size, room for the copy for watching and 2 GB must be free; deleted after 7 days without a new byte, or 30 days after the last byte of a batch that is never finished |
| Free disk needed to take a file | the file plus 512 MB |
| Accepted types | JPEG, PNG, HEIC, HEIF, WebP (MPO read as JPEG); no animated images |
| Text recognition and privacy check | 300 s and 30 s per file; 120 s for the first privacy check, while its models load |
| Programs for one video | copy for watching: 10 minutes and 60 s for each second of the video; changes of the scene: 10 minutes and 10 s for each second; one picture: 5 minutes, and more when it lies far before the end; looking for faces: 8 minutes and 10 s for each second. A slow computer stays far below them, see [Speed measurements](../reference/speed.md#on-a-slow-computer) |
| Photos in one download | 2,000 with the videos, and about 3 GiB of photos |
| A prepared download | valid 10 minutes; 50 at a time |
| Hidden photos in one event save | 20,000 |
| Photos in a restore or delete request | 2,000 |
| Held photos added at once | 96; set aside at once: 500 |
| Held list page | 24, 48 or 96 |
| Family members | 1 to 40; up to 30 aliases each |
| Administrator name, password | up to 30 characters; 10 to 1,000 |
| Sign-in | 12 hours; 5 wrong passwords in 15 minutes lock everyone |
| Setup code | 8 digits; 10 wrong tries cancel it |
| Backup | one run at a time; a daily run; 7 database copies; stalled after 15 minutes without progress |
| Database | Schema 18 adds the table for videos. Schema 17 separates manual event votes from reversible automatic cover choices, stores per-filter opt-in switches (`training_audit.enabled`), and tracks face-job revision retries (`revision_retries`, `resume_after`). A newer schema is refused. |
| Methods | `GET` and `POST` only |
| Import app questions | 2,000 photos per `known` call |

The service is one process with one SQLite file. It is made for one family.

## Where the code is

- `album/hosting/shared_edits.py`: `Handler` (`allowed`, `do_GET`, `do_POST`, `admin_request`, `upload_request`), `serve`, `Admin`, `print_copy`, the command block at the end of the file.
- `album/hosting/family_rules.py`: `FamilyRules`: the names, homes and placing rules of one album, as `UploadStore.family_rules`. A rule that needs the family gets it from its album; no module keeps one.
- `album/hosting/store.py`: `Store`, `archive_key`, `archive_load`, `store_suggestion`: the database. `album/hosting/archive.py`: `archive_fold`, `recovery_record`. `album/hosting/edit_rules.py`: small rules without a database, such as `before_birth` and `person_key`.
- `album/hosting/people_review.py`: `PeopleReview`: the review of faces. `album/hosting/face_positions.py`: `old_position`, `save_position`, `migrate_faces`: where a face is in its photo.
- `album/hosting/admin_routes.py`: `TABLE`, every address of the admin page. `Handler.admin_request` makes all checks before it calls the function of a line. A new address needs a line here and one in `RULES` of `album/test_admin_paths.py`.
- `album/hosting/versions.py`: `ALBUM_VERSION`, `SCHEMA_VERSION`, `schema_number`, `check_compatible`: which databases this version can open. The two numbers stand as text in `shared_edits.py`, where the updater reads them.
- `album/hosting/backup.py`: `Backup`, `catalog_file`, `check_archive_copy`. `album/hosting/video_backup.py`: `choose`, which videos fit on the backup disk; `lost` and `bring_back`, a video that a restore could not bring and that an app sends again. `album/hosting/database.py`: `opened`, `now`. Their names can still be imported from `shared_edits.py`.
- `album/hosting/uploads.py`: `UploadStore` (`receive`, `process_one`, `publish`, `_publish`, `events`, `auto_groups`, `import_finish`, `held*`, `remove_photo`, `trip_review`), `PrivacyGate`, `save_homes`, the checks (`read_document`, `capture_marker`). `album/hosting/scenes.py`: `find_series`, `event_series`, `group_features`, `fit_several`, `several_probability`, `scene_candidates`, `scene_partition`, `scene_model`. `album/hosting/photo_prints.py`: `fingerprint`, `similarity`, `same_rendering`, `screen_rgb`, `sharpness`, `_BandHashDict`. `album/hosting/trip_rules.py`: `trip_doubts`, `whereabouts`, `travellers`, `home_on`, `distance`, `span`, `title_source`, `regroup_fields`, `TripDoubt`. `album/hosting/upload_hints.py`: `clean_hints`, `capture_date`, `instant`, `metadata`.
- `album/hosting/known.py`: `answer`: which photos and videos of a library the album has received before.
- `album/hosting/videos.py`: `Videos` (`start`, `receive`, `cancel`, `expire`, `recover`, `check_next`, `listed`, `finish`), `Refusal`: videos that arrive in pieces, and the check of the whole file in a thread of its own.
- `album/hosting/video_copies.py`: `probe`, `taken`, `place`, `poster`, `copy`, `make`: the facts, the poster and the copy of a video.
- `album/hosting/video_frames.py`: `moments`, `changes`, `picture`, `reasons`: which frames of a video are checked, and what holds one. `UploadStore._inspect_claim` has the same rules for a photo: change both.
- `album/hosting/video_review.py`: `listed`, `picture`, `decide`, `set_aside`, `give_back`: held videos, what an administrator decides, and undo. Discarding a blocked import sets its videos aside like its photos. `wait_again`: when an import is hidden, each of its videos that is not in an event yet waits again, whoever let it in.
- `album/hosting/video_names.py`: `known`, `published`, `sure`, `wanted`, `by_hand`: the names on a card in "Videos to check". They stay in `details.named`, apart from the names of the import and of faces.
- `album/hosting/video_groups.py`: `GROUPS`, `counts`, `listed`, `set_aside`: the videos without a face and those with only strangers, set aside many at once.
- `album/hosting/video_album.py`: `groups`, `listed`, `correct`: videos in the album without a name or with one chosen by hand, and the correction of such a name.
- `album/hosting/video_private.py`: when the pictures of a video hold it as private. `album/hosting/video_again.py`: the second look at videos that an older rule held.
- `album/hosting/video_places.py`: `place`, `place_next`, `imported`: videos in events, and the videos of one import.
- `album/hosting/video_twins.py`: `prints`, `same`, `earlier`, `together`, `stack`: a likely copy goes behind the first video.
- `album/hosting/downloads.py`: `Downloads` (`prepare`, `files`, `photo`), `zip_stream`: a file from the disk is read in pieces, once for its checksum and once to send it.
- `album/hosting/stills.py`: `is_still`, `stills`, `cover`: what is a photo and what is a video in the list of an event.
- `album/hosting/ranges.py`: `parse`, `send`: a file in byte ranges, for videos and music.
- `album/hosting/event_names.py`: the naming of events from facts. `store_suggestion` in `store.py` accepts its result. No route calls it.
- `album/hosting/agent_upload.py`: the helper an assistant runs on a family member's computer.
- `album/hosting/README.md`: operation notes (backup, restore drill, privacy worker, administrators). `album/IMPORT.md`: the import contract.

## Tests that cover it

From `album/`: `python3 -m unittest test_shared_edits test_admin test_admin_review test_admin_training test_admin_people test_admin_naming test_admin_series test_admin_stacks test_admin_covers test_admin_inbox test_admin_pages test_admin_highlights test_admin_db test_backup test_backup_restore test_restore test_uploads test_known test_videos test_video_copies test_old_videos test_video_frames test_video_review test_video_people test_video_checks test_video_matching test_video_own test_video_face_list test_video_places test_video_names test_video_twins test_video_progress test_video_backup test_time_limits test_kept_files test_stills test_import test_local_album test_home_album test_setup_code test_sign_ins test_on_this_day test_https_client test_config test_container`.

- `test_shared_edits.py`: schema steps and refusal of a newer database, event saves and versions, health, the certificate route.
- `test_admin.py`: sign-in and accounts, hidden and deleted photos, People review, series and stacks, covers, held uploads, favourites, downloads, originals, focus points, archive fold. It shares `test_admin_base.py` with the two backup suites.
- `test_backup.py`: what a backup holds, when it stops, what it never removes. `test_backup_restore.py`: the album after a restore, and `restore_check.py`. `test_restore.py`: the restore with one command.
- `test_uploads.py`: the document and screenshot checks, upload and publish over HTTP, the trip rule, copies of deleted photos, the look-alike model.
- `test_known.py`: what an app learns before it sends again: every state of a photo and a video, edits, refused files, a second library.
- `test_videos.py`: videos in pieces: restart, repeated and misplaced pieces, a full disk, copies, cancel, the 7 days, memory, a wrong checksum, finish and the queue. Also playing, who may see a video, and deleting it for good.
- `test_video_copies.py`: facts, poster and copy of generated clips, HDR, failures and restarts. It shares `test_videos_base.py` with `test_videos.py`.
- `test_old_videos.py`: a poster and a copy from generated AVI, 3GP, WMV, MPG, MTS, DV, MKV and WebM, joined half pictures, cut files, and playlists that pretend to be a film.
- `test_video_frames.py`: which frames are checked, that a frame and a photo get the same answer, a check that does not work, stops, and what each answer leads to.
- `test_video_review.py`: the list of held videos, the picture at a time, each decision and its undo, a discarded import, and who may ask.
- `test_video_cards.py`: what a card knows about the faces, the names an administrator chooses there, and what takes them back; the groups without family and their one step for Undo.
- `test_video_twins.py`: when two videos are likely the same, the stack they make, separating them, a copy of a hidden video, and undo.
- `test_video_checks.py`: the check of video names, with invented vectors: what it covers, new videos, competing names and corrections.
- `test_time_limits.py`: a slow computer reaches no time limit, and a reader that hangs is still stopped.
- `test_video_matching.py`: the suggestions for faces in videos, with an invented worker: what it is given, when it runs, and what is thrown away. `test_video_rule.py` holds the plain rule of a check for the tests.
- `test_video_own.py`: which waiting videos the album may add by itself, the second reading of their faces, and the dry run that only counts.
- `test_video_face_list.py`: the list "Faces in videos", with invented tracks: its order, a name, a face put aside, Undo, and names that go along with a video.
- `test_video_places.py`: which event a video joins, a trip that a person named, a stop and a repeat, videos allowed later, undo, and a whole import that is hidden.
- `test_video_names.py`: a name that comes later or is taken away changes every way from a person to a video.
- `test_video_progress.py`: the stage `video` and the time left, for an app and for an administrator.
- `test_video_backup.py`: which videos a backup holds, a deleted or lost video, the size before the first one, a disk that is too small, a restored album that plays a video, and a missing video that is sent again.
- `test_kept_files.py`: no album code writes into a file that is already in `uploads/originals` or `uploads/video`. The larger suites import it, so it watches their tests too.
- `test_downloads.py`: archives with photos and videos, also in the ZIP64 form.
- `test_stills.py`: one event with three photos and a video, and each photo feature run on it.
- `test_import.py`: the import exchange and the album settings.
- `test_home_album.py`, `test_local_album.py`: the programs that start the service.

### Restoring People decisions

The album database includes the Forget requests made before the backup.
The service also keeps a private copy under `recognition-history/` beside the database.
The managed removal tool keeps this folder for later restores.
Keep this folder separate from the public site. Carry it to the new computer
if it survives a disk failure. Preserve later requests when restoring an older copy.

If the private copy holds newer requests for the same album, the administrator must
reapply them or clear recognition data. Recognition is paused until then.
Reapplying removes the affected examples and prints. Automatic naming stays off
until the administrator authorizes it again. The original source labels remain.

If only the backup survives, the service uses its history and keeps recognition
available. Check People for requests made after the backup date in the warning.
