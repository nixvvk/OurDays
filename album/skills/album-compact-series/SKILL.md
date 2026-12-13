---
name: album-compact-series
description: Reduce bursts, repeated shots and near-identical photos to the best frame so the album stays readable. Use when reviewing similar photos in an upload plan, or when an event has long runs of almost the same picture.
---

# Compacting series of photos

Ten frames of the same moment make an event harder to enjoy. Keep the moment, drop the repetition. Nothing is deleted: hidden frames stay in the owner's library and can be restored.

## What counts as one series

All of these together:
- taken within about a minute of each other;
- the same tagged family members;
- the same framing and scene (similar composition and colours);
- each frame close to the frames just before it. A long burst is one series even when its first and last frames differ; a family usually prefers to see it whole and choose.

Different expressions that each tell something (the laugh and the surprise) are different moments. Keep both.

## Choosing the frame to keep

In this order:
1. A frame someone already chose: an event cover, or a photo with a note. Never replace it.
2. Everyone's eyes open and faces visible.
3. Sharpest, with the least blown-out or blacked-out area.
4. Highest resolution.

An algorithm can rank sharpness. It cannot tell which frame the family loves. When two frames are close and the difference is expression, keep both or ask.

## How much to keep

- 2 to 4 near-identical frames: keep 1.
- A long burst (sport, jumping, blowing out candles): keep 1 to 3 that show the sequence.
- A posed group photo taken several times: keep the single best; a second only if different people look good in each.

## Where to apply it

**With local screening enabled.** Check `privacyGate` in upload status. Exact copies are skipped. A privacy or document hold needs review. Eligible near matches can join an event. A matching resize or re-encode may be stacked during publication. Real variations belong in **Similar photos → Review groups**. Use **Groups and covers** there to inspect the frames, choose another cover or show all separately. Keep manual decisions. Do not remove photos to resolve a possible repeat. See [the import flow](../../IMPORT.md).

**Without local screening.** The server marks a candidate `similar` when it resembles a photo already in the album or in the same upload. Compare the previews:
- same moment, existing one is as good or better: leave the candidate out;
- same moment, candidate is clearly better: publish it with `differentPhoto: true` and remove the weaker one in the event editor;
- genuinely a different moment: publish with `differentPhoto: true`.
Exact duplicates are refused by the server; nothing to do.

**In an event already published.** Use the event editor: remove the extra frames (reversible) and save. Removed photos stay listed under the year's removed photos and can be restored.

## Bulk mode for a whole album

Do not hide series in bulk yourself. In December 2026 an agent hid 397 frames at once from a summary and samples; the family could not check each choice and returned most of them in bulk.

Series across the album are reviewed by an administrator on the admin page, under "Similar photos":

1. “Review groups” opens the wider review across all years. “Refresh groups” checks again. It compares visible photos within the same event, using looser visual limits for shots up to ten seconds apart and closer matches up to one minute apart.
2. All frames start selected to stay. Unselect the frames to hide, confirm, or use “Different moments” to keep the whole group. “Review later” moves on without saving a decision.
3. Choices are shared with the event review. Previously hidden photos stay outside the wider queue. The original standard review history remains available in the database.

An agent's part is to tell the family member that series are waiting there, and to tune the finder from the recorded decisions when asked.

## Afterwards

Record in `CONTENT-LOG.md`: event, how many frames were in series, how many kept. If the owner disagreed with choices, note the pattern so the next session does better.

## Automatic stacks

Near-identical photos are stacked by the album itself: one photo shows, the others stay one tap away, nothing is hidden. An agent does not hide series and does not need to pick frames.

- After an upload, an administrator can press “Group similar photos” on the admin page; an agent with server access may run `shared_edits.py stacks-auto --apply` (see `hosting/README.md`) and must record it in `CONTENT-LOG.md`.
- Corrections belong to an administrator on the admin page: show another photo, show all separately, or hide the others. Each correction teaches the album how many frames this family keeps.
- Do not edit the `photo_stacks` table by hand.
