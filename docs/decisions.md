---
title: Decisions
summary: The design decisions that shape Our Days, why they were made and what follows from them.
type: overview
audience: [developer, agent]
sources: [album/CHANGELOG.md, album/AGENTS.md, album/IMPORT.md, AGENTS.md]
verified: d75e9ee
---

# Decisions

Each entry is a decision that is in force. Change one only with a pull request that says why, and update this page in the same change. The detailed record of every change is the [change record](../album/CHANGELOG.md).

## D1. The album stays on the home network

**Because** family photos are private and a household cannot run a secure public service. **So** there is no cloud part, no relay and no account with a provider. Watching from outside the home is not supported.

## D2. Everyday use needs no sign-in, irreversible steps do

**Because** a grandparent with a remote cannot type a password, and a person who sends photos should not need an account. **So** everyone at home is trusted to look, send, correct event details, hide a photo and remove an event. Seeing hidden photos, bringing anything back, deleting for good, settings and backups need an administrator.

## D3. The import apps choose, the album checks

**Because** only the sender may decide what leaves their library, and only the album knows what it already has. **So** people rules run on the sender's computer and excluded photos are never mentioned to the album. Duplicate, document and privacy checks run in the album.

## D4. Originals are kept and never served

**Because** a family wants full quality later, and originals carry locations. **So** pages get smaller copies, and downloads are made from the original with descriptive data removed.

## D5. Edits are stored apart from photos

**Because** imports and corrections happen in any order. **So** an import cannot overwrite a title, a split or a hidden photo, and steps can be taken back.

## D6. The album suggests, a person decides

**Because** picture models make mistakes, and a wrong name or a lost photo costs trust. **So** doubtful photos wait for a parent, and automatic actions stay behind independent verification and explicit opt-in: a document or privacy filter stays off by default even after passing a blind verification check (`60+` checked photos, `0` errors, upper error bound `<= 5%`) on its tested population until an administrator switches **Turn on auto-hide** on that filter's card (cleared by switching off, a confirmed error, a rule change, or a backup restore; a temporary reader outage pauses holds and blocks enabling while keeping the stored switch for the same reader); automatic face naming stays off by default until a person passes a separate `100+`-photo blind check (`0` errors, upper error bound `<= 3%`) and an administrator explicitly switches that person on (one confirmed mistake pauses that person and hides their system names from family views immediately); automatic cover passes never overwrite a manual choice. Every automatic hold, series pass, cover change or system name is reversible.

## D7. Series and cover rules learn locally and fall back to the starter rule

**Because** families differ on how many near-identical shots they want visible and which covers they prefer, yet a learned rule must never make choices worse. **So** series grouping starts from a deterministic starter rule (favouring sharpness, covers, favourites and captioned photos) and learns local thresholds from short five-width rounds and deliberate stack or cover corrections; cover scoring likewise learns from versioned cover comparisons (plus half-weight stack covers) and applies an automatic cover only when it beats the current choice by more than `0.05` on an event without a manual cover. In both modules a learned rule replaces the starter only when it beats the starter on held-out independent events; a tie keeps the starter. See [series](flows/series.md) and [training](flows/training.md).

## D8. Home photos do not join a trip

**Because** a traveller also receives pictures from home on the same days. **So** place decides, not the date alone. See [events and trips](flows/events-and-trips.md).

## D9. English is the source, Ukrainian is generated

**Because** two hand-written versions drift apart. **So** pages are written in English and the Ukrainian copies are built from them. A text without a translation stays English on the Ukrainian page; the build does not stop for it. See [album/locales](../album/locales/README.md).

## D10. Few dependencies

**Because** a family's computer must keep running the album for years. **So** the service uses the Python standard library with two packages, the pages use no framework, and everything heavier is optional.

## D11. Python 3.12 or newer

**Because** it is what current long-term Linux servers ship. **So** 3.12 and the newest version are tested.

## D12. Nothing is public before a family has tested it

**Because** the first failure must not happen with someone else's photos. **So** no tag, release or invitation happens before the maintainer has tested `main` and agreed. See [the release checklist](Preview-3.md).

## D13. After the first import the album works by itself

**Because** a family gives its named library once and expects the album to know it from then on. **So** the album learns the faces from that import, the checks for private photos and documents come with limits that work from the first photo, and Sort imports holds only real doubts. This narrows D6: a person decides what is uncertain, and can take back what the album did. This is [the main user scenario](plans/self-running-album.md), with its steps and its test.
