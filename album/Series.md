# Compact similar photos

> **Legacy design note.** For current series grouping, five-width training rounds, expandable stacks and reversible runs on `main`, read [`docs/flows/series.md`](../docs/flows/series.md) and [`docs/flows/training.md`](../docs/flows/training.md).

In **Admin → Photo tools → Similar photos**, choose **Group similar photos**. An administrator starts the first pass. Opening a page never starts an album change. The comparison continues on the server if you leave the page. Return to see the questions. Run again after importing more photos.

An automatic step changes the album layout only. Expand a stack to see every original. Favourites, event covers, captions and manual choices have priority. Someone who decides to show a stack separately will not have the same photos grouped again. An explicit manual hide still moves a photo to Hidden.

## What the pass compares

Within each event, use the same tagged people and a short capture interval, with a distance veto for far-apart coordinates. Every candidate must match a common shot. A burst can still belong together after camera movement if at least four shots share a similar colour distribution. Photo-level tags may be incomplete. Missing location or incorrect clocks reduce the evidence.

Earlier stacks participate as complete units. Rank covers by protection, sharpness and changes in framing. When an optional private People index exists, compare the largest face's position, scale and local contrast around eyes and mouth in the previews. These are imperfect cues for expression and pose. The service never infers an emotion. It reads no face vectors and keeps no patches. Without an index, the same pass uses only existing photo and scene information.

Choose up to three distinct covers for a compatible group. Leave clearly distinct photos separate. Send borderline groups to Similar frames, where the parent can make an explicit choice. Decisions in the all-years view trigger another pass after ten answers or the last group. A manual rerun learns sooner. Question counts measure workload. They cannot establish accuracy.

**Undo the last automatic run** in the stacks section restores its previous stack layout, including older stacks that were combined. Changing a cover, moving or deleting a member, or deciding about a stack can invalidate that snapshot. Check the result before the next automatic run. Keep normal backups.

## Learning without pooling household data

The product starts from a small shipped model of whether a family wants several pictures. The starter coefficients are aggregate values. They contain no image, name, face vector, date or album identifier. New households can use it right away. The model adjusts its bias from early explicit decisions and fits weights once enough examples of both answers exist. The input is the household's review history, including corrections. Automatic choices never count as a vote. Choosing a particular cover protects it. The model does not yet predict which expression a person prefers.

There is no telemetry or sharing path. For a future opt-in programme, first test a candidate on held-out households and time periods. Separate agreement on grouping, the number of covers and the chosen covers. Audit random automatic outcomes with owners, including rejected groups. Corrections alone are a biased sample. Before adding any upload, design household-level contribution bounds, minimum cohort sizes, independent privacy review and withdrawal. Never submit images, face prints, ordered histories, per-photo features or private model files.
