---
title: People flow
summary: How a name in a photo library becomes a confirmed name in the album, through import tags, suggestions, confirm, reject, "Find a relative" and undo, and which source of a name wins.
type: flow
audience: [family, developer, agent]
sources: [album/hosting/family_rules.py, album/hosting/library_names.py, album/hosting/own_adds.py, album/hosting/people_input.py, album/hosting/people_worker.py, album/hosting/shared_edits.py, album/hosting/uploads.py, album/recognition/README.md, album/recognition/indexer.py, album/IMPORT.md, album/dist/admin.html, album/dist/admin.js, album/dist/family-filter.js, album/test_admin_people.py, album/test_admin_naming.py]
verified: f4e97d8
---

# People flow

A photo gets a person's name in four ways: from the photo library's own tags, from the person who imports or uploads it, by an administrator's explicit confirmation of a face, or by an administrator tagging an upload by hand. The [recognition worker](../parts/recognition.md) can also propose missing names. A system name requires per-person consent and an independent accuracy test.

## Who and goal

An administrator who wants the family filter ("Anna", "Leo") to find more photos than the library tags alone, without trusting a machine to name anyone.

## Before you start

- The family list exists in "Family" on the admin page. Each member has a name in the album's main language and "photo-library names" (aliases): the names the family's photo apps use for that person, for example "Hanna" for Anna. Two members cannot share an alias.
- For suggestions: the optional index is built (`recognition.build_index`) and the album was restarted. Without an index the People tools stay hidden. See [recognition worker](../parts/recognition.md).
- Pets are family members of kind `pet`. Choose one under **Pets** when confirming a group. Pet examples only inform pet suggestions. The reader can miss animals. Each pet name needs manual confirmation.
- Optional: a birth year or full date per person ("Family" page). Photos taken before it never get that person suggested.

## Private input for the second reader

An explicit import without labels also lets the local reader consider private waiting photos after screening. They are marked in **Confirm people**. Confirming a name can add the photo to the album. Skip the question to leave the photo in **Sort imports**. Without a local reader, identify it there by hand.

The service prepares a separate snapshot of visible photos and saved decisions. A confirmation, dismissal or refusal is tied to a saved face position on a particular revision of a photo. When that position cannot be placed, the photo is withheld from planning. Replacing the file invalidates its old positions until they can be placed again. Later and Reopen leave a face eligible. A refusal still applies after reopening. A later confirmation of that same person supersedes the refusal until undone. Conflicting confirmations, or a dismissal and a confirmation on the same position, withhold the photo and count separately from missing positions. Favourites alone do not change the snapshot.

Birth dates limit eligibility without sending dates of birth to the reader. A shared alias, an unknown label or a pet label cannot turn a group photo into a single-person example. Building the snapshot leaves the working index, names and manual decisions untouched.

The service queues optional background reads outside album requests. The reader runs in a separate process and receives a temporary list of new or changed files. Every result must match its requested photo, revision and model. The service validates dimensions, positions and face prints before updating the private cache in a single transaction. An incomplete batch or reader failure leaves the last good readings in place. A native image processing error gets at most three attempts on the same revision. An unreadable image has no faces or dimensions in the cache. It is retried when its revision changes. The worker exits when its parent closes the pipe. A later update checks for leftover private scratch files older than 15 minutes. The original index stays separate.

The planner can reuse the readings after a correction to a name, event or date. It compares new queries with the updated examples and drops cache entries that no longer belong to the plan. Each saved decision must appear exactly once, either on its original photo at the position returned by the reader or explicitly marked unplaced. A conflicting result stops the update. The service rechecks the readings after planning. Birth dates restrict who can be suggested before a round is filled. A plan returns suggestions for review and cannot publish names.

A completed review index has its own file. Album edits, uploaded events, visibility changes and revised face links invalidate old suggestions. A refreshed queue can show an unnamed group while it waits for the current plan. Adding a favourite alone leaves the suggestions intact. The queue checks it before starting a database write and switches the pointer only if the underlying decisions are current. Readers already in progress finish on the earlier file. If the new file is incomplete or linked elsewhere, the last working index remains available. The original index stays in place for rollback.

### Optional background updates

With administrator approval, the upload service can run the separate reader on visible pictures. Configure the two absolute paths in the [recognition guide](../../album/recognition/README.md) and restart. Without these settings the service uses the original index. A change to a birthday, name or decision can trigger a new plan without reading unchanged photos. A changed input cancels a stale result. The next fresh plan removes cached readings for photos no longer visible. Permanent deletion clears those readings and the rollback index entry. Retired indexes awaiting cleanup are cleared one file at a time. If a change arrives while the reader is planning cleanup, it leaves the cache for the next update.

### Checking agreement with library labels

When the background reader is enabled, one clear face with one unambiguous label can serve as an example. Related photos, stacks and events stay together when the worker splits the data. It selects a household rule on validation examples and compares it against the starter on separate evidence. It can also test a personal rule against the one already selected. A switch requires at least 100 independent accepted checks, more correct answers or fewer errors, and no increase in wrong answers or false matches in the missing-person check. A tie keeps the existing rule.

The dashboard reports whether a background reader is set up. An album can still have an older index when this reader is off. The administrator sees counts of checked predictions and disagreements. Each group of related pictures contributes at most one check per proposed person. The labels can themselves be wrong. With no checks the rate is unknown. Automatic naming stays off unless an administrator separately verifies and enables it.

### Recurring faces

An unfamiliar face can belong to a person who appears in many events, even when someone else in the same picture is already named. The reader counts the whole group. Six examples are enough to illustrate it. It keeps people who appear together separate, and a weak resemblance cannot join two groups by itself. A face outside a dense group needs support from at least three different events. A single event never qualifies.

### Review other faces

Open **Other faces** to look for someone who is missing from the family list. The most frequently photographed groups appear first. Compare the years, companions and up to six examples. Select only the faces you recognise. Choose an existing person or add someone new. A new person starts under Relatives unless you choose another group.

The album names only the examples you selected. Use the one-person review to check more. **Later** and **Not a relative** take a group out of the list. You can return it from the corresponding list. After undo, confirming the same face again reuses its saved position. If the pictures or decisions change while you are reviewing, reload before submitting again.

### Qualification for automatic names

A blind check applies to one person, one rule and a fixed set of eligible faces. It needs at least 100 answers and a one-sided 95% upper error bound of 1% or less. A wrong or unsure answer prevents a pass. The result appears after the whole sample has been answered. Select **Apply this name automatically if the check passes** before starting to apply that name to the eligible photos in the checked set on success. You can cancel this permission during the check. Otherwise enable the name yourself after a pass. These checks are separate from training. For example, 1,000 candidates need 238 definite, correct answers. Follow-up checks prefer pictures outside the sample. Rejecting a system name during a repeat check removes that name immediately. The check still runs to the end of its fixed sample. A later arrival or a changed face needs separate evidence.

### Choosing independent examples

The check skips scenes used for learning. It takes at most one face per person across events connected by stacks or copies. A child needs a confirmed example within two years. A confirmation dated before the person’s birth cannot serve as that example. Without a birthday, only years with a confirmed example qualify. Uncertain dates and ambiguous age boundaries go to review. A change to the model, examples or relevant birthday invalidates the old permission.

### Turn on names for one person

An administrator opens **Check accuracy and automatic naming** in personal rounds or **Automatic naming** in Training. Answer up to ten at a time. You can come back later. If you opted in, a pass applies this name automatically. Otherwise you can enable it yourself. You can turn the switch off again. When you switch it off, a check pauses or the rule loses permission, its automatic names disappear from family views on refresh. Administrators can still review them. Enabling the same qualified rule again restores eligible names. Library tags and names you confirmed stay visible. The administrator list distinguishes names added by the system. Removing one preserves the original library tags and records the refusal at the same face position. Losing the checked rule turns the switch off.

Check up to five randomly selected additions after a pass. One confirmed mistake pauses automatic naming for this person. An unavailable item during qualification cannot be replaced with an easier case.

### Names the album has learned from the photo library

An import from Apple Photos or Google Photos brings names. The album tests itself on them each time it builds the index: it hides each name, guesses it from other occasions and counts the errors. The whole family is tested together. It also asks whether it gives this person's name to other family members. The test itself says nothing about strangers. They were measured once, on a public set of about 5,700 people: none of them got a family name. Children outside the family, and relatives who are not in the album, were not measured. A person who passes needs no blind check. The album then names this person on **new photos that wait in Sort imports**. It never adds such names to photos that are in the album already.

A waiting photo goes into the album without a question only when all of this is true:

- it has a full capture date;
- at least one person of the family on it has a sure name from this test. If the sender asked for at least two people of the family, two have one, from this test, a blind check or your confirmation;
- nobody has a name on it twice, and everybody named on it was born by then;
- for a child under 16, the three photos that decided on the name are from about the same age: at most half the child's age away, and never more than two years. Without a birthday the limit is one year. With fewer than three such photos the child counts as a face without a name;
- nobody answered "No" or "Not sure" for it in a blind check, and it is not an open question in one;
- nobody rejected a name on it, and it does not look like a photo the album has.

All other photos keep waiting. **Other faces do not hold a photo back**, whether the album does not know them or cannot compare them. They stay without a name, and the album may ask about them later. So a photo of your family with strangers on it can go into the album. People you keep out in the import app are left out there, before anything is sent: by the names in the photo library, and by the album's search when a photo has no names. If the album does not recognise such a person, the photo can come in. **Back to Sort imports** takes it out again.

One wrong name pauses the person, and so does a "No" in a blind check. If automatic naming was off for a person before this test existed, it stays off. New names start again only when an administrator turns automatic naming on. If a later test fails, new names stop at once and the names on photos stay. They start again as soon as a later test passes. Somebody who already has permission keeps it when only the test of the whole family fails, as long as the album has enough evidence for this person alone. A new index can also end the permission of a passed blind check. The page then says that automatic naming is off, and an administrator turns it on again. A name that you accepted from a suggestion of the album is not used as an example or in the test.

**How many photos the test needs.** The family shares its evidence. Even without a single mistake the album needs about 150 events in which it recognised somebody, for all people together. Each person needs 10 of these events of their own, and at least two other people need 10 events with a clear photo. Many photos of one event count once. A photo of several people counts when each face on it has a name. Two people whom the album mixes up both wait, and nobody else has to wait because of them. **Automatic naming** says for each person who still waits what is missing: more photos of this person, more photos of the family, or the people it mixes up. More photos help.

**Children who look alike.** The album compares a child with everybody else in the family at every age. That only works when it knows the others. So it keeps asking about Leo on photos on which he is under 16, as long as it does not know Mia well enough: she was born at most three calendar years before or after him, and fewer than 10 events have a clear photo with her name. On photos on which both are at least 16 this does not count. Somebody in **Family** without a birthday may be a child too and counts in the same way. **Family** and **Automatic naming** say because of whom the album still asks. More photos with her name help, or a birthday, or a tick under **Who is grown-up?**. The album cannot know about a child who is not in **Family**, such as a friend or a cousin.

**Names that look like a mistake.** The library itself can be wrong. When a face with the name Ben looks like Anna and not at all like Ben, the album asks "Is this really Ben?" on the overview and under **Automatic naming**. "Yes" keeps the name, and the album counts this photo as its own mistake. After "No" the album no longer learns from the photo. The name in the photo library stays: change it there and import the photo again. If you are not sure, leave the question open.

**Birthdays help.** Without a birthday the album cannot know whether a person is a child, so it only compares photos taken within one year of each other. An adult with a birthday has no such limit. The page says so for each person without one, with a link to **Family**.

**The first time,** the overview says whom the album has learned, and no photo moves before an administrator has pressed **Got it**. This is asked once for the whole album. A person whom the album learns later is only announced there, with a link to the photos it added by itself. Each person is announced once. Photos that a blind check or your confirmation allows do not wait for this.

**After a restore** that still has to repeat a later Forget, the album shows none of these names and moves no photo until an administrator has chosen what to do.

### Videos the album adds by itself

The album adds a waiting video when all of this is true:

- the check of its pictures found nothing, it is not a document and not very small, and its date is a real one;
- at least one person of the family is surely recognised in it. With "At least two" in the import app, two are. The names must fit their age on that day, and nobody has rejected them for this video;
- automatic naming is on for these people, and **Got it** was pressed the first time, as for photos;
- nobody who must stay out is in it. An app that sends its list of people to keep out settles this. With somebody on that list, a video in which the album cannot rule this person out waits. For videos without a list, **Videos to check** asks once for each import. The answer counts for the imports in the question, not for one that arrives later.

The album asks itself all of this a second time at the moment when the video would appear. If somebody has taken a permission away or changed an answer in between, the video waits again.

Strangers do not hold a video back. A face that is very small, blurred or turned away cannot be compared, so it cannot hold a video back either. Watch such a video yourself when it matters.

Videos that wait already are looked at again when the album has learned more. It reads one video at a time, and only while no import is being checked.

### Photos and videos the album added by itself

**Sort imports** lists them under **Photos and videos the album added by itself**, newest first, with date, event and names. **Back to Sort imports** takes a photo out of the album again. A video goes back to **Videos to check** in the same way. It leaves its event, loses the names the album gave it and waits. The album never adds it by itself a second time, not even after you confirm a face on it. Only an administrator can add it.

When you say "This isn't Ben" on such a photo, it also goes back, even if another name on it is right. A person then looks at the whole photo. Automatic naming pauses for Ben, and the answer leads to the other photos the album added because of his name. They stay until you send them back. **Undo** gives the permission back, but the photo keeps waiting with the name filled in.

A photo that somebody has worked on since stays in the album: it was edited, dated, hidden, put into a series or got a confirmed face. So does the last photo of an event to which somebody gave a name, a place or notes, because the event would end with it. The page says so.

### Forget a person

Review the counts first. Confirming removes the person's examples, confirmations, system names and stored face prints. It leaves the original photos, birthdays and names supplied by the library in place. The service remembers the affected face locations so those examples cannot be learned again after a rebuild. It clears past rejections for those faces for this person only. A different photograph may still show this person as an unfamiliar face. If a reader is still writing an index, wait for it to finish, refresh the counts and confirm again.

### Restore after a forget request

Keep the separate private history with the album. While recovery is pending, face questions and their previews are unavailable. Completing recovery closes a restored face round so it cannot ask about a forgotten example. Other reviews keep their place. If a restored database predates a request to forget someone, recognition stays paused. Review the warning and either reapply outstanding requests or clear the recognition data. Reapplying also checks sole library examples from older indexes. Clearing removes stored rejection records and links between faces as well. Both choices keep the source pictures. A missing history file on another computer means the service cannot verify later requests. In this case recognition remains available. Check the original installation for any later requests before continuing your review.

## Which source of a name wins

A photo can carry a member's name from several places. The rules, in code order:

| Source | Where it lives | Priority |
|---|---|---|
| Tags from the photo library (first archive): `people` and `selections` on the photo | Album files | The baseline. Never rewritten or removed by People review. |
| Names sent by an import app or chosen on the upload page (`members`) | Stored as `people` on the photo when it is published (`UploadStore._publish`) | Same as library tags once published. |
| Names added later to uploaded photos by `POST /api/uploads/people` | `people` of the upload row. Only adds, never removes | Same as library tags. No administrator sign-in, home network only. |
| Names added by an approved import update | The original import operation | The album and recognition both skip a name if there is an exclusion or a decision other than confirmation for that member on that photo. Undoing that decision makes the approved name available again. |
| A confirmed face (`person_choice`, action `confirm`) | Album database | Overlaid at read time by `Store.confirmed_names`. Added only if the photo does not already carry that member under any alias. |
| A system assignment (person_system) | Album database | Added when the checked rule is enabled for this person. Library labels and manual answers take priority. |
| A suggestion | Index plus current decisions | Never a name. It is a question. |

Consequences:

- A confirmation never replaces or hides a library tag. It adds a name where there is none.
- Reopening a decision removes the added name. The original tag stays.
- Names are matched by `person_key`: Unicode NFC, trimmed, lower case.
- Where a face has both a library hint and an explicit answer, the explicit answer wins as an example for later suggestions. A rejected name cannot serve as library evidence for that face.
- A confirmed name uses the member's display name in the album's main language.

## Steps

### 1. A name enters from import

| Person does | System does |
|---|---|
| Adds family members with aliases ("Family"). | `Admin.save_members` checks names and aliases, stores them, and updates the upload checks of this album (`FamilyRules.use`). Refuses to drop a name that photos carry. |
| Runs an import app (see [import flow](import.md)). The app reads `GET /api/import/info` to match its own people to members. | Returns member ids, names, aliases and `kind`. |
| The app sends photos, then calls finish with `members` for each photo. | `UploadStore.import_finish` checks every id is a member (a photo needs at least one member or `pet: true`) and stores the names as `people`. |
| On the web upload page, uploads a file with IPTC keywords. | `metadata` keeps keywords that equal an alias. The page pre-ticks those members. The person can change them before publishing. |
| Opens "Sort imports" for a held photo. | The card shows the people the app named. The administrator picks the members when adding the photo (`POST /api/admin/held/add`). |

### 2. Suggestions appear

| Person does | System does |
|---|---|
| Builds or refreshes the index while the album is stopped. | `recognition.build_index` scans visible photos, chooses reference faces (one strong face, one tagged member, three events), and links look-alike faces. |
| Opens "Confirm people" and "Quick setup". | `PeopleReview.queue` builds cards: a suggested member and up to 12 faces, at most one per photo. |

A face gets a suggestion in two ways (`PeopleReview.queue`):

- **Library hint.** Three reference faces from three events agree on one member (score at least 0.30 at index time). Strength "sure" needs score at least 0.70 and a lead of at least 0.12. With a lead under 0.05 the name is still shown but gets quality 0, so Quick setup does not pick it (it needs quality of at least 0.40). A "sure" hint that only repeats a name the photo already carries is not asked about.
- **Confirmed neighbours.** Faces linked by similarity (score at least 0.5) to a face you confirmed. For each member, only the best link per event counts. The three best events are weighted 0.5, 0.3, 0.2. The winner needs a lead of 0.06 over the next member, else no name is suggested.

A suggestion is dropped if the name is already confirmed on that photo, was rejected for that face, is not a member, or the photo predates the member's birth date.

### 3. Confirm

| Person does | System does |
|---|---|
| Opens a card. Optionally opens a full photo to see the highlighted face. Unticks wrong faces. Chooses the name in the list. Presses "Confirm selected". | `POST /api/admin/people/decide` with `action: confirm`. Requires a member that exists, at most one face per photo, and that the photo does not already have that member confirmed. Saves the face position (`person_face`) and the choice in one transaction. |
| Continues. | The next queue uses the new example. No model is trained or downloaded. |

Quick setup limits (`PeopleReview.guide`): ten groups a round (`ROUND_SIZE`), three normal rounds (`NORMAL_ROUNDS`), five at most (`MAX_ROUNDS`). After 24 confirmed faces from 6 events, training focuses on uncertain matches. This is a question budget, not proof of accuracy. A person with fewer than 3 events gets "seed" cards first, then "missing" (photos not yet tagged with that name), then "era" (a new five-year period). An extra round is offered only if the last one added a name or covered at least three new person-and-event pairs.

### 4. Reject, postpone, "not a family member"

| Button | `action` | Effect |
|---|---|---|
| "None of these are …" (one face: "This isn’t …") | `reject` | Rules the suggested name out for every face of the card, stored in `person_exclusion`. The faces move to "Later" for naming. It needs the whole card and the card's own suggestion. A rejected name is never replaced by the runner-up. |
| "Review later" | `later` | Postpones. In Quick setup it uses up one question. |
| "Not a family member" | `dismiss` | A negative example. Similar faces are no longer suggested for anyone. No photo is removed. |
| "Return to review" (in "Reviewed" and "Later") | `reopen` | Puts a decision back to the queue. Removes the confirmed name from the photo. |

### 5. "Find a relative"

| Person does | System does |
|---|---|
| Opens "Find a relative". | Shows one tile per untouched unnamed group, 12 per page. Counts use distinct eligible photos and events before sampling. The most photos come first, ties favor more events and single photos come last. Use the page number to jump. The selected card shows a sample. Only the faces shown and ticked receive a name. |
| Opens a group, unticks faces that are not the same person. | |
| If the person is not in "Family": types a name in "New relative’s name" and presses "Add to family". | `POST /api/admin/people/relative` appends a member with a new code `person-<12 hex>`, the name in the main language and no aliases. Adding a name tags nothing. The page asks for confirmation first. |
| Chooses the name and presses "Confirm selected". | A confirmed human group counts once toward personal rounds. While suggestions update, the page waits and retries the read. No more questions can mean there are too few examples. Use **Check accuracy and automatic naming** for the selected person. In this view only `confirm`, `dismiss` and `later` are allowed. |
| Chooses a person under "Follow up on one person" and presses "Review matches". | Opens the `focus` view: short rounds for that one person. It confirms only that person. Rounds count with the family rounds, so the limit is five in total. |

### 6. Face checks (optional)

A separate blinded sample can be prepared with `recognition.prepare_checks --save`. The page then shows "Face checks": up to four rounds of ten. Buttons: "Yes, confirm", "No", "Not sure", "Choose a different person". Only "Yes" and "Choose a different person" add a name. Answers to random checks do not train suggestions while the draw is open. See [recognition worker](../parts/recognition.md).

## Diagram

```mermaid
stateDiagram-v2
    [*] --> Tagged: library or import tag
    [*] --> Face: index finds a face
    Face --> Suggested: hint or confirmed neighbours
    Suggested --> Confirmed: Confirm selected
    Suggested --> Ruled_out: None of these are
    Suggested --> Later: Review later
    Suggested --> Not_family: Not a family member
    Confirmed --> Face: Return to review or Undo
    Later --> Confirmed: Confirm selected
    Tagged --> [*]
    Confirmed --> Name_on_photo: shown by the album
```

## What can go wrong and what the person sees

| Problem | What happens |
|---|---|
| Someone else answered, or the index or album changed | HTTP 409. The page shows "This group changed. Refresh groups before confirming." Press "Refresh groups". |
| The same member already confirmed on that photo, or two selected faces are in one photo | 400 "Invalid name". Untick the extra face. |
| More than 12 faces, or a face that is not on the card | 400 or 409. Reload the card. |
| A face position cannot be saved (the picture file changed since indexing) | 409. Rebuild the index. |
| The suggested member is not in "Family" | No suggestion. Add the person first, in "Find a relative" or "Family". |
| Removing a member in "Family" who has confirmed faces | "This person has confirmed faces. Reopen their decisions first." |
| Removing a name that photos carry | Refused: "The name … is on N photos". |
| New photos are missing from review | They are not in the index yet. The page shows how many wait. With the optional worker, wait for the next update. With a standalone index, run the build again. |
| A real match is missing | The photo date may be before the member's birth date, or the date is wrong. |

## How to undo

- "Undo last decision" reverses the signed-in administrator's last batch (confirm, reject, later, dismiss) if it is still in force and in the same round. It restores the previous state of those faces and removes a rule-out made by that batch.
- "Return to review" in "Reviewed" or "Later" reopens one decision.
- To turn the whole feature off: stop the album, move the `.people.sqlite3` file out of the data folder, restart. Confirmations stay. Reopen them first if you want the names gone.
- Hiding a photo removes it from review. Deleting it for good also deletes its decisions and face records.

## Code and routes involved

- `PeopleReview` (`refresh`, `queue`, `guide`, `check_state`, `state`, `change`, `picture`) in `album/hosting/people_review.py`.
- `Store.confirmed_names`, `before_birth`, `birth_date`, `person_key`, `Admin.add_relative`, `Admin.save_members`, `Admin.inbox`.
- `UploadStore.import_finish`, `_publish`, `add_people`, `metadata` in `album/hosting/uploads.py`; `FamilyRules` in `album/hosting/family_rules.py`: which names mean which member.
- Routes: `GET /api/admin/people`, `POST /api/admin/people/decide`, `POST /api/admin/people/relative`, `GET /api/admin/people/{id}/crop`, `GET /api/admin/people/{id}/picture`, `GET /api/import/info`, `POST /api/import/batches/{id}/finish`, `POST /api/uploads/people`.
- Tests: `album/test_admin_people.py` `PeopleReviewTests`, `album/test_admin_naming.py`; `album/recognition/test_*.py`.
