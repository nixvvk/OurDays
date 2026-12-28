---
title: Hide, restore and delete
summary: What happens, and who may do it, when a photo is hidden, an event is removed, either is restored, or a photo is deleted for good, including what it does to files, series, covers, the TV and later imports.
type: flow
audience: [family, developer, agent]
sources: [album/hosting/shared_edits.py, album/hosting/uploads.py, album/dist/app.js, album/dist/admin.js, album/dist/tv.js, album/dist/album-core.js, album/test_admin.py, album/test_admin_review.py, album/test_shared_edits.py, album/test_tv.cjs]
verified: cc7e665
---

# Hide, restore and delete

Anyone who can reach the album can hide a photo or remove an event. Only a signed-in administrator can bring them back or delete a photo for good. Hiding and removing change what is shown and keep every file. Deleting for good erases an uploaded photo's files; an archive photo can only be hidden for good.

## Who and goal

- A family member who sees a photo or an event that should not be there, and wants it gone from all devices at once.
- An administrator who wants to bring it back, or to make sure a photo is gone for good.

## Before you start

- To hide or remove: the album page must have reached the service (the "Edit" button is shown).
- To restore or delete: sign in on the [admin page](../parts/admin-page.md) from the home network.
- To delete for good: the photo must be hidden first. "Delete for good" is offered only on photos in "Hidden photos and videos". A photo or video that was only set aside in Sort imports is deleted there too, in [its own part of that page](../parts/admin-page.md#set-aside-in-sort-imports).

## Who may do what

| Action | Anyone on the album | Administrator |
|---|---|---|
| Hide a photo | Yes, in the event edit window ("Remove from album") | Yes (edit window, "Privacy check", series review) |
| Remove an event | Yes ("Remove entire event") | Yes |
| Return a hidden photo | No | Yes ("Hidden photos and videos") |
| Restore a removed event | No | Yes ("Removed events") |
| Delete a photo for good | No | Yes ("Hidden photos and videos") |
| Delete an event for good | No one. There is no such function. | No |

The edit window tells the family: "Hidden · only an administrator can restore it."

## Steps

### Hide a photo

1. **Person:** opens an event, presses "Edit", presses "Remove from album" under a photo and "Save memory".
2. **System:** adds the photo to the event's list of hidden photos, with the event's version number. If the version changed meanwhile, it refuses with a conflict. It refuses to take a photo out of the hidden list for a caller who is not an administrator.
3. **System:** from then on leaves the photo out of every event that holds it (the hidden list is joined across events), out of the year counts, the map, search, favourites listing, downloads and the TV.
4. **Person:** sees the other devices update within about 30 seconds, or at once when the window gets focus.

An administrator can also hide photos through "Privacy check" ("Hide selected"), through the explicit "Hide extra frames" confirmation in series review (collapsing into a stack does not hide frames), through "Hide the others" on a stack, or automatically after a filter passes independent verification (listed in "Hidden by filter").

### Remove an event

1. **Person:** presses "Edit", "Remove entire event", "Save memory".
2. **System:** marks the event removed. The event leaves the timeline, map, search and TV. Its photos and notes stay and nothing is individually hidden.
3. **Administrator:** the event appears in "Removed events" if its photos are in no live event.

### Restore

1. **Administrator:** opens "Hidden photos and videos" and presses "Return to album" on a photo, "Return all (N)" on an event, or ticks photos and presses "Return selected". Each asks first.
2. **System:** clears every active hold reason for the photo (`photo_hold`: `manual`, `documents`, `nudity`, `series`, `import`), takes it out of the hidden list of every event that hid it, and shows it again for everyone.
3. By contrast, choosing "Keep for this check" on a review check or returning a photo from "Hidden by filter" releases only that check's reason. If another independent reason still holds the photo hidden, it stays hidden and the reply reports `stillHidden`; global Restore lives only in "Hidden photos and videos".
4. For an event: opens "Removed events", "Restore event" (asks first). The event returns for everyone. Photos hidden inside it stay hidden.
5. A photo deleted for good never returns to the album, even if a late background check arrives afterwards.

### Delete for good

1. **Administrator:** in "Hidden photos and videos" presses "Delete for good" (uploaded photos) or "Hide for good" (archive photos), alone or on a selection. The dialog shows the picture and asks first.
2. **System:** records the decision, erases what is listed below, and writes "Deleted for good" to the Activity log.

```mermaid
stateDiagram-v2
  [*] --> Shown
  Shown --> Hidden: anyone hides
  Hidden --> Shown: administrator returns
  Hidden --> Gone: administrator deletes for good
  Gone --> [*]
  state "Event removed" as Removed
  [*] --> LiveEvent
  LiveEvent --> Removed: anyone removes
  Removed --> LiveEvent: administrator restores
```

## What each action does

### Hide a photo (hidden, not deleted)

| Thing | What happens |
|---|---|
| Files | Nothing is deleted. The upload's pictures, the original and the archive file stay. |
| Public access | The service no longer lists the photo and answers 404 for an uploaded photo's picture address. The archive's static files are served by the web server; whether it blocks a hidden archive file is outside this code and not confirmed. |
| Cover | A hidden cover is replaced by the event's first visible photo. A cover chosen on the admin page is kept and returns when the photo does. |
| Series | See "When a series' shown photo is hidden" below. |
| Favourites | The heart is kept but not listed. It returns when the photo returns. |
| Downloads | A hidden photo cannot be downloaded. A download prepared before is checked again and the photo is left out. |
| TV | The photo is left out at the next load, refresh or wake. |
| Backup | The photo stays in the backup. |
| Later imports of the same photo | The upload record stays. The same file sent again is recognised as already uploaded and skipped. A copy with identical pixels is skipped as "already in the album or uploads". A close look-alike is held for review in "Sort imports". The photo stays hidden. |

### Remove an event

| Thing | What happens |
|---|---|
| Files, photos, notes | Nothing is deleted. |
| Visibility | The event disappears from the timeline, the map, search, year counts and the TV. Its photos do not show in other events. The admin page lists it. |
| Cover and series | Unchanged and stored; they come back with the event. |
| Favourites | Kept, not listed, until the event returns. |
| Downloads | The event's photos cannot be downloaded. |
| Later imports | The step that adds a held photo chooses among events that are not removed. Photos already in the removed event are known to the service, so sending them again is skipped as a duplicate. |

### Delete for good, uploaded photo ("Delete for good")

| Thing | What happens |
|---|---|
| Files | The three pictures (full, preview, thumbnail) and the kept original are erased from the home server. Nothing remains to serve. |
| Records | The photo is taken out of every event that holds it. The upload record is marked deleted. A permanent record of the file's hash and its picture fingerprint (no picture) is kept so the photo is not accepted again. |
| Other data | Its favourite mark, event-cover votes, saved crop point, and face data (face links, face checks, confirmed names and exclusions for that photo, and the face index entry) are erased. |
| Series | The photo can no longer be shown. A series it belonged to is handled as in "When a series' shown photo is hidden". The series record is not deleted by this action. |
| Backup | The next backup run removes its files from the backup, unless a large number of files left at once; then the page asks the administrator to approve with "Remove them from the backup too". |
| TV and album | The photo is gone from both. |
| Later imports | The same file, or a re-saved copy with the same pixels or a very close look, is refused: "This photo was deleted from the album for good and cannot be added again". An import app counts it as already in the album. |
| Undo | None. |

### Hide for good, archive photo ("Hide for good")

An archive photo is one of the album's original static files. It is not an upload.

| Thing | What happens |
|---|---|
| Files | The files stay on the server. "Deleting archive files is not set up yet." The page lists their ids ("List of these photo IDs"). |
| Visibility | The photo stays hidden permanently and is never offered or returned on the admin page. |
| Other data | Same as an uploaded photo: its favourite mark, cover votes, crop point and face data are erased. |
| Backup | The files stay in the backup, because they are still on the server. |
| Later imports | When the service holds a fingerprint of the photo, the same or a very close picture is refused as deleted. |
| Undo | None on the page. |

So the promise "a photo deleted for good is erased everywhere" holds in full for uploaded photos. For archive photos the service erases the records and keeps the files.

### When a series' shown photo is hidden

A series is stored as one shown photo and the photos behind it, and the stored group and chosen cover stay in place when a frame is hidden. When building public year data:

- **Shown photo hidden, two or more others visible:** the first remaining visible frame in the saved order stands in as the shown cover on the album and TV, keeping the series as one stack.
- **Shown photo hidden, only one other visible:** that lone frame is shown on its own without a stack sign.
- **Shown photo returned:** the stored series is complete again and is drawn with its original shown photo back as cover.
- **A photo behind the shown one hidden:** the series stays with fewer photos. If no other photo is left, the shown photo stands alone without the sign.
- **Shown photo deleted for good:** permanently removed from the visible frames; remaining frames follow the same stand-in or lone-frame rule in the public album and TV views.
- **Series as seen in the admin "Groups and covers" list:** a stack appears in "Groups and covers" only when its shown photo (`stack[0]`) is visible and at least one other photo of it is visible. If the shown photo is hidden or deleted, the stack is omitted from the admin list even while the public album and TV views still draw it with a stand-in cover.

The page code applies the same rule again, so a photo hidden after the page loaded changes the tiles on the next edits refresh.

## What can go wrong and what the person sees

| Situation | What the person sees |
|---|---|
| Someone saved the event first | "Someone else changed this event. Copy your text, close the editor and open it again." |
| A non-administrator tries to return a photo or restore an event | The service refuses with a message that points to the admin page. The page does not offer the control. |
| The photo was already returned or deleted | "This photo is no longer hidden, or was deleted. Refresh the page." |
| A selection mixes hidden and deleted photos | The deleted ones are skipped; the message counts the skipped ones. If none is left: "These photos are no longer hidden, or were deleted." |
| A photo is not hidden | "Delete for good" is not offered. A request for it answers "not found". |
| Every photo of an event is hidden | The event window reads "Nothing to display. An administrator can return hidden photos and videos on the page “Hidden photos and videos”." |
| Delete confirmation does not match | The service refuses: "Confirm deleting this photo". |
| Session ended | "Your session has ended. Please sign in again." |

## How to undo

- Hiding a photo: "Return to album", "Return all" or "Return selected" on the admin page.
- Removing an event: "Restore event" on the admin page.
- Deleting an uploaded photo for good, or hiding an archive photo for good: no undo. A photo deleted for good cannot be sent again.
- Hiding a photo by mistake through "Privacy check" or a series decision: "Return to album" in "Hidden photos and videos", or "Undo last decision" in the series review while it is still the last one.

## Code and routes involved

| Step | Route | Code |
|---|---|---|
| Hide a photo, remove an event | `POST /api/admin/events/<id>` with `hiddenPhotos` or `deleted` | `Store.save` |
| Hidden list | `GET /api/admin/hidden`, `/api/admin/media/<id>/<size>` | `Admin.listing`, `entries` |
| Return | `POST /api/admin/restore`, `/restore-event`, `/restore-many` | `Admin.restore`, `restore_event`, `restore_many`, `unhide` |
| Restore a removed event | `POST /api/admin/restore-removed-event` | `Admin.restore_removed_event`, `removed_events` |
| Delete for good | `POST /api/admin/delete`, `/delete-many` | `Admin.delete`, `delete_many`; `UploadStore.remove_photo`, `remember_removed`, `removed_match`; `PeopleReview.erase` |
| What is public | `GET /api/library`, `/api/library/year/YYYY`, `/api/album-edits` | `Admin.hidden_ids`, `public_year`; `UploadStore.catalog` |
| Series rule | n/a | `Admin.public_year`, `AlbumCore.stackTiles` |
| List of ids hidden for good | `GET /api/admin/album-deletions` | `Admin.album_deletions` |

See the [HTTP API reference](../reference/http-api.md) for the request and reply shapes and [Data model](../reference/data-model.md) for the tables. The TV rules are in [TV page](../parts/tv.md). The album page side is in [Album pages](../parts/album-pages.md). Series are explained in [Series](series.md).
