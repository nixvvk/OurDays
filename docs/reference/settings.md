---
title: Settings reference
summary: Every key of the family settings file, every environment variable, which settings can also be changed on the admin page, and which value wins.
type: reference
audience: [family, developer, agent]
sources: [album/album_config.py, album/config/family.example.json, album/config/README.md, album/readers.py, album/setup_readers.py, album/home_album.py, album/container.py, album/local_album.py, album/refresh_static_frontend.py, album/hosting/shared_edits.py, album/hosting/uploads.py, album/hosting/people_live.py, album/hosting/ffmpeg_tools.py, album/hosting/training.py, album/hosting/photo_turns.py, album/tv_preview.py, scripts/stage-album.py, scripts/check-weekend-service.py, scripts/check-tv-browser.py]
verified: bdb664e
---

# Settings reference

The family settings file is one JSON file that says who is in the family, where home is, how photos are grouped and where the album runs. A few values can also be changed on the admin page; where both exist, the admin page wins for those values.

## The family settings file

- The file is `album/config/family.json`. Git ignores it. `album/config/family.example.json` is a made-up family to copy from.
- `album_config.load()` reads and checks it. A wrong value stops the program with a message that names the key.
- The file may start with a UTF-8 byte-order mark. Other encodings are refused.
- Keys that this page does not list are not checked and have no effect.
- Check a file with `python3 album_config.py config/family.json` from `album/` (see [commands](commands.md#albumalbum_configpy)).

### Which file is used

| Program | Used file |
|---|---|
| `home_album.py`, and `album-service.py install` for a new album | First match: the file given with `--family` (a missing one stops the start); `config/family.json` when it exists; `<album folder>/family.json` from an earlier start; for a new album, built-in settings: the title "Our Days", the caption "Family album", English and Ukrainian, no members, no homes. An album whose settings are gone stops and asks for `--family`. It never falls back to the example. |
| `local_album.py` | The file given with `--family`, default the example family. |
| Any other program that calls `album_config.load()` without a path | The file named by `ALBUM_CONFIG`, else `config/family.json`, else the example family. |
| The album service started from a checkout | `<web folder>/family-settings.json` (written by the page build), else `config/family.json`, else the example family. |

`home_album.py` does not use the file as it is. At every start it writes a copy to `<album folder>/family.json` (owner-only, outside the web folder) in which `server` is replaced:

- `server.url` becomes the album's address as printed at start (for example `http://192.168.0.23:8770`).
- `server.host` becomes that address without the scheme.
- `server.otherHosts` becomes the original `server.host` (without port) plus the original `server.otherHosts`.
- `server.ssh` is dropped.

### Keys

Type names: text = a short line (1 to 200 characters, no control characters, no `<` or `>`); labels = an object that maps a language code to text; date = `YYYY-MM-DD`; km = a number of kilometres.

| Key | Type | Required | Default | Effect | Reaches a browser |
|---|---|---|---|---|---|
| `site.languages` | list of two-letter codes, unique, not empty | yes | none | The languages of names and titles. The page build writes English and Ukrainian page copies only. | yes |
| `site.sourceLanguage` | one of `site.languages` | yes | none | The language that titles, names and photo tags are stored in. Every labels value must have this language. | yes |
| `site.title` | labels | yes | none | The album's name. | yes |
| `site.caption` | labels | yes | none | The line under the name. | yes |
| `site.uploadNote` | labels, each text up to 300 characters (may be empty) | no | `{}` | A line on the "Add photos" page next to the people tags. | yes |
| `site.festive` | true or false | no | `false` | Older switch. With no design, true means Christmas and false means Light. | yes |
| `site.design` | `light`, `dark` or `christmas` | no | from `festive` | Unknown values use Light. The explicit design takes precedence in the file. | yes |
| `members` | list | yes | none | The family. Use an empty list to add the first members from an importer over HTTPS. | yes, except `born` |
| `members[].id` | text of 1 to 32 characters: a small latin letter, then small letters, digits, `_` or `-` | yes | none | Permanent short id. Unique. Do not change it after photos exist. | yes |
| `members[].name` | labels | yes | none | Display name per language. A language without its own name shows the source-language name. | yes |
| `members[].aliases` | non-empty list of text | yes | none | Every name this person has in the photo libraries. Compared after Unicode normalisation (NFC), trimming and lower-casing. One alias can belong to one member only. | yes |
| `members[].born` | date or `null` | no | none | Checked, then kept in memory by `album_config`. No code reads it afterwards (see below). | no |
| `members[].kind` | `"person"` or `"pet"` | no | `"person"` | A pet has no birthday: the admin page keeps birthdays for people only. | yes (only when `"pet"`) |
| `members[].group` | `"family"`, `"relatives"`, `"friends"` (for a person) or `"pets"` (for a pet) | no | `"family"` (`"pets"` for a pet) | Groups people on the album page, TV filter and admin Family list. | yes |
| `homes` | list | no | `[]` | Where the family lived and when. Used for the trip rule and for grouping. | no |
| `homes[].id` | text of 1 to 32 characters, same pattern as `members[].id`, unique | yes | none | Short id. It appears in the ids of home events. | no |
| `homes[].name` | text | yes | none | Used in event titles such as "Porto · 7–13 July 2026". | no |
| `homes[].place` | text | yes | none | The place label of home events. | no |
| `homes[].lat` | number from -90 to 90 | yes | none | Latitude of the home city. A new album does not start with a home at exactly 0,0. | no |
| `homes[].lon` | number from -180 to 180 | yes | none | Longitude of the home city. | no |
| `homes[].from` | date or `null` | yes | none (`null` = no start) | First day at this home. | no |
| `homes[].until` | date or `null` | yes | none (`null` = no end) | Last day at this home. `from` must not be after `until`. Periods must not overlap. | no |
| `grouping.awayKm` | km, 1 to 2000 | no | `60` | A photo farther than this from the home of its day is "away". | no |
| `grouping.bridgeKm` | km, 0 to 20000 | no | `300` | Two trip days with one empty day between them join when their places are closer than this. | no |
| `grouping.coastKm` | km, 0 to 200 | no | `25` | A photo just off a country outline still gets that country within this distance. | in `family-settings.json` |
| `grouping.weeklyHomeGroups` | true or false | no | `true` | `true` groups photos taken at home by week. `false` gives each day at home its own event. | no |
| `server.url` | `http://` or `https://`, host, optional port, no path, no trailing slash | no | `http://127.0.0.1` | Where the album runs. Scripts on a computer call it. | host name only |
| `server.host` | host name, optional port | no | host of `server.url` | The host name the album expects in requests. | host name only |
| `server.otherHosts` | list of host names, no ports | no | `[]` | More names the album answers to. `agent_upload.py` refuses any address whose host is not one of these, the `server.url` host, the `server.host` name, `127.0.0.1` or `localhost`. | host names only |
| `server.ssh` | text of letters, digits, `.`, `_`, `@`, `-`; may be empty | no | `""` | An ssh name. `album_config.py FILE server.ssh` prints it. No other program in the repository reads it. | no |

Grouping keys other than the four listed are refused.

#### `members[].born`

`config/README.md` says this date is used to drop face matches dated before the person was born. The code does not do that. `album_config.load()` checks the date and no other code reads the value. Birthdays that the album uses are set on the admin page ("Family") and kept in the database table `person_birthday`.

### What leaves the album process

| Value | Where it goes |
|---|---|
| Site texts, `languages`, `sourceLanguage`, members (`id`, `name`, `aliases`, `group`, `kind` of a pet) | Every page, through `/api/settings.js` and the page build. |
| `grouping.coastKm` and the host names | `family-settings.json` in the web folder. Any device on the home network can download that file. |
| `homes`, `grouping.awayKm`, `grouping.bridgeKm`, `grouping.weeklyHomeGroups` | The album database only (table `settings`, keys `grouping.*`). Never in an answer of the service. |
| The whole file | `<album folder>/family.json` (home album) and `private/family.json` of a backup, both owner-only. |

## Settings the admin page can change

The admin page ("Just for us", then "Album settings" and "Family") stores its changes in the table `settings` of the album database.

| Admin page | Database key | File key it replaces |
|---|---|---|
| Album settings: name | `site.title` | `site.title` |
| Album settings: caption | `site.caption` | `site.caption` |
| Album settings: upload note | `site.uploadNote` | `site.uploadNote` |
| Album settings design | `site.design` and `site.festive` | `site.design` and `site.festive` |
| Family: names, aliases, birthdays, order | `members` (whole list) and table `person_birthday` | `members` |
| Homes and trips: home places & grouping rules | `grouping.homes`, `grouping.awayKm`, `grouping.bridgeKm`, `grouping.weeklyHomeGroups`, `grouping.custom` | `homes`, `grouping.*` (except `coastKm`) |
| Old photos section | `site.oldPhotosTitle`, as translated text | Old photos / Старі фото |
| Rotate photos | `photo.turn.<photo id>` (`0`..`3` clockwise quarter-turns, display-only) | none |
| Import identity | `albumId`, `generation` and the snapshot-only marker `restore.pending` | automatically managed |
| Backup: folder | `backup.folder`, `backup.home`, `backup.last` | none |

Limits on the admin page are stricter than in the file:

- Name up to 60 characters, caption up to 80, upload note up to 300. Texts may not contain control characters, `<` or `>`.
- The name and caption need the source language.
- A family member id: a small latin letter, then up to 30 small letters, digits or `-` (no `_`). The file allows `_` and one more character.
- A member name: up to 40 characters, no commas. An alias: up to 60 characters, no commas. At most 40 members and 30 aliases per member.

A member whose id the admin page refuses cannot be saved there until the id is changed.

Not changeable on the admin page: `site.languages`, `site.sourceLanguage`, `grouping.coastKm`, `server.*`. The page has no field for `grouping.bridgeKm` either. It sends the saved value back unchanged.

## Which value wins

| Setting | Rule |
|---|---|
| `site.title`, `site.caption`, `site.uploadNote`, `site.festive`, `site.design` | Saved settings override the file until reset. Design and the older switch are saved together. Older pages see the switch on only for Christmas. A change of switch on an older service also takes effect on upgrade. |
| `members` | Once saved on the admin page, the saved list replaces the file's list as a whole. There is no reset. |
| `homes`, `grouping.awayKm`, `grouping.bridgeKm`, `grouping.weeklyHomeGroups` | Once saved on the admin page ("Homes and trips"), the database values (`grouping.custom`) survive restarts of `home_album.py`. Before any admin edit (or after running `shared_edits.py homes-set` explicitly), the family settings file applies. |
| `grouping.coastKm`, host names | The file, read when the pages are built (every start of `home_album.py`). |
| `server.*` of a home album | The address of this start replaces the file's values (see above). |
| Which file | `--family` beats `ALBUM_CONFIG` beats `config/family.json` beats the example family (see "Which file is used"). |

A change to the file takes effect after the album is stopped and started again.

## Environment variables

| Variable | Read or set by | Effect |
|---|---|---|
| `ALBUM_CONFIG` | `album_config.load()` | Path of the family settings file when no path is passed. `local_album.py` sets it for the page build. |
| `ALBUM_SITE` | `tv_preview.py` | Album address to read data from. Default `server.url` of the family file. |
| `PORT` | `tv_preview.py` | Listening port. Default `8769`. |
| `HOST` | `tv_preview.py` | Listening address. Default `127.0.0.1`. |
| `OURDAYS_FFMPEG` | `readers.activate()`, `hosting/ffmpeg_tools.py` | Optional absolute path to `ffmpeg`, recorded in `<venv>/ourdays-readers.json` by `setup_readers.py` or set by hand. Setup, music import and highlight video export find ffmpeg the same way: this path, then `PATH`, then the usual folders (`/opt/homebrew/bin`, `/usr/local/bin`, `/usr/bin` and Homebrew's `ffmpeg-full`; on Windows the WinGet and Scoop folders of the account that runs the album). `ffprobe` is the one beside it, else the first found in the same places. A recorded path that is gone is skipped; one in a removed Homebrew version folder leads to the current version. `ffmpeg_tools.status()` tells service code what the pair can do: `state` is `ready`, `no-hdr` or `missing`, and `missing` lists the parts. Without ffmpeg music import, video export and taking videos (not announced to apps yet) are unavailable. |
| `OURDAYS_TESSERACT` | `readers.activate()`, `uploads.py`, `training.py` | Absolute path to a verified `tesseract` executable with English (`eng`) data, recorded in `<venv>/ourdays-readers.json` by `setup_readers.py`. When set, `uploads.py` runs that binary directly instead of searching `PATH`. |
| `OURDAYS_OCR_STATE` | `readers.activate()`, `training.py` | `'configured'` when `ourdays-readers.json` supplies a verified Tesseract binary, or `'missing'` when reader setup ran without Tesseract so **Admin → Settings → Is everything ready?** and Training report `needs` instead of `off`. |
| `OURDAYS_FACE_PYTHON` | `readers.activate()`, `hosting/people_live.py` | Absolute path to the isolated Python executable (`~/.ourdays-readers/<key>-*/venv/...`) used by the live background face reader. Can also be set manually with `OURDAYS_FACE_MODELS` on `--manual-readers` installations. |
| `OURDAYS_FACE_MODELS` | `readers.activate()`, `hosting/people_live.py` | Absolute path to the folder holding the SHA-256-verified YuNet and SFace `.onnx` face models (`~/.ourdays-readers/<key>-*/face`). Paired with `OURDAYS_FACE_PYTHON`. |
| `OURDAYS_FACE_STATE` | `readers.activate()`, `training.py` | `'ready'` or `'failed'`, recorded after `readers.activate()` runs the startup synthetic face self-test (`readers.py --test-faces`). |
| `OURDAYS_PRIVACY_DIR` | `readers.activate()`, `uploads.py` | Absolute path to the verified screening worker root (`~/.ourdays-readers/<key>-*`, holding `privacy_worker.py`, `venv/` and `clip/`). Overrides `<database dir>/privacy` when set. |
| `OURDAYS_PRIVACY_STATE` | `readers.activate()`, `uploads.py`, `training.py` | `'ready'` or `'failed'`, recorded after `readers.activate()` runs the startup synthetic privacy self-test (`privacy_worker.py --self-test`). When `'failed'`, activates and enforces `privacy_gate` so new uploads wait for review instead of failing open. |
| `OURDAYS_HOME_ADDRESS`, `OURDAYS_PORT`, `OURDAYS_APPS_PORT`, `OURDAYS_HTTPS`, `OURDAYS_NETWORK` | `container.py` | Only in Docker: the address at home, the port, the port for the import apps, HTTPS, and `host` for the computer's own network. `compose.yaml` and `compose.linux.yaml` pass them on. See [commands](commands.md#docker-on-the-home-network). |
| `OURDAYS_BACKUP` | `compose.yaml` | Only in Docker: the folder of this computer for the backups, seen in the container as `/data/backup`. Default `./backup`. |
| `OURDAYS_DRILL_DIR` | `Backup.drill_status` | Absolute private local directory holding the optional restore report. Defaults to the database directory. Choose a directory outside the web root and off the backup share. |
| `OURDAYS_BACKUP_MEDIA_DIGESTS` | `Backup._locked_run`, `restore_check.py` | Set to `1` to compare each media file against the source and record digests for `--verify-media`. Off by default. |
| `OURDAYS_BACKUP_FAMILY` | `Backup.private_config` | Absolute path of the private family file that a managed server copies into its backups. `home_album.py` does not need it: it sets the path itself. |
| `FAMILY_ALBUM_ADMIN_PASSWORD_FILE` | `shared_edits.py` | Path of the shared setup password file of older installations. Default `/etc/family-album/admin-password`. |
| `CHROME` | `check-tv-browser.py`, `check-weekend-service.py`, `play-videos.mjs` | Path of the Chrome program. Default `/Applications/Google Chrome.app/Contents/MacOS/Google Chrome`. |
| `OURDAYS_JOURNEY` | `check-weekend-service.py` | `1` makes the check also render the album, sign-in and TV pages in headless Chrome. `check-journey.sh` sets it. |

`stage-album.py` removes `ALBUM_CONFIG`, `OURDAYS_BACKUP_FAMILY` and `FAMILY_ALBUM_ADMIN_PASSWORD_FILE` from its environment before it starts.

The code sets these variables internally; a person does not need to: `HF_HUB_OFFLINE`, `HF_HUB_DISABLE_TELEMETRY` and `DO_NOT_TRACK` (`readers.py` offline worker probes and server runtime), `OURDAYS_PET_REVIEW` (`uploads.py`, asking `privacy_worker.py` for local unmarked-pet visual evidence during screening), `TZ` (`check-weekend-service.py`, for the Swift client), `OMP_THREAD_LIMIT` (text recognition in `uploads.py`), `ORT_DISABLE_TELEMETRY`, `OPENBLAS_NUM_THREADS`, `OMP_NUM_THREADS` and `TOKENIZERS_PARALLELISM` (`privacy_worker.py`), `MKL_NUM_THREADS` (`photo_turns.py`), and `OURDAYS_ACTION`, `OURDAYS_EXE`, `OURDAYS_HOST`, `OURDAYS_BOOT` (passed to PowerShell inside `scripts/home_service/native.py` when registering or removing a Windows scheduled task).

## Fixed values

These are constants in the code, not settings.

| Value | Constant | Where |
|---|---|---|
| Default port of the home album and demo | `8770` | `home_album.py`, `local_album.py` |
| Default port of the service on a managed server | `8767` | `shared_edits.py` |
| Default port of the isolated test album | `8871` | `scripts/stage-album.py` |
| Default album folder | `OurDaysAlbum` in the home folder | `home_album.py` |
| Minimum administrator password length | 10 characters | `shared_edits.py` |
| Administrator name | up to 30 characters, letters, digits, space, `.`, `'`, `-` | `shared_edits.py` |
| Administrator session | 12 hours, also over a restart of the service | `shared_edits.py`, `sign_ins.py` |
| Certificate reminder | from 30 days before the end of the album's own certificate | `shared_edits.py` |
| A video that was set aside | its files are deleted after 30 days, or when an administrator deletes them sooner; until then the step can be undone | `video_review.py` |
| Sign-in lockout | 5 wrong passwords in 15 minutes, for everyone | `shared_edits.py` |
| Backup interval | 24 hours after the last good run; 1 hour after a failed run | `Backup` |
| Backup database copies kept | 7 | `Backup` |
| Backup stall warning | 15 minutes without progress | `Backup` |
| Certificate lifetime (built-in HTTPS) | server certificate 365 days, local authority 366 days | `home_tls.py` |
| Code for an import app | 12 digits, 7 days | `import_codes.py` |
| Port for the import apps | 8780 to 8799, open only while a code waits or a computer is connected; its certificate has 20 years | `apps_port.py`, `own_certificate.py` |

See [backup and restore](../flows/backup-and-restore.md) for the backup values, [setup](../flows/setup.md) for the first start, and [commands](commands.md) for the programs.
