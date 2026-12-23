---
title: Watch and share
summary: How a family member browses the album on a phone or computer, watches it on the TV, marks favourites, and downloads photos for printing, and what the downloaded files contain.
type: flow
audience: [family, developer, agent]
sources: [album/dist/app.js, album/dist/album-core.js, album/dist/tv.js, album/hosting/shared_edits.py, album/hosting/uploads.py, tv/launch.js, album/test_tv.cjs, album/test_admin.py, album/test_admin_pages.py]
verified: f4e97d8
---

# Watch and share

A family member opens the album address on a phone or computer, finds an event, looks at photos, marks favourites, and downloads photos to print. The same family watches on the TV with the remote. All of this works on the home network without signing in.

## Who and goal

- A family member who wants to look at photos, find one person or one trip, and show them to others.
- Someone who wants prints of a day, a trip or the favourites.

## Before you start

- The device is on the home network and can reach the album address. The album answers the home network only.
- The album already holds photos. An empty album says "The album is empty" and links to "Add photos".
- For the TV: the Samsung launcher is installed and the TV can reach the album address and trust its certificate ([TV page](../parts/tv.md)).
- For hearts and downloads: the album service is running. Without it the heart, the "Favourites" chip and the download buttons are hidden.

## Steps

### Browse on a phone or computer

1. **Person:** opens the album address. **System:** loads the list of years and opens the newest year. On a phone the filter panel starts closed.
2. **Person (optional):** selects a card under "On this day". **System:** opens that event from an earlier year at that day.
3. **Person:** picks a year with the year buttons, "Newer" or "Older", or the year list. **System:** loads that year's events and shows them by month. The month rail jumps to a month.
4. **Person:** narrows the view: "Trips" or "Moments", a place under "Where we have been", people under "Who is in the photo", or words in the search box. **System:** shows only matching photos and events, with counts. The address changes, so the view can be sent to someone as a link.
5. **Person:** presses an event card. **System:** opens the event window with the story, the photos by day, a map and facts.
6. **Person:** presses a photo. **System:** opens the viewer. The person moves with the arrows, a swipe or the buttons, and closes it with the cross or Esc. A tile with a play sign and a length is a video: it plays in the viewer after the person presses play.
7. **Person:** presses the number sign on a tile. **System:** opens the series window with every near-identical photo.
8. **Person (optional):** opens the "Places" tab. **System:** shows the map and the places; a pin opens its event.

### Watch on the TV

1. **Person:** opens the Our Days app on the TV. **System:** the launcher checks the album is reachable and opens the TV page. If not, it says "The album is not reachable"; OK retries.
2. **Person:** presses Up from the year row to the filter row, moves to a name with Left and Right, and presses OK. **System:** keeps only photos of that person. OK on more names adds them. "Only together" keeps photos with exactly those people.
3. **Person:** presses Down to the year row and chooses a year, "All years" or "★ Surprise me". "Trips" in the filter row shows trips across all years.
4. **Person:** presses Down to the grid, moves to an event and presses OK. **System:** plays the event and the events after it. OK pauses. Left and Right step. Back returns to the grid. On a video, OK plays it with sound and Back leaves it.
5. **Person:** presses "↻ Refresh" after photos were added or hidden. **System:** reloads the years, edits and people. The TV also refreshes when it wakes.

### Mark a favourite

1. **Person:** opens a photo in the viewer and presses the heart (or the key `F`). **System:** saves the heart on the home server for the whole family. Every device shows it within about 30 seconds, and the tile shows a small heart.
2. **Person:** presses the "Favourites" chip. **System:** shows only hearted photos; the year buttons count hearts only.
3. **Person:** presses the heart again to remove it. The heart belongs to the family, so anyone can remove it.

### Download for printing

1. **Person:** presses "Download photos" in an event window, or turns on "Favourites" and presses "Download these photos", or presses the download arrow in the viewer for one photo.
2. **System (event or favourites):** sends the list of photo ids. The service checks each photo is still shown, estimates the size, keeps the list for 10 minutes and answers with an address. The browser starts the download: a zip named after the event (or "Favourites 2026"), with one JPEG per photo, one photo per series, named by capture time. When the set also has videos, the page first says how large they are and asks whether to add them.
3. **System (one photo):** sends one JPEG directly.
4. **Person:** finds the file in the browser's downloads and prints it.

```mermaid
sequenceDiagram
  participant P as Person
  participant B as Browser
  participant S as Album service
  P->>B: Download photos
  B->>S: POST /api/download (photo ids, title)
  S->>S: keep shown photos, check size
  S-->>B: address valid 10 minutes
  B->>S: GET that address
  S-->>B: zip stream, descriptive data removed
  P->>B: opens the zip, prints
```

## What the downloaded files carry

- The file is the best copy the album holds: the original as uploaded when the album kept it, otherwise the largest album copy.
- A plain JPEG keeps its picture bytes exactly. The service removes every descriptive block: place (GPS), camera and lens, date inside the file, comments, thumbnails. It keeps only the header, the colour profile, an Adobe colour marker and a minimal block that says how to turn the picture.
- A file in another format (HEIC, PNG, WebP), a JPEG with a second picture or gain map, or a file the service cannot parse is redrawn upright as a JPEG at quality 95. Only the colour profile is kept.
- So no location, camera, owner or text metadata is inside a downloaded file.
- What remains visible: the file name is the capture date and time (`2024-06-01_10-00-00.jpg`), the zip entry times are the capture time, and the picture itself. A photo with no valid date is named `photo`.
- Limits: up to 2,000 photos and about 3 GiB of photos per download, estimated before. Videos do not count for the 3 GiB. An archive over 4 GB uses the ZIP64 form; a very old program may not open it.

## What can go wrong and what the person sees

| Situation | What the person sees |
|---|---|
| The album service is not reachable | "Album unavailable" or "Could not open this year. Check your home network connection." with "Try again". |
| The device is not on the home network | The album does not answer. |
| An old or stale download address | "This download is no longer available. Start it again" |
| Too many photos for one download | "Too many photos for one download". Pick a smaller set. |
| A photo was hidden after the list was made | It is left out of the archive. |
| No photo in the list is still shown | "Photo not found" |
| Someone else removed an event or photo | The page updates within about 30 seconds; a removed event disappears and its hearts are not listed. |
| The TV cannot load | "Could not reach the album. Check that the home server is on, then press OK." |
| Sharing | There is no share button. A person sends the page address (it carries the filters and the open event) to someone on the home network, or sends the downloaded files. |

## How to undo

- A favourite: press the heart again.
- A hidden photo or removed event: ask an administrator to return it ([Hide, restore and delete](hide-restore-delete.md)).
- A download: nothing is changed on the server, so there is nothing to undo.
- A title, place or description saved by mistake: edit it again. There is no history of earlier text.

## Code and routes involved

| Step | Route | Code |
|---|---|---|
| Year list and years | `GET /api/library`, `/api/library/year/YYYY` | `UploadStore.catalog`, `Admin.public_year` |
| Edits and flags | `GET /api/album-edits` | `Store.all` |
| Hearts | `GET`, `POST /api/favourites` | `Admin.favourites`, `favourite` |
| Prepare a download | `POST /api/download` | `Downloads.prepare` (`hosting/downloads.py`) |
| Fetch the zip | `GET /api/download/<token>` | `Downloads.files`, `zip_stream`, `print_copy` |
| One photo | `GET /api/download/photo/<id>` | `Downloads.photo`, `print_copy` |
| Play a video on the TV | `GET /api/upload-media/<id>/play` | `Videos.play`; `album/dist/tv-video.js` |
| TV data | `/api/library`, year addresses, `/api/album-edits`, `/api/settings` | `album/dist/tv.js` |
| Play a video | `GET /api/upload-media/<id>/play` | `Videos.play`; `album/dist/album-video.js` |
| Page logic | n/a | `album/dist/album-download.js`: `start`; `album/dist/app.js`: `toggleFavourite`, `loadFavourites`; `album/dist/tv.js`: `play`, `changeFilter` |

See [Album pages](../parts/album-pages.md), [TV page](../parts/tv.md) and the [HTTP API reference](../reference/http-api.md).
