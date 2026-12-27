---
title: "The main user scenario: a new family tries the album"
summary: The scenario that matters most. What a new family goes through and how it should feel, from the first import to an album that works by itself, which of the three checks learn at home and which come ready, and how a test album proves it before a release.
type: reference
audience: [developer, agent]
sources: [album/recognition/library_exam.py, album/recognition/look.py, album/hosting/library_names.py, album/hosting/own_adds.py, album/hosting/screening.py, album/hosting/privacy_rounds.py, album/hosting/privacy_limits.py, album/hosting/document_scores.py]
verified: ea555758
---

# The main user scenario: a new family tries the album

**Partly built.** The album learns faces from library names and adds photos by itself under strict conditions. The ready-made limits for private photos and documents, and the test described below, are not finished.

This is the main user scenario of the product (maintainer, 27 December 2026): somebody has decided to try the album and should have a pleasant and clear experience. Every change to setup, imports, recognition or Sort imports is judged by it.

## What a family does

1. **One person installs the album and imports the whole library**, usually for all years, from Apple Photos or Google Photos. Most faces already have names there. Sometimes a second person, such as the partner, does the same.
2. **The album learns from that alone.** One or two such imports are enough to know the faces of the family. If there is too little to learn from, the album says so and says what is missing.
3. **Every later import runs by itself.** It may include photos without names. What the album is sure about goes where it belongs without a question.
4. **Sort imports holds only what is really uncertain.** A person looks at doubts, not at work the album could have done.

## How it should feel

- **Clear at every step.** The person always knows what the album is doing, how long it may take and what comes next. A long wait has a bar and can go on without them.
- **Something to enjoy early.** The first photos and events can be looked at while the rest is still being imported.
- **Few questions, and only necessary ones.** Each says why it is asked. Nobody confirms what they have just chosen.
- **Nothing twice.** A stop, a new photo in the library or a restart never costs the person their choices.
- **Every photo is accounted for.** What was added, what waits and why is said in plain words. Nothing looks as if it had disappeared.
- **Mistakes are easy to undo,** so that the album may dare to do things by itself.

## What learns where

| Check | Comes with the album | Learns at home |
|---|---|---|
| Faces of the family | The reader and fixed limits | Yes, from the names of the first import. It can only learn at home: no other family has these faces |
| Private photos | The reader and limits that work from the first photo | Fine tuning, from the answers of an administrator |
| Documents and screenshots | The reader and limits that work from the first photo | Fine tuning, from the answers of an administrator |

A new family must not have to train the last two before they are useful. For private photos that means: exposed genitals are held back, and swimwear passes. For documents: papers, cards and screenshots are held back, and ordinary photos and old prints pass.

**Only limits are shipped.** They are a few numbers that the maintainer has approved. No photo, face data, name, or model trained on a family's pictures ever leaves the computer it is on. Limits found with one family are also measured on open sets of pictures before they are shipped, because one family is not every family.

## What "sure" means

- Each person passes the album's own test before the album uses the name by itself: at most 2 of 100 names may be wrong.
- A name that the album gave has a mark and is taken back with one click. The album never learns from its own names.
- One sure person of the family is enough. A face that the album does not know does not hold the photo back.
- Somebody the family wants to keep out is left out by the app before sending, however sure the rest is. This works when the photo library or the album recognises them.
- A photo that a check holds back never goes into the album by itself.

## The test before a release

A separate test album on a private computer, with a real family library and its owner's consent. The import runs through the app, as a person does it.

| Step | What is done | What is measured |
|---|---|---|
| 0. The way there | A person who does not know the album sets it up and connects the app, with only the guides | Where they stop, ask or wait without knowing why |
| 1. First import | A new, empty album. The whole library, with the people named in it. Everybody named there is family or a relative | Time, photos in the album, photos waiting and why |
| 2. Faces | Names on a part of the photos are hidden from the album, which then has to find them | Same name as in the library, wrong name, no name, for each person and for children apart |
| 3. Private photos | All photos go through the check. A second, stronger model on the same computer judges a sample from both sides of the limit | Held without need, for example swimwear. Missed exposure |
| 4. Documents | The same way | Held without need, for example old prints. Missed papers |
| 5. Limits | New limits are set on one part of the photos and measured on another | The numbers of steps 3 and 4, before and after |
| 6. Second import | The library again, now including photos without names | Placed by itself and right, placed and wrong, waiting for a person, and the reason for each wait |

The second model is a judge, not the truth. A sample that the owner has answered shows first how often the judge is right.

**The result is good when** the photos that wait in step 6 are doubts, and none of them waits only because of a rule that a person would not understand. The target for their number is set by the maintainer after the first measurement. The person can say at every step what is going on.

## Privacy of the test

- The pictures, names, faces, dates and counts stay on that computer. They are never put into the repository, an issue, a message or a cloud service.
- Photos marked as private are opened only by the model on that computer and by their owner. No agent and no person of the project looks at them.
- The test album answers only the computer it runs on, and is deleted when its owner says so.
- A report outside that computer names limits and shares in percent, only with the owner's word.

## Open

- The limit for a private scene learns only in a family that also hides such photos. A family that never does keeps the shipped 0.40, so that number has to be right for swimwear.
- How much the album needs before it says "I know your family", and what it says when that is not enough.
