---
title: "Splitting admin.js and shared_edits.py"
summary: Plan for after Preview 5. Which parts the two largest files have, the new files, the order of the pull requests, and what gets in the way.
type: overview
audience: [developer, agent]
sources: [album/dist/admin.js, album/hosting/shared_edits.py, album/dist/admin.html, album/build_locales.py, album/refresh_static_frontend.py, scripts/check-size.py]
verified: 13eb09e
---

# Splitting admin.js and shared_edits.py

**A plan. No code moves before Preview 5 is out.** Every step only moves code: no new names, no build tool, no change in what a family sees. Sizes are in KB of 1,024 bytes.

## 1. What the two files hold

**`album/dist/admin.js`: 407 KB, 7,082 lines, 545 names that every script of the page can see.** Most tools call only two parts: the helpers (`$`, `api`, `esc`, `toast`) and the menu (`openTool`, `load`). The stronger ties:

- Other faces and automatic names use the accuracy test (`training`). Covers and documents use some of its helpers too.
- People and Results call each other.
- The Overview uses the words for the backup from Settings.
- `openTool` calls 22 parts. `showLogin` calls 20 and clears about 45 of their variables at sign-out.

**`album/hosting/shared_edits.py`: 326 KB, 5,247 lines.** The class `Admin` is almost half of it (156 KB). Then come `Handler` with all routes (54 KB, of which `admin_request` 29), `PeopleReview` (40 KB) and `Store` (30 KB). Inside `Admin`, series, stacks and scenes are tied closely. The other topics share a few helpers, such as `log` and `hidden_ids`.

## 2. New files and the order

Each row is one pull request. Page and server do not depend on each other after step 0.

| Step | New files (KB) |
|---|---|
| 0. Prepare, nothing moves | One list of the page's scripts, read from `admin.html`, for the build, the hashed copies and the tests. One test helper that loads all of them. `versions.py`, see section 3. |
| Page 1 | `admin-base` 5, `admin-training` 45, `admin-face-names` 31 (other faces, automatic names), `admin-filtered` 20 (documents, photos hidden by filters), `admin-covers` 14 |
| Page 2 | `admin-people` 47 (with pets), `admin-results` 17, `admin-held` 28 (Sort imports), `admin-review` 25 (with hidden photos and the viewer) |
| Page 3 | `admin-events` 30 (search, homes, trips), `admin-dates` 28 (with photo turns), `admin-series` 17 (with stacks) |
| Page 4 | `admin-imports` 25, `admin-settings` 33 (with accounts, backup, family, music), `admin-overview` 21. **`admin.js` keeps 20:** sign-in, menu, start. |
| Server 1 | `edit_rules.py` 7 (constants, small helpers), `store.py` 34, `archive.py` 9 |
| Server 2 | `people_review.py` 45 (with the positions of faces) |
| Server 3 | `admin_stacks.py` 34 (with scenes), `admin_series.py` 22 (with covers) |
| Server 4 | `admin_held.py` 35 (with imports), `admin_hidden.py` 34 (with review and favourites) |
| Server 5 | `admin_family.py` 22 (accounts, settings, members), `admin.py` 11 (start, overview, backup) |
| Server 6 | `admin_routes.py` 29, `web.py` 31. **`shared_edits.py` keeps about 13:** the version, the commands, and the old names for those who import them. |

The topics of `Admin` become base classes: `class Admin(Stacks, Series, Held, …)`. Every `self.` call stays as it is. `admin_request` becomes a base class of `Handler` in the same way.

**Proof in each pull request:** a script takes all definitions before and after and shows that each text is identical and exists once. What is new (imports, script tags, class lines) is listed by itself. Then all suites, and Chrome opens every tool and signs out.

**The page was tried on a copy.** With all 16 files, Chrome opened the 23 tools of an empty invented album and signed out: no errors, and each tool showed as much text as today. 333 of 348 page tests passed. The other 15 load `admin.js` alone or search its text, and step 0 corrects them. For the server, only the calls between the new files were checked: no two files need each other. Its split was not run.

## 3. What gets in the way

**The page**
- **Globals and order.** The scripts stay ordinary scripts, so they still see each other's names. `admin-base` loads first and `admin.js` last, because its last lines start the page. The order between them is free. Each file needs its own `'use strict'`.
- **Lists of file names:** `build_locales.py`, `refresh_static_frontend.py`, `test_config.py`, `check-size.py`. A name missing in the second gives a page that does not start. This happened in the trial, and step 0 removes the risk.
- **Ukrainian copies** are made per file. In the trial their lines were the same as today, apart from empty lines and `'use strict'`.
- **Tests that read the source:** `test_locales.cjs`, `test_admin_videos.cjs`, `test_setup_code.cjs`, `test_welcome.cjs`, `test_config.py`, `test_video_review.py`.
- **`admin.html`** grows from 62.2 to 62.9 KB. Its limit is 64.

**The server**
- **The file is a program and a module.** `home_album.py` starts it for its commands. If a new file imported `shared_edits` then, it would load a second time, so none may. Nine modules import from it today, and they change to the new file in the step that moves the name.
- **The version must stay in this file, and only there.** The updater of an installed album, the restore, the packages and the Docker workflow read it as text. `versions.py` reads it the same way, and the new files take it from there.
- **Tests that replace a name** in `shared_edits` no longer reach moved code: `SCHEMA_VERSION` six times, `PUBLIC_CA` twice, `archive_load` once. They must name the new file. Such a test can pass without testing anything, so each one is checked by hand.
- **29 documentation pages** name one of the two files as a source.

**Open pull requests** on these files would conflict. Each step starts when none is open, and is merged the same day.

## 4. What a reader gains

The file in which one has to search, before and after:

| Change in | Page | Server |
|---|---|---|
| Events and trips | 407 → 35 | 326 → 34 (stacks, scenes) or 22 (series, covers) |
| Videos to check | Already its own file (`admin-videos.js`, 13). The helpers it calls: 407 → 5 | Already its own file (`video_review.py`). Its routes: 326 → 29 |
| People | 407 → 52, with Results 69 | 326 → 45 |

The page numbers include `admin-base`. Nobody reads 407 KB today, one searches. So the gain is fewer wrong hits, and two people can work on two tools without a conflict. All new files are under the normal limit of 1,000 lines and 64 KB, and both exceptions in `size-limits.txt` go.

## 5. What stays as it is

- **`openTool` and `showLogin`** stay whole in `admin.js`. If each tool cleared its own variables, sign-out would be easier to follow. But that is a change in behaviour and needs its own pull request.
- **`Store`** stays one class, and **`admin_request`** stays one method. They only move.
- **`uploads.py`** (196 KB) is the next candidate, with a page of its own.
- **`test_locales.cjs`** (298 KB) is split when somebody works on it, not here. Moving tests and code together would weaken the proof.
- **No JavaScript modules (`import`).** They would change how names are shared, and then the proof by comparing text no longer works.

**Advice:** step 0 and the four page steps first, because `admin.js` is at its limit now. The server can follow one step at a time, between other cards.
