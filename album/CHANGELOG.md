# Changes to the album

Newest first. Each entry says what changed, why, what was checked and what was not.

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
