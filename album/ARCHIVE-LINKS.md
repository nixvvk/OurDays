# Offline archive check

> **Legacy design note.** For the active import contract and live HTTPS **Check for changes** comparison (`POST /api/admin/import/update/*`), read [`album/IMPORT.md`](IMPORT.md#checking-an-existing-album-without-sending-photos) and [`docs/flows/import-again.md`](../docs/flows/import-again.md).

**Proposed administrator tool for review.** This is separate from the [app import contract](IMPORT.md#checking-an-existing-album-without-sending-photos). No command is available in this release. Ordinary imports work without it.

Use this only for an older archive where neither a verified source link nor a digest of the submitted bytes exists. This tool cannot establish which archive a backup should restore. Verify the archive and its visibility independently first.

1. Work with a protected, offline copy of the album and a current index. Check the album ID, generation and selected archive before comparing. Keep the source library and private mappings local.
2. Compare the source kind and library ID, source asset and revision, candidate photo ID, original wall-clock capture time and a locally computed picture fingerprint. Reject unavailable, edited, ambiguous, protected, disputed and conflicting matches. A close visual match alone is insufficient. Leave unresolved rows unverified.
3. Default to counts only. No writes during comparison. An optional private plan outside the web root binds the evidence, selected links, versions, administrator, album and generation to a short lifetime. Keep the plan and all source identifiers out of logs and Git.
4. Ask the administrator to approve those links explicitly. Revalidate the whole selection on the intended offline target. Changed evidence or a stale plan stops the operation. Record only the approved links and an operation receipt atomically. Leave names, photos, events, visibility and import receipts unchanged.
5. Offer a separate Undo that removes only links owned by that operation. Preserve later confirmations and any links independently established by other operations. A later names approval cannot undo an older archive link.

Test first on a disposable fictional archive. Include repeated capture times, crops, shifted clocks, identical copies, a hidden photo, a deleted photo and an interrupted approval. Verify no photo bytes are transferred, the counts and visible set stay unchanged, retries are idempotent and Undo preserves unrelated decisions.
