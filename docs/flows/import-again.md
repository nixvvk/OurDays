---
title: Importing again
summary: What happens when a library is imported a second time, from another computer, by another family member with the same photos, or after an interrupted import, and exactly how "already in the album" is decided.
type: flow
audience: [family, developer, agent]
sources: [Sources/AlbumCore/Transfer.swift, Sources/AlbumCore/Finish.swift, Sources/AlbumCore/Known.swift, Sources/AlbumCore/History.swift, Sources/AlbumCore/Selection.swift, Sources/OurDays/Wizard.swift, Sources/OurDays/Send.swift, windows/Import/AlbumClient.cs, windows/Import/Library.cs, windows/Desktop/MainWindow.xaml.cs, album/hosting/uploads.py, album/hosting/shared_edits.py, album/IMPORT.md, album/test_import.py, demo/test_reconnect.py, windows/README.md, docs/Import.md]
verified: f4e97d8
---

# Importing again

A second import sends only what the album has not seen from that library. The album decides "already in the album" in three layers: this Mac's own receipts, the album's list of what that library sent, and, after a file arrives, a comparison of bytes and pixels. A photo that is already in the album never changes. Names cannot be added to it by importing again.

## Who and goal

- Who: a family member who imported before and has new photos, a changed library, a new computer, or the same photos as another family member.
- Goal: add what is new, add nothing twice, and know what the app and the album did with the rest.

Read [Import](import.md) first. This page covers only what differs.

## Before you start

- Use the same album address. The Mac app forgets its receipts when the address changes.
- Use the same computer, the same library and the same app profile if you want the app to recognise earlier imports. The next sections say what each case recognises.
- Know that a photo already in the album keeps the names it had. To change them, see [people](people.md) and [review inbox](review-inbox.md).

## How "already in the album" is decided

There are four checks. The first two use a record of an earlier import. The last two compare the files.

### 1. This Mac's receipts (Mac app only)

The Mac app keeps one receipt per photo in its history file for that library. A photo is skipped when it has a receipt that is not `failed` and the photo's current edit time is not newer than the receipt's. The preview shows them as "Skipped using this Mac's import history". The app sends nothing about them.

A receipt is created when the album finished a batch that holds the photo:

| Album status after finish | Receipt |
|---|---|
| ready, duplicate, published, dismissed, removed | `confirmed` |
| document or similar, and no photo of the batch is waiting | `confirmed` |
| document or similar, and some photos are waiting | `waiting` |
| error, or a photo the album does not confirm when the batch had failures | `failed`. The photo is offered again next time |
| any other status | `waiting` |

A `waiting` receipt still counts as known on the Mac. A photo held for a parent is not sent a second time.

The Windows app keeps no receipts.

### 2. The album's list of what a library sent (both apps)

Before sending, both apps call `POST /api/import/known` with the source type, the library ID and, for each photo, the photo ID and the edit time. The album answers with the photos it knows. A photo is known when all of these are true:

- The album has a stored record with that photo ID for that exact source type and library ID.
- The record's file was received in a batch that was finished.
- The file's status is one of: published, similar, document, duplicate, dismissed, removed, deleted. That means the album read the file and decided something about it: placed, waiting for a parent, a copy, set aside, or removed for good.
- The stored edit time is equal to or newer than the one asked about.

A photo is not known when its file failed (`error`), when it was never received, when its batch was never finished, when the library ID or source differs, or when the photo was edited since (a newer edit time). The app then sends it.

The record is created only for files sent with the source ID and edit time headers (`X-Source-Id`, `X-Source-Rev`). The Mac app and the Windows app send them. The browser page and the upload helper do not, so they leave no such record.

Known photos are counted "Already handled by the album". The album stores no file for them and does not touch them. Both apps ask in groups of 2,000.

### 3. Same bytes

When a file arrives, the album compares its SHA-256 with every file it has read before that is ready, held, published or set aside. A match is `duplicate`. The file is not kept and it does not appear in an event. The album also compares with the list of photos a parent deleted for good: a match is `removed`.

This check works for files from any route: apps, the browser page, the upload helper. It cannot spare the upload, because the album can compare only after it has received the file.

### 4. Same pixels, or a look-alike

After the bytes check, the album decodes the picture, turns it upright, converts it to RGB and compares an exact fingerprint of the pixels with every photo in the album and every received upload. An exact match is `duplicate`. This catches the same picture with different metadata or a different file wrapper, when the decoded pixels are identical. A re-saved or resized copy of a picture a parent deleted for good (score below 4) is `removed`.

A close but not identical picture is `similar` and is held. When the optional privacy check is off, the album settles two plain cases at finish: a look-alike with a score below 1.0 (the same picture saved twice) is set aside, and another frame taken within 60 seconds of a visible photo goes behind that photo as a stack. Anything else waits for a parent. When the optional privacy check is on, close copies that are clear and dated can be published and stacked behind their match in an event; held ones wait. See [Import](import.md#what-is-held-and-what-is-published).

## What is not recognised today

- A different library ID. The library ID is a random value that each import app creates. A Mac makes one per history file. A new Mac, a deleted history file, a library copied to another disk, or a library whose package was recreated gets a new library ID. The Windows app makes the library ID from its random key, the source type and the full folder path, so a different PC, a lost key, or a different path or drive letter is a different library. The album then does not know the photos. Layers 3 and 4 still compare the files after they arrive, so nothing is added twice when the bytes or the pixels match, but every file is uploaded again.
- A different source type (`apple-photos`, `google-takeout`, `windows-folder`). The same photo imported once from Apple Photos and once from a Takeout export is two different records.
- A different route. A photo added through the browser page or the upload helper has no source record. A later app import of the same photo is not known and is compared by bytes and pixels only.
- An edited photo. A newer edit time is a new picture. If its bytes differ, it is added as a second photo. The earlier one stays until a parent removes it.
- Windows: a moved or renamed file (the photo ID comes from the relative path), or a file whose modified time is newer.
- A photo whose copy was exported with different bytes and different pixels: for example a smaller version, a crop, or another compression. That is `similar` at best, never `duplicate`.
- Identity of people. The album never checks who is in a photo. It stores the names the app sent.
- Anything outside contract 2. The proposed "contract 3" in `album/IMPORT.md` (checking a library against the album and adding names or source links to photos already there) is not built. The routes do not exist. `demo/test_reconnect.py` checks that the album does not advertise them.

## Steps

### A second import of the same library

1. Person: opens the app and chooses the same library (Mac) or the same folder (Windows). The Mac loads its history file and the saved rules.
   System: the Mac scans the library and marks photos with a receipt as known.
2. Person: changes nothing, or sets a start date after the last import, or adds a person.
   System: the preview counts what is new. A photo the app already sent is skipped even if its people now match more rules, because skipping uses the receipt, not the rules.
3. On either computer, choose "Check this album" to see which import records match. On Windows this option appears after "Review import". Previous imports stay "Not checked yet" until the whole check succeeds. Then choose "Send to album".
   System: the app asks the album for known photos. It sends only the rest.
4. Album: checks and places the new photos as in the first import. New photos of a week or a trip that already exists join that week's event or trip. The result page says "Already handled by the album" for the skipped ones.

```mermaid
flowchart TD
    A[Photo in library] --> B{Mac receipt, not failed, edit not newer?}
    B -- yes --> Z[Skipped, nothing sent]
    B -- no --> C{Album knows library ID, photo ID, edit time?}
    C -- yes --> Y[Already handled, nothing sent]
    C -- no --> D[File sent]
    D --> E{Same bytes as a known file?}
    E -- yes --> F[Duplicate, not placed]
    E -- no --> G{Same pixels?}
    G -- yes --> F
    G -- no --> H{Deleted for good?}
    H -- yes --> R[Removed, not placed]
    H -- no --> I[Other checks, then placed or held]
```

### The same library from another computer

1. Person: installs the app on the new computer and chooses the library (or folder).
   System: the app creates a new library ID and has no receipts. The preview says "Not checked yet" or shows no match, with the note that a new Mac or an older export may have no matching records even when the photos are in the album.
2. Person: presses "Send to album".
   System: `known` returns nothing for the new library ID. Every selected photo is uploaded.
3. Album: each file is compared by bytes and pixels. A copy that matches a photo already in the album is `duplicate`. The rest are treated as new.
4. App: the result page counts matches as "Already handled by the album". The photos that were new are added. Nothing already in the album is changed.

A drawn demonstration is in `demo/test_reconnect.py`: a replacement library ID gets no known photos, the original ID gets all of them, and no image is requested until the person sends.

On a new Mac, connect in **Rules** and check **Date range** before sending. With no receipts or pending transfer, the app can suggest starting 30 days before the album’s newest visible photo. **Since a date** includes that day. Earlier photos and photos without dates stay out. Older servers may give no suggestion. You can still choose a day yourself.

Open **Selected by year** in Preview to check the scope. Choose **Everything** if you also want older pictures that may be missing. The suggestion cannot tell which individual photos the album has.

### Another family member with the same photos

Two people have the same photos in their libraries. Each uses their own import app, so each has a different library ID.

1. First person imports. Their photos are checked and placed. Their library has records for them.
2. Second person imports. Their app finds no known photos for their library ID and uploads every file.
3. Album, for each file:
   - identical bytes, or an identical picture: `duplicate`. The file is not kept. It is not placed again.
   - not identical, but close: `similar`, then settled or held as in [Import](import.md#what-is-held-and-what-is-published).
   - not close: a new photo.
4. The second person's result says "Already handled by the album" for the duplicates. The album keeps the first person's photo with the first person's names.

Receipts of both senders:

- The first sender keeps their receipt: the file is published. Their library ID, photo ID and edit time still answer `known`.
- The second sender also gets a receipt. The album keeps a `duplicate` record for the second sender's file, with that sender's library ID, photo ID and edit time. Once that batch is finished, `known` answers for that library too. The Mac app saves a `confirmed` receipt. The second sender's later imports skip the photo. The file itself is deleted and nothing is shown.
- The second sender's people names are not applied. The album ignores the member list of a duplicate. The photo has the names of whoever's batch placed it.
- If the first sender's batch was never finished, the second sender's finish takes over the first file: the first file moves into the second sender's batch and is placed with the second sender's names. The first sender's record becomes a `duplicate` receipt in their own batch. When the first sender finishes later, they see "Already handled by the album". The album keeps one photo. This is tested in `album/test_import.py` (`test_an_import_that_was_never_finished_does_not_swallow_its_photos`).
- If both finish at the same time, one of them places the photo and the other is told it is already there. The test `demo/test_reconnect.py` (`test_concurrent_finish`) runs both finish orders and shows one photo per pair and two receipts that stay valid.
- A parent who later hides the photo does not change either receipt. A parent who deletes it for good makes the album answer `removed` for its bytes and for its re-saved copies, and neither sender can add it again.

### An interrupted import

What survives depends on the app.

Mac app:

1. Before any bytes leave, the app saves the batch ID, the list of photos in it, and the member IDs per photo.
2. While sending, the app records each received photo (after the first, every 16th, and after each skipped photo). It records unavailable and failed photos too.
3. After a stop, a crash or a quit, opening the app and the same library shows "Resume import" on the preview. Pressing it:
   - checks the album, rules and People index against the current preview
   - keeps only unchanged items with the same members and checks server receipts when anything dropped out
   - resumes the remaining files under the same upload IDs unless a dropped file reached the server. In that case the app reports it, leaves the old batch unfinished and checks the current selection afresh
   - asks `known` about the remaining choices, including edits, before sending new batches. New exclusions are never sent.
4. The result adds the counts of the resumed batch and the new ones. To abandon a checkpoint, even with nothing left selected, choose “Set aside this import…”. Earlier receipts stay on the Mac. Server copies remain for an administrator to check.

A finish that was interrupted is safe to repeat: the album answers the same counts.

Windows app, same window still open: "Resume" reuses the same batch for each chunk. Files received by that batch are not sent again.

Windows app, window closed: the open batch table is gone. The same selection makes a new batch. Files the album already read in the old, unfinished batch come back as `duplicate` of that earlier file. At finish the album takes over the earlier file if it was ready, or held as similar or document in a batch that was never finished, and places it as if the first run had finished. The counts can differ from the first run: a file that was `duplicate` before finish can be published, set aside or waiting after it. A file that already waits for a parent from a finished import stays where it is, and its repeat is counted "already in the album". The album's own test of this is `test_an_import_that_stopped_and_is_sent_again_ends_as_if_it_had_never_stopped`.

Files that were received but whose batch is never finished are not published and not known. They stay in the album's storage as received files. A later import of the same bytes takes them over.

## What can go wrong and what the person sees

| Problem | What the person sees |
|---|---|
| The album address changed | The Mac clears receipts and the pending batch. Connecting with a pending batch for the old address says "The album, member list or pending selection changed. Reconnect and review your choices." |
| The member list changed since the stop | The same message. Reconnect and match the cards again |
| Photos are in the album but the counts say "Added" | A different library ID, a different source, or the first copy came from the browser page or helper. The album compared the files only after receiving them. If the bytes or pixels matched, the count says "Already handled by the album" instead |
| A photo was edited after the first import | It arrives as a new picture with its own place in an event |
| A held photo is imported again | It is not sent again if the album read it from a finished batch. It stays on the admin page |
| A photo failed last time | It is offered again, because a failed photo has no known record |
| A Windows file moved to another folder | It is a new photo ID and is sent again |
| The Windows folder changed during resume | "Files or labels changed. Choose the folder again and review the new selection." |
| Names were wrong the first time | They stay wrong. Importing again does not correct them |

## How to undo

- A photo added twice by mistake: a parent hides or deletes one on the admin page. See [hide, restore, delete](hide-restore-delete.md). Deleting for good blocks that picture from coming back.
- A wrong name on a photo that is in the album: the names route `POST /api/uploads/people` only adds members to published uploaded photos and cannot remove or correct a wrong name. No app calls it; it is meant for a tag sync by an assistant (see `album/skills/album-add-photos/SKILL.md`). Only face confirmations in People review on the admin page can be reopened and changed.
- The Mac's receipts: deleting the history file for the library in `~/Library/Application Support/OurDays/` makes the app forget what it sent, including its library ID. The next run makes a new library ID, so the album does not know the earlier photos for it and every file is uploaded again, then compared by bytes and pixels.
- A stopped batch: nothing to undo. Completed batches stay in the album.

## Code and routes involved

| Piece | Where |
|---|---|
| Mac receipts | `Sources/AlbumCore/History.swift`: `History.record`, `applying`, `connect`; `HistoryFile` |
| Mac known and comparison | `Sources/AlbumCore/Known.swift`: `AlbumClient.known`, `LibraryComparison` |
| Mac resume | `Sources/AlbumCore/Transfer.swift`: `Transfer.run`, `upload`; `Sources/AlbumCore/Finish.swift`: `Transfer.complete` |
| Windows known and resume | `windows/Import/AlbumClient.cs`: `Send`; `windows/Import/Library.cs`: `LibraryId`, `Recheck` |
| Album known | `album/hosting/uploads.py`: `UploadStore.known`, `clean_hints`, table `upload_hints` |
| Album duplicates | `UploadStore.process_one`, `removed_match`, `fingerprint`, `similarity` |
| Album take-over of an unfinished import | `UploadStore.adopt`, `import_finish` |
| Album counts | `UploadStore.import_summary` |
| Routes | `POST /api/import/known`, `POST /api/import/batches`, `POST /api/import/batches/<batch>/finish`, `GET /api/uploads/batches/<batch>` |

Related pages: [Import](import.md), [Mac app](../parts/mac-app.md), [Windows app](../parts/windows-app.md), [review inbox](review-inbox.md), [http-api](../reference/http-api.md).
