---
title: Checks reference
summary: Every test suite and GitHub workflow of the repository, what each covers, how to run it, what it needs, which jobs run on a pull request and on main, and what is run locally before a merge.
type: reference
audience: [developer, agent]
sources: [.github/workflows/album.yml, .github/workflows/architecture.yml, .github/workflows/docs.yml, .github/workflows/size.yml, .github/workflows/home-service.yml, .github/workflows/proxy-and-headless.yml, .github/workflows/rehearse-update.yml, .github/workflows/importers.yml, .github/workflows/installation.yml, .github/workflows/journey.yml, .github/workflows/readers.yml, .github/workflows/docker.yml, .github/workflows/docker-image.yml, .github/workflows/weak-host.yml, .github/workflows/windows-package.yml, .github/workflows/windows-store.yml, .github/workflows/windows-pictures.yml, album/AGENTS.md, AGENTS.md, CONTRIBUTING.md, docs/Preview-3.md, docs/First-install.md, docs/Update-drill.md, docs/Package-preview.md, docs/TV-testing.md, album/recognition/README.md, scripts/, demo/, album/test_readers.py, album/test_restore_guide.py, album/test_admin.py, album/test_admin_review.py, album/test_admin_training.py, album/test_admin_people.py, album/test_admin_naming.py, album/test_admin_series.py, album/test_admin_stacks.py, album/test_admin_covers.py, album/test_admin_inbox.py, album/test_admin_pages.py, album/test_admin_highlights.py, album/test_admin_db.py, album/test_config.py, album/test_home_album.py, album/test_https_client.py, album/test_import.py, album/test_local_album.py, album/test_shared_edits.py, album/test_uploads.py]
verified: bdb664e
---

# Checks reference

The repository has thirteen GitHub workflows and a set of test suites that a person can run locally. The album suites run on every pull request that touches `album/`, on Linux and Windows. Documentation and restore-guide checks run on every pull request that touches Markdown files or `scripts/check-docs.py`. After a merge the full suites run on Linux, macOS and Windows. A reviewer also runs the album suites on a Mac before a merge.

## Local run expected before a merge

`AGENTS.md` ("Review and merging") says the reviewer runs the full suite locally on a Mac against the exact combined result of `main` and the other pull requests waiting to merge, and records the result in the closing note of the pull request. For the album and the TV view, `album/AGENTS.md` names the suites. From `album/`, with the packages of `hosting/requirements.txt` installed:

```sh
node --test test_family_filter.cjs test_album_core.js test_locales.cjs test_tv.cjs
PYTHONDONTWRITEBYTECODE=1 PYTHONWARNDEFAULTENCODING=1 PYTHONWARNINGS=error::EncodingWarning \
  python3 -B ../scripts/run-tests.py
```

Rules that go with it:

- Name the encoding in every text read and write (`encoding='utf-8'`). The GitHub run turns a missing encoding into an error.
- Close a database before its file is moved or removed. Use `opened()` of `hosting/shared_edits.py`.
- A test must not need tesseract, the font of one system or file permissions. It skips where they are missing. The reason must be in `scripts/skips.py`, with the condition under which it holds. The Linux job with Python 3.12 has every tool and package and allows no skipped test, so each test runs there.
- Read each job on `main` and follow [rule 7](../../AGENTS.md#review-and-merging). For a merge only, a cancelled hosted Mac job on `main` can count as pending if it ran zero steps, GitHub reports “not acquired by Runner” and the same checks passed locally on that exact commit. All applicable pull request checks must pass. Before a tag every applicable job must run and pass on that commit.
- A pull request that changes Markdown files runs the fast `docs.yml` workflow (`check-docs.py`, `test_check_docs.py` and `test_restore_guide`).

To repeat the Linux documentation checks locally, use a checkout with full Git history. From the repository root run `python3 -B scripts/check-docs.py` and `python3 -B scripts/test_check_docs.py`. Then run `python3 -B -m unittest test_restore_guide` in `album/`. The suites of other areas (Mac importer, Windows importer, journey, installation, home service) run in GitHub on a pull request that changes their files; run them locally when you change those files.

## Workflows

All thirteen workflows default to read-only permissions (`contents: read`); only the gated `publish` job in `docker-image.yml` receives `packages: write`. Code workflows exclude Markdown-only edits (`!**/*.md`), while `docs.yml` runs specifically when Markdown files or the documentation checker change. The table shows when each runs.

| Workflow (file) | Jobs | Runs on a pull request when these paths change | Runs on a push to main | By hand |
|---|---|---|---|---|
| "Album tests" (`album.yml`) | `test`, `recognition` | `album/**`, `scripts/*support-report.py`, `scripts/*album-service.py`, `scripts/test-service-*.py`, `scripts/home_service/**`, `scripts/check-tv-browser.py`, `scripts/stage-tv.py`, `tv/**`, `scripts/check-docs.py`, `scripts/test_check_docs.py`, `.github/workflows/album.yml` (excluding `**/*.md`) | always | yes |
| "Documentation checks" (`docs.yml`) | `docs` | `**/*.md`, `scripts/check-docs.py`, `scripts/test_check_docs.py`, `scripts/check-private.py`, `scripts/test_check_private.py`, `.github/workflows/docs.yml` | covered by `album.yml` | yes |
| "File size" (`size.yml`) | `size` | source files of every kind (`**/*.py`, `**/*.js`, `**/*.swift`, `**/*.cs` and the others in the workflow), `scripts/size-limits.txt`, `.github/workflows/size.yml` | no | yes |
| "Architecture" (`architecture.yml`) | `architecture` | `album/hosting/**/*.py`, `album/recognition/**/*.py`, `scripts/check-architecture.py`, `scripts/test_check_architecture.py`, `scripts/architecture-exceptions.txt`, `.github/workflows/architecture.yml` | no | yes |
| "Import apps" (`importers.yml`) | `mac`, `windows` | `Sources/**`, `Resources/**`, `Package.swift`, `windows/**`, `scripts/*app*`, `scripts/check-resume.py`, `scripts/check-connect.py`, `scripts/package-preview.sh` | only when those paths or the workflow file changed | yes |
| "Windows package" (`windows-package.yml`) | `package` | `scripts/package-windows.py`, `scripts/test_package_windows.py`, `windows/Desktop/Desktop.csproj`, `windows/Directory.Build.props`, `.github/workflows/windows-package.yml` | no | yes, with a release tag or without one for a rehearsal |
| "Windows Store MSIX" (`windows-store.yml`) | `msix` | `windows/Store/**`, `windows/Desktop/Desktop.csproj`, `windows/Desktop/OurDays.ico`, `windows/Directory.Build.props`, `.github/workflows/windows-store.yml` | no | yes, with a release tag or without one for a rehearsal |
| "Pictures of the Windows app" (`windows-pictures.yml`) | `pictures` | none | no | only by hand; the eight pictures for the Microsoft Store page are its artifact |
| "Offline readers on Ubuntu" (`readers.yml`) | `readers` | none | weekly, with verified downloads cached by checksum | yes |
| "Album in Docker" (`docker.yml`) | `docker` | `Dockerfile`, `.dockerignore`, `compose*.yaml`, `docker/`, the demo, the start, reader, backup and restore files of the album it lists, `scripts/check-docker.py`, `scripts/inspect-docker-image.py`, `scripts/test_inspect_docker_image.py`, `scripts/collect-image-sources.py`, `scripts/test_collect_image_sources.py`, `.github/workflows/docker.yml`, `.github/workflows/docker-image.yml` | when these or anything in `album/**` changed | yes |
| "Build Docker image" (`docker-image.yml`) | `build-and-check`, `build-source-image`, `publish` (gated) | none | no | yes (dry run by default; builds and verifies the companion source image too; `publish` requires explicit confirmation, pushes `-source` first, and is the only job with `packages: write`) |
| "Home service rehearsal" (`home-service.yml`) | `native` | `scripts/*album-service.py`, `scripts/home_service/**`, `.github/workflows/home-service.yml` | same paths | yes |
| "Proxy and headless Linux check" (`proxy-and-headless.yml`) | `proxy-and-headless` | `docs/parts/album-service.md`, `album/home_album.py`, `album/hosting/shared_edits.py`, `album/hosting/admin_cookies.py`, `scripts/home_service/native.py`, `scripts/check-proxy-and-headless.py`, `scripts/test_check_proxy_and_headless.py`, `.github/workflows/proxy-and-headless.yml` | same paths | yes |
| "Rehearse service update" (`rehearse-update.yml`) | `rehearse-update` | none | no | yes (`from_tag` input, default `v0.1.0-preview.4.4`) |
| "Weak home computer check" (`weak-host.yml`) | `weak-host` | none | no | only by hand (`part`, `memories`, `cpus`, `photos`, `videos`, `idle_minutes` inputs; uploads `weak-host-report` artifact and writes summary table) |
| "Clean install rehearsal" (`installation.yml`) | `setup` | `album/**`, `scripts/*install.py`, `scripts/try-demo.py`, `.github/workflows/installation.yml` | always | yes |
| "Fictional family weekend" (`journey.yml`) | `weekend` | `demo/**`, `Sources/**`, `Package.swift` | always | yes |

Changes to `importers.yml` itself run on `main` and by hand, not on a pull request. A change in `album/**` alone does not start the weekend check on a pull request, and a change in `scripts/check-weekend-service.py` or `scripts/check-journey.sh` starts none of the five on a pull request.

### Matrices

The matrix expressions test `github.event_name == 'pull_request'` and pick one of two sets.

| Job | On a pull request | On main and by hand |
|---|---|---|
| `test` (`album.yml`) | `ubuntu-latest` with Python 3.12 and 3.15; `windows-latest` with Python 3.15, in two parts. (`windows-latest` with 3.12 is excluded.) 4 jobs. | `ubuntu-latest`, `macos-latest`, `windows-latest`, each with 3.12 and 3.15. On Mac the installer tests are jobs of their own, on Windows two jobs share the tests. 10 jobs. |
| `recognition` (`album.yml`) | `ubuntu-latest`, `windows-latest`, Python 3.12. | Those two and `macos-latest`. |
| `docs` (`docs.yml`) | `ubuntu-latest`, Python 3.12 (`timeout-minutes: 5`, full git history `fetch-depth: 0`). | by hand (`workflow_dispatch`) |
| `size` (`size.yml`) | `ubuntu-latest`, Python 3.12 (`timeout-minutes: 5`). | by hand (`workflow_dispatch`) |
| `architecture` (`architecture.yml`) | `ubuntu-latest`, Python 3.12 (`timeout-minutes: 5`). Runs `scripts/check-architecture.py` and `scripts/test_check_architecture.py`. | by hand (`workflow_dispatch`) |
| `native` (`home-service.yml`) | `macos-latest`, `ubuntu-latest`, Python 3.12. Installs, restarts, rolls back and removes a real startup job, then installs again from a made-up backup. | same |
| `proxy-and-headless` (`proxy-and-headless.yml`) | `ubuntu-latest` (`timeout-minutes: 8`). Extracts the nginx and Caddy examples from `docs/parts/album-service.md`, runs each in front of a real album, and tests the headless Linux account steps with `--boot` and `--password-stdin`. | same |
| `rehearse-update` (`rehearse-update.yml`) | by hand (`workflow_dispatch`) only | `ubuntu-latest` (`timeout-minutes: 10`). Runs the 5-step real-service update and rollback rehearsal (`scripts/rehearse-update.py --service --from TAG`). |
| `weak-host` (`weak-host.yml`) | by hand (`workflow_dispatch`) only | `ubuntu-latest` (`timeout-minutes: 180`). Runs `scripts/measure-weak-host.py` (Parts 1–4 or `all`) inside Docker at `--cpus=1`, `--memory=2g,1g` (`--memory` == `--memory-swap`). |
| `setup` (`installation.yml`) | `ubuntu-latest`, Python 3.12. | `macos-latest` and `ubuntu-latest`, Python 3.12. |
| `docker` (`docker.yml`) | `ubuntu-latest` (Intel) and `ubuntu-24.04-arm` (ARM), Python 3.12 and the Docker of the machine. | same |
| `build-and-check` (`docker-image.yml`) | by hand (`workflow_dispatch`) only | `ubuntu-latest` (amd64) and `ubuntu-24.04-arm` (arm64); `publish` runs on `ubuntu-latest` only with explicit publish inputs |
| `mac` (`importers.yml`) | `macos-latest`, Python 3.12 | same |
| `windows` (`importers.yml`) | `windows-latest`, .NET 10 | same |
| `package` (`windows-package.yml`) | `windows-latest`, .NET 10 (`timeout-minutes: 20`) | by hand (`workflow_dispatch`) |
| `pictures` (`windows-pictures.yml`) | by hand (`workflow_dispatch`) only | `windows-latest`, .NET 10, Python 3.12 (`timeout-minutes: 15`) |
| `weekend` (`journey.yml`) | `macos-latest` or the [household Mac](../guides/home-mac-runner.md), Python 3.12 | same |

A newer push to `main` replaces a pending or running check of the same workflow on `main`. Manual runs are independent. Only `album.yml` replaces older runs of the same pull request when another commit arrives. The `test` job has 45 minutes on macOS and 30 minutes on Linux and Windows. The `recognition`, `windows` and `weekend` jobs each have 20 minutes, `mac` and `docker` have 30 and `setup` has 12.

### Job contents

| Job | Steps |
|---|---|
| `docs` | Fetch full Git history (`fetch-depth: 0`), install `album/hosting/requirements.txt`, and run `scripts/check-docs.py`, `scripts/test_check_docs.py`, `scripts/test_check_private.py` and `album/test_restore_guide.py`. |
| `package` | Check that the tag and the app version agree, run `scripts/test_package_windows.py` and the importer checks, build one self-contained `OurDays.exe`, check its product name, company and version, make the ZIP and its checksum, and keep them for 14 days as an artifact. No secrets, no signing, no publishing. |
| `native` | With the example family on a fresh hosted machine, register the sign-in job, stop and reload it through the OS, check a rejected update returns to the original release, then remove the job. A full machine reboot and pre-login boot mode are separate device checks. |
| `proxy-and-headless` | Install `nginx`, `caddy` and `python3-venv`, run `scripts/test_check_proxy_and_headless.py`, extract and run both reverse-proxy examples from `docs/parts/album-service.md` in front of a real `home_album.py` (pages, picture, admin sign-in, import contract, large >4 MiB photo, caller IP overwrite, and outside-IP refusal with spoofed `X-Forwarded-For`), then create a headless Linux account, enable linger, install with `--boot --password-stdin` (using `--manual-readers` by default, or real readers when started by hand with `with_readers=true`), restart `ourdays.service`, verify it answers again and clean up. |
| `rehearse-update` | Fetch full Git history (`fetch-depth: 0`), run `scripts/test_rehearse_update.py`, ensure `python3-venv` is present and `ffmpeg` is absent at the start, then run `scripts/rehearse-update.py --service --from TAG` (install old release with `--boot --manual-readers`, add invented photos/edits/backup, update to `HEAD`, check videos without and then with FFmpeg, verify failed-update rollback, verify old release refuses the upgraded database unchanged, restore pre-update backup into the old release, and clean up). |
| `weak-host` | Install host FFmpeg and `album/hosting/requirements.txt`, run `scripts/test_measure_weak_host.py`, run `scripts/measure-weak-host.py` with invented drawn-face photos and synthetic short videos inside constrained Docker containers (`--cpus=1`, `--memory=2g` and `1g`), append `report.md` to the job summary, and upload `weak-host-report` artifacts. |
| `test` | Run `test-album-service.py`, `test-service-update.py` and `test-service-setup.py` with temporary folders and no OS registration in addition to the album suite. Install `hosting/requirements.txt` (Pillow, pillow-heif). On Linux fetch full Git history, install `tesseract-ocr`, check the documentation, test the checker and rehearse the restore guide. Run `python ../scripts/test-support-report.py`. Run the four Node suites. Run the nine Python suites (`test_readers` plus the eight service suites) with `PYTHONWARNINGS=error::EncodingWarning`. Working directory `album/`. On the Ubuntu job with Python 3.12 open the TV page and its launcher in Chrome (`check-tv-browser.py`), and install ffmpeg, `numpy` and `opencv-python-headless`: this job allows no skipped test (`OURDAYS_SKIPS=none`). |
| `recognition` | Install the requirements plus `numpy` and `opencv-python-headless`. Run all tests under `recognition/` and fail if any is skipped. Needs no model file. |
| `setup` | Create a virtual environment in `album/`, install the requirements, run `scripts/rehearse-install.py`, then run `scripts/try-demo.py --install --check` when that file exists. |
| `docker` | Install the requirements, run `test_container`, `test_inspect_docker_image.py` and `test_collect_image_sources.py`, give the machine a made-up public address, run the full update journey (`check-docker.py --linux --outside --keep-image`), inspect the built image (`inspect-docker-image.py`: labels, zero bundled models, size, contents), and run `collect-image-sources.py check --offline` (local image check with no external server calls: Debian source names including `Built-Using` / `Static-Built-Using`, copyright and common-licence files, Python licences, and reviewed wheel libraries). |
| `build-and-check` / `build-source-image` (`docker-image.yml`) | Build each single-arch image natively with OCI labels from a release tag (or branch dry run), run `inspect-docker-image.py` (labels, zero bundled models, size and package inventory artifact), run `collect-image-sources.py check` (manifest and notices artifacts), run `test_container`, run `check-docker.py --image ... --linux --outside`, and save the verified images. `build-source-image` collects and SHA-256-verifies all Corresponding Source archives from the checked manifests and builds the layered companion source image (`Dockerfile.source`). Default pushes nothing; `publish` loads and pushes `<tag>-source` **first**, then pushes and joins the two verified runtime images with `docker buildx imagetools create` (no second build, no QEMU, no foreign actions), and says in its summary whether everybody can download the image, only when `publish=true`, `confirm_publish=PUBLISH`, and a valid release `tag` are given. |
| `mac` | Install the requirements. `swift run ImportChecks`. `bash scripts/build-app.sh`. `python3 scripts/check-resume.py`. `python3 -B scripts/check-connect.py`. |
| `windows` | `dotnet run --project windows/Checks`. `dotnet build windows/Desktop -c Release -r win-x64`. |
| `weekend` | Install the requirements. Install tesseract with Homebrew when missing. `python3 -B demo/test_reconnect.py`. `bash scripts/check-journey.sh`. |

## Test suites

| Suite | Covers | Run with | Needs |
|---|---|---|---|
| `album/test_readers.py` | Local reader setup (`setup_readers.py`), `readers.activate()`, SHA-256 verification, offline probes, optional `clip/prompts.f32` precomputation, `Admin.optional_tools`, and finding and checking ffmpeg (`hosting/ffmpeg_tools.py`) with stand-in programs. One test checks the real ffmpeg and is skipped without it; the CI job that installs ffmpeg requires it. | `python3 -m unittest test_readers` in `album/` | Pillow packages |
| `album/test_family_rules.py` | Two albums in one process whose names and homes differ: names, trips, series, videos and a change of the members stay in their own album, and no module keeps a family. | `python3 -m unittest test_family_rules` in `album/` | Pillow packages |
| `album/test_admin_log.py` | The log of the admin page on its own: who acts in each thread, and a line that goes back with its transaction. | `python3 -m unittest test_admin_log` in `album/` | Python only |
| `album/test_accounts.py` | Accounts on their own, without a server: a wrong password, the lock after five, and what the first account ends. | `python3 -m unittest test_accounts` in `album/` | Python only |
| `album/test_favourites.py` | The hearts on their own, without a server: hidden and deleted photos, and when the album is read again. | `python3 -m unittest test_favourites` in `album/` | Python only |
| `album/test_schema.py` | `hosting/schema.py` makes the same database as a real start of the album, a second time changes nothing, and every table in the code is known. | `python3 -m unittest test_schema` in `album/` | Pillow packages |
| `album/test_shared_edits.py` | Database versions and upgrade, shared edits, event naming. | `python3 -m unittest test_shared_edits` in `album/` | Pillow packages |
| `album/test_setup_platform.py` | Which computers the pinned readers support, reader files prepared for a later installation, and the certificates of the downloads. | `python3 -m unittest test_setup_platform` in `album/` | Pillow packages |
| `album/test_admin.py` and `album/test_admin_*.py` | The admin side, split by subject (`test_admin`, `review`, `training`, `people`, `naming`, `series`, `stacks`, `covers`, `inbox`, `pages`, `highlights`, `db`): sign-in, held photos, hide, restore and delete, training and People review, series and stacks, event covers, highlights, inbox, pages/downloads, archive fold and database locks. | `python3 ../scripts/run-tests.py test_admin test_admin_review ...` (or `python3 -m unittest <suite>`) | Pillow packages |
| `album/test_backup.py`, `test_backup_restore.py` | The backup, the album after a restore, and the check of a backup without the album. | `python3 -m unittest test_backup test_backup_restore` | Pillow packages |
| `album/test_restore.py` | `home_album.py --restore`: a whole made-up album comes back, the backup is only read, and a damaged backup, a failure or a sudden stop leaves no half album. | `python3 -m unittest test_restore` | Pillow packages |
| `album/test_uploads.py` | Receiving, checking and publishing uploads: privacy and document checks, duplicates, trip rule, fingerprints and orientation. | `python3 -m unittest test_uploads` | Pillow packages; tesseract for the OCR test (skipped without) |
| `album/test_known.py` | What the album says it already has: photos and videos, earlier edits, files it can never use, another library. | `python3 -m unittest test_known` | Pillow packages |
| `album/test_videos.py` | Videos that arrive in pieces: a restart in the middle, repeated and misplaced pieces, a full disk, copies, cancel, expiry, memory, a wrong checksum, finish and the queue; playing, who may see a video, deleting for good. | `python3 -m unittest test_videos` | Pillow packages |
| `album/test_video_copies.py` | What the album makes from a video: date, place, poster, copy for watching, HDR, private tags, failures and restarts. | `python3 -m unittest test_video_copies` | Pillow packages; ffmpeg for the tests with real clips (skipped without) |
| `album/test_old_videos.py` | Old family videos: each kind gets a poster and a copy, half pictures are joined, a playlist named `film.avi` is refused, a cut file does no harm. | `python3 -m unittest test_old_videos` | Pillow packages; ffmpeg. A codec that this ffmpeg cannot write is left out |
| `album/test_video_frames.py` | The check of the pictures of a video: which frames, the same answer as for a photo, a check that does not work, stops. | `python3 -m unittest test_video_frames` | Pillow packages; ffmpeg for the tests with real clips (skipped without) |
| `album/test_video_checks.py` | The check of video names: what it covers, new videos, competing names, corrections. | `python3 -m unittest test_video_checks` | standard library |
| `album/test_time_limits.py` | A slow computer reaches no time limit of a check, and a reader that hangs is still stopped. | `python3 -m unittest test_time_limits` from `album/` | album environment |
| `album/test_import_look.py` | A connected computer asks about photos without names: who may ask, wrong requests, new photos first, the limit of a day, and that nothing stays in the album. | `python3 -m unittest test_import_look` in `album/` | Pillow packages |
| `album/test_private_limits.py` | What answers about private photos may change: the limits for genitals never rise, one click opens nothing, newer answers correct an old one. Invented scores only. | `python3 -m unittest test_private_limits` in `album/` | None |
| `album/test_private_answers.py` | Sort imports and the review list teach the privacy check. Undo, purge, and waiting photos judged again without being added. | `python3 -m unittest test_private_answers` in `album/` | Pillow packages |
| `album/test_kept_verification.py` | When a passed verification of the private filter still holds after the limits changed, and every case in which it ends. Invented scores only. | `python3 -m unittest test_kept_verification` in `album/` | Pillow packages |
| `album/test_auto_hide_why.cjs` | The sentence on the card "Private content" that says why auto-hide is still on or went off, in both languages. | `node --test test_auto_hide_why.cjs` in `album/` | Node.js |
| `album/test_people_look.py` | Photos without names, the album's side: which faces are examples, who is known well enough, and a worker that fails or is stopped. The worker is invented. | `python3 -m unittest test_people_look` in `album/` | Pillow packages |
| `album/test_video_matching.py` | Suggestions for faces in videos: when the matching runs, what it gets, and what the list shows. | `python3 -m unittest test_video_matching` | Pillow packages |
| `album/test_video_own.py` | Videos the album may add by itself: every reason to wait, the second reading of the faces, and the dry run. | `python3 -m unittest test_video_own` | Pillow packages |
| `album/test_video_face_list.py` | The list "Faces in videos": order, names, faces put aside, videos to add. | `python3 -m unittest test_video_face_list` | Pillow packages |
| `album/test_video_places.py` | Videos in events: which event, a trip that a person named, repeats, videos allowed later, undo, hiding a whole import. | `python3 -m unittest test_video_places` | Pillow packages |
| `album/test_video_names.py` | A video is found by the people in it: the counts of a year, the year, "On this day", a highlight and the page of a person. | `python3 -m unittest test_video_names` from `album/` |
| `album/test_video_twins.py` | A likely copy of a video goes behind the first one: the rule, the stack, separating, a copy of a hidden video, undo. | `python3 -m unittest test_video_twins` | Pillow packages; ffmpeg for one test |
| `album/test_admin_held_dates.py`, `test_admin_held_dates.cjs` | Dates typed in Sort imports: they stay when the list is drawn again, one date for the selection, the selection added together, a wrong date, undo; the page in both languages. | `python3 -m unittest test_admin_held_dates`; `node --test test_admin_held_dates.cjs` from `album/` | Pillow packages; Node |
| `album/test_own_adds.py`, `test_admin_own_adds.cjs` | Photos and videos the album added by itself: the list, the way back, the question about people to keep out, a wrong name sends the photo back, a photo somebody worked on stays |
| `album/test_doubtful_names.py` | Names of the photo library that look like a mistake: which are asked about, "Yes" and "No", what stays private |
| `album/test_admin_held_names.py`, `test_admin_held_names.cjs` | Suggested names in Sort imports: filled in once and marked, a name taken out stays out, the album remembers its own names and does not learn from them |
| `album/test_tell_us.py`, `test_tell_us.cjs` | "How did it go?" and the report to copy: asked once, never during an import, only administrators; the link holds nothing; the report holds only known words. | `python3 -m unittest test_tell_us`; `node --test test_tell_us.cjs` | Node |
| `album/test_grown_up.py`, `test_admin_grown_up.cjs` | "Who is grown-up?" on Overview and Family: unticked default, separate `person_grown_up` storage (no invented birthdays), optional birth year, exam/`near`/`eligible_age`, automatic re-comparison, and EN/UK UI. | `python3 -m unittest test_grown_up`; `node --test test_admin_grown_up.cjs` | Pillow, Node |
| `album/test_admin_counts.cjs` | The totals on the Overview page: photos and videos apart, large numbers, an album without videos; both languages. | `node --test test_admin_counts.cjs` | Node |
| `album/test_video_review.py`, `test_admin_videos.cjs` | The review of held videos: the list, the picture at a time, allow, set aside, undo, a discarded import; the page in both languages. | `python3 -m unittest test_video_review`; `node --test test_admin_videos.cjs` | Pillow packages; ffmpeg for one test; Node |
| `album/test_video_cards.py` | Names on the cards in "Videos to check": without a face, with the names of faces, undo, a correction later, and the faces of one video. The groups "No face found" and "Only people outside the family": who is in them, one step, Undo, 30 days. Videos in the album: the two lists, and the correction of a name chosen by hand. | `python3 -m unittest test_video_cards` | Pillow packages |
| `album/test_video_progress.py` | What an app and an administrator see while the album works on videos. | `python3 -m unittest test_video_progress` | Pillow packages |
| `album/test_video_backup.py` | The backup of an album with videos, that it comes back, and that a missing video can be sent again. | `python3 -m unittest test_video_backup` | Pillow packages |
| `album/test_kept_files.py` | The album never writes into a kept original or a finished copy for watching. A full update relies on it. It also watches the suites that import it. | `python3 -m unittest test_kept_files` | none |
| `album/test_downloads.py`, `test_album_download.cjs` | Archives with photos and videos: only what the album shows, in pieces, over 4 GB, and the question on the page. | `python3 -m unittest test_downloads` | Pillow packages |
| `album/test_stills.py` | A video among the photos of an event: no photo feature takes its poster for a photo. | `python3 -m unittest test_stills` | Pillow packages |
| `album/test_import.py` | The import contract: what an app is told and may send, which photos are known, how new photos are placed. | `python3 -m unittest test_import` | Pillow packages |
| `album/test_local_album.py` | `local_album.py`: starts with placed events, serves pages, takes another family, can start empty. | `python3 -m unittest test_local_album` | Pillow packages |
| `album/test_home_album.py` | `home_album.py`: first start, restart, who it answers, backup and restore rehearsal, catalog choice, HTTPS, missing family file, Python version. | `python3 -m unittest test_home_album` | Pillow packages; openssl for the HTTPS tests |
| `album/test_sign_ins.py` | Administrator sign-ins through a restart: what keeps them, what ends them, no sign-in in a backup, and a missing, damaged or locked file. |
| `album/test_apps_port.py` | The encrypted port for the import apps: its certificate, when it opens and closes, what answers there, the codes, a port in use, Docker without the port. |
| `album/test_import_suggestions.py` | Import name limits, administrator review, replacement and expiry. |
| `album/test_import_connect.py` | A computer connects with a code: both proofs against `Fixtures/ImportConnect.json`, a lost answer, wrong codes, the computer's name, plain HTTP, a restore, a new certificate, HTTPS given later. Calls with the key: whose photos they are, a key that ended, plain HTTP, no other right. |
| `album/test_import_history.py` | Up to which day a person's library is complete: the rules of `Fixtures/LastImport.json`, a broken connection, a photo that did not arrive, a new computer, a removed or merged person. An import of the Preview 5 engine without a code (`Fixtures/ImportPreview5.json`) gets the same answers as before. |
| `album/test_admin_import_people.cjs` | "Computers that send photos" under Family: hidden while not offered, a code shown once, the computer noticed, disconnect after a question, the reason when there can be no code. |
| `album/test_setup_code.py`, `test_setup_code.cjs` | The one-time setup code of a new album: wrong, used and old codes, ten tries, a restart, the terminal command, and the form in English and Ukrainian. | `python3 -m unittest test_setup_code`, `node --test test_setup_code.cjs` | Pillow packages, Node |
| `album/test_python_version.py` | Which Python a start names on each kind of computer, before anything is installed, and that the guides name the same versions and links as `album/python_version.py`. | `python3 -m unittest test_python_version` | Pillow packages |
| `album/test_admin_paths.py` | Every address under `/api/admin/`, asked without sign-in, from another site, from outside the home network and with a body that is too large. The list `RULES` says who may ask what; an address in the code that is not in it fails. | `python3 -m unittest test_admin_paths` | Pillow packages |
| `album/test_versions.py` | The version of the album and of its database stands in one place, and an older version refuses a newer database. | `python3 -m unittest test_versions` | Pillow packages |
| `album/test_container.py` | The start in Docker, tried without Docker: which readers are used, the page during the download, the next tries, the health check, the demo that never opens an album, and what `Dockerfile`, `.dockerignore` and the two `compose.yaml` files promise. | `python3 -m unittest test_container` | Pillow packages |
| `album/test_welcome.cjs` | The welcome page of a new album: when it appears, what each step sends, skipping, and continuing after a restart. | `node --test test_welcome.cjs` | Node |
| `album/test_restore_guide.py` | Follows the restore table in `docs/flows/backup-and-restore.md` in files and database modes and proves omitting any row or site folder fails. | `python3 -m unittest test_restore_guide` in `album/` | Pillow packages |
| `album/test_https_client.py` | HTTPS client of `agent_upload.py`: valid authority, untrusted certificate, name mismatch, outside host. | `python3 -m unittest test_https_client` | openssl |
| `album/test_config.py` | The family settings file, upload service and pages built from it, scripts, site settings, Ukrainian pages, service messages, map file. | `python3 -m unittest test_config` | Pillow packages |
| `album/test_album_core.js` | Browser logic of the album page: URL state, filters. | `node --test test_album_core.js` in `album/` | Node |
| `album/test_family_filter.cjs` | The people filter, "any" and "all together". | `node --test test_family_filter.cjs` | Node |
| `album/test_locales.cjs` | English and Ukrainian locale loading and language redirects. | `node --test test_locales.cjs` | Node |
| `album/test_tv.cjs` | The TV view logic: hidden photos and removed events never shown, grid movement, dates (including year-only and unknown), keys. | `node --test test_tv.cjs` | Node |
| `album/test_theme_tokens.cjs`, `test_admin_tokens.cjs`, `test_dark_theme.cjs`, `test_christmas_theme.cjs`, `test_tv_themes.cjs` | CSS colour tokens, Dark/Christmas/TV themes, WCAG AA 4.5:1 contrast, Safari-safe SVG `var()` attributes, print-safe Light fallback. | `node --test test_*theme*.cjs test_admin_tokens.cjs` | Node |
| `album/recognition/test_*.py` (25 files) | Optional recognition: indexer, matcher, planning, readers, parity, near copies, models, photos without names, made-up trials, and `scripts/measure-names.py` on an invented album. | `python -B -m unittest discover -s recognition -t .` in `album/` | `numpy`, `opencv-python-headless` (tests skip without them) |
| `scripts/test-support-report.py` | `support-report.py` prints no user text and does not write. | `python3 scripts/test-support-report.py` | none |
| `scripts/test-album-service.py` | Standalone background service supervisor, staged updates, online version-only updates, rollback and `erase` safety without registering host OS jobs. | `python3 scripts/test-album-service.py` | album environment |
| `scripts/test-service-update.py` | The rollback copy of a full update without cloning: originals and videos take no second space, come back after a failed update, and a changed one is reported. | `python3 scripts/test-service-update.py` | Pillow packages |
| `scripts/test-service-setup.py` | The installer's checks before any download: computer, space, port, settings file, registration, administrator input, `readers-only`, and a repeated setup. `install --restore` with a made-up backup: a failed download, a damaged photo and a stop leave nothing behind, then the album comes back and runs. | `python3 scripts/test-service-setup.py` | album environment |
| `scripts/check-readers.py` | Offline end-to-end verification of provisioned `~/.ourdays-readers` and Tesseract OCR against a loopback album (`readers.yml`). | `python3 scripts/check-readers.py` | `setup_readers.py` + `tesseract` |
| `scripts/check-docker.py` | An album in Docker from the first start to a restore, with made-up photos: update from the previous version, backup, the ready image with `docker/compose.yaml` alone and its update, the demo, restore into an empty album, another port, HTTPS, and the network of a Linux computer. | `python3 scripts/check-docker.py` | Docker with Compose, Git, internet for the first start |
| `scripts/test_check_private.py` | `check-private.py`: family words, general signs such as tokens and precise locations, commit messages, lines taken out again, new pictures, and that no word is printed. | `python3 scripts/test_check_private.py` | git |
| `scripts/test_run_tests.py` | `run-tests.py`: every test runs once, failures and missing tests fail the run, a group that passes only alone is named, the parts of `--part` together are every test once, and a test is skipped only for a known reason that holds. | `python3 scripts/test_run_tests.py` | nothing |
| `scripts/test_check_size.py` | `check-size.py`: the limit for a new file, joined lines, the ceiling of a large file, that `--write` only lowers it, and generated pages. | `python3 scripts/test_check_size.py` | git |
| `scripts/test_check_docs.py` | `check-docs.py` rules: route headings, `CREATE TABLE` coverage across `album/hosting/*.py`, `OURDAYS_*` env-var coverage, repo-wide Markdown links/anchors, `verified` revisions, front matter headers and `--for`. | `python3 scripts/test_check_docs.py` | git |
| `scripts/test-stage-album.py` | The isolated test album: refuses a used state folder, starts, passes `check-install.py`, leaves nothing. | `python3 scripts/test-stage-album.py` | album environment |
| `scripts/test-tv-stage.py` | `stage-tv.py`: allowed origins, one origin for probe and navigation, only widget files. | `python3 scripts/test-tv-stage.py [SOURCE]` | none |
| `scripts/test-tv-launch.cjs` | `tv/launch.js`: launch request, retry, failed HTTPS, Back. | `node --test scripts/test-tv-launch.cjs` | Node |
| `scripts/check-tv-browser.py` | The staged launcher and the TV page in headless Chrome. | `python3 scripts/check-tv-browser.py` | Chrome (`CHROME` env) |
| `demo/test.mjs` | The generated fictional weekend. | `node demo/test.mjs` | Node |
| `demo/test_reconnect.py` | A returning computer: request and byte counters against a temporary album. | `python3 -B demo/test_reconnect.py` | album environment |
| `demo/test_scans.mjs` | The generated fictional scan folder and its PNG `eXIf` chunks. | `node demo/test_scans.mjs` | Node |
| `demo/test_scans.py` | Album EXIF reading, screenshot check, visual distinctness, and end-to-end scan import proving no scan lands in the scan year. | `python3 -B demo/test_scans.py` | Node, album environment |
| `scripts/check-install.py` | A running album's nine routes. | `python3 scripts/check-install.py ORIGIN` | a running album |
| `scripts/rehearse-install.py` | Clean install with the example family. | `album/.venv/bin/python scripts/rehearse-install.py` | album environment |
| `scripts/rehearse-update.py` | Upgrade from the Preview 2 tag and rollback. | `album/.venv/bin/python scripts/rehearse-update.py` | album environment, git history with the tag |
| `scripts/check-weekend.sh` | Swift client against a contract double (`check-weekend.mjs`). | `bash scripts/check-weekend.sh` | Swift, Node |
| `scripts/check-journey.sh` | Swift client against the real service, real text recognition and Chrome rendering. | `PATH="$PWD/album/.venv/bin:$PATH" bash scripts/check-journey.sh` | Mac, Swift, Node, Chrome, tesseract with English data, album environment |
| `scripts/check-videos.py` | The whole way of a video on an invented library, with the real Mac engine, privacy check, text recognition and FFmpeg, up to the player in Chrome. | `album/.venv/bin/python -B scripts/check-videos.py` | Mac, Swift, Node, Chrome, album environment with the readers |
| `scripts/check-resume.py` | Interrupt and resume of 1,001 files. | `python3 scripts/check-resume.py` | Mac, Swift, album environment |
| `scripts/check-connect.py` | A computer connects with a code and sends over the encrypted port; without a code the calls of Preview 5. | `album/.venv/bin/python -B scripts/check-connect.py` | Mac, Swift, album environment |
| `swift run ImportChecks` | Mac importer: selection, SQLite compatibility, images. | in the repository root | Swift |
| `dotnet run --project windows/Checks` | Windows importer engine checks plus (on Windows) automated 5-step WPF `OurDays.exe` UI walk-through (`DesktopUiCheck`: mid-import close, Resume, repeat, Ukrainian, scans panel gating). | in the repository root | .NET 10 |
| `windows/check_service.py` / `windows/check_ui.py` | The .NET engine (`check_service.py`) or real WPF window (`check_ui.py`, Windows) against a temporary live album. | `python3 windows/check_service.py` | .NET, Node, tesseract, album environment |
| `bash scripts/test-app-signing.sh` | Hardened runtime, Photos entitlement, ZIP, installer and simulated signing service. | after build-app.sh | Mac |
| `scripts/package-preview.sh --rehearse` | Packaging of the committed HEAD in isolation. | in the repository root | Apple Silicon Mac, Swift, .NET |

Not run in any workflow: `demo/test.mjs`, `demo/test_scans.mjs`, `demo/test_scans.py`, `scripts/check-videos.py` (needs the readers and more than two minutes), `scripts/check-weekend.sh`, `scripts/test-stage-album.py`, `scripts/test-tv-stage.py`, `scripts/test-tv-launch.cjs`, `scripts/rehearse-update.py`, `scripts/package-preview.sh --rehearse`, `windows/check_service.py`.

## What a check does not prove

- Hosted runners cannot test a home router, system permission prompts or whether the instructions make sense to a new reader (`docs/First-install.md`).
- A packaging run does not publish. Real devices, a real Mac and a Windows PC, and the TV are tested by hand (`docs/Preview-3.md`).
- The album steps have been walked through by hand on a Mac only (`album/SETUP.md`).

Related: [commands](commands.md), [scripts and demo](../parts/scripts-and-demo.md), [setup](../flows/setup.md).
