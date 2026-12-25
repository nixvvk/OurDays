---
title: Fresh-agent rehearsal and owner test script
summary: Rehearsal script for a fresh assistant on a made-up family (including degraded and interrupted modes) and a draft fresh-start test script for the household owner covering one import, Takeout preview, Training rounds and restore.
type: flow
audience: [family, developer, agent]
sources: [scripts/rehearse-install.py, scripts/try-demo.py, album/setup_readers.py, album/readers.py, album/home_album.py, album/hosting/shared_edits.py, album/hosting/uploads.py, album/hosting/training.py, album/hosting/series_rounds.py, album/hosting/other_faces.py, album/hosting/auto_name.py, album/hosting/forget.py, album/hosting/forget_history.py, album/hosting/cover_rounds.py, album/restore_check.py]
verified: ede4ff4
---

# Fresh-agent rehearsal and owner test script

This page has two checklists:

1. **Fresh-agent rehearsal script** — for an independent assistant with no prior copy of Our Days to test the documentation, setup, imports, Training rounds, degraded modes and restore on a made-up family.
2. **Owner test script (draft)** — for the household owner to walk through a fresh installation from zero (one import, one round of each active kind, repeat check and backup drill) before giving the green light for the home album.

**Privacy rule for both checklists:** Keep every test album in its own private folder on loopback (`127.0.0.1`) or a trusted home network. Never touch an existing home album, family photos, personal Google accounts or real credentials during a rehearsal. Record only platform versions, step numbers and pass/fail notes when reporting back; keep paths, passwords, addresses and screenshots private.

```mermaid
flowchart LR
  install["1. Clean install & demo"] --> import["2. Made-up import & Takeout preview"]
  import --> rounds["3. One round per Training module"]
  rounds --> degraded["4. Degraded & interrupted checks"]
  degraded --> restore["5. Backup & restore drill"]
```

---

## Part 1: Fresh-agent rehearsal script (made-up family only)

Start from a clean checkout of `main` in a temporary workspace with 64-bit CPython 3.12 (for full ONNX Runtime wheel coverage), Tesseract with English (`eng`), and no prior Our Days files. Follow only the public documentation ([SETUP.md](../../album/SETUP.md), [Agent setup](../Agent-setup.md), [Training](../flows/training.md), [Google Takeout](google-takeout.md)). Stop and record any missing prerequisite, unclear term or doc mismatch.

### 1. Clean install with local models and demo check

1. Run the one-command demo check from the repository root:
   ```sh
   python3 scripts/try-demo.py --install --check
   ```
2. Create the album environment from [SETUP.md](../../album/SETUP.md#1-get-the-code) using `.venv/bin/python setup_readers.py` (which downloads and SHA-256-verifies the ~660 MB pinned models and worker wheels into private `~/.ourdays-readers`, and runs offline afterwards; review [THIRD-PARTY-NOTICES.md](../../THIRD-PARTY-NOTICES.md) first). Then run the automated install rehearsal:
   ```sh
   album/.venv/bin/python scripts/rehearse-install.py
   ```
3. Start a persistent made-up album in a fresh private folder using `album/config/family.example.json` (on loopback; start once first to create the album folder — or create the throwaway admin on the admin page with the setup code it prints — then add an admin in non-interactive runs via `album/.venv/bin/python album/home_album.py add-admin <name> --folder <folder>`).
4. Stop the album, restart it with the same folder, sign in to `/admin.html`, and confirm `/api/health`, `/api/admin/ready`, `/`, and `/tv.html` all answer cleanly. Confirm `/api/admin/ready` reports `documents`, `privacy`, and `faces` as `done` (active), and `/api/admin/training` reports `readerState: "done"` on those modules plus `startingParameters: true` on shipped modules before local rounds.

### 2. Made-up family groups, Takeout preview and first import

1. In **Admin → Family**, verify member groups (`family`, `relatives`, `friends`, `pets`) save and survive reload, and appear correctly on the album page and `/tv.html`.
2. Prepare a small synthetic photo set and a synthetic Google Takeout folder/ZIP (made-up drawings only, e.g. `node demo/weekend.mjs <new-dir>` — metadata lives in `weekend.json`, not embedded EXIF — plus a synthetic Takeout directory with `.json` sidecars including trashed and archived items).
3. Test the **"Only together with others"** (`withOthers`), hidden/trash/archive skip-by-default, and Takeout rules in an import app (these rules run in the desktop importers, not on `/upload.html`; for a headless check without a GUI or real library, run `swift run ImportChecks` on macOS or `dotnet run --project windows/Checks` on Windows): verify a solo photo of a `withOthers` member is skipped, a group photo with an included member is selected, Apple Photos Hidden and Takeout trashed/archived items are skipped by default, and a photo carrying a `"Keep out"` person is always blocked.
4. Import one batch (via an import app or `/upload.html`) into the made-up album:
   - Confirm visible events and trips form as described in [Events and trips](../flows/events-and-trips.md).
   - Confirm doubtful documents, privacy holds, or look-alikes wait in **Sort imports** and never reach the public album or TV.
   - Run a second import pass on the same synthetic library and verify already-imported photos are skipped (0 repeated image bytes). If testing over HTTPS with an import app, run **Check for changes** and confirm preview/apply adds missing metadata without resending images.

### 3. One round of each active module under Training

Open **Admin → Recognition → Training** (`GET /api/admin/training`) and check every card currently active on `main`:

1. **Documents:**
   - Confirm the reader is active (`readerState: "done"`) and built-in starting parameters (aggregate numbers only) are shown before local rounds.
   - Start a short round if questions are available; answer one question, press **Back** to verify the previous answer can be changed, press **Pause** and reload to confirm progress is preserved, then finish the round.
   - Check the verification card: when fewer than `60` candidates exist, confirm the page shows `"Too few photos to check yet (N of 60) — suggestions only."` and does not offer **Start verification**. When `60+` candidates exist, start a verification sample and confirm that even after verification passes (`0` errors, upper bound `<= 5%`), the card stays in **Suggestions only** until you press **Turn on auto-hide** (`POST /api/admin/training/documents/toggle`), and that **Turn off auto-hide**, a rule change, a confirmed error, or a backup restore clears the switch while keeping existing holds in **Hidden by filter**.
   - Open **Hidden by filter** (`GET /api/admin/training/hidden`) and verify the route loads cleanly (it stays empty until a 60+ verification passes and auto-hide is switched on; when holds exist, verify returning a photo releases only that filter's hold and keeps any other hold intact).
2. **Privacy:**
   - Confirm the privacy reader is active (`readerState: "done"`) by default after standard `setup_readers.py` setup and shows built-in starting parameters before local rounds.
   - If questions are available, complete one short round, verify held uploads wait for a decision and never leak to `/` or `/tv.html`, and verify automatic hiding inside the album stays off unless explicitly enabled after verification.
3. **Series:**
   - Open a series round (`width-1` through `width-5`, depending on the burst widths present in the test album) and answer a full round (`compact`, `all`, `different`, `unsure`); finishing the round applies answered bursts directly and starts the background stacks run (`GET /api/admin/training/series/runs`) over any remaining unreviewed bursts.
   - Confirm **Collapse** is offered by default (`collapse: true` on `GET /api/admin/series/wider` and `GET /api/admin/event-series/<id>`) and that uncollapsed handling (**Keep all separately** or **Hide extra frames**) can be chosen per review group.
   - Run **Undo** on a completed stacks run and confirm the post-undo message reports restored stacks and why any later-edited or already-undone groups were skipped (`laterEdit`, `laterUndo`, `changed`).
   - Make a deliberate cover or stack correction in **Groups and covers** and confirm the series module keeps manual choices intact on subsequent runs.
4. **People (background face reader, Other faces, Automatic naming, Forget & Restore):**
   - Confirm the background face reader is active (`readerState: "done"`) by default after standard `setup_readers.py` setup, runs completely offline, and starts with **Automatic naming** off.
   - Confirm **Confirm people** and **Other faces** work on imported photos with faces (note that simple drawn cartoon figures will not trigger YuNet, so for a drawn synthetic or `--manual-readers` rehearsal from `album/`, run `.venv/bin/python -B -m unittest test_admin_naming.PersonalNamingTests test_admin_naming.RecurringFacesTests` — keep synthetic fixtures in test albums only):
     - **Other faces** lists recurring unnamed groups (`>= 2` events) with up to 6 examples, names only ticked examples, and supports **Later**, **Not a relative**, and **Return**.
     - **Automatic naming** requires a `100+`-photo independent blind check with `0` mistakes before the per-person opt-in switch can be enabled; toggling off or answering `no` on one follow-up control immediately pauses that person and removes their system names from family views (`/api/library/year/<yyyy>`) while keeping library tags and manual confirmations visible.
     - **Forget** previews counts before confirming, removes learned examples, confirmations, system names and prints for that person without altering original photos or library labels, and restoring a pre-Forget backup pauses recognition until the administrator chooses **Reapply** or **Clear** (`POST /api/admin/people/auto-name/recover`).
5. **Event covers:**
   - Confirm `GET /api/admin/training` advertises `questions: true` on `covers`, run one short cover comparison round (`GET /api/admin/training/covers/round`, `POST /api/admin/training/covers/answer`), and check that the automatic cover pass started when the round closes (or via `POST /api/admin/training/covers/restore`) updates only events without a manual cover (requiring a gain `> 0.05`), leaves manual votes untouched, and restores previous automatic covers on **Undo** (`POST /api/admin/training/covers/runs/<id>/undo`).

### 4. Degraded and interrupted-processing checks

1. **Disabled OCR (`tesseract` unavailable):** On a standard install where `setup_readers.py` pinned the absolute Tesseract path in `.venv/ourdays-readers.json`, clear or break `"ocr"` in `ourdays-readers.json` and start the service without `tesseract` on `PATH` — confirm **Is everything ready?** reports `documents: "needs"` and `/upload.html` (`/api/uploads/status`) shows `documentCheck: false` while uploads keep working. (Under `--manual-readers` with no `ourdays-readers.json` and no `tesseract` on `PATH`, `documents` reports `"off"`.)
2. **Unavailable or `--manual-readers` privacy/face worker:** Confirm an album set up with `--manual-readers` (or with a broken/missing reader) reports the missing reader clearly in **Is everything ready?** and **Training**, keeps previously held photos safely hidden, and pauses new uploads safely when a configured privacy reader fails. If privacy screening was previously verified, confirm an unavailable worker shows it as paused and blocks both holds and enabling, while a temporary outage alone keeps the stored switch so the same reader can resume once available again (switching off, a confirmed error, a rule change, or a backup restore clears permission).
3. **Interrupted processing:** Stop the album service cleanly (or terminate it) while background work or a round is in progress, restart the service, and confirm committed answers and holds remain intact while unfinished queue work resumes without duplicating actions.

### 5. Backup and restore rehearsal

1. Configure a second empty local folder under **Admin → Settings → Backup** and run a backup.
2. Run `album/.venv/bin/python album/restore_check.py --backup <backup-dir>/album-backup --scratch <scratch-dir>` (point `--backup` at the `album-backup` child folder holding `ALBUM-BACKUP.json`; the `--backup` drill picks a free loopback port internally, while `--port` is only used with `--live-db`) and verify it passes with version 2 marker and processing checksums (`holdsSHA256`, `decisionsSHA256`, `checkpointsSHA256`).
3. Restore the backup into a separate clean folder following [Restore for real](../flows/backup-and-restore.md#restore-for-real), disconnect the backup destination, start the service on a different loopback port (passing `--family <restored-family.json>` and, in `files` mode such as a fresh `home_album.py` backup, `--catalog /assets/manifest.json`), and verify visible photos, hidden photos, holds, Training rounds/rules, and member groups match, while filter auto-hide switches start off (`enabled: false`) after restore.
4. Stop all temporary servers and delete the temporary rehearsal folders.

---

## Part 2: Owner test script (fresh start with local models, one import, one round of each kind)

Use this checklist before approving a new release for the household album. Run it in a **brand-new folder** separate from the real home album, with a throwaway administrator password. Originals in your photo libraries are never modified.

### Step 1: Fresh start (plain install with models)

- [ ] Review what standard setup downloads (~660 MB of local models plus pinned wheels and Tesseract OCR; see [What setup downloads](../../album/SETUP.md#what-setup-downloads) and [THIRD-PARTY-NOTICES.md](../../THIRD-PARTY-NOTICES.md)).
- [ ] Install the candidate revision from zero using 64-bit CPython 3.12, Tesseract with English (`eng`), and [SETUP.md](../../album/SETUP.md) (or [Start the album automatically](../Home-service.md)) — no extra model command or opt-in flag needed. Confirm setup finishes cleanly and the server runs **offline afterwards**.
- [ ] Start the album, create one administrator account, and sign in over loopback or trusted HTTPS.
- [ ] Open **Admin → Settings → Is everything ready?** and confirm **Documents**, **Privacy** and **Faces** all show active (**Done**) before importing any photos.
- [ ] Open **Admin → Recognition → Training** and confirm the active modules show their readers as active and display built-in **Starting parameters** (aggregate numbers only, ready to fine-tune from the first import).
- [ ] Confirm the album opens empty in a phone/laptop browser and on `/tv.html`.
- [ ] Open **Admin → Family**, set your test members into `family`, `relatives`, `friends` (and `pets` if used), and confirm the groups show on the album page and TV.

### Step 2: One import (with hidden skip and Google Takeout preview)

- [ ] If testing Google Photos, follow [Export your photos from Google Photos (Google Takeout)](google-takeout.md) with a small test export (or one shared day).
- [ ] Open the Mac or Windows importer, connect to the test album, and configure at least one `"Include"`, one `"Only together with others"`, and one `"Keep out"` rule.
- [ ] Check the **Preview** counts and confirm:
  - `"Keep out"` photos never appear in the selection;
  - Apple Photos **Hidden** items and Google Takeout **trash** and **archived** items are skipped by default (Takeout archive stays off unless you explicitly tick it).
- [ ] Send one batch (for example, one shared day from two devices or one small Takeout folder/ZIP).
- [ ] Open the album and confirm:
  - Events and trips look right (home vs trip separation).
  - Doubtful documents/screenshots, sensitive/privacy holds, and look-alikes are caught from the first import using the built-in starting parameters, wait in **Sort imports**, and never appear on the public album or TV.
- [ ] Run a second pass on the exact same source without adding new photos: confirm **0 repeated image bytes** are uploaded. (Over HTTPS, also try **Check for changes** to preview metadata updates.)

### Step 3: One round of each kind under Training

Open **Admin → Recognition → Training** and check each active module (all five work from the first import and fine-tune locally as you answer):

- [ ] **Documents:** Active from the start. Complete one short round (try **Back** once and **Pause** / reload once). Check the verification message (`Too few photos to check yet` below 60, or **Start verification** at 60+); verify a passed check stays in **Suggestions only** until you explicitly press **Turn on auto-hide**, and turning it off leaves existing holds in **Hidden by filter** until returned. If any photo is held by the filter, inspect **Hidden by filter** and test returning one photo.
- [ ] **Privacy:** Active from the start with built-in starting parameters. Complete one short round, confirm held uploads wait in **Sort imports** and never leak to the album or TV, and confirm inside-album questions never auto-hide without your decision (or explicit verification + opt-in switch for hard checks).
- [ ] **Series:** Active with built-in starting parameters. Complete one five-width round (`compact` / `all` / `different` / `unsure`) so the stacks run applies to the test album (note that **Collapse** starts on by default), inspect a stack on the album page, test **Undo** on the run and check the confirmation message, and test pinning a cover in **Groups and covers**.
- [ ] **People:** Active from the start with the local YuNet/SFace reader and built-in review starting parameters (seeded from your imported Apple/Google labels). Check **Confirm people**, review one recurring group in **Other faces** (naming only ticked examples), verify **Automatic naming** stays off unless a person passes a 100-photo blind check and you explicitly switch them on (and that switching off or rejecting one control hides system names from the family view immediately), and test **Forget** preview/confirm on a test person (verifying library labels stay intact).
- [ ] **Event covers:** Active with built-in starting parameters. Complete one short cover round under **Training → Event covers**, check that the automatic pass never overwrites a cover you picked manually, and test **Undo** on the cover run.

### Step 4: Backup, restore and green light

- [ ] Run **Admin → Settings → Backup** to a second folder/disk and verify the restore check passes.
- [ ] Hide one test photo first, then confirm **Delete for good** removes it from the album and blocks re-importing the same file.
- [ ] Check both English and Ukrainian if your family uses both languages.
- [ ] Record any rough edges or unclear wording privately before giving the green light on [Preview 3](../Preview-3.md).
- [ ] Stop the test server and delete the temporary test folder afterwards.
