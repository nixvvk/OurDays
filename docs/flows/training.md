---
title: Training and post-import processing
summary: What the admin Training page does on main today (processing summary, short rounds, two administrators, closed private cards, independent hold reasons) and which parts of post-import processing are still to come.
type: flow
audience: [family, developer, agent]
sources: [album/dist/admin.html, album/dist/admin.js, album/hosting/training.py, album/hosting/processing.py, album/hosting/shared_edits.py, album/hosting/uploads.py, album/restore_check.py]
verified: 81fc4d6
---

# Training and post-import processing

The album screens uploads before publication. The Training page lets administrators answer short rounds, check progress and revisit earlier decisions. Opening the page does not answer any questions. The service can prepare the next round in the background.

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
```

## On main now

### Processing summary

The Training page opens with a summary of the latest uploads: photos ready in the album, files held for a decision, background work, optional improvements and technical failures. Failed background jobs can be queued again.

Five module cards follow:
- Documents and screenshots
- Private content
- Similar photos
- People
- Event covers

### Short rounds

- Opening a round only reads it (`GET /api/admin/training/<module>/round`). New imports and answers can make the next round available automatically. Ask for another with `POST /more`.
- A round has at most 10 cards. It offers **Later** and **Finish for today**, and keys `1–4` on a computer.
- Every answer carries the current revision and a retry key. If another administrator already answered the same card, the page shows who answered and what they chose, and moves on without counting it twice.
- **Back** undoes only your own last answer, and only while the round is open.
- Private cards (documents and private content) keep the image address in `data-src` and fetch nothing until the administrator taps **Show photo**.

### Independent hold reasons

A photo can be held for more than one reason at once: a manual hide, a privacy check, a document check, a series choice or an import. Choosing "Keep" on one check releases only that check's reason. If another reason still holds the photo, it stays hidden, and the reply says how many are still hidden. Only **Hidden photos** restores a photo everywhere. See [Hide, restore and delete](hide-restore-delete.md).

### Background queue

Background work uses a durable queue on the home server. A restore epoch makes sure that results from a worker started before a restore are rejected after it.

### Similar photos

A [series round](series.md#short-rounds) samples up to ten bursts. Choosing a cover leaves every other frame accessible. Only a separate, confirmed Hide action changes visibility. A background pass respects manual decisions. Undo skips groups changed since the pass.

### Checking filters

Administrators can review automatic holds in Hidden by filter. Returning a photo releases only that filter's hold. A filter must pass a separate verification before it can hide anything automatically. That check applies only to the tested population. New arrivals still pass through admission checks.

### Other faces

Review [recurring faces](people.md#review-other-faces) that appear at several events. A name applies only to the examples you select. Leave a group for later or bring it back if you change your mind.

### Automatic names

A blind check for [one person](people.md#turn-on-names-for-one-person) needs at least 100 independent answers and no mistakes. The administrator still chooses whether to turn it on. Removing a mistaken system name pauses that person. Library tags stay in place.

### Forget a person

[Preview the counts](people.md#forget-a-person) before confirming. The album remembers which face locations to exclude on later readings. Photos and names from the original library stay in the album. If a location can no longer be matched safely, the picture is left out of recognition.

### Event cover choices

When you pick a cover, the album remembers the options you saw. It can compare framing, family presence, light, contrast and position within the event alongside the earlier cues. Only the size of the largest clear face is used for framing. Earlier votes keep their original four measurements. An explicit stack cover contributes half a vote.

At least eight training events and eight independent events kept aside for checking are needed. Learned weights must predict more of those reserved choices correctly than the starting rule. A tie keeps the starting rule. A manual cover remains in place even when face information is unavailable. While a photo is held, the album keeps your choice but leaves that vote out when saving a new rule. Once all holds on the photo are lifted, the vote counts again the next time it learns.

### Applying event covers

After a round the album checks events without a manual cover. A new picture must beat the current choice by more than 0.05. You can leave the page during the pass and return to see how many covers changed. Undo restores the previous automatic choice where nobody has since chosen a cover. Repeating the pass with unchanged evidence leaves the result alone.

## Backup and restore

Keep the private `privacy/` folder beside the album database when moving to another computer. When the [separate history](people.md#restore-after-a-forget-request) contains later requests, recognition pauses until you reapply them or clear recognition data. If that folder is missing, the album warns that it can verify requests only through the backup date.

The restore rehearsal (`restore_check.py`) compares the sets of visible and hidden photos by SHA-256, and the counts of stacks, person answers, administrators and birthdays, before the restored album is opened to the family. Hidden photos stay hidden. See [Backup and restore](backup-and-restore.md).
