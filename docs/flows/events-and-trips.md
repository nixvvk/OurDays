---
title: Events and trips flow
summary: How uploaded photos become events, week groups and trips, how a late photo joins an event, how event names are made, how merge, move, absorb and rename work, and where home places and distances are set.
type: flow
audience: [family, developer, agent]
sources: [album/hosting/uploads.py, album/hosting/trip_rules.py, album/hosting/shared_edits.py, album/hosting/event_names.py, album/plan_regroup.py, album/apply_regroup.py, album/regroup_home_places.py, album/regroup_trip_home.py, album/album_config.py, album/config/family.example.json, album/IMPORT.md, album/hosting/README.md, album/skills/album-organize-events/SKILL.md, album/test_import.py, album/test_uploads.py, album/test_admin.py, album/test_admin_review.py, album/hosting/home_rules.py, album/hosting/trip_places.py, album/hosting/trip_evidence.py, album/hosting/trip_answers.py, album/test_trip_answers.py]
verified: a408428
---

# Events and trips flow

An event is one card in the album: a day out, a home week, or a trip. When photos are imported or published, the service puts each one into an event by its date, its place and the people in it, relative to the family's home. A photo taken at home never joins a trip. A photo arriving later joins the event that already covers its day when one does. Parents can then rename, move and merge, and a name a person typed is never overwritten by regrouping.

## Who and goal

Two readers. A parent who wants new photos to land in the right cards without sorting. A maintainer or agent who must know exactly which rules place a photo and which settings change them.

## Before you start

- The family settings name the members and, for the trip rule, the homes (see "Where home and distances are set"). Without any home the trip rule is off. Photos then go by day and place only.
- Events of the first archive (the original library) arrive already formed. The rules below place only uploaded and imported photos. An archive event can receive photos but its own photos cannot be moved out one by one.
- Photos without a capture date land under **Old photos** (`unknown`), and scans of old photos can carry an explicit folder year or unknown year. The upload page can also take a typed date, and administrators can correct dates later in **Fix dates**.

## How photos become events

### Time and place

- An event has a `start` and `end` day taken from its earliest and latest photo. Adding a photo recomputes them.
- Distances are great-circle kilometres (`uploads.distance`, Earth radius 6371 km). A photo is "located" if it has `lat` and `lon` and they are not both within one degree of 0, 0 (`located`).
- "Away" means farther than `awayKm` from the home of that day. "Home" means nearer. A photo with no coordinates, or on a day with no home, is neither (`whereabouts`).

### The home rules (`UploadStore.auto_groups`)

Used by an import app's finish call (`UploadStore.import_finish`). Located photos are placed first, in date order. Then photos without a place.

| Photo | It joins, in this order |
|---|---|
| Located, at home | 1. An existing non-trip event whose day range includes the photo's day and that holds a photo within 35 km. 2. The home's week group. With `weeklyHomeGroups` false: an event of that home for the day (a run of one day). It never joins a trip. |
| Located, away | 1. A trip covering the day. 2. An event covering the day with a photo within 35 km. 3. A trip that ended the day before or starts the day after. A trip two days away counts when the photo is within `bridgeKm` of it (one empty day is bridged). 4. A new event of the away photos of this run of days. |
| Not located, a home is known, and the photo shows a member who travelled | A trip of its day that member travelled on. |
| Not located, otherwise | The only everyday (non-trip) event of that day; else the week group of that day's home; else an event of the day with no home. |
| Located, no home known for the day | An event covering the day with a photo within 35 km; else an everyday event of its place (a run of up to 3 days, at most 14 days long, photos less than 120 km apart). |

"Who travelled" (`travellers`): the members in the trip's away photos, plus anyone who shares a no-coordinate photo with one of them, repeated until no more are added.

Week group (`week`): the Monday to Sunday of that date, cut at 1 January, 31 December and the home's `from` and `until` dates. Its id is `uploaded-event-week-<home id>-<first day>`. Its title is `<home name> · <days>`, for example "Porto · 6–12 July 2026". A week group never crosses a year or a change of home. When the event with this id was joined with a trip, became a photo shoot or was deleted, new photos from home go into a week beside it, with `-2` (then `-3`) at the end of the id.

New away event: becomes a trip if it has at least 3 photos, or spans more than one day. Its id is `uploaded-event-trip-<first day>-<first 8 characters of the batch id>`. Otherwise it is a day event.

Trip rule enforcement (`trip_doubts`): publishing, moving or merging into a trip is refused (`TripDoubt`, HTTP 400 with `tripDoubt`) for a photo taken at home, or for a photo without coordinates that shows no traveller once the trip has at least 5 away photos with people (`TRIP_EVIDENCE`). `import_finish` retries up to 6 times, placing refused photos as if no trip existed. With `onTrip: true` the sender confirms a photo for the trip.

### The browser upload page, upload helper and held photos

- The browser upload page (`/upload.html`) does not ask for a plan. It puts every selected photo in the batch into the one event the person chose (an existing event or one new event).
- The upload helper (`agent_upload.py`) asks for a plan (`UploadStore.plan`, `GET /api/uploads/batches/{id}/plan`). It is more cautious: an existing event of the same day within 35 km, if exactly one; else a group of photos with the same place name, the same day or within 3 days of the last photo, at most 14 days from the first, and less than 120 km apart. The person reviews the plan file and approves it before publishing.
- A held photo added by an administrator (`UploadStore._place_held`) goes to the one event of its day that has a photo within 35 km (a photo without coordinates: the one event that covers its day). If several events qualify, the event of the look-alike photo is chosen. Otherwise it starts a new day event named "<place or Family day> · <day> <month> <year>". A trip that refuses the photo is skipped.

### Photo shoots

A photo shoot is one event on one chosen day (`hosting/photo_shoots.py`). It is made on the upload page with the event type "Photo shoot", or later with "This is a photo shoot" in the event editor.

- Every photo of the upload gets the day of the shoot. Its own time of day stays when it has one; photos without a time follow, sorted by file name. The files and the dates in `upload_files` do not change.
- The page fills in the day most photos carry, and a title. Both can be changed.
- Names are optional, so pictures of details can go in. A document, a look-alike or a private photo still waits for a decision.
- `auto_groups`, home weeks, `plan` and `_place_held` pass over the event. Only a person adds photos to it, by choosing it on the upload page.
- The mark is `"separate": true` in the event or in its saved edit. An explicit `false` in the edit wins. There is no change of the database version: Preview 5 opens such an album and treats the shoot as an ordinary event.

## How a late photo joins an event

`auto_groups` starts from every live event with photos (`everything = self.events()`), not just the new batch. So a photo that arrives weeks after the rest:

1. Is compared with existing events by day range and by distance (rows above).
2. If an event matches, the photo is added to it by its id (`target`). Its dates, cover and place are kept. `start` and `end` stretch to include the photo.
3. If the week group exists, it is reused by id. If not, it is created.
4. A photo can start a new event even when it follows an old one, if no event covers its day and the places are too far apart.

A later batch to the same occasion should use the event id returned by the first publish as `target` (skill [album-organize-events](../../album/skills/album-organize-events/SKILL.md)).

## How names of events are made

| Where the event comes from | Title |
|---|---|
| Home week group | `<home name> · <days>` |
| Day or trip made by import | `<name> · <days>`. The name is a place the album already uses within about 20 km, else the country, else "Family day" (one day) or "Family days". |
| Plan for the upload helper | `<place> · <first day> — <last day>` with dates as `YYYY-MM-DD` |
| An event a person renamed | What the person typed |

`<days>` is `uploads.span`: "4 July 2026", "7–13 July 2026", "28 June — 3 July 2026". A title the system made is marked `titleSource = auto`. A title a person typed is marked `person`. This decides what regrouping may change:

- `regroup_fields`: a move or absorb into an existing week or trip group retitles it only if its title is `auto`.
- `title_source` reads old events without a marker. A title equal to "place · dates" (or "Family day(s)") is `auto`; anything else is `person`.
- `Store.save` with a new title always marks the event `person` and drops any stored recipe and Ukrainian wording.
- Titles for web-upload-created events, entered by the browser, are marked `person`.

### The naming library (`event_names.py`)

`event_names.suggest(facts, previous)` builds a title and its Ukrainian pair from private facts about an event (dates, home or away, trip, place, season, holidays, confirmed face counts, birthdays). Patterns are `person.birthday`, `home.holiday`, `trip.holiday`, `trip.route`, `trip.long`, `trip.weekend`, `trip.back`, `trip.season`, `day.out`, `home.guest`, `home.season` and `plain`. A title is at most 40 characters in both languages and never equals the previous event's title. Wordings come from `album/locales/event-names.json`; the first wording is chosen by a hash of the event key so repeats vary.

Nothing in the album service calls `suggest` or the helper `store_suggestion` today. Only the tests do. Event titles in the running album come from the table above.

## Steps for a parent

| Person does | System does |
|---|---|
| Imports photos from an import app. | `import_finish` places every cleared photo with `auto_groups` and returns the events that received photos, with `new` for events created. See [import flow](import.md). |
| Opens an event and edits title, place or notes. | `POST /api/admin/events/{id}` (`Store.save`) with the event `revision`. A stale revision gets 409 "Someone else changed this event". A title makes the event `person`. |
| Merges one uploaded event into another. | `merge_event`: moves all photos, removes the source row, applies the trip rule when the target is a trip. Route `POST /api/uploads/events/{source}/merge`. |
| Moves some photos to another event, or to a new one. | `move_photos`: for uploaded photos only. A new `uploaded-event-…` id with a title creates the event. Route `POST /api/uploads/events/{source}/move`. |
| Folds a whole event into a week or trip group. | `absorb_event`: the target must be `uploaded-event-week-…` or `uploaded-event-trip-…`. An archive event is marked removed (reversible) and recorded in the target's `absorbed` list. Route `POST /api/uploads/events/{source}/absorb`. |
| Adds family names to photos already uploaded. | `UploadStore.add_people`, `POST /api/uploads/people`. |
| Asks which photos in a trip look like home photos. | `GET /api/uploads/trips/review` lists them. Read-only. |

The `/api/uploads/...` routes above need no administrator sign-in. They accept requests from the home network's own names only (see [IMPORT.md](../../album/IMPORT.md)).

There is no separate "split" operation. To split an event, move the photos you want out into a new event (`move`), giving it a new `uploaded-event-…` id and a title. A split by time or place is done by choosing the photos first.

### What survives a regrouping

| Item | Survives? |
|---|---|
| Hidden photos | Yes. `hiddenPhotos` travels with the photos on move, merge and absorb. |
| Stacks of similar photos | Yes. A stack that moves whole goes along. A split stack stays with its shown photo and keeps the frames on that side. With fewer than two frames left, it ends (`stacks_follow`). `shared_edits.py stacks-relink` repairs stacks left behind by older moves. |
| A title a person typed | Yes. Regrouping never changes a `person` title (`regroup_fields`). |
| Notes | On absorb, the source's title and notes are appended to the target's notes. On move, notes stay with the event. |
| Event cover | Kept if still in the event. After a move or merge, if the cover left, the first photo by time. After an absorb, the absorbed event's cover if it moved in, else the first photo. A cover chosen with "Event covers" belongs to the event id. If that photo leaves, the first photo is shown. |
| Photo place | The photo takes the new event's place when the event has one. A photo with coordinates keeps its own place when the event has none. |
| People tags and face decisions | Yes. They belong to the photo id. |
| Archive photos | Stay in their archive event. They cannot be moved. |
| Event ids | An absorbed archive event keeps its id as a removed event. Restore it in "Removed events". |

## Where home places and distances are set

| Setting | Meaning | Default | Allowed |
|---|---|---|---|
| `homes` | Where home is, per period: `id`, `name`, `place`, `lat`, `lon`, `from`, `until` (dates or null) | none | up to 50. Each needs `lat`, `lon`. |
| `grouping.awayKm` | Farther than this from home is "away" | 60 | 1 to 1000 in the service, 1 to 2000 in `album_config` |
| `grouping.bridgeKm` | Distance that lets a trip bridge one empty day | 300 | 0 to 20000 |
| `grouping.weeklyHomeGroups` | Group photos taken at home by week | true | true or false |
| `grouping.coastKm` | Coast tolerance when naming a country from coordinates | 25 | 0 to 200. Family settings file only; `homes-set` does not store it |

How they reach the service today:

1. The maintainer keeps them in `config/family.json` (see `config/family.example.json`, which uses made-up homes). `album_config.py` checks the file and also rejects overlapping home periods.
2. The maintainer runs `shared_edits.py homes-set FILE` on the server. It stores `homes`, `awayKm`, `bridgeKm` and `weeklyHomeGroups` in four rows of the `settings` table (`grouping.homes`, `grouping.awayKm`, `grouping.bridgeKm`, `grouping.weeklyHomeGroups`). It prints only the number of homes. Run it again when the file changes. A file with no homes turns the rule off.
3. At run time the database rows win over the family settings file (`UploadStore.trip_settings`, `group_settings`). On the server, the file in the web root has no homes, so the database is the only source.
4. `GET /api/uploads/status` field `tripRule` says whether homes exist. No public answer says where home is.
5. Signed-in administrators can also view and edit private home places and grouping rules directly on the admin page under **Homes and trips** (`GET/POST /api/admin/homes*`), previewing affected photo and event counts before applying and undoing the latest change. Public settings and browsers still never receive home places.

### Regrouping an existing album

Four scripts in `album/` work through the service's own routes. All are dry runs unless `--apply` is given, and all read the server address and homes from `config/family.json`.

| Script | What it does |
|---|---|
| `plan_regroup.py [--base URL] [--out PATH]` | Read-only. Finds each trip (days with photos farther than `awayKm`, joined across one day, or two days if the places are under `bridgeKm`; at least 3 away photos or an existing trip). Adds no-place photos that show a traveller. Proposes a title and a target. Writes Markdown and JSON. |
| `apply_regroup.py PLAN.json [--apply]` | Applies a plan through `absorb` and `move`. Skips a trip whose events changed since the plan. Leaves events a person edited, and archive events that are only partly in the trip. |
| `regroup_home_places.py [--apply]` | Moves photos with coordinates near home, from events with no place, into that week's home group. |
| `regroup_trip_home.py [--departure-days] [--confirmed EVENT …] [--apply]` | Moves home photos out of trips into the home group of their day. |

## Diagram

```mermaid
flowchart TD
    A[Cleared photo with date] --> B{Has coordinates?}
    B -- yes --> C{Away from home?}
    B -- no --> D{Shows a traveller?}
    C -- no, at home --> E{Event of that day within 35 km?}
    E -- yes --> F[Join that event]
    E -- no --> G[Home week group]
    C -- yes --> H{Trip covers day or is adjacent?}
    H -- yes --> I[Join the trip]
    H -- no --> J[New event, trip if 3 photos or 2 days]
    D -- yes --> I
    D -- no --> K[Only everyday event of day, else week group]
```

## What can go wrong and what the person sees

| Problem | What happens |
|---|---|
| A home photo is sent into a trip | 400 with `tripDoubt`. Choose another event, or confirm with `onTrip`. |
| A photo has no date | It lands under **Old photos** (`unknown`) with its original preserved; year-only photos land in their year without inventing 1 January. Administrators can also adjust dates later in **Fix dates**. |
| The index is not ready | "The existing album index is still being prepared". |
| Event edited by someone else | 409. Copy your text and reopen the editor. |
| An archive photo is moved | "Only uploaded photos can be moved; photos of the original archive stay in their event". |
| Trip named at country level | Known limit: a new trip is named after the country unless a place within about 20 km is known. |
| People who travel apart on the same days | They end up in one trip. Known limit. |
| Coastal photos have no place name | The country outline can miss coast points. `regroup_home_places.py` moves such photos home. |

## How to undo

- Move photos back with `move`, using `onTrip` if the trip rule refuses.
- An absorbed archive event: restore it in "Removed events" (`POST /api/admin/restore-removed-event`). The target keeps an `absorbed` record.
- A removed event or hidden photos: restore from the admin page.
- A wrong title: edit it. A person title is final.

## Code and routes involved

- `album/hosting/uploads.py`: `auto_groups`, `plan`, `import_finish`, `_publish`, `_place_held`, `merge_event`, `move_photos`, `absorb_event`, `trip_review`, `save_homes`, `stacks_follow` (with `album/hosting/trip_rules.py`: `trip_doubts`, `travellers`, `whereabouts`, `home_on`, `span`, `title_source`, `regroup_fields`), `trip_settings`, `group_settings`.
- `album/hosting/store.py`: `Store.save`, `store_suggestion`. `album/hosting/edit_rules.py`: `apply_title`. `album/hosting/shared_edits.py`: `Admin.stack_relink`, command `homes-set`.
- `album/hosting/event_names.py`: `suggest`, `render`, `Facts`, `Person`.
- Routes: `POST /api/admin/events/{id}`, `/api/uploads/events/{id}/merge`, `/absorb`, `/move`, `GET /api/uploads/trips/review`, `GET /api/uploads/events`, `/api/uploads/batches/{id}/plan`, `POST /api/import/batches/{id}/finish`.
- Tests: `album/test_import.py` (`test_photos_taken_at_home_gather_in_the_week_of_that_home`, `test_photos_taken_away_start_a_trip_and_home_photos_stay_at_home`, `test_a_trip_the_album_has_takes_the_photos_of_its_days_and_the_days_next_to_it`, `test_without_weekly_groups_a_day_at_home_is_its_own_event`), `album/test_uploads.py` `TripRuleTests`, `album/test_admin_review.py` `StackFollowsPhotoTests` and `HiddenFollowsPhotoTests`, `album/test_shared_edits.py` `EventNameTests`.
