---
title: Privacy check (picture screening)
summary: What the optional screening worker and the privacy gate look for, how a picture is held, what happens when the worker is missing or fails, and what the check cannot do.
type: part
audience: [family, developer, agent]
sources: [album/privacy_worker.py, album/setup_readers.py, album/readers.py, album/hosting/screening.py, album/hosting/uploads.py, album/hosting/shared_edits.py, album/hosting/README.md, album/IMPORT.md, album/skills/album-photo-screening/SKILL.md, album/test_uploads.py, album/test_import.py, album/test_admin.py, album/test_admin_review.py, album/test_admin_inbox.py, album/test_readers.py, album/hosting/privacy_rounds.py, album/hosting/privacy_limits.py, album/hosting/private_answers.py, album/test_private_limits.py, album/test_private_answers.py, album/hosting/privacy_scan.py, album/hosting/document_rounds.py, album/hosting/document_scan.py]
verified: bdb664e
---

# Privacy check (picture screening)

The privacy check is a local program that looks at each new upload before it can enter the album. Standard setup (`album/setup_readers.py` or `scripts/album-service.py install` on macOS, Linux and Windows with 64-bit CPython 3.12, 3.13 or 3.14) provisions it automatically unless `--manual-readers` is chosen. If it thinks a picture may be private, a document or a screenshot, the picture is held back and only a signed-in administrator can release it. Once the check is switched on, it can never fail open: if the worker is missing or breaks, uploads are held, not published.

## What it does

- Uses a separate local process to check new pictures. The service keeps privacy and document decisions independent.
- Holds every upload that is not `clear` in a private list ("Sort imports" on the admin page). A held picture is not shown to anyone but an administrator.
- Keeps a second, separate list "Privacy check" for pictures that are already in the album. An outside tool can propose IDs to it. An administrator decides.

## Check the entire album

Open **Admin → Recognition → Privacy check**. Set **Exposure threshold** between 0.01 and 1.00 and confirm **Check entire album**. This changes only this pass. A lower value can catch weaker signals and also hide ordinary photos. The starting value is 0.25. The private-scene limit always applies, too: 0.40 at the start, or what [your answers](#what-it-learns-from-your-answers) have made of it. Scores are detector signals, not measured probabilities. No threshold catches everything. Hide a known miss immediately using the event editor.

The server checks each distinct visible picture at the start, including earlier **Keep** decisions, stack frames and resumed imports. It reads the full album image afresh and also checks a saved display rotation if needed. Direct exposure signals, exposed anus and buttocks included, and the private-scene score count. A [weak sign needs a second one](#the-worker) here too, and no body zone counts below the threshold you set. No names are used. Previously hidden pictures stay hidden. A match is hidden immediately and listed here. Choose **Keep it hidden** or **Keep for this check**. The latter clears only the exposure hold.

You can leave the page and return. A server restart interrupts the pass and retains its holds. Start again for any remaining photos. Errors and skipped photos are counted separately and may still be visible. After five consecutive failures the pass stops. Check the local reader before retrying.

## What it does not do

- Installing the reader does not initiate a full album scan or release held imports. A proposal supplied by an outside tool does not automatically hide a picture.
- It does not download anything while running. The worker needs no network.
- It is not a guarantee. It can flag ordinary swimwear and miss private moments. Scores are heuristics.
- It is not the document and screenshot detector that works without the worker. The service also reads text from every upload (OCR with `tesseract`, when installed) and looks for screenshot markers. Those checks hold a picture as `document` and exist whether or not the privacy gate is on.

## How it works

### The worker

`privacy_worker.py` runs as a long-lived child process of the album service. The service talks to it over a pipe.

The current service starts a compatible worker in `--scores-v1` mode. It sends a four-byte network-order JPEG length (1 byte through 40 MiB), a 16-byte request identifier and the JPEG. Both readers run on each valid image.

One JSON line of at most 2,048 bytes must contain version 1, the matching request, both pinned model revisions and exactly nine finite scores from zero to one. The service rejects incomplete, late or mismatched replies. No scores go to a browser, log, album database or support report.

- A photo is held for review when any of these is true:
  - a direct detection of exposed genitals, exposed female breasts, or (when the separate scene tables are present) exposed anus or buttocks scores **0.25 or higher**;
  - when the optional `bare.f32` and `bare_small.f32` tables are present, `bare_small` scores **0.70 or higher** (a direct hold that Safe answers cannot weaken);
  - the private-scene score (`context`) scores **0.40 or higher** — and when `outdoor.f32` and `private_scene.f32` are present, only when `outdoor < 0.20` or `private_scene >= 0.50`, plus `bare >= 0.15` when `bare.f32` and `bare_small.f32` are present.

  **A weak sign needs a second one.** With `bare.f32` and `bare_small.f32`, a low score of a body zone holds a photo only when the separate `bare` score (bare skin) agrees:

  | Zone | Holds alone from | Between 0.25 and that score it also needs |
  |---|---|---|
  | Exposed genitals | 0.45 | `bare >= 0.30` |
  | Exposed buttocks | 0.55 | `bare >= 0.20` |
  | Exposed female breasts | 0.35 (or the learned limit, when that is higher) | `bare >= 0.30` |
  | Exposed anus | 0.25 | nothing |

  This lets more ordinary beach and pool photos pass. The price: some photos of a bare breast without other signs pass too.

  These are the starting values. [Your answers](#what-it-learns-from-your-answers) can move breasts (up to 0.70) and `context` (between 0.35 and 0.55) within fixed bounds; exposed genitals, anus, buttocks and `bare_small` never rise, and neither does any limit for a photo with both signs. Albums without the optional tables keep the earlier rule (`context >= 0.40` or genitals/breasts `>= 0.25`, or the `outdoor` / `private_scene` rule when only those two tables exist).

  **Videos** count their pictures. A video waits as private when a part of the body shows in two of its pictures, or when at least half of its pictures would hold a photo. One sign is not enough, because in a video of a beach or a pool some picture nearly always looks private. The price: a private moment of a second or two can pass, so watch a video before you share it widely.

  Pose and erotic scores alone never hold a photo. The scores cannot establish the extent of exposure or predict accuracy. No rule catches everything. Review before sharing.
- **Why this rule.** It is the maintainer's choice. In local checks, direct detections alone at 0.60 missed most private photos. Adding the scene check finds far more, and separating indoor/outdoor, private-scene and bare-skin competitions keeps ordinary swimwear and clothed family photos from piling up in Sort imports while still holding private photos.
- **Training.** See [What it learns from your answers](#what-it-learns-from-your-answers). Thresholds learned under the 0.60 start are not reused. Automatic hiding requires verification for the current rule. Administrators can [recheck earlier imports](#recheck-earlier-imports) without changing their decisions.
- Document and screenshot visual cues live in `album/hosting/document_scores.py`. When the separate `id_card.f32` table is present, a photo waits as a document at `id_card >= 0.80`, `paper >= 0.98`, `paper >= 0.90` together with `id_card >= 0.60`, or `paper >= 0.40` with a second OCR sign; screenshots wait at `screen >= 0.93` (or lower with a top clock or dense OCR text). Without `id_card.f32`, screen at 0.80 or above (and `>= paper`) suggests a screenshot and paper at 0.50 or above suggests a document. Either can coexist with a privacy hold.

An older service can still use the one-word protocol with a new worker. The new service recognizes the preceding worker by its script checksum and keeps its more conservative decisions until that worker is updated. It never falls back to one-word replies after a failed score check.

### What it learns from your answers

Swimwear and bare shoulders are ordinary in one family and private in another. The check therefore starts carefully and learns from an administrator's answers. All of this stays in the album's database on your computer. No page and no log line says what somebody answered about a photo.

| What you do | What the check learns |
|---|---|
| Answer in a round of **Training → Private content** | Safe or Hide |
| **Sort imports**: **Safe to share**, then add the photo | Safe, when the photo is added. The click alone teaches nothing. |
| Review list of private photos: **Keep for this check**, **Hide** | Safe or Hide |
| **Show in the album** for a photo that the filter had hidden | Safe |
| **Set aside**, **Resume cleared imports**, adding an ordinary photo | Nothing |

**How far an answer reaches**

- One answer never opens the check. The limit for exposed breasts rises after 5 Safe answers, and only as far as those five photos reach. It never goes above 0.70. A photo with a sign of a breast and `bare >= 0.30` stays held whatever the limit is, and a Safe answer about it does not move the limit.
- One click on many photos counts as 3 Safe answers at most.
- A **Hide** works at once: similar photos are held again. It stops counting after 10 newer Safe answers about photos with the same or a higher score, so an old answer or a wrong click can be corrected. For exposed genitals it stays for good, unless you take it back.
- **The limit for a private scene** needs answers of both kinds: at least 10 Safe and 5 Hide about photos that were held because of the scene and not because of a body zone. It then stays between 0.35 and 0.55. **A family that never hides such a photo keeps the starting value of 0.40**, whatever else it answers.
- **Exposed genitals:** no answer loosens these two limits, not in a round either, because the album cannot know what an answer was about. A Hide can make them stricter: from then on a similar photo is held without a second sign. This is also so for breasts.

Sort imports learns after every fifth Safe answer, and at once after a Hide or an Undo. While a round has answers but is not finished, and during a verification, the check waits with learning until the end.

**After the limits changed**

- The photos that wait in Sort imports are judged again from their saved scores, also at the first start after an update that changed the limits. A photo may lose the mark "May be intimate", or get it. **It still waits.** The page says how many lost the mark, and **Look at them** shows them. They are ordinary waiting photos now: **Resume cleared imports** adds all that have a name and a date with one click, and the others can be selected and added together.
- The album never adds such a photo by itself, also not when it recognizes the people in it.
- Photos in the album stay where they are.
- **Automatic hiding goes on only while its verification still proves the same.** Otherwise it is switched off and asks for a new verification.

**When a verification stays valid**

A verification is about one fixed list of photos that the check had found. 60 of them, drawn by chance, were shown to an administrator, and all were right. Automatic hiding never touches a photo outside this list.

| Change | What happens to the list |
|---|---|
| All limits are the same or stricter | It stays. Stricter limits still find every photo on it. Photos that only the stricter limits find are not on the list and are not hidden. |
| A limit became looser, and all 60 checked photos are still found | It shrinks to the photos that are still found. The 60 are a fair sample of the shorter list, because the answers of a verification teach the check nothing. |
| A limit became looser, and one of the 60 is no longer found or has no saved score | The verification ends. |
| Somebody called a photo on the list safe, was not sure about it, or brought it back | The verification ends with the next change of the limits. Bringing back a photo that the filter had hidden ends it at once. |
| An earlier rule is restored, the reader changed, or these limits have another verification | The verification ends. |

The card of **Training → Private content** says in one sentence why automatic hiding is still on, or why it went off.

The list never grows. A verification that was passed but not switched on stays that way. The rule is `keep()` in `album/hosting/filter_audit.py`. It applies to private content only: a changed rule for documents always needs a new verification.

**Taking an answer back**

- **Undo this step** in Sort imports takes back the answers of that step. A photo that you added alone has no Undo. Its one answer opens nothing by itself.
- Bringing a photo back that you had hidden in the review list takes the Hide back.
- Deleting a photo for good removes its Safe answer. After a deleted Hide only the bare limit stays, in steps of 0.05 and without the score. Otherwise deleting a private photo would open the check for the next one.

The limit for breasts that an earlier version learned stays after the update. Those for exposed genitals go back to the starting value if they were above it, so some photos may wait again. All numbers are together at the top of `album/hosting/screening.py`.

### Models and files

On a standard installation (`album/setup_readers.py` or `scripts/album-service.py install`), the worker lives in an isolated, owner-only directory under `~/.ourdays-readers/<key>-*`, recorded in `<venv>/ourdays-readers.json` and passed to the server at startup through `OURDAYS_PRIVACY_DIR` and `OURDAYS_PRIVACY_STATE` (`album/readers.py`). On a manual or custom managed server (`--manual-readers`), the worker directory can instead be placed at `privacy/` next to the album database (`<data folder>/privacy`).

| Path inside it | What |
|---|---|
| `privacy_worker.py` | The worker script. |
| `venv/bin/python` (`venv\Scripts\python.exe` on Windows) | An isolated Python environment (macOS, Linux or Windows, 64-bit CPython 3.12, 3.13 or 3.14) with NumPy, OpenCV headless, ONNX Runtime (CPU), Tokenizers and NudeNet 3.4.2 (`album/workers.lock`). |
| `clip/vision_model.onnx`, plus either `clip/prompts.f32` (and optional `pets.f32`, `id_card.f32`, `outdoor.f32`, `private_scene.f32`, `bare.f32`, `bare_small.f32`) or `clip/text_model.onnx` + `clip/tokenizer.json` | CLIP ViT-B/32 files pinned to `CLIP_REVISION` (`CLIP_FILES`). Setup precomputes the fixed prompt vectors offline into `clip/prompts.f32` and the optional separate competition tables (`pets.f32`, `id_card.f32`, `outdoor.f32`, `private_scene.f32`, `bare.f32`, `bare_small.f32`) alongside `vision_model.onnx` so runtime workers do not load the 254 MB `text_model.onnx` or `tokenizer.json`. Updating an album that already has readers builds a new reader folder with all current tables from the cached models without re-downloading them; both slim and full layouts are verified by `privacy_worker.py` and `Admin.optional_tools`, and `scripts/check-readers.py` checks all seven tables. |

The detector file `320n.onnx` comes inside the NudeNet wheel and is also pinned (`REGION_FILE`). The worker verifies its model files before each start. About 620 MB of downloaded screening files are verified during setup (or ~364 MB in the active runtime folder when `clip/prompts.f32` replaces `text_model.onnx` and `tokenizer.json`). ONNX Runtime telemetry is switched off before import. Manual install, recovery and verify commands are in [hosting README](../../album/hosting/README.md#restore-or-install-local-upload-screening). Worker verification commands:

- `venv/bin/python -I -B privacy_worker.py --verify clip` checks the model files (`CLIP_FILES` or `vision_model.onnx` + `prompts.f32`, plus `320n.onnx`).
- `venv/bin/python -I -B privacy_worker.py --self-test clip` also classifies a grey picture (must be `clear`) and invalid bytes (must fail). Exit 2 means screening is unavailable.

### The gate in the service

`UploadStore.__init__` activates the gate when `OURDAYS_PRIVACY_DIR` or `OURDAYS_PRIVACY_STATE` is set by `readers.activate()` or when a `privacy/` directory exists next to the database. The activation is written to the table `privacy_gate` and stays on at every later start, even if the directory or models disappear. `GET /api/uploads/status` reports `privacyGate` (enforcement only, not model health).

`UploadStore.process_one` runs for each queued file:

1. Make clean copies (full, preview, thumb), run OCR, compare with the album to find look-alikes.
2. If the gate is on and the status would be `ready`, `similar` or `document`, send the "full" JPEG to `PrivacyGate.check`.
3. Record `privacy` in the file's data: `clear`, `hold` or `unavailable`.
4. Set the status: `document` for a document or screenshot verdict. Otherwise `ready` only if `privacy` is `clear` and the photo has a capture date. Everything else becomes `similar`, which is the held state.

### How a photo is held

A held photo has a status of `similar` or `document` and `privacy` other than `clear`.

- The upload page shows it as `private` and removes its preview, thumbnail, date and people from the answer (`UploadStore.sender_view`).
- Its image files are served only through `GET /api/admin/held-media/{id}/{size}` to a signed-in administrator (`UploadStore.upload_media`).
- A signed-in administrator can release a single photo using `POST /api/admin/held/add` with `privacyChecked: true`. For a selection, the administrator opens and confirms each private image separately through `POST /api/admin/held/confirm`. The server requires the matching session and photo confirmation for each private item in `POST /api/admin/held/add-many`. Any missing or stale confirmation stops the entire request.
- An import app's finish call places only `ready` photos. With the gate on, any `ready` photo that is not `clear` is moved to held first (`UploadStore.import_finish`), and plain repeats are not settled automatically.
- The administrator can also "set aside" a held photo (`dismissed`). The file stays on the server, and the step can be undone, until an administrator deletes it for good on the page Hidden photos and videos.

In "Sort imports" the held list has the categories "sensitive" (privacy flag), "document" and "unmatched".

### Recheck earlier imports

Select **Sort imports → Private review** to see the thumbnails. **Recheck private photos** in the general list opens the cleared group directly. The album compares saved local region readings for pending automatic holds with the current thresholds. It checks the source file stamps and reader model. The comparison uses stored readings. The browser requests the private thumbnails separately as you scroll.

- **No exposure flagged** means no direct detection reached the threshold. The filter can miss exposure. Review individually if in doubt.
- **Exposure flagged** shows the pictures with a direct detection.
- **Needs a manual check** includes missing or stale results, failed checks and previous administrator holds.

Photos whose mark went away after [the limits changed](#what-it-learns-from-your-answers) are in **No exposure flagged**, too.

No photo is released, dismissed, marked safe, or used to train the model by this comparison. All previews stay private. Document and screenshot checks still apply.

To remove old automatic holds in one step, choose **Resume cleared imports** in **Private review** or **No exposure flagged** and check the count. This covers all pages of finished app imports, including photos you have not opened. Confirming can make photos with valid tags and dates visible to the family immediately. Documents, missing dates, uncertain names and scan-only pet matches stay in the normal review flow. The action does not supply training answers. It excludes unfinished uploads and manual holds. Closing the page stops after the current portion. Recheck to continue with the remaining photos. **Undo this step** returns the photos added directly by the last operation to private review.

### Pictures already in the album

The admin section "Privacy check" lists proposals from the table `review_items` (kinds `document` and `sensitive`). Fill it from outside with:

`python shared_edits.py review-add FILE --source NAME [--db FILE]`

`FILE` holds one JSON object per line: `{"kind":"sensitive","photo":"<id>","score":0.9}`. The command writes only IDs, kind, score, source and time. For source `local-privacy-v1` the page does not show the score. The administrator chooses "Hide" or "Keep". This command cannot reopen a decided photo of the same kind. To recheck all visible photos with the local reader, use **Check entire album**.

## What happens when the worker is missing or fails

| Situation | What the service does |
|---|---|
| No `OURDAYS_PRIVACY_DIR` / `OURDAYS_PRIVACY_STATE` and no `privacy/` directory, gate never activated | Gate off. `privacyGate` is false. Uploads follow the earlier rules, with no privacy verdict. |
| Provisioned reader or `privacy/` directory existed once, now missing, or Python or model files missing | Gate stays on. The worker cannot start, so `check` returns `unavailable`. The picture is held. |
| Worker crashes, times out (30 s, or 120 s for the first picture of a worker), returns an unknown reply or fails to decode the picture | `check` returns `unavailable` after the child is stopped. The next picture starts a new worker. The picture is held. |
| File is empty or larger than 40 MiB | `unavailable`, held. |
| Worker replaced or repaired | Future checks use it. Held pictures stay held until an administrator decides. Nothing is re-checked automatically. |

The admin page shows the kind of hold: `unavailable` pictures are marked so the administrator knows the check did not run. The "Experimental tools" panel reports the worker as `off`, `configured` (required worker, `vision_model.onnx`, and either `prompts.f32` or `text_model.onnx` + `tokenizer.json` present) or `incomplete` (`Admin.optional_tools`). That is a file check; **Admin → Settings → Is everything ready?** (`GET /api/admin/ready`) reflects the startup self-test and live worker health.

## Its functions

| Function | Where | What it does |
|---|---|---|
| Classify a picture | `hosting/screening.py`, `admission` | Uses the validated scores for separate privacy and document decisions. |
| `--verify`, `--self-test` | `privacy_worker.py main` | Checks files and a synthetic run. |
| Check an upload | `PrivacyGate.check` | Sends one JPEG, waits at most 30 s (120 s when it has to start the worker), never raises. |
| Hold and place | `UploadStore.process_one`, `_place_held` | Sets status and `privacy`. |
| "Sort imports" list | `GET /api/admin/held`, `Admin.held_list` | Shows held photos by category. |
| Release one photo | `POST /api/admin/held/add` | Needs `privacyChecked: true` and an administrator. |
| Set aside, undo | `POST /api/admin/held/decide`, `POST /api/admin/held/undo` | Dismiss without deleting. |
| Add several reviewed photos | `POST /api/admin/held/add-many` | Requires individual safety confirmation for each private photo first. |
| "Privacy check" list | `GET /api/admin/review`, `POST /api/admin/review/decide`, `review-add` | Proposals for photos already in the album. |
| Gate state | `GET /api/uploads/status` field `privacyGate` | Enforcement only. |

## How it connects to other parts

- [Import flow](../flows/import.md): the gate decides which imported photos are placed and which wait.
- [Series flow](../flows/series.md): with the gate on, a held look-alike is not settled automatically.
- [Training and post-import processing](../flows/training.md): post-import filter rounds, independent frozen-population verification (`minimum = 60`), automatic holds, and "Hidden by filter" returns.
- [Admin page](admin-page.md): "Training", "Sort imports" and "Privacy check".
- [Album service](album-service.md): `UploadStore` owns the gate.
- Agents: the skill [album-photo-screening](../../album/skills/album-photo-screening/SKILL.md) tells an assistant what to hold back before publishing.

## Limits

- Cross-platform on macOS, Linux and Windows with **64-bit CPython 3.12, 3.13 or 3.14** (on a Mac with Intel 3.12 or 3.13; `onnxruntime` has no package for 3.15 yet, so that version does not work).
- One picture at a time per worker. Each check is limited to 30 seconds, and the first of a worker to 120, because the models load then.
- The model can flag ordinary swimwear and miss private moments. A person must look at holds.
- It reads the album-sized "full" copy (up to 2000 pixels), not the original.
- Existing uploads made before activation are not screened by it.
- Replacing the worker never releases or re-flags anything.
- Do not roll back to an older service without the gate against a screened album.

## Where the code is

- `album/privacy_worker.py`: `Detector`, `flag`, `paper_or_screen`, `verify_models`, `main`.
- `album/hosting/uploads.py`: `PrivacyGate`, `UploadStore.process_one`, `sender_view`, `upload_media`, `held`, `held_add_many`, `_place_held`, `import_finish`, `plan`.
- `album/hosting/screening.py`: `limits`, `classify` and all the numbers.
- `album/hosting/privacy_limits.py`: `fit`, what the answers do to the limits.
- `album/hosting/private_answers.py`: `record`, `withdraw`, `purged`, `settle`, `judge_again`.
- `album/hosting/privacy_rounds.py`: `Privacy.learn`, `Privacy.read_rule`.
- `album/hosting/shared_edits.py`: `Admin.held_list`, `held_decide`, `held_add`, `review`, `review_decide`, `Store.review_add`, `Admin.optional_tools`, command `review-add`.

## Tests that cover it

- `album/test_uploads.py`, class `PrivacyModelTests`: offline runtime, model verification.
- `album/test_private_limits.py`: what answers may never change, and what they may.
- `album/test_private_answers.py`: Sort imports and the review list as teachers, Undo, purge, judging waiting photos again.
- `album/test_import.py`, `test_privacy_signals_cannot_cancel_other_holds`.
- `album/test_admin_inbox.py`, class `HeldInboxTests` (for example `test_screenshot_is_reviewed_as_a_document_without_losing_private_hold`), and `album/test_admin_review.py`, class `ReviewListTests`.
