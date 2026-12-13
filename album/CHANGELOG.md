# Changes to the album

Newest first. Each entry says what changed, why, what was checked and what was not.

## 2026-12-13 — Show a readable error when the TV cannot reach the album

- **What changed** — The Samsung launcher now loads `tv/launch.css` and `tv/launch.js` from the widget. The staging script sets one destination for its connection check and navigation. The TV guide covers local name resolution and certificate trust.
- **Why** — Tizen blocked the inline styles, leaving the connection error invisible. The TV could not resolve a local name and rejected the private certificate when connecting by IP.
- **Requested by the project owner.** Codex tested the fix on a Mac and a Samsung TV.
- **Checks** — The offline test verifies readable retry instructions. A second browser test opens a fictional album. On the TV, the corrected build displayed the error screen and then loaded the album, year tabs and cover images with a reachable address.
- **Deployment** — Installed 1.0.2 on one TV on 2026-12-13 using an explicitly selected local HTTP address. The owner confirmed the album opened and the physical remote worked after a normal relaunch. No changes to the server or other devices.

## 2026-12-12 — Connect a Samsung TV and build a private launcher

- **What changed** — `tv/README.md` covers the on-screen keypad, the two IP addresses, a full restart and reconnecting an idle development bridge. `scripts/stage-tv.py` puts the selected server address in an ignored build folder. `scripts/tv-launch.js` checks reachability and supports retry and Back.
- **Why** — Families can build a launcher without putting their home address in tracked source files. The TV can show Develop Mode before the Mac can connect.
- **Requested by the project owner.** Codex tested the build on a Mac with the owner at the TV.
- **Checks** — The desktop tests used a fictional album. The Tizen web build succeeded and Smart Development Bridge connected to a TV running Tizen 10.0. Transferring a package whose filename contained a space worked, but installation failed. Copying the signed package to a name without spaces fixed installation.
- **Deployment** — Installed and launched on one TV on 2026-12-12. On-screen playback still needs confirmation.

## 2026-12-12 — The album's code moved into this repository

- **What:** the service (`hosting/`), the pages (`dist/`, `locales/`), the family settings (`config/`), the page build, the regrouping scripts, the skills and the tests were copied from the private repository where the album was built for its first family, without its history. The Samsung TV wrapper is in `../tv/`.
- **Changed on the way:**
  - the first family's names, home cities, trips and server address were replaced by a made-up family of five with two homes (`config/family.example.json`); code, pages and tests use it when `config/family.json` does not exist;
  - the guides served by the site (`dist/upload-guide.txt`, `dist/https-guide.txt`) are written for any family; the build fills in the album's address and members;
  - `locales/album.tsv` keeps country names, months and the words the service writes; a family's own places and titles go into `config/album.tsv`, which git ignores;
  - the upload helper's batch title is "Photo archive · batch N";
  - `plan_regroup.py` writes its plans into `data/`, which git ignores.
- **Left in the private repository:** the pipeline that built the first archive on a Mac, the first family's records and notes, and the server set-up scripts written for that one server (HTTPS, deploy).
- **Why:** to share the album with other families from clean code that names no family.
- **Checked:** all tests pass in this folder (28 JavaScript, 173 Python); a search of every file for the first family's names, places, addresses and accounts finds nothing.
- **Not done:** no install route for a new family yet; an album cannot start empty yet; the pages have not been built and opened from this copy.
