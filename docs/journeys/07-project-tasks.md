# From ten journeys to project tasks

[Decisions](README.md#decisions-for-the-review) · [Family story](01-journeys.md) · [Expected counts](05-household-test.md) · [Failure cases](06-verification.md)

Treat each row as an acceptance target. Check existing behaviour first. Record the revision, actual result and remaining gap before proposing a change. Use the [quality criteria](06-verification.md#quality-and-effort) to report evidence. **After** gives immediate dependencies. Deferred rows explain the safe path available meanwhile.

## Date limits and named senders

| Task | After | Acceptance |
| --- | --- | --- |
| W3a · Capture date hint | — | Add optional `photos` and `newest` to `GET /api/import/info`. Count visible photos only. Use the latest visible capture day in YYYY-MM-DD. Omit the day when unknown or empty. An empty album returns zero. Hidden and held photos affect neither field. Keep contract 2. |
| W3b · Mac date limit | W3a | Offer **Everything** or **Since a date**. Without history, suggest 30 days before the newest visible capture day and explain the overlap. Allow edits. Offer the choice without a suggestion on older servers. Show yearly totals. No earlier photo bytes read, hashed or sent. J2, J10. |
| W3c · Windows date limit | W3a | Repeat W3b on Windows. Include a picture on the boundary and an older picture delivered later. Use capture day. J3, J10. |
| W6a · Sender label | — | Advertise optional support in import info. Accept a current person ID as `sender` on batch creation. Missing, unknown and pet IDs yield an unlabelled import. Never refuse an import or change permissions over this field. Resolve renamed members by ID. Keep removed members' imports. J5, V02. |
| W6b · Admin | W6a | Show **Sent by** in Sort imports and Activity log in English and Ukrainian. Distinguish no sender from a person no longer listed. Keep labels off album and TV. Preview the count, hide one import without deletion and offer Undo. A photo another import sent stays visible. V18. |
| W6c · Mac then Windows | W6a | Ask **Who is sending these photos?** only where supported. Offer the family list and **Rather not say**. Remember the choice per album on this computer and let the sender change it. J3, J5. |

## First preview and reconnect

| Task | After | Acceptance |
| --- | --- | --- |
| H01 · Honest preview | — | Start unchecked. Separate local skips, revisions known to this album and outstanding checks. Test empty history, unreachable album, wrong receipts, switching albums and a complete zero on both platforms. J10, V07. |
| H02 · Repair a source | — | Offer the usual library, browse and drop. Distinguish permission, wrong library, unreadable index and missing cards. Preserve unrelated choices, history and older settings. A missing Keep out card stops all sending until resolved. J2, V03. |
| H03 · Household fixture | — | For H03a, start with twenty fictional photos, thirteen J10 inputs, counters and the two finish orders in H27. Report observed and unavailable separately. Later extend to all 52 rows. Keep expected outcomes outside product input. |
| H04 · Contract | — | Preserve [contract 2](../../album/IMPORT.md). Describe optional discovery, album identity, evidence, session, generation, replay, expiry and Undo. Keep offline archive work separate. V07–V09, V15. |
| H05 · Readiness | — | Show sign-in, secure connection, space, backup on another disk, last isolated restore and optional checks. Identify a newer unrehearsed backup. J1, V01. |
| H06 · Operation receipts | H04 | Store the evidence and receipts needed for H11. Test upgrade, interruption and rollback on a fictional database. V06, V08. |
| H07 · Restore protection | H05 | **Deferred beyond a plain generation counter.** Raise it on restore, discard stale selections and explain the backup date and potentially missing decisions. V09. |
| H08 · Stage older sends | — | **Deferred.** Keep today's app imports working on any album. Ordinary privacy holds remain. V15. |
| H09 · Approve staged selections | — | **Deferred.** The sender approves once before import. Administrators review actual holds only. V04, V15. |
| H10 · Read-only comparison | H04 | Require administrator sign-in. Return one ordered result per input. Give protected and unsupported items the same generic unverified result. Write nothing. J10, V02. |
| H11 · Apply and Undo | H06, H07 counter, H10, H13 | Validate new profiles as in Family. Recheck targets, then save names and verified links together. Return created members and counts. Replay returns the original receipt. Undo removes only this operation's additions. J10, V08. |
| H12 · Durable resume | — | **Deferred.** Recheck for work still missing. Replay a committed request after a lost reply. V17. |
| H13 · Compare exact files | H10 | Use the same comparison route. A unique eligible digest of received bytes can support a link. A crop or filename alone cannot. J10, V05. |
| H14 · Reconnect on Mac | H01, H02, H11, H21 | Confirm exclusions. Add Pip and remember the verified match in one approval. Undo on the same screen. Require zero image calls and bytes. J10. |
| H15 · Reconnect on Windows | H14 | Repeat H14 with a fresh Takeout extraction and moved folder. Verify older-server behaviour. V07. |
| H16 · Inspect older exports | H11 | Report only counts offline for a synthetic archive. Require unique mappings, matching time and rendition fingerprints. Exclude conflicts and protected records. J10. |
| H17 · Archive links | H16 | Approve the exact archive selection separately. Recheck, apply once and undo links independently of names. V08, V09. |

## Senders, checks and new sources

| Task | After | Acceptance |
| --- | --- | --- |
| H18 · Pair and revoke | — | **Deferred.** Send over the trusted home network. Require administrator sign-in for existing-photo changes. V02. |
| H19 · Shared mapping approval | — | **Deferred.** Map labels locally per library. A parent uses Admin for shared corrections. J3, J4. |
| H20 · Check status | H05 | Show on, off or not working per check. Test a timeout, missing worker and two independent holds. V04. |
| H21 · Screen locally | H20 | Apply source exclusions before comparison. Send no metadata for vetoed files. Distinguish a local hold from an unavailable check. V03, V04. |
| H22 · Apple Photos | H02, H21 | Show date span and downloads. Count two Ivy cards once. Verify all ten J2 inputs. |
| H23 · Takeout | H21 | Test missing sidecars, repeated files, changed crops and time zones. Verify eight J3 inputs. V12. |
| H24 · Folder | H21 | Allow unnamed scans, scenery and an approximate year. Warn once and request confirmation if Keep out cannot be checked in an unlabelled folder. J6, V03. |
| H25 · Album checks | H20 | Continue importing while an enabled check is unavailable. Keep affected photos private until recovery or a parent's decision. Clear holds independently. V04. |
| H26 · New-file offers | — | **Deferred.** Unverified files stay untouched. Offer a separate ordinary import with a date limit where supported. J10. |
| H27 · Finish once | — | Race two senders in both orders. Require one photo and two accurate receipts. Retry after a lost reply. J5, V05, V06. |
| H28 · Send on reconnect | — | **Deferred.** Keep comparison free of image calls. Start a normal import separately for new photos. J10. |
| H29 · Hide or erase | W6b for batch hiding | **Per-sender withdrawal deferred.** Administrators can hide, restore or separately erase. Hide one import with Undo and preserve shared photos. V18. |
| H30 · Correct a name | — | Preserve the profile ID and independent confirmations. Separate rename, mapping and single-photo correction. J4. |
| H31 · Combine and separate | H30 | First preview counts, combine compatible profiles, preserve old references and undo with zero uploads. Reject a person–pet merge. Separately test moving a subset. J4, V10. |
| H32 · Shared links | — | **Deferred.** Download permitted files and add a folder. No provider credentials or server URL fetching. J7. |
| H33 · Google Drive | — | **Deferred.** Select the downloaded studio folder. Confirm replay adds no duplicate. V14. |
| H34 · Dropbox | — | **Deferred.** Add a friend's downloaded folder. The album stays independent of the share. J9, V14. |
| H35 · Find a relative | H25, H30 | Start from a recurring group or single face. Exclude pets and protected originals. J8. |
| H36 · Short review rounds | H35 | Confirm Rowan, reject the lookalike, skip and undo. Suggest stopping by round three and finish by five. V11. |
| H37 · Automatic naming | — | **Deferred.** Keep recognition on the home server and require confirmation for every suggested name. J8, V11. |

## Organisation and evidence

| Task | After | Acceptance |
| --- | --- | --- |
| H38 · Late arrivals | H27 | Place late photos in the existing trip by capture context. Keep concurrent home activity separate. J9, V12. |
| H39 · Event repair | H38 | Preview moves, splits and merges. Preserve notes and manual boundaries. Undo only the intended change. J9. |
| H40 · Group frames | H38 | Distinguish exact repeats, re-encodes and changes in expression. Keep alternate frames expandable. J2, V05. |
| H41 · Review groups and covers | H40 | Combine, split, keep apart, choose representatives and undo. Repeat without creating new questions. V13. |
| H42 · Safe covers | H38, H40 | Replace hidden event and stack covers independently with eligible frames or placeholders. V13. |
| H43 · Refresh views | H31, H42 | Check filters, maps, search, events and slideshows on web and TV. Preserve focus and conceal hidden media. V16. |
| H44 · Admin priorities | H25, H36, H39, H41, H42 | Show blockers first, optional improvements second and completed work collapsed. Test both languages and small screens. |
| H45 · Evaluate checks | H20, H21, H25 | Separate simulated routing from accuracy. Measure misses and false alarms per check. V04. |
| H46 · Measure effort | H03, H44 | Record hands-on time, repeated questions, unresolved files, corrections and latency. V17. |
| H47 · Complete walkthrough | Applicable paths | Run J1–J10 and V01–V18 with mixed clients, phone and TV. Compare counts, permissions and image bytes. List unavailable actions. |
