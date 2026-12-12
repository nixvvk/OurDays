---
name: album-organize-events
description: Name, place, merge, split and tidy events and trips in the family album, and fix people tags on uploaded photos. Use when grouping an upload into events, when asked to reorganize the album structure, or when duplicate or badly named events appear.
---

# Organizing events and trips

An event is one card in the album: a day out, a birthday, a trip. Good structure means a family member finds "that summer in Spain" in seconds.

## What makes one event

- **Day:** one occasion, usually one day and one place.
- **Trip:** several days away from home treated as one card.
- Close dates alone do not make one trip: family members may have been in different places. Join only when place, people and dates agree, or the owner confirms.
- **A trip holds only photos taken on the trip.** Photos taken at home while part of the family travelled stay in the home event of their day, even when their dates fall inside the trip.
  - With coordinates, the place decides: farther from home than the family's trip distance is a trip photo, nearer is a home photo.
  - Without coordinates, the people decide: the photo joins a trip only when it shows somebody who travelled. The travellers are the people in the trip's photos taken away from home, plus anyone who shares a photo without coordinates with one of them.
  - The person behind the camera is rarely in the photos. When a photo without coordinates shows nobody who travelled but may still be from the trip, ask the owner who went; do not decide by the dates.
- Photos without location join a neighbouring event only by adjacent dates and the same people. Never give them invented coordinates.
- **Home weeks (optional family setting).** A family with many everyday photos can group photos taken at home by week instead of by day, so the album is not cut into hundreds of tiny cards. The home places and their date ranges are in the family's settings (`homes`). Photos without location go to a trip covering that day only when they show somebody who travelled (the rule above), else to that week's home group if it has located photos, else to a "family days" week. Names people gave to a home occasion are kept in the week's notes.
- Do not split one occasion into several cards because it arrived in several upload batches. Publish the first group, then use the returned event ID as `target` for later groups.

## Titles, places, notes

- Language: the album's source language (`site.sourceLanguage` in the family's settings).
- Title written by a person or for a named occasion: what it was, in a few words ("Mia's 7th birthday", "Porto with grandparents"), without dates; the card shows them.
- Generated titles for weeks and joined trips follow the album's existing pattern, place then dates, so the cards can be told apart and the site can translate them. Write them in the album's source language.
- Place: city or area, then country. A place the owner confirms may be entered as text without coordinates.
- Notes: only what the family told you. Do not write memories on their behalf.
- Manual edits made by a family member always win. Never overwrite them with generated text.

## Before reorganizing

1. Read the current state: `GET /api/library` and `GET /api/library/year/<year>`, and `GET /api/uploads/events` for titles.
2. Write the plan as a list: which events merge into which, which photos move, which titles change. Show it to the owner for anything not obvious.
3. Prefer changes that keep an existing event ID. Old links then keep working.

## Operations on uploaded events

Available through the site's editor and the upload API (JSON `POST`, home network only):

| Need | Call |
|---|---|
| Add an uploaded batch to an existing event | publish with `target` set to that event's ID |
| Merge one uploaded event into another | `/api/uploads/events/<source>/merge` with `{into}` |
| Fold an event into another and set the result's title, place, kind | `/api/uploads/events/<source>/absorb` with `{into,title,place,kind}` |
| Move selected uploaded photos to another event | `/api/uploads/events/<source>/move` with `{into,photos,title,place,kind}`. The source may be an event of the original archive that uploads were added to; the archive's own photos cannot move. |
| See which photos sit in a trip but look taken at home | `GET /api/uploads/trips/review` (read-only: IDs, dates, member IDs) |
| Add family members to photos already uploaded | `/api/uploads/people` with `{photos}` |
| Change title, place, notes; remove or restore photos or a whole event | the Edit form on the event |

Check `hosting/shared_edits.py` and `hosting/uploads.py` for the exact fields before calling; they are the source of truth. If an operation you need does not exist, do not work around it in the database: propose the code change through git.

**The trip rule is enforced by the service.** Publishing, moving or merging photos into a trip is refused (error 400 with `tripDoubt`: photo ID and `home` or `nobody`) when the photo was taken at home, or has no coordinates and shows nobody who travelled. Put such photos into the home group of their day. Send `onTrip: true` (per photo when publishing, for the whole call when moving or merging) only after the owner confirmed that the photo was taken on the trip; the photo then keeps that confirmation. To take home photos out of existing trips, use `python3 regroup_trip_home.py` (dry run unless `--apply`; see its first lines for `--departure-days` and `--confirmed`), and record the result in `CONTENT-LOG.md`.

**Events from the original archive.** `/absorb` can fold an original event into a week or trip: the original is marked removed (reversible in the editor) and the target records what it absorbed. That is the undo path. Because it restructures another person's part of the album, do it only with the maintainer's own confirmation, from a written plan, and with a `CONTENT-LOG.md` entry.

## Rules

- Removal of photos and events is reversible in the editor. Keep it that way; never delete from the server's storage.
- Never touch the database file directly.
- One change at a time on large reorganizations, checking the site after each step.

## Afterwards

After every regroup check: the photo count per year is unchanged, no photo was lost or duplicated, images load, and titles display correctly in each site language.

Check the affected years on the site: counts, covers, places, the family filter. Record the session in `CONTENT-LOG.md`: events merged, moved, renamed, with before and after titles.
