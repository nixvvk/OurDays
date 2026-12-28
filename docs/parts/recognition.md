---
title: People recognition worker
summary: What the optional face-recognition worker reads, stores and never sends out, which commands and models it needs, how its suggestions reach the admin page, and how it is evaluated.
type: part
audience: [family, developer, agent]
sources: [album/recognition/README.md, album/setup_readers.py, album/readers.py, album/hosting/people_live.py, album/hosting/people_worker.py, album/hosting/people_generation.py, album/hosting/people_input.py, album/hosting/auto_name.py, album/hosting/face_audit.py, album/hosting/library_names.py, album/recognition/library_exam.py, album/recognition/shared_exam.py, album/hosting/doubtful_names.py, album/hosting/other_faces.py, album/hosting/forget.py, album/hosting/forget_history.py, album/recognition/opencv.py, album/recognition/video_tracks.py, album/recognition/video_match.py, album/recognition/service_child.py, album/hosting/video_people.py, album/hosting/video_checks.py, album/hosting/video_matching.py, album/hosting/video_own.py, album/test_video_people.py, album/recognition/test_video_tracks.py, album/recognition/models.py, album/recognition/build_index.py, album/recognition/indexer.py, album/recognition/matcher.py, album/recognition/incremental.py, album/recognition/sources.py, album/recognition/named.py, album/recognition/questions.py, album/recognition/guided.py, album/recognition/plan.py, album/recognition/read.py, album/recognition/checks.py, album/recognition/prepare_checks.py, album/recognition/nearcopy.py, album/recognition/evaluation.py, album/recognition/benchmark.py, album/recognition/trial.py, album/recognition/parity.py, album/recognition/standin.py, album/recognition/rebuild_check.py, album/hosting/shared_edits.py, album/hosting/recognition_results.py, album/recognition/calibration.py, album/recognition/pins.py, album/recognition/recurring.py, album/recognition/turns.py, album/recognition/look.py, album/hosting/people_look.py, album/hosting/import_look.py]
verified: bdb664e
---

# People recognition worker

The recognition worker finds faces in the album's visible photos (and finished, cleared unlabelled imports) and builds a private local index so the admin page can suggest "this face looks like Anna". Every suggestion needs an administrator's confirmation; an administrator can separately [enable automatic names](../flows/people.md#turn-on-names-for-one-person) for a person who passes a 100-sample blind check. A person who passes the [exam on library names](../flows/people.md#names-the-album-has-learned-from-the-photo-library) gets automatic names on new waiting photos only.

On a standard installation (`album/setup_readers.py` or `scripts/album-service.py install` on macOS, Linux and Windows with 64-bit CPython 3.12, 3.13 or 3.14), the worker is **provisioned and enabled automatically** in `~/.ourdays-readers`, refreshing face generations in the background while the album stays online (`hosting/people_live.py`). Installations configured with `--manual-readers` skip the download and keep recognition off unless an administrator runs the standalone offline indexer or supplies `OURDAYS_FACE_PYTHON` and `OURDAYS_FACE_MODELS`. A fresh empty album hides the People review queue until photos are indexed.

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
| Stores in sidecar index files | Live background mode (`hosting/people_live.py`, `hosting/people_generation.py`): caches per-photo detections and 128-float vectors in `<album database>.readings-v2.sqlite3`, caches rankings (no vectors) in `<album database>.readings-v2.links.sqlite3`, and publishes immutable generation files `<album database>.people-v2-<32-hex>.sqlite3` tracked in `people_generation` (`active`, `previous`). Standalone manual mode (`recognition.build_index`): writes `<album database>.people.sqlite3`. Each index records per-photo stamps (`<size>-<mtime_ns>`), normalized face boxes (`x`, `y`, `w`, `h`), a `strong` flag, 128-float vectors, group numbers, similarity links (`edge`, score at least 0.43), library hints (`hint`), and a random `generation` token. |
| Stores in the album database | Only decisions, positions, audit state and generation pointers (`person_choice`, `person_exclusion`, `person_face`, `person_face_link`, `people_generation`, `person_check`, `person_check_run`, `person_birthday`, `person_audit`, `person_sample`, `person_system`, `person_rejected`, `person_other`, `person_request`, `person_forgotten`, `forget_applied`, `forget_history`). No vectors and no images. A separate private Forget ledger lives in `recognition-history/forget-<sha256>.sqlite3`. See [data model](../reference/data-model.md). |
| Never sent out | Vectors, crops and paths. The worker reads image bytes with the local OpenCV and writes numbers only. The service shows a face crop or a photo with a frame only to a signed-in administrator on the home network (`GET /api/admin/people/{face}/crop` and `.../picture`, header `Cache-Control: private, no-store`). |

Keep the index outside the web root and outside cloud sync. It is a biometric index. It is not part of the built-in database backup. Decisions are, because they live in the album database.

## Models it needs

Two pinned OpenCV model files. The adapter `recognition.opencv.Extractor` checks the SHA-256 of both before loading and refuses any other file.

| Model | File | Size | Licence |
|---|---|---|---|
| YuNet face detector, 2023mar | `face_detection_yunet_2023mar.onnx` | about 233 kB | MIT |
| SFace face recogniser, 2021dec | `face_recognition_sface_2021dec.onnx` | about 38.7 MB | Apache-2.0 |

The worker also needs Python 3.12, 3.13 or 3.14, NumPy and an OpenCV build with `FaceDetectorYN` and `FaceRecognizerSF` (for example `opencv-python-headless`). It runs in a separate Python environment from the album service, which needs none of these. Step-by-step setup is in [album/recognition/README.md](../../album/recognition/README.md).

## How it works

1. **Scan.** `recognition.indexer.scan` runs the detector on each photo, using a pool of worker processes (one to eight). The image is first scaled to at most 1280 pixels on its long side. The detector keeps faces with score at least 0.60 and width at least 20 pixels. A face is stored only if it passes `Face.usable()`: detector confidence at least 0.80, box width at least 42 pixels, eye distance at least 12 pixels, sharpness at least 16. A face is `strong` (usable as a reference) if it passes the stricter gate: 0.86, 54, 16, 24. Photos whose file stamp is unchanged are not read again. A photo that cannot be read makes the whole scan fail, so a partial index is never published.
2. **Link.** `recognition.indexer.link` runs after the scan.
   - A face is a reference when it is `strong`, is the only detection in its photo, and its photo has exactly one tagged member. Those faces get a library hint: the best member for every other face, kept only if the score is at least 0.30 and three references from three different events support it (`Gallery.rank`).
   - Faces are grouped into complete-link clusters of at most 12 faces, with at most one face per photo. Two faces in the same event need similarity at least 0.50, faces from different events at least 0.56 (`clusters`).
3. **Publish or replace.**
   - **Live online mode (default with `setup_readers.py`):** `hosting/people_live.Live` and `hosting/people_worker.Reader` run through the background `processing_job` queue while the album stays online. New or changed photos are read into `.readings-v2.sqlite3`, `recognition.plan` computes deterministic cards and recurring groups using `.readings-v2.links.sqlite3`, and `people_generation.prepare` writes a fresh `.people-v2-<token>.sqlite3` sidecar and atomically advances `people_generation` (`active` and rollback `previous`). If an album edit changes the face-input snapshot mid-run, the stale pass is discarded and retried automatically after 60 seconds.
   - **Standalone offline mode (`--manual-readers`):** `recognition.build_index.build` works on a temporary copy, checks the album did not change during the run (`Admin.fingerprint`), and atomically replaces `<db>.people.sqlite3`. Run standalone `build_index` only while the album is stopped.
4. **Suggest.** The running service (`PeopleReview` in `album/hosting/people_review.py`) reads the active generation or standalone index and the current decisions, and recomputes suggestions after every decision. See [People flow](../flows/people.md) for the exact rules.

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
| `python -m recognition.look --models DIR --examples FOLDER [--wanted NAME] [--keep-out NAME] [--need 2] [--month 2024-05 [--guess]] PICTURE…` | For a measurement. Prints `family`, `unsure`, `no` or `refused` for each picture. `FOLDER` holds one folder for each person with one JPEG for each occasion. Without a picture it reads one path from each line of the input. |

To reuse unchanged rankings, add `--links CACHE` to the planner command. Use a separate private file, for example `python -m recognition.plan --faces F --input IN.json --output OUT.json --links CACHE`.

### Video tracks

Run from `album/` in the recognition environment with the installed YuNet and SFace models. Use a generated playback copy named with its video ID and a new file in a private working directory.

```sh
python -m recognition.video_tracks --copy sample.mp4 --models models --output tracks.sqlite
```

The reader samples twice per second. It links nearby detections using face similarity and position, permits one missed sample and keeps one clear face per track. A person can appear in several tracks. Teach asks once for non-overlapping appearances within the same clip when each comparison scores at least 0.78 and only one group matches. Answers cover all tracks in that group. The matching thresholds are provisional. The reader prints only the number of tracks and refuses to overwrite a file.

The private `video_tracks` table holds the copy stem, track number, first and last sample times and the best frame’s playback offset (`play_ms`, in milliseconds), JPEG crop and SFace vector. Keep this database with the private working files and discard it after testing. No tracks enter the photo index. When photo work is idle, the album starts one video reader at a time in the shared model slot. A new photo interrupts the current video and gets the model slot first. An idle worker checks for timeline changes before rebuilding the list of visible videos, with a fallback refresh every three minutes. The time limit is eight minutes or twice the clip duration plus two minutes, whichever is longer. A failed read waits five minutes before retrying. Three failures stop retries across restarts. Photo interruptions do not count. The reader commits each copy separately and retries interrupted work after restart. It reads cleared imports waiting for names and visible published videos without names. It rechecks eligibility after the worker finishes. The temporary database is removed after reading. The album keeps a crop, offset and vector per track in its private database until the video is discarded or deleted. Hidden videos and deleted events stay out of the review and matching queries. The administrator receives crops and offsets through `/api/admin/people/videos`. Vectors stay on the server.

**Suggestions.** `recognition.video_match` compares the faces of videos with all confirmed faces from photos and videos, by the numbers of the rule for photos: three examples from different events or videos, and no other person close by. A match is shown in Teach as a question. It is no name, teaches nothing and does not count for an import that asks for two people. Nobody is suggested for a video from before their birth, or when the times of one face disagree, or after a "No" in an accuracy test.

The same run finds the candidates for the accuracy tests for videos. `hosting/video_matching.py` starts it in the shared model slot after a name, a video or the faces of the photos changed: at most every 20 seconds, less often on a slow computer (at most a tenth of its time), and every five minutes while videos wait to be read. The worker gets a private temporary file with vectors, member IDs, event IDs, months and birth months, and never opens the album. When somebody gives or takes back a name during a run, the result is corrected before it is kept. When a person is forgotten during a run, it is thrown away.

**Sure faces.** The same run says which faces in videos the album is sure about. The rule is the one for new photos, with the same fixed limits: three clear examples from photos of different events, no other person close by, a face that is clear and large enough, and examples from about that time for a child. A face that somebody named in a video is no example here. It only speaks against another name. The run also says who of the people that an import keeps out cannot be ruled out for a face: the album knows this person from fewer than 10 events, the face is not clear enough, or it is at least a little like this person (0.40). Faces that the reader does not find at all, because they are very small or turned away, cannot be judged.

`hosting/video_own.py` then has one word for each waiting video: `go`, or the reason why it waits. A step of the same worker adds up to 12 videos with `go` at a time, and `video_places.py` puts them into events. If an administrator hides the import or turns off permission for a matched person before placement, the same transaction returns the pending video to review and removes its automatic names. This keeps it waiting even if an older version opens the album next. The names lie over the video while it is read (`video_system`), so they go when an administrator turns automatic names off for this person. The album learns nothing from them. The videos are in the list of photos that the album added by itself, with the way back. A face that somebody puts aside, or names differently, pauses automatic names for the person whom the album had named.

Videos that were read before the album kept how clear a face is are read once more in the background, one at a time, never while an import is being checked. After a restart this goes on where it stopped.

To count this for a **copy** of an album, run from `album/`, after this version has run on the copy until the faces were compared:

```sh
python3 -m hosting.video_own /path/to/copy/album.sqlite3 --ids videos.tsv
```

It changes nothing and prints only counts. `videos.tsv` is a new private file with the id, the reason and the sure names of each waiting video.

**Accuracy test for videos** (`video_check` in the code). Teach with at least two distinct videos per person. The second strongest similarity from distinct teaching videos must reach 0.60 and exceed the best competing name by at least 0.10. These are provisional matching thresholds. A teaching video cannot also be a candidate. For an import requiring two people, the second distinct confirmed name queues placement. A suggestion or repeated track does not count. Only the strongest matching track per video is eligible.

Results freezes the candidates and draws a random sample without replacement. The test uses the photo audit’s sample size and one-sided upper error bound but separate tables and permission. At least 100 answers, all correct, and a bound of at most 1% are required. A negative or unsure answer prevents a pass. Tested videos are excluded from a repeat draw. Checking an answer never teaches the reader. A pass permits opt-in for that person only. These names are laid over the event when it is read, as for photos, and are never written into it: they disappear as soon as an administrator turns them off. The age rule for photos applies too, and a year that is confirmed in a video counts. 

How an accuracy test goes on (`video_checks.py`):

- **It keeps the examples that it learned from.** A name that somebody adds later does not end it. Taking one of the examples back, or deleting its video, does.
- **A new video** is covered after the next matching when it matches by the same examples, and when the answers still prove the limit of 1% for the larger number of videos. 100 right answers are enough for about 130 videos, 200 for about 385, and 300 for any number. This takes new videos to be like the ones that the test drew from. Further ones wait for a new test of their own. It runs beside the old one, whose names stay.
- **A name of somebody else** counts at once. A face that is now less than 0.10 away from it leaves the test and comes back into the list, unless an administrator said "Yes" to that face. A running test goes on with the faces that are left, or ends when they are too few.
- **A correction pauses all video names of that person** until another check passes, as for photos: another name for a face that the check covers, or "Not a family member".
- **The same name by hand** counts as the answer "Yes" in a running check.

A face that an administrator put aside as no family member is never a candidate.

Forgetting a person clears their tracks and unlabelled tracks that could belong to them, retains other confirmed examples and blocks a late worker result. Forgetting one person preserves read receipts so the same copy cannot immediately teach that face again. Forgetting everyone clears those receipts and lets the worker read eligible videos again.

### Photos without names

An import app with a key can ask whether a photo without names shows the family, before it sends the photo (`POST /api/import/look`, [contract](../plans/preview-6-people-contract.md), section 10). The Mac app does it for photos without names.

`hosting/people_look.py` starts `recognition.look` and gives it the examples and up to eight JPEG copies through a pipe. The worker answers one word for each and ends. The copies stay in memory: no file, no face print and no log line about them.

| Answer | When |
|---|---|
| `family` | A sure name for enough people that this import is for: the fixed limits (0.68, and 0.10 before everybody else), a clear face, three occasions that agree, and for a child examples from about the same age. |
| `unsure` | A face like somebody this import is for, a child of another age, one person where two are needed, or somebody of this import beside a face that is perhaps somebody to keep out. "Like" starts at 0.50. When the album's own named faces show that other people often look like this person, it starts higher, at most at 0.60 (`look.limits`). A face that is clearly more like somebody else in the album does not count. |
| `no` | No face, only faces that are not alike enough, or somebody to keep out. For that the similarity is enough, whatever the age or the quality. |
| `refused` | No JPEG, a broken one, more than 1600 pixels on the long side or more than 2 MB. The size is read from the header before the picture is opened. |

- **A face that is too small or blurred** for a sure name counts only when it is close to somebody. On a public set of faces, shrunken and blurred faces of the "family" were still close in 96 to 100 of 100 pictures, and none of 480 strangers was. Until 26 December such a face alone was enough for `unsure`, so slides and passers-by came up as "Perhaps your family". Not measured: children, and faces turned away.
- **Who can be found:** somebody with names from at least 10 occasions. The number is a starting value. The exam on library names does not count here, because `family` gives no name: the photo is only sent, and every check follows.
- **Dates:** when the date is a guess or missing, all ages of a child count, because a person confirms the date later. They also count for somebody without a birthday. The automatic names are stricter there.
- **When:** `hosting/import_look.py` uses the shared model slot. New photos go first, also when a question is running already. It remembers which photos hold the examples until something changes, because looking for them in 20,000 photos took a tenth of the time of a question. It keeps no face prints.
- **Memory:** the detector keeps memory for every picture. So a worker ends after eight, and each picture gets one of six outer sizes. With the real models and drawn pictures without faces a worker took 390 MB on a Mac.

`Fixtures/FamilyLook.json` holds the cases.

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
| `video_match` | `suggest`: who a face in a video could be, from confirmed faces of photos and videos together, by the numbers of the rule for photos. `candidates`: the videos for the check of one person, by the rule of `hosting/video_checks.py`, where photos do not count. `own`: the faces the album is sure about, and who of the people to keep out cannot be ruled out. |
| `look` | `judge`: one word for a photo without names. `picture`: opens a copy from memory, after a look at its size. |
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
- **Exam on library names.** `shared_exam.examine` asks the album about the clear faces that a photo library named, in five rounds. Examples come only from other occasions, at most 64 per person. The fixed starter limits apply, never the tuned ones. Many photos of one occasion count once for a person. A photo of several people counts when each face has exactly one name and enough of the family is missing on it, so that a wrong name would show.
  - **Shared evidence.** The sure names of the whole family together show that at most 2% are wrong: one-sided 95%, so 149 occasions without an error, 236 with one. Each person needs 10 occasions of their own, and two other people with 10.
  - **Confused people.** Two people are both left out when more than 2% of their sure names are wrong between them, or when the album gives one of them the faces of the other as soon as it does not know that other person. One photo that looks like a wrong label in the library is not enough. Such a photo becomes a question for the family (`doubts`, `hosting/doubtful_names.py`).
  - **Permission.** `library_names.record` takes each new exam into account. Only the latest one counts, so a repeated exam is no second chance that stays. In a simulation with sure names of which exactly 2% are wrong, about a quarter of the families passed at some time while the library grew, and 4% at any one time. A person who has the permission keeps it when only the shared exam fails and their own evidence is enough by the numbers of the first exam (`proven`: 2% for wrong names, and 0.5% for other people, from at least 3 people with 20 occasions each).
  - **Strangers.** The other people are family members, so the exam says nothing about real strangers. The fixed limits (`library_exam.sure`) were therefore measured once on the public set LFW (13,233 pictures, about 5,700 people, families of 4 and 8 drawn from it): no stranger got a family name. The nearest one reached .604, the limit is .68, and more examples per person bring strangers nearer. Children, and guests who are related to the family, were not measured on real faces.
- **The right time.** The three best examples that decide on a sure name are picked only from the time that `library_exam.near` accepts (`shared_exam.timely`). The other people are compared with all their years, so a face that looks like a brother years ago stays a question. With fewer than three occasions from the right time the album asks. The same rule names faces in videos (`video_match.own`). The search before an import (`look.py`) has its own. Because the time is part of the rule, the album does not ask about the age again when it adds or shows such a photo. Only a certain day and the birth still count.
  - Measured with invented libraries of 5,000 photos, a brother and a sister 5 years or 20 months apart, with known birthdays and faces that are alike to 85%, 92% and 97% at the same age: no wrong name with this rule or the one before, and more right ones. The pair 20 months apart was stopped as confused in all three.
  - **Its limit:** a child whom the library does not name at all. In the pair 20 months apart, alike to 85%, the brother would then get 60% of the sister's faces. With the rule before it was 13%. The exam cannot see that, because nobody is there to be confused with.
- **Children whom the album hardly knows.** `shared_exam.unsettled` therefore keeps a sure name of a child back, in photos and in videos, while somebody else in Family may be that child and has fewer than 10 occasions with a clear photo that has their name. This is somebody born at most 3 calendar years apart, when one of the two is under 16 on the photo, or somebody without a birthday and without the grown-up answer, when the named person is under 16. The face stays a question. The exam does not use this rule: it only makes the album ask more. The summary lists these people under `exam.unknown`.
- **One person twice on one photo.** A child who is not in Family, or has no birthday, is not covered by the rule above. `shared_exam.twice` looks for photos on which two faces both surely are the same person: somebody else looks like them. From 2 occasions on (`TWICE`) this person gets no sure name, in photos and in videos, and the summary counts the occasions under `exam.twice`. The faces stay questions, and names already given stay. Copies, a series and photos of one event are one occasion, so a mirror, a collage or a picture on the wall at one event changes nothing. An answer that one of the two is somebody else, or is set aside, ends that occasion. The names of a passed blind check do not depend on this rule.
  - Measured with invented albums of 5,000 photos, a brother and a sister 20 months apart and alike to 85%, no birthdays: when the library never names her, the rule stops him; when it names her, it stops nobody. It finds nothing when the two are hardly ever on one photo.
- **After an update.** `people_input.EXAM` is part of the version of the index. A new value lets the album compare all faces once more, without a new import. It is no part of `rule`, so blind checks that somebody has begun go on.
- **Before automatic placement.** On startup the worker checks the saved index against the current photo input and readings. It remembers a successful check only for that revision and active index. Queued and running face jobs hold back automatic additions, including videos. A failed comparison holds back its own input until a successful comparison. A new photo or answer can start a fresh comparison. Restarting the album gives the last failed background comparison one more attempt if its input is unchanged. Training also offers a manual retry. Names already given stay. The final write checks again.
- **Video comparisons.** Change `video_matching.RULE` when the automatic naming rules in `recognition/video_match.py` change. A video needs a comparison for the current rule, video revision and photo index both when it gets a name and when it enters an event. After three failed comparisons of the same input, Sort imports explains the delay. The worker retries automatically.
- **Measuring a whole album.** `scripts/measure-names.py FOLDER` does the same with everything that the album uses: its snapshot, the planner with the tuned limits, the exam and `library_names.choose`. It works on a copy without the pictures. A fifth of the named photos lose their names and answers and count as newly arrived, together with everything of the same day, event, series or copy. After five rounds each photo was asked once. How to read it:
  - Right and wrong are certain only for one face with one name. In a group, a name that the library does not have can still be right, because a library does not name everybody.
  - The library itself can be wrong. One wrong name in it looks like a mistake of the album, here and in the exam.
  - The permission of the exam comes from all names. What the album knows about a hidden face comes from the rest alone.
  - Real strangers are not measured, because nobody has named them.
  - "Twice on one photo" counts the occasions of `shared_exam.twice` for each person, from all photos, also those without a name. The last columns say how many photos the rule holds back, and on how many of them the library does not have this name.
  - A sure name is not always a name by itself. The table of reasons counts the photos that stay, by the first rule that holds them. The planner's rules come first: a clear face, the fixed limit, and three examples from the right time. Then those of `library_names.choose`.
  - One reason in its table is about the 64 examples of a person that the album compares with. They are spread over all years, so a long library can leave fewer than three for one of them although it has more.
  - The script also shows the first exam, for one person at a time, and three variants of the shared one. The album uses C. In A and B one wrong name stops a pair. A does not count photos of several people. D needs 20 occasions of each person.
- **Audit.** `evaluation.audit_keys` draws a uniform sample of automatic names. A person checks each one. `evaluation.audit` gives a one-sided 95% upper limit on errors for that finite pool.
- **Blinded checks in the album.** "Face checks" mixes up to 30 high-scoring but weakly supported suggestions with up to 10 randomly drawn well-supported ones (`checks.draw`). The page does not tell which is which. The summary counts only the random ones, per person. It never switches automatic naming on.
- **Comparison.** `parity.compare` compares the new planner with an older one on withheld answers and reports a binomial upper bound (`upper95`).

## How it connects to other parts

- [Admin page](admin-page.md): shows the queue and sends decisions.
- [Album service](album-service.md): `PeopleReview` reads the index; `Store.confirmed_names` overlays confirmed names; `Admin.members` and `Admin.add_relative` manage the family list.
- [Import flow](../flows/import.md): with the live background reader enabled, new imports are queued automatically in `processing_job` (`faces` stage); on manual offline installations, imported photos wait until `recognition.build_index` runs again. The page shows how many visible imports are not yet in the active index (`waitingIndex`).
- [Series flow](../flows/series.md): the compact pass can read face boxes (never vectors) from the index to compare framing.
- [Privacy check](privacy-check.md): a separate optional worker for sensitive pictures. The two do not share files.

## Limits

- Cross-platform on macOS, Linux and Windows (64-bit CPython 3.12, 3.13 or 3.14 with `numpy` and `opencv-python-headless`).
- Live background indexing (`people_live.py`) runs online while the album serves requests; standalone manual `recognition.build_index` requires the album stopped so two writers never touch the same directory at once.
- In standalone `build_index`, a photo that cannot be read fails the run and keeps the previous index; in the incremental reader (`recognition.read`), an unreadable image records an empty face list for that file stamp without discarding prior readings.
- Comparisons grow quadratically with the number of usable faces. Active and rollback generation files stay on disk together until retired generations are swept.
- A new photo appears in review once its background face job (or manual `build_index` run) publishes a new generation.
- A detector can miss a tagged person. A single tag plus one detected face is a provisional label.
- Discovery cards sample at most 12 faces, one per photo. Only "Other faces" requires two events for a new group.
- The index is tied to one model version. A different model needs a new index file.
- Birth dates only remove impossible suggestions. They never remove tags or confirmed answers.
- Quick setup limits (10 groups, 3 normal rounds, 5 at most, 24 confirmed faces from 6 events per person) are workload limits, not accuracy claims.

## Where the code is

- `album/recognition/` (all modules above).
- `album/hosting/people_review.py`: `PeopleReview` (`refresh`, `queue`, `guide`, `check_state`, `state`, `change`, `picture`). `album/hosting/face_positions.py`: `save_position`, `migrate_faces`. `album/hosting/shared_edits.py`: `Admin.add_relative`, `Admin.optional_tools`. `album/hosting/store.py`: `Store.confirmed_names`, `face_tables`.
- Routes in `Handler.admin_request`: `/api/admin/people`, `/api/admin/people/decide`, `/api/admin/people/relative`, `/api/admin/people/{id}/crop`, `/api/admin/people/{id}/picture`.

## Tests that cover it

- `album/recognition/test_*.py`: `test_matcher`, `test_indexer`, `test_opencv`, `test_models`, `test_sources`, `test_named`, `test_plan`, `test_checks`, `test_nearcopy`, `test_evaluation`, `test_parity`, `test_trial`, `test_read`, `test_standin`, `test_interface2`, `test_old_index`. They use made-up vectors and need no model files.
- `album/test_admin_people.py`, class `PeopleReviewTests` (and `album/test_admin_naming.py` for `FaceAuditTests`, `PersonalNamingTests`, `RecurringFacesTests`): confirm, undo, reject, rounds, checks, birth dates, saved face positions.
- `album/recognition/test_look.py` and `album/test_people_look.py`: photos without names. The shared cases, the limits for a picture, and that the worker writes no file.

Run: `python -B -m unittest discover -s recognition -t .` from `album/` (see the [recognition guide](../../album/recognition/README.md)).
