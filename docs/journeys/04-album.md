# What changes after an import

[Decisions](README.md#decisions-for-the-review) · [Import rules](02-import.md) · [Household test](05-household-test.md)

## Two privacy checks, one send approval

| Stage | Expected result |
| --- | --- |
| On the device | Apply scope and Keep out before sharing any identifier. Locally held, hidden or vetoed pictures produce no server record, digest or thumbnail. |
| On arrival | Check the received file privately. Keep privacy, document, screenshot and date issues independent. A face tag clears none of them. |
| Enabled check unavailable | Continue the import. Keep affected photos private until the check works or a parent decides. Show a disabled check as **Off**. Unavailable face suggestions only delay suggestions. |
| At app import finish | Cleared photos appear automatically. An administrator can inspect held items privately. Clearing one warning leaves all others intact. |
| Later recheck | List concerns about existing pictures privately. Offer reversible hiding. No silent change to an already published picture. |

Admin shows holds by reason, source and batch. Only **Sort imports** and the **Activity log** need the sender label. Preview the count before hiding an import. Preserve photos another import sent, retain the files and offer Undo. A sender label cannot withdraw a photo.

## Dates, events and trips

Prefer capture time, its offset and the place of capture to delivery time. Preserve date precision. For scans, retain an approximate year or request a correction. A missing date never becomes today's date by default. Use the home relevant to that year. A camera can stay home while the family travels. Missing location data alone proves neither case. Group one coherent trip across days. Consider adjacent places, travel companions and nearby events when a late picture arrives.

When two events are plausible, show both with a sample. Preview moves, splits and merges. Preserve manual boundaries, titles, covers, notes and favourites. A late picture affects only the relevant window. Undo changes only that operation.

## Copies, stacks and covers

An exact original from two libraries yields one visible photo with independent import records. A verified resize can sit in a reversible stack. Keep distinct frames accessible even if only a smile or pose changes. Similar scenery at a different occasion is weak evidence. Review groups and their covers together. Let the family expand all, pick one or more representatives, combine stacks, split, keep apart or undo. Preserve explicit choices on later imports. A person filter needs a representative that matches that filter.

Event and stack covers are independent. If a cover becomes hidden, immediately choose an eligible frame or use a neutral placeholder. Verify this in the album, search, events, maps, slideshows and [TV](../../tv/README.md). Preserve year, remote focus and return position where possible. A fresh request must never reveal hidden media. A copy already saved elsewhere is beyond the album's control.
