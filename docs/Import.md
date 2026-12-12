# Selective import

A contributor chooses what to share from their own library. They should never have to export the same group picture once for every person in it. The long-term destination is a privately hosted family album, with each contributor controlling their own exclusions.

## Current implementation

1. The native app can run entirely on synthetic records. Only a deliberate connection asks for [Photos access](https://developer.apple.com/documentation/photos/phphotolibrary).
2. The user selects a Photos library package. A read-only SQLite connection inspects the People index using one of two recognized combinations of face keys. The reader fails on unknown layouts instead of guessing. It does not open paths to originals from the database.
3. The app intersects indexed asset UUIDs with visible still-image records returned by PhotoKit. The identifier prefix is an implementation assumption. Any two libraries with partial overlap deserve particular scrutiny. Use only the active System Photo Library.
4. Selection has three states. A neutral card contributes no vote. A blocked card vetoes the picture. Otherwise the minimum count of included people must be satisfied. Unknown faces are allowed. The core can represent aliases. The current UI treats separate People cards as distinct.
5. Before preparation, read the index again and compare the selected metadata and names against the approved snapshot. Request the current full-size representation from PhotoKit. Keep the returned bytes and file type. A private manifest also records asset IDs, edit and capture dates, dimensions, coordinates and included names. Embedded metadata may contain additional private details.

Apple provides [PhotoKit asset access](https://developer.apple.com/documentation/photos/phasset). The People mapping depends on a nonpublic database layout. The [OSXPhotos project](https://github.com/RhetTbull/osxphotos) documents a broader adapter and provides a useful [schema reference](https://github.com/RhetTbull/osxphotos/blob/main/osxphotos/_constants.py). Our Days does not bundle it.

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

With the demo generator from C3 available, run `bash scripts/check-weekend.sh` on a Mac with Node and Apple’s Command Line Tools. The command creates temporary fictional pictures, starts a loopback-only fake album on an ephemeral port and runs the Swift client. The fixture checks raw PNG bytes, two library IDs, a private veto, pet flags, member IDs, capture times, coordinates, bounded batches, late arrivals and repeat imports. It needs no Photos access or real album settings.

Event placement and manual edits here belong to the fake server. Repeat this scenario against the real service before drawing conclusions about its grouping, edit preservation or storage.
