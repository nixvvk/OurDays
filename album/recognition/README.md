# Private face recognition and grouped review

**Included in standard setup, offline afterwards.** Standard server setup (`album/setup_readers.py` in [home setup](../SETUP.md#1-get-the-code) or `scripts/album-service.py install` in [Start the album automatically](../../docs/Home-service.md)) downloads and hash-checks **OpenCV YuNet** (`233 kB`, MIT) and **OpenCV SFace** (`38.7 MB`, Apache-2.0) into the isolated `~/.ourdays-readers` worker environment, and activates the local background face reader automatically when the album starts. No model is ever downloaded by the running service; once setup completes, the album and face worker run completely offline. Built-in review starting thresholds are **aggregate numbers only** — no family photos, face prints, names or IDs are shipped in the repository, and identities come strictly from your household's own imports and confirmations. Starting the reader never turns on automatic naming.

The first run reads the visible archive in portions. Later imports and corrections refresh suggestions in the background. The active and previous review plans, readings and ranking cache live beside the album database outside the web root. Backups keep decisions and rebuild the disposable plans. After a restore allow time for a fresh pass. A failure keeps the last working index. Keep all private files on protected storage.

If you installed with `--manual-readers` or maintain an older custom server, you can still supply both **OURDAYS_FACE_PYTHON** (absolute path to the dedicated Python executable) and **OURDAYS_FACE_MODELS** (absolute path to the checked model folder) in the service environment, or build the standalone offline index below. Removing those variables and restarting returns a manual installation to the offline reader.

Start with [home setup](../SETUP.md) and the [setup guide for agents](../../docs/Agent-setup.md).

## Run the tests

GitHub runs recognition tests on Linux and Windows for album code changes and on all three systems, including macOS, after a merge. A skipped test fails this check. The calibration grid runs from 0.38 through 0.80 inclusive in steps of 0.02. Summary counts include independent block counts for each partition, training references and each validation and holdout outcome. Multiple outcomes can occur within the same block, so do not sum their block counts.

From `album/`, use Python 3.12+ and an isolated environment with the hosting requirements, NumPy and opencv-python-headless for all tests. Without NumPy, the split, near-copy and audit tests still run. The tests use artificial vectors and images. They need no model files or family photos.

```sh
python -B -m unittest discover -s recognition -t .
python -B -m recognition.test_nearcopy
```

[The end-to-end test](test_trial.py) builds a fictional example in memory. An adapter for a private experiment can pass a fixed list of `Picture` objects to `recognition.trial.run(pictures, seed=37, error_percent=1)`. The returned summary contains counts and thresholds. The live indexer uses a separate command.

## What counts as evidence

1. Freeze the snapshot, seed, model version, target and questions first. Include only permitted pictures. Keep names, identifiers, face positions, image hashes, model output and any saved split outside source control, on the owner's machine. Clear temporary data after the experiment.
2. Use a unique positive integer per picture, a positive event ID and a year. Pass a single member ID only for a picture with exactly one known individual and no other tags. Keep other pictures in the snapshot so shared events and copies still link. A single tag plus one detected face is a **provisional** label. A detector can miss the tagged person.
3. `nearcopy.py` compares eight-byte, whole-picture difference hashes. It joins pictures up to three bit flips apart, including chains. It excludes nearly flat hashes and flags hash components spanning eight or more events. Supply known series or duplicate links too. The hash can miss a crop or match unrelated pictures. Inspect unusually large blocks. Never use these links to delete or hide pictures.
4. `evaluation.split` keeps each connected set of pictures, events and links in one partition. Each block has a 60% chance of becoming reference material, 20% for choosing a rule and 20% for a final check. The proportions of photos can differ. Keep IDs stable. Never change the seed to improve the result.
5. The matcher compares unit vectors from one model. It discounts distant years by up to 0.04 and combines the best three separate occasions with weights of 50%, 30% and 20%. It excludes the query's block. A name needs enough separation from the runner-up, three independent references and a usable face. A rejected match never promotes the runner-up. For group shots, call `resolve_photo` so conflicting claims go to review.
6. On validation only, `benchmark.choose` requires at least 100 proposed names. It limits tag disagreements per proposed name and false accepts per query when the expected person is removed from the gallery. If no rule qualifies, the trial stops. Read the resulting `holdout` counts once. Use a fresh test set after any retuning.

## Interpreting the result

`proxy_only` reports agreement with photo labels for the single-face subset. In that summary, `correct` means agreement and `wrong` means disagreement. `review` means uncertain, `unknown` means below the review threshold. `impostors` is a separate stress test with the expected identity withheld. This cannot establish the error rate on strangers, group shots or future imports.

For an independent check, use `evaluation.report` on all cases, including missed detections, and distinguish verified outsiders (zero) from unknown truth (omit the entry). Inspect results by assigned person, actual person and era. Freeze the decisions and draw a uniform sample of proposed names with `audit_keys` and a fresh random seed. Have a person check every sampled face. `audit` gives a one-sided 95% upper error limit for **that finite pool** by inverting the hypergeometric distribution. A small spot check can miss rare errors. Nothing here authorizes assigning names, training from predictions or changing album visibility.

## Optional OpenCV adapter

For an explicitly authorized local run only, install a compatible OpenCV build exposing `FaceDetectorYN` and `FaceRecognizerSF`. Supply trusted local files for [YuNet 2023mar](https://github.com/opencv/opencv_zoo/tree/main/models/face_detection_yunet) and [SFace 2021dec](https://huggingface.co/opencv/face_recognition_sface/blob/main/face_recognition_sface_2021dec.onnx). Check the upstream model terms for your use. Weights are separate and have their own terms.

`recognition.opencv.Extractor(detector_path, recognizer_path)` checks both SHA-256 digests before loading. Use one instance per worker. Pass an upright BGR image with unsigned eight-bit channels to `extract`. It returns a whole-picture hash and a list of faces. Each face has its box in original pixels, quality measurements and a normalized vector. Do not mix preprocessing or model versions. Do not print or transmit these values.

## Model setup

On a standard installation, `.venv/bin/python setup_readers.py` (see [home setup](../SETUP.md#1-get-the-code)) fetches and SHA-256-verifies both pinned face models (`face_detection_yunet_2023mar.onnx`, 233 kB, MIT; `face_recognition_sface_2021dec.onnx`, 38.7 MB, Apache-2.0) alongside the screening models into `~/.ourdays-readers`.

For a `--manual-readers` or custom isolated Python environment, use `python -m recognition.models --models DIR` for an offline check. It lists the two pinned files. Review the [YuNet terms](https://huggingface.co/opencv/face_detection_yunet/blob/main/LICENSE) and [SFace terms](https://github.com/opencv/opencv_zoo/blob/main/models/face_recognition_sface/LICENSE) first. Only the explicit `--fetch` option retrieves missing files over HTTPS. A mismatched existing file is never overwritten. The album and recognition worker do not invoke this command.

## Enable grouped review on a home album

Standard setup activates the background face reader automatically so grouped review works as soon as you import photos. An administrator reviews faces in groups; the server never applies a predicted name without confirmation unless automatic naming is explicitly enabled per person after a blind check. Explicit confirmations add to existing photo tags when the album or TV reads them. Reopening a decision removes that extra name and its influence. The original tags stay intact.

### Manual or offline indexing (`--manual-readers`)

Use this manual flow only if you skipped standard reader setup (`--manual-readers`) or are managing a separate offline index. Get the household's permission to process visible faces and keep a biometric index. Check an existing backup and make sure the album directory is private, outside the web root and outside cloud sync. The local index contains face vectors, positions and similarity links. Keep it on the server. It is separate from the built-in database backup. The decisions are part of the ordinary album database and its backups.

First complete [home setup](../SETUP.md) and add a small set with known people. Stop the album before indexing. The command needs the installed service code for this version and **the same data directory**, including the generated web folder. Use a separate Python environment with the hosting requirements, NumPy and an OpenCV build that supports the [two model APIs](https://docs.opencv.org/4.x/d0/dd4/tutorial_dnn_face.html). The original service needs no additional packages.

On the server, save the two model downloads from [OpenCV YuNet](https://huggingface.co/opencv/face_detection_yunet/blob/main/face_detection_yunet_2023mar.onnx) and [OpenCV SFace](https://huggingface.co/opencv/face_recognition_sface/blob/main/face_recognition_sface_2021dec.onnx) in a private folder outside the checkout. The adapter checks both files against the hashes pinned in `opencv.py`. Use the actual model binaries. An HTML page or Git LFS pointer will fail.

From `album/`, on macOS or Linux, for the default home folder and a private model folder called `OurDaysModels`:

```sh
umask 077
python3 -m venv .venv-people
.venv-people/bin/python -m pip install -r hosting/requirements.txt numpy opencv-python-headless
album="$HOME/OurDaysAlbum"
models="$HOME/OurDaysModels"
.venv-people/bin/python -m recognition.models --models "$models" || exit 1
.venv-people/bin/python -m recognition.build_index \
  --db "$album/album.sqlite3" --webroot "$album/web" \
  --detector "$models/face_detection_yunet_2023mar.onnx" \
  --recognizer "$models/face_recognition_sface_2021dec.onnx" --workers 2
```

On Windows use PowerShell in `album` with the equivalent private paths.

```powershell
py -m venv .venv-people
$python = ".venv-people\Scripts\python.exe"
& $python -m pip install -r hosting\requirements.txt numpy opencv-python-headless
$album = Join-Path $HOME OurDaysAlbum
$models = Join-Path $HOME OurDaysModels
& $python -m recognition.models --models "$models"
if ($LASTEXITCODE -ne 0) { throw "Verify the model files before indexing" }
& $python -m recognition.build_index --db "$album\album.sqlite3" --webroot "$album\web" --detector "$models\face_detection_yunet_2023mar.onnx" --recognizer "$models\face_recognition_sface_2021dec.onnx" --workers 2
```

The worker indexes visible pictures only, in a temporary private folder. It checks the completed database before replacing the previous index. It can reuse unchanged pictures on later runs. **After adding photos**, run the command again with the same model files. Allow space for both copies and time for comparisons, which grow quadratically with the number of usable faces. Do not run two workers against the same album directory at once.

### Quick setup

Open **People** in the admin tools. Quick setup offers up to ten groups at a time across the family. It starts with the existing library tags and your previous decisions. Past confirmations count as examples without using up any of the new rounds. The next question is shared across devices and progress survives a restart. Choose **All groups** for the full queue and individual name filters. Decisions there still teach the album without spending a setup question.

1. For a relative with fewer than three confirmed events, look for a clear example, preferably from a new occasion. The album rotates between relatives and looks across five-year age bands.
2. Once there are several examples, focus on missing names and gaps in time. People with at least 24 confirmed faces from six or more events leave the guided rotation. These are workload limits, not accuracy guarantees. If no eligible named group is available, setup can offer up to two unnamed groups per round.
3. At each break, check how many names you added and how often you confirmed a relative in an event for the first time. Choose whether to continue. Setup ends early when no suitable group remains or a round after the first adds neither names nor new events. After round three, setup is complete. An extra round is available if the previous one added a name or covered at least three new person and event pairs. Five rounds is the limit.

A partial confirmation spends one question. The other faces remain in the full review tools. **Review later** spends one question without adding a label. Undo is available for your last supported decision before advancing to the next round. The private service stores round progress with your edits. Opening the page never confirms a name.

Suggestions are recalculated from existing similarity links after each decision. For each person, only the best match per event contributes, with the three strongest events weighted 50/30/20 and normalized when fewer are available. The guide omits weak or close library matches. These suggestions are for review only. The album never treats an unanswered suggestion as a training example. A new picture needs an index update before it can appear here.

### What changes when you answer

Restart the album. In **People to confirm**, open a full photo to check the highlighted face. Uncheck any exceptions. Choose or correct the person and press **Confirm selected**. The next group can now use these examples. The matching model stays fixed. The service uses current answers and local similarity links to update suggestions without another model download or training run.

- If the suggested name is wrong for every face, choose **None of these are …**. You can press it immediately or after unchecking every face. For one face the button reads **This isn’t …**. It rules out that name for the whole group, without assigning another name or changing any photo tags. Find the faces under **Later → All suggestions** to identify them. **Undo last decision** reverses the correction. A partial selection still applies only to the checked faces.
- **Review later** postpones the selection. **Not a family member** is a negative example. Neither action removes a photo.
- **Undo last decision** reverses your last supported batch. **Reviewed → Return to review** lets you change individual answers later.
- The queue prioritizes groups. A group has up to twelve mutually similar faces with at most one face per picture. Strong matches already covered by photo tags and isolated unidentified faces can be omitted. New people must first exist under **Family**. A sparse gallery can leave a group without a proposed name.
- Hiding a photo excludes it from review and example matching. Deleting it for good also removes its choices, face records and similarity links from the active databases. Hiding takes effect in the review immediately. The private index can retain old rows until the next successful rebuild, which excludes hidden photos. Keep separate backups private and follow the album's backup retention procedures.

To turn off review, stop the album and move the file ending in `.people.sqlite3` out of the data directory into a private offline location. Restart the album. The confirmations stay with the album. Reopen any decisions you want to remove before disabling review.

### Optional birth dates

In **Admin → Family**, enter a four-digit year or a full date in `YYYY-MM-DD` format. Clear the field and save to remove the restriction. Only the authenticated Family editor receives these dates. They live in a separate table in the private edits database, so protect its backups as you would the album.

The review uses the photo's own capture date. A year excludes only earlier years. A full date also excludes earlier days in the birth year when known. A photo taken on the birthday remains eligible. Unknown dates, dates marked as estimates and the event start date never exclude a person. Check camera dates on scans and old imports if a real match goes missing.

The filter suppresses impossible suggestions, including pending Face checks. It leaves existing tags, manual corrections and completed checks intact. Conflicting examples no longer teach the review. An excluded suggestion does not promote the next name by default. Saving the date refreshes the suggestion rules without a new face scan.

## Face checks in short rounds

This optional step uses an existing local index and saved decisions. The album never creates the sample by itself. With the owner's agreement, start the updated service to create its empty tables. Back up the private edits database and its matching index. In the separate NumPy worker environment, run from `album/` with the actual web root and edits database.

```sh
python -B -m recognition.prepare_checks --webroot WEB_ROOT --db EDITS_DB
python -B -m recognition.prepare_checks --webroot WEB_ROOT --db EDITS_DB --save
```

The first worker command prints counts. Only `--save` stores a draw. Add `--expected-pools UNCERTAIN CONFIDENT` using the two pool sizes from the preview to stop if those counts change. A second draw is refused. The worker reads existing vectors in memory, never opens pictures and writes no vectors to the edits database. A database change during planning stops the save. The service checks that the index generation and photo still match when you answer. A hidden or stale face is skipped without a replacement. A permanent deletion removes its check.

In **Admin → Recognition → People** (or `?people=checks`), review up to four rounds of ten. Both kinds of questions look alike. Up to 30 are high-scoring suggestions with insufficient support from family answers. Up to ten are randomly selected from those that also passed the second check. The draw samples without replacement within each person, taking one per person in random order before taking seconds. The second check needs clear examples from three independent event groups, a clear lead over rivals and no close rejected example. Event grouping uses known stacks and available fingerprints. Missing links can leave repeats.

Choose **Yes, confirm**, **No**, **Not sure** or **Choose a different person**. Only an explicit confirmation adds a name. No rules out that suggestion. Not sure sends the face to Later. Undo is available for the latest answer before advancing. You can close the page and return to the same draw. The random examples stay out of suggestion training while questions remain unanswered.

The summary counts only the random checks, separately for each proposed person. A different name is an error. An uncertain answer provides no positive evidence. Small samples and repeated pictures cannot certify a 1% error rate. The report never enables automatic naming. Any future automation needs independent evidence for each person and a separate decision by the owner.
## Incremental reader for interface 1

Run `python -B -m recognition.read --faces PATH --list LIST --models DIR --workers 2` in the isolated worker environment. The caller supplies one JSON object per line with a unique string `photo`, absolute image `path` and opaque `stamp` that must change on edits. The command retains omitted records. Partial reads by the service always use a fresh temporary database. An unreadable image records an empty list and null dimensions for that revision only. The private SQLite table `readings(photo,stamp,model,faces,width,height)` contains one row per successful image. The final two fields are the upright pixel dimensions after JPEG orientation. A failed or interrupted update keeps the prior snapshot. Never plan against a failed refresh. A complete run with the new reader re-reads older rows. Each face has normalized top-left-origin center x/y, diameter relative to the longer side, quality flags and a hex-encoded little-endian float32 vector. Keep this file outside the web root and backups of ordinary content. It is an independent draft format. Do not point it at the existing grouped-review index.

Only aggregate progress is printed. Exit 2 indicates a model check failure and 3 an incomplete run. Reuse the same input to retry. The reader never fetches weights or imports the album.

## Reference priority

`recognition.sources` uses the latest unambiguous human answer before a matching position or a single-name single-face observation. Vetoes remove eligibility for inference, including the runner-up. The reader also provides width and height in axis-relative units. A gallery outlier can keep a human label without becoming an example. The optional inside-photo matcher needs explicit calibrated thresholds. It is not enabled for publication.

## Local suggestion planning

`python -B -m recognition.plan --faces FACES --input IN.json --output OUT.json` supports interface 1 and interface 2. Interface 2 needs readings with upright pixel dimensions. Supply one current state per durable saved ID, including any vetoes. Every ID receives a same-plan reference or an unplaced reason. Never carry detection indexes across plans. A replacement or crop of the same shape can defeat geometry checks. The caller must verify file lineage before reusing answers. References are bounded to 64 distinct occasions per person. Cards hold at most 12 photos. Unknown groups need at least two occasions. Output is written atomically, without vectors, with deterministic order for the same input. A missing reading stops the run. `inside` is an optional experimental rule with a score and margin. Keep it absent in normal use. Automatic publication remains disabled pending an audited policy. The draft always emits `names=[]`, `automatic=off` and `record=null`. Card reasons are localization keys and thin periods are starting years.

## Try the planner without a personal library

Generate the fictional figures with `python local_album.py --demo-positions figures.json` in the album environment. Run `python -m recognition.standin figures.json result.json` in the isolated NumPy environment. Use new paths outside the checkout. The sample uses the drawn figures' real positions with fictional feature vectors. It exercises review cards, an unknown group and all four unnamed-photo outcomes. It never uses the photo library or downloads models.
