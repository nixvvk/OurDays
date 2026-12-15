---
title: Training and post-import processing
summary: What the admin Training page does on main today (processing summary, short read-only rounds, two administrators, closed private cards, independent hold reasons) and which parts of post-import processing are still to come.
type: flow
audience: [family, developer, agent]
sources: [album/dist/admin.html, album/dist/admin.js, album/hosting/training.py, album/hosting/processing.py, album/hosting/shared_edits.py, album/hosting/uploads.py, album/restore_check.py]
verified: cff8d0b
---

# Training and post-import processing

After a family imports photos, the album checks new uploads right away. Ordinary memories appear in the album, and held files wait for an administrator. The Training page on the admin page is where the home server will learn the family's own rules in short rounds. This page says what works on `main` now and what is still being built.

> [!NOTE]
> On `main` the Training page, its rounds and the safety rules below are in place, but no module produces questions yet and no rule is learned or applied. The existing sections ("Sort imports", "Privacy check", "Similar photos", "Confirm people", "Event covers") keep working as before.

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

- Opening a round only reads it (`GET /api/admin/training/<module>/round`). Starting another round is always an explicit action (`POST /more`).
- A round has at most 10 cards. It offers **Later** and **Finish for today**, and keys `1–4` on a computer.
- Every answer carries the current revision and a retry key. If another administrator already answered the same card, the page shows who answered and what they chose, and moves on without counting it twice.
- **Back** undoes only your own last answer, and only while the round is open.
- Private cards (documents and private content) keep the image address in `data-src` and fetch nothing until the administrator taps **Show photo**.

### Independent hold reasons

A photo can be held for more than one reason at once: a manual hide, a privacy check, a document check, a series choice or an import. Choosing "Keep" on one check releases only that check's reason. If another reason still holds the photo, it stays hidden, and the reply says how many are still hidden. Only **Hidden photos** restores a photo everywhere. See [Hide, restore and delete](hide-restore-delete.md).

### Background queue

Background work uses a durable queue on the home server. A restore epoch makes sure that results from a worker started before a restore are rejected after it.

## Coming later (not on main yet)

These parts are planned and being built. None of them acts on `main` yet.

- **Module questions and learned rules.** Rounds will come from each module's own scores, and answers will tune the module's rule.
- **Runs that can be undone.** Each run will keep a journal, so it can be undone without overwriting later edits by a person. An earlier rule version can be restored, and a restored version must be checked again before it may act.
- **An honest check before anything happens automatically.** A module may hide, or name a person, without asking only after a fresh random sample passes:
  - the one-sided 95% upper error bound must be at most 5% for filters and 3% for names;
  - "Not sure" never counts as a pass;
  - answers given during the check do not change the rule being checked;
  - a confirmed error pauses the automatic action at once.
- **Hidden by filter.** A list of photos hidden by the document or private-content filter. Private items stay closed until Show. Returning a photo releases only that filter's hold and pauses its automatic hiding.
- **Similar photos as stacks.** Confirming a series will collapse the extra frames into a stack, and hiding them will stay a separate, confirmed action.
- **People.** Planned: an **Other faces** list, a per-person automatic naming switch that is off until that person's check passes, **Set by the system** names with **Remove name**, and **Forget** for people who are not relatives.
- **Event covers.** Cover rounds that keep earlier votes and never overwrite a cover chosen by hand.
- **Older backups and Forget.** Forget requests will be kept outside the files a restore replaces. Restoring an older backup will then pause recognition until an administrator applies the later Forget requests again or clears recognition data.

## Backup and restore

The restore rehearsal (`restore_check.py`) compares the sets of visible and hidden photos by SHA-256, and the counts of stacks, person answers, administrators and birthdays, before the restored album is opened to the family. Hidden photos stay hidden. See [Backup and restore](backup-and-restore.md).
