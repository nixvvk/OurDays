# Offline privacy comparison

This experimental reader estimates how many privacy decisions an administrator would have to make. It cannot change an album. It has **no database connector or publishing endpoint**. It shares the runtime opt-out helper with the upload worker and never starts that worker. Keep the [existing upload gate](../IMPORT.md#optional-local-privacy-check) in place. Never use a comparison result to release an upload or override a decision.

## Rehearse without photos or models

From `album/`, in an isolated environment with NumPy and headless OpenCV, run

```sh
python -B -m unittest screening.test_screening
```

These tests use artificial arrays, simulated model outputs and blank JPEGs. They test the wiring, handling of invalid input, grouping and learning. They cannot establish accuracy.

## Optional model check

Get permission before downloading anything. Review the [upstream terms](../../THIRD-PARTY-NOTICES.md#separate-offline-privacy-experiment). Use an isolated environment outside the album. Allow about 443 MB for the five model files plus the runtime. In a trusted checkout, from `album/` on a Mac or Linux test host, run the following only after approval. Use an unsynced private folder.

```sh
set -eu
umask 077
trial="$HOME/.local/share/ourdays-screening-trial"
mkdir -p "$trial"
python3.12 -m venv "$trial/venv"
py="$trial/venv/bin/python"
"$py" -m pip install --only-binary=:all: numpy opencv-python-headless onnxruntime tokenizers
"$py" -m pip check
"$py" -B -m screening.models "$trial/models" --fetch
"$py" -B -m screening.models "$trial/models"
"$py" -B -m screening "$trial/models" --self-test
```

Only `--fetch` contacts the model host. With the dependencies already installed, omit the installation and download steps for an offline test. [Pinned revisions](models.py), sizes and SHA-256 digests are checked before model startup. A missing or mismatched file stops the run. The smoke test uses synthetic patterns in three aspect ratios. It checks for distinct prompt vectors, image embeddings and changes across all six signals without opening a photo.

Run in a fresh process. The reader sets `ORT_DISABLE_TELEMETRY=1` before importing ONNX Runtime and calls its opt-out API. Importing the runtime earlier can initialize diagnostics before the API can run. See [Microsoft's telemetry controls](https://github.com/microsoft/onnxruntime/blob/main/docs/Privacy.md#disabling-telemetry). Keep network access blocked during comparison.

## What the comparison does

- A [SigLIP 2](https://huggingface.co/google/siglip2-base-patch16-224) image embedding is compared with three independent sets of prompts. Exposure, intimate adult poses and breastfeeding have different lookalikes. Nursing is treated as a separate privacy preference. The experiment includes it by default. A binary Hide never identifies a particular reason.
- The [SwiftFormer classifier](https://huggingface.co/OwenElliott/image-safety-classifier-s) reads the whole image and two overlapping square views on elongated frames. An [independent Marqo model](https://huggingface.co/kasimtmc/nsfw-image-detection-384-onnx) reads the whole frame. Each export uses its own normalization and class order. Scores are heuristic. Swimwear can trigger high scores.
- `trial.first_use(reading)` uses fixed review criteria. `trial.learn(examples)` fits regularized logistic regression on the signals and image features and returns a temporary predictor for independent cases. Five separate groups containing each answer are the minimum for calibration. Large bursts have reduced influence. Strong warnings cannot be cancelled by training. Insufficient support falls back to review. No coefficients or picture features are saved. Discard the process after the comparison.
- `trial.compare(examples)` tests five groups of held-out events in turn. Series links and close whole-image hashes connect events transitively before splitting. A hash can miss a crop or match unrelated pictures. Supply known links for flat images, resizes and bursts. Within each training partition, four more folds estimate a threshold aiming to catch 98% of Hide decisions and every separately marked exposure. These are calibration goals, never accuracy guarantees.

## Private measurement

Ask for **separate, specific permission** for each source and measurement. Run locally on the machine that already holds the data. Use a fixed set of verified human decisions. Avoid network access, core dumps, image logs and saved copies. Never send photos, private reasons, scores, model parameters or identifiers to a remote assistant, git or an issue. Do not feed predictions back as labels.

A trusted local adapter can call `Reader(models).read(upright_bgr)` on approved album-size pictures and create `Example(event, decision, reading, series)` objects for `compare`. Use stable positive integer event and series numbers, unique across the sample. Use `None` if no series is known. Use `keep` or `hide` for binary decisions. Only an explicit reason provided by the owner can replace `hide` with `exposure`, `intimate` or `nursing`. A document rejection, missing decision or generic set-aside is not a privacy label.

For process isolation, pipe the same approved sample to `python -B -m screening MODELS --compare` using [the binary format](__main__.py). Use `HEADER.pack(MAGIC, count)`, followed by `ROW.pack(event, series_or_zero, decision_index, len(jpeg))` and the JPEG bytes for each entry, then EOF. Decision indices in order are Keep (0), Hide (1), exposure (2), adult intimacy (3) and nursing (4). The reader accepts up to 10,000 complete, upright album JPEGs and rejects truncated or extra input. Use a trusted adapter, stop on a decode error and check both pipeline exit statuses before accepting any result. No manifest or image file is written.

## Reading the counts

Compare `hide_caught` and `hide_missed` against all Hide decisions. Compare `keep_held` against all Keep decisions for avoidable reviews. Check `fallback_reviews` and `groups_with_misses` before drawing conclusions. A missing category means there are no explicit labels for that reason. Group counts matter because a burst can contain many related images.

A sample made entirely of old holds only measures agreement within that queue. It cannot reveal misses elsewhere. Use separately authorized, fresh groups with both previously flagged and unflagged decisions before considering any product change. After tuning on a sample, treat that sample as development data. No result authorizes a rollout.
