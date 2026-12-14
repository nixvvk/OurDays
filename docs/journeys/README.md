# One family album, many sources

Two parents bring twenty years of pictures from separate libraries. A nickname splits one child's photos across two filters. A relative brings scans with no labels. Months after a trip a friend sends another picture, and a parent replaces a computer.

Start with [ten journeys](01-journeys.md) through this fictional household. For a short test, jump to [the replacement computer](05-household-test.md#returning-with-no-history). Can a parent add Pip's name to two old photos without uploading a single picture?

These are agreed product decisions and acceptance targets. Some features still need implementation or tests. For current behaviour see [setup](../../album/SETUP.md), [known limits](../../album/dist/known-limits.txt), the [Mac guide](../Import.md), the [Windows guide](../../windows/README.md) and the [import contract](../../album/IMPORT.md).

## Decisions for the review

| Decision | Agreed behaviour | Check |
| --- | --- | --- |
| D1 · Scope | Start with selected people. Offer an explicit wider selection and a capture date limit. Keep out wins over any selection. | J2, J6, J10 |
| D2 · Named senders | Anyone on the home network can import. An optional sender label grants no rights and needs no password or pairing. Changing names, links or profiles on existing photos requires administrator sign-in. | J3–J5, V02, V18 |
| D3 · Unavailable checks | Keep the import moving. If an enabled check cannot run, keep affected photos private until the check works or a parent decides. Show a disabled check as **Off**, never passed. | J1, V04 |
| D4 · Missing labels | Allow a deliberate folder import without labels. If a Keep out rule exists, warn once that it cannot be checked in this folder and ask for confirmation. | J6, V03 |
| D5 · Shared links | Defer provider integrations. Download permitted files and choose **Add a folder**. | J7, J9, V14 |
| D6 · Recognition | Learn on the home server. Offer suggestions for a person to confirm. Automatic naming stays off. | J8, V11 |
| D7 · Reconnect | One approval adds names and remembers verified matches. Undo reverses both. Old archive links need their own approval. Sending files is always a separate choice. | J10, V07–V09 |
| D8 · Visibility | The sender approves once in the app before import. Cleared photos appear at finish. Held photos remain private. This applies to today's apps on empty and populated albums alike. | J5, J9, V13, V15 |

## Reading guide

| Question | Where to look |
| --- | --- |
| What leaves the device? | [Import and reconnect](02-import.md) |
| What if Kit and K are the same person? | [People and pets](03-people.md) |
| What can a viewer see while a photo waits for review? | [Album changes](04-album.md) |
| What should each of the 52 inputs do? | [Household walkthrough](05-household-test.md) and [input table](household.csv) |
| How do we test failures, accuracy and effort? | [Verification](06-verification.md) |
| What can be built independently and what is deferred? | [Project tasks](07-project-tasks.md), including [date limits and named senders](07-project-tasks.md#date-limits-and-named-senders) |

Use only fictional data. Keep household exports, screenshots, names, credentials and links private. Operational instructions stay in the [setup playbook](../Agent-setup.md). The [release checklist](../Preview-3.md) applies separately.
