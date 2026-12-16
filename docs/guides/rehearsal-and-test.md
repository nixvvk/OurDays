---
title: Fresh-agent rehearsal and owner test script
summary: Rehearsal script for a fresh assistant on a made-up family (including degraded and interrupted modes) and a draft fresh-start test script for the household owner covering one import, Takeout preview, Training rounds and restore.
type: flow
audience: [family, developer, agent]
sources: [scripts/rehearse-install.py, scripts/try-demo.py, album/home_album.py, album/hosting/shared_edits.py, album/hosting/uploads.py, album/hosting/training.py, album/hosting/series_rounds.py, album/hosting/other_faces.py, album/hosting/auto_name.py, album/hosting/forget.py, album/hosting/forget_history.py, album/hosting/cover_rounds.py, album/restore_check.py]
verified: 29113c8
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

Start from a clean checkout of `main` in a temporary workspace with Python 3.12+ and no prior Our Days files. Follow only the public documentation ([SETUP.md](../../album/SETUP.md), [Agent setup](../Agent-setup.md), [Training](../flows/training.md), [Google Takeout](google-takeout.md)). Stop and record any missing prerequisite, unclear term or doc mismatch.

### 1. Clean install and demo check

1. Run the one-command demo check from the repository root:
   ```sh
   python3 scripts/try-demo.py --install --check
   ```
2. Create the album environment from [SETUP.md](../../album/SETUP.md) and run the automated install rehearsal:
   ```sh
   album/.venv/bin/python scripts/rehearse-install.py
   ```
3. Start a persistent made-up album in a fresh private folder using `album/config/family.example.json` (on loopback with a throwaway admin password created via `album/.venv/bin/python album/home_album.py add-admin <name> --folder <folder>`, or `album/hosting/shared_edits.py add-admin <name> --db <folder>/album.sqlite3`).
4. Stop the album, restart it with the same folder, sign in to `/admin.html`, and confirm `/api/health`, `/api/admin/ready`, `/`, and `/tv.html` all answer cleanly.

### 2. Made-up family groups, Takeout preview and first import

1. In **Admin → Family**, verify member groups (`family`, `relatives`, `friends`, `pets`) save and survive reload, and appear correctly on the album page and `/tv.html`.
2. Prepare a small synthetic photo set and a synthetic Google Takeout folder/ZIP (made-up drawings only, e.g. `node demo/weekend.mjs <new-dir>` — metadata lives in `weekend.json`, not embedded EXIF — plus a synthetic Takeout directory with `.json` sidecars).
3. Test the **"Only together with others"** (`withOthers`) and Takeout rules in an import app (these rules run in the desktop importers, not on `/upload.html`; for a headless check without a GUI or real library, run `swift run ImportChecks` on macOS or `dotnet run --project windows/Checks` on Windows): verify a solo photo of a `withOthers` member is skipped, a group photo with an included member is selected, and a photo carrying a `"Keep out"` person is always blocked.
4. Import one batch (via an import app or `/upload.html`) into the made-up album:
   - Confirm visible events and trips form as described in [Events and trips](../flows/events-and-trips.md).
   - Confirm doubtful documents or look-alikes wait in **Sort imports** and never reach the public album or TV.
   - Run a second import pass on the same synthetic library and verify already-imported photos are skipped (0 repeated image bytes). If testing over HTTPS with an import app, run **Check for changes** and confirm preview/apply adds missing metadata without resending images.

### 3. One round of each active module under Training

Open **Admin → Training** (`GET /api/admin/training`) and check every card currently active on `main`:

1. **Documents:**
   - Start a short round if questions are available; answer one question, press **Back** to verify the previous answer can be changed, press **Pause** and reload to confirm progress is preserved, then finish the round.
   - Check the verification card: when fewer than `60` candidates exist, confirm the page shows `"Too few photos to check yet (N of 60) — suggestions only."` and does not offer **Start verification**. When `60+` candidates exist, start a verification sample and confirm that even after verification passes (`0` errors, upper bound `<= 5%`), the card stays in **Suggestions only** until you press **Turn on auto-hide** (`POST /api/admin/training/documents/toggle`), and that **Turn off auto-hide**, a rule change, a confirmed error, or a backup restore clears the switch while keeping existing holds in **Hidden by filter**.
   - Open **Hidden by filter** (`GET /api/admin/training/hidden`) and verify returning a photo releases only that filter's hold and keeps any other hold intact.
2. **Privacy (optional worker):**
   - On a fresh install without a `privacy/` folder, verify the optional privacy worker is off by default and does not fail uploads or block other modules.
3. **Series:**
   - Open a series round (`width-1` through `width-5`, depending on the burst widths present in the test album) and answer a full round (`compact`, `all`, `different`, `unsure`); finishing the round starts the background stacks run (`GET /api/admin/training/series/runs`).
   - Confirm **Collapse** is offered by default (`collapse: true` on `GET /api/admin/series/wider` and `GET /api/admin/event-series/<id>`) and that uncollapsed handling (**Keep all separately** or **Hide extra frames**) can be chosen per review group.
   - Run **Undo** on a completed stacks run and confirm the post-undo message reports restored stacks and why any later-edited or already-undone groups were skipped (`laterEdit`, `laterUndo`, `changed`).
   - Make a deliberate cover or stack correction in **Groups and covers** and confirm the series module keeps manual choices intact on subsequent runs.
4. **People (optional background reader, Other faces, Automatic naming, Forget & Restore):**
   - Confirm the optional background face reader is off by default on a fresh installation and leaves the rest of the album working.
   - With a test-only synthetic face fixture (a real background reader needs both `OURDAYS_FACE_PYTHON` as an absolute interpreter path and `OURDAYS_FACE_MODELS` as an absolute directory path; for a no-weights rehearsal from `album/`, run `album/.venv/bin/python -B -m unittest test_admin.PersonalNamingTests test_admin.RecurringFacesTests` — keep synthetic fixtures in test albums only), confirm:
     - **Other faces** lists recurring unnamed groups (`>= 2` events) with up to 6 examples, names only ticked examples, and supports **Later**, **Not a relative**, and **Return**.
     - **Automatic naming** requires a `100+`-photo independent blind check with `0` mistakes before the per-person opt-in switch can be enabled; toggling off or answering `no` on one follow-up control immediately pauses that person and removes their system names from family views (`/api/library/year/<yyyy>`) while keeping library tags and manual confirmations visible.
     - **Forget** previews counts before confirming, removes learned examples, confirmations, system names and prints for that person without altering original photos or library labels, and restoring a pre-Forget backup pauses recognition until the administrator chooses **Reapply** or **Clear** (`POST /api/admin/people/auto-name/recover`).
5. **Event covers:**
   - Confirm `GET /api/admin/training` advertises `questions: true` on `covers`, run one short cover comparison round (`GET /api/admin/training/covers/round`, `POST /api/admin/training/covers/answer`), and check that the automatic cover pass started when the round closes (or via `POST /api/admin/training/covers/restore`) updates only events without a manual cover (requiring a gain `> 0.05`), leaves manual votes untouched, and restores previous automatic covers on **Undo** (`POST /api/admin/training/covers/runs/<id>/undo`).

### 4. Degraded and interrupted-processing checks

1. **Disabled OCR (`tesseract` unavailable):** Start the service in an environment without `tesseract` on `PATH`. Open `/upload.html` and confirm the page displays the notice that automatic document and screenshot checks are off, while uploads and other modules keep working.
2. **Unavailable optional privacy model:** Confirm an album without `privacy/` (or with the worker stopped) keeps uploads and other Training modules working and never silently opens a previously held photo. If privacy screening was previously verified, confirm an unavailable worker shows it as paused and blocks both holds and enabling, while a temporary outage alone keeps the stored switch so the same reader can resume once available again (switching off, a confirmed error, a rule change, or a backup restore clears permission).
3. **Interrupted processing:** Stop the album service cleanly (or terminate it) while background work or a round is in progress, restart the service, and confirm committed answers and holds remain intact while unfinished queue work resumes without duplicating actions.

### 5. Backup and restore rehearsal

1. Configure a second empty local folder under **Admin → Backup** and run a backup.
2. Run `album/.venv/bin/python album/restore_check.py --backup <backup-dir>/album-backup --scratch <scratch-dir>` (point `--backup` at the `album-backup` child folder holding `ALBUM-BACKUP.json`; the `--backup` drill picks a free loopback port internally, while `--port` is only used with `--live-db`) and verify it passes with version 2 marker and processing checksums (`holdsSHA256`, `decisionsSHA256`, `checkpointsSHA256`).
3. Restore the backup into a separate clean folder, start the service on a different loopback port, and verify visible photos, hidden photos, holds, Training rounds/rules, and member groups match, while filter auto-hide switches start off (`enabled: false`) after restore.
4. Stop all temporary servers and delete the temporary rehearsal folders.

---

## Part 2: Owner test script (draft — fresh start, one import, one round of each kind)

Use this checklist before approving a new release for the household album. Run it in a **brand-new folder** separate from the real home album, with a throwaway administrator password. Originals in your photo libraries are never modified.

### Step 1: Fresh start

- [ ] Install the candidate revision into a fresh folder using [SETUP.md](../../album/SETUP.md).
- [ ] Start the album, create one administrator account, and sign in over loopback or trusted HTTPS.
- [ ] Confirm the album opens empty in a phone/laptop browser and on `/tv.html`.
- [ ] Open **Admin → Family**, set your test members into `family`, `relatives`, `friends` (and `pets` if used), and confirm the groups show on the album page and TV.

### Step 2: One import (with Google Takeout preview)

- [ ] If testing Google Photos, follow [Export your photos from Google Photos (Google Takeout)](google-takeout.md) with a small test export (or one shared day).
- [ ] Open the Mac or Windows importer, connect to the test album, and configure at least one `"Include"`, one `"Only together with others"`, and one `"Keep out"` rule.
- [ ] Check the **Preview** counts (and verify `"Keep out"` photos never appear in the selection).
- [ ] Send one batch (for example, one shared day from two devices or one small Takeout folder/ZIP).
- [ ] Open the album and confirm:
  - Events and trips look right (home vs trip separation).
  - Doubtful documents/screenshots or look-alikes wait in **Sort imports** and do not appear on the public album or TV.
- [ ] Run a second pass on the exact same source without adding new photos: confirm **0 repeated image bytes** are uploaded. (Over HTTPS, also try **Check for changes** to preview metadata updates.)

### Step 3: One round of each kind under Training

Open **Admin → Training** and check each active module:

- [ ] **Documents:** Complete one short round (try **Back** once and **Pause** / reload once). Check the verification message (`Too few photos to check yet` below 60, or **Start verification** at 60+); verify a passed check stays in **Suggestions only** until you explicitly press **Turn on auto-hide**, and turning it off leaves existing holds in **Hidden by filter** until returned. If any photo is held by the filter, inspect **Hidden by filter** and test returning one photo.
- [ ] **Privacy:** Confirm it is off by default on a fresh install unless you deliberately installed `privacy/`. If installed, complete one short round and confirm no held photo leaks to the album or TV.
- [ ] **Series:** Complete one five-width round (`compact` / `all` / `different` / `unsure`) so the stacks run applies to the test album (note that **Collapse** starts on by default), inspect a stack on the album page, test **Undo** on the run and check the confirmation message, and test pinning a cover in **Groups and covers**.
- [ ] **People:** Confirm the optional background face reader is off unless you configure it. With a face index, check **Confirm people**, review one recurring group in **Other faces** (naming only ticked examples), verify **Automatic naming** stays off unless a person passes a 100-photo blind check and you explicitly switch them on (and that switching off or rejecting one control hides system names from the family view immediately), and test **Forget** preview/confirm on a test person (verifying library labels stay intact).
- [ ] **Event covers:** Complete one short cover round under **Training → Event covers**, check that the automatic pass never overwrites a cover you picked manually, and test **Undo** on the cover run.

### Step 4: Backup, restore and green light

- [ ] Run **Admin → Backup** to a second folder/disk and verify the restore check passes.
- [ ] Hide one test photo first, then confirm **Delete for good** removes it from the album and blocks re-importing the same file.
- [ ] Check both English and Ukrainian if your family uses both languages.
- [ ] Record any rough edges or unclear wording privately before giving the green light on [Preview 3](../Preview-3.md).
- [ ] Stop the test server and delete the temporary test folder afterwards.
