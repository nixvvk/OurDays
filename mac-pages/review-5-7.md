# Mac import review · Steps 5–7

Reviewed [de1834e](https://github.com/nixvvk/OurDays/commit/de1834e1eb3f4f307c6d7120e31cb7d5f2e0688d) with invented items. [Screens in both languages](README.md) include a tall window and the damaged-file warning.

## 5 · Preview and return

- **Privacy, fixed.** Untick a photo, change its edit time, restore the album, then reopen. The old key lost the omission on either change. The wizard checks now keep it out. Old generation records are combined, including when each contains different omissions. A second library, a second album and a video with the same ID remain independent.
- **Connecting later, fixed.** Untick before connecting, with a blank destination or only the server address. The first matching connection moves those omissions to the album ID. Tick once and reopen. The obsolete address record no longer undoes the choice.
- **Damaged choices, fixed with a review requirement.** Invalid JSON is preserved under a new name. The grid warns that all items are ticked again. The test checks the original bytes and saves another omission. An inaccessible file must block review. A failed write must leave the previous tick unchanged. A person who overlooks the reset warning could still send an item previously left out. There is no separate confirmation.
- **Layout.** Compare Preview and Tall window. The grid grows vertically. Settings, notes and Details share its left edge. Grey items stay visible. Keep out still wins over a saved tick. Test moving focus out of the nested scroll area with the keyboard on a physical Mac.

### Scrolling and tick response

A local optimized SwiftUI harness hosted the app’s preview at 1,000 × 694 points, stepped the inner scroll view by 94% of its height to the bottom, and counted unique IDs. Each thumbnail request allocated a fresh filled 456 × 308 RGBA bitmap. Weak references tracked live images. The process started at 84 MiB resident and ended at **97 MiB** after a 350 ms settling interval, with **5 live images** and **20,000 distinct IDs** seen. Highest periodic sample was 121 MiB. Real PhotoKit and iCloud caches can differ.

Seven activations alternated 20,000 and 19,999. From the visible checkbox binding through persistence, SwiftUI count change and a window display pass, times in ms were 40.1, 29.9, 34.1, 22.2, 31.2, 23.0 and 25.7. Median **29.9 ms**. This excludes physical input and screen refresh. The first run before reducing repeated selection lookups took 54.6–79.3 ms. Both runs toggled one item. The cost of writing thousands of previous omissions remains unmeasured.

## 6 · Search on a later import

- **Privacy, fixed.** Remove a name from a previously omitted photo. It can become eligible for the small-copy search. A new wizard test uses two unnamed photos and fails if the omitted ID reaches the reader. Both date-range and whole-library counts are one.
- **Consent and recovery.** Turn off search before checking, leave and return. The wizard checks cover opt-out persistence, unsupported albums, no code, videos only, learning, unsure answers, stopping after eight answers and finishing during preview. Turning off search cannot recall copies already transferred.

## 7 · Send and finish

- **Premature close.** Confirm every upload without sealing. Closing advice must stay hidden. The outcome tests require explicit handoff and still disallow early closure for mixed media.
- **Misleading totals.** Retry with receipts overlapping added and waiting outcomes. Tests check separate counters, failures, exclusions and a mismatched total. A retry clears the upload estimate. Waiting can still require family review after the transfer finishes.
- **Recovery.** Stop immediately or fail verification. Resume stays restricted to a permitted selection. The app shows one progress bar and gives Done the primary position after completion. Earlier process-level synthetic checks verified 501 uploads at interruption and 1,001 distinct uploads after resume and replay.
- **Remaining device checks.** Exercise live Photos edits and cloud downloads, inaccessible files, full keyboard navigation, VoiceOver and a real mixed video transfer on macOS 14. Check late thumbnail callbacks during rapid resize and reconnect after a lost acknowledgement with real album storage.
