---
title: Commands reference
summary: Every command a person or agent can run in the repository, with purpose, options, whether it changes data, dry run, undo and exit codes.
type: reference
audience: [family, developer, agent]
sources: [album/setup_readers.py, album/readers.py, album/home_album.py, album/container.py, album/restore.py, Dockerfile, docker/compose.yaml, compose.yaml, compose.linux.yaml, album/local_album.py, album/album_config.py, album/restore_check.py, album/hosting/shared_edits.py, album/hosting/agent_upload.py, album/plan_regroup.py, album/apply_regroup.py, album/regroup_home_places.py, album/regroup_trip_home.py, album/build_locales.py, album/refresh_static_frontend.py, album/tv_preview.py, album/privacy_worker.py, album/recognition/build_index.py, album/recognition/models.py, album/recognition/plan.py, album/recognition/read.py, album/recognition/prepare_checks.py, album/recognition/standin.py, album/recognition/rebuild_check.py, scripts/, demo/, windows/check_service.py, windows/check_ui.py, windows/store_pictures.py, Package.swift]
verified: bdb664e
---

# Commands reference

This page lists every command line program of the repository. Each entry gives its purpose, options, whether it changes data, whether it has a dry run, how to undo it and its exit codes. For how the tests are grouped and run, see [checks](checks.md). For the family settings file, see [settings](settings.md).

## Reading the entries

- Commands are written for a POSIX shell from the directory named in the entry. `album/` means the folder `album/` of the repository. "The setup Python" is `.venv/bin/python` of [setup](../flows/setup.md), or `.venv\Scripts\python` on Windows.
- Exit codes: a program that stops with a message (`sys.exit("text")`) exits with 1. A wrong option (`argparse`) exits with 2. Entries list other codes only when the code sets them.
- "Dry run" means the program changes nothing unless an option such as `--apply` is given.
- "Changes data" refers to the album's data or the checkout, not to temporary folders that the command removes itself.

## Index

| Group | Entries |
|---|---|
| Album launchers and setup | `setup_readers.py`, `home_album.py`, `container.py`, `local_album.py`, `album_config.py`, `restore_check.py` |
| Server commands | `shared_edits.py` with 14 forms |
| Regrouping scripts | `plan_regroup.py`, `apply_regroup.py`, `regroup_home_places.py`, `regroup_trip_home.py` |
| Page builds and previews | `build_locales.py`, `refresh_static_frontend.py`, `tv_preview.py` |
| Helpers | `agent_upload.py`, `privacy_worker.py`, recognition modules |
| `scripts/` | 28 files |
| `demo/` | `weekend.mjs`, `test.mjs`, `test_reconnect.py`, `scans.mjs`, `test_scans.mjs`, `test_scans.py` |
| Native apps | Swift and .NET commands (`ImportChecks`, `OurDays`, `windows/Checks`, `windows/check_service.py`, `windows/check_ui.py`) |

## Album launchers

### album/setup_readers.py

`--download-only DIR` saves the verified files in DIR and installs nothing; `--readers-folder DIR` installs from such a folder without a download. An unsupported computer or Python version stops before any download.

Provisions the base image dependencies (`scripts/home_service/requirements.lock`) into the active Python 3.12, 3.13 or 3.14 virtual environment and, unless `--manual-readers` is passed, downloads and SHA-256-verifies the pinned worker wheels (`album/workers.lock`) and four local ML models (~660 MB: OpenCV YuNet, OpenCV SFace, Xenova CLIP ViT-B/32, and NudeNet `320n.onnx`) into `~/.ourdays-readers`, runs offline synthetic self-tests for faces and privacy, checks what the installed ffmpeg can do (`hosting/ffmpeg_tools.py`) and says the result in English and Ukrainian, and records the verified paths, the Tesseract OCR executable and ffmpeg in `<venv>/ourdays-readers.json`. A missing ffmpeg does not stop setup. Run inside a virtual environment. `python_version.py` holds the versions that work (3.12, 3.13 or 3.14, on a Mac with Intel 3.12 or 3.13) and the links to their installers. With another one it stops before any download and prints the link and the next command.

| Option | Meaning |
|---|---|
| (none) | Install pinned image wheels in the active venv, download and hash-check models and worker wheels into `~/.ourdays-readers`, run offline self-tests, and write `<venv>/ourdays-readers.json`. Reuses verified downloads on retry. |
| `--manual-readers` | Install only the pinned base image packages (`Pillow`, `pillow-heif`) in the active venv without downloading ML models or writing a reader activation path. |

- Changes data: yes (installs wheels into the active venv and writes `~/.ourdays-readers` and `<venv>/ourdays-readers.json`).
- Dry run: none.
- Undo: delete `<venv>/ourdays-readers.json` (and any unused `~/.ourdays-readers` folder when no album service uses it; note an album whose `privacy_gate` was already activated still requires a working privacy reader).
- Exit codes: 0 on success; 1 (`SystemExit` message) if run outside a virtual environment or with a Python that does not fit, on a network/space/hash/wheel error, or if an offline self-test fails; 2 for an unknown option.
- Certificates: every download checks them. A Python without a certificate list of its own (python.org on a Mac) uses the one of its pip. A refused certificate ends with one sentence that says what to do.

### album/home_album.py

Starts the lasting family album on this computer: the service and the pages, kept in a folder, answering the home network only. Run from `album/` with the setup Python. The readers need Python 3.12, 3.13 or 3.14. With another one the album starts, but says that these checks are missing. Without Pillow it names step 1 of the setup.

| Form or option | Meaning |
|---|---|
| `home_album.py` | Start the album. The first start makes it and asks for an administrator in a terminal. |
| `--family FILE` | The family settings file. A missing file stops the program. Without the option: `config/family.json`, then the album folder's own `family.json`, then built-in settings for a new album (see [settings](settings.md#which-file-is-used)). |
| `--folder DIR` | The album folder. Default `OurDaysAlbum` in the home folder. A folder that holds other files and no album is refused. |
| `--port N` | Listening port. Default 8770. |
| `--apps-port N` | The encrypted port for the import apps. It is open only while a code waits or a computer is connected. Default: the first free port from 8780 to 8799, kept for later starts. |
| `--this-computer-only` | Bind 127.0.0.1 only. |
| `--address URL` | The address the family types, such as `http://album.local:8770`. No path. HTTPS defaults to 443. An explicit listener port must agree with the URL. |
| `--https` | Serve HTTPS directly. Without your own files it generates a home certificate and prints the public CA fingerprint. |
| `--cert-file FILE --key-file FILE` | Use a full PEM chain and a private key with `--https --address`. Restart after renewal. |
| `--proxy-url URL` | Set the HTTPS family origin and bind the HTTP backend only on loopback. Use a proxy on this computer. |
| `--renew-https` | With `--https` only: replace the certificate and authority. The old folder is kept as `https-previous-<random>`. |
| `--catalog PATH` | The recorded `/assets/` catalog path of a restored album in files mode. |
| `--restore BACKUP` | Restore a backup of a home album into the empty folder `--folder`, check it and stop. See [Restore for real](../flows/backup-and-restore.md#restore-for-real). Works without the readers and without internet. Not with `--family` or `--catalog`: both come from the backup. Exit codes: 0 restored; 1 refused or failed, and the folder is as it was; 130 stopped with Ctrl+C. |
| `add-admin NAME` | Add an administrator or set a new password. Uses `--folder`. The album need not be running. |

- Changes data: yes (creates the album folder, database, pages, family copy; `add-admin` writes the administrator).
- Dry run: none.
- Undo: stop with Ctrl+C or the system stop signal (SIGTERM stops it cleanly). Remove an administrator with `shared_edits.py remove-admin`.
- Exit codes: 0 after a clean stop or a stored administrator; 1 for a refused start (port taken, folder in use, wrong Python, missing or invalid family file, HTTPS problem) and for a failed `add-admin`; 2 for a wrong option. `add-admin` without a name exits 2, and without an existing album exits 1.
- A new album without an administrator: the program asks nothing and prints a one-time setup code, in a terminal and in a log alike. Enter it on the admin page to make the first administrator. A restart prints a new code. `add-admin` works too and cancels the code.

### album/container.py, Dockerfile and compose.yaml

**Never forward this port on the router.** The album is for your home only.

`docker compose up -d` in the repository's folder builds the image and starts an album at `http://localhost:8770`, for this computer only. Make the folder `backup` first. For the other devices at home, see [below](#docker-on-the-home-network).

`docker/compose.yaml` does the same with the ready image `ghcr.io/nixvvk/ourdays:<version>`, without Git and without building. A person copies this one file. It differs from `compose.yaml` in the image only, and a test keeps it so. Both use the same volumes, so an album can change from one to the other ([guide](../guides/docker.md#change-to-the-ready-image)). Each release writes its version into the file.

The image holds the album, Python 3.12, FFmpeg and Tesseract with English. It holds no recognition models. `container.py` is its start:

1. It stops when `/data/album` or `/data/readers` is not a volume, or when it cannot write there. Without a volume the photos would be gone with the container.
2. When the readers are missing, fail, or belong to another version, it installs them like `setup_readers.py`, with the same checksums. Meanwhile every address answers with one page, "still preparing", and code 503. With `--https` there is no such page. After a failure it tries again in 1, 2, 5 and then every 10 minutes, and keeps the files it has already checked.
3. It starts `home_album.py --folder /data/album` with the options of the container.

The album does not start without working readers, so no photo arrives before the privacy check can look at it. Later starts need no internet.

| Form or option | Meaning |
|---|---|
| `docker compose up -d` | Build the image if it is missing, and start. After an update of the code add `--build`. |
| `docker compose logs -f album` | Follow the start. The setup code of a new album is here. |
| `docker compose exec album python home_album.py add-admin NAME --folder /data/album` | Add an administrator or set a new password. |
| `docker compose down` | Stop, and keep every volume. |
| `docker compose run --rm album --restore /data/backup` | Restore the backup in the folder `backup` into an empty volume `album`, before the first `up`. See [Restore for real](../flows/backup-and-restore.md#restore-for-real). |
| `container.py [options]` | The options of `home_album.py`. In `compose.yaml` they go into `command:`. With an `--address` or `--proxy-url` of your own, the settings below are not used. |
| `docker run --rm -p 127.0.0.1:8770:8770 IMAGE demo` | The demo: an album of a made-up family with drawn pictures, as `local_album.py` makes it. It takes no options, refuses to start with a volume at `/data`, `/data/album` or `/data/readers`, makes a new temporary folder every time, and removes it at the end. It downloads no models. It answers only to the names `localhost` and `127.0.0.1`, and its admin page needs the password that it prints. |
| `container.py --health` | The health check of the image: exit code 0 when `/api/health` answers 200. "starting" is normal while the readers download. |

| In the container | Holds |
|---|---|
| `/data/album` (volume `album`) | The album folder: database, originals, pictures, certificates. |
| `/data/readers` (volume `readers`) | Models and their packages, about 1.4 GB, and temporary files. It can be filled again. Readers of earlier versions are removed once the new ones work. |
| `/data/backup` (the folder `backup`) | Write this path as the backup folder on the admin page. A folder on another disk is better: `OURDAYS_BACKUP` in `.env`. |
| `/opt/ourdays/album/config/family.json` | Optional: your own settings file, read-only. |

#### Docker on the home network

Write a file `.env` beside `compose.yaml`; `compose.yaml` itself needs no change. Then run `docker compose up -d` again. Git ignores this file.

| Line in `.env` | Meaning |
|---|---|
| `OURDAYS_HOME_ADDRESS=192.168.1.20` | This computer's address at home. The port opens on this address only, and the family types the same one. Tell the router to keep it. A public address or a name stops the start. |
| `OURDAYS_PORT=8771` | Another port, from 1024 to 65535, inside and outside. Default 8770. |
| `OURDAYS_APPS_PORT=8790` | Another encrypted port for the import apps. Default 8780. Docker takes this port at every start, also while the album does not use it: if another program has it, the album does not start until you choose another one here. |
| `OURDAYS_HTTPS=1` | HTTPS with a certificate that the album makes itself and keeps in the volume `album`. Fetch its public part with `docker compose cp album:/data/album/https/ca.crt .` and trust it on each device ([SETUP.md](../../album/SETUP.md)). It cannot be switched off again. |
| `OURDAYS_BACKUP=/Volumes/Disk/OurDays` | The folder of this computer that the album sees as `/data/backup`. It must exist. Default: `backup` beside `compose.yaml`. Spaces need no quotes; on Windows write `D:/Backup/OurDays`. |
| `COMPOSE_FILE=compose.yaml:compose.linux.yaml` | Docker on a Linux computer only: use the computer's own network. Needs Docker Compose 2.24. |

**Who can open the album.** With `compose.linux.yaml` the album sees the real address of every caller and answers only the home network, as without Docker. Without it, Docker can hide the caller's address, and then everybody looks like home. The start and the admin page say so. The album still refuses an address that it does not know, but that stops only ordinary browsers. `compose.linux.yaml` refuses to start in Docker Desktop and WSL, where it could not keep its promise.

**A new address with HTTPS** needs a new certificate, and every device has to trust it again: change `.env`, then `docker compose down`, `docker compose run --rm album --renew-https`, Ctrl+C when the album is running, and `docker compose up -d`.

**The backup disk.** In a container two folders of one disk can look like two disks. The admin page then asks you to check it yourself.

#### Good to know

- The album runs as user 1000 without extra rights, and the rest of the system is read-only. On Linux, user 1000 needs to be able to write to the backup folder.
- Changes data: yes, as `home_album.py` does. It also fills and cleans the volume `readers`.
- Dry run: none.
- Undo: `docker compose down`. **`docker compose down -v` also deletes the volumes, with all photos.**
- Exit codes: 1 for a missing or closed volume and for a wrong setting, otherwise those of `home_album.py`.

### album/local_album.py

Starts a disposable album with a made-up family and drawn pictures on 127.0.0.1. Prints an administrator name `test` and a new random password at every start.

| Option | Meaning |
|---|---|
| `--family FILE` | Another family settings file. Default the example family. |
| `--folder DIR` | Keep the album in DIR between runs. Default a temporary folder that is removed when the album stops. |
| `--empty` | Start without photos. |
| `--port N` | Listening port. Default 8770. |
| `--demo-positions FILE` | Write the made-up faces' positions as JSON to a new file and exit without a server. Not combinable with `--family`, `--folder` or `--empty`. The file must not exist. |

- Changes data: only its own folder.
- Dry run and undo: none needed; the default folder disappears at the end.
- Exit codes: 1 for a taken port; 2 for a wrong option.

### album/album_config.py

Checks a family settings file. `album_config.py [FILE [SETTING]]`.

- With no argument it reads `ALBUM_CONFIG`, then `config/family.json`, then the example. With `FILE` it checks that file (an empty string means the default).
- It prints `OK: N family members, N homes, languages ...`.
- With a second argument `server.url`, `server.host` or `server.ssh` it prints that one value, for shell scripts. Any other name stops with `Unknown setting`.
- Changes data: no. Exit codes: 0 valid; 1 `Settings file problem: ...` or unknown setting.

### album/restore_check.py

Rehearses a restore and prints counts only. See [backup and restore](../flows/backup-and-restore.md) for the steps and the messages.

| Option | Meaning |
|---|---|
| `--live-db FILE` | Read the six counts of a running album: its database (read-only) and `/api/library` on 127.0.0.1. One of `--live-db` and `--backup` is required. |
| `--backup PATH` | The `album-backup` folder to rehearse. |
| `--verify-media` | With `--backup`, estimate the extra time and verify all restored media. Requires [an enabled backup](../flows/backup-and-restore.md#check-every-photo-file). Off by default. |
| `--report-dir DIR` | With `--backup`, save the optional result in `.ourdays-drill.json` in an existing private directory outside the backup and site. See [how to display it](../flows/backup-and-restore.md#show-the-result-in-backup). |
| `--scratch DIR` | An existing private folder outside the backup for the temporary copy. Required with `--backup`. |
| `--port N` | Port of the running album for `--live-db`. Default 8770. |
| `--catalog /assets/PATH.json` | The verified catalog path of an older backup that has no version. Only with `--backup`; refused with a version 2 backup. |

- The command rehearses the restore in scratch space and removes the temporary copy. It leaves the backup and live album unchanged. It checks the work folders first. With `--report-dir` a setup error preserves the previous report. A later interruption records an incomplete check when possible. Remove only that report to clear the display.
- Exit codes are 0 for live counts or a verified restore, 1 for a failed check, 2 for invalid options and 3 for counts from an older, unverified backup with an explicit catalog. Do not treat 3 as a verified restore.

## Server commands

`shared_edits.py` is the album service in `album/hosting/`. With no command it runs the service. The other forms are one-shot commands. Run them as the account that owns the album, with the setup Python.

Defaults when an option is left out: `--db /var/lib/family-album/edits.sqlite3` and `--webroot /srv/family-photos/current`. For a home album give `--db FOLDER/album.sqlite3` and `--webroot FOLDER/web`. Forms that take only `--db` (`add-admin`, `remove-admin`, `list-admins`, `homes-set`, `focus-add`, `review-add`) use the folder of the database as the web folder. A missing database stops the program with a message (exit 1), or with `Invalid database` (exit 2) for the forms that use `argparse` to check it.

### shared_edits.py (serve)

`shared_edits.py [--webroot DIR] [--db FILE] [--port N] [--uploads]`

Runs the service on 127.0.0.1, default port 8767, with the daily backup check. `--uploads` turns on the upload routes. A managed server runs this behind a web server. A home album does not use it: `home_album.py` runs the service itself.

- Changes data: yes (the database, and creates tables on first start; an older database is upgraded; a newer one needs newer code).
- Dry run and undo: none. Stop the process to stop the service.

### shared_edits.py add-admin NAME [--db FILE]

Creates an administrator, or sets a new password for the name. Asks twice for the password in the terminal. When standard input is redirected, the command prints a notice on standard error and reads two lines from standard input. Supply the same password on both lines. Password: at least 10 characters. Name: up to 30 characters, letters, digits, space, `.`, `'`, `-`. The running service sees the change at once.

- Changes data: yes. Dry run: none. Undo: `remove-admin`.
- Exit codes: 0 done; 1 message (no database, bad name, passwords differ or too short, no password given).

### shared_edits.py remove-admin NAME [--db FILE]

Removes an administrator. With none left, the shared setup password of older installations works again. A setup code is never made again: use `add-admin`.

- Changes data: yes. Dry run: none. Undo: `add-admin NAME` with a new password.
- Exit codes: 0 removed; 1 `Administrator not found` or no database.

### shared_edits.py list-admins [--db FILE]

Prints the administrator names, one per line, or a note that none exist. Changes data: no. Exit 0, or 1 without a database.

### shared_edits.py hash-password

Asks twice for a password and prints a hash line for the shared setup password file of an older installation (`FAMILY_ALBUM_ADMIN_PASSWORD_FILE`). Stores nothing. Same password rules as `add-admin`. Exit 0, or 1.

### shared_edits.py homes-set FILE [--db FILE]

Stores the family file's `homes` and `grouping.awayKm`, `grouping.bridgeKm`, `grouping.weeklyHomeGroups` in the database for the trip rule. `FILE` is a family settings file, or `-` for standard input. Prints the number of homes stored (never where they are), or `No homes stored: the trip rule is off` for an empty list.

- Changes data: yes (four rows of the `settings` table). Dry run: none. Undo: run it again with the earlier file. Home albums run it themselves at every start.
- Exit codes: 0; 1 `Nothing was changed: ...` for a bad file.

### shared_edits.py focus-add FILE [--apply] [--db FILE]

Stores where crops of photos keep faces. `FILE` has one JSON object per line: `{"photo": ID, "x": 0..1, "y": 0..1}`. A later line for the same photo replaces the earlier one.

- Changes data: with `--apply` only (table `photo_focus`). Dry run: the default, it checks and counts. Undo: apply a corrected file.
- Exit codes: 0; 1 `Nothing was stored: ...`.

### shared_edits.py review-add FILE --source NAME [--db FILE]

Queues photos for the administrator's "Needs review" list. `FILE` has one JSON object per line: `{"kind": "document" or "sensitive", "photo": ID, "score": 0..1}`. It hides nothing. A photo already proposed for a kind is not proposed again. If any line is malformed nothing is added.

- Changes data: yes (table `review_items`). Dry run: none. Undo: the administrator decides each item on the admin page.
- Exit codes: 0 with `Added for review: N; already known: N`; 1 `Nothing was added: ...`; 2 when `--source` is missing.

### shared_edits.py people-faces [--db FILE] [--webroot DIR] [--apply]

Counts the saved face links that a People answer would get, and with `--apply` saves them in one transaction. Prints one JSON object of counts. Run the dry run first and compare the counts; apply only after a verified backup.

- Changes data: with `--apply` only. Dry run: the default. Undo: none; restore the backup.
- Exit codes: 0; 1 `Could not verify the album or face index. No links saved.`

### shared_edits.py stacks-auto [--db FILE] [--webroot DIR] [--apply]

Stacks groups of near-identical photos automatically. Photos are not hidden: one photo is shown and the others stay one tap away. Prints JSON that includes the batch name (`auto-<time>`) and counts.

- Changes data: with `--apply` only. Dry run: the default. Undo: `POST /api/admin/stacks/undo` with the batch name, or `shared_edits.py stacks BATCH --withdraw`.
- Exit codes: 0; 2 `Invalid database`.

### shared_edits.py scenes-auto [--db FILE] [--webroot DIR] [--apply]

Plans the automatic stacks again and replaces only automatic stacks that nobody has touched. Prints JSON.

- Changes data: with `--apply` only. Dry run: the default. Undo: `POST /api/admin/stacks/undo` with the batch name of the form `scene-<24 hex>`.
- Exit codes: 0; 2 `Invalid database`.

### shared_edits.py stacks-relink [--db FILE] [--webroot DIR] [--apply]

Puts stacks back with their photos after photos moved to another event. Prints JSON counts (`stacks`, `moved`, `trimmed`, `ended`, `applied`).

- Changes data: with `--apply` only. Dry run: the default (counts only). Undo: none.
- Exit codes: 0; 2 `Invalid database`.

### shared_edits.py stacks BATCH [--db FILE] [--webroot DIR] (--apply | --withdraw) [--before-year YEAR]

Previews, applies or withdraws a batch of expandable stacks. `BATCH` is a name of 1 to 80 letters, digits, `_` or `-`. Without `--withdraw`, reads a JSON list of `{event, cover, alternate}` rows from standard input and needs `--before-year` (the first year to exclude). Without `--apply` it previews.

- Changes data: with `--apply` or `--withdraw`. Dry run: the default. Undo: `--withdraw` deletes the stacks of the batch (prints `{"withdrawn": N}`).
- Exit codes: 0; 2 for a bad database, batch name or missing `--before-year`.

### shared_edits.py archive-fold [--db FILE] [--webroot DIR] [--apply] [--undo]

Copies the events of the first archive (album files built once) into the database with every id kept. Without `--apply` it only checks, on a private copy, that the album would come out identical. With `--apply` it first writes `edits-before-archive-fold.sqlite3` next to the database, writes, checks again and takes the step back on any difference. `--undo` returns to the album files while they exist.

- Changes data: with `--apply`. Dry run: the default. Undo: `--undo`.
- Exit codes: 0 with a JSON report; 1 with a message on standard error (for example `The album would not come out the same: nothing was changed`); 2 for a bad database.

## Regrouping scripts

These four scripts read and change a running album through its HTTP routes, by default at `server.url` of the family file. Run them from `album/` with the family file in place; each loads it when it starts. `--base URL` overrides the address. They fit a managed album; each is a dry run unless it says otherwise.

### album/plan_regroup.py

`plan_regroup.py [--base URL] [--out PATH]`

Reads the live album and writes a trip regrouping plan as `PATH.md` and `PATH.json` (default `data/regroup-plan-<today>`). It joins the pieces of each trip, adds photos without a place that show a traveller, and proposes titles.

- Changes data: it writes only the two plan files. The album is not touched. Dry run and undo: not needed. Exit 0.

### album/apply_regroup.py

`apply_regroup.py PLAN.json [--apply] [--base URL]`

Applies a plan from `plan_regroup.py` through the album's absorb and move routes. A trip whose events changed since the plan was written is skipped. Prints `DRY RUN` or `APPLIED` with counts.

- Changes data: with `--apply` only. Dry run: the default. Undo: each target event records what it absorbed, so the result can be undone through the album (see `album/skills/album-organize-events/SKILL.md`).
- Exit 0, also when single trips fail (they print `FAIL`).

### album/regroup_home_places.py

`regroup_home_places.py [--apply] [--base URL]`

Moves photos that have coordinates near home but sit in an event without a place into that week's home group (or that day's, when `grouping.weeklyHomeGroups` is false).

- Changes data: with `--apply` only. Dry run: the default. Undo: none stated; moves go through the album's move route.
- Exit 0.

### album/regroup_trip_home.py

`regroup_trip_home.py [--departure-days] [--confirmed EVENT ...] [--apply] [--base URL]`

Moves photos taken at home out of trips into the home group of their day. `--departure-days` also moves photos at home that show a traveller. `--confirmed EVENT` also moves the photos without coordinates in those trips; use it only after the owner confirmed that the people in them stayed home. Only uploaded photos can move.

- Changes data: with `--apply` only. Dry run: the default. Undo: the same move operation with `onTrip`, see `album/skills/album-organize-events/SKILL.md`.
- Exit codes: 0; 1 for an unknown option, an unknown trip id or when the service does not know where home is (store it with `homes-set`).

## Page builds and previews

### album/build_locales.py

`build_locales.py` (no options). Writes the Ukrainian copies of the English pages in `dist/` and `locale-data.js`, and writes the family members from the settings file into `dist/family-filter.js` and `dist/locale.js`. Prints translations no page uses.

- Changes data: yes, tracked files in the checkout. Commit `family-filter.js` and `locale.js` only with the example family in them.
- Dry run and undo: none; use git.

### album/refresh_static_frontend.py

Builds the pages into a tree. `home_album.py` and `local_album.py` call its `frontend()` function on a copy. Run as a program it expects an existing built tree `album/deploy/` with `index.html` and `data/static-build-report.json`, and refreshes it for a managed server. It writes into `deploy/`.

- Changes data: yes (`deploy/`, the report file). Dry run and undo: none. A missing tree stops it with a Python error.

### album/tv_preview.py

`PORT=N HOST=ADDR ALBUM_SITE=URL tv_preview.py`. Serves `dist/` and passes read requests for album data, photos, videos, approved highlights and their music and videos to the album at `ALBUM_SITE` (default `server.url`). Defaults `127.0.0.1:8769`. Open `/tv.html`, `/index.html` or `/uk.html`. Read-only. Stop with Ctrl+C. Exit codes: none set.

## Helpers

### album/hosting/agent_upload.py

The helper an assistant runs on a family member's computer. Standard library only. A copy with the family's address is served at `/agent_upload.py`.

| Form | Meaning |
|---|---|
| `upload FOLDER [--server URL] [--state FILE] [--ca-file PATH]` | Sends the photos of an export to the album in batches, waits for the checks and writes a plan `family-upload-plan-<batch>.json` beside the state file for review. Publishes nothing. A rerun does not send files twice. HTTPS certificate checks cannot be turned off. |
| `publish PLAN` | Publishes a reviewed plan. The plan must contain `"approved": true`. Writes `PLAN.result.json`. |

- Changes data: yes (uploads; publishing adds events). Dry run: `upload` publishes nothing. Undo: none in the helper; the admin page hides or deletes.
- The downloaded copy keeps the address and allowed hosts from the album that supplied it. Only a source checkout reads the local family settings. The address must be an allowed host or loopback. A failed connection exits with code 1 and shows the address to check, including the port. Use `--server` with `upload` to choose another allowed address. The generated guide includes the port. If an address is unknown or the log belongs to a different folder or album, the helper stops with a one-line hint. Use the same folder, server and `--state` file to resume.

### album/privacy_worker.py

`privacy_worker.py MODELS [--verify | --self-test | --scores-v1 | --precompute DEST]`. The local screening worker for uploads. `--verify` checks the pinned size and digest of the model files (`CLIP_FILES` or `vision_model.onnx` + `prompts.f32`, plus `320n.onnx`). `--self-test` also classifies a synthetic grey JPEG and rejects invalid bytes. `--scores-v1` runs the binary length + 16-byte request ID + JPEG pipe protocol returning nine numeric scores per image (used by the current service; omitting it uses the legacy one-word protocol). Where supported by setup, `--precompute DEST` encodes the fixed prompt vectors offline into `clip/prompts.f32` and the optional competition tables beside it (`pets.f32`, `id_card.f32`, `outdoor.f32`, `private_scene.f32`, `bare.f32`, `bare_small.f32`). Needs no network. Changes data: only `DEST` and its companion `.f32` tables with `--precompute`. Exit codes: 0; 2 `Screening unavailable...`. Setup is in `album/SETUP.md` and `album/hosting/README.md`.

### Recognition modules

Optional people recognition. They run in a separate environment from the album, as `python -m recognition.NAME` from `album/`. See [recognition](../parts/recognition.md). Name and purpose:

| Module | Purpose |
|---|---|
| `recognition.models --models DIR [--fetch]` | Verify the two pinned model files; `--fetch` downloads missing ones. Exit 0, or 2 on a missing or wrong file. |
| `recognition.build_index --db FILE --webroot DIR --detector FILE --recognizer FILE [--workers N]` | Build the people index beside a stopped album. |
| `recognition.read --faces PATH --list LIST --models DIR [--workers N]` | Read faces for a list of photos into a private table. Exit 0, 2 (models), 3 (failure). |
| `recognition.plan --faces FACES --input IN.json --output OUT.json` | Plan review cards from readings. Exit 0 or 3. |
| `recognition.prepare_checks --webroot DIR --db FILE [--save] [--expected-pools U C]` | Prepare one review draw; prints counts, saves only with `--save`. |
| `recognition.standin GEOMETRY OUT` | Dry run on the made-up demo's face positions (from `local_album.py --demo-positions`). |
| `recognition.rebuild_check` | A check on made-up readings, run like a test. |

## scripts/

Run from the repository root unless noted. Each file is listed once. See [scripts and demo](../parts/scripts-and-demo.md) for the grouping.

| File | Purpose | Options | Changes data | Dry run, undo | Exit codes |
|---|---|---|---|---|---|
| `build-app.sh` | Build the Mac app `build/Our Days.app` with an ad hoc signature. Needs macOS command line tools. | none | Writes `build/`. | none | 1 for a missing tool or a failed step |
| `sign-app.sh` | Helper sourced by the Mac builder and packager. | Signing environment described in [Mac signing](../Package-preview.md#mac-signing-on-the-release-mac) | Signs the app and prepares the Mac ZIP and installer (`.dmg`). | Ad hoc by default | 1 on failure, 2 for incomplete settings |
| `test-app-signing.sh` | Verify a local build and simulate Apple responses. | none | Temporary files in `build/`. | No Apple submission | 0 passed, nonzero failed |
| `build-places.py FOLDER` | Rebuild `album/locales/places.json.gz`, the offline place list for trip names, from GeoNames files downloaded by hand into an empty FOLDER (`cities15000.zip`, `admin1CodesASCII.txt`, `alternateNamesV2.zip` from download.geonames.org). Run it with `python3 -I`. Reads the files only, runs nothing from them. | none | Writes the place list | Compare with git | 0 written, 1 missing or unreadable file |
| `check-architecture.py` | Fail on new architectural boundary violations in `album/hosting/` and `album/recognition/` (top-level import loops, function-local import loops, non-owner SQLite table writes, and `recognition` importing `hosting`) compared against `scripts/architecture-exceptions.txt`. | `--write` removes fixed exceptions (never adds new ones); `--moved OLD NEW` (repeatable) carries only `OLD`'s existing exceptions to `NEW` after splitting a file and drops entries `OLD` no longer needs | Only `--write` / `--moved` write `scripts/architecture-exceptions.txt` | without `--write` or `--moved` | 0 pass; 1 new violation(s) |
| `architecture-exceptions.txt` | Baseline list of pre-existing architectural exceptions read and shortened by `check-architecture.py`. Not run directly. | none | Read/shortened by `check-architecture.py --write` | none | n/a |
| `check-docs.py` | Check this documentation: links, front matter, and that every route, table, setting, command, script and workflow in the code is described. Reads files only. | `--write` regenerates `docs/llms.txt` when nothing is wrong; `--for <file>` checks nothing and lists the pages that describe or mention that file, with line numbers | `docs/llms.txt` with `--write` | without `--write` | 0 no problems; 1 problems listed or no such file; 2 wrong use |
| `check-install.py ORIGIN` | Read-only probe of nine routes of a running album. | `--ca-file PATH` public authority for one check, https only | No | none | 0 all pass; 1 any failure; 2 bad origin |
| `check-private.py` | Look for private data in the change since `origin/main`, its commit messages and the whole checkout, before a push or a merge. Family words, birthdays and phone numbers come from a list outside the repository and are never printed. A birthday is found in every usual form. | `--init` makes the empty list; `--words FILE`; `--base REF`; `--text FILE` checks a text before posting (`-` reads standard input) | `~/.ourdays-private/words.txt` with `--init` | without `--init` | 0 nothing found; 1 something to look at; 2 incomplete, for example no word list |
| `move_code.py PLAN` | Move whole definitions of one Python file into new files, as a plan in `scripts/moves/` says. | `--check COMMIT` proves that the checkout is that commit plus the plan, and that each definition is there once with the same text | Without `--check`: the files of the plan. A line that does not fit stops it before it writes | git | 0 done or proved; 1 a difference |
| `check-size.py` | Fail when a source file is over 1,000 lines or 64 KB, or a file listed in `size-limits.txt` is over its own ceiling. Generated pages are left out. | `--write` lowers the ceilings of files that became smaller; it never raises one | Only `--write` writes `scripts/size-limits.txt` | none | 0 pass; 1 a file is over its limit |
| `run-tests.py [SUITE …]` | Run the album's Python tests in small groups on several processor cores. `--part 1/2` and `--part 2/2` share them between two computers. Counts them, and fails when a test that was found did not run. As in CI, a file opened without naming its encoding is an error. A group that fails beside others runs once more alone and is named. Every skipped test is a line with its reason; a reason that is not in `scripts/skips.py`, or does not hold on this computer, fails the run. With `OURDAYS_SKIPS=none` no test may be skipped. | `--jobs N` (default: the cores, at most 8) | Temporary data of the tests | none | 0 all passed; 1 a failure, a missing test or a skip that is not allowed |
| `check-journey.sh` | Full fictional weekend check with Chrome rendering. Sets `OURDAYS_JOURNEY=1` and runs `check-weekend.sh --service`. | none | Temporary data | none | as `check-weekend.sh` |
| `check-resume.py` | Interrupt and resume a 1,001-file Swift transfer to a temporary album. Needs Swift and Pillow. | none | Temporary data | none | 0 pass; non-zero on any failure |
| `check-connect.py` | Connect the engine of the Mac app with a code to a temporary album and send photos over the encrypted port. Closes the port, changes the certificate and removes the computer in between, closes the app after the last photo and goes on with a new computer. Without a code it compares the calls with `Fixtures/ImportPreview5.json`. Needs Swift and the album environment. | `--keychain` also writes one entry into the login Keychain and removes it (always on GitHub's machines) | Temporary data | none | 0 pass; non-zero on any failure |
| `check-tv-browser.py [CHECKOUT]` | Test the staged TV launcher and TV page in headless Chrome on two loopback ports. | `CHECKOUT` path (default this repository); `CHROME` env | Temporary data | none | 0 pass; Python error on failure |
| `check-admin-browser.py` | Test the admin, album, event and upload pages against `local_album.py` in headless Chrome: every menu entry and tool in English and Ukrainian at 1280 and 375 px, every confirmation dialog, Family edit/cancel/save/unsaved-leave flows, and Overview Done and backup-reminder flows. Fails on any JavaScript error, unhandled rejection, empty page, sideways scroll or English sentence on Ukrainian pages. | `CHROME` env | Temporary data | loopback only | 0 pass; Python error on failure |
| `check-videos.py` | The whole way of a video on an invented library: the engine of the Mac app, a temporary album, FFmpeg, text recognition, the real privacy check and Chrome. It stops in a video and goes on, sends the library again, sends a smaller copy from a second library, plays every video, and confirms the names that the album suggests for two drawn people in a film, from their drawn photos, with the real face reader. Needs a Mac with Swift, Node and the readers of `setup_readers.py`. About 2.5 minutes. | `--readers MARKER` (default: the file that `setup_readers.py` wrote); `--measure` sends one minute in 1080p, one in 4K and one with two drawn people instead and prints time and memory; `--slow` does it with 20 seconds of each on the slower cores of the Mac, adds ten photos during the 4K copy and prints how near each step came to its time limit, and makes the copy of one minute of DVD and one of tape; `CHROME` env | Temporary data | none | 0 pass; assertion error on failure |
| `drawn_people.py` | Draws the invented people for `check-videos.py`. Not started by itself. | none | nothing | none | none |
| `play-videos.mjs ADDRESS PROFILE` | Open an album in headless Chrome, play every video in it and print what played as JSON. Started by `check-videos.py`. | `ADDRESS`, an empty folder for the browser; `CHROME` env | The browser folder | loopback only | 0; a Node error on failure |
| `check-weekend-service.py CLIENT` | Run the Swift `WeekendChecks` client against a temporary album and real text recognition. Run through `check-weekend.sh --service`. | `CLIENT` path; `OURDAYS_JOURNEY`, `CHROME` env | Temporary data | none | 0 pass; assertion error on failure |
| `check-weekend.mjs CLIENT` | Run the same client against a small contract double in Node. | `CLIENT` path | Temporary data | none | 0 pass |
| `check-weekend.sh [--service]` | Build `WeekendChecks` and run `check-weekend.mjs`, or with `--service` `check-weekend-service.py`. | `--service` | Temporary data | none | 2 for another argument |
| `icon.swift DIR` | Write the app icon PNGs (16 to 512 pixels, 1x and 2x) into DIR. Called by `build-app.sh`. | `DIR` | Writes DIR | none | Swift failure |
| `library-check.sh` | Build the Mac app and open it with `--library-check` (see [LibraryCheck](../LibraryCheck.md)). | none | Writes `build/`; the app reads Photos metadata | none | 1 for a failed build |
| `measure-large-album.py` | Measure SQLite query latency and RSS memory on an invented large album (default 100,000 photos across 2,000 events, 1,500 held photos, 500 videos) for before/after architecture comparisons. Needs Pillow (`album/hosting/requirements.txt`). | `--photos N`, `--events N`, `--held N`, `--videos N`, `--batches N` | Temporary data (removed on exit) | none | 0 pass |
| `measure-names.py FOLDER` | Hide the photo library's names on a fifth of the photos of an album copy, let the album learn from the rest and name them, five times. Prints how many faces it names rightly, wrongly, asks about or leaves, by age and by time to the nearest known photo; which photos would go in by themselves, and why the others with a sure name do not; the exam of the album beside the first one and other variants; on how many occasions each person is surely twice on one photo, and what that holds back; and the same with other limits. Only shares and counts, also in an error. Needs `album.sqlite3`, `album.sqlite3.readings-v2.sqlite3` and `web/` in FOLDER, not the pictures. Start it with `album/.venv/bin/python -B`; it needs NumPy. | a copy of the album folder, `--web FOLDER`, `--quick` without the other limits | A temporary folder inside FOLDER, removed at the end | none | 1 with the reason |
| `measure-speed.py` | Measure home-album speed on made-up libraries of 1,000, 10,000 and 50,000 photos (see [speed measurements](speed.md)). Needs the setup Python environment. | `--sizes N ...`, `--no-ocr`, `--json` | Temporary data | none | 0 pass; assertion error on failure |
| `measure-weak-host.py` | Measure Preview 6 inside Docker under weak home-computer limits (`--cpus=1`, `--memory=2g` and `1g` with no swap) using invented drawn-face photos and synthetic short videos (Part 1: first import of 300 named photos + 10 short videos; Part 2: upgrade second reading of 300 waiting photos + 10 waiting videos; Part 3: 30-minute quiet evening; Part 4: mid-run container restarts verifying nothing is lost or done twice). Used by `weak-host.yml`. | `--part 1\|2\|3\|4\|all`, `--memory 2g,1g`, `--cpus 1`, `--photos N`, `--base-photos N`, `--videos N`, `--video-seconds N`, `--idle-minutes N`, `--out DIR` | Disposable Docker containers/volumes and `--out` report files | none | 0 pass; non-zero on failure or timeout |
| `weak_host_parts.py` | Helper module for `measure-weak-host.py` implementing Parts 2, 3, and 4, zero-overhead Linux host cgroup v2 sampling, and unified Markdown reporting. | imported by `measure-weak-host.py` | No | none | — |
| `test_measure_weak_host.py` | Unit tests for `measure-weak-host.py` and `weak_host_parts.py` (cgroup parsers, host cgroup reader, latency summaries, batching, and Parts 1–4 Markdown comparison tables and alerts). Needs no Docker. | none | No | none | unittest codes |
| `package-windows.py --published DIR --out DIR` | Make the Windows ZIP from a finished `dotnet publish` folder, with the licence, the guide and Microsoft's notices. Used by `package-preview.sh` and by the workflow `windows-package.yml`. | `--published`, `--out` | Writes `OurDays-Windows-x64.zip` and `SHA256SUMS-Windows.txt` to the `--out` folder | none; delete the two files | 1 when the program, a notice or an exact pack version is missing |
| `package-preview.sh TAG\|--rehearse` | Build the Mac and Windows packages from the committed HEAD, run both importer checks, make the Mac installer, zip files and `SHA256SUMS.txt` in `build/<label>.<random>/assets`. For a signed tag, see [Mac signing](../Package-preview.md#mac-signing-on-the-release-mac). This sends the Mac ZIP and the installer to Apple. Never tags, pushes or publishes. Needs an Apple Silicon Mac and .NET. | `v0.1.0-preview.N` tag or `--rehearse` | Writes `build/` | `--rehearse` uses no tag | 2 for wrong platform, argument or a checkout that is not the clean tag |
| `album-service.py` | Manage a [new standalone background album](../Home-service.md) from a reviewed checkout (`launchd` on macOS, `systemd --user` on Linux, Task Scheduler on Windows). | `install`, `start`, `stop`, `status`, `update [--full] [--proxy-url URL]`, `recover` ([after an update that was cut off](../Home-service.md#when-something-goes-wrong)), `remove`, `erase [--backup PATH]`, `readers-only --readers-folder DIR` (downloads and checks the reader files, no service); `install` and `update` take `--manual-readers` or `--readers-folder DIR` (plus `install` options `--admin NAME`, `--password-stdin`, `--backup-folder DIR`, `--restore BACKUP` ([fill the new album from a backup](../Home-service.md#restore-a-backup), without any question), `--lan`, `--https`, `--address`, `--port`, `--family`, `--folder`, `--boot`, `--manual-readers`, `--cert-file`, `--key-file`, `--proxy-url`) | User startup job, `~/.ourdays-service`, `~/.ourdays-readers`, and the album folder (`remove` keeps data; `erase` permanently deletes the retired album after `remove` and an interactive `ERASE` confirmation, plus the named backup destination when `--backup` is given, while preserving `recognition-history/`). | First install refuses a non-empty album folder and prompts for an administrator. [Family address options](../parts/album-service.md#choosing-the-family-address) include local proxy and direct HTTPS. Version-only updates stay online; `update --full` runs the snapshot-and-rollback procedure. `erase` lists every path and count before asking for `ERASE`. | 0 on success, 2 for a background processing warning from `status`, 1 on refusal or failed check |
| `check-readers.py` | End-to-end offline verification of a provisioned `~/.ourdays-readers` environment on loopback: starts a temporary `home_album.py` instance with `HF_HUB_OFFLINE=1`, checks `/api/admin/ready` (`documents`, `privacy`, `faces` all `done`), uploads synthetic images and an OCR invoice, and verifies live face generation indexing. | none | Temporary fictional album (removed on exit) | Requires completed `album/setup_readers.py` and Tesseract with `eng` | 0 pass; non-zero on failure |
| `check-docker.py` | Try an album in Docker the way a family uses it: start the previous version with `docker compose up`, add made-up photos and hide one, back up, update to the committed HEAD, back up again, move the album to the ready image with `docker/compose.yaml` alone, start a new album from that file, update it and go back by writing another version, look at the demo, and restore into a new, empty album (or test a prebuilt local image tag directly with `--image TAG`). After the update and the restore the same photos, originals and hidden photo must be there. The restored album then starts on another port and with HTTPS, and Docker must call it healthy each time. Changes that are not committed are left out. | `--previous REF` (default: the newest release with an image, otherwise the commit before); `--image TAG` test a prebuilt local image tag directly without rebuilding; `--keep-image TAG` tag the built HEAD image and keep it for inspection; `--port N` (default 8770; the next one must be free too); `--linux` also tries `compose.linux.yaml`, only for Docker on a Linux computer; `--outside ADDRESS` a public address of this computer whose call must be refused | Containers, volumes and images with names of its own (`ourdays-check-…`, and two versions `ourdays-check-…` of the ready image, which it makes here and never downloads), and a folder in `build/`, all removed on exit (except `--keep-image`) | none | 0 pass; 1 a step failed, with the log of the album; 2 a wrong option or a port in use |
| `inspect-docker-image.py IMAGE` | Inspect a built local Docker image: verify OCI labels (`source`, `documentation`, `version`, `revision`, and no misleading `licenses` label), confirm no recognition models or reader packages are bundled, measure unpacked and gzip-compressed sizes via `docker export`, and list installed Debian and Python packages. | `--version TAG`, `--revision SHA`, `--out FILE` | Writes `--out FILE` if given; runs a read-only `--network none` container | Needs Docker | 0 pass; non-zero on missing/wrong label or bundled model |
| `collect-image-sources.py` | Verify and collect Corresponding Source for built Our Days Docker images. `check IMAGE` reads packages strictly from the built image (`--network none`), verifies every Debian package has a named source (including statically linked `Built-Using` and `Static-Built-Using` sources) and `/usr/share/doc/*/copyright`, checks `/usr/share/common-licenses/` and `/opt/ourdays/` notices, verifies every Python package has licence files and checks wheel-bundled `*.libs/*.so*` against the reviewed list; without `--offline` it also verifies every Debian source on mirrors/`snapshot.debian.org`, CPython on python.org, PyPI sdists, and `pillow-heif` `build_libs.py` URLs. `collect` downloads and SHA-256-verifies all sources from the checked manifests and stages a layered `FROM scratch` source image (`Dockerfile.source` with separate Debian, Python, and Our Days/notices layers). | `check IMAGE [--manifest FILE] [--export-notices FILE] [--offline]`; `collect --manifest FILE ... --out-dir DIR [--notices FILE ...] --version TAG --revision SHA --created ISO` | `check` writes `--manifest`/`--export-notices`; `collect` writes `--out-dir` | Needs Docker for `check`, internet for online checks and `collect` | 0 pass; non-zero on missing source, notice, unreviewed wheel library, or checksum mismatch |
| `check-proxy-and-headless.py` | Extract the nginx and Caddy examples from [`docs/parts/album-service.md`](../parts/album-service.md), run each in front of a real `home_album.py` with made-up photos on Linux, and follow the dedicated headless Linux account steps with `--boot` and `--password-stdin`. Used by `proxy-and-headless.yml`. | `--proxies`, `--headless`, `--with-readers` (with `--headless`: install real recognition readers and report time, download, and space used) | Disposable temporary certs, loopback test IPs, album folder, and headless test account (all removed on exit) | Needs root (`sudo`) on Linux, `nginx`, `caddy`, `openssl`, `python3-venv` | 0 pass; 1 a check failed; 2 wrong options |
| `test-album-service.py` | Check the service supervisor and rollback with a fictional album. | none | Temporary folders, no native jobs | none | 0 pass |
| `test-service-update.py` | Check the space and the safety of the rollback copy on a disk that cannot clone files. | none | Temporary folders, no native jobs | none | 0 pass |
| `test-service-setup.py` | Check that the installer stops before any download when something is missing, and restores a made-up backup. | none | Temporary folders, no native jobs | none | 0 pass |
| `rehearse-install.py` | Follow the starter commands in an empty directory with the example family: demo, check, empty home album, administrator, restart, sign-in. Needs the setup environment. | none | Temporary data | none | 0 pass; non-zero on failure |
| `rehearse-update.py` | Upgrade and rollback drill with generated data: by default runs the local Preview 2 drill; with `--service --from TAG` runs the full 5-step real `album-service.py` update, video, failed-update rollback, and backup-restore drill on a clean Linux host (`rehearse-update.yml`). | `--service`, `--from TAG` | Temporary data (and disposable Linux user with `--service`, removed on exit) | Needs git history with the target tag; `--service` needs `sudo` on Linux | 0 pass; Python error on failure |
| `split-admin-page.py` | Repeatable Page 1–4 pure-move splits of `album/dist/admin.js` (`--page 1`: `admin-base`, `admin-training`, `admin-face-names`, `admin-filtered`, `admin-covers`; `--page 2`: `admin-people`, `admin-results`, `admin-held`, `admin-review`; `--page 3`: `admin-events`, `admin-dates`, `admin-series`; `--page 4`: `admin-imports`, `admin-settings`, `admin-summary`), plus byte-exact pure-move verifier against a base Git ref. | `--page 1\|2\|3\|4` (default `4`); `--apply` splits `admin.js` and updates `admin.html`; `--verify REF` proves every moved definition is identical text and exists once | `--apply` writes `album/dist/admin*.js` and `album/dist/admin.html` | `--verify REF` | 0 verified; 1 mismatch or syntax error |
| `split-album-client.py` | Repeatable pure-move split of `windows/Import/AlbumClient.cs` into `partial class` files (`AlbumClient.Admin.cs`, `AlbumClient.Exact.cs`, `AlbumClient.Delivery.cs`, `AlbumClient.State.cs`, `AlbumClient.cs`) plus byte-exact pure-move verifier against a base Git ref. | `--apply` splits `AlbumClient.cs`; `--verify REF` proves every moved line and class member is identical text and exists once with balanced braces | `--apply` writes `windows/Import/AlbumClient*.cs` | `--verify REF` | 0 verified; 1 mismatch or brace error |
| `stage-album.py --state DIR` | Run a disposable fictional album for testing a branch. Refuses root, a non-empty state folder, a state folder that other accounts can open, a folder inside the checkout and a checkout that has family files. Writes `demo-login` (mode 0600) into DIR and removes it at the end. | `--state DIR` required; `--port N` default 8871 | Temporary data in DIR | none | 0 on SIGTERM or Ctrl+C; 1 with a message on refusal |
| `stage-tv.py ORIGIN` | Build a private Samsung launcher staging folder under `build/samsung/` from `tv/`, with the album origin written in. | `--source DIR` default `tv/`; `--unsigned` also writes an inspectable archive | Writes `build/samsung/` | none | 2 for a rejected origin |
| `support-report.py` | Print a small JSON report of versions, with counts from a database. No network, no user text. | `--database FILE` read-only | No | none | 0; 1 database unreadable; 2 bad arguments |
| `test-stage-album.py` | Test `stage-album.py` and the check against it. | none | Temporary data | none | assertion error on failure |
| `test-support-report.py` | Privacy tests of `support-report.py`. | none | Temporary data | none | unittest codes |
| `test_check_private.py` | Tests of `check-private.py` on a made-up repository and word list. | none | Temporary data | none | unittest codes |
| `test_package_windows.py` | Tests of `package-windows.py` with made-up runtime packs. Needs no .NET. | none | Temporary data | none | unittest codes |
| `test_run_tests.py` | Tests of `run-tests.py` with small made-up suites. | none | Temporary data | none | unittest codes |
| `test_check_architecture.py` | Tests of `check-architecture.py` on synthetic repositories (top-level loops, local loops, table write ownership, `recognition→hosting`, `--write` ratchet) and on the real repo. | none | Temporary data | none | unittest codes |
| `test_check_size.py` | Tests of `check-size.py` on a made-up repository. | none | Temporary data | none | unittest codes |
| `test_check_docs.py` | Tests of `check-docs.py`: route headings, `verified` revisions, front matter headers/exceptions, and the pages listed by `--for`. | none | Temporary data | none | unittest codes |
| `test_inspect_docker_image.py` | Unit tests of `inspect-docker-image.py` (OCI label, stream size and zero-model checks) and safety checks on `.github/workflows/docker-image.yml` (manual trigger only, dry run default, `packages: write` isolated to `publish`, no foreign actions or second build in `publish`, no `:latest` tag). | none | No | none | unittest codes |
| `test_collect_image_sources.py` | Offline unit tests of `collect-image-sources.py` (Debian source/copyright validation, wheel allowlist and `build_libs.py` URL checks, `.dsc` SHA-256 parsing, multi-arch manifest merging, layered `Dockerfile.source` generation) and workflow checks on `docker.yml` (fast list check only) and `docker-image.yml` (source image pushed before runtime image). | none | Temporary folder | none | unittest codes |
| `test_check_proxy_and_headless.py` | Unit tests verifying nginx and Caddy block extraction, placeholder rendering from `docs/parts/album-service.md`, directory size sizing, and manual-only `--with-readers` gating in `proxy-and-headless.yml`. | none | No | none | unittest codes |
| `count-documents.py PATH` | Run the album's local document and screenshot check on a folder of photos or an album copy and print only aggregate counts by verdict and deciding reason (never paths, filenames, folder names or text). | `--readers DIR`, `--rule proposed\|legacy`, `--no-vision`, `--no-ocr`, `--workers N`, `--json` | Temporary JPEG copies only (removed on exit); target never modified | none | 0 |
| `test_count_documents.py` | Unit tests of `count-documents.py` covering folder mode, album-copy mode, JSON output, and verifying that no paths or filenames appear in output. | none | Temporary folder | none | unittest codes |
| `tell_us.py` | No command of its own: the last line of `try-demo.py`, and the lines to copy after a failed `album-service.py` command. Opens no connection. | none | No | none | n/a |
| `export-demo.py --out DIR` | Write the demo album as a folder of plain files for a website: album, TV page and admin page in English and Ukrainian, with an invented family. Builds a temporary album and saves its answers. What a visitor changes stays in the open tab. | `--photos-dir DIR` (repeatable) takes a folder with pictures and a `photos.csv`; a folder `waiting/` beside it fills Sort imports. Without it, drawn photos. `--family FILE`; `--short` for tests | Writes DIR. Replaces it only when it is empty or an earlier export; refuses links, the home folder and a folder around the repository | none | 0; 1 when the first screen is over 1.5 MB or the folder over 60 MB, or for a refused folder |
| `demo_media.py`, `demo_recognition.py`, `demo_layer.js`, `demo_admin_layer.js` | Parts of `export-demo.py`: photos and family, invented recognition numbers, and the two scripts that answer in the browser instead of a server. Not started by themselves. | none | nothing | none | n/a |
| `test_rehearse_update.py` | Unit tests of `rehearse-update.py` helpers and manual-only read-only workflow checks on `.github/workflows/rehearse-update.yml`. | none | No | none | unittest codes |
| `test-tv-launch.cjs` | Tests of `tv/launch.js` with `node --test`. | none | No | none | node codes |
| `test-tv-stage.py [SOURCE]` | Tests of `stage-tv.py`: allowed origins and the staged files. | optional widget folder | Temporary data | none | unittest codes |
| `try-demo.py` | Run the disposable demo, optionally in a temporary environment. | `--install`, `--check`, `--port N` (1024 to 65535, default 8770) | Temporary data | `--check` starts nothing interactive | 0; 1 when the check finds nothing in the demo or a probe fails; 2 for a wrong option or Python older than 3.12 |

## demo/

| Command | Purpose | Changes data |
|---|---|---|
| `node demo/weekend.mjs DIR` | Write the fictional weekend (nine drawn PNG files and `weekend.json`) into a new directory. Fails if DIR exists. | Writes DIR |
| `node demo/test.mjs` | Check the generated fixture. No dependencies or network. | Temporary folder |
| `python3 -B demo/test_reconnect.py` | Check a returning computer against a temporary album: counts requests and bytes. | Temporary data |
| `node demo/scans.mjs DIR` | Write six fictional scanned paper photos across two subfolders (`box-1994/`, `loose-prints/`) and `scans.json` into a new directory. Fails if DIR exists. | Writes DIR |
| `node demo/test_scans.mjs` | Check the generated scan fixture and its PNG `eXIf` chunks. No dependencies or network. | Temporary folder |
| `python3 -B demo/test_scans.py` | Check that the album reads each generated scan's EXIF date and keeps all six scans visually distinct. | Temporary folder |

## Native apps

Name and purpose only; the apps have their own pages.

| Command | Purpose |
|---|---|
| `swift run ImportChecks` | Mac importer checks: selection fixtures, SQLite compatibility, synthetic images. |
| `swift run OurDays --verify-demo` (add `--render-sample`) | Debug-only wizard check without Photos access. With `--render-sample` it also draws pages with invented people into `build/`, among them those of a connected person (`connected-*.png`). |
| `swift build --product ResumeChecks`, `WeekendChecks`, `VideoJourney`, `ConnectJourney` | Test programs used by `check-resume.py`, `check-weekend.sh`, `check-videos.py` and `check-connect.py`. `ResumeChecks PORT FOLDER interrupt\|resume\|replay`; `WeekendChecks PORT FOLDER initial\|late\|replay`; `VideoJourney PORT LIBRARY STATE STOP_AT` (leaves at that percentage of a video; 0 for never). |
| `dotnet run --project windows/Checks` | Windows importer engine checks (and on Windows, automated WPF `OurDays.exe` UI self-checks). Set `TMPDIR=/private/tmp` on macOS. |
| `python3 windows/check_service.py` | Run the .NET import engine against a temporary album on loopback. Needs Node, Tesseract and the album environment. |
| `python windows/check_ui.py` | On Windows: build and drive the real WPF `OurDays.exe` desktop window end-to-end against a disposable real album service (all 5 steps, mid-import close, Resume import, and repeat run). |
| `python windows/store_pictures.py --out FOLDER` | On Windows: take the eight pictures for the Microsoft Store page, four screens in English and in Ukrainian, from the demo and a disposable album. FOLDER must be new or empty. The workflow "Pictures of the Windows app" runs it. |

The built app also accepts `--library-check` and `--demo`.
