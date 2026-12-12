---
name: album-add-photos
description: Export a family member's photos from their photo library and add them to the family album, with correct people tags, dates, duplicate checks and screening. Use when asked to upload, import or add photos for any family member.
---

# Add a family member's photos to the album

Read `AGENTS.md` and the family's settings (`config/family.json`, or `GET /api/settings.js` on the album) first: they give the site address, the member IDs and the language for titles. The site also serves a fuller walkthrough at `/upload-guide.txt`.

## Principles

- Photos travel from the person's own device straight to the home server. Never through a cloud drive, chat upload, or outside recognition service.
- Originals in the photo library are never modified or deleted.
- People tags come from the library's confirmed People cards and the person's own confirmation. Never identify anyone by appearance.
- Never invent a date, place or coordinates. Missing means missing; ask.
- Accepted by the server is not published. Published is not verified. Report only what you checked on the site.

## Steps

1. **Check tools and reachability.** Can you reach the photo library, local files, a terminal, a browser? Request `GET /api/uploads/status`; continue only when `enabled` is true. If the server is unreachable, say so. Do not expose it to the internet to fix that.
2. **Confirm the roster.** Ask the person to match the People cards in their library to the member IDs in the family's settings. Names differ between libraries. A card can contain wrong face matches: drop photos dated before that person's birth date, and tell the owner how many.
3. **Start with a sample.** Export 10 to 20 photos (old and recent, single and group, with and without location) and take them through the whole flow before doing the rest.
4. **Export per person.** From each confirmed person's card: all photos, stills only, JPEG, maximum quality, full size, with titles, keywords and location. Use the normal export with current edits, not unmodified originals. Do not make the photos smaller: the album keeps each uploaded file as the original that prints are made from, and makes its own sizes for the screen (`keepsOriginals` in `/api/uploads/status`). Files up to 40 MB are accepted. One folder per person, a new empty folder per batch:
   `<root>/photos/<member-id>/<year or all-years>/batch-001/*.jpeg`
   A group photo appearing in several people's folders is expected; the helper merges them and combines the tags. Compare the selected count with the exported count and note failures (a shortfall usually means items that exist only in iCloud).
   For more than a few hundred photos, export by script instead of the Photos menu: list each card's media item IDs, export them by ID in chunks of about 40, and check the count after every chunk. Do not resize. Check free disk space first: at full size a year can need 20 to 60 GB on the computer that exports, so work in smaller parts (a few months at a time) and stop below about 20 GB free.
5. **Export every person before uploading a collection**, so tags are combined before publication. When the library is too large for that (work year by year instead), run a tag sync after each year: send each uploaded photo's full card membership to `/api/uploads/people`. It only adds missing tags and never removes any.
6. **Upload with the helper** (`hosting/agent_upload.py`, also served at `/agent_upload.py`; standard library only, read it before running):
   ```bash
   python3 agent_upload.py upload '<root>/photos'
   ```
   It resumes if run again. Keep its state file. Never run two copies at once.
7. **Review each `family-upload-plan-<id>.json`.** These are proposals. A script may prepare the plan, but it must not publish photos that nobody screened: status `ready` means "not a duplicate, not a probable document", nothing more. For every plan:
   - exact duplicates: the server refuses them, nothing to do;
   - similar photos: follow skill `album-compact-series`;
   - suspected documents and anything sensitive: follow skill `album-photo-screening`;
   - event grouping, titles, places: follow skill `album-organize-events`;
   - trips: a trip takes only photos taken on the trip. Photos taken at home during a trip, by whoever stayed, go to the home event of their day. The server refuses them for the trip and names them; set `onTrip` only after the owner confirmed the photo is from the trip;
   - missing dates or uncertain people: ask, do not guess.
8. **Publish** the reviewed plan (`approved` set to true):
   ```bash
   python3 agent_upload.py publish '<root>/family-upload-plan-<id>.json'
   ```
   Clear events can be published while unresolved photos wait. Never create an empty event.
9. **Verify on the site:** new years, events, places and the family filter show what you expect.
10. **Clean up exported copies** only after checking three things: every file was uploaded, every batch is published, and the year shows on the site. Originals in the photo library are never touched.
11. **Record the session** in `CONTENT-LOG.md` (skill `album-record-change`) and give the person the completion report: files reviewed, photos added, duplicates skipped, photos held back by category, events created or extended, open questions.

## Large libraries: what makes it faster

- Exporting from the photo library is the slowest step (about an hour per year). Export the next year while the current one uploads.
- If every request to a `.local` address takes a minute, name lookup is the cause: resolve the address once and use the IP with a `Host` header.
- Replace a running shell script by writing a new file and renaming it; editing it in place corrupts the running copy.

## Without a terminal

Use `/upload.html` in a browser on the person's device: choose or name the event, select up to 300 photos from one event, wait for processing, set people per photo, publish, verify. Suspected documents and similar photos start unchecked; leave them unchecked unless reviewed.
