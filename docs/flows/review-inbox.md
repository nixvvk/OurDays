---
title: Review the inbox
summary: How an administrator works through "Sort imports" and the other lists that wait on the admin page, and how to take each step back.
type: flow
audience: [family, developer, agent]
sources: [album/dist/admin.js, album/dist/admin.html, album/hosting/shared_edits.py, album/hosting/uploads.py, album/test_admin.py, album/test_admin_review.py, album/test_admin_inbox.py, album/test_uploads.py]
verified: a408428
---

# Review the inbox

The inbox is the set of lists on the admin page that wait for an administrator: held uploads ("Sort imports"), photos flagged by the privacy checks ("Privacy check"), faces to confirm, groups of similar photos, and a backup that failed. The administrator works through them in the order the overview suggests, and every step except the last kind can be undone.

## Who and goal

An administrator (a parent or the person who set the album up) wants every new photo either in the album with the right people, or kept out of it, without showing anything private to the family by mistake.

## Before you start

- You have signed in on the admin page, from the home network ([Admin page](../parts/admin-page.md)). At least one administrator account or the shared password exists.
- Photos came in through an import or the upload page ([Import](import.md)). Without any held upload the "Sort imports" list is empty.
- For private review cards and the "Privacy check" list, the privacy screening must be set up ([Privacy check](../parts/privacy-check.md)). For people, the face index must exist ([Recognition](../parts/recognition.md)). Both are optional.

## What waits, and why

| List | What is in it | Why it is there |
|---|---|---|
| "Sort imports" | Uploads that are not in the album yet | When an upload was checked it looked like a document or screenshot, or like a picture the album or an earlier upload already has, or (with screening set up) may be private. Nobody has decided yet. |
| "Privacy check" | Photos already in the album or hidden | A check proposed them as "Possible documents" or "Possibly intimate photos". |
| "Confirm people" | Groups of faces | The face index suggests a name. Only an administrator confirms it. |
| "Similar photos" | Uncertain groups of near-identical photos | The service could not tell whether the family keeps one frame or several. |
| "Event covers" | Close calls | Two covers scored almost the same. |
| "Backup" | A failed or stalled copy | The album could not write the copy. |

Held photos are not in the album. The album pages, the TV and downloads do not list them, and their picture files are served only to a signed-in administrator (`/api/admin/held-media/<id>/<size>`).

## Steps

1. **Person:** opens the admin page. **System:** shows "Overview" with the total of photos and events and one "Next step". The step is the first item that has something waiting, in this order: held uploads, privacy proposals, people, similar photos, backup. When nothing waits it says "All caught up".
2. **Person:** presses the suggestion button, for example "Review uploads". **System:** opens "Sort imports" and loads the first page of waiting photos, with counts for each group.
3. **Person:** clears the groups that need no thought.
   - "The same picture is already in the album: N" has "Set them aside". The service sets aside every held upload whose picture the album holds. Nothing in the album changes.
   - "Another frame of a moment the album shows: N" has "Add them behind their photos". The page sends the frame IDs it counted. The service rechecks them and puts each qualifying frame behind the album photo it repeats (within a minute of it), with that photo's people and place. The album still shows the same photo; the frame opens from the series sign. Asks first.
   - "Exact duplicates skipped" is a count only. There is nothing to decide.
4. **Person:** works through "Before adding a photo", the cards of the remaining uploads. For each card the person checks the picture, then:
   - gives the missing "Capture date" if the card asks for one,
   - marks who is in the photo with the name buttons ("Names from import" shows what the library said, when it matches a family member),
   - presses "Add to the album", or "Set aside" to keep it out.
   A card that says "Looks like a screenshot" or "Looks like a document" is never part of a group button. "Check the library names" means a name from the import matches nobody on the family list; fix it in "Family" ("Match library names").
   - In "Private review" the administrator sees thumbnails immediately. "Resume cleared imports" returns all eligible pictures across all pages after one confirmation. Flagged and unverified pictures stay private. "All waiting" shows the private thumbnails directly too.
5. **Person (optional):** uses the tabs to narrow the list ("Documents and screenshots", and when screening is set up "Private review" and "Needs details"), pages through 24, 48 or 96 cards, ticks several cards, marks the people for all of them at once and presses "Add selected" or "Set aside selected". Private photos can be ticked too, all of a page with "Select private photos", and set aside together. To add one, the person confirms it first.
6. **Person:** presses "Add to the album" or "Add selected". **System:** asks first, with the picture for a single photo, and for a private photo asks the person to confirm it was checked and is safe for everyone. After the person confirms, the service creates or picks the event, adds the photo with the named people, and shows "Added to the album" with the event title. A group of selected photos asks the person to confirm there are no documents or screenshots among them.
7. **Person:** presses "Set aside all waiting photos (N)" only when everything left is unwanted. **System:** asks first, sets aside every waiting upload on all pages, and leaves copies and frames where they are. The button is not offered when private photos wait.
8. **Person:** opens "Privacy check". **System:** lists proposals strongest first, a page of 120. For each photo the person presses "Hide from the album" or "Keep in the album" alone or after "Select all shown". Keeping a photo clears only this check. If another reason still hides it, an administrator can use Restore in Hidden photos to clear every reason. The proposal is closed for good with the decision. Private pictures are shown directly, because only an administrator can open this page.
9. **Person (if shown):** opens "Confirm people" or "Quick setup". **System:** shows groups of faces in short rounds. The person ticks the faces that are right, picks a name and presses "Confirm selected", or answers "None of these are …", "Review later" or "Not a family member". See [People](people.md).
10. **Person (if shown):** opens "Similar photos" and "Event covers". See [Series](series.md).
11. **Person:** checks "Backup" if the overview marks it. A failed copy shows its reason and the time of the last good copy.

```mermaid
flowchart TD
  A[Overview: next step] --> B[Sort imports]
  B --> C{Copy of an album photo?}
  C -->|yes| D[Set them aside]
  B --> E{Frame of a shown moment?}
  E -->|yes| F[Add behind its photo]
  B --> G[Remaining cards]
  G --> H[Name people, add date]
  H --> I[Add to the album]
  G --> J[Set aside]
  A --> K[Privacy check]
  K --> L[Hide or keep]
  A --> M[People, similar photos, covers, backup]
  D --> N[Undo this step]
  F --> N
  I --> N
  J --> N
```

## What can go wrong and what the person sees

| Situation | What the person sees |
|---|---|
| The session ended | "Your session has ended. Please sign in again." The page returns to sign-in and closes any open question. |
| Another administrator already decided | "These photos are no longer waiting. Refresh the page." or the page reloads the list. |
| A held photo has no date | "Add dates on the upload page first." in the selection bar, and "Add to the album" stays off until a date is given. |
| No person is marked | The add buttons stay off; "Still need people · N" shows. |
| The page changed under the person | "The album changed. Check the current choices again." (covers) or the series list reloads. |
| The sort list is not available on this installation | The "Sort imports" section is hidden; the overview says "Not available" where a count is missing. |
| An upload was deleted for good earlier | It does not wait here. A later upload of the same picture is refused: "This photo was deleted from the album for good and cannot be added again". |

## How to undo

| Step | Undo |
|---|---|
| Copies set aside, frames added, photos added, photos set aside, set aside all | "Undo this step" under the list. It takes back the last step only: the photos wait again, or the added photos leave the album and wait again. A frame an administrator hid since then stays hidden. The message "This step can no longer be undone" means something changed since. |
| Privacy check: hide | "Hidden photos and videos", "Return to album". The proposal does not reopen. |
| Privacy check: keep | Hide the photo again in the event window or in "Similar photos". The proposal does not reopen. |
| Confirm people | "Undo last decision" (your last one), or "Return to review" for faces set aside. |
| Group of similar photos | "Undo last decision" in the review, or "Undo the last automatic run" for grouping. |
| Cover | "Undo last choice". |
| Backup folder | Change or clear it. |

Setting aside erases nothing: the photo files stay on the server. Only "Delete for good" in "Hidden photos and videos" removes files, and it cannot be undone ([Hide, restore and delete](hide-restore-delete.md)).

## Code and routes involved

| Step | Route | Code |
|---|---|---|
| Overview counts | `GET /api/admin/inbox`, `/api/admin/session` | `Admin.inbox` |
| Load held list | `GET /api/admin/held` | `Admin.held_list`, `UploadStore.held` |
| Set aside, add frames | `POST /api/admin/held/decide` | `Admin.held_decide`, `held_dismiss`, `held_add_behind` |
| Add one | `POST /api/admin/held/add` | `Admin.held_add`, `UploadStore.held_add` |
| Add many | `POST /api/admin/held/add-many` | `Admin.held_add_many` |
| Undo | `POST /api/admin/held/undo` | `Admin.held_undo`, `UploadStore.held_return` |
| Privacy proposals | `GET /api/admin/review`, `POST /api/admin/review/decide` | `Admin.review`, `review_decide` |
| Private picture | `GET /api/admin/held-media/<id>/<size>` | `UploadStore.upload_media(admin=True)` |
| Page logic | n/a | `album/dist/admin.js`: `loadHeld`, `renderHeld`, `heldStep`, `addHeldSelection`, `decideReview` |

Right after an import the service already settles plain repeats the same way as the two group buttons: copies are set aside and frames are added behind their photo. Anything that looks like a document and anything unsure waits here. That step shows as the "last step" and can be undone. See [Import](import.md).

All routes are listed in the [HTTP API reference](../reference/http-api.md).
