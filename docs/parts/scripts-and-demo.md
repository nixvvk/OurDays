---
title: Scripts and the demo household
summary: What the scripts folder and the made-up demo households do, grouped by purpose, and how they connect to the album and the apps.
type: part
audience: [developer, agent]
sources: [scripts/, demo/, album/local_album.py, album/config/family.example.json, album/fixtures/lantern-bay-family.json, album/hosting/STAGING.md, docs/Update-drill.md, docs/Package-preview.md, docs/TV-testing.md, docs/First-install.md, docs/LibraryCheck.md, demo/README.md]
verified: a408428
---

# Scripts and the demo household

The `scripts/` folder holds helper programs: they start a disposable demo, check a running album, check this documentation, rehearse an install or an upgrade, prepare the TV launcher, build the Mac app and the release packages, and test those helpers. The made-up households (the example family in `album/local_album.py` and the weekend in `demo/`) are the only data these programs use. No script touches a family's real album unless the person gives it that album's address.

## What it does

- Starts a fictional album to look at or test a branch (`try-demo.py`, `stage-album.py`).
- Checks that a running album answers correctly, without credentials (`check-install.py`).
- Rehearses a fresh install and an upgrade with generated data (`rehearse-install.py`, `rehearse-update.py`).
- Prepares the Samsung launcher with the family's own address (`stage-tv.py`).
- Builds the Mac app and the release candidates (`build-app.sh`, `package-preview.sh`, `package-windows.py`, `icon.swift`).
- Runs the end-to-end journeys of the Mac importer against the album (`check-resume.py`, `check-connect.py`, `check-weekend.sh`, `check-weekend.mjs`, `check-weekend-service.py`, `check-journey.sh`, `check-videos.py`).
- Prints a privacy-safe report for a bug report (`support-report.py`).
- Tests the TV launcher and the helpers themselves.

## What it does not do

- It does not create tags, push or publish. With Developer ID configured, `package-preview.sh` sends the Mac ZIP and the installer to Apple for notarization. Rehearsals stay local.
- It does not install a service, a start-up job or a system certificate.
- It does not read a real photo library. The Mac app's `library-check.sh` opens the app, which asks for Photos access itself.
- It does not send anything outside the computer, except `try-demo.py --install`, which downloads the packages named in `album/hosting/requirements.txt`.

## How it works

Most scripts import `album/local_album.py` and start its service on 127.0.0.1 with a temporary folder, so a test never shares data with a family's album. The Swift and .NET importers are real clients: the scripts start the album and run the client program against it, then compare the stored originals and events. Checks that look at a running album (`check-install.py`) use only GET requests.

The demo households:

| Household | Where | Used for |
|---|---|---|
| The Smith family: Anna, Ben, Mia, Leo and Zoe, with homes in Bristol and Porto | `album/config/family.example.json` | The demo album, tests, the example family for a first look. |
| The drawn starting photos | `local_album.starting_photos` | Sixteen pictures: a week at home, a trip of five photos with one photo taken at home meanwhile, three near-identical frames of one moment, a garden photo, and a picture that looks like an invoice. Sent through the import routes, so the album places them as it places any import. |
| The invented years | `demo_photos.more_photos` in `album/demo_photos.py` | About a hundred more drawn pictures from 2018 to 2026: twelve trips and sixteen weeks at home, each member of the family always drawn alike. Only the demo that a person starts (`local_album.py`, `try-demo.py`) has them; tests and `try-demo.py --check` start with the short set above. |
| Lantern Bay | `album/fixtures/lantern-bay-family.json` | The family of the upgrade drill. |
| A weekend at Lantern Bay | `demo/weekend.mjs` | Nine drawn PNG files and `weekend.json`: members Ivy, Kit and the pet Pip; two cameras; a trip to Lantern Bay and home days at Acorn Quay; three similar frames at a lookout; one frame that arrives late. Both places are fictional and offshore. |
| Made-up scanned paper photos | `demo/scans.mjs` | Six drawn PNG files across two subfolders (`box-1994/`, `loose-prints/`) and `scans.json`: three with a scanner's EXIF date (`2026`), two with no EXIF date, and one with a real old date (`1994`). |

## Its functions

### Start and look

| File | What it gives |
|---|---|
| `scripts/try-demo.py` | The demo album, optionally in a temporary Python environment (`--install`), with a self-test (`--check`). |
| `scripts/stage-album.py` | A disposable fictional album for testing a branch under a dedicated account, with a login file for the tester. See `album/hosting/STAGING.md`. |

### Check an installation

| File | What it gives |
|---|---|
| `scripts/check-install.py` | Nine read-only route checks of a running album. |
| `scripts/tell_us.py` | The last line of the demo and the lines to copy after a failed `album-service.py` command. It opens no connection. |
| `scripts/support-report.py` | Versions and, with `--database`, upload counts as JSON. No names, paths or logs. |
| `scripts/rehearse-install.py` | Demo, empty home album, administrator, restart and sign-in in a temporary directory. |
| `scripts/rehearse-update.py` | Upgrade from the Preview 2 tag and back, comparing originals, decisions and counts. |
| `scripts/measure-names.py` | How well an album copy names faces, compared with the names of the photo library. Prints only shares and counts. |
| `scripts/measure-speed.py` | Speed benchmark at 1,000, 10,000 and 50,000 made-up photos against the 10,000-photo target limits. |

### The TV

| File | What it gives |
|---|---|
| `scripts/stage-tv.py` | A staging folder for the Samsung launcher in `build/samsung/`, with the album's origin; `--unsigned` adds an archive to inspect. |
| `scripts/test-tv-stage.py` | Tests of the staging script. |
| `scripts/test-tv-launch.cjs` | Tests of `tv/launch.js`. |
| `scripts/check-tv-browser.py` | Headless Chrome check of the launcher and the TV page. |

### Mac app and release packages

| File | What it gives |
|---|---|
| `scripts/build-app.sh` | `build/Our Days.app`, ad hoc signed. |
| `scripts/icon.swift` | The app icon in all sizes. |
| `scripts/library-check.sh` | Builds the app and opens it in library-check mode. |
| `scripts/sign-app.sh` | Shared hardened signing, the Mac installer (`.dmg`) and archive checks. |
| `scripts/test-app-signing.sh` | Ad hoc ZIP and installer, and simulated notarization checks. |
| `scripts/package-windows.py` | The Windows ZIP and its checksum, from a finished `dotnet publish` folder. |
| `scripts/package-preview.sh` | Mac installer, Mac and Windows zip files and a checksum list from the committed HEAD. |

### Importer journeys

| File | What it gives |
|---|---|
| `scripts/check-resume.py` | An interrupted and resumed transfer of 1,001 files. |
| `scripts/check-connect.py` | A Mac that connects with a code and sends over the album's encrypted port, and one without a code. |
| `scripts/check-videos.py` | The whole way of a video with the real parts, from the Mac engine to the player in the browser and the suggested names of drawn people. `--measure` gives time and memory. |
| `scripts/drawn_people.py` | Invented people, drawn so that the real face reader takes them for faces. For `check-videos.py`. |
| `scripts/play-videos.mjs` | Plays every video of an album in headless Chrome, for `check-videos.py`. |
| `scripts/check-weekend.sh` | Runs the weekend with the Swift client against `check-weekend.mjs` or, with `--service`, `check-weekend-service.py`. |
| `scripts/check-weekend.mjs` | A small contract double that accepts only the generated pictures. |
| `scripts/check-weekend-service.py` | The weekend against the real service with text recognition. |
| `scripts/check-journey.sh` | The same with Chrome rendering of the pages. |

### The album in Docker

| File | What it gives |
|---|---|
| `scripts/check-docker.py` | A first start, made-up photos, a backup, the update from the previous version and a restore into an empty album, all through `docker compose`. |

### Tests of helpers

| File | What it gives |
|---|---|
| `scripts/test-stage-album.py` | Tests of `stage-album.py`. |
| `scripts/test-support-report.py` | Tests of `support-report.py`. |

### The `demo/` folder

| File | What it gives |
|---|---|
| `demo/README.md` | How to generate and use the weekend. |
| `demo/weekend.mjs` | Generates the weekend; also exports `draw`, `members`, `photos` and `generate` for tests. |
| `demo/test.mjs` | Checks the generated files. |
| `demo/test_reconnect.py` | Checks that a returning computer does not send known files again. |
| `demo/scans.mjs` | Generates the made-up scan folder; also exports `draw`, `exifPayload`, `folders`, `members`, `photos`, `scanYear` and `generate`. |
| `demo/test_scans.mjs` | Checks the generated scan folder and PNG `eXIf` chunks. |
| `demo/test_scans.py` | Checks that the album reads each scan's EXIF date and keeps all six scans distinct. |

Options, exit codes and what each command changes are in [commands](../reference/commands.md#scripts). How they are run in GitHub is in [checks](../reference/checks.md).

## How it connects to other parts

- The album service and pages ([album-service](album-service.md), [album-pages](album-pages.md)) are started by `local_album.py` for every script that needs an album.
- The Mac app ([mac-app](mac-app.md)) and the Windows app ([windows-app](windows-app.md)) are the clients in the importer journeys.
- The TV view ([tv](tv.md)) is built into the album; `stage-tv.py` wraps it for a Samsung TV.
- Setup and backup flows use `check-install.py` and `restore_check.py`: see [setup](../flows/setup.md) and [backup and restore](../flows/backup-and-restore.md).

## Limits

- `rehearse-update.py` needs the git tag `v0.1.0-preview.2` at one fixed commit and fails on a clone without it.
- `package-preview.sh` needs an Apple Silicon Mac with Swift, and a .NET 10 SDK or the finished build of the "Windows package" workflow (`OURDAYS_WINDOWS_BUILD`).
- `check-journey.sh` and `check-weekend.sh` need a Mac with Swift. The journey needs Chrome, tesseract with English data and the album environment.
- `check-videos.py` needs a Mac with Swift, Node, Chrome and the readers of `album/setup_readers.py`.
- `check-tv-browser.py`, `check-weekend-service.py` and `play-videos.mjs` default to the macOS path of Chrome; set `CHROME` elsewhere.
- Several helper tests are not run by any workflow (see [checks](../reference/checks.md#test-suites)).
- `stage-album.py` does not isolate the network; the host administrator must (see `album/hosting/STAGING.md`).

## Where the code is

- `scripts/*` and `demo/*` as listed above.
- `album/local_album.py`: `build`, `build_pages`, `starting_photos`, `picture`, `paper`.
- `album/demo_photos.py`: `more_photos`, `photo`, `scene`.
- `album/config/family.example.json` and `album/fixtures/lantern-bay-family.json`.

## Tests that cover it

`scripts/test-support-report.py`, `scripts/test-stage-album.py`, `scripts/test-tv-stage.py`, `scripts/test-tv-launch.cjs`, `scripts/check-tv-browser.py`, `demo/test.mjs`, `demo/test_reconnect.py`, `demo/test_scans.mjs`, `demo/test_scans.py` and the journeys above. The rehearsals and `try-demo.py --check` run in the "Clean install rehearsal" workflow.
