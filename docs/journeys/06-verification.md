# Failure cases, quality and effort

[Decisions](README.md#decisions-for-the-review) · [Household walkthrough](05-household-test.md) · [Release checklist](../Preview-3.md)

Repeat each check on an isolated copy at the relevant step. Never treat an unavailable action as a pass.

## Failure and recovery matrix

| Test | Change the conditions | Expected result |
| --- | --- | --- |
| V01 · Setup | Restart, change destination, expire a certificate, fill storage or disconnect the backup. | Identify the failing step. No fallback to a different album or weaker connection. |
| V02 · Access | Try a private hold and a name update as a viewer, sender or signed-out administrator. | No protected detail or edit. A sender label grants no rights. Confirm the administrator can review holds and edit eligible photos after sign-in. |
| V03 · Source | Remove Photos access, split an included card, lose a Keep out card or select an unlabelled folder. | Recover the affected choice. A missing exclusion stops sending. The unlabelled folder gets one warning and confirmation if a rule exists. Test declining too. |
| V04 · Checks | Test a local hold, two independent album holds, a missing worker, a timeout and an off check. | Local hold sends nothing. An unavailable enabled check leaves affected files private while the import proceeds. Clearing one warning leaves the other. Off stays off. |
| V05 · File identity | Replay bytes with new names, a crop, a resize and a changed smile. Race two senders. | One exact original. Versions and expressions survive. A repeat cannot restore a hidden photo or add a rejected name. |
| V06 · Interruption | Stop an ordinary import before transfer, mid-batch and after finish with a lost reply. | Reconcile receipts. No duplicate event, orphaned cover or lost successful item. Changed content needs approval. |
| V07 · No history | Use a replacement computer and a new library ID. Repeat without usable match evidence. | No false zero or automatic resend. A names-only check makes zero image calls and sends zero image bytes. |
| V08 · Stale comparison | Hide a target, reject a name, change a profile, expire a session or change an operation's inputs. | Reject stale or changed work. Exact replay returns its first receipt. Undo preserves independent changes. |
| V09 · Recovery | Restore an older backup between checking and applying. | Raise the generation, reject the old selection and check again. Explain that later decisions may be absent from the backup. |
| V10 · Profiles | Combine and undo during a concurrent correction. Try a person and pet, conflicting birth dates and repeated aliases. | Preview counts, reject incompatible kinds, preserve later evidence and resolve old IDs. |
| V11 · Recognition | Include lookalikes, a group with no correct faces and sparse evidence. | The reviewer can reject all, skip and end the round. Suggestions stay private until confirmed. |
| V12 · Placement | Deliver late photos after a split. Change time zones near midnight, omit GPS and add a same-day home photo. | Respect capture context and manual boundaries. Never assign the delivery date by default. |
| V13 · Covers | Combine stacks, keep one pose apart, choose covers, import a late frame and hide the cover. | Preserve explicit choices. Replace hidden event and stack covers with eligible frames or placeholders. |
| V14 · Folder | Download the studio selection, include a duplicate and a non-image, then replay offline from the provider. | Read only the chosen folder. The three photos remain usable and replay adds none. |
| V15 · Older importer | Send to an empty and a populated album with an existing app. Retry finish. | One sender approval before transfer. Cleared items appear at finish. Copies stay single and ordinary privacy holds remain. |
| V16 · Live screens | Leave phone and TV open through a merge, hide and network loss. | Counts and filters converge. Preserve focus and reveal no hidden thumbnail in a fresh response. |
| V17 · Scale | Compare 28,450 fictional inputs in pages of 2,000. Stop after 4,000. | Show 24,450 outstanding. Allow normal edits. Restart the check without durable progress. A full pass has 15 pages, the last with 450. |
| V18 · Hide an import | Two imports share a photo. Preview hiding one batch, confirm and undo. | Hide its unique photos without deletion. Keep the shared one visible. No per-sender withdrawal. |

The [mixed import test](../../album/test_import.py) (`test_offline_gate_and_mixed_import`) checks an enabled privacy worker that disappears. The affected file stays private while the batch finishes with two additions, one repeat and two waiting files, including a separate document hold.

## Quality and effort

Count unexpected publication, lost originals, bypassed exclusions, irreversible automatic merges and any image intake during a names-only run as failures. Count requests and bytes at the server including retries. Track local reads and downloads separately.

Use harmless simulated flags to test routing. They cannot establish accuracy. Evaluate privacy misses and false alarms separately. Report document precision and recall, face suggestions accepted and rejected per person, placement errors, group membership and cover preference independently. Sample skipped cases too. Keep related frames together when separating learning and evaluation. Automatic naming stays off. Proposed evaluation targets are at least 95% recall for privacy flags, 80% precision for documents with a 90% goal and 90% agreement on grouping. These targets require separate evidence and cannot be measured with this walkthrough.

For each run record revision, platform, language, enabled checks, starting counts, simulated conditions, expected and observed outcomes, retries and Undo. Record hands-on minutes, repeated questions, unresolved files, corrections per 1,000 inputs and edit latency. Mark each case passed, failed, unavailable or untested with a reason. Keep all shared evidence fictional.
