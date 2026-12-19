# Selective import

> **Legacy design note.** For the canonical current documentation on importing photos, re-importing and **Check for changes**, and the v2 import contract, read [`docs/flows/import.md`](flows/import.md), [`docs/flows/import-again.md`](flows/import-again.md), [`docs/parts/mac-app.md`](parts/mac-app.md), [`docs/parts/windows-app.md`](parts/windows-app.md) and [`album/IMPORT.md`](../album/IMPORT.md). This page is kept for early design context and pet/position notes.

A contributor chooses what to share from their own library. They should never have to export the same group picture once for every person in it. The long-term destination is a privately hosted family album, with each contributor controlling their own exclusions.

## Current implementation

1. The native app can run entirely on synthetic records. Only a deliberate connection asks for [Photos access](https://developer.apple.com/documentation/photos/phphotolibrary).
2. The user selects a Photos library package. A read-only SQLite connection inspects the People index using one of two recognized combinations of face keys. The reader fails on unknown layouts instead of guessing. It does not open paths to originals from the database.
3. The app intersects indexed asset UUIDs with visible still-image records returned by PhotoKit. The identifier prefix is an implementation assumption. Any two libraries with partial overlap deserve particular scrutiny. Use only the active System Photo Library.
4. Choose Include, Only together, No rule or Keep out for each card. Only together needs another participant. Each mapped member counts once. Keep out blocks the entire photo, even when another included card matches.
5. Before preparation, read the index again and compare the selected metadata and names against the approved snapshot. Request the current full-size representation from PhotoKit. Keep the returned bytes and file type. A private manifest also records asset IDs, edit and capture dates, dimensions, coordinates and included names. Embedded metadata may contain additional private details.

Apple provides [PhotoKit asset access](https://developer.apple.com/documentation/photos/phasset). The People mapping depends on a nonpublic database layout. The [OSXPhotos project](https://github.com/RhetTbull/osxphotos) documents a broader adapter and provides a useful [schema reference](https://github.com/RhetTbull/osxphotos/blob/main/osxphotos/_constants.py). Our Days does not bundle it.

## Choosing pets

**My pets** starts on for a new library. In People choose **Include** on each pet you want. For a Google Photos label, choose **Pet** first. A named pet works immediately, just like a selected person. Several pets count as one participant. **No rule** contributes nothing and **Keep out** always skips the whole picture.

**Also look for other dogs and cats** starts off. You can leave it off even if your pets appear in thousands of photos. An older saved pet setting never turns this search on. If you turn it on, Rules shows how many previews the Mac would check. Vision can find someone else’s dog or cat too. iCloud downloads require your separate permission.

Preview shows the named selection right away. Choose **Skip search** while the search runs or **Leave out extra matches** after it finishes to continue with the named selection. No files go to the album until you choose Send.

If the search alone made a photo qualify, the album holds it for an administrator under **Pet found by the app**. This includes a dog that provides the second participant for **Only together**. A photo that already qualified through people or named pets follows the usual checks. If an older album cannot hold these matches, leave them out or update the album. On Windows only labels are used.

## Named face positions · local preparation only

The normal wizard does not collect named face positions. The optional verification path can request the original People index regions for selected asset and card pairs during the fresh scan. Only verified, ready pictures can yield positions. The result uses album member IDs in memory. A changed selection stops verification. Edited assets, unnamed cards, pets, invalid coordinates and conflicting assignments produce no hint for the affected photo or face. Existing unnamed group thumbnails stay separate.

The local values are the raw center and size from Photos. A thumbnail crop includes padding and cannot serve as a face position. The [OSXPhotos coordinate reference](https://rhettbull.github.io/osxphotos/_modules/osxphotos/personinfo.html) illustrates why the image orientation matters. Before enabling transfer, agree on the coordinate system for the actual uploaded file and verify rotated, mirrored and edited examples on a Mac.

Version 2 has no field for these positions. The app adds none to network requests, manifests or saved history. The original image bytes can contain their own metadata. A future extension needs explicit support from the album and a clear choice in Preview. Run `swift run ImportChecks` to exercise both synthetic People index layouts and check the existing finish request.

## Sending to a version 2 album

The Mac only contacts the origin the owner chooses. It requests album information before matching members locally. Sending requires a separate action in Preview. It rechecks the selection and member list, checks the upload limits and known revisions, and sends the current file bytes for each remaining photo. Transfers checkpoint the batch ID, pending items and acknowledged IDs on this Mac. Resume uses that batch and rechecks the selection. Finish waits for all received IDs to leave the queue. An interrupted finish can be repeated safely. If a batch has partial failures, check known revisions again to avoid guessing which items to skip on future runs.

## Further safeguards

- Verify an unambiguous binding to the active library and test permission revocation, renamed and merged People cards, partial indexing, shared libraries and iCloud-only assets. Ordinary unknown faces differ from a failed index. Stop on lost exclusion mappings.
- Add a private preview of ambiguous matches, configurable album exclusions and opt-in manual review of sensitive content. Keep rejected photos and their fingerprints off the server.
- Checkpoint batches by library, asset, revision and approved members. Recheck permissions and exclusion rules before every transfer. Do not re-publish an earlier rejection.
- Define contributor pairing, server identity, access control, exact-copy reconciliation and retention. Keep source material read-only. Adding an exclusion should offer a private preview of existing contributions impacted by the change.
- Apply changes only with appropriate consent. Another contributor’s copy has its own visibility and ownership. New rules must never silently remove other people's contributions.

The first end-to-end milestone is a synthetic two-camera weekend. One event occurs at home while another occurs on a trip. A late contribution should preserve titles, notes, covers, original exclusions and manual splits.

## Check the illustrated weekend

Both checks run the Swift transfer code on a Mac using the [fictional weekend](../demo/README.md). They bind a temporary server to loopback, use separate histories for two cameras and clean up on exit. Neither opens Apple Photos or contacts a household album.

1. Run `bash scripts/check-weekend.sh` with Node and Apple’s Command Line Tools. A small test server checks PNG bytes, library IDs, the exclusion rule, pets, member IDs, dates, locations and the batch limit.
2. Run `bash scripts/check-weekend.sh --service` with the [public v2 service](../album/IMPORT.md), Python 3.12, the packages in `album/hosting/requirements.txt` and Tesseract with English data. The runner uses a fresh SQLite database, real document screening and an empty album. It disables weekly home grouping for this fixture.

The real service publishes eight drawings and holds one similar drawing for review. The test verifies a three-frame stack, changes its cover, edits the trip’s title, place and notes, and splits off an evening before sending a late photo. It then verifies the edits, original bytes and home/trip separation through the album and its storage. A repeat run asks the server about all nine revisions and fails if the client tries to open any original.

An initial `similar` result can become a published stack member or a dismissed copy at finish. The client records the final outcome. When any photos need review, the app reads the batch again to identify them. A duplicate from an earlier unfinished transfer can become a held file, even if the total waiting count stays the same.
