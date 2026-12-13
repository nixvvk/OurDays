# Offline recognition experiment

This package measures whether an album could suggest people on new pictures. It has no service integration, network client, photo reader, database or publishing path. Installing the album does not enable recognition.

## Run the tests

The album CI matrix does not run the optional recognition suite. Run it separately before review. The calibration grid runs from 0.38 through 0.80 inclusive in steps of 0.02. Summary counts include independent block counts for each partition, training references and each validation and holdout outcome. Multiple outcomes can occur within the same block, so do not sum their block counts.

From `album/`, use Python 3.10+ and an isolated environment with NumPy for all tests. Without NumPy, the split, near-copy and audit tests still run. The tests use artificial vectors and images. They need no weights, photos or OpenCV installation.

```sh
python -B -m unittest discover -s recognition -t .
python -B -m recognition.test_nearcopy
```

[The end-to-end test](test_trial.py) builds a fictional example in memory. An adapter for a private experiment can pass a fixed list of `Picture` objects to `recognition.trial.run(pictures, seed=37, error_percent=1)`. The returned summary contains counts and thresholds. No adapter to a real library is included.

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

## Incremental reader for interface 1

Run `python -B -m recognition.read --faces PATH --list LIST --models DIR --workers 2` in the isolated worker environment. The caller supplies one JSON object per line with a unique string `photo`, absolute image `path` and opaque `stamp` that must change on edits. Use `--only-these` only with a complete current snapshot. It removes omitted records. The private SQLite table `readings(photo,stamp,model,faces)` contains one row per successful image. Each face has normalized top-left-origin center x/y, diameter relative to the longer side, quality flags and a hex-encoded little-endian float32 vector. Keep this file outside the web root and backups of ordinary content. It is an independent draft format. Do not point it at the existing grouped-review index.

Only aggregate progress is printed. Exit 2 indicates a model check failure and 3 an incomplete run. Reuse the same input to retry. The reader never fetches weights or imports the album.

## Reference priority

`recognition.sources` uses the latest unambiguous human answer before a matching position or a single-name single-face observation. Vetoes remove eligibility for inference, including the runner-up. The reader also provides width and height in axis-relative units. A gallery outlier can keep a human label without becoming an example. The optional inside-photo matcher needs explicit calibrated thresholds. It is not enabled for publication.

## Local suggestion planning

`python -B -m recognition.plan --faces FACES --input IN.json --output OUT.json` reads interface 1. References are bounded to 64 distinct occasions per person. Cards hold at most 24 photos. Unknown groups need at least two occasions. Output is written atomically, without vectors, with deterministic order for the same input. A missing reading stops the run. `inside` is an optional experimental rule with a score and margin. Keep it absent in normal use. Automatic publication remains disabled pending an audited policy. The draft always emits `names=[]`, `automatic=off` and `record=null`. Card reasons are localization keys and thin periods are starting years.

## Try the planner without a personal library

Generate the fictional figures with `python local_album.py --demo-positions figures.json` in the album environment. Run `python -m recognition.standin figures.json result.json` in the isolated NumPy environment. Use new paths outside the checkout. The sample uses the drawn figures' real positions with fictional feature vectors. It exercises review cards, an unknown group and all four unnamed-photo outcomes. It never uses the photo library or downloads models.
