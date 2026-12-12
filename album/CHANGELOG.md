# Changes to the album

Newest first. Each entry says what changed, why, what was checked and what was not.

## 2026-12-12 — The album takes photos from an import app and places them by itself

- **What:** the album's side of import contract 2, which the Mac app in this repository speaks (`IMPORT.md`).
  - New routes: `GET /api/import/info` (album name and members), `POST /api/import/known` (which photos of a library the album already received), `POST /api/import/batches`, `POST /api/import/batches/<id>/finish`.
  - A file may come with what the sender's library says about it (`X-Source-Id`, `X-Source-Rev`, `X-Taken-At`, `X-Location`). Time and place fill only what the file itself lacks.
  - At finish the album puts every photo that passed the checks into an event by itself (`UploadStore.auto_groups`): home photos into the week group of that home, away photos into the trip of their days or a new one, photos without a place by who is in them. Home photos never go into a trip.
  - Plain repeats settle themselves (`Admin.import_settle`): a copy of a picture the album has is set aside, another frame of a moment the album shows goes behind that photo. Each is a step a parent can take back. Documents and unsure look-alikes wait on "Held at upload", now with the people the app named.
  - A member may be marked `"kind": "pet"` in the family settings; a photo may be sent for a pet without naming a person.
  - `homes-set` also stores `grouping.bridgeKm` and `grouping.weeklyHomeGroups`, which the placing uses.
  - In a batch an app opened, files are listed by the app's own ids. The upload page does not list such batches.
- **Why:** importing has to be one step for a person: pick the people, press a button. Until now every upload needed someone to propose events and confirm them.
- **Checked:** `test_import.py` (15 tests: placing at home, on a trip, next to a trip, without a place, without homes; counts that always add up; repeats, documents, unreadable and undated files; finishing twice; what is known before and after; pets; refusals). All other tests still pass. The Mac app's real client (`Sources/AlbumCore`, built unchanged) imported nine made-up pictures into this service over the network three times: first run 8 added and 1 unreadable, second run sent only the failed one again, a freshly set-up app got "already in the album" for all 8.
- **Not checked:** speed on an album of tens of thousands of photos; the app's screens (only its client library was run).
- **Limits:** a new trip is named after the country unless the album already knows a place nearby. A capture time sent in UTC is stored as that UTC clock time; apps should send local time with its offset. An edited photo arrives as a second picture. A member's `kind` cannot be changed on the admin page yet, and the admin page does not yet show the named people on held cards.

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
