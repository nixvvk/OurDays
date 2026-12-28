---
title: Series flow
summary: How the album finds near-identical photos, groups them into stacks, chooses the photo shown, asks the administrator about doubtful groups, and what it never hides by itself.
type: flow
audience: [family, developer, agent]
sources: [album/hosting/uploads.py, album/hosting/photo_prints.py, album/hosting/scenes.py, album/hosting/shared_edits.py, album/hosting/scene_journal.py, album/hosting/series_choices.py, album/hosting/series_rounds.py, album/Series.md, docs/Series.md, album/IMPORT.md, album/dist/admin.html, album/dist/admin.js, album/test_admin_series.py, album/test_admin_stacks.py, album/test_admin_review.py]
verified: cc7e665
---

# Series flow

A series is a burst of near-identical photos of one moment. The album groups a series into a stack: one photo is shown, the others stay one tap away. The album stacks automatically only when the family most likely wants one frame. It never hides a photo on its own. Only an administrator's explicit choice hides a frame, and a hidden frame can be returned.

When the chosen frame is hidden, the first remaining frame in the saved order stands in on the album and TV. A lone frame is shown on its own. The saved group and cover stay in place, so restoring the chosen frame brings its cover back.

## Terms

- **Frame**: one photo of a series.
- **Stack**: a record in `photo_stacks`: a shown photo (`cover`) and the other frames (`members`). Everyone sees only the shown photo and can open the stack.
- **Fingerprint**: numbers made once per photo: a 64-bit difference hash from a 9 by 8 grey thumbnail, a 16 by 16 colour thumbnail (768 values), the aspect ratio, and a hash of the pixels (`uploads.fingerprint`). Fingerprints are stored in the album database, never sent out.
- **Event cover**: the photo that stands for a whole event. Not the same as a stack's shown photo.

## Who and goal

An administrator who wants the album pages to show one picture per moment, without losing any original and without answering a question for every burst.

## Before you start

- Uploads must be enabled (`UploadStore` present) and the photo index ready (`index_ready`). Otherwise the page says the index is being prepared.
- Photos need a capture time of at least `YYYY-MM-DDTHH:MM:SS` and a fingerprint. Photos without either are never grouped.
- Photos in the first archive have fingerprints from `rebuild_index`. Uploaded photos get theirs when checked.

## How near-identical photos are found

Three comparisons exist. All work inside one event.

### 1. Upload check (`similarity`, `process_one`)

When a file arrives, it is compared with every fingerprint in the album and the other uploads.

| Rule | Value |
|---|---|
| Aspect ratio | `abs(log(ratio_a / ratio_b)) <= 0.06` |
| Hash distance | at most 8 differing bits (`max_hash_distance`) |
| Colour | RMS difference below 24 (`max_colour_rms`) |
| Score | `distance + rms / 8`; lower is closer |
| Exact duplicate | same pixel hash: status `duplicate`, not added |
| Kept as look-alikes | the 3 closest candidates, saved in the file's data (`similar`) |

Without the privacy gate, held uploads are then sorted (`UploadStore.held`). With the gate on, the look-alike list is cleared and every held upload is `unsure`:

- `COPY_SCORE = 1.0`: a score below it means "the same picture" (group `copy`).
- `FRAME_SECONDS = 60`: a score within the similarity limit and a capture time within 60 seconds of a visible album photo means "another frame" (group `frame`).
- Anything else is `unsure` and waits for an administrator.

### 2. Review groups (`event_series`)

Used by the review pages. For one event:

1. Keep photos that have a fingerprint and a capture time. Sort by time.
2. For each pair, in time order, within a window: 10 seconds ("standard") or 60 seconds ("wider"). The pair must carry the same set of tagged family members (`family(photo)`), and must not already have been decided together.
3. A pair matches if `similarity` accepts it with these limits (hash bits, colour RMS):
   - standard: 12 and 32.
   - wider, pair within 10 seconds: 20 and 48.
   - wider, 10 to 60 seconds: 16 and 40.
4. Build groups around the best-connected frame: start from the frame with most matches, add its direct matches that were not decided with it. A chain cannot grow beyond what matches that frame directly. Groups need at least two frames.

### 3. Automatic compaction (`scene_candidates` and `scene_partition`)

Used by the "Group similar photos" button. Candidates for one event, same day only:

| Rule | Value |
|---|---|
| Look-ahead | the next 64 photos after a frame, at most 150 seconds later |
| Tags | the same set of family members. Untagged photos match only within 4 seconds |
| Place | pairs with coordinates more than 0.18 km apart are skipped |
| Aspect ratio | `abs(log(ratio)) <= 0.09` |
| "Close" match | within 10 s: hash bits at most 20 and RMS at most 48. From 10 to 60 s: bits at most 16 and RMS at most 40 |
| "Scene" match (tagged photos only) | bits at most 28, RMS at most 57, and border-pixel change at most 43 (up to 20 s), 35 (up to 60 s) or 26 (longer) |
| Bridge (camera moved) | colour-histogram match at least 0.94 (up to 25 s), 0.945 (up to 75 s), 0.96 (longer). Only counts when one frame has at least 3 bridges |
| Group | anchor plus its neighbours. A group under 4 frames keeps only direct matches |

Then `scene_partition` chooses up to three distinct shown photos (see below).

## Which photo is shown

| Where | Rule |
|---|---|
| Compaction (`scene_partition`) | A protected photo first (up to 3). Else the best `merit`: sharpness relative to the group's best, plus 0.12 if a face box is known. More shown photos are added while the next frame differs from every chosen one by at least 0.80 (if the chance of keeping several is at least 0.35) or 1.03. Other frames join the closest chosen photo. A group where every frame is chosen is left alone. |
| Older automatic run (`Admin.stack_run`) | A protected photo, else the sharpest, ties broken by later time. |
| Import, copy of a visible photo | The existing photo (`held_add_behind`, `stack_renditions`). |
| Review card (`series_members`) | The event cover stays. Otherwise the sharpest frame, or the two sharpest of five or more. |

"Protected" means: the event's cover, a favourite (the `favourites` table, read by compaction), a photo with a caption or notes, or a frame kept in an earlier decision. Sharpness is `uploads.sharpness`: the variance of an edge filter on the grey preview scaled to 640 pixels. It is measured once and stored in `photo_quality`.

When a People index exists, compaction also reads face boxes (never vectors) to compare framing and local contrast near the eyes and mouth (`scene_detail`). It stores no crops.

**Videos** have no fingerprint of this kind, so none of the runs above touches them. A likely copy of a video makes a stack when it goes into its event: see "Its event" in [the album service](../parts/album-service.md). Decisions about such a stack do not train the rules for photos.

## Automatic versus by hand

| Path | Starts | Hides a photo? |
|---|---|---|
| Import settle (`Admin.import_settle`, no privacy gate only) | At the end of an import | No. A frame goes behind its photo as a stack. A copy of a photo the album has is set aside (the upload is never added). |
| Verified copy (`UploadStore.stack_renditions`) | At publish, with the privacy gate | No. A verified re-size or re-encode goes behind its frame. |
| "Group similar photos" (`Admin.scene_run`) | Administrator, `POST /api/admin/stacks/compact`, or `shared_edits.py scenes-auto [--apply]` | No. |
| Older run (`Admin.stack_run`) | `POST /api/admin/stacks/run`, or `shared_edits.py stacks-auto [--apply]` | No. |
| "Review groups" (`event_series_change`) | Administrator, per group | Only after a separate Hide confirmation. |
| Stack decision (`stack_decide`) | Administrator, `POST /api/admin/stacks/decide` | Only with `hide`. |
| Legacy series (`series_scan`, `series_decide`) | API only: `POST /api/admin/series/scan`, `POST /api/admin/series/decide` | Yes: frames not kept. |

### Learning from stack changes

Separate records different moments. Hide on a stack records a preference for a single frame and hides the other visible frames. An unrelated photo hide supplies no preference. Changing the first frame supplies a cover example. Picking the same frame again has no effect. Only the current cover counts once per stack. Returning to the original automatic choice cancels the preference. Undo removes the matching decision from future training. Ten current manual signals can trigger a background pass when there is no open round. They cannot count as completed width rounds.

For cover selection, each stack contributes its latest choice. The service reserves entire events and removes overlapping photos from the training set. A preference for sharpness, face presence or position applies only with at least eight training examples and checks from at least eight distinct reserved events, and only if it picks more correct covers. A tie keeps the starting rule. A new import revisits only groups containing a new photo once the series rule is ready.

### Chance of keeping several frames

Both automatic runs ask a small logistic model: how likely is it that the family keeps more than one frame? Inputs (`group_features`): frame count, largest and mean hash distance, largest and mean colour difference, seconds from first to last frame, and longest pause. The shipped starting model is `SEVERAL_DEFAULT`. The first choices adjust only the overall preference for one or several frames, by at most one unit of bias. “Different moments” prevents another offer of that group. It supplies no frame-count preference.

The service reserves one fifth of events, rounded down, in a repeatable order. It excludes training examples sharing a photo with those events. A full model requires at least eight choices of each kind for training and at least eight independent check answers covering both choices. With fewer examples, only the bias can change. For n training answers, the starting rule retains weight `40/(40+n)`. Training and prediction both preserve the full pause signal through 150 seconds. A tie or a worse mean squared error keeps the starting rule unchanged, including its original bias. The review card reports this fallback after a compaction run. The report counts answers used for the selected rule.

### Thresholds of the automatic runs

| Run | Rule |
|---|---|
| `stack_run` | Stack a group only if the chance is at most `STACK_CHANCE = 0.15`, and it has at most one protected frame. It runs two passes: whole groups of the wider review, then tighter runs inside groups left open. It works for at most `seconds` (15 by the route, 3600 by the command). `more: true` asks the caller to call again with the same `batch`. |
| `scene_run`, group of two | Separate (left alone) if change `>= 1.32`, or chance `>= 0.75`, or two frames protected. A question if change `> 1.0` or chance `> 0.25`. Else compact. |
| `scene_run`, larger group | A question if only one shown photo results and chance `> 0.38`. Else compact. |
| `scene_run`, change measure (`scene_change`) | `0.46 * bits/20 + 0.54 * rms/43`; with face boxes also face shift and local contrast. Frames with different aspect ratios score 3. |

Questions (`pending`) appear under "Review groups". Compaction also leaves alone any group touching a photo that is hidden, already decided, in a stack an administrator ended or in a stack whose shown photo was changed by hand.

## Short rounds

The first import already uses the fitted starter. It compares bursts in events touched by that batch, builds expandable stacks for confident matches and offers doubtful groups for review. Every photo remains available. In **Run history**, undo the batch once to restore the previous grouping. Groups with later edits keep those changes. An open round keeps its photos separate from new automatic stacks until the answers are applied.

For small rounds, the independent check can grow beyond the usual fifth to at most one third of whole events. This leaves enough checks after three rounds without weakening the minimum or using a training photo for validation. A restored rule uses only surviving width and cover choices up to their original cutoffs. A version saved before cover history was tracked uses the starting cover rule. Later choices still protect their stacks.

A series round offers up to two bursts from each of five bands, from almost identical to visibly different. It varies the number of frames and shows at most two groups per event. Fewer than ten questions is normal when the album is small. Once the rule is ready, an import can offer one optional round about uncertain groups involving new frames. It leaves an open round in place. Groups that already include a stack stay in the full review so you can see its other frames.

Pick one cover for an expandable stack, show all frames from the moment, or mark different moments. Unsure uses a question without recording a preference. A concurrent edit takes precedence when the round closes. After three rounds, or earlier if no new questions remain, the service checks those events again with the updated rule. The report and undo history apply to the stacks it actually changed.

## Steps

| Person does | System does |
|---|---|
| Imports or uploads photos. | Fingerprints each photo, finds look-alikes (section 1), settles plain repeats or leaves them in "Sort imports". |
| Opens "Similar photos" and presses "Group similar photos". | `scene_start` starts a background thread (`scene_worker`). Opening the page never starts it. The page polls `GET /api/admin/stacks/compact` for progress. |
| Waits. May leave the page. | `scene_run` plans outside the write transaction, then replaces only untouched automatic stacks in one transaction. It journals each connected group, saves the previous questions and writes a restore point (`scene_restore`) and the questions (`scene_review`). If the album changed meanwhile, it stops and the run is marked stale. |
| Reads the summary: fewer covers, answers used, new answers. | The report includes `collapsed`, `separated`, `unchanged`, `fallback`, `stacked`, `replaced`, `tucked`, `pending`, `separate`, `settled`, `answers`, `rounds`. |
| Opens "Review groups". Looks at one group. Ticks the frames to keep. | `GET /api/admin/series/wider` returns one card. Frames start ticked: all of them in the all-years view and in the "wider" event view; in the standard event view, the cover and the sharpest frame (plus frames kept before). |
| Chooses “Collapse into a stack” (default). | The selected frames stay in view. Each other frame stays expandable behind the nearest selection. Nothing is hidden. A stack the administrator ended contributes no extra frames. |
| Chooses “Keep all frames” or confirms the separate Hide action. | Keep all leaves the group visible. Only confirmed Hide removes the unticked frames from view. |
| Or presses "Different moments". | Keeps every frame and records that these photos are not one series. No stack is made. |
| Or presses "Review later". | Moves to the next group. Nothing is recorded. |
| After ten new answers, or the last group. | The page runs compaction again so answers are used. |
| Opens "Groups and covers". Opens a stack. Picks another shown photo. | `POST /api/admin/stacks/cover` sets the shown photo. Nothing is hidden. |
| Ends a stack: separate or hide. | `stack_decide`: `separate` shows all frames on their own; `hide` keeps the shown photo and hides the others. Either way the group is not stacked again. |
| Opens an event page and a stack tile. | The public year data lists each stack as `cover`, `alternate`, `photos` (`Admin.public_year`). Hidden photos are removed. |

Late photos: with the privacy gate on, an upload that had look-alikes is marked `seriesHint` when it is published. `scene_pending` then re-checks only the affected events and adds new groups, keeping the saved queue, stacks and answers. Without the gate, new frames are settled at import or wait in "Sort imports", and `scene_pending` is not told about them.

## Diagram

```mermaid
flowchart TD
    A[New photo arrives] --> B{Same pixels?}
    B -- yes --> C[Duplicate, not added]
    B -- no --> D{Close look-alike in album?}
    D -- copy --> E[Set aside or stack behind]
    D -- frame within 60 s --> F[Stack behind photo]
    D -- no --> G[Joins album]
    G --> H[Group similar photos]
    H --> I{Chance of several frames}
    I -- low --> J[Stack: one shown photo]
    I -- doubtful --> K[Question in Review groups]
    I -- high --> L[Left separate]
    K --> M{Administrator}
    M -- Collapse --> N[Other frames stay expandable]
    M -- Confirm Hide --> P[Unticked frames hidden]
    M -- Different moments --> L
```

## What can go wrong and what the person sees

| Problem | What happens |
|---|---|
| Photo index is not ready | `503` with "Photo index is being prepared. Try again shortly." |
| Another administrator changed things during a run | The run is stale. Run it again. |
| A group changed since the page loaded | `409`. The page reloads the group. |
| Photos have no fingerprint or time | They are left out. Nothing says so. |
| Clock wrong or no location | Fewer matches. The pass trusts capture time. |
| A burst is split into several stacks | Camera moved. Review groups, or run again after more answers. |
| Two different people look alike to the hash | Tags differ, so the pair is never grouped. If tags are missing on both, they can group. |

## How to undo

- “Undo the last automatic run” (`POST /api/admin/stacks/undo`) restores the prior stacks for each unchanged group. A split or merge stays together. If someone has since edited one of its frames, that whole group is skipped. A complete undo also puts back the previous questions and undo receipt if still applicable. The last receipt from before the upgrade keeps its original all-or-nothing check.
- Both undo routes record one activity entry. An intervening pass with no changes cannot leave stale suggestions for a reversed group. Retry still resumes failed work after a separate compaction pass, provided no newer queued run or rule superseded it.
- An older `auto-…` run: `stack_undo` removes its stacks, and every photo shows separately again.
- “Undo last decision” in “Review groups” restores the previous stacks after a collapse or returns frames hidden by that decision. Only your last choice can be undone. Changes to the event or the affected stacks can prevent undo, including a new choice of shown frame.
- A stack ended with `hide`: return the photos from "Hidden photos and videos".
- Held steps: `POST /api/admin/held/undo`.

## Code and routes involved

- `album/hosting/photo_prints.py`: `fingerprint`, `similarity`, `same_rendering`, `sharpness`.
- `album/hosting/scenes.py`: `find_series`, `event_series`, `group_features`, `fit_several`, `several_probability`, `scene_candidates`, `scene_change`, `scene_partition`, `scene_model`.
- `album/hosting/uploads.py`: `UploadStore.held`, `held_add_behind`, `stack_renditions`, `stacks_follow`.
- `album/hosting/shared_edits.py`: `Admin.stack_run`, `scene_run`, `scene_undo`, `scene_pending`, `group_event`, `event_series_list`, `event_series_change`, `album_series_list`, `stack_list`, `stack_cover`, `stack_decide`, `stack_relink`, `stack_undo`, `series_scan`, `series_decide`, `active_stacks`, `public_year`; constants `STACK_CHANCE`, `STACK_PAGE` (24), `SERIES_PAGE` (6).
- Routes: `/api/admin/stacks`, `/stacks/compact`, `/stacks/run`, `/stacks/cover`, `/stacks/decide`, `/stacks/undo`, `/api/admin/series/wider`, `/series/wider/decide`, `/series/wider/undo`, `/api/admin/event-series/{event}` (`/decide`, `/undo`; `?match=wider`).
- Commands: `shared_edits.py stacks-auto`, `scenes-auto`, `stacks-relink`, `stacks`.
- Tests: `album/test_admin_series.py` (`SeriesReviewTests`), `album/test_admin_stacks.py` (`AllYearsSeriesTests`), `album/test_admin_review.py` (`StackFollowsPhotoTests`); `album/test_uploads.py` `SeveralModelTests`.
