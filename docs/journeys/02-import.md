# Import, compare and reconnect

[Decisions](README.md#decisions-for-the-review) · [Family journeys](01-journeys.md) · [Identity rules](03-people.md)

These targets cover app imports. Use [contract 2](../../album/IMPORT.md) for existing clients. Discover optional features before offering them. A server without names-only updates can still accept an ordinary import when the sender chooses it.

## Before a large import

Verify the destination on a second device. Distinguish the demo from persistent storage and test a restart. Show administrator sign-in, secure connection, free space, backup on another disk and the date and result of the last restore drill. A newer backup still needs a drill. For each optional check show **On**, **Off** or **Not working** and a way to resolve a fault.

Anyone on the trusted home network can send. Where the album supports [named senders](07-project-tasks.md#date-limits-and-named-senders), ask once per album on this computer. The choice is optional and editable. A sender label never grants access to private review or changes on existing photos.

## Choose a source and scope

| Source | Preview and recovery |
| --- | --- |
| Apple Photos | Verify the active library and permission. Explain an unreadable index. Offer to replace or remove a missing included card while preserving unrelated choices. Stop all sending if a saved Keep out card is missing until the sender resolves it. Ask before downloading originals. |
| Google Photos Takeout | Read extracted parts and adjacent metadata. Count missing labels. Treat ambiguous sidecars as uncertain. Check duplicate year and album folders and times near midnight. |
| Plain folder | Limit reads to the selected tree. Skip hidden items, unsupported files and links outside it. Offer an approximate year or **Date unknown**. Never invent a person or capture time. |
| Photographer or friend | Download permitted files first, then add the folder. Neither the app nor the home server fetches a provider link. |

Default to selected people. Allow the sender to widen the scope deliberately, including scenery. Offer **Everything** or **Since a date** within the chosen scope. On a computer with no history, suggest 30 days before the latest visible capture day if available. Explain the overlap and let the sender change it. Use the date limit before reading photo bytes, hashing or sending. Show counts by year.

A Keep out match excludes the whole photo, including its identifiers and digest. A readable folder without labels is a separate case from a broken library index. If the sender has a Keep out rule, explain once that the folder cannot be checked and ask for confirmation. Declining leaves it local. A missing label never proves a person's absence.

## Send an ordinary import

Show destination, selection, bytes, expected downloads and metadata. One approval precedes sending. At finish show new photos, copies, private holds and local exclusions separately. The album resolves concurrent copies again at finish. Today's apps use this flow on any album without another approval. Privacy holds still apply. The [album rules](04-album.md) distinguish a local veto from an unavailable check.

## Returning without receipts

Start with **Not checked yet**, even with no local history. Distinguish local skips from the chosen album's answer to `POST /api/import/known` for this library. A known revision may have been held or dismissed. Show zero only for a complete answer. Changing albums clears the result.

For a names-only check, sign in as an administrator, confirm the source and exclusions, and include eligible previously handled files. Ignore stale paths and local receipts as proof of identity. Check in bounded pages without writing links, names, profiles or progress. Ask before sharing a digest. A hash can identify a file.

| Evidence | Decision |
| --- | --- |
| Unique verified source link or unique eligible exact match | Compare names on that rendition. Only compare complete bytes against a digest of a received file. Show missing names and any verified link together. |
| Ambiguous eligible targets, a changed rendition or disputed name | Request review. A similar image, timestamp or filename cannot justify transferring a tag. |
| Protected, unavailable or insufficient evidence | Return the same generic **Unverified** result without identifiers, reason or disclosure of presence. Never offer to send a file on that basis. |

An earlier archive may lack original digests. A separate offline administrator tool can report counts for unique index mappings with matching capture time and rendition fingerprint. Exclude collisions, changed evidence and protected records. Approve and undo these archive links separately.

## A preview on a replacement computer

> Six photos match. Add Pip to two of them and save one new source link? No photos will be sent.
>
> Four are up to date. Three stayed on this computer. One needs review. Three could not be verified.

The [thirteen inputs](05-household-test.md#returning-with-no-history) include a new file the check cannot certify. The sender can start a normal import separately. A failed or unsupported check never starts it.

Revalidate the selected changes, then save names, verified source links and one receipt together. Undo removes only this operation's additions. Replay the exact approved request after a lost reply. After an interruption check again for missing work. A restored album increments a plain generation counter. Discard old selections and check again. The counter alone cannot recover decisions made after the backup.
