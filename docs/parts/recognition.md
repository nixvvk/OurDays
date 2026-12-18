---
title: People recognition worker
summary: What the optional face-recognition worker reads, stores and never sends out, which commands and models it needs, how its suggestions reach the admin page, and how it is evaluated.
type: part
audience: [family, developer, agent]
sources: [album/recognition/README.md, album/recognition/opencv.py, album/recognition/models.py, album/recognition/build_index.py, album/recognition/indexer.py, album/recognition/matcher.py, album/recognition/incremental.py, album/recognition/sources.py, album/recognition/named.py, album/recognition/questions.py, album/recognition/guided.py, album/recognition/plan.py, album/recognition/read.py, album/recognition/checks.py, album/recognition/prepare_checks.py, album/recognition/nearcopy.py, album/recognition/evaluation.py, album/recognition/benchmark.py, album/recognition/trial.py, album/recognition/parity.py, album/recognition/standin.py, album/recognition/rebuild_check.py, album/hosting/shared_edits.py]
verified: f4e97d8
---

# People recognition worker

The recognition worker is optional. It can run as a separate background process for the service or as a standalone tool. It finds faces in the album's visible photos and builds a private index that lets the admin page suggest "this face looks like Anna". A suggestion needs an administrator’s confirmation. An administrator can separately [enable automatic names](../flows/people.md#turn-on-names-for-one-person) for a person who passes a blind check.

The worker is off by default. A fresh album has no index, and the People tools stay hidden until a populated index exists.

## What it does

- Reads every visible photo of the album once, finds faces and turns each into a 128-number vector (a "face print").
- Writes the faces, their positions and similarity links to one private SQLite file next to the album database.
- Groups similar faces so the admin page can ask about up to twelve at once.
- Offers the same code as offline tools to measure how often its guesses agree with the photo tags.

## What it does not do

- It does not assign a name. The planner always writes `names=[]`, `automatic='off'` and `record=None` (`recognition.plan.plan`). The service checks the administrator’s permission and the verified face and photo pairs before applying a system name.
- It does not treat an unanswered suggestion as evidence. Only a confirmed answer or a photo tag teaches the next suggestion.
- It does not change which photos are visible, and it does not hide or delete a photo.
- It does not download anything while it runs. The only network code in the package is `recognition.models --fetch`, which runs only when asked.
- It does not run inside the album service. The service only reads the index file.

## What it reads, stores and never sends out

The live reader also accepts finished, explicitly unlabelled imports once document and privacy checks clear. The public album index excludes pending files. A saved confirmation can admit the current image. An automatic assignment also needs the current eligible face and rule, an enabled audit for that person, at least 100 checks, zero errors and an upper error bound of 1% or less. This stricter requirement applies to releasing a waiting import. Other suggestions stay private.

| Item | Detail |
|---|---|
| Reads | The "full" image file of each visible photo (`Admin.file_of(photo, "full")`), the family member list and aliases, the photo tags (`people`, `selections`), event numbers and years. Hidden photos and photos in removed events are skipped. |
| Stores in the index (`<album database>.people.sqlite3`) | Per photo: a stamp (`<size>-<mtime_ns>`) and the number of faces found. Per face: box (`x`, `y`, `w`, `h` as fractions of the picture), a `strong` flag, the 128-number vector, a group number. Links between faces (`edge`, score at least 0.43) and library hints (`hint`). A random `generation` string that changes at every successful build. |
| Stores in the album database | Only decisions and positions: `person_choice`, `person_exclusion`, `person_face`, `person_face_link`, `person_check`, `person_check_run`, `person_birthday`. No vectors and no images. See [data model](../reference/data-model.md). |
| Never sent out | Vectors, crops and paths. The worker reads image bytes with the local OpenCV and writes numbers only. The service shows a face crop or a photo with a frame only to a signed-in administrator on the home network (`GET /api/admin/people/{face}/crop` and `.../picture`, header `Cache-Control: private, no-store`). |

Keep the index outside the web root and outside cloud sync. It is a biometric index. It is not part of the built-in database backup. Decisions are, because they live in the album database.

## Models it needs

Two pinned OpenCV model files. The adapter `recognition.opencv.Extractor` checks the SHA-256 of both before loading and refuses any other file.

| Model | File | Size | Licence |
|---|---|---|---|
| YuNet face detector, 2023mar | `face_detection_yunet_2023mar.onnx` | about 233 kB | MIT |
| SFace face recogniser, 2021dec | `face_recognition_sface_2021dec.onnx` | about 38.7 MB | Apache-2.0 |

The worker also needs Python 3.12 or later, NumPy and an OpenCV build with `FaceDetectorYN` and `FaceRecognizerSF` (for example `opencv-python-headless`). It runs in a separate Python environment from the album service, which needs none of these. Step-by-step setup is in [album/recognition/README.md](../../album/recognition/README.md).

## How it works

1. **Scan.** `recognition.indexer.scan` runs the detector on each photo, using a pool of worker processes (one to eight). The image is first scaled to at most 1280 pixels on its long side. The detector keeps faces with score at least 0.60 and width at least 20 pixels. A face is stored only if it passes `Face.usable()`: detector confidence at least 0.80, box width at least 42 pixels, eye distance at least 12 pixels, sharpness at least 16. A face is `strong` (usable as a reference) if it passes the stricter gate: 0.86, 54, 16, 24. Photos whose file stamp is unchanged are not read again. A photo that cannot be read makes the whole scan fail, so a partial index is never published.
2. **Link.** `recognition.indexer.link` runs after the scan.
   - A face is a reference when it is `strong`, is the only detection in its photo, and its photo has exactly one tagged member. Those faces get a library hint: the best member for every other face, kept only if the score is at least 0.30 and three references from three different events support it (`Gallery.rank`).
   - Faces are grouped into complete-link clusters of at most 12 faces, with at most one face per photo. Two faces in the same event need similarity at least 0.50, faces from different events at least 0.56 (`clusters`).
3. **Replace.** `recognition.build_index.build` works on a temporary copy, checks the album did not change during the run (`Admin.fingerprint`), then replaces the old index in one step. Build only while the album is stopped.
4. **Suggest.** The running service (`PeopleReview` in `album/hosting/shared_edits.py`) reads the index and the current decisions, and recomputes suggestions after every decision. See [People flow](../flows/people.md) for the exact rules.

### The matching rule (`recognition.matcher.Gallery`)

- Vectors are compared by dot product (unit length).
- A distant year lowers the score by up to 0.04.
- For each member, only the best example from each event counts. The three best events are weighted 0.5, 0.3 and 0.2.
- The query's own event is excluded.
- `decide` returns a name only if the best member has three examples, the score reaches the rule's score and leads the runner-up by the rule's margin. A rejected name never promotes the runner-up. Two faces claiming the same person in one photo both go to review (`resolve_photo`).

## Its functions

### Commands

Run from the `album/` folder in the worker's Python environment.

| Command | What it does |
|---|---|
| `python -m recognition.models --models DIR [--fetch]` | Lists the two pinned files and checks their SHA-256. With `--fetch` it downloads a missing file over HTTPS. A wrong existing file is never overwritten. Exit 2 on failure. |
| `python -m recognition.build_index --db DB --webroot WEB --detector F --recognizer F [--workers N]` | Builds or refreshes the private index. Run again after imports. `--workers` default is 2. |
| `python -m recognition.prepare_checks --webroot WEB --db DB [--save] [--expected-pools U C]` | Plans one "Face checks" draw from the existing index and decisions. Prints counts only. Only `--save` stores the draw. A second draw is refused. |
| `python -m recognition.read --faces PATH --list LIST --models DIR [--workers N]` | Development tool. Writes a separate `readings` file for the offline planner. Not connected to the live review. |
| `python -m recognition.plan --faces F --input IN.json --output OUT.json` | Development tool. Plans cards offline from readings. Writes a file atomically. |
| `python -m recognition.standin figures.json result.json` | Runs the planner on drawn demo figures with made-up vectors. Needs no photos and no models. |
| `python -m recognition.rebuild_check` | Self-check of the storage path of the two worker commands, with made-up data. |

To reuse unchanged rankings, add `--links CACHE` to the planner command. Use a separate private file, for example `python -m recognition.plan --faces F --input IN.json --output OUT.json --links CACHE`.

### Modules

| Module | Purpose |
|---|---|
| `opencv` | `Extractor`, `Face`, pinned hashes `YUNET` and `SFACE`. |
| `indexer` | `scan`, `link`, `clusters`, `VERSION = "sface-2021dec-yunet-2023mar-v1"`. |
| `matcher` | `Gallery`, `Rule`, `decide`, `resolve_photo`. |
| `sources` | Where a name for a face comes from: `attribute`, `library`, `place`, `anchors`, `assign_inside`. |
| `named` | `named_cards`: asks about faces in photos that already carry the name. |
| `questions` | `schedule`: builds the full question list; `batches` splits it. |
| `guided` | `guided_round`, `setup_round`: the short rounds of Quick setup. |
| `plan` | `plan`, `execute`, `groups`: deterministic planner. |
| `incremental` | `Links` caches rankings by model, rule version, face features, event and year. |
| `checks` | `screen`, `draw`: the blinded verification sample. |
| `nearcopy`, `evaluation`, `benchmark`, `trial`, `parity` | Offline measurement. See "How it is evaluated". |

### What the administrator sees

These are the admin-page functions that the index feeds. Details of each step are in [People flow](../flows/people.md).

| Label on the admin page | What it does |
|---|---|
| "Quick setup" | Short rounds of up to ten groups, three normal rounds, five at most. |
| "Find a relative" | Browse untouched unnamed groups by distinct photo count. Single photos come last. |
| "Other faces" | Groups from the background reader. Up to six examples per group, with separate lists for deferred and dismissed groups. |
| "All groups" | Optional review of suggested names and groups without suggestions. The name filter counts only proposed matches for that person or pet. |
| "Later" and "Reviewed" | Postponed groups and past answers. |
| "Face checks" | The blinded random sample, up to four rounds of ten. Visible only after `prepare_checks --save`. |
| "Confirm selected", "Review later", "Not a family member", "None of these are …" / "This isn’t …", "Return to review", "Undo last decision" | The decisions. |
| Family page, birth date | Stops impossible suggestions for photos taken before a birth date. |

## How its suggestions reach the admin page

1. The administrator signs in on the admin page. The page asks `GET /api/admin/people?view=…&person=…&offset=…`.
2. `PeopleReview.state` reloads the index when the album, the member list, birth dates or the index file changed, recomputes the queue in `PeopleReview.queue`, and returns one card: a suggested member (may be empty), up to twelve faces, and the photo date and event title.
3. The page loads each face crop from `GET /api/admin/people/{face}/crop`, or the whole photo with a frame from `.../picture`.
4. A decision goes to `POST /api/admin/people/decide`. The request carries the `revision` token of the card. If the album, the decisions or the index changed meanwhile, the service answers 409 and the page reloads.
5. A confirmed name is written to `person_choice`. The album adds the name to the photo when it serves events (`Store.confirmed_names`). The original tags are never rewritten.
6. The top bar count ("inbox") includes the People questions left in the current round (`Admin.inbox`). The "Experimental tools" settings show whether an index exists: `off`, `indexed`, `empty` or `unavailable` (`Admin.optional_tools`).

## How it is evaluated

Nothing here proves the service is accurate. Counts measure workload. The tools measure agreement and give an upper bound for one pool.

- **Split.** `evaluation.split` puts each connected set of photos, events and links in one partition by hashing with a fixed seed: about 60% reference material, 20% for choosing a rule, 20% for a final check. `nearcopy.nearcopy_links` links photos whose 64-bit hashes differ by at most 3 bits, so copies cannot leak across partitions.
- **Trial.** `trial.run(pictures, seed, error_percent)` returns aggregate counts only. `benchmark.choose` searches score 0.38 to 0.80 in steps of 0.02 and margin 0.03, 0.05, 0.08, 0.10, 0.12, 0.15, 0.20. It needs at least 100 proposed names, and limits wrong names and false accepts to the given percentage. The result is labelled `proxy_only`: it measures agreement with photo tags, not truth.
- **Audit.** `evaluation.audit_keys` draws a uniform sample of automatic names. A person checks each one. `evaluation.audit` gives a one-sided 95% upper limit on errors for that finite pool.
- **Blinded checks in the album.** "Face checks" mixes up to 30 high-scoring but weakly supported suggestions with up to 10 randomly drawn well-supported ones (`checks.draw`). The page does not tell which is which. The summary counts only the random ones, per person. It never switches automatic naming on.
- **Comparison.** `parity.compare` compares the new planner with an older one on withheld answers and reports a binomial upper bound (`upper95`).

## How it connects to other parts

- [Admin page](admin-page.md): shows the queue and sends decisions.
- [Album service](album-service.md): `PeopleReview` reads the index; `Store.confirmed_names` overlays confirmed names; `Admin.members` and `Admin.add_relative` manage the family list.
- [Import flow](../flows/import.md): imported photos are not in the index until the worker runs again. The page shows how many are waiting (`waitingIndex`).
- [Series flow](../flows/series.md): the compact pass can read face boxes (never vectors) from the index to compare framing.
- [Privacy check](privacy-check.md): a separate optional worker for sensitive pictures. The two do not share files.

## Limits

- Needs the album stopped while indexing. Do not run two workers on the same album directory.
- A photo that cannot be read fails the whole run. The previous index stays in use.
- Comparisons grow quadratically with the number of usable faces. A second copy of the index is held during a build.
- A new photo needs an index update before it can appear in review.
- A detector can miss a tagged person. A single tag plus one detected face is a provisional label.
- Discovery cards sample at most 12 faces, one per photo. Only "Other faces" requires two events for a new group.
- The index is tied to one model version. A different model needs a new index file.
- Birth dates only remove impossible suggestions. They never remove tags or confirmed answers.
- Quick setup limits (10 groups, 3 normal rounds, 5 at most, 24 confirmed faces from 6 events per person) are workload limits, not accuracy claims.

## Where the code is

- `album/recognition/` (all modules above).
- `album/hosting/shared_edits.py`: `PeopleReview` (`refresh`, `queue`, `guide`, `check_state`, `state`, `change`, `picture`), `Store.confirmed_names`, `Admin.add_relative`, `Admin.optional_tools`, `face_tables`, `save_position`, `migrate_faces`.
- Routes in `Handler.admin_request`: `/api/admin/people`, `/api/admin/people/decide`, `/api/admin/people/relative`, `/api/admin/people/{id}/crop`, `/api/admin/people/{id}/picture`.

## Tests that cover it

- `album/recognition/test_*.py`: `test_matcher`, `test_indexer`, `test_opencv`, `test_models`, `test_sources`, `test_named`, `test_plan`, `test_checks`, `test_nearcopy`, `test_evaluation`, `test_parity`, `test_trial`, `test_read`, `test_standin`, `test_interface2`, `test_old_index`. They use made-up vectors and need no model files.
- `album/test_admin.py`, class `PeopleReviewTests`: confirm, undo, reject, rounds, checks, birth dates, saved face positions.

Run: `python -B -m unittest discover -s recognition -t .` from `album/` (see the [recognition guide](../../album/recognition/README.md)).
