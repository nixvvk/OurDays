---
title: Training and post-import processing
summary: How short admin rounds teach the home album's five rules (documents, private content, similar photos, people, and event covers), how independent hold reasons and statistical audits guard automatic actions, and how every run can be undone or restored.
type: flow
audience: [family, developer, agent]
sources: [album/dist/admin.html, album/dist/admin.js, album/hosting/shared_edits.py, album/hosting/uploads.py, album/restore_check.py]
verified: cff8d0b
---

# Training and post-import processing

After a family imports photos, the album checks new uploads right away so ordinary memories appear in the album while held files wait safely for an administrator. Optional short training rounds then teach the home server the family's own rules across five modules—always on the home server, always reversible, and never publishing a private photo on its own.

> [!NOTE]
> Post-import training rolls out across stages on `main`. On installations before the Training API is enabled, the existing admin sections ("Sort imports", "Privacy check", "Similar photos", "Confirm people", "Event covers") continue to work without change.

## Who and goal

- A signed-in **administrator** who wants the album to separate documents, screenshots, private photos, bursts, faces and event covers accurately for their own household without spending hours sorting one by one.
- Two **administrators** who may work at the same time from phones or computers without overwriting each other's decisions.

## Core rules

Every training module and automatic run obeys nine product guarantees:

1. **Home only.** All models, scores, face prints and decisions stay on the family's home server. Nothing is sent to external services.
2. **The person's word wins.** A manual decision (keep, hide, name, cover, stack choice) is never overwritten by a later automatic run.
3. **Everything can be undone.** Every automatic run records object-level before/after journal entries, can be undone without clobbering newer edits, and older rule versions can be restored.
4. **Nothing original is lost.** Hiding or collapsing never deletes an original file.
5. **Who decided is recorded.** Every round answer, manual correction and run carries who decided, when, and which rule version applied.
6. **Independent hold reasons.** A photo can be held for more than one reason (for example, a manual hide, a privacy check, and a document filter). Removing one reason never exposes a photo that is still held for another reason; only **Hidden photos** restores globally.
7. **Hidden stays hidden.** Held and hidden photos never appear in the album, TV, year counts, map, covers, stacks, thumbnails, downloads or print sets.
8. **Face prints stay apart.** Face embeddings and filter scores stay in separate private stores on the server, never in public album JSON.
9. **Models are pinned.** Local screening and recognition models use pinned versions; missing models or missing OCR never silently mark a check as clean.

## Flow overview

```mermaid
flowchart LR
    A["1. Upload / Import"] --> B["2. Admission check (privacy & documents first)"]
    B --> C["3. Ready photos appear in album"]
    B --> D["4. Held photos wait in closed queue"]
    C --> E["5. Background scoring (filters, faces, series, covers)"]
    E --> F["6. Short Training rounds (up to 10 cards)"]
    F --> G["7. Reversible rule run + Run history"]
    G --> H["8. Independent statistical audit before any auto-action"]
    H --> I["9. Explicit admin opt-in or manual Undo / Return"]
```

## Five modules

| Module | What rounds teach | What stays manual or guarded | Undo and return |
| --- | --- | --- | --- |
| **Documents and screenshots** | Separates papers, receipts, chats and phone screenshots from ordinary photos; works with or without local OCR (and says so when OCR is absent). | Private cards stay closed until **Show photo** (zero bytes fetched beforehand). Always starts as suggestions only; auto-hide requires a completed audit (about 60 checks, upper error bound near 5%). Returning a photo from **Hidden by filter** pauses auto-hide for this module. | **Back** inside a round; **This is an ordinary photo** in **Hidden by filter**; **Undo this run** in Run history. |
| **Private content** | Tunes local sensitivity thresholds per zone within safe bounds without learning from guesses. | Cards stay closed until **Show photo** and reset to closed on every new card. Doubtful uploads never publish on a timer. Auto-hide requires its own completed audit (about 60 checks, upper bound near 5%) and pauses immediately on any return. | **Back** inside a round; **Return to the family album** in **Hidden by filter**; **Undo this run** in Run history. |
| **Similar photos** | Teaches which burst/series frames belong together in one expandable stack. | **Confirming collapses extra frames into a stack without hiding anything.** Hiding extra frames is a separate explicit action that always asks confirmation. | **Back** inside a round; **Undo this run** opens stacks again without deleting files. |
| **People** | Confirms uncertain face suggestions, sorts **Other faces** groups (ordered by photo count), and forgets non-relatives by stable face ID. | Automatic naming is **off by default** and turns on per person only after an independent audit passes (100 checked, upper error bound near 3%). One **Remove name** click on a system-named face pauses auto-name for that person immediately. | **Back** inside a round; **Remove name** on **Set by the system** tags; **Undo this run** in Run history. |
| **Event covers** | Learns which frame best introduces an event (people, Family group share, framing, sharpness, brightness/contrast, position in event) while keeping earlier cover votes. | Manually chosen event covers are never overwritten. Automatic runs only change a cover when the margin is clear, and report **Covers changed: N**. | **Back** inside a round; **Undo this run** restores previous covers; **Restore previous rule** returns to an earlier rule version. |

## Short rounds and two administrators

- **First screen after an upload:** shows ready photos separately from held files waiting for a decision, background work, optional improvements and technical failures, so the family can open the album immediately.
- **No endless queues:** each round opens at most 10 cards with **Later** and **Finish for today** buttons, plus keyboard hotkeys (`1–4`) on desktop.
- **Read-only GET:** opening a round only reads the current open round; starting another round is always an explicit action (`POST /more`).
- **Two administrators at once:** every answer sends the current revision and an idempotent retry key. If another administrator already answered the same card, the page displays who answered and what they chose, then moves to the next card without double-counting.
- **Closed private images:** on phones and computers, closed cards (documents and private content, and the **Hidden by filter** list) hold their URL in `data-src` and fetch zero image bytes until the administrator taps **Show photo**.

## Honest statistical audit before automatic actions

Training rounds adjust a rule; permission to act without asking first is checked separately on a fresh random sample of candidates that were never used to train the rule:

- **"Not sure"** never counts as a pass.
- Until the full sample is checked, the card reads **not enough data yet** and never unlocks automatic actions early.
- Once complete, the card reports the exact checked count, candidate total, errors found, and one-sided 95% upper error bound alongside the target (for example: `Checked 100 of 1000, no errors · upper bound 2.8% (target 3.0%)`).
- Any confirmed error—such as returning a photo from **Hidden by filter** or removing a **Set by the system** name—pauses automatic action for that module or person right away and reverts to suggestions only.
- A new rule version, including **Restore previous rule**, starts unverified: it needs its own check before it may act without asking.
- Answers given during a check never change the rule being checked.

## Backup, restore and interruption safety

- Background scoring and runs use a durable queue on the home server with a restore epoch so a restarted server resumes safely and a restored backup rejects stale worker results.
- Backups include active holds, training decisions, rule versions and queue checkpoints while excluding heavy model weights and caches.
- During a restore rehearsal (`restore_check.py`), hidden photos stay hidden and active decisions match their checksums before the restored album is opened to the family. See [Backup and restore](backup-and-restore.md).
- Requests to forget a person are kept outside the files a restore replaces. If an older backup is restored after later Forget requests, recognition stays off and automatic naming is paused until an administrator chooses **Apply the later Forgets again** or **Clear recognition data**. If the computer has no newer record, the backup's own copy is used and Backup status says that Forget requests made after the backup date are not in it.
