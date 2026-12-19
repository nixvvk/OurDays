# Series that learn from corrections

> **Legacy design note.** Series learning, five-width short rounds, held-out event validation and reversible runs are implemented on `main`. For current behaviour, read [`docs/flows/series.md`](flows/series.md) and [`docs/flows/training.md`](flows/training.md). This page is kept as historical design background and acceptance-scenario context.

A stack displays one representative image and keeps every alternate accessible. People should only need to answer genuinely doubtful questions. Provide an initial grouping model so a new family can browse immediately, then learn locally from actual choices.

## Separate signals

| Action | Interpretation |
|---|---|
| Confirm one stack | One tile is sufficient. Keep every alternate. |
| Show several frames | The family wants several pictures visible. They can still be the same moment. |
| Split different moments | Preserve the rejected grouping. |
| Choose B over A as cover | Prefer B to A in that context. Pin the choice now. Keep the grouping unchanged. |
| Ignore or skip a suggestion | No training signal. |
| Undo a decision | Invalidate its evidence and schedule a new fit. |

## Baseline and updates

Start with capture intervals, aspect ratio, perceptual similarity, color and confirmed people. Compare candidates with a common representative to avoid long chains of loosely related photos. For a candidate group, use frame count, maximum and mean hash distance, maximum and mean color difference, duration and longest pause. A small logistic model can estimate how often more than one picture should remain visible.

Train cover preferences separately against a sharpness fallback. Favor deliberate human choices. Avoid giving an automatic cover the status of an explicit decision. Uncertainty about a cover alone should not force another review if the grouping is clear.

Ship versioned baseline parameters only after checking their provenance. Keep personal decisions and imagery local. Preserve earlier reviews on migration. Journal user decisions with revision IDs and coalesce training after a review session. A background update should validate against held-out events, keep the previous version if quality falls and affect only future or undecided groups.

Do not change existing manual choices, expand import permissions or delete originals based on model output. Keep household preferences and individual preferences separate when identities are available.

See the [acceptance scenarios](../Fixtures/Series-Cases.json). They describe future behavior and are independent of the import checks.
