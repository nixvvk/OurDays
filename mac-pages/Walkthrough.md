# Mac import walkthrough · Card 150

The base is [#841](https://github.com/nixvvk/OurDays/pull/841). These are action sequences reconstructed from the native views, screenshots and executed wizard transitions with invented data. The tests inject library scans and album replies. Transfer and restart checks use a separate local test album. They do not operate a physical keyboard, Photos permission prompts or live iCloud. [MacBook checks](MacBook.md) cover those gaps.

## Larger decisions, in priority order

1. **Show the last confirmed count before resuming after a restart.** In an open window the interrupted screen shows the receipt count. After reopening, the unfinished Preview shows the saved selection and Resume import without that count. This is where someone may fear duplicates. Read a verified checkpoint summary, distinguish receipts from final additions and say when a server check is needed. Keep Set aside secondary. Never infer receipts from selection size.
2. **Keep the same route on a return visit.** The greeting starts at step 1 of 5. The returning Preview uses the older sidebar and step 4 of 4. It introduces People and Rules after Family and Choose media. Import settings can reopen the older rules screen. Keep a single route through return, settings and recovery, preserving the special repair and unfinished-import gates. Avoid asking people to reconfirm unchanged choices.
3. **Make the combined selection reviewable in one place.** A named photo is in the main grid. A WhatsApp photo can appear in the separate search panel below it. A confident match contributes to the search count without an individual tick in the main grid. Give every original an inspectable selection before Send, with one total and a way to leave out a confident match. Keep unsure matches off until chosen.
4. **Consider skipping the connected confirmation when nothing needs a decision.** Connect is immediately followed by Continue for the simple saved-member case. Preserve the confirmation when the person must choose an existing library, verify an unfamiliar destination or act on a connection warning. Keep album and sender visible in Family.

## 1 · Mia imports her whole photo library for the first time

The invented library contains two photos with Mia, one from 2018 and one from 2025. All years and Photos only cover this entire library. The test album already has a member called Mia.

1. **Choose your library.** Select the suggested Apple Photos library. Click Allow access… and choose Full Access if asked. With access already granted, click Open library instead.
2. **Reading your library.** Wait for the scan. No click.
3. **Connect to the album.** Enter the album address and code. Click Connect.
4. **Connected to the album.** Check the album and sender. Click Continue. No previous library needs matching here.
5. **Who’s in your family?** Open the menu on Mia’s row and choose Family. Check the match. Click Choose media. The row checkbox alone only selects a row for bulk editing.
6. **Choose what to check.** Leave Photos only and All years selected. Click Check selection. With this short local check there is no extra decision.
7. **Preview.** Verify two photos. Click the older picture, press Space to leave it out and Escape to return. Verify one remains. Click the grey picture’s tick to restore both. Click Send to album.
8. **Sending.** Watch one bar. No click is required. **Finish.** Check additions, repeats and waiting items. Click Done.

## 2 · Alex comes back one month later

The prior import was on November 1. One December 1 WhatsApp picture in Photos has no name. The test album returns an unsure result.

1. **Sending for Alex.** Check the saved person and library. Leave Find family in photos without names enabled after reading the small-copy explanation. Click Look for new photos.
2. **Checking photos without names.** Wait for the result. Review selection now is optional while the search runs. No new person requires a Family decision.
3. **Review possible matches.** Keep In the chosen days. Click Review matches, open the photo, tick Belongs in the album and click Close. Confirm one chosen. Click Send to album. The test verifies that only the WhatsApp item enters the send selection.
4. **Sending and finish.** Wait and click Done. For the alternate route, leave the unsure item unticked and click Done instead of sending. A genuinely empty visit also has Done.

## 3 · Taylor returns after a night-time interruption

The restart fixture models an unfinished upload before handoff. The separate process test stopped after 501 unique uploads and reconciled 1,001 distinct uploads after resume and replay.

1. **If the window is still open**, check confirmed files and restore the connection. Click Resume import directly. Otherwise reopen Our Days with the original library.
2. **Sending for Taylor.** Click Review unfinished import. Let the app reread the library and reconnect. With unchanged people and album, no new Family or media choice is required.
3. **Your unfinished import.** Click Resume import. Set aside this import… is a separate recovery decision and is unnecessary here. The original selection stays locked.
4. **Sending and finish.** Wait for reconciliation. Check the album for duplicates and click Done.
5. **If the album already took over**, use Check last import or Check import progress. Follow the existing run without sending again. The separate handoff test reconciled 301 files without reading the originals.

## Small fixes in this change

The same family-search choice has one label. A mixed return names both photos and videos. An unsure-only search no longer claims there is nothing new. Empty visits have Done. Video advice points to Import settings. Review and Resume now describe distinct actions. A sealed import points to the progress check.
