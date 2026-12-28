---
title: HTTP API of the album service
summary: Every route the album service answers, who may call it, what it takes and returns, and the rules that apply to all routes.
type: reference
audience: [developer, agent]
sources: [album/hosting/shared_edits.py, album/hosting/uploads.py, album/hosting/trip_questions.py, album/local_album.py, album/home_album.py, album/IMPORT.md, album/hosting/README.md, album/test_admin.py, album/test_admin_pages.py, album/test_uploads.py, album/test_shared_edits.py, album/test_import.py]
verified: bdb664e
---

# HTTP API of the album service

The album service answers `GET` and `POST` requests under `/api/`. It sends JSON, except for photos, audio, archives, scripts and one certificate. The service itself serves no pages. The program that starts it (`local_album.py`, `home_album.py`) or a web server in front of it hands out the pages.

For the parts behind these routes see [the album service](../parts/album-service.md). For the tables they read and write see [the data model](data-model.md). For the import exchange, [album/IMPORT.md](../../album/IMPORT.md) is the contract. This page summarises it.

## Rules for all routes

### Who may call

| Caller | Meaning |
|---|---|
| Anyone | Any device that reaches the album on the home network by one of its own names. There is no sign-in. |
| Administrator | A signed-in administrator, from a home-network address. Every `/api/admin/*` route except the four in "Sign-in" needs this. |
| This computer | Not a route property. `home_album.py --this-computer-only` binds the service to `127.0.0.1`, so every route is then reachable from this computer only. |

The service trusts the home network. The "Anyone" routes can add, move and favourite photos and change event texts. They cannot return hidden photos, restore removed events or delete for good. Those need an administrator.

### Host and Origin checks

Every request, `GET` or `POST`, is checked first by `Handler.allowed`.

- The `Host` header (port ignored) must be one of the album's names. They come from the family settings (`hosts`, or `server.url`, `server.host`, `server.otherHosts`) plus `localhost` and `127.0.0.1`. `home_album.py` adds this computer's own names and its network address. Any other host gets `403 {"error": "Invalid site address"}`.
- An `Origin` header, when the browser sends one, must use `http` or `https` and its host and port must equal the `Host` header. Otherwise `403 {"error": "Invalid request origin"}`. A request without `Origin` passes (scripts, import apps).
- When the album serves HTTPS itself (`--https`), an `Origin` that is not `https` is refused with the same error.
- `home_album.py` also refuses a caller whose address is not a home-network address (loopback, `10/8`, `172.16/12`, `192.168/16`, `169.254/16`, IPv6 loopback, `fc00::/7`, `fe80::/10`): `403 {"error": "The album answers on the home network only"}`.
- Administrator and write routes check the caller address again (`Handler.from_lan`). Forwarded headers (`X-Forwarded-Proto`, `X-Forwarded-For`, `X-Real-IP`) are trusted **only from a loopback peer (`127.0.0.1` / `::1`)** — a proxy in a bridge-networked container or on another LAN host is refused with `403` unless it shares loopback with the service. If `X-Real-IP` or `X-Forwarded-For` is present and any address in them is not a home-network address (loopback, RFC 1918, link-local, IPv6 ULA), the answer is `403 {"error": "This page is available only from the home network"}`. In `home_album.py`, `--proxy-url` enforces single-hop loopback forwarding (`X-Forwarded-Proto: https`, one home `X-Forwarded-For`, matching `Host`), and without `--proxy-url` any `X-Forwarded-*` or `X-Real-IP` header is rejected with `403`.

### Methods and paths

- Only `GET` and `POST` exist on `/api/*` (`local_album.py` and `home_album.py` also answer `HEAD /tv.html` for the TV launcher). Any other method (`HEAD`, `PUT`, `DELETE`) gets Python's standard `501` page, not JSON.
- The query string is ignored by routing, except where a route lists query parameters.
- A path that matches no route gets `404 {"error": "Not found"}`. A trailing slash is a different path.
- An unsigned request to any `/api/admin/*` path that is not one of the three sign-in routes gets `401`, even when the path does not exist.
- When the service runs without uploads, the upload and import `GET` routes answer `404 Not found`. The upload and import `POST` routes answer `404 {"error": "Uploads are not enabled yet"}`.

### Request bodies

- Every `POST` that carries data sends `Content-Type: application/json`. Anything else gets `415 {"error": "JSON required"}`. Three routes use other formats. The upload file route and the video route send raw bytes (see "Upload a file" and "Videos in pieces"). Adding music sends `multipart/form-data`.
- The body must be a JSON object. Otherwise `400`.
- `Content-Length` must be present and greater than 0. A missing or zero length gets `400` with "Request too large" or "Invalid request size".
- Limits in bytes:

| Route | Largest body |
|---|---|
| `POST /api/favourites` | 1,024 |
| `POST /api/download`, `POST /api/admin/events/<id>` | 131,072 |
| `POST /api/import/known` | 1,048,576 |
| Other upload and import JSON routes | 262,144 |
| `POST /api/uploads/batches/<batch>/files` | the file, 1 byte to 40 MB (41,943,040 bytes) |
| `POST /api/import/batches/<batch>/videos/<video>/bytes` | one piece, 1 byte to 8 MB (8,388,608 bytes) |
| `POST /api/import/batches/<batch>/videos`, `.../cancel` | 65,536 |
| `POST /api/admin/import/update/preview`, `/api/admin/import/update/apply` | 2,097,152 |
| `POST /api/admin/turns` | 524,288 |
| `POST /api/admin/held/add-many` | 196,608 |
| `POST /api/admin/restore-many`, `/delete-many`, `/review/decide` | 131,072 |
| `POST /api/admin/homes/preview`, `/api/admin/homes/apply` | 524,288 |
| `POST /api/admin/homes/place` | 65,536 |
| `POST /api/admin/members`, `/api/admin/import/members`, `/api/admin/pets`, `/held/decide` | 32,768 |
| Every other `POST /api/admin/*` | 4,096 |

### Responses and errors

- Every answer is JSON with `Content-Type: application/json; charset=utf-8`, except the photo, archive, script and certificate routes named below.
- An error is `{"error": "<an English sentence>"}`. Upload routes add `"tripDoubt"` when the trip rule refused photos (see "Publish a batch").
- Status codes by group:

| Group | 400 | 403 | 404 | 409 | Other |
|---|---|---|---|---|---|
| Event saves, favourites, download | a value is wrong | not allowed for a non-administrator | unknown event, photo or token | event changed by someone else (`/api/admin/events/`) | `415` not JSON; `500` unexpected |
| Uploads and import | a value is wrong, or the album cannot do it now | Host or Origin | unknown batch, event, photo or video transfer | a piece of a video starts at the wrong place; the answer has the right `offset` | `415`, `500`; GET routes: `503` for any other failure |
| Administrator | a value is wrong (`ValueError`, `TypeError`) | wrong password; not from the home network | unknown or no longer waiting | the data changed since the page loaded; the answer text is always "The event has just been changed. Refresh the page and try again." | `401` not signed in; `415`; `429` too many wrong passwords; `503` sign-in not set up or the photo index is still being prepared; `500` |

### Sign-in cookie

- `POST /api/admin/login` and `POST /api/admin/setup` set a per-album cookie `album_admin_<port>=<token>` (or `album_admin_<port>_<id>=<token>` using the first 8 hex characters of `albumId` when uploads are enabled) with `Path=/api/admin/`, `HttpOnly`, `SameSite=Strict` and `Max-Age=43200` (12 hours), so two albums on the same host do not sign each other out. For compatibility with import apps up to Preview 4.4, the same response also sets `album_admin=<token>`; each album reads its own cookie first, and `POST /api/admin/logout` clears `album_admin` only when it holds the token of the ending session. `Secure` is added when the album serves HTTPS or the request has `X-Forwarded-Proto: https`.
- The token is random (32 bytes). The service keeps only its SHA-256 hash. A named sign-in goes on after a restart, until its 12 hours are over ([the sign-ins file](data-model.md)). A sign-in with the shared setup password is kept in memory only and ends with a restart.
- The cookie is sent only to paths under `/api/admin/`. Every administrator answer carries `X-Robots-Tag: noindex, nofollow`.
- Changing a password ends the administrator's other sessions. A password set with `add-admin` in the terminal ends all of them, also while the album runs. Removing an account ends its sessions, and restoring a backup ends every session. Adding the first named administrator ends all sessions.

### Rate limits

The only limit is on passwords. Five wrong passwords within 15 minutes, from any device, in the sign-in form or in a form that asks for the current password, answer `429 {"error": "Too many wrong attempts. Wait 15 minutes."}` to every later attempt until the oldest failure is 15 minutes old. Each wrong password also waits 1 second before it answers. A restart clears the count.

There is no limit on the number of requests, uploads or downloads.

### Caching headers

| Answer | `Cache-Control` |
|---|---|
| JSON answers, downloads, `/api/tls/ca` | `no-store` |
| `/api/settings.js` | `no-cache` |
| `/api/upload-media/...` photos and videos | `private, no-store` |
| `/api/admin/media/...`, `/api/admin/held-media/...`, `/api/admin/people/<n>/crop`, `/api/admin/people/<n>/picture` | `private, no-store` |
| Static files from `local_album.py` and `home_album.py` | `no-store` |

Every service answer also carries `X-Content-Type-Options: nosniff`.

### Photo ids

A photo id in a path or body matches `[A-Za-z0-9_-]{1,160}` unless a route says otherwise. Photos of the first archive keep the ids the archive gave them. An uploaded photo has the id `upload-<32 hex digits>`.

## Album

### GET /api/admin/events/<event id>/nearby

The events closest in date to this one, for "Merge with another event" in the album's event editor: at most 8, nearest first (overlapping dates count as 0 days apart).

- Who: a signed-in administrator. Needs the home album service (404 otherwise).
- Answer: `{"events": [{id, title, titleSource, titleUk?, start, end, kind, photos, videos, days}], "canSeparate": bool}`. `photos` counts the visible photos and videos together, `videos` only the videos; `canSeparate` says this event is the result of a merge that can still be undone.

### POST /api/admin/events/<event id>/merge

Joins the event `with` into this one: `{"with": "<other event id>"}`. The result keeps this event's title, place and description; the other's description follows under its title; the photos of both, their hidden photos and their stacks come along; a trip stays a trip. When neither event is a week or trip group, a new one is made and both are taken into it. Album events are only marked removed. Everything touched is kept for "separate".

- Who: a signed-in administrator.
- Answer: `{ok, id, start, end, photos}` with the id of the merged event. 400 for the same event twice, 404 for an unknown or removed event.

### POST /api/admin/events/<event id>/separate

Undoes the latest merge into this event, body `{}`: the two events come back exactly as they were. 404 if there is nothing to undo; 409 if the merged event was changed since (its photos, title, notes or saved edit), so nothing is lost.

### GET /api/admin/places

Places whose name starts like `q` (at least 2 letters, up to 80), from the place list that ships with the album (`locales/places.json.gz`: cities of 15,000 people or more, their regions and large islands, English and Ukrainian names). Russian and Ukrainian spellings meet by their letters. Nothing is asked of an outside service.

- Who: a signed-in administrator.
- Answer: `{"places": [{kind, name, nameUk, region, regionUk, country, lat, lon}]}`, at most 8, best match first. `kind` is `city`, `region` or `island`; `country` comes from the album's own world map.

### GET /api/health

- Who: anyone.
- Response: `{"ok": true, "version": "<album version>", "schema": <database schema number>, "service": "family-album-edits", "photoRemoval": true, "eventRemoval": true, "uploads": <true when uploads are enabled>, "adminPage": true, "processingFailed": <boolean>}`. The flag indicates a terminal background failure. It does not disclose job details or affect reachability. Older services may omit it.
- Codes: `200`.

### GET /api/settings

- Who: anyone.
- Response: the album's name and members as the pages need them.
  - `site`: `title`, `caption`, `uploadNote`, `oldPhotosTitle` (each `{language: text}`), `festive` (boolean), `design` (`light`, `dark` or `christmas`), `languages` (list), `sourceLanguage`.
  - `members`: a list of `{"id", "name": {language: text}, "aliases": [...], "group"}`, plus `"kind": "pet"` for a pet and `"album": false` for a relative or friend who is recognised but kept out of the album's people filter and the TV.
- Values changed on the admin page replace the values of the family settings file. Birthdays are never included.

### GET /api/settings.js

- Who: anyone.
- Response: JavaScript, `window.AlbumSettings = <the answer of /api/settings>;`. Every page loads it before it draws.
- Content type `text/javascript; charset=utf-8`.

### GET /api/album-edits

- Who: anyone.
- Response: `{"edits": {"<event id>": {...}}, "photoRemoval": true, "eventRemoval": true, "downloads": true}`.
- Each edit holds what was saved for an event: any of `title`, `place`, `notes`, `hiddenPhotos`, `deleted`, `titleSource`, `titleUk`, plus `revision` and `updatedAt`. The internal `titleRecipe` is left out.
- The list of hidden photo ids is public here, so the editor can save. Their images are not served.

### POST /api/events/<event id>

The old address for event edits, before editing became administrator-only. It answers 401 "Sign in on the admin page to edit events." for everyone and changes nothing. Use `POST /api/admin/events/<event id>`.

### POST /api/admin/events/<event id>

Saves a change to one event. The id is percent-decoded. An old id that the archive redirects is mapped to its new id.

- Who: a signed-in administrator (the admin cookie). Anyone else gets 401, and the album page shows no Edit button to visitors. The old address `POST /api/events/<id>` answers 401 for everyone.
- Request fields (any subset, at least one besides `revision`):

| Field | Rule |
|---|---|
| `revision` | required integer, 0 or more: the `revision` the editor last read. |
| `title` | text up to 160 characters, not empty after trimming. Saving it marks the title as written by a person and drops any automatic wording. |
| `place` | text up to 160 characters. |
| `placeAt` | `{lat, lon}` of a place picked by name (latitude −90..90, longitude −180..180, rounded to 4 decimals), or `null` to take it away. While set, photos of the event without their own location are shown there (`locatedBy: "event"`) and counted in its country. Photos with coordinates keep them. |
| `notes` | text up to 20,000 characters. |
| `hiddenPhotos` | list of up to 20,000 distinct photo ids of this event. |
| `deleted` | `true` removes the event from the album, `false` returns it. |

- Response: `{"ok": true, "id", ...the saved edit, "revision", "updatedAt"}`. `revision` is the new number.
- Codes: `200`; `400` invalid fields or an unknown photo in `hiddenPhotos` (an id of a photo already deleted for good is dropped quietly); `403` the list would return a hidden photo, or `deleted: false` on an event removed before ("Only an administrator can return hidden photos...", "Only an administrator can restore a removed event..."); `404` unknown event; `409` the `revision` is old ("Someone else changed this event. Copy your text, close the editor and open it again."); `415`.
- A photo deleted for good stays hidden wherever it exists, whatever the request lists.

### GET /api/library

- Who: anyone. Needs uploads.
- Response: the catalog for the home page: the archive manifest with `years` replaced by `[{"year", "url": "/api/library/year/<year>", "photos", "events", "facets", "places", "videoFacets"?}]`, plus `totalPhotos`, `totalEvents`, `tripsUrl` and `uploads: true`. Counts leave out hidden photos, photos deleted for good and removed events. `photos`, `facets` and `places` count videos too. `videoFacets` has the shape of `facets` and counts only the videos; it is left out when the year has none.
- Codes: `200`; `503` for any failure.

### GET /api/library/trips

- The album advertises this read-only route in `tripsUrl` when uploads are available.
- It returns `{"events": [...]}` across years, restricted to trips with visible photos. It uses the year response rules for hidden photos, rotations, covers and stacks.
- The response uses HTTP 200 on success or 503 if the library cannot be read.

### GET /api/on-this-day

- Who: anyone. Needs uploads. `?date=YYYY-MM-DD` is required: the device sends its own date, because the server can be in another time zone.
- Response: `{"date", "near", "events": [<event>, ...]}`, newest first, at most 24 events. Each event follows the rules of the year response, without `hiddenPhotos`, and has only the photos of that day and `yearsAgo` (1 or more). Its cover is one of those photos.
- When no visible photo has that day, the answer looks three days before and after and sets `near: true`. When there is still nothing, `events` is empty.
- Photos without an exact day, removed events and trips that wait for a decision are left out. A photo from 29 February also counts on 28 February when this year has no 29th.
- Codes: `200`; `400` for anything that is not a full date; `503` for any other failure.

### GET /api/library/year/<yyyy>

- Who: anyone. Needs uploads. The year is four digits or `unknown`. Follow the catalog URL. For example, `/api/library/year/unknown` is the final section. Its events have `"datePrecision":"unknown"` and empty start, end and photo date strings. Year-only events come last in their own year. Their dates use four digits such as `"1975"` with `"datePrecision":"year"`. The photos carry the same precision. Skip both kinds when computing days or anniversaries.
- Response: `{"events": [<event>, ...]}` for the events that start in that year. Each event is the merged album event (see [the data model](data-model.md#event-and-photo-shapes)). Hidden photos and photos deleted for good are removed from `photos`. A photo may carry `focus: [x, y]`. An event may carry `stacks: [{"id", "cover", "alternate", "photos": [ids]}]` and a `cover` chosen on the admin page. A removed event is still listed, with `deleted: true`.
- Codes: `200`; `503` for any failure other than a missing item.

For a visible event the cover must be a visible photo. When every photo is hidden or held, the year response has an empty `photos` list and `cover: null`. It omits hidden identifiers and stacks for that event. A later release can restore the saved choice.

Removed events in viewer years have only `id`, `deleted` and an empty `photos` list. Removed edits retain the deletion flag and revision for synchronization.

### GET /api/highlights/<id>/audio/<track>
Plays one track from the approved version. Each request checks that the highlight still exists and the track belongs to that version. A missing or unapproved association returns `404`. A full read returns `200`. A single byte range returns `206` with `Content-Range`. Invalid or unsatisfiable ranges return `416`. Responses use `Cache-Control: private, no-store`.

### GET /api/highlights
Highlights an administrator approved, newest first: `{"highlights": [{"id", "title", "titleUk", "cover", "coverThumb", "seconds", "itemCount", "tracks": [{"id", "seconds"}], "musicEnd", "ageCaptions", "zoom", "yearCards", "timing"}]}`. Only the approved version is shown, never pending edits. Photos hidden, removed or waiting in the privacy or document check since approval are left out at every read. A show with videos also has `videos`, how many of its items are one. `timing` is `{"title": 3, "year": 2, "end": 3, "crossfade": 0.8, "photo"}` in seconds; the crossfade is part of each photo's time, and `seconds` is the real total.

Add `?watch=1` for a `watch` token alongside the list. A visible album or TV may request `?after=<token>` to wait up to 15 seconds for a publication change. This returns only `{"watch": ...}`. Refresh the list if the token changed. Retry later if the waiter limit returned null. A private edit does not signal a publication change.

### GET /api/highlights/<id>
The same fields as one list entry, plus `items`: `[{"photo", "full", "thumb", "date", "year", "caption"?}]` in show order. `caption` is `{"person", "years"}` (a member id and an age in whole years), for highlights of one person with a known birthday; the page formats it. A video also has `media: "video"`, `play` (the copy for watching), `seconds` (how long it is on the screen, instead of `timing.photo`) and `from` (where in the copy it starts). `404` for an unknown or unapproved highlight.

A list entry and the single highlight also carry `video`, the download address below, when a video of the approved version exists and still shows exactly the photos family members see now.

### GET /api/highlights/<id>/video
The MP4 of the approved version, as a download (`Content-Disposition: attachment`, `Cache-Control: private, no-store`). `404` when there is none, when the highlight changed after the video was made, or when one of its photos was hidden since.

### GET /api/upload-media/<id>/<size>

Shared access requires a visible, published picture. Private screening also applies to an unfinished upload. The `print` size returns a metadata-stripped print attachment under the same policy.

The file ID has 32 hexadecimal characters. Display sizes are `full` (up to 2000 px), `preview` (800) and `thumb` (400). The person with the unfinished batch ID can use its private links. Treat the ID like a password. Keep paths and query strings out of proxy logs.
- Response: a JPEG without metadata.
- Codes: `404` for a hidden photo, a photo deleted for good, an unknown id, or (with the privacy check on) an upload that is not published and not cleared.
- The original file as received is never served by any route.
- A video has the three display sizes too: they are its poster. It has no `print` size.

### GET /api/upload-media/<id>/play

- Who: anyone, for a video that is in the album and not hidden. An unfinished batch does not open its videos.
- Response: the copy for watching, `video/mp4` with H.264 and AAC. Byte ranges work as for [the music of a highlight](#get-apihighlightsidaudiotrack): `200`, `206` or `416`.
- Codes: `404` as for a photo, and while the pictures of the video are not checked.

### GET /api/tls/ca

- Who: anyone.
- Response: the home certificate authority's public certificate, as `application/x-x509-ca-cert`, saved as `family-album-ca.crt`.
- Codes: `200`; `404 {"error": "Home HTTPS has not been configured yet"}`.

## Favourites

### GET /api/favourites

- Who: anyone.
- Response: `{"photos": {"<photo id>": "<year of its event>"}, "videos"?: ["<id>"]}`: the hearts on photos and videos the album shows. `videos` names those that are on videos and is left out when there are none. A heart on a hidden photo or in a removed event is kept but not listed.

### POST /api/favourites

- Who: anyone.
- Request: `{"photo": "<id, 1 to 200 characters>", "on": true or false}`.
- Response: `{"photo", "on", "photos", "videos"?}`, the last two as above.
- Codes: `200`; `400` invalid; `404` when `on` is `true` and the album does not show the photo.

## Download

Downloads are for printing. They contain only what the album shows. Descriptive data (place, camera, date, comments, previews) is removed from every file.

### POST /api/download

Prepares an archive.

- Who: anyone.
- Request: `{"photos": ["<id>", ...], "title": "<text up to 300 characters>", "videos": true or false}`. `photos` holds 1 to 2,000 ids of photos and videos (1 to 200 characters each). Without `videos`, or with `false`, the archive has no videos.
- Response: `{"url": "/api/download/<token>", "photos": <how many can be downloaded>, "bytes": <estimate>, "videos": <how many>, "videoBytes": <their size>}`. Ids that are hidden, unknown or unreadable are dropped. `videos` and `videoBytes` count the videos of the list also when the archive leaves them out, so a page can ask.
- Codes: `200`; `400` invalid, more than 2,000 photos, or photos with an estimated size over 3 GiB; `404` when nothing is left for the archive.
- The token is valid for 10 minutes. The service remembers at most 50 prepared archives and forgets the oldest first.

### GET /api/download/<token>

- Who: anyone with the token (20 to 40 characters of `A-Za-z0-9_-`).
- Response: a zip archive, stored without compression, named from the title (`<title>.zip`). Files are named by capture time (`2026-07-04_18-30-00.jpg`; a repeat gets `_2`, `_3`). A video is its copy for watching (`2026-07-04_18-30-00.mp4`). A photo or video hidden after the archive was prepared is left out. An archive over 4 GB uses ZIP64.
- Codes: `200`; `404 {"error": "This download is no longer available. Start it again"}`.

### GET /api/download/photo/<photo id>

- Who: anyone.
- Response: one JPEG named by capture time, as an attachment.
- Codes: `200`; `404` when the photo is not shown by the album.
- A plain JPEG is not recompressed. HEIC, PNG, WebP and files with extra pictures are redrawn upright as JPEG at quality 95. An uploaded photo is made from its kept original when there is one.

## Uploads from the browser

These routes serve the upload page (`/upload.html`) and the helper `agent_upload.py`. Sending photos requires no sign-in. Only an administrator can list unfinished uploads. A batch is a group of files that is published into events together. The upload checks are described in [the album service](../parts/album-service.md).

### GET /api/uploads/status

- Who: anyone. Needs uploads.
- Response: `{"enabled", "indexReady", "documentCheck", "error", "maxFileBytes": 41943040, "maxBatch": 300, "formats": ["JPEG","PNG","HEIC","HEIF","WebP"], "tripRule": <true when homes are stored>, "keepsOriginals": true, "privacyGate": <true when the local privacy check is on>}`.
- `documentCheck` is true when Tesseract runs and its last attempt has not failed. The standalone service can accept uploads with `enabled` true and `documentCheck` false. A demo callback does not count as OCR. `indexReady` is false while the service prepares the fingerprints of the archive. Files are not checked before then.

### POST /api/uploads/batches

- Who: anyone.
- Request: `{"title", "place", "notes", "target", "kind"}`, all optional text. Limits: title, place and target 160 characters, notes 20,000, kind 10. `kind` is `day` or `trip` (anything else becomes `day`). `target` is an existing event id. With no `target`, a `title` is required.
- Response `201`: `{"id", "created", "published": false, "title", "place", "notes", "target", "kind", "files": []}`.
- Codes: `400` unknown field, a field too long, no title, unknown target ("Event no longer found"), or checks not enabled.

### GET /api/uploads/batches

- Requires an administrator. Browser clients use only their own saved continuation IDs. The admin page uses the cookie-scoped route below.
- Response: `{"batches": [{"id", "created", "published", "title", "place", "notes", "target", "kind"}]}`: the 100 newest unfinished browser batches.

### GET /api/uploads/batches/<batch>

The sender keeps the random ID private. Use returned picture URLs as supplied. Completion closes preview access to the batch. The remaining file receipts carry status and identifiers. Earlier browser drafts are reserved for administrators. Other senders' batch IDs are never included.
- While the batch is open, the sender receives `{"id", "created", "published", ...batch fields, "files": [...]}`. In a browser or upload-helper batch, each open non-duplicate file has `id` (the album's file id), `upload` (the sender's `X-Upload-Id`), `name`, `status` (see [upload statuses](data-model.md#upload-file-statuses)) and the fields the checks found: `date`, `lat`, `lon`, `width`, `height`, `src`, `preview`, `thumb`, `document`, `similar`, `reason`, `original`, `members`. Once the batch is published — or for a `duplicate`, `dismissed`, `removed` or `deleted` file — only `id`, `upload`, `status` and (when present) `reason` remain (`name` and media/detail fields are omitted).
- With the privacy check on, a file that is not cleared shows status `private` (or `undated` for a cleared look-alike without a date) and has its images and details removed.
- In a batch opened by an import app, `id` is the app's `X-Upload-Id`, `file` is the album's file id (`upload` is omitted), and the batch has an `import` object (`source`, `library`, `newEvents`, and optional `scans`; `sender` is stripped from sender views). After finish — or for a `duplicate`, `dismissed`, `removed` or `deleted` file — only `id`, `file`, `status` and (when present) `reason` and `members` remain (`name` is omitted).
- Codes: `404 {"error": "Batch not found"}`.

### POST /api/uploads/batches/<batch>/files

Receives one file. This is the same route import apps use.

- Who: anyone. The body is the file's bytes.
- Headers:

| Header | Meaning |
|---|---|
| `Content-Length` | required, 1 to 41,943,040 |
| `X-Upload-Id` | required: the sender's id for the file within the batch, `[a-zA-Z0-9_-]{1,100}`. Sending the same id again is safe: the first copy stays and the answer is `{"id": "<album id>", "alreadyReceived": true}`. |
| `X-File-Name` | the file name, percent-encoded. Only the last path part is kept, up to 200 characters. Default `photo`. |
| `X-Source-Id`, `X-Source-Rev` | the photo's id (`[\x21-\x7e]{1,200}`) and edit time (ISO 8601) in the sender's library. Sent together or not at all. |
| `X-Taken-At` | optional capture time, ISO 8601. The clock time as written is kept and the offset is ignored. |
| `X-File-Time` | optional time when the file was saved, ISO 8601 with an offset, for a photo without a known capture time. Kept as a guess; the photo waits for a person. |
| `X-Location` | optional `lat,lon` in degrees, used when EXIF GPS and embedded XMP supply no valid pair. Exactly `0,0` is ignored. |

- Response `202`: `{"id": "<album file id>"}`.
- Codes: `400` missing `X-Upload-Id`, a bad header ("Check the details sent with the file..."), an invalid file id, size 0 or over 40 MB, less than 512 MB of free disk beyond the file, the batch already published, 300 files already in the batch, an interrupted upload, or checks not enabled; `404` unknown batch.
- The service waits at most 45 seconds for the sender to send data. Bytes go to a private folder. The file is checked later by a background worker.
- `Content-Type` is not checked, although IMPORT.md lists `application/octet-stream` as required.

### POST /api/uploads/batches/<batch>/discard

Send an empty JSON object with the private ID of an unfinished browser upload. Wait until checks finish. Returns `{"ok":true}` and sets the pictures aside privately. Saved originals remain private. Discard removes failed staging files and retry hints for this upload only. A copy still needed by another unfinished upload stays available. App imports are excluded.

### GET /api/uploads/batches/<batch>/plan

- Requires the sender's open batch.
- Response: `{"groups": [{"target", "title", "place", "kind", "notes", "photoIds", "start", "end"}], "unresolved": [{"id", "status", "reason"}], "notice": "..."}`: proposed events for the files that passed the checks. A group joins an existing event that holds photos of that day within 35 km, else starts a new one. Files that are not `ready`, or have no date, or need a private review, are listed in `unresolved`.

### POST /api/uploads/batches/<batch>/publish

Places the reviewed files of a batch into events.

- Who: anyone.
- Request: `{"photos": [{"id": "<album file id>", "members": ["<member id>", ...], "pet": true?, "date": "<ISO date>"?, "notDocument": true?, "differentPhoto": true?, "onTrip": true?}], "groups": [{"target": "<event id>" or "", "title", "place", "kind", "notes", "photoIds": ["<file id>", ...], "id": "<uploaded-event-week-... or -trip-...>"?}]}`.
  - Every photo needs at least one member (or `pet: true`) and a capture date (from the file, or `date`).
  - `notDocument: true` is required for a file the checks took for a document or screenshot. `differentPhoto: true` is required for a file with look-alikes.
  - `onTrip: true` confirms a photo the trip rule refused for a trip.
  - Without `groups`, all photos go into the event named by the batch.
  - Each photo must belong to exactly one group.
- Response: `{"ok": true, "eventId", "year", "events": [{"id", "year", "photos"}], "photos": <count>}`. A second publish of a published batch with no open files answers `{"ok": true, "alreadyPublished": true, ...}`.
- Codes: `200`; `400` a rule above, "Wait until all files have been checked", "The original event has changed. Refresh the plan.", "The existing album index is still being prepared", a file deleted for good, or a file that needs a private review by an administrator; `404` unknown batch.
- Trip rule: when a photo does not look taken on the trip (taken at home or missing coordinates in a GPS-backed trip), the answer is `400` with `"tripDoubt": {"<file id>": "home" | "nobody" | "unknown"}`. Send the same request with `onTrip: true` on those photos to confirm.

### GET /api/uploads/trips/review

- Who: anyone.
- Response: `{"ruleOn": <bool>, "trips": [{"id", "title", "start", "end", "travellers": [<member ids>], "photos": [{"id", "date", "why": "home" | "nobody", "people": [<member ids>], "showsTraveller", "movable"}]}]}`. It lists photos that sit in a trip but do not look taken on it. `ruleOn` is false (and `trips` empty) when no home is stored. Hidden photos and photos confirmed for the trip (`onTrip`) are left out. It names no place and never says where home is.

### POST /api/uploads/people

Adds family members to photos already published from uploads. Existing tags are never removed.

- Who: anyone.
- Request: `{"photos": [{"id": "<32 hex digits>", "members": ["<member id>", ...]}]}`, 1 to 2,000 items.
- Response: `{"ok": true, "found": <photos found>, "changed": <photos that got a new tag>}`.

### GET /api/uploads/events

- Who: anyone.
- Response: `{"events": [{"id", "title", "place", "start", "end", "kind"}]}` for every event that is not removed, with the saved title and place.

### POST /api/uploads/events/<event id>/merge

Moves all photos of an uploaded event into another event and removes the source row.

- Who: anyone. `<event id>` must start with `uploaded-event-`.
- Request: `{"into": "<event id>", "onTrip": true?}`.
- Response: `{"ok": true, "id": "<into>", "moved": <count>}`.
- Codes: `400` invalid, or `tripDoubt` when merging into a trip; `404` an event is unknown.

### POST /api/uploads/events/<event id>/move

Moves some uploaded photos from one event to another.

- Who: anyone.
- Request: `{"into": "<event id>", "photos": ["<photo id>", ...], "title"?, "place"?, "kind"?, "onTrip": true?}`. A new `uploaded-event-week-...` or `uploaded-event-trip-...` target is created when `title` is given.
- Response: `{"ok": true, "id", "moved", "sourceLeft"}`.
- Codes: `400` includes "Only uploaded photos can be moved; photos of the original archive stay in their event" and `tripDoubt`; `404` unknown event or photo.

### POST /api/uploads/events/<event id>/absorb

Moves a whole event (from the archive or from uploads) into an `uploaded-event-week-...` or `uploaded-event-trip-...` group. An archive event is only marked removed, which an administrator can reverse.

- Who: anyone.
- Request: `{"into": "<group id>", "title"?, "place"?, "kind"?}`. With the event id equal to `into`, only the title, place and kind change.
- Response: `{"ok": true, "id", "moved", "base": <true for an archive event>}`, or `{"ok": true, "id", "moved": 0, "retitled": <bool>}`.

## Import apps

[album/IMPORT.md](../../album/IMPORT.md) is the contract (version 2, plus the optional HTTPS administrator update routes below). The summary below says what the code does.

On the original synchronous path an import app calls, in order: `GET /api/import/info`, `GET /api/uploads/status`, `POST /api/import/known`, `POST /api/import/batches`, then `POST /api/uploads/batches/<batch>/files` for each file, `GET /api/uploads/batches/<batch>` until nothing is `queued` or `processing`, and `POST /api/import/batches/<batch>/finish`.

### GET /api/import/info

- Who: anyone. Needs uploads.
- Response: `{"contract": 2, "albumId", "generation", "people": 1, "secure": {"port": 8780}?, "recordsSenders": true, "backgroundImport": <bool>, "processingProgress": <bool>, "scans": true, "petScanReview": true, "unlabelledImport": true, "minimumMembers": true, "fileTime": true, "faceReader": <bool>, "album": "<name in the main language>", "members": [{"id", "name", "aliases", "group": "family" | "relatives" | "friends" | "pets", "kind": "person" | "pet"}], "photos": <count of distinct visible photos>, "newest": "<YYYY-MM-DD>"?}`. `newest` is left out when the album has no usable dates. `secure` is present when the album runs on the home network without HTTPS and at least one code waits or computer is connected.

Discovery includes `albumId` and `generation` over both transports. A new album has a new ID even at the same address. Starting a restored copy changes its generation. Always ask which photos the album has in this run.

On HTTPS (including an explicitly trusted local proxy), discovery also returns `createMembers: true`, `update: 1`, `updateModes` (`["names", "exact"]`), `catalogRevision` and `pageSize`. A client checks for `update: 1` separately before offering to save changes.

### GET /api/admin/import/people

Codes for the import apps (Preview 6; [contract](../plans/preview-6-people-contract.md)). An administrator makes a code, and one computer connects with it. `GET /api/import/info` advertises `people: 1` together with `secure: {"port": <number>}` when the album runs on the home network without HTTPS and the apps port is open.

- Response: `{offered, unnamed, people: [{member, code, connections, libraries}]}`, without pets. `libraries` are as in `GET /api/import/history`, and `unnamed` is the number of imports that came without a connected computer. `offered` is `true` when the album offers codes (the admin page hides this part only when `offered` is `false`). `code` is `{until}` while a code waits, otherwise `null`.
- Each of `connections` has `id`, `app` (`mac`, `windows` or `phone`), `name` (the computer's name, may be empty), `created`, `used` (`null` so far) and `state`: `active`, `waiting` after a restore until an administrator confirms it, or `renew`: made for another certificate, so this computer cannot reach the album and needs a new code.
- `problem` and `error` are there when the album cannot offer codes: `compose` (Docker does not publish the port), `port` (no free port) or `certificate`.

### POST /api/admin/import/people/code

- Send `{member}`. The answer is `{code, until}` (plus `port` when the album answers on its separate encrypted port for import apps). The code is shown this once, and it ends an older code of the same person.
- 404 for somebody who is not in the album's list. 409 with `problem` and `error` when the port cannot open: then there is no code.
- The first code opens the encrypted port. Only `/api/import/` and `/api/uploads/` answer there; everything else is 404.

### POST /api/admin/import/people/code/cancel

- Send `{member}`. The answer is `{ok: true}`, also when there was no code. The port closes when no code waits and no computer is connected.

### POST /api/admin/import/people/disconnect

- Send `{connection}`. The answer is `{ok: true}`, also for an unknown one. The computer cannot come back with its old code.

### POST /api/admin/import/people/confirm

- Send `{connections: [id]}`, up to 200. After a restore these computers may go on. Unknown ones are left out.

### POST /api/import/connect

A computer connects with a code. How the proofs are made is in the [contract](../plans/preview-6-people-contract.md), and `Fixtures/ImportConnect.json` has examples. An album without HTTPS takes this only on its encrypted port.

- Send `{albumId, generation, keyHash, proof, app, name}`, up to 4,096 bytes. The code and the key are not in it. `name` is the computer's name, at most 60 characters without control characters. It may be empty, and only administrators see it.
- 201 with `{connection, member, proof}`. The same request again answers 200 with the same content.
- 403 with `code: "code"`: the code is wrong, used, replaced or too old, or the app saw another certificate. The answer does not say which.
- 403 with `code: "encrypted"`: the request came over plain HTTP.
- 409: another album or a restored one, read `info` again. 429: five wrong codes in 15 minutes, for everybody. A restart of the album ends the pause.

#### A call with the key

A connected computer sends `Authorization: Bearer <key>` with every call under `/api/import/` and `/api/uploads/`, except `info` and `connect`. In an album without HTTPS it does so only on the encrypted port. The batch then belongs to the person of this connection, and a `sender` in the request is ignored. The key gives no other right. Without the header, or with another kind of `Authorization`, everything works as before.

- 401 with `code: "key"`: nobody may send with this key any more. The request is not carried out without a name instead.
- 403 with `code: "waiting"`: the album was restored, and an administrator has to confirm this computer.
- 403 with `code: "encrypted"`: the key came over plain HTTP.

### GET /api/import/history

Up to which day the photos and videos of a person's libraries are in the album. Only with the key of a connected computer, and only for its own person. The fields and all rules are in the [contract](../plans/preview-6-people-contract.md), section 4.

- Response: `{member, libraries: [{source, library, photos, videos, members, minimum, last}]}`. `photos` and `videos` are `{from, to}` or `null`. `last` is `{at, added, already, waiting, failed}`.

### POST /api/import/history

After an import, up to 4,096 bytes: `{albumId, generation, source, library, start, reach, photos, videos, members, minimum}`, with `run` when files were sent and `continues` for the same library on a new computer.

- 200 with the entry of the library. 202 while files of the run are missing or being checked: the album moves the day later by itself.
- The day never moves past a file that did not arrive, never backwards and never over a gap.
- 400 for a `reach` after tomorrow or a run of somebody else, 404 for an unknown library in `continues`, 409 for another album or a restored one.

### GET /api/import/look

Only with the key of a connected computer. `{members, left, rule}`: the people the album can find on photos without names, how many copies this computer may still ask about today, and a number that changes with the meaning of `unsure`. Used by the Mac import app for Apple Photos. The [contract](../plans/preview-6-people-contract.md), section 10, has the fields and rules.

### POST /api/import/look

Do up to eight photos without names show the family? `application/octet-stream`: a line of JSON `{albumId, generation, members, keepOut, minimum, pictures: [{bytes, date, guess}]}`, then the JPEG copies one after the other, each up to 1600 pixels and 2 MB.

- 200 with `{answers, left}`. Each answer is `family`, `unsure`, `no` or `refused`. The album keeps neither the copies nor the answers.
- 409 with `refresh` for another album or an unknown person, or with `code: "learning"` when the album does not know these people well enough.
- 503 with `Retry-After` and `code: "busy"` while new photos are read, or `code: "reader"` when the face reader failed. 429 with `code: "limit"` after 10,000 copies in 24 hours.

### POST /api/import/suggestions

For a LAN import with uploads enabled and HTTP info advertising `suggestMembers`. [Member suggestions](../../album/IMPORT.md#member-suggestions-on-a-home-network) replace the waiting list with up to 40 proposed names, kinds and groups for this album ID and generation. No credentials, photos or library IDs. Returns only an acknowledgement. The list is private to administrators, in memory for up to seven days.

### POST /api/admin/import/suggestions

A signed-in administrator reviews `suggestions` from `GET /api/admin/members`. Send its `id`, the current family `revision` and edited `entries`. Empty entries dismiss the list. Stale approval returns 409. Approval uses the same validation and save transaction as Family.

### POST /api/admin/import/members

Only when `GET /api/import/info` advertises `createMembers: true`. After the owner confirms the names and presses Send, sign in once over HTTPS. Supply the administrator session cookie and matching HTTPS Origin. Sign out after use. Never persist credentials. A comparison alone cannot add anyone.

- Send `{albumId, generation, members: [{sourceKey, name, kind, group}]}`. Each sourceKey is the lowercase SHA-256 hex of the local library ID, one NUL byte and a stable local card ID in UTF-8. Send only included named cards with no existing match. The regular Family validation applies, including its limit of 40 members in total. People use family, relatives or friends. Pets use pets.
- The response contains `members` in request order with the same fields as discovery. A retry returns the same IDs with the current names and groups, even after an administrator edits them. A different album, generation or a change between person and pet returns 409. Invalid additions reject the entire list. An administrator can rename or regroup the new members in Family. Refresh discovery and verify the destination again before transferring files.
- A new family configuration may start with `"members": []`. Older clients may still need the administrator to create the first names in Family.

### POST /api/admin/import/update/preview

Only over the album's own HTTPS connection, with an administrator session and a matching HTTPS Origin. Send the album identity, generation, catalogue revision, source and library, and up to 2,000 photos as JSON within 2 MiB. The [import contract](../../album/IMPORT.md#check-for-changes) gives the field names, optional new members and exact-match consent rules.

The response has one ordered result per photo. Only `add` supplies an opaque reference. A changed or disputed match calls for review. Unavailable matches return only the index and `unverified`. The selection expires after 30 minutes at the latest and can be displaced by newer checks. Checking saves no profiles, links or receipts. Recheck after a stale page (409). Invalid input returns 400, an absent session 401, and a disallowed origin or connection 403.

### POST /api/admin/import/update/apply

Same administrator, direct HTTPS and matching origin as preview. With the current album ID and generation, send the token, selected references and a unique operation. An example receipt is `{"operation":"sample","photos":1,"names":1,"links":0,"created":[]}`. Retry the identical request after a lost reply. Another session needs a new check for unsaved changes. A stale selection or changed request gets 409. See [approval](../../album/IMPORT.md#approving-names-and-links-together).

### POST /api/admin/import/update/history

Same access rules. Send `{"albumId":"demo","generation":1}` to read `operations`, the latest 50 receipts in this generation with their `undone` flags. For another administrator’s operation only the operation ID, counts and flag are returned.

### POST /api/admin/import/update/undo

Any signed-in administrator can undo a receipt in this generation, even after the original account is removed. Add the `operation` to the history request. Undo returns e.g. `{"names":1,"links":0,"undone":true}`. Repeating it removes zero items. Saved people and subsequent confirmations remain.

### POST /api/import/known

- Who: anyone.
- Request: `{"source": "<library kind>", "library": "<library id>", "photos": [{"id": "<photo id in the library>", "rev": "<edit time>"}]}`. At most 2,000 photos.
- Response: `{"known": ["<id>", ...], "older": ["<id>", ...], "refused": [{"id": "<id>", "reason": "format" | "length" | "unreadable" | "failed"}]}`. An item is in at most one list.
  - `known`: photos and videos the album received before in the same or a newer edit. An item counts once its batch was finished and its file was read, whatever became of it.
  - `older`: only an earlier edit was received.
  - `refused`: this very edit arrived and can never be used.
- `older` and `refused` are there when `knownDetails` is true on discovery.
- Codes: `400` ("Ask about at most 2,000 photos at a time", "Invalid photo list").

### POST /api/import/batches

- Who: anyone.
- Request: `{"source": "[a-z][a-z0-9-]{0,30}", "library": "[A-Za-z0-9._:-]{1,100}"}`.
- Response `201`: `{"id": "<32 hex digits>"}`.
- When `recordsSenders` is true on discovery, an app can add `"sender":"anna"` to the request. Only current people are recorded. An unknown ID, pet, invalid value or omission leaves the import unattributed. Administrators can resolve the stored ID to the current name or a removed-member indicator. The label grants no access.
- If `scans` is true on discovery, include `"scans":{"year":1975,"folder":"Rainy days"}` to ignore scanner dates. The year is an integer from 1000 to 9999 or null for unknown. Optional folder titles default to Old photos. Use 1–160 printable characters without slashes, backslashes or colons.
- If `minimumMembers` is true on discovery, `"minimumMembers": 2` adds photos without names only when at least two different family members in them are named. `2` is the only value; anything else returns 400.
- These batches do not appear in `GET /api/uploads/batches`.
- `"media": "video"` opens a batch for videos. Without it, or with `"photo"`, the batch takes photos.
- If `video.keepOut` is true on discovery, `"keepOut": ["<member id>"]` lists the people whom somebody keeps out of this import, `[]` nobody. `"keepOutOthers": true` beside it says that one of them is no member of the album. An ID that the album does not know counts as such a person. Without `keepOut` an administrator is asked before the album adds a video of this batch by itself. The app gets none of this back.

### Videos in pieces

`hosting/videos.py` has the routes. They answer `400` with code `off` in an album without FFmpeg or without the local privacy check. [The import contract](../../album/IMPORT.md) has every field, rule and refusal code.

| Route | Answer |
|---|---|
| `POST /api/import/batches/<batch>/videos` | `201`, or `200` for a transfer that has already begun: `{"video": "<32 hex digits>", "state": "receiving" \| "received", "offset": <bytes on the disk>}` |
| `POST /api/import/batches/<batch>/videos/<video>/bytes` | One piece with `Content-Range`. `202 {"state", "offset"}` |
| `POST /api/import/batches/<batch>/videos/<video>/cancel` | `200 {"ok": true}`. The partial file is deleted. |
| `GET /api/uploads/batches/<batch>` | The videos are in `files`: `id`, `file`, `status`, `name` while the batch is open, `offset` while bytes are missing, `code` and `reason` for an `error`. |

- Who: anyone.
- Queue and finish answer `400` while a video of the batch is still arriving. Finish also waits until every video is checked.
- A refusal adds `code` to `error`: `offset` (`409`), `gone` (`404`), and `changed`, `space`, `size`, `kind` or `off` (`400`).

### POST /api/import/batches/<batch>/queue

Optional when `backgroundImport` is true. Send the finish photo list with the private `run` key. The server persists one immutable instruction per batch, returns 202 and the `accepted` count, and performs the usual finish itself. Only an identical retry is allowed. See [the import contract](../../album/IMPORT.md).

### POST /api/import/runs/status

Pass the private key in the JSON body. Include `seal` with the total number received to close the run. With just `run`, read counts, state and estimated seconds. Use `run` plus `batch` to resolve a lost receipt. No tokens in query strings.

When `processingProgress` is advertised, add `includeProcessing: true` to receive a separate `processing` object after file placement. See [the import contract](../../album/IMPORT.md) for states and timing. Receipts without this flag retain their earlier shape.

### POST /api/import/batches/<batch>/finish

Check `unlabelledImport: true` in the album info before sending an unnamed picture. With this capability use `{"id":"scan","members":[],"pet":false,"recognize":true}` per file. Named members and pet flags are mutually exclusive with this option. New files wait in private review until accepted. `faceReader: true` indicates local recognition is configured. A disabled or missing reader leaves manual review available. The same choices apply to background work.

Each photo may carry its own `scans` object replacing the batch choice, for example `{"id":"print","members":["ren"],"scans":{"year":null,"folder":"Loose prints"}}`. Omitting both options leaves the usual metadata handling in place.

- Who: anyone. The id is 32 hex digits.
- Request: `{"photos": [{"id": "<X-Upload-Id>", "members": ["<member id>", ...], "pet": false}]}`, at most 300. Each photo needs a member, `pet: true` or the explicit unlabelled option described above. An unknown member id is refused: "The list of family members has changed. Connect to the album again".
- Response: `{"added", "alreadyInAlbum", "waiting", "failed", "events": [{"id", "title", "new", "photos"}]}`. The four counts add up to the number of photos named in the request. Asking again changes nothing.
- Codes: `400` includes "Wait until all files have been checked"; `404` unknown batch or a batch not opened by an import app.
- For ordinary named and pet imports the album places every `ready` photo into an event, takes over copies of files from import batches nobody finished, and, without the privacy check, sets aside plain copies and puts other frames behind the photo they repeat. This is logged without a name.

## Administrator

All routes below need a signed-in administrator, except the four in "Sign-in". Every answer carries `X-Robots-Tag: noindex, nofollow`.

### Sign-in

#### GET /api/admin/session
Response `{"configured", "authenticated", "accounts", "name", "setup"?, "waiting"?}`. `accounts` is true when named administrators exist. `setup` is present, and true, only while a new album waits for its first administrator and has a setup code; the code itself is never in an answer. `waiting` (the inbox total) is present only when signed in.

#### POST /api/admin/login
Request `{"password", "name"?}`. `name` is needed once named administrators exist. Response `{"ok": true}` and the cookie. `503` when no administrator or setup password exists; `403` "Wrong name or password"; `429`.

#### POST /api/admin/setup
Makes the first administrator of a new album and signs that person in. Request `{"code", "name", "password"}`; `code` is the one-time code that `home_album.py` prints, and only its digits count. Response `{"ok": true}` and the cookie. `400` for a name or password that does not fit (the code stays usable); `403` for a wrong code or an `Origin` that is not the album's own address; `404` when there is no code to use: after the first administrator, after ten wrong codes, with the automatic start, and in every album that ever had an administrator.

#### POST /api/admin/logout
Request `{}`. Response `{"ok": true}` and an expired cookie.

### Accounts and settings

#### GET /api/admin/accounts
Response `{"me", "shared", "accounts": [{"name", "created", "updated"}]}`. `shared` is true while only the shared setup password exists.

#### POST /api/admin/accounts/add
Request `{"name", "password", "current"}`. `current` is the acting administrator's own password. The name is up to 30 characters. The password is 10 to 1,000 characters. Response `{"ok", "signedOut", ...accounts}`. `signedOut` is true for the first account, which replaces the shared setup password and ends all sessions.

#### POST /api/admin/accounts/password
Request `{"current", "password"}`. Changes the acting administrator's own password. Needs a named account. Response `{"ok", ...accounts}`.

#### POST /api/admin/accounts/remove
Request `{"name", "current"}`. The last administrator cannot be removed. Response `{"ok", "signedOut", ...accounts}`.

#### GET /api/admin/settings
Response `{"site": <as /api/settings>, "base": {"title", "caption", "uploadNote", "oldPhotosTitle", "festive", "design"}}`. `base` holds the values of the family settings file.

#### POST /api/admin/settings
Request: any of `title`, `caption`, `uploadNote`, `oldPhotosTitle` (each `{language: text}`) and `design` (`light`, `dark` or `christmas`, with unknown values falling back to `light`). Older pages may send `festive` (boolean). An explicit design wins if both are sent. Limits are 60, 80, 300 and 80 characters. The characters `< >` and control characters are refused. `title`, `caption` and a non-empty `oldPhotosTitle` need the main language. Response `{"ok", "changed": [...], ...settings}`.

#### POST /api/admin/settings/reset
Request `{}`. Clears the settings saved on the admin page, so the family settings file applies again. Response `{"ok", ...settings}`.

#### GET /api/admin/members
Response `{"revision", "languages", "sourceLanguage", "members": [{"id", "name", "aliases", "group", "kind"?, "birthday", "use": {"<alias>": <photos>}, "counts": {"tagged", "confirmed", "found", "waiting"}, "linked"}]}`. `counts` are distinct photos in events that were not removed, hidden photos included: `tagged` from photo-library or upload names, `confirmed` by an administrator (for pets, named by an administrator), `found` named by the album (accuracy test passed or an approved name update) and not already tagged or confirmed, `waiting` found by the album but not named until that person's accuracy test passes. `linked` is true when saved decisions refer to the member, including ones on hidden photos or in a paused accuracy test. It says nothing about which. `revision` leaves `counts` and `linked` out, so recognition running in the background never makes a family edit conflict.

#### POST /api/admin/members
Request `{"members": [{"id", "name": {language: text}, "aliases": [...], "group"?, "kind"?, "birthday"?}]}`, 1 to 40 members. `id` is `[a-z][a-z0-9-]{0,30}`. Omitting `group` preserves the choice when the kind is unchanged. The defaults are `family` for a person and `pets` for a pet. Groups affect display only. A name that photos carry cannot be dropped. A member that saved decisions refer to cannot be removed or switched between person and pet: confirmed or named faces, names found by the album (active, paused or not yet checked) and approved name updates. The server checks this again under its write lock. Send the optional `revision` from GET alongside `members` to guard an edit or its undo. `409` if the reviewed family, birthdays or counts have changed. Response `{"ok", "changed": [...], ...members}`.

#### GET /api/admin/music
Returns `{"tracks":[{"id","title","artist","seconds","bytes","format","added"}]}` with the newest tracks first. The format is `mp3`, `m4a`, `aac` or `ogg`. The time added is in Unix seconds.

#### POST /api/admin/music
Send same-origin `multipart/form-data` with a single `file` up to 50 MiB and optional `title` and `artist` fields of up to 120 characters each. The server checks the content with ffprobe and uses ffmpeg to remove tags and artwork. WAV, FLAC and Apple Lossless become AAC in an M4A file. Returns `{"track":{…}}`. Unreadable audio returns `400`. Missing tools or another upload in progress return `503`.

#### POST /api/admin/music/<id>
Send `{"title"?, "artist"?}` to edit the labels. The title must contain text. Returns `{"track":{…}}`.

#### POST /api/admin/music/<id>/delete
Send `{}`. Returns `{"ok":true}` and detaches the track from drafts. An approved highlight or a queued or running export using this track blocks removal with `409` and `{"error","usedBy":[highlight IDs]}`.

#### GET /api/admin/music/<id>/audio
Administrator playback. The range rules are the same as for the family audio route. The administrator can also play tracks in drafts or outside any highlight.

#### GET /api/admin/highlights
Highlights (Preview 4.3), newest first: `{"highlights": [...]}`. Each entry is the highlight below without `items`, with `itemCount`, `videos` (when there are any) and `coverThumb`. Only administrators create and change highlights; every write is a POST with the `revision` it read and answers `409` `{"error", "highlight"}` with the current state when that revision is old. Request bodies up to 64 KB.

A highlight is `{"id", "revision", "state" ("draft" or "approved"), "title", "titleUk", "people", "together", "from", "to", "occasion", "events", "minutes", "secondsPerPhoto", "fitMusic", "musicEnd", "tracks", "ageCaptions", "zoom", "yearCards", "cover", "excluded", "pending", "rebuild", "render", "summary", "timing", "items", "created", "updated", "approved"}`.
- `occasion`: `""` (any day), `newyear` (31 December 18:00 to 1 January 12:00), `christmas` (24 and 25 December), `holidays` (both), `birthday` (two days either side of the birthday of the one chosen person, from the Family page, counted in real days across the turn of the year; a 29 February birthday falls on 28 February in other years), `trips` (events of kind trip) or `events` (only the chosen `events`). `events` adds whole events to any occasion. New Year, Christmas and birthday also take whole events whose title names the occasion in English or Ukrainian (`locales/occasion-names.json`), whatever their dates.
- `together`: all chosen people on a photo; otherwise any of them.
- Limits: `minutes` 0.5 to 60, `secondsPerPhoto` a whole number 2 to 20, titles up to 120 characters, 1 to 12 `people`, up to 200 `events`, up to 10 `tracks`, `from` and `to` as `YYYY-MM-DD` or `""`.
- `fitMusic`: the show lasts as long as its music, so the number of photos changes. `musicEnd` `loop` repeats the music when the show is longer, `once` plays it once.
- `items`: `[{"photo", "pinned", "year", "event", "date", "place", "thumb", "full", "caption"?}]`, only photos and videos family members can see now. A video has the same four extra fields as in the family list; `play` is the administrator address. `excluded` lists photos removed or replaced, which never come back on a rebuild until restored.
- `summary`: `{"needed", "found", "used", "seconds", "musicSeconds", "verdict"}`. `needed` is how many photos fit after the title, year and end cards; the album chooses at most as many photos as keep `seconds` within the length. In a show with videos it is the number of items plus the photos that still fit. `verdict` is `none`, `few` (not enough eligible photos to fill the length), `many` (more than twice as many as needed, so the best were chosen) or `ok`.
- `pending`: an approved highlight has edits family members do not see until it is approved again. `rebuild`: the photos must be chosen again before approval, because a selection setting changed (`people`, `together`, `from`, `to`, `occasion`, `events`) or the show now holds a different number of photos (`minutes`, `secondsPerPhoto`, `fitMusic`, or `tracks` with `fitMusic`). Titles, captions, zoom, year cards, `musicEnd` and music that does not set the length are approvable as they are.
- `undo` identifies the most recent reversible change, or an empty string if none is available. The snapshot itself stays on the server.
- `render` includes `state`, `quality`, `progress`, `bytes` and the file revision. See the render route below.
- Selection: visible photos only, one per stack or series and one per minute of an event, scored like event covers with the share of chosen people present, spread over the years (every year of age for a birthday), with at most 15% of the photos from one event when they come from seven or more events, then in date order. Videos follow, best first and one for each day before a day gets a second one: at most a quarter of the items. A video takes the time of the lowest scored photos of its own day, then of days that keep another item. It never replaces a pinned photo. An administrator can go over the quarter with `replace` and `pin`.

#### POST /api/admin/highlights
Request: the settings above (`people` required). Creates a draft with its photos already chosen. An empty title gets one from the occasion and the people. Response: the highlight.

#### GET /api/admin/highlights/options
Query `from`, `to` (optional dates). Response `{"people": [{"id", "name", "kind"}], "events": [{"id", "title", "titleUk", "start", "end", "kind", "photos", "videos"?}]}`: family members and pets, and events with photos family members can see.

#### GET /api/admin/highlights/<id>
The highlight with its `items`.

#### POST /api/admin/highlights/<id>
Request `{"revision", ...settings}`. Saves settings without choosing photos again (`rebuild` becomes true).

#### POST /api/admin/highlights/<id>/build
Request `{"revision"}` chooses photos again and saves them; pinned photos stay, excluded ones stay out. `{"revision", "preview": true}` changes nothing and answers `{"proposal", "diff": {"added", "removed"}, "ticket"}`. `{"revision", "ticket"}` saves that proposal only if it is still what the album would choose; otherwise `409`. A ticket lasts an hour and works once. On an approved highlight the result is a pending edit.

#### GET /api/admin/highlights/<id>/alternatives
Query `photo`, `limit` (1 to 10, default 5). Response `{"alternatives": [{"photo", "thumb", "full", "date", "place", "score"}]}`: unused photos and videos (with their four extra fields) of the same event first, then of the same year, best first.

#### POST /api/admin/highlights/<id>/items
Request `{"revision", "action", "photo", "with"?, "to"?}`. `replace` puts `with` (one of the alternatives) in place of `photo` and pins it; `remove` leaves `photo` out and puts the next best photo in its place, also in place of a video, keeping the order; `pin` and `unpin` keep a photo through rebuilds or not; `move` puts it at index `to` (from 0); `cover` makes it the cover; `restore` takes it off the excluded list.

#### POST /api/admin/highlights/<id>/approve
Request `{"revision"}`. Publishes the current settings and photos to family members. Refused while `rebuild` is true or no photo of the highlight is visible.

#### POST /api/admin/highlights/<id>/unpublish
Send `{"revision"}` to withdraw the published version and keep the working selection as a private draft. This also withdraws the family's video and audio links. The response is the updated highlight. An already private draft returns 400.

#### POST /api/admin/highlights/<id>/undo
Send `{"revision"}` to restore the previous settings, order, choices and visibility of this highlight once. Returns the restored highlight with a new revision. A stale revision returns 409. A second undo at the current revision returns 400. Previews, downloads and video operations do not replace the saved step. Undo never recreates a deleted video or makes a hidden photo visible.

#### POST /api/admin/highlights/<id>/discard
Request `{"revision"}`. Drops pending edits and returns to the approved version, its photos, order, cover and left-out photos.

#### POST /api/admin/highlights/<id>/delete
Request `{"revision"}`. Deletes the highlight. Photos are never touched. Response `{"ok": true}`.

#### POST /api/admin/highlights/<id>/render
Request `{"revision", "quality"}` (`1080p` or `4k`). Starts making an MP4 of the approved version in the background and answers the highlight. `400` for a draft or a highlight with unapproved changes; `409 {"error", "busy"}` while another video is being made (one at a time for the whole album; `busy` is that highlight's id); `503` when ffmpeg is not installed on the album computer. The highlight's `render` is `{"state", "quality", "progress", "bytes", "revision", "stage"?, "step"?, "steps"?, "skipped"?, "download"?, "error"?}`: `state` is `none`, `running` (progress 0 to 1), `done`, `stale` (the highlight or one of its photos changed while or after it was made: no download), `failed` (also after the album restarted during a render). `download` is present only for a video that still matches.

While a video is made, `stage` says what the album computer is doing: `photos` (each photo made into a frame, and the part of each video cut out; `step` of `steps` are done, the first quarter of `progress`), then `video` (ffmpeg, up to 85%), `music` and `finish`. `waiting` means that new photos or videos go first; the work goes on by itself. One export waits half an hour at most, all its steps together. The admin page shows the stage, the percentage and the time left, estimated from the progress it sees. A photo whose file cannot be read is left out of the video and counted in `skipped`; when none can be read the render fails with "None of the photos in this highlight could be read."

`POST .../render/stop` `{"revision"}` stops a running render and keeps no partial file. `POST .../render/delete` `{"revision"}` stops any render and deletes the video. Both answer the highlight.

The video: H.264 (yuv420p) with AAC in MP4, `+faststart`, 1920×1080 or 3840×2160, photos fitted on black. A title card of 3 s, a year card of 2 s before each new year when `yearCards` is on, each photo for `secondsPerPhoto` with a 0.8 s crossfade inside that time, a slow zoom when `zoom` is on, age captions when `ageCaptions` is on, and an end card of 3 s. The music is the approved version's tracks one after another: `musicEnd` `loop` repeats them, `once` plays them once and then silence; the music fades out over the last 2 s. A video plays its part (`from` and `seconds` of its item) from the copy for watching, fitted on black, and stands still while the next item fades in. Without tracks its own sound is heard, with half a second to come and go, and the rest is silent. A video that cannot be read is its picture for the same time and does not count as `skipped`. Frames are drawn again from the album's web copies (never the originals) and saved without metadata; the file carries no date, place or camera tags.

#### GET /api/admin/highlights/<id>/video
Download a matching MP4. Administrators retain access to a finished video when withdrawing the highlight. A missing file, an obsolete selection or a change to photo visibility returns `404`.

#### GET /api/admin/recognition/results
Query `kind` (`people` or `pets`, default `people`). Response `{"revision", "scan", "members", "folds"}`.
- `scan` is `{"state", "done", "total", "finished", "job"}`. `state` is `queued`, `running`, `paused`, `failed` or `done`. For people, `finished` is true only when face work is idle and the people index in use (`job`) is the one the last pass produced. For pets, it is true when the check of existing photos is not running and no photo is left to check. That check starts only by hand, so photos left after it stopped show `paused`; a failed check, or one waiting for a reader update, shows `failed`.
- `members` lists people or pets in family order: `{"id", "name", "group", "confirmed", "found", "waiting", "tagged", "audit", "checked"}`. The counts are distinct visible photos: hidden photos and photos waiting in the privacy check are left out here, while the Family page still counts them for its removal rule. For people, `audit` is `{"state", "required", "checked", "planned", "remaining", "paused", "enabled", "library", "learning"}`, or null while no index is ready. `library` is the state of the exam on library names, see `auto-name`, and `learning` is true once that exam recognised the person at least once. `paused` is `"correction"` after a "Not X". `checked` is true when the scan is finished and the person's accuracy test is neither running nor paused.
- `folds`: for people `{"notFamily", "later"}`, each `{"groups", "faces"}`; for pets `{"notOurs", "later"}`, each `{"photos"}`. Pet `later` counts the unnamed suggestions Pets shows as set aside.
- `revision` changes with any decision, the family list or the photos, never with recognition progress alone.

#### GET /api/admin/recognition/results/{member}
Query `view` (`confirmed`, `found`, `waiting` or `tagged`), `offset`, `limit` (24, 48 or 96). Response `{"revision", "member", "view", "total", "offset", "limit", "photos"}`, newest first. Hidden and privacy-held photos are filtered out before paging. Each photo is `{"photo", "face", "canRemove", "fixIn", "thumb", "full", "crop", "date", "datePrecision", "dateFrom", "place", "event"}`. A video also has `media: "video"`, `seconds` and `play`, the address of the copy for watching. A name without a face has `canRemove: false` and `fixIn` naming where to change it: `library` (a photo-library tag), `pets` (a pet label), `names` (an approved name update), `videos` (a face in a video) or `card` (a name that an administrator chose by hand, see `videos/names`). `own: true` marks a photo that the album added by itself. `404` for an unknown member.

#### POST /api/admin/recognition/results/{member}/not
Request `{"view", "photo", "face", "revision"}` with `view` `confirmed`, `found` or `waiting`. Removes this member's name from one photo. A confirmed face goes back to "Later" and the album keeps the refusal. A name the album found is removed and that person's automatic names pause until a new accuracy test. `tagged` returns `400`: change a library name in the library. A photo that the album added by itself goes back to Sort imports in the same step, unless somebody has worked on it since. A different `revision` returns `409`. Response `{"removed": 1, "batch", "paused", "audit", "sentBack", "stayed", "others"}`: how many photos went back (0 or 1), how many had to stay (0 or 1), and how many other photos the album added with this member's name.

#### POST /api/admin/recognition/results/undo
While a restored album still has to repeat a later Forget, this route, "Not X" and every view except `tagged` answer `409`.

Request `{"batch"}`. Restores the decisions that "Not X" changed. A photo that went back to Sort imports stays there, and the name is suggested again on its card. Returns `409` if any of those decisions changed since, or if the batch was already undone. Response `{"ok": true}`.

#### POST /api/admin/people/relative
Request `{"name", "group"?}`. The group defaults to `relatives`. Adds a person with a new id to the end of the list. Response `{"id", "name"}`.

#### GET /api/admin/ready

Requires an administrator session. Returns eleven points in the order shown (`signIn`, `secure`, `space`, `backupDisk`, `restoreCheck`, `waiting`, `originals`, `documents`, `privacy`, `faces`, `videos`). An older service can omit `videos`, or `faces` too, or `404`. When pictures of the first archive could not be read, `archive` with state `needs` and a `count` follows `originals`. From 30 days before the end of the certificate that the album itself serves, `secure` is `needs` and has `expires`, a UTC time such as `2030-07-14T12:00:00+00:00`. Behind a proxy there is no `expires`: the proxy looks after its own certificate. An album in Docker behind a published port adds `callers` with state `unknown` after `secure`, because it cannot be sure that a caller is at home. In Docker `backupDisk` has `container: true`, and is `unknown` unless the disk is certainly the same. When videos do not fit on the backup disk, `backupDisk` is `needs` and has `missingVideos`, their number, and `missingSpace`, the bytes that the disk needs more.

```json
{"points":[{"id":"signIn","state":"done"},{"id":"secure","state":"done"},{"id":"space","state":"done"},{"id":"backupDisk","state":"done"},{"id":"restoreCheck","state":"done","at":"2026-03-20T14:00:00+00:00"},{"id":"waiting","state":"needs","count":2},{"id":"originals","state":"done","count":0},{"id":"documents","state":"done"},{"id":"privacy","state":"done"},{"id":"faces","state":"done"},{"id":"videos","state":"done"}]}
```

- States are `done`, `needs`, `off` and `unknown`. Only counts, sizes and the last local drill timestamp are included. The service does not access the backup disk. Only a passing check of the current backup counts as done.
- Built-in HTTPS is verified locally. A forwarded HTTPS header alone gives unknown. `space` covers the disks of the database and of the uploads. It is `needs` below 20 GB of free space, below a tenth of a disk under 200 GB, or without room for one maximum-size upload and the reserve. It has `free`, the bytes free on the fuller disk, and `photos`, `videos` and `music`, the bytes that these files take. The service adds them up in the background, at most once an hour, so the first answer after a start has only `free`. The small pictures of a video count as photos.
- `waiting` counts queued and processing transfers, retryable original writes, and videos that are still arriving or being prepared and checked. `originals` counts published uploads without a recorded original. Neither count includes a review queue. `archive` counts pictures left out of the comparison with new uploads since the last start or archive change. A new copy of such a picture is not recognised as a duplicate. With `waiting: true`, so many are unreadable that no upload is checked until the picture folder is back.
- An absent check is `off`. A failed or missing configured check reports `needs`. Privacy and faces report `done` once verified by setup or a live run, and `unknown` if configured manually without verification. Opening this page runs no recognition.
- `videos` says what the import apps are told in `GET /api/import/info`. It is `off` with `reason`, the same sentence as `videoUnavailable`, when the album takes no videos. It is `needs` when `freeBytes` is 0, and `unknown` when the disk does not answer. Otherwise it is `done`, with `paleHdr: true` when FFmpeg cannot turn HDR into normal colours.

#### GET /api/admin/processing
Administrator only. Returns queue totals by state. When a job fails, `blocked` counts waiting jobs that depend on a failed stage, `blockedModules` lists the affected modules, and optional `failures` lists sanitized failure entries (`module`, `kind`, `code`, `errorType`, `at`, `cursor`, `total`, `attempts`) using fixed allowlisted codes. Blocked jobs also count toward `queued`. A temporary worker error adds `retrying: true`. The response contains no photo IDs, paths or raw exception text.

#### POST /api/admin/processing/retry
An administrator sends a numeric `revision` and a unique string `retry` of 1–128 letters, digits or `._:-`. Only failed background jobs supply this revision, in GET /api/admin/processing or the training dashboard's `jobs`. Retry resumes unfinished work at the saved position. Superseded or undone rules stay inactive. A successful response includes `ok` and `retried` (number resumed). Repeating the same request returns its saved reply. A 409 response includes `refresh: true`. Reload before making a new choice.

#### GET /api/admin/backup
Response `{"folder", "running", "startedAt", "stalled", "progress", "last", "sameDisk", "drill", "everyHours": 24}`. It never touches the backup folder. With a folder set, `sameDisk` is true if the backup shares the database, uploads or site data volume, false if the check found no shared volume, or null until the check is available. In Docker the response has `container: true`, and `sameDisk` is true or `null`, never false.

`firstVideos` is `{"count", "bytes"}` of the album's finished videos (original and copy for watching). It is there only while a folder is set and no backup in it holds a video yet. `last.videos` is their number in the last good copy. `last.videosMissing` is there when a good copy lacks videos: `count` and `bytes` of those that did not fit, `space` (bytes that the disk needs more) and `lost` (videos that an earlier restore could not bring back). `progress` is `null` or `{"step", "done", "of"}`; while files are copied (`step` is `photos`) it also has `bytes` and `ofBytes`.

`drill` is null without a readable, valid private report or a configured backup folder. Otherwise it contains the check time `at`, `state` (passed, failed, incomplete or unverified), a list of mismatched categories `checks`, and `current`. Only a passed result with `current` true verifies this copy. The private digest stays on the server.

#### POST /api/admin/backup
Request `{"folder": "<absolute path>"}`. An empty or `null` folder clears the setting. Response `{"ok", ...status}`. `400` when a run is going, the folder does not exist, is inside the album's own folders, or cannot be written.

#### POST /api/admin/backup/run
Request `{"removals": true?}`. `removals: true` confirms pending removals. A missing source folder or required photo always stops the run. Starts a run in the background. Response `{"ok", ...status}`. In the status of a completed copy, `last.pendingUploads` counts unfinished transfers to resend after restoring. `last.missingOriginals` counts published uploads without a recorded original. A missing recorded file stops the backup.

#### POST /api/admin/backup/other-copy
Request `{"accepted": true | false}`. Records for all administrators whether the family keeps another copy outside the album, suppressing only the same-disk reminder on the overview (failed, stalled or old backups still show). Returns the updated backup status (including `otherCopy: true` when enabled).

#### GET /api/admin/unreadable
Administrator only. Lists uploaded photos (`upload_files`) and videos (`video_files`) with `status = 'error'` whose content hash is not already published in the album and that have not been marked done. Response `{"items": [{"id", "kind": "photo" | "video", "name", "day", "reason", "advice"}], "total"}`.

#### POST /api/admin/unreadable/done
Request `{"kind": "photo" | "video", "id": "<id>"}` or `{"all": true}`. Marks one or all listed unreadable files done for all administrators in `settings` without deleting any file or row. Returns the updated `{"items", "total"}` list.

#### GET /api/admin/tell-us
Administrator only. Response `{"ask": true | false, "report": [<line>, ...]}`. `ask` is `true` when an import has finished, none is running and nobody has answered the question on the overview yet. `report` is empty unless something failed. Its lines hold the versions, the system and error codes from fixed lists, never the text of an error, a name, a number of photos, an address or a file name. The album sends neither anywhere. See [Talk to the people who make Our Days](../guides/talk-to-us.md).

#### POST /api/admin/tell-us
Request `{}`, after "Tell us" as after "Not now". Ends the question for good for all administrators. Returns `{"ask": false}`.

#### GET /api/admin/grown-up
Administrator only. Response `{"askOverview": true | false, "dismissed": true | false, "revision": "<sha256>", "people": [{"id", "name", "names", "group", "face", "firstYear", "grownUp", "grownSince", "needsAsk", "birthday", "hasFullBirthday", "unknown", "unknownAge"}]}`. `unknown` lists the people because of whom the album still asks about this child, `unknownAge` those of them without a birthday or an answer (see `exam` in [auto-name](#get-apiadminpeopleauto-name)). Lists non-pet family members with a face crop URL (when available) and earliest camera-dated photo year. `askOverview` is `true` after the first finished import while no import is running and at least one person still needs an answer (either unanswered, or older dated photos arrived before their saved `grownSince` year).

#### POST /api/admin/grown-up
Administrator only. Request `{"action": "later"}` (hides the Overview question for the currently pending people while keeping the card in Family) or `{"action": "save", "revision": "<sha256>", "people": [{"id", "grownUp": true | false, "birthYear": "" | "YYYY"}]}`. Verifies `revision` inside the write transaction (`409` if Family or birthdays changed in another tab). Ticked members are stored in `person_grown_up` with `since` (their earliest camera-dated photo year at save time, or the current year when they have none) without inventing a birthday in `person_birthday`; unticked members may store a 4-digit year of birth (existing full `YYYY-MM-DD` birthdays are never overwritten). Saving advances `people_generation.revision`, and wakes the background face reader to compare faces again. Returns the updated state.

### Hidden photos and removed events

#### GET /api/admin/hidden
Response `{"years": [{"year", "photos", "events": [{"id", "title", "place", "start", "end", "deleted", "photos": [{"id", "kind": "upload" | "album", "date", "thumb", "preview", "play"?, "seconds"?, "reasons", "holds"}]}]}], "total", "albumDeletionsPending", "removedEvents": [...], "log": [<200 newest admin log rows>]}`.

`play` and `seconds` are there for a video: the address of its copy for watching, and its length.

`reasons` says why a photo is hidden: the sorted reasons of its active holds, any of `manual`, `documents`, `nudity`, `series`, `import`. `holds` lists those holds as `{"reason", "source", "at"}`, oldest first (`source` says what made it, for example `filter-documents` or `admin`). A photo hidden before holds existed has `[]` for both: the page shows it without a reason instead of guessing. Read only: restoring works as before.

#### GET /api/admin/media/<photo id>/<size>
A JPEG of a photo the album still has: a hidden photo that is not deleted for good, or a photo in an event that is in the album. Review pages use it to open visible photos full size too (Pets, training rounds). `<size>` is `full`, `preview` or `thumb`. `404` otherwise, including for photos deleted for good.

#### POST /api/admin/restore
Request `{"photo"}`. Returns one hidden photo to every event. Response `{"ok", "photo", "event"}`.

#### POST /api/admin/restore-event
Request `{"event", "confirm": "<the event id again>"}`. Returns every hidden photo listed under the event. Response `{"ok", "event", "restored"}`.

#### POST /api/admin/restore-many
Request `{"photos": [...]}`, 1 to 2,000. Response `{"ok", "restored", "skipped"}`.

#### POST /api/admin/restore-removed-event
Request `{"event", "confirm": "<the event id again>"}`. Puts a removed event back. Photos hidden inside it stay hidden. Response `{"ok", "event"}`.

#### POST /api/admin/delete
Request `{"photo", "confirm": "<the photo id again>"}`. Deletes a hidden photo for good. An uploaded photo loses its three images and its original. A photo of the first archive stays hidden for good and its files stay on disk (`filesKept: true`). The favourite mark, face data and cover votes of the photo are erased. Response `{"ok", "photo", "event", "kind", "filesKept"}`.

#### POST /api/admin/delete-many
Request `{"photos": [...], "confirm": <the number of photos sent>}`. Response `{"ok", "deleted", "filesKept", "skipped"}`.

#### GET /api/admin/album-deletions
Response `{"photos": [<ids of archive photos deleted for good>]}`, sent as an attachment `album-deletions.json`.

### Needs review (proposals)

#### GET /api/admin/privacy-scan

Administrator only. Returns availability, state, threshold and counts for the current or most recent pass since the service started. `checked` includes `hidden`. The progress numerator is `checked + skipped + errors`. No filenames, scores or photo IDs.

#### POST /api/admin/privacy-scan

Administrator only. Send `{"action":"start","threshold":0.4,"confirmed":true}` for a fresh local exposure check of visible pictures, or `{"action":"stop"}` to stop after the current picture. Threshold range is 0.01 through 1 inclusive. A second start while running returns 409. Matches are held immediately. Stopping keeps all holds. See [Privacy check](../parts/privacy-check.md#check-the-entire-album).

#### GET /api/admin/document-scan

Administrator only. Returns `{"state", "total", "checked", "found", "unsure", "skipped", "errors", "available"}` for the current or most recent "Check all photos again" in Documents and screenshots since the service started. `state` is `idle`, `running`, `stopping`, `stopped`, `failed` or `done`. `checked` counts photos read without error; `found` the photos hidden as documents during this pass; `unsure` the photos the check was not sure about, which stay in the album. No filenames, scores or photo IDs.

#### POST /api/admin/document-scan

Administrator only. Send `{"action":"start","confirmed":true}` to check every visible photo again with the document reader, cache and rule that new photos use, or `{"action":"stop"}` to stop after the current photo (a Stop during the last photo still ends as `stopped`). A second start while running returns 409. A document or screenshot is hidden as a document, under the write lock, only if the album did not change and nobody decided on that photo before (kept, shown in the album again, or answered in a round). Hidden photos are listed under "Hidden as documents", where "Show in the album" returns them and teaches the check. `400` when the reader is unavailable or the request is malformed.

#### GET /api/admin/review

For a match from a fresh scan the card contains a numeric `scan` identifier. Return those identifiers in `scans` keyed by photo ID when deciding. A stale decision returns 409.
Response `{"kinds": {"document": {"total", "items": [...]}, "sensitive": {...}}, "page": 120}`. Each item is `{"photo", "score", "hidden", "date", "event", "eventTitle", "thumb", "preview"}`. `score` is `null` for proposals from the local privacy check.

#### POST /api/admin/review/decide
Request `{"kind": "document" | "sensitive", "photos": [...], "action": "hide" | "keep"}`. Closes the proposals. Response `{"ok", "decided", "changed", "stillHidden", "skipped"}`. `changed` counts visibility changes. `stillHidden` counts photos kept in this check that another reason still hides.

### Training

#### GET /api/admin/training

`jobs.ready` counts published uploads. Use `/api/library` for the visible album total and `/api/admin/inbox` for the privacy queue. `jobs.failed` is the sum of `jobs.fileErrors` and `jobs.failedJobs`. Only the latter are processing jobs eligible for retry.

Signed-in administrators receive `{modules, jobs}`. Each module has `module, revision, version, rounds, answers, pending, state, audit, running`. Modules are `documents, nudity, faces, series, covers`. The covers module advertises `questions: true` when its question worker is registered. Without this field, use the existing event covers page. Rounds and answers exclude verification pages. Answers also exclude unsure and undone responses. Filter verification reports `state, checked, planned, candidates, minimum, errors, unsure, bound, target`. For `nudity`, `why` says why automatic hiding is still on after a change (`kept`) or went off without a click: `limits`, `answer`, `earlier` (a restored rule), `reader` or `backup`. It is absent when there is nothing to explain. A target alone grants no permission. The upload totals are `ready, waiting, background`. The `jobs.failed` count includes failed uploads and background jobs. `jobs.blocked` counts waiting stages downstream of a failed job and `jobs.blockedModules` lists their module IDs.

When a change to the album interrupts a face job, `jobs.faceRevisionRetries` lists the positive interruption counts for queued and working face jobs in job order. For example, `[2, 1]` means one job has paused twice and another once. No identifiers are included. A completed job drops out. The field is absent when there are no such jobs.


The series module also returns `fallback`. True means the last completed pass kept the starter after the learned rule failed to improve on it in an independent check. The indicator survives undo and reflects the last completed stack or scene pass. Previewing a pass leaves it alone. The scores stay private.

Both filter modules also return `hiddenCount`, the number of automatic holds that can be reviewed in the album. A photo held by both filters appears in each count.

The private `faces` module includes `readerConfigured` (boolean). A false value means the background face reader is not set up. A true value does not guarantee a completed scan. On earlier services the field can be absent.

The module can return `agreement`, an array of `{member, checked, wrong, per100, policy}`. Each row compares review predictions with held-out library labels, counting at most one check per independent group for that person. The rate `per100` is null when `checked` is zero. The policy is `starter`, `family` or `person`. A stale or absent review index gives an empty list. Scores and thresholds stay private to the worker. These statistics never enable automatic naming.

#### GET /api/admin/training/hidden
Sign-in is required. Optional query parameters are `module` (`all`, `documents` or `nudity`), `offset` (default 0) and `limit` (1–96, default 48). The response contains `revision, total, offset, limit, items`. Each item has `module, photo, source, kind, run, private, date, eventTitle`. Use the training photo preview only after the administrator chooses to reveal that item.

#### POST /api/admin/training/hidden/return
Send `module` (`documents` or `nudity`), `photos` (1–96 distinct IDs), the list's `revision` and a fresh `retry` token. The result gives `ok, returned, stillHidden, revision`. A stale revision gives 409. Repeat the same request and token after a lost reply. Returning releases only this filter's hold. Other holds still apply. A passed check pauses and a check in progress continues. With the worker off, the answer is saved and learning waits for an enabled reader. Undo restores the previous suggestion if there was one and records no Keep vote.

#### GET /api/admin/training/<module>/round
Reads `{module, revision, round, total, answered, question}`. Without an open round, both round and question are null. A question supplies `id, position, kind, photos, choices, private`, plus `subject: {photo, face}` for faces. Photos are identifiers only. Cover comparisons include `question.current`, the photo ID of the current cover.

Series questions have a `kind` from `width-1` (closest) to `width-5` (most varied). The first ID in `photos` is the proposed cover. Offered `choices` tokens are: `documents` (`document`, `screenshot`, `ordinary`, `unsure`), `nudity` (`hide`, `keep`, `unsure`), `faces` (`yes`, `other`, `outside`, `unsure`), `series` (`compact`, `all`, `different`, `unsure`), and `covers` (`first`, `second`, `third`, `current`, `unsure`, subset offered per question).

#### GET /api/admin/training/photo/<id>/preview
Private, uncached JPEG for a current question or a listed filter hold. For closed cards wait for an explicit Show action before fetching. Cover the next card again.

#### POST /api/admin/training/<module>/more
All training writes take an integer `revision` and a fresh string `retry` for each intent. Replay the same body after connection loss. Successful writes prune retry receipts older than 30 days. Success returns `{ok, revision, …}`. On 409 reload the round. More opens at most ten questions and returns `round` or null if none are available.
When preparing documents or series takes background work, the response has a null round and `running: true`.
Read the dashboard for `running`, optional `progress: {done, total}` and `ocr` on the documents module.
Read the round again after the worker finishes. An ordinary answer releases only the document hold once the round closes.
A separate manual or privacy hold still protects the picture.

#### POST /api/admin/training/<module>/audit
For documents and private content, send `revision` and `retry` to check a fixed random sample of eligible groups. Read the resulting `round` through the usual round route. An empty pool returns a null round. A stale selection or an existing check for the same rule and reader returns 409. Refresh before trying again.

The states are `none`, `running`, `insufficient`, `passed` and `paused`. Offer a new check when `planned` is zero and `candidates` reaches `minimum` (60). A smaller sample cannot pass. Results remain private to administrators. Each page closes after at most ten answers. Confirmed hides take effect then, even if the check fails. The answers do not teach the filter.
While running, errors and the upper bound are withheld. An unsure answer counts as an error and is also counted separately. A pass requires 60 checked groups, zero errors and a one-sided 95% upper error bound of at most 5% for the frozen population. A changed reader or a restored copy of a checked rule cannot inherit permission. A passed check leaves automatic hiding off. Only an explicit administrator decision can enable it for the remaining frozen candidates. New arrivals still go through their own import checks.

#### POST /api/admin/training/<module>/toggle
For `documents` and `nudity` only. Show the control when `audit.state` is `passed` and `audit.enabled` is a boolean. Send `{enabled, revision, retry}` with a boolean, the module revision and a unique retry key. Success returns `{ok, revision, enabled, run}`. The run is a number on first enable and null when switching off or already enabled. Refresh the dashboard after success or 409. Each filter has its own switch. With private screening unavailable, a previously passed privacy check is shown as paused and cannot be enabled.

A confirmed error pauses the filter and clears its permission. An upgrade from a version without switches and a backup restore both leave automatic hiding off. Switching off prevents further holds, including prepared work. Existing holds remain available for explicit return.

#### POST /api/admin/training/<module>/answer
Add `question` (integer id) and `answer` (one offered choice). An unsure answer takes one slot. Returns `closed` for the last answer. A second answer gets 409 with `answeredBy, answer, revision`.

For `series`, only `compact` accepts an optional `cover` ID from this question (otherwise 400). Omitting it uses the first photo. This creates an expandable stack. `all` keeps each frame visible and `different` records different moments. `unsure` records no decision about the frames. A newer manual decision wins. On closing a round the service returns the background `run` ID. Reload after processing to find the next round, if any. Once series training is ready, a new import can open one optional round for uncertain groups with new frames. It leaves an open round alone.

#### POST /api/admin/training/<module>/back
After a reload, GET the round again. When `canBack` is true, send the returned `lastQuestion` as `question` to retract your latest answer. Older pages may send the current open card ID instead. Either ID retracts only the last answer in that round. Other administrators receive null for the previous ID and cannot undo it. A stale revision or a closed round returns 409.

#### GET /api/admin/training/<module>/runs
Returns `{revision, runs, versions}`. Each run carries `id, version, state, report`.

#### POST /api/admin/training/<module>/restore
Add a prior integer `version` to reapply it as a new version. Finish the current round first. Returns the new `run` id. Restoring or learning a rule creates a new version. Automatic hiding stays paused until that version passes its own audit. One exception: when answers change the limits of `nudity`, a passed audit and its switch carry over while the audit still proves the same. `candidates` may then be smaller ([the rule](../parts/privacy-check.md#what-it-learns-from-your-answers)). The worker checks this again before committing any hold. Restoring a series rule runs a pass with its earlier cutoffs for grouping decisions and cover selections and opens no new round.

#### POST /api/admin/training/<module>/runs/<id>/undo
Reverse actions that still belong to this completed or superseded run and whose current value matches. Returns `restored` and `skipped` (an array of object types, ids and reasons). A `laterEdit` or `laterUndo` supersedes this action. A `changed` object no longer matches the saved result. The run report retains its original counts and adds `undone`, `restored`, `skipped` and `laterUndo`. The current rule remains in effect.

### Held uploads (inbox)

#### GET /api/admin/inbox
Response `{"review", "held": {"copy", "frame", "unsure", "video"?}, "total", "training"?, "backupFailed"?, "people"?, "peopleReady"?, "peopleChecks"?, "videoFaces"?, "tripQuestions"?, "tripQuestionsUnavailable"?}`. Visible trip questions, including deferred ones, count towards `total`. `videoFaces` is the number of faces in videos that wait for a name. Naming them is optional, so they do not count towards `total`. The service omits empty counts and reports `tripQuestionsUnavailable` if it could not refresh the list.

#### GET /api/admin/optional-tools
Response `{"people": "off" | "indexed" | "empty" | "unavailable", "screening": "off" | "configured" | "incomplete"}`. It reads configuration only.

#### GET /api/admin/held
Query `offset`, `limit` (24, 48 or 96), `category` (`all`, `match`, `document`, `unmatched`; with the privacy check on, `sensitive` instead of `match`). Response `{"available", "members", "sourceLanguage", "exact", "counts": {"copy", "frame", "unsure"}, "total", "offset", "page", "category", "totals", "compared", "filtered", "ticket", "unsure": [<cards>], "last"}`. Each card has `id`, `date`, `document`, `thumb`, `preview`, `full`, `category`, `suggested`, `unmapped`, and `twin` when a look-alike is in the album.

A photo imported without names that the album has already read for faces also has `names`: `{"confirmed": [ids], "sure": [ids], "maybe": [ids], "others": 2}`. `confirmed` was named in Confirm people. `sure` and `maybe` are suggestions of the album. `others` counts the faces left without a sure name. Private photos and documents have it too, only here and only for an administrator. A photo that is not read yet has `unread: true` instead. Older servers omit it.

An administrator can request `category=recheck`, `flagged` or `unverified` on a screened album. Each view returns `recheck` counts for the three groups and one page of still-private cards. The first view shows no direct exposure signal under the current region thresholds. The second shows a direct signal. Missing or outdated evidence, incomplete checks and prior manual holds stay in the third group. No scores are returned. No view changes a decision or grants publication rights.

The administrator view `category=sensitive` combines all three groups. Each private card has a `privacyResult` of `recheck`, `flagged` or `unverified`. The mixed and cleared views both provide `resumeParts` for exactly the eligible cleared set across all pages. The general list does not request this comparison. `totals.cleared` counts waiting photos that lost the private mark because the limits changed. It is missing when there are none. They have `private: false` and are part of `recheck`.

When available, `members` contains only `id` and the localized `name` map for each current person or pet. The list comes from the same settings snapshot as `suggested`. Use the page language first and `sourceLanguage` as fallback. Older servers can omit these fields.

#### GET /api/admin/uploads/batches

The administrator's list of unfinished browser uploads, newest first. Identical fields and limit to the protected batch list.

#### POST /api/admin/uploads/batches/<batch>/discard

Same body and result as the sender's discard. Administrators may also close older browser drafts.

#### GET /api/admin/upload-media/<id>/<size>

Administrator review of retained uploads, including set-aside and removed pictures. Sizes are `thumb`, `preview`, `full` and `print`. Permanent deletion ends access.

#### GET /api/admin/upload-media/<id>/play

The copy of a video for watching, with byte ranges. It also opens videos that are hidden, set aside or wait for a decision. A video whose pictures are not checked yet answers `404` here too.

#### GET /api/admin/photo-counts

Authenticated, aggregate only. The visible album total counts event placements, including visible stack frames. Subtract `purged`, `hidden`, `removed` (only in removed events) and `unlinked` (missing from all events) from `published` upload records, in that priority order. Add `other` visible photos to get `distinct`. Add `repeated` visible placements to get `totalPhotos`. Close and reopen after concurrent edits to obtain a new snapshot.

#### GET /api/admin/turns

Returns the state of the local rotation check, availability, progress, unreadable count, saved rotation count and up to 24 active suggestions. Supply an optional nonnegative `offset` in steps of 24. The response includes the actual page `offset` and the total `remaining`. If a page disappears the last available page is returned. Each suggestion is a visible photo and a clockwise quarter-turn count. Only administrators can see the check.

#### POST /api/admin/turns

An administrator sends `{"action":"start"}` or `{"action":"stop"}`. Starting while the check is active does not create another worker. A stop takes effect between batches. To confirm one view send `{"action":"save","photo":"picture-a","before":0,"turn":1}`. Both turn values are integers from 0 to 3, clockwise from the imported view. A stale angle returns 409. Saving zero restores or keeps the original view and excludes the photo from future suggestions. The original file stays unchanged.

For one atomic save across pages send `{"action":"save-many","changes":[{"photo":"picture-a","before":0,"turn":1}]}`. Include 1 to 2000 distinct visible photos. The response contains `ok` and `saved`. A stale angle, duplicate ID or unavailable photo prevents the entire save.

#### GET /api/rotated/<photo>/<turn>/<size>

The album year response supplies a derived view for visible rotated photos. The service checks the current rotation and visibility before rendering a thumbnail (`thumb`), preview (`preview`) or full display copy (`full`). Hidden, deleted and obsolete rotations return 404. Original downloads are separate.

#### GET /api/admin/dates
Administrators only. Example response `{"undo":null}`. When present, the opaque key reverses the most recent correction, including after a restart.

#### POST /api/admin/dates/preview
Use album and year reads to choose an event. Example request `{"event":"spring","photos":["picture-a"],"date":"1975"}`. Omit photos for the entire event. Provide a real YYYY-MM-DD, a four-digit year, or an empty string for unknown. Every selected stack travels together. Example response `{"count":3,"extra":2,"year":"1975","event":"dated-example","ticket":"opaque"}`. The total includes extra stack frames and any selected hidden photos. Unknown dates go to `unknown`. Whole events retain their IDs. Part of an event forms its own dated group.

The optional `onlyUndated: true` flag is for the default **Without a date** view. Supply explicit photo IDs from one event and a nonempty date or year. The server rejects the change with 409 if any selected or linked stack frame already has a date or a year. This flag applies to both preview and confirmation.

#### POST /api/admin/dates/apply
Repeat the preview body with its ticket after confirmation. Example response `{"count":3,"extra":2,"year":"1975","event":"dated-example","undo":"saved-key"}`. A stale comparison returns 409. Corrected groups stay separate during later imports. IDs, people, hidden state and favourites follow the pictures. File bytes stay unchanged.

#### POST /api/admin/dates/undo
Example request `{"undo":"saved-key"}`. Example response `{"ok":true}`. An expired key or intervening changes to affected events return 409. Refresh before deciding again.

#### GET /api/admin/pets

Admin review for marked pet photos. Returns a revision, pet members, groups in descending photo count, thumbnail references and import summaries. Clear pet candidates waiting for import review stay unpublished. No fingerprints or image vectors are returned. Server suggestions carry `suggested`. Dismissed candidates carry `skipped`. `unavailable` maps pet IDs to counts of unavailable manual labels.

#### POST /api/admin/pets

Send `revision`, `photos` (1 to 200 IDs) and `action`. Use `name` with either an existing pet `member` or a new `name`. Use `remove` to remove assignments made here. `skip` and `restore` dismiss or reopen a reader suggestion without changing its photo or a library tag. Refresh after a conflict. To remove all unavailable labels for one pet after confirmation, send `revision`, `action: "clearUnavailable"` and `member` without `photos`. The operation never publishes uploads. `notOurs` marks unnamed photos as animals that are not family pets: they leave the queue and the groups, and no pet label or family member is made. `ours` puts them back in the queue. Each photo row also has `full`, the full-size image address, and `notOurs`.

#### GET /api/admin/pets/scan

Returns the state and counts for the current or last check on this service. Requires an administrator session.

#### POST /api/admin/pets/scan

An administrator starts a local check for missing comparisons with `{"action":"start","confirmed":true}` or stops it with `{"action":"stop"}`. GET only reports progress. Both return `state` (idle, running, stopping, stopped, done, failed or updateReader), `available`, `total`, `checked`, `saved`, `candidates` and `errors`. A second start during a check returns 409. No photo IDs or features are returned. The next run skips completed rows, including dismissed suggestions. Only published uploads that are visible and passed privacy and document screening are eligible. Each comparison also needs a fresh clear verdict.

#### GET /api/admin/homes
Administrator only. Private home labels and coordinates never go to the album or TV. The latest administrator choice survives a restart. Example response

```json
{"homes":[{"id":"nest","name":"Nest","place":"","lat":10,"lon":10,"from":null,"until":null}],"grouping":{"awayKm":60,"bridgeKm":300,"weeklyHomeGroups":true},"undo":null}
```

#### GET /api/admin/homes/questions

Administrator only. Returns the saved album's visible trip questions without a settings preview. Use `?count=1` for `{"total":15}` or `?offset=12` for the next page. The response has `rows`, `offset`, `limit` (12), `total`, `suggestedCount` across all pages, an opaque `version` and the last available `undo` token or null. The final page adjusts after a decision. A row includes `photo`, `date`, `thumb`, `full`, `people`, `reason`, `options`, `suggested`, `trip`, `home`, `protected` and `later`. The reasons explain missing location, dates, proximity and shared travellers. Each option has an opaque `key`, place and date. A kept trip can also supply a title. Unresolved rows survive a stack, series or cover choice. A protected row without a current destination stays visible but cannot be moved using a stale suggestion. Hidden photos stay out of rows and counts.

#### POST /api/admin/homes/questions/apply

Send `{"version":"list-key","photo":"upload-example","choice":"trip-key"}` using an offered key, `home` when allowed, `own` for an independent event or `later` to defer. Send `{"version":"list-key","all":true}` for one atomic decision on all current suggestions except those deferred. A success returns `changed`, the number of placements, `skipped` and `problems`: one `{photo, date, error}` for each photo that stays a question, with the reason. The others are placed. Fetch the list again for its new version and undo key. Only the chosen photos move, in the events as they are stored. An event that a new grouping would make differently, also the chosen trip itself, stays as it is and never blocks an answer. When no photo can be placed the answer is 400 with `error` and `problems`: the photos of the trip are still in one event with photos from home, and need a grouping preview first. A stale list or invalid destination returns 409. Refresh before deciding again. Only changes to what grouping reads make a list stale: events, grouping rules, hidden or removed photos, manual edits, stacks, series and covers. Background work such as face and pet recognition or privacy checks does not.

#### POST /api/admin/homes/questions/undo

Send `{"undo":"saved-key"}` to restore the previous placement or deferral. A bulk action has one undo. The last placement and grouping change share an undo slot. An obsolete token returns 409. Success returns `{"ok":true}`.

#### POST /api/admin/homes/preview
Preview and apply accept up to 524,288 bytes, including decisions made on earlier pages. Choosing a home or separate placement affects that photo only. Deferred photos can still be reviewed when a trip on their date is locked. A renamed short trip still needs explicit confirmation.

Send the previous example without `undo`. Use numeric decimal degrees for latitude and longitude, a unique short ID for each home, non-overlapping inclusive YYYY-MM-DD ranges or null for open ends, 1–2000 km away and 0–20000 km bridge. Empty homes turn off the trip rule. A home at exactly 0,0 is refused with 400: it is a placeholder, not a place. Example response `{"before":18,"after":16,"tripsBefore":1,"tripsAfter":2,"moved":12,"shortHomeJoined":2,"shortHomeKept":[],"restedCovers":0,"ticket":"opaque"}`. Counts cover visible events, their trip subset and visible photos changing event IDs. Only untouched automatic uploads with known days are regrouped. Archive events, manual names, moves, splits, merges and edits keep their photos. When weekly home grouping is on and a home is set, untouched automatic everyday (`day`) events whose located photos are all at home (at least one located at home, none away) also join their home week together with their stacks, series, series choices and cover votes (`shortHomeJoined`); when two chosen covers land in one week, the newest stays and `restedCovers` counts those that rest until Undo. A short home event whose split across two weeks would cut a stack, series or series choice stays out (`shortHomeKept` with `reason`: `splitStack`, `noLocation` or `edited`). An edited or referenced event (stacks, series, cover choices, renamed, notes, hidden photos) may still change its kind: it becomes a trip when at least two of its visible photos have a location and all of those are away (one, for a one-photo event), and a day when all are at home. Photos without a location never block. A manual group or merge keeps the kind a person chose. `typeOnly` counts these kind changes. `kept` lists the events that stayed as they are, with `id`, `title`, `kind`, `reason` (`mixed`: some photos at home and some away; `noHome`: located photos on dates no home covers; `tooFew`: only one located photo), `start`, `end` and `home`, `away`, `unknown` counts. `mixed` repeats the mixed ones in the earlier form. The signed-in preview also includes `pending` photos and `short` trips. Each pending row has `photo`, `date`, `thumb`, `full`, `options` (each with `key`, `place`, `date`, `kept`, and `title` for a kept trip), `suggested` (the key to pre-select or `''`), `trip` (its name), `reason` (`no_location`, `trip_dates`, `near_trip`, `travellers`), `choices` (the values this row accepts) and `lone` for a single trip photo next to a kept trip. A kept trip covers the dates of its visible photos, one day either side, and its key is `kept:<event id>`. Optional `choices` maps a photo ID to an offered trip key, `home`, `separate` or `confirm` for a short trip. Choosing a kept trip adds the photo to that event and leaves its title, cover and stacks alone. Preview again after choosing and send the same choices with the returned ticket. The service recalculates destinations before applying.

#### POST /api/admin/homes/apply
Repeat the preview body with its `ticket`. Example response `{"before":18,"after":16,"tripsBefore":1,"tripsAfter":2,"moved":12,"shortHomeJoined":2,"shortHomeKept":[],"restedCovers":0,"undo":"saved-key"}`. The current grouping, moved references (stacks, series, series choices and cover votes) and rules for future imports change in one SQLite transaction. A stale plan returns 409. Preview again.

#### POST /api/admin/homes/place
Answers trip questions without a preview, with the saved rules. Send `{"choices":{"upload-…":"kept:uploaded-event-…"}}`, within the 65,536 byte request limit. Each answer is an offered trip key, `home` when allowed, or `own` for an independent event. For a lone trip photo, `own` confirms the short trip. Use `/api/admin/homes/questions/apply` to defer a photo. Example response `{"before":18,"after":18,"tripsBefore":2,"tripsAfter":2,"moved":1,"placed":["upload-…"],"skipped":0,"problems":[],"pending":[],"undo":"saved-key"}`. Photos are placed in the stored events and nothing else changes; `problems` and the 400 answer are those of `/api/admin/homes/questions/apply`. When no chosen key is offered any more, the answer is 409. Ask again with a fresh preview. A photo that is no longer an open question (its event was changed by hand, or it was placed already) returns 400 and has to be moved from its event. This admin-only route takes explicit choices. Photos to decide uses `/api/admin/homes/questions/apply` to check the list version and apply one answer or the entire batch.

#### POST /api/admin/homes/undo
Send `{"undo":"saved-key"}`. Example response `{"ok":true}`. Only the latest regroup or placement has Undo. Undo restores moved events together with their pre-apply stacks, series, series choices, cover votes, cover examples and automatic covers, surviving automatic covers, automatic stacks and album-closed (`open` → `gone`) series added after Apply. Undo refuses photos that a stack or series has referenced since they joined a kept trip, or any regrouped event that a person edited or imported into since (returning 409 with a clear reason and keeping the later work).

#### POST /api/admin/homes/dismiss-short
Administrator only. Send `{}`. Records that the one-time Overview notice for short home events has been dismissed (`overview.shortHomeOfferDone`), without moving any photo or event. Returns `{"ok":true}`.

#### POST /api/admin/homes/names/preview
Administrator only. Send `{}`. Names each automatic trip after its city, island or region from the offline place list, else keeps its country, and writes nothing. A city is chosen when at least 60 % of the trip's located visible photos lie within 15 km of it or of its suburbs in the same country; else a large island when all of them lie on it; else a first-level region when every photo has a city within 100 km and the nearest ones are all in it. Names taken from the place list never seed the names of later trips. Only trips with `titleSource` `auto` that no person has edited, and that carry a country or no place, are considered. Trips named after a family place and trips with any manual change keep their names. Example response `{"renamed":2,"unchanged":5,"manual":1,"familyPlace":0,"unlocated":1,"changes":[{"id":"uploaded-event-trip-…","before":"Coastland · 1–3 June 2020","title":"Seaside · 1–3 June 2020","titleUk":"Морське · 1–3 червня 2020"}],"ticket":"opaque"}`. `changes` lists at most 200. Without the place list the service answers 400.

#### POST /api/admin/homes/names/apply
Send `{"ticket":"opaque"}` from the preview. Changes only the title, Ukrainian title and place of those trips. Photos never move, and nothing is written to the person edits, so the trips stay regroupable. Example response `{"renamed":2,…,"undo":"saved-key"}`. A changed album returns 409. Preview again.

#### POST /api/admin/homes/names/undo
Send `{"undo":"saved-key"}`. Restores the names of the latest rename, for 30 days. If any renamed trip changed since, the server refuses with 409. An apply that renames nothing returns the same `undo` as before.

#### GET /api/admin/imports/progress

Administrator only. Returns up to ten recent transfers under `background`, with times, counts and states but no continuation keys. The activity log includes these summaries alongside its existing batch actions.

The admin-only `processing.stages` list covers open or failed work. Counts use distinct photo IDs per stage, including repeated evaluations. A photo is done when all open jobs for that stage have passed it. A completed queue returns an empty list. `waitingReview` and `fileErrors` count current waiting and error records across uploads. The time estimate uses remaining operations. Sender progress remains scoped to its own transfer.

While videos of an import are prepared or checked, the list begins with the stage `video`: the videos of the imports that still have work, and how many of them have a result. `received`, `checking`, `fileErrors` and `waitingReview` count videos too.

With uploads enabled, `processing` reports album-wide `state`, `received`, `checking`, `placing` (batches), `receiving`, `fileErrors`, `stages` and nullable `secondsRemaining`. Held files awaiting a decision do not block completion. A sender who never closes a transfer will still appear as receiving.

#### GET /api/admin/imports
Signed-in administrators only. Finished app imports, newest first. The photo count includes published photos currently hidden. An import of videos has their number in `videos` instead, and `photos` is 0. Each card in `unsure` under `/api/admin/held` also carries `batch` and `sender`. Names follow the current family list. A missing label is `null`, a removed member is `{"removed":true}`. An uploader label grants no rights.

```json
{"imports":[{"batch":"aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa","created":"2025-03-02T15:00:00+00:00","sender":{"id":"ren","name":{"en":"Ren","uk":"Рен"}},"photos":5,"undo":null}]}
```

#### POST /api/admin/imports/preview
Send `{"batch":"aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"}`. Example response `{"count":3,"shared":1,"ticket":"opaque"}`. Only visible published photos and videos unique to this import can be hidden. Another finished delivery or approved link protects a shared picture. Pending photos, hidden pictures and files stay as they are.

#### POST /api/admin/imports/hide
After confirmation, send `{"batch":"aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa","ticket":"opaque"}`. Example response `{"count":3,"undo":"saved-key"}`. A stale preview or an outstanding hide returns 409. Refresh the list before trying again.

#### POST /api/admin/imports/undo
Send `{"batch":"aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa","undo":"saved-key"}`. Example response `{"count":3}`. The list retains the key across restarts. Undo affects only this action. A later review decision, manual return or permanent deletion takes priority. An expired key returns 409.

#### POST /api/admin/imports/dispatch
Send `{"action":"retry","dispatchId":"cccccccccccccccccccccccc"}` (or `"batch"` / `"batches"` for explicit 32-hex batch IDs on `"retry"` only) or `{"action":"dismiss","dispatchId":"cccccccccccccccccccccccc","ticket":"tttttttttttttttttttttttt","confirmed":true}` (using the opaque 24-hex `dispatchId` and `dispatchTicket` from `GET /api/admin/imports/progress`) for blocked background transfers (`attempts >= 5`, `state: "attention"`). `"retry"` resets the attempt counter and wakes the placement worker after an administrator restores a changed member alias or resolves a trip conflict; `"dismiss"` accepts only `dispatchId`, `ticket` and `confirmed: true` (rejecting raw `batch`/`batches`), closes the blocked transfer without publishing its photos, sets its unpublished files aside as `"dismissed"` with an undoable `held-*` step (so **Sort imports → Undo** can reopen them for manual placement, while future imports skip them until undone) and records the action atomically in `admin_log`. Returns `{"ok":true,"action":"retry","batches":1,"files":2}` or `{"ok":true,"action":"dismiss","batches":1,"files":2,"heldBatch":"held-20261219T130000000000"}`, `409` if the blocked set changed before confirmation, or `404` when no longer blocked.

#### GET /api/admin/held-media/<file id>/<size>
A JPEG of a held upload, for an administrator. `404` unless the file is `ready`, `similar` or `document`.

#### POST /api/admin/held/decide
Request `{"action": "dismiss-copies" | "add-frames" | "dismiss" | "dismiss-unsure", "photos"?, "ticket"?}`. `dismiss` needs `photos` (up to 500 file ids). `dismiss-unsure` needs the `ticket` of the list the page shows, else `409`. Response `{"ok", "batch", ...counts}`. The `batch` can be undone.

#### POST /api/admin/held/add
Request `{"photo": "<file id>", "members": [...], "suggested"?: [...], "privacyChecked"?: true, "date"?}`. Adds one held photo, choosing the event by its day and place. Response `{"ok", "event", "year", "eventTitle"}`. `suggested` names the `members` that the page had filled in from a suggestion. The album keeps this and does not use these names as examples or answers for recognition.

#### POST /api/admin/held/confirm
A signed-in administrator who opened this held image sends `{"photo": "<file id>", "privacyChecked": true}` after checking it. Returns a temporary `confirmation` scoped to this session and photo. It expires one hour after the preview or when the photo is acted on. This request never publishes a photo. Keep the confirmation in page memory only.

#### POST /api/admin/held/resume-cleared
After one administrator confirmation, send each entry from the selected private or cleared view in `resumeParts` with `confirmed: true`. Each includes a batch, a ticket and up to 24 photo IDs from finished imports. Revalidates the rule, files and decisions. Returns `{"resumed": 12, "added": 8}` for a portion with eight ready photos and four awaiting other checks. On a conflict (409) reload the recheck view. Completed portions stay committed. No training answers are recorded.

#### POST /api/admin/held/add-many
Request `{"photos": [{"photo", "members", "suggested"?, "notDocument"?, "differentPhoto": true, "confirmation"?}]}`, 1 to 96. All or none. Each private photo requires its own live confirmation. A blanket privacy flag cannot authorize a batch. `suggested` has the same meaning as for one photo. Response `{"ok", "batch", "added", "events"}`.

For reviewed old photos, request `category=prints` (face and print cues) or `category=undated` (other cleared, undated imports) from the held list. Send `oldPhotos: true` and the matching `printProof` on each selected entry in `photos` with `differentPhoto: true`. Only this reviewed path accepts an empty `members` list for an undated print. A stale selection needs a new review. The same undo applies.

In `category=all`, `category=document` and `category=ordinary`, eligible document holds include `documentPrintProof`. All waiting and Needs details also expose `archiveProof` for every other picture that is not private, hidden or reported, also with a recorded date or a look-alike. Send this as `printProof` with `oldPhotos` and the usual undated fields, plus `ignoreCaptureDate: true` for a recorded date. A mixed selection needs `documentPrints` if and only if it includes documents. The server verifies both sets before publishing either. For an administrator-reviewed selection of rephotographed prints, set both `documentPrints` and `oldPhotos` to true. Each entry must carry its own proof as `printProof`, plus `differentPhoto: true`, `notDocument: true`, a `members` list (possibly empty), and `ignoreCaptureDate: true` for a recorded date. The server rechecks the entire selection before publishing. Any independent hold, stale preview or missing confirmation prevents the whole step. Undo restores document status and the source date.

#### POST /api/admin/held/name-old
An administrator can add an optional `member` to `photos`, a list of up to 96 published, visible, undated upload IDs including the `upload-` prefix. Returns `found` and `changed` counts. Preserves prior names and original files.

#### POST /api/admin/held/undo
Request `{"batch": "held-YYYYMMDDTHHMMSSffffff"}`. Response `{"ok", "returned", "taken"}`. The same request takes back a step on held videos.

#### GET /api/admin/videos/held
The videos that wait for an administrator, 12 at a time: first those that the check of their pictures holds, then those that only have no names, each oldest first. Query `offset`, `few` and `again`. Response `{"total", "offset", "page", "videos": [{"id", "sender", "date", "seconds", "document", "private", "likeHidden", "unnamed", "few", "who", "found": [{"at", "why"}], "preview", "play"}], "few", "groups": {"none", "outside", "faces", "album"?, "hand"?}, "own": {"reader", "waits": {"<reason>": <count>}, "asks": [{"batches", "sender", "videos", "since", "until", "answered"}]}, "members": [{"id", "pet", "close"}], "last": {"step", "videos", "allowed"} | null}`. `at` is in seconds. `why` lists `private`, `document`, `screenshot`, `unavailable` (the check did not work on this picture) or `small` (less than 240 pixels on the short side, too little for the check). `private` is also true when a picture could not be checked or is too small. `guess` is there only without a `date`: a date and time that the album is not sure of. `likeHidden` is true for a likely copy of a video that somebody hid. `unnamed` is true when only the names are missing, so the page may offer to add it with others. `few` counts the videos that wait until two family members are named, because their import asked for it. They are in `videos` only with `few=1`, after all others and with `"few": true`. `total` never counts them. `decide` takes them like any other, and the rule of two is then not checked, so a page has to say this first. `last` is the last step that can be undone. It is empty while the album takes no videos. `groups` counts the lists of the two routes below. `again=1` leaves out `album` and `hand`; the page sends it when it asks again every 20 seconds.

`own` is about the videos that the album adds by itself. `waits` counts all waiting videos by reason: `document`, `private`, `small`, `hidden`, `back` (somebody sent it back), `date`, `failed`, `forgotten`, `reading` and `comparing` (the album is not finished), `empty` (no face), `nobody`, `named` (only names by hand), `exam` (the album may not name this person by itself), `seen` ("Got it" was not pressed), `birth`, `twice`, `two`, `kept` (somebody to keep out may be in it), `left` and `ask` (see the next route), and `go` (it goes in now). `asks` has one question for each library and sender whose videos came without a list of people to keep out, when the album is sure of somebody in at least one. `answered` is true after the answer `somebody`, which can be changed. `reader` is false without face recognition.

#### POST /api/admin/videos/keep-out
Request `{"imports": ["<batch>"], "answer": "nobody" | "somebody"}` with the `batches` of a question in `asks`. Is there anybody who must stay out of these videos? After `nobody` the album adds those it is sure about, after `somebody` they wait. The answer counts for these imports only. One that was still arriving is a new question, and one with another answer keeps it. Response `{"ok"}`, or `404` when each of them has a list or is gone. The change history has it as `video-keep-out`.

`who` is `{"state", "faces", "aside", "named", "automatic", "suggested"}`. `state` is `looking` (the faces are not read yet), `read`, `failed`, `off` (no face recognition), `forgotten` (it had faces, but they were deleted when a person was forgotten) or empty: no faces are looked for while the check of its pictures holds the video, or when the import named its people. `faces` counts those that still need a name, `aside` those of people outside the family. `named` lists the member IDs from the import and from confirmed faces, `automatic` those from a passed check, and `suggested` those to ask about, which are never names. `members` are the people and pets that can be named; `close` is false for relatives and friends.

#### GET /api/admin/videos/group
Three groups of these videos, 48 at a time, the oldest first. Query `name` and `offset`. `none`: the album read the video and found no face. `outside`: every face was put aside as somebody outside the family. `faces`: faces were read, not all were put aside, and the album is not sure of anybody (no named face, no sure match, no enabled passed check). A video that is not read yet, could not be read, lost its faces when a person was forgotten, or is held by the check of its pictures is in none of them. Videos whose import asked for two family members are included. Response `{"group", "total", "offset", "page", "videos": [{"id", "date", "seconds", "thumb", "play"}]}`. `groups` in the list above has all three totals.

#### POST /api/admin/videos/group
Request `{"name": "none" | "outside" | "faces", "action"?: "dismiss" | "allow", "videos": ["<file id>"]}`, up to 48. `action` defaults to `"dismiss"`. Allows or sets these videos aside in one step; `"allow"` follows the same rules as `POST /api/admin/videos/decide` (`private`, `document`, deleted-for-good, and undated videos stay out). One that is no longer in the group stays as it is. Response `{"ok", "batch", "videos", "skipped", "reasons"}` with the number it took, how many stayed out, and why (`date`, `removed`, `private`, `document`, `gone`); `batch` is `null` when none could be allowed. The `batch` can be undone in one step (for 30 days after `"dismiss"`, and also after some or all allowed videos are published). `404` when none of them is waiting in the group any more. After Undo of `"dismiss"` the album looks for the faces again; after Undo of `"allow"` the faces stay.

#### GET /api/admin/videos/names
Videos that are in the album and that the family can see, 12 at a time, the newest first. Query `group` and `offset`. `album` (the default): nobody is named in them. `hand`: an administrator chose a name by hand. With `video=<file id>` the answer has only that video, in either case; `404` when it is not in the album or is hidden. Response `{"group", "total", "offset", "page", "videos": [{"id", "date", "seconds", "event", "preview", "play", "unnamed", "who"}], "members"}`. `event` is the title. `who` and `members` are as in `videos/held`, and `who` also has `chosen`: the member IDs chosen by hand that nothing else confirms. Only these can be taken out.

#### POST /api/admin/videos/names
Request `{"video": "<file id>", "members": ["<member id>"]}`. `members` are all names chosen by hand; an empty list takes them all out. Names from the import, from faces and from a passed check stay, and nothing else about the video changes. Response `{"ok"}`. `400` for an unknown member, `404` when the video is not in the album. The change history has it as `video-names`.

#### GET /api/admin/aside
What was set aside in Sort imports, 48 at a time. Query `kind` (`video` or `photo`; without it the first one that has any) and `offset`. Videos: the largest first. Photos: the last set aside first. Response `{"totals": {"video": {"count", "bytes"}, "photo": {"count", "bytes"}}, "kind", "offset", "page", "ticket", "items": [{"id", "date", "bytes", "private", "thumb", "full", "seconds"?, "until"?}]}`. `until` is the time in seconds when the album deletes the video by itself. `ticket` stands for exactly this list, all pages of it.

#### POST /api/admin/aside/return
Request `{"kind", "items": ["<file id>"]}`, up to 48. They wait in Sort imports again, as before. Response `{"ok", "returned"}`. `404` when one of them is no longer set aside.

#### POST /api/admin/aside/delete
Request `{"kind", "items": ["<file id>"], "confirm": <their number>}`, up to 48, or `{"kind", "all": true, "ticket", "confirm": <the total>}` for all of one kind. Deletes their files for good. The same file is not accepted again. Response `{"ok", "deleted", "bytes"}`. `400` when `confirm` is another number, `404` when one of them is no longer set aside or the list has changed since the ticket. The change history has both as `aside-delete` and `aside-return`.

#### GET /api/admin/videos/<file id>/frame?at=<seconds>
The JPEG of one picture that holds this video. The album makes it with FFmpeg when it is asked for and does not keep it. `404` when the video is not held or `at` is not one of its times in `found`; `400` when the picture cannot be made now.

#### GET /api/admin/videos/<file id>/date
Response `{"uncertain"}`: the date of a video in the album when only its file says it, otherwise an empty text. The viewer compares it with the date that the video has now, so a corrected one gets no mark.

#### POST /api/admin/videos/decide
Request `{"action": "allow" | "dismiss", "video": "<file id>", "privacyChecked"?: true, "date"?: "YYYY-MM-DD", "members"?: ["<member id>"]}`. A video with `private` needs `privacyChecked`, and one without a date needs `date`, also when there is a `guess`. When it is the day of the guess, the video keeps the time of the guess. `members` with `allow` says who is in the video. These names go into the event with it, and out again with Undo. They teach the album nothing, and correcting a face does not take them away. Response `{"ok", "batch"}`; the `batch` can be undone. An allowed video becomes `ready` and goes into an event when its import is finished. One that is set aside can be undone for 30 days; then its files are deleted.

### Similar photos: series and stacks

A stack shows one photo of a group and keeps the others one tap away. Nothing in a stack is hidden.

#### GET /api/admin/series/wider
Query `focus` (a group id), `refresh=1` (drop the cache). Response `{"available", "collapse": true, "compact", "progress", "series": [<card>], "open", "next", "undo"}`.

#### POST /api/admin/series/wider/decide
Request `{"event", "series": "<group id>", "keep": [<photo ids>], "different"?: true, "collapse"?: true, "hide"?: true}`. Offer Collapse only when the list includes top-level `collapse: true`. Older services can hide unticked frames even if the request includes that flag. On a supporting service, unticked frames stay available in an expandable stack by default. Keep at least one frame. Only explicit `hide: true` hides the others and allows an empty selection. Combining Hide and Collapse is invalid. With `different: true`, keep all frames to record separate moments. Response `{"ok", "hidden", "returned"}`.

#### POST /api/admin/series/wider/undo
Request `{"event", "choice": <id from "undo">}`. Response `{"ok", "hidden", "returned"}`. A changed stack or stale choice returns 409. Refresh the list before choosing again. Groups missing the cover of a standing stack are omitted in both review views.

#### GET /api/admin/event-series/<event id>
Query `focus`, `match=wider`. Response `{"available", "collapse": true, "series", "groups", "open", "title", "year", "undo"}`.

#### POST /api/admin/event-series/<event id>/decide
Same request and answer as `/api/admin/series/wider/decide`, for one event. Query `match=wider` widens the match.

#### POST /api/admin/event-series/<event id>/undo
Same as `/api/admin/series/wider/undo`, for one event.

#### GET /api/admin/stacks
Query `offset`, `focus`. Response `{"available", "total", "tucked", "offset", "page": 24, "stacks": [{"id", "event", "eventTitle", "date", "chance", "changed", "photos": [{"id", "shown", "seconds"?, "preview", "full"}]}], "last"}`. `seconds` is there for a video only.

#### POST /api/admin/stacks/decide
Request `{"stack", "action": "separate" | "hide"}`. `separate` shows the photos on their own. `hide` keeps the shown photo and hides the other visible members. Response `{"ok", "hidden"}`. Only these explicit stack decisions and cover changes provide manual series signals. A standalone photo hide supplies none.

#### POST /api/admin/stacks/cover
Request `{"stack", "photo"}`. Shows another visible photo of an active stack. Response `{"ok"}`. Selecting the current cover again is a no-op. Both stack writes reject missing or ended stacks. A new choice updates the series revision. Only the latest cover selection on each stack remains active. Selecting the original automatic cover again withdraws that preference. Undo withdraws the corresponding stack decision. Ten active signals with no open series round queue a background run without completing any width rounds.

#### POST /api/admin/stacks/run
Request `{"batch"?: "auto-YYYYMMDDTHHMMSS"}`. Stacks near-identical groups automatically for up to 15 seconds. Response `{"ok", "batch", "stacked", "photos", "sizes", "left", "more", "ownModel", "fallback"}`. `more: true` asks the page to call again with the same batch.

#### POST /api/admin/stacks/compact
Request `{}`. Starts the scene pass in a background thread and answers its progress.

#### GET /api/admin/stacks/compact
Response `{"busy", "events"?, "total"?, "stale"?, "failed"?, ...report}`. The completed report contains `ok, rounds, stacked, replaced, tucked, pending, separate, settled, answers, fallback, collapsed, separated, unchanged`. The last three counts cover new stacks, groups left separate and existing stacks left untouched. A series training run also records its batch ID.

#### POST /api/admin/stacks/undo
Request `{"batch": "auto-..." | "scene-<24 hex digits>"}`. Opens the stacks of that run. Response `{"ok", "removed", "restored"?, "skipped"?}`. A journalled scene run restores each unchanged connected group. Each skipped group has a type, an opaque ID and a reason. The older receipt still requires every stack to match.

#### GET /api/admin/series
The older queue of series found by `series/scan`. Response `{"open", "decided", "series": [...], "available"}`.

#### POST /api/admin/series/scan
Request `{}`. Looks for series of near-identical frames in the whole album and queues new ones. Hides nothing. Response `{"ok", "found", "added", "open"}`.

#### POST /api/admin/series/decide
Request `{"series": "<24 hex digits>", "keep": [<photo ids>], "skip"?: true}`. Response `{"ok", "series", "hidden", "returned"}`.

### Event covers

A cover vote stores a private versioned comparison of the displayed choices. The existing event cover response has no additional fields for these measurements.

The covers run report uses `changed` for the number of updated covers, including zero. A restored rule uses the saved weights and does not request another review round.

#### GET /api/admin/event-covers
Query `offset`. Response `{"card": {"event", "title", "date", "photos": [{"id", "url"}]} | null, "answered", "offset", "more", "undo", "revision"}`.

#### POST /api/admin/event-covers
Request `{"revision": "<from the last answer>", "offset"?, "action": "pick", "event", "photo"}` or `{"revision", "action": "undo", "undo": <id>}`. `409` when anything changed since the page loaded. Response: the same as the `GET`.

### People (needs the optional face index)

These routes answer `{"available": false}` (state) or `404` (pictures) when no index exists. The index is made by the recognition worker.

The input snapshot and the changed-file worker for the second reader are internal. They add no endpoint or response fields. File locations, birth dates and saved positions stay out of the recognition responses.

Changing a review generation adds no response fields. An open review can become stale. Reload after a conflict. The service uses proposals only for the current input revision.

The optional reader can prepare recurring groups from two or more events. The full membership stays private. The list returns only the displayed examples and counts.

#### GET /api/admin/people/auto-name

Only verified face and photo pairs for the selected person and rule can get a system name. A new picture never inherits that permission. Check answers stay separate from manual confirmations. Scores and birthdays stay out of family and importer responses.

Without the new index the overview returns an empty list and an empty revision. A stale write returns 409. Successful writes return `ok`, `paused` and `audit`.

The `audit` object has `state` (none, running, insufficient, passed or paused), `checked`, `candidates`, `planned`, `remaining`, `errors`, `bound`, `applyAfter` and `target`. Errors and the upper bound remain null until all answers are definite. The target and bound are fractions. Entries in `recent` and check `items` have `face`, `photo`, `date`, `source`, `crop`, `private` and `eventTitle`. The source is system even for a question and does not indicate the correct answer.

An administrator gets `revision` and `people`. Each member has `member`, `name`, `controls`, `audit`, `enabled`, `paused`, `total`, `recent`, `nextOffset`, `birthday` (true when one is saved) and `added` (photos that the album added by itself with this name). The first 50 visible system names appear newest first. For later pages, send `member` and `offset` set to the returned `nextOffset` together. The same envelope then contains only that member. Stop at `nextOffset: null` and refresh after edits. Keep face ids as strings.

`enabled` is true when the blind check or the exam on library names allows this person's names. `paused` is true when either of them stopped after a wrong name. `canTurnOn` says whether the toggle accepts `enabled: true`. `library` has `state` (none, insufficient, passed, paused or off), `allowed` (the last exam allows new names) and `exam` from the current index, or null: `checked` and `wrong` (occasions with a sure name of this person), `passed`, `proven` (the evidence of this person alone is enough to keep a permission), `own` (occasions each person needs), `family` and `familyNeeds` (occasions of the whole family, and how many it needs), `mixed` (member ids whom the album mixes up with this person) `unknown` (member ids of possible children whom the album knows too little to be sure of this child), `unknownAge` (those of them without a birthday or an answer about being grown-up), `twice` (events in which the album found this person twice on one photo, or 0 for fewer than two: the album then keeps asking) and `why`: `passed`, `few`, `confused`, `alone` (too few other people) or `shared` (the family's evidence is not enough). An index from before this exam has no `why`.

`doubts` is `{"total", "photos"}`: names of the photo library that look like a mistake, at most 6 of them. Each photo has the fields of `recent` and `looksLike`, a member id. Photos in the privacy check are left out.

#### POST /api/admin/people/auto-name/audit

Send `member`, `revision` and a unique `retry` key on each write. Reuse the key when retrying the same request. After a pause or inconclusive check, `audit.remaining` counts fresh candidates. A new check requires enough unused pictures for the whole sample. Earlier answers stay separate. Optional boolean `applyAfter` defaults to false. True gives advance permission for this draw only. The final page applies that name to the eligible checked population only on a pass (at least 100 definite answers, zero errors and an upper error bound of at most 1%). Sending `enabled: false` to the toggle endpoint withdraws consent.

#### GET /api/admin/people/auto-name/check

With `member`, returns the revision, audit and current questions. Control questions are independent of the recent names page.

#### POST /api/admin/people/auto-name/check

Add `answers` in page order with one string `face` and one `answer` per item. Answers are `yes`, `no` or `unsure`. A confirmed control error pauses automatic naming for that member. Hidden controls stay pending until visible again. If an unanswered example in the fixed blind sample becomes unavailable on refresh, the audit ends with insufficient evidence. The album keeps earlier answers and never substitutes another example.

#### POST /api/admin/people/auto-name/toggle

Add the boolean `enabled`. It covers the blind check and the exam on library names together. Enabling requires a passed check for the current rule and person, or a passed exam. Family views include automatic names only while this exact person and rule have an enabled, passed check. Switching off, pausing or losing permission retains the assignments for administrator review and removes them from subsequent family responses.

#### POST /api/admin/people/auto-name/remove

Add the string `face` and its `photo` id from any page. Removing a system name prevents it from returning automatically. A mismatched face and photo returns 409. This check also applies to a refusal during repeat verification. Here and in `check`, a refused name on a photo that the album added by itself sends the photo back to Sort imports. The answer then has `sentBack`, `stayed` and `others`, as for "Not X".

#### POST /api/admin/people/auto-name/label

Answer a question from `doubts`: `member`, `face`, `photo` and `answer`, `yes` or `no`, with `revision` and `retry`. "Yes" confirms the name. "No" records that this face is not that person, and the album no longer learns from the photo. The names of the photo library stay as they are. `409` when the question is no longer open.

#### GET /api/admin/people/auto-name/added

Photos and videos that the album added by itself, newest first, 50 at a time. Query `member` (optional) and `offset`. Response `{"total", "offset", "limit", "member", "photos", "news", "started", "doubts"}`. `doubts` is the number of open questions about names of the photo library. `news` lists members whom the album names after its own test and whom no administrator has read about yet; it is empty with `member` or `offset`. `started` is false until `seen` was sent once: until then the album adds no photo because of its own test. Each photo is `{"photo", "added", "date", "event", "eventTitle", "names", "canReturn", "thumb", "full"}`, a video also has `"media": "video"`, `seconds` and `play`. Hidden photos are left out. `canReturn` is false when somebody has worked on the photo since. `404` for an unknown member, `400` in an album without uploads.

#### POST /api/admin/people/auto-name/back

Request `{"photo"}`. Sends one such photo back to Sort imports, or a video back to "Videos to check". Response `{"ok", "sentBack", "stayed"}`. `404` when the photo is not in the list.

#### POST /api/admin/people/auto-name/seen

Request `{"members"}`, a list of member ids from `news`. They are not listed there again. The first call for an album also allows it to add waiting photos by itself. Response `{"ok"}`. `400` for an empty list or an unknown member.

While a restored album still has to repeat a later Forget, `added`, `back` and `seen` answer `409`, like the other actions here.

#### GET /api/admin/people/videos

Administrator only. Returns the waiting and unread video counts, reader availability, member IDs and the first page of the view `todo` (see below). No vectors are returned.

#### POST /api/admin/people/videos

Administrator only. Use `action=list` with `offset` for another page or `results=true` for per-person checks. Every action takes `view`, and `only` with a video ID for the faces of one video, and answers with a page of up to eight from it, its `total`, and `counts` of all four views:

- `todo` (the default): faces without an answer. The face seen longest comes first; the second face of a video counts with half of its time, the third with a third. Names do not change the order.
- `named`: faces with a saved name, or with one that the album gave: from a passed check, or because it was sure (`automatic`).
- `aside`: faces put aside as no family member.
- `ready`: no `faces` but `videos`, each `{"id", "names", "left", "preview"}`: cleared videos with a day and a name that are not in the album yet. `left` is how many of their faces still need an answer.

With `results=true` each of the `checks` has `member`, `taught` (videos with a confirmed face), `state` (`off`, `running`, `passed`, `failed` or `paused`), `enabled` and `covered` (videos that a passed check allows). A state other than `off` has `planned` and `done`. A state other than `running` has `available` and `needed`: how many more videos match, and how many of them a new check asks about. `paused` in the answer lists the people whose video names this answer has just paused.

A face has `id`, `video`, `at` (seconds), `crop` (base64 JPEG), `member`, `automatic`, `published` and `needsTwo`. A face in `todo` also has `suggested`: a member ID to ask about, or null. It is never a name. `teach` with this member confirms it. The matching runs in the background, so a new suggestion can take a minute.

With a member ID, Results also returns the next question. Use `teach` with `face` and `member` (empty to clear), `start` with a member, `answer` with member, face and `yes`, `no` or `unsure`, or `toggle` with member and boolean `on`. `aside` with `face` puts a face aside and takes its name away; `teach` takes it back. For a two-person import, `teach` queues placement when two different people have been confirmed. Otherwise the `place` action requires the video ID and the exact sorted list of confirmed `names`, and answers 400 for a video without a day. A stale list returns 409. See [the accuracy test for videos](../parts/recognition.md#video-tracks).

#### GET /api/admin/people/other-faces

With administrator access, request `offset` and `limit` (up to 24 groups). The optional `state` is `open`, `later` or `not_relative`. Returns a revision, total and items in descending photo count. Each item lists its id, photo and event counts, years, companion ids and up to six faces. Crops require an administrator session. Keep face ids as strings.

#### POST /api/admin/people/other-faces/decide

Supply `id`, `revision`, a unique `retry` key, `action` and `faces`. Use `assign` with a member id or `new` with a name and optional group (default `relatives`). Only selected, displayed faces get that name. Follow up on the remaining candidates in People. The actions `later` and `not_relative` always set the entire group aside. Omit `faces` for these actions. Existing clients can still send checked examples. Use `return` without any selected faces to bring the whole group back. Reconfirming an example after undo keeps its original face link. A link to a different photo returns 409. A stale revision returns 409. Repeat the exact request with its original key to recover a lost receipt.

The other-faces list also returns `offset`. Each item has `id, photos, events, years, oftenWith, faces`. Each displayed face has `face, photo, date, crop, uncertain, private`. Only authenticated administrators see the crops. The private flag does not change selection or publication. A successful decision returns `ok, member, confirmed, remaining`. The decision accepts only the face IDs shown in that group.

#### GET /api/admin/people/auto-name/forget

Request `member`. The response contains `member, revision, examples, confirmations, automatic, prints`. Counts may overlap. The preview changes nothing.

#### POST /api/admin/people/auto-name/forget

Send the preview's `member` and `revision`, a unique `retry` and `confirm: true`. Returns `ok` and the four counts. A changed set requires a fresh preview. Repeating the same successful request returns the original receipt.

#### POST /api/admin/people/auto-name/recover

While recognition recovery is pending, face training reads and writes return 409. The dashboard omits face agreement and reports zero pending face questions. A face round cannot authorize a preview during recovery. Other modules and their preview rights keep working. Successful recovery closes any restored face round and advances its revision without adding answers.

While recovery is pending the automatic names overview returns an empty `people` list, `recovery.count` and `revision`. Send that revision, `action` of `reapply` or `clear`, a unique `retry` and `confirm: true`. Success returns `{"ok":true}`. A changed request list requires reloading. The backup status can report `recovery.missing` and `recovery.at` if no independent history survived.

#### GET /api/admin/people
When enabled, the background reader refreshes proposals between requests. A pending review can return a conflict after a change. The optional planning cache is internal. This request never starts a comparison or returns stored rankings.

When `refreshing` is true and there is no card, retry the read with the same view, person and offset. Never resubmit the answer. The optional `update` field reports `queued`, `working`, `waiting`, `paused`, `off`, `blocked`, `retrying` or `failed`. While results are changing, `counts.next` is null and the `next` and `discover` views withhold cards. The zero-length response during refresh does not indicate an empty queue.

In a ready `next` response, `byMember` counts review cards before filtering. The empty key counts unnamed cards. An omitted key has zero cards. In `discover`, `groups` contains up to 12 items with absolute `offset`, representative `face`, distinct eligible photo `count` and distinct `events` for the whole unnamed group. The selected card contains only the review sample.

`waitingIndex` counts visible imports missing from the current index, including any withheld from matching. It is not a job count. A personal view may offer verification via `canVerify`. The optional `pets` dictionary holds names and example counts separately from human examples.

With `view=people`, each eligible group appears once per proposed name and decision state. Results use the same paging and counts as `discover` and add a `member` per group. An empty `person` includes all pending groups. Filter by member ID or by `@named`, `@unknown` or `@later`. `directory` holds totals for these three filters. `byMember` counts pending groups per proposed name. Actions apply to displayed examples only. Reopen postponed examples with `person=@later`.

Query `view` (`next`, `later`, `done`, `discover`, `people`, `guided`, `checks`, `focus`, `start`), `person`, `offset`. Response: the review state: `{"available", "revision", "view", "person", "offset", "total", "counts", "checks", "waitingIndex", "examples", "undo", "card", "guided"}`. `card.faces` lists `{"id", "date", "event", "assigned"}`.

When a review card contains several faces from one photo, each additional face has a `samePhotoAs` field. It gives the first face's position on that card, starting at 1. Confirm a name for at most one face per photo.

#### POST /api/admin/people/decide
Request `{"view", "person", "offset", "revision", "action", "member"?, "faces": [<face ids as text>], "batch"?}`. `action` is `confirm`, `dismiss`, `later`, `reject`, `reopen`, `advance` or `undo`, as each view allows. At most 12 faces. `409` for a stale `revision`. Response: the new state.

A 409 response with `unavailableFace` identifies a selected face whose position or source could no longer be verified. The whole batch rolls back. The administrator can deselect it and submit again. For the same indexed face and photo, `later` and `dismiss` can set it aside without a position. Confirming or ruling out a name still requires a verified position. Other conflicts require reloading the review.

#### GET /api/admin/people/<face id>/crop
#### GET /api/admin/people/<face id>/picture
A JPEG: the face cut out (360 px), or the whole photo with the face marked (up to 1280 px). `404` when the face or its photo changed.

## Pages and files outside `/api/`

The service itself answers every other `GET` with `404 {"error": "Not found"}`. Pages and files come from the program or web server in front of it.

### Served by `local_album.py` and `home_album.py`

- Any `GET` path outside `/api/` is looked up in the album's `web` folder. An empty path is `index.html`. The path is percent-decoded and resolved. A path that leaves the folder, a directory or a missing file gets `404 {"error": "Not found"}`.
- A found file is sent with a content type from its name, `Cache-Control: no-store`, and the Host and Origin checks of "Rules for all routes".
- `HEAD` is served only on `/tv.html` (for the Samsung launcher probe; see below). All other non-`GET` static requests receive `501`.

What the site build puts in `web` (all are readable by anyone on the home network):

| Path | Content |
|---|---|
| `/index.html`, `/uk.html` | the album, English and Ukrainian |
| `/upload.html`, `/upload-uk.html` | the upload page |
| `/tv.html` | The TV view. The Samsung launcher checks this page with `HEAD` before opening it. The same home network, host and proxy checks apply as for `GET`. The response has no body, including on errors. |
| `/admin.html`, `/admin-uk.html` | the admin page (its data comes from the `/api/admin/` routes) |
| `/assets/...` | scripts and styles with hashed names, and the first archive's JSON files (`manifest.json` and one file per year) |
| `/media/...` | the photos of the first archive |
| `/upload-guide.txt`, `/https-guide.txt`, `/known-limits.txt` | guides |
| `/agent_upload.py` | the upload helper for a family member's assistant |
| `/world.json` | the map of countries the service names countries from |
| `/family-settings.json` | the family settings without homes: site texts, members, hosts |

### Never served by any route

- The database, the folders `uploads/raw`, `uploads/images` and `uploads/originals`, the `privacy` folder and the family's `family.json` with the homes. They are outside the `web` folder.
- Uploaded originals. Only a download for printing reads them.
- The home places. No route returns where home is. `GET /api/uploads/status` says only whether the trip rule is on.

On a lasting installation a web server in front of the service hands out the pages and passes `/api/` to the service on `127.0.0.1:8767`. Its configuration is not part of this repository.

## Code and tests

- Routes: `Handler` in `album/hosting/shared_edits.py` (`do_GET`, `do_POST`, `admin_request`, `upload_request`, `allowed`, `from_lan`). Static files: `local_handler` in `album/local_album.py`; address check: `home_handler` in `album/home_album.py`.
- Tests: `album/test_shared_edits.py` (events, health, certificate), `album/test_admin.py` and `album/test_admin_pages.py` (admin routes, downloads, favourites), `album/test_backup.py` (backup), `album/test_uploads.py` (`HTTPUploadTests`, `TripRuleHTTPTests`), `album/test_import.py` (`ImportHTTPTests`).
