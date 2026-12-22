# Acceptance walkthrough for a growing album

[Decisions](README.md#decisions-for-the-review) · [Family story](01-journeys.md) · [Input table](household.csv) · [Failure tests](06-verification.md)

This specification gives expected results. Record observations separately, including unavailable capabilities. Run `node demo/test.mjs` from the repository root for the smaller [drawn weekend](../../demo/README.md). Its nine drawings have different totals.

## Set up the experiment

Use an isolated album with the [Lantern Bay roster](../../album/fixtures/lantern-bay-family.json) and harmless drawings. A and B have administrator sign-ins. Keep separate local histories for A–D and a viewer open. Simulate holds and recognition scores. Use controlled dates and locations for home day 1, an away trip on days 2–3, a simultaneous home scene, return day 4 and a separate studio session. Include a capture at least twenty years earlier.

Each [CSV row](household.csv) represents a source occurrence. Equal `byte_key` values stand for identical files. Keep the relation, expected result and target ID in the test. Never give these answers to the product. Count visible distinct pictures including expandable frames. Count image calls, image bytes and metadata calls separately.

## Run in order

| Step | Inputs | Expected results | Visible |
| --- | ---: | --- | ---: |
| J1 · Install | 0 | Restart and restore the empty test instance. | 0 |
| J2 · Apple | 10 | 6 add, 1 hold, 3 local | 6 |
| J3 · Takeout | 8 | 3 add, 1 match, 1 hold, 1 review, 2 local | 9 |
| J4 · Repair | 0 | Combine, rename, undo and reapply. | 9 |
| J5 · Concurrent imports | 6 | 3 add, 2 match, 1 local | 12 |
| J6 · Untagged folder | 6 | 3 add, 1 match, 2 hold | 15 |
| J7 · Studio folder | 5 | 3 add, 1 match, 1 local | 18 |
| J8 · Identify Rowan | 0 | Confirm 3 appearances and reject 1 lookalike. | 18 |
| J9 · Friend's folder | 4 | 2 add, 1 match, 1 hold | 20 |
| J10 · Replacement PC | 13 | 4 current, 2 names, 3 local, 1 review, 3 unverified | 20 |

The first 39 rows yield 20 additions, 6 matches, 5 private holds, 1 unresolved comparison and 7 local exclusions. Verify that A08–A10 send no metadata. Keep B05 separate from A03. Verify the union of Kit and K after J4. Race C03 and D01 in both finish orders on copies of the J5 starting state. Either can win. Require one photo and two accurate receipts.

F05 needs a date and F06 needs document review. P03 and P04 share one original. Confirm Rowan on F01, F02 and P01, reject P02 and confirm L01 separately for a four-photo filter. Verify L01 and L03 join the trip with edits intact. L04 stays private. Replay the folder without adding another visible original.

## Returning with no history

First distinguish a contract 2 baseline from the proposed update. For a separate fixture with R01–R07 previously received from one library, `known` can report seven including the hold for that library and zero for a fresh library ID. Neither result proves visible matches. Mark the following steps unavailable if the service lacks the update.

1. Start a fresh test installation with the same album and no receipts, mappings or exclusions. Confirm destination and exclusions again. Check **Not checked yet** before the album answers. Sign in as an administrator for the names-only flow.
2. Keep R08–R10 local. Compare ten inputs. Give R01–R04 and R06 verified links. Give R05 only a unique eligible byte match. R01–R03 and R06 are current. R04 and R05 lack Pip. R12 is a disputed crop. R07 (protected), R11 (new) and R13 (insufficient evidence) all return generic **Unverified**. No second hold for A07.
3. Approve two names and one new link together. Check the same IDs A04 and A05. Repeat the check for six current and zero missing names. Replay a lost reply and verify the original receipt. Undo removes just those additions, including the R05 link. The pre-existing R04 link survives. Check and apply again.
4. Require twenty visible photos, zero image calls and zero image bytes throughout. A separate ordinary import of R11 alone can bring the total to 21 outside J10. Never offer it from the comparison.

Repeat from a fresh Takeout extraction, a moved folder, a rebuilt Photos library and a second sender with the same files. Re-establish evidence for each. Test two albums with the same title, a restore between preview and apply, and an archive with and without a trustworthy old index. [Recovery rules](02-import.md#returning-without-receipts)
