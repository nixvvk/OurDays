---
title: Training and post-import processing
summary: How the admin Training page and post-import processing work on main: processing summary, short rounds, filter verification and Hidden by filter holds, five-width series rounds, Other faces, per-person opt-in automatic naming, Forget and restore recovery, and reversible event cover rounds.
type: flow
audience: [family, developer, agent]
sources: [album/dist/admin.html, album/dist/admin.js, album/hosting/training.py, album/hosting/processing.py, album/hosting/filter_audit.py, album/hosting/filter_holds.py, album/hosting/scene_journal.py, album/hosting/series_choices.py, album/hosting/series_rounds.py, album/hosting/people_generation.py, album/hosting/people_live.py, album/hosting/other_faces.py, album/hosting/face_audit.py, album/hosting/face_candidates.py, album/hosting/auto_name.py, album/hosting/forget.py, album/hosting/forget_history.py, album/hosting/cover_evidence.py, album/hosting/cover_rounds.py, album/hosting/shared_edits.py, album/hosting/uploads.py, album/restore_check.py]
verified: 29113c8
---

# Training and post-import processing

The album screens uploads before publication and runs post-import organisation in the background. The Training page lets administrators answer short rounds, verify filters, review automatic holds, undo runs and check progress without losing any original photo. Opening the page never answers questions or changes the album.

## Who and goal

- A signed-in **administrator** who wants the album to separate documents, screenshots, private photos, bursts, faces and event covers for their own household, without sorting one by one.
- Two **administrators** who may work at the same time from phones or computers without overwriting each other's decisions.

## Flow on main now

```mermaid
flowchart LR
    A["Upload or import"] --> B["Admission check: privacy and documents first"]
    B --> C["Ready photos appear in the album"]
    B --> D["Held files wait for an administrator"]
    C --> E["Training page: summary and module cards"]
    D --> E
    E --> F["Short round, read only until answered"]
    F --> G["Answer with revision and retry key, or Back"]
    G --> H["Verified filter holds or per-group series pass"]
    H --> I["Hidden by filter return or per-group Undo"]
```

## On main now

### Processing summary and background queue

The Overview and Training pages show a summary of recent uploads and background work: photos ready in the album, files held for a decision, background scoring, optional improvements, technical failures (`jobs.failed`), and any downstream stages waiting behind a failed job (`jobs.blocked`, `jobs.blockedModules`). When failed jobs exist (`jobs.revision` present), administrators can queue them again with **Retry failed jobs** (`POST /api/admin/processing/retry`).

Background work runs from a durable queue on the home server (`processing.py`) with per-portion limits and event-edit fencing so manual event changes are never overwritten. A restore epoch ensures results from a worker started before a restore are rejected after it.

Five module cards appear on the Training page:
- **Documents and screenshots**
- **Private content**
- **Similar photos**
- **People** (optional background review index when configured, library-label agreement summary, **Other faces**, per-person blind checks and opt-in **Automatic naming**, **Forget** and restore recovery)
- **Event covers** (short cover comparison rounds when the covers worker is registered, `questions: true`, plus the Event covers screen; reversible automatic cover passes that never overwrite a manual choice)

### Short rounds

- Opening a round only reads it (`GET /api/admin/training/<module>/round`). New imports and answers can prepare the next round automatically; ask for another with **Another round** (`POST /more`).
- Each round has at most 10 cards, offers **Later** and **Finish for today**, and supports desktop keys `1–4`.
- Every answer carries the current `revision` and a `retry` key. If another administrator already answered the same card, the page shows who answered and what they chose (`409`) and advances without counting it twice.
- **Back** (`POST /back`) uses `canBack` and `lastQuestion` to undo only your own last answer while the round is open. A finished round is reversed through **Run history**.
- Private cards (documents and private content) keep the image address in `data-src` and fetch zero bytes until the administrator taps **Show photo**. Switching tabs, logging out, or advancing to the next card closes them again.

### Independent hold reasons

A photo can be held for more than one reason at once (`photo_hold`: `manual`, `documents`, `nudity`, `series`, `import`). Choosing "Keep" on one check or returning a photo from **Hidden by filter** releases only that check's reason. If another reason still holds the photo, it stays hidden and the reply reports `stillHidden`. Global restore lives only in **Hidden photos and videos**. See [Hide, restore and delete](hide-restore-delete.md).

### Filter rounds, verification, automatic holds, and Hidden by filter

- **Documents and screenshots (`documents`)** brings held documents into short rounds (with a notice when text recognition / `tesseract` is not installed). Marking a held item as ordinary releases only the document hold once the round closes; any manual or privacy hold remains in force.
- **Private content (`nudity`)** learns three independent zone thresholds (female, male, breast) and the limit for a private scene from short private rounds and from decisions in Sort imports and the review list ([what an answer can change](../parts/privacy-check.md#what-it-learns-from-your-answers)), with an optional hide reason and plain-language sensitivity labels (no numeric scores shown). When the local screening worker is turned off or misses photos, the card states so plainly; screening never fails open.
- **Independent verification (`POST /api/admin/training/<module>/audit`)**: before a filter may hide anything automatically, it must pass a separate check on a fixed random sample drawn from a frozen pool of eligible groups (excluding groups used for tuning).
  - A pass requires at least `minimum` (60) checked groups, zero errors, and a one-sided 95% upper error bound of at most 5% for that frozen population.
  - Answering **Not sure** counts as an error and is also tracked separately. While a check is running, errors and the bound stay withheld until the final page closes. Confirmed hides take effect when each page closes, even if the check fails. Verification answers do not teach the filter.
  - **Start verification** is shown only when `candidates >= audit.minimum` (60) and no sample is already drawn for the current rule. Below `audit.minimum`, the card says *"Too few photos to check yet (N of 60)"* and offers no check. A changed reader or a restored copy of a checked rule cannot inherit active auto-hide permission.
- **Automatic holds and Hidden by filter (`GET /api/admin/training/hidden`, `POST /api/admin/training/hidden/return`)**:
  - Passing the check leaves automatic hiding off (**Suggestions only**) on that filter's card — including on upgrades and after a backup restore (after restore, `audit.enabled` resets to `false` while `audit.state` keeps the recorded `"passed"` result and existing holds remain in **Hidden by filter**). Only an explicit administrator choice (**Turn on auto-hide**, `POST /api/admin/training/<module>/toggle`) enables automatic holds for the remaining unreviewed photos from the same pool, and each filter has its own independent switch. The service checks the rule, reader, policy and permission again before saving any hold.
  - Turning a filter off (**Turn off auto-hide**, which works even when a reader is unavailable), a confirmed error, a rule change (for private content only [when the verification no longer holds](../parts/privacy-check.md#what-it-learns-from-your-answers)), or a backup restore clears that filter's switch and stops further holds (including prepared work); existing holds stay in **Hidden by filter** until explicitly returned. If a screening worker or reader is temporarily unavailable, the filter shows as paused and blocks both holds and enabling, while keeping the stored switch so the same reader can resume with prior consent once available again. New arrivals still go through their own import admission checks.
  - Held items appear in **Hidden by filter** with closed previews (`data-src` until **Show photo**). Returning a photo releases only that filter's hold (reporting `stillHidden` if another hold remains), teaches the filter never to hide that photo again, and pauses automatic holds for that filter until it is verified again (an already-running verification continues).
  - Undoing a filter run restores any previous review inbox suggestion and never records a human Keep vote.

### Similar photos

See [Series flow](series.md) for the full matching rules. On `main` today:

- **Collapse by default; hide only on request.** In **Review groups** (both all-years and per-event views), **Collapse into a stack** is the primary action: ticked frames stay visible and unticked frames stay expandable behind the nearest selected frame, with nothing hidden. **Hide extra frames** is a separate action that requires explicit confirmation. Both series endpoints advertise `collapse: true` so older services are never asked to collapse.
- **First import.** Each incoming batch uses the starter or the current household rule for reversible stacks. The first review asks about uncertain groups. Further arrivals leave open questions intact. Use **Run history** to undo a pass while preserving later edits.
- **Short rounds across five widths.** A [series round](series.md#short-rounds) samples up to two bursts from each of five width bands (`width-1` closest through `width-5` most varied), at most two groups per event. Choices are **Collapse into one** (`compact`, with an optional cover photo pick from the group), **Keep all** (`all`), **Different moments** (`different`), and **Not sure** (`unsure`). After three rounds (or when no new questions remain), a background pass checks the events for that run.
- **Learned rule with tie-safe fallback.** The service reserves whole events (one fifth normally, up to one third for small rounds) for held-out checks, excluding overlapping photos from training. Updating the rule requires at least 8 choices of each kind for training and at least 8 independent check answers covering both choices. A tie or worse score keeps the starting rule unchanged and sets `fallback: true`, showing *"Using the default series rule — the learned rule did not beat it on checked examples."*
- **Undo per group.** Every automatic series pass is journalled per connected group (`scene_journal.py`). Undoing a run (`POST /api/admin/stacks/undo` or **Run history**) restores the prior stacks for each unchanged group and skips only groups touched by later human edits, cover changes, holds, purges or a newer undo — reporting `removed`, `restored`, and `skipped` reasons (`laterEdit`, `laterUndo`, `changed`).
- **Learning from deliberate stack and cover corrections.** Explicit stack actions — separating a stack (`separate`), hiding extra frames (`hide`), and changing a stack's shown cover photo (`cover`) — each record one current signal per stack (latest cover wins; general photo hides never count; undo removes the signal from future training). Ten active manual signals can trigger a background pass when no round is open. Cover learning uses held-out events (at least 8 training examples and 8 independent checks, keeping the starting rule on a tie). Once the series rule is ready, a new import revisits only groups containing a new photo.

### Other faces

Review [recurring faces](people.md#review-other-faces) that appear at several events. A name applies only to the examples you select. Leave a group for later or bring it back if you change your mind.

### Automatic names

A blind check for [one person](people.md#turn-on-names-for-one-person) needs at least 100 independent answers, no mistakes and a 95% upper error bound of at most 1%. Choose automatic application before starting or turn it on after a pass. Removing a mistaken system name pauses that person. Library tags stay in place.

### Forget a person

[Preview the counts](people.md#forget-a-person) before confirming. The album remembers which face locations to exclude on later readings. Photos and names from the original library stay in the album. If a location can no longer be matched safely, the picture is left out of recognition.

### Event cover choices

When you pick a cover, the album remembers the options you saw. It can compare framing, family presence, light, contrast and position within the event alongside the earlier cues. Only the size of the largest clear face is used for framing. Earlier votes keep their original four measurements. An explicit stack cover contributes half a vote.

At least eight training events and eight independent events kept aside for checking are needed. Learned weights must predict more of those reserved choices correctly than the starting rule. A tie keeps the starting rule. A manual cover remains in place even when face information is unavailable. While a photo is held, the album keeps your choice but leaves that vote out when saving a new rule. Once all holds on the photo are lifted, the vote counts again the next time it learns.

### Applying event covers

If the chosen cover becomes hidden or held, the album shows a remaining photo. An empty event has no cover. The saved choice can reappear when that photo is visible again.

After a round the album checks events without a manual cover. A new picture must beat the current choice by more than 0.05. You can leave the page during the pass and return to see how many covers changed. Undo restores the previous automatic choice where nobody has since chosen a cover. Repeating the pass with unchanged evidence leaves the result alone.

## Backup and restore

Keep the private `privacy/` folder (when optional privacy screening is enabled) and `recognition-history/` folder beside the album database when moving to another computer. When the [separate history](people.md#restore-after-a-forget-request) contains later requests, recognition pauses until you reapply them or clear recognition data. If that folder is missing, the album warns that it can verify requests only through the backup date.

The restore rehearsal (`restore_check.py`) compares the sets of visible and hidden photos by SHA-256, and the counts of stacks, person answers, administrators and birthdays, before the restored album is opened to the family. Hidden photos stay hidden. See [Backup and restore](backup-and-restore.md).
