---
title: Album pages
summary: What the family sees and can do on the album website (timeline, filters, places, event window, viewer, favourites, downloads, series, languages) and how those pages are built and translated.
type: part
audience: [family, developer, agent]
sources: [album/dist/index.html, album/dist/style.css, album/dist/app.js, album/dist/on-this-day.js, album/dist/album-video.js, album/dist/album-download.js, album/hosting/on_this_day.py, album/hosting/favourites.py, album/hosting/downloads.py, album/dist/highlight-player.js, album/dist/highlight-film.js, album/dist/highlight-player.css, album/dist/album-core.js, album/dist/family-filter.js, album/dist/locale.js, album/dist/site-settings.js, album/dist/seasonal.css, album/dist/theme-dark.css, album/dist/theme-christmas.css, album/build_locales.py, album/refresh_static_frontend.py, album/locales/README.md, album/hosting/shared_edits.py, album/hosting/uploads.py, album/test_album_core.js, album/test_family_filter.cjs, album/test_locales.cjs, album/test_album_video.cjs, album/test_album_download.cjs, album/test_downloads.py, album/test_theme_tokens.cjs, album/test_dark_theme.cjs, album/test_christmas_theme.cjs]
verified: 6aa58bb
---

# Album pages

The album pages are the website the family opens on a phone or a computer: `/` in English and `/uk.html` in Ukrainian. They show events by year, filter them by people, place and kind, and open an event with its photos, map and notes. Anyone who can reach the album can also edit an event's text, hide photos, mark favourites and download photos for printing. Nobody has to sign in for this.

## What it does

- Shows the album as a timeline of events, one year at a time, with month links.
- Shows what happened on this day in earlier years, above everything else.
- Filters by kind (trips or everyday moments), by country or place, by family members, by favourites, and by a search text.
- Shows a world map of places and a small map inside each event.
- Opens an event in a window with its story, photos by day, route and facts.
- Opens a photo full size in a viewer with next and previous, and plays videos there.
- Groups near-identical photos behind one shown photo (a series) and opens the whole series on request.
- Lets anyone edit an event's title, place and description, hide photos and remove an event (see "Editing an event without signing in").
- Keeps one shared list of favourite photos for the whole family.
- Prepares photos as a zip archive or a single file for printing.
- Shows the album's own name, caption and chosen design template (Light, Dark, or Christmas — with warm lights under the top bar, fir branch, gold accents, and slow header snowflakes that pause in background tabs and stop under reduced motion; printing always uses Light), in English or Ukrainian.

## What it does not do

- It has no slideshow. The TV page has one ([TV page](tv.md)).
- It has no sign-in. Everything that needs a password lives on the [admin page](admin-page.md).
- It cannot return a hidden photo, restore a removed event, choose an event cover or delete anything for good. The service refuses these from the album pages.
- It does not search across years. Search, the kind chips and the people filter apply to the year that is open. Only the counts on the year buttons and in the place list cover all years.
- It never shows a hidden photo, a photo deleted for good or a removed event. The service leaves them out of the year data it sends.
- It does not add photos. The "Add photos" link goes to the upload page (`/upload.html`).
- It does not zoom into a photo, and the viewer has no automatic advance.

## How it works

The page is plain HTML and JavaScript with no framework. It loads in this order:

1. `/api/settings.js` sets `window.AlbumSettings` (album name, caption, `oldPhotosTitle`, languages, `design` and `festive` flag, family members). `site-settings.js` writes the name, caption, icon letter, page title and design template into the page.
2. `family-filter.js` knows the family members and the library names (aliases) that map to each member. It uses the live members from `AlbumSettings` when they exist and the members written at build time otherwise.
3. `album-core.js` holds the pure rules: the place of a photo, the address query string, year counts, card titles, stacks and the crop position. It has no page code, so the tests run it in Node.
4. `locale.js` and `locale-data.js` translate for the Ukrainian page.
5. `app.js` fetches `/api/library` (the list of years with counts), then fetches one year at a time from the year address that list gives (`/api/library/year/YYYY`). Years already opened are kept in memory.

After the first load the page asks the service again for `/api/album-edits` and `/api/favourites` when the window gets focus and every 30 seconds while it is visible. An edit made on another device appears without reloading. The page does not redraw while the edit window is open.

The address always carries the state, so a link can be shared: `year`, `people` (member ids, left out when everyone is selected), `match=all`, `place`, `q` (search text), `kind` (`trip` or `day`), `view=places`, `fav=1`, and `#event=<event id>` for an open event. An unknown year falls back to the newest one. An old event id is redirected through `eventRedirects` from the library answer.

Photos load only when they come near the screen. Each image picks a thumbnail, preview or full size by the width of its box. Covers and tiles are cropped to fit; the crop keeps the middle of the faces in view when the service knows it (`focus`) and leans to the upper part of a portrait photo when it does not.

### On this day

Above Highlights, a row of cards shows events with photos from the same day in earlier years, newest first. When the day has none, the row looks three days before and after and is called "Around this day". When there is still nothing, there is no row.

- A card follows the people filter, but not the year, the place or the search. It shows a photo of that day, not the cover of the whole trip.
- Selecting a card clears the place, the search and the kind, opens the event in its own year and scrolls to that day.
- The page asks again when it gets the focus and after midnight. The server leaves out hidden photos each time.
- Photos with only a year, or with no date, have no day to remember.

### Highlights

An approved show with visible photos appears in **Highlights** above the years. Scroll the row for more shows. These saved selections stay independent of the current timeline filters. Select **Watch** to open the latest approved version and start its music. Use the progress bar, pause, previous, next, restart or mute. Close returns to the album. An available video has a download link.

A show can hold videos. Each plays for at most 10 seconds: a longer one starts after its first second, a shorter one plays whole. With music in the show it is silent. Without music it plays its own sound, and when the browser first wants a press, it goes on in silence and the player offers **Sound on**. The show never waits for a video: its picture shows until the video runs, and stays when it cannot play. A paused show loads no video, and there is never more than one player (`dist/highlight-film.js`).

Only the family endpoints are used here. If the server has no highlights, the timeline still works. Changes in the editor appear after approval. An open album watches for publication changes. Hiding a highlight removes it from the list and stops it if it is playing. The album cannot recall a copy someone already downloaded.

### Timeline, years and months

- The top band shows the open year, "Newer" and "Older" buttons, a year list, and the numbers of events and photos that match the filters.
- The album shows a shortcut to photos with no known year (`year=unknown`) after the earliest year in the year strip and selector. The newest year still opens by default. The older and newer controls keep their chronological order. Its label comes from `site.oldPhotosTitle` in settings and defaults to "Old photos" in English and "Старі фото" in Ukrainian.
- Photos with only a year (`datePrecision: 'year'`) stand in that year without a day or month and are never displayed as 1 January.
- The year buttons show how many photos match the current people, place and favourites filters in each year, so the family can see where a person appears.
- The month rail jumps to the month headings of the open year.
- Each event is a card with its cover, the number of its photos and videos, date range, a tag ("Trip" or "Everyday moment") and place. The first card of the first month, and a month with one event, is drawn larger.
- On a narrow screen the filter panel starts closed.
- An empty album shows "The album is empty" with a link to the upload page.

### Filters and search

| Filter | What it does |
|---|---|
| Kind chips: "All moments", "Trips", "Moments" | Shows all events, trips only, or everyday moments only. |
| "Favourites" chip | Shows only photos with a heart, including when combined with Trips or Moments. Choose All moments to clear both filters. Appears only when the service answers `/api/favourites`. |
| Search box ("Find a place or a memory") | Matches, ignoring case, the event title, place, description, and each photo's place, country, people names and selection names. Applies 180 ms after typing stops. |
| "Where we have been" list | Filters by country or place name. The list covers every year and shows photo counts. "All places" clears it. |
| "Who is in the photo" groups and members | People are grouped into Family, Relatives, Friends and Pets (derived from `group`, or from `kind` when `group` is absent). Relatives and friends whose "Show in the album and on TV" is off are not listed here or on the TV. By default Friends are off and everyone else is on; untagged photos stay visible, and a photo with both a friend and a family member stays visible. Exclusions are stored in the browser so newly added members appear automatically without resetting the filter. Clicking a group toggles that group; expanding it selects individuals. "Select everyone" selects all. |
| "By groups" / "Only selected" / "All together" | By groups: a photo is hidden only when everyone tagged on it is switched off; untagged photos stay. Only selected: at least one selected person is in it; other people may be present. All together: all selected people are in it, with no other tagged family member. Based on the tags from the photo library. |

With nobody selected nothing matches, and the page says "Select the people you want to see in the photo." The filter summary line shows the active choices. "Reset filters" clears everything, including the kind and the search.

Filtering works per photo. An event shows only the photos that match, and an event with no matching photo disappears. The cover is the chosen cover if it matches, otherwise the first matching photo. A video is found by the people in it in the same way, but it is the cover only when no photo matches. When someone publishes photos on `/upload.html` that would be hidden by the browser's current group filter (for example a photo of Friends only or an unnamed pet when Pets are off), the publish summary offers a "Show added photos" link that opens the album with those people or groups included.

### Places view

The "Places" tab shows a map, a list of places with photo and event counts, and a list of events. Labels leave room for nearby pins. Unnamed places remain in the list without a label over the map. The map is drawn from `/world.json` (Natural Earth country outlines) with no outside map service. Pins come from photo GPS coordinates, merged when within about 0.1 degree. "+" and "−" zoom. A pin opens its event. A place button applies the place filter and returns to the matching events.

### Event window

An event opens in a dialog with a hero image, the title, date range and place. It holds:

- "The story": the description, or "These photos captured the moment." with an "Add a memory" button.
- The photos grouped by day. Each tile opens the viewer. A tile that stands for a series carries a sign with the number of photos.
- "Our places": a map of the event's photos that have GPS, the route if the event has one, the number of photos and days, and a note when places were inferred or unknown.
- A note "Showing N of M event photos matching the current filters" when filters hide some photos.
- Buttons: "Close event", "Review similar photos" (a link to the admin page for this event; it asks for a sign-in there), "Download", "Edit".

### Viewer

The viewer shows the preview first and swaps in the full-size image when it has loaded, and loads the next photo ahead. During a temporary service outage, it keeps the preview and retries the current full-size photo for a limited time. Closing the viewer or changing photos stops retries. Next and previous wrap around. The keyboard arrows and a swipe on a touch screen move. The key `F` toggles the heart. The caption shows position, date and year. A download button and a heart button are in the corner when the service offers them.

Photos tucked behind a series' shown photo are skipped when moving through an event. They appear when the series window is opened on purpose.

### Videos

A video lies among the photos of its event. Its tile, and its card in "On this day", carry a sign with the length. A screen reader hears "Open video, 1 minute 5 seconds".

- The viewer plays the copy for watching, with the browser's own controls and with sound. It never starts by itself, and nothing of the copy is loaded before somebody presses play.
- Going to another photo, closing the viewer and Back stop the video and its transfer.
- The arrow keys move through the event until the player has the focus. Then they belong to the player. A swipe moves on too, except over the lower part of the player, where its time slider is, and in full screen.
- When a video cannot play, its picture stays with the sentence "This video cannot be played right now." The next photo opens as usual.
- The position, the date and the heart work as for a photo. The download button saves the copy for watching, named by the time of the video.
- Counts name both: "8 photos, 1 video", or "2 videos" for an event with only videos. Without a video the words stay "8 photos". `AlbumCore.itemWords` makes them for this page and the TV. The "Where we have been" list shows one number for both.

### Series (expandable stacks)

A series is a group of near-identical photos. The album shows one of them and keeps the others behind it. Nothing is hidden. The shown photo carries a badge with the number of photos in the series. The badge opens "Similar photos · N photos": every photo of the series, with the shown one labelled "Shown in the album". The viewer opened inside this window walks that series only. For a series of two the badge reads "Show both photos"; for more it reads "Show all N similar photos". Two likely copies of one video make a series too: then the words say "videos", and each picture carries the length. A link "Choose the photo to show" goes to the admin page.

A series is drawn as one tile whenever at least two of its photos are visible. If filters remove the shown photo and at least two others remain, the next remaining photo in the series' existing order stands in as the shown photo while the saved series stays unchanged; when the shown photo returns, it is shown again. If only one photo remains visible, it stands alone without a badge. (Hiding the shown photo on the server is described in [Hide, restore and delete](../flows/hide-restore-delete.md).) A photo can belong to one series only.

Series are made by the service, from imports and from the admin page. See [Series](../flows/series.md) for the review itself.

### Editing an event (administrators only)

Visitors only look: the page asks `GET /api/admin/session` and shows "Edit", "Add a memory" and the remove controls only to an administrator signed in on the admin page. "Edit" opens "Our memory" and saves to `POST /api/admin/events/<id>`.

**Merge with another event.** Below the photos, the editor lists the events closest in date. "Merge" joins that event into this one after a confirmation; the page then opens the merged event. Its editor offers "Separate the merged events again" until the merged event is changed.

**Photo shoot.** The box "This is a photo shoot" keeps the event separate: imports, home weeks and released photos of the same day do not join it, and it carries the tag "Photo shoot". Clearing the box makes it an ordinary event again. While the box is on, "Move out of this event" puts chosen uploaded photos back into their ordinary day or week (`POST /api/admin/events/<id>/move-out`). At least one photo must stay, and photos of the first archive cannot be moved.

**Place by name.** Typing in "Place" lists matching cities, regions and islands from the place list that ships with the album (`GET /api/admin/places`). Picking one writes its name and keeps its point (`placeAt`): photos of the event without a location are then shown there and counted in its country. Typing the place by hand instead, or emptying it, takes the point away again.

| The administrator can here | Only on the admin page |
|---|---|
| Change the event title (1 to 160 characters, not empty), place (up to 160, or picked by name) and description (up to 20,000). | Return a hidden photo to the album. Photos hidden earlier show "Hidden · only an administrator can restore it". |
| Remove a photo from the album ("Remove from album"). Undo is possible only before saving, with "Restore photo". | Restore a removed event. The button is "Cancel event removal" only before saving. |
| Remove the entire event ("Remove entire event"). Photos and notes are kept. | Choose the event cover. The service rejects a `cover` field. |
| | Delete a photo for good or change which photo a series shows. |

Rules that apply:

- A saved title becomes the family's own wording. It is shown exactly as typed on both language pages and is never replaced by an automatic title again.
- Saving sends the event's version number (`revision`). If someone else saved first the service answers with a conflict and the page says "Someone else changed this event. Copy your text, close the editor and open it again."
- Edits are not signed and are not written to the admin Activity log. They carry no name.
- Anyone who can reach the album service can do this. Keeping the service on the home network is what limits it.

### Favourites

A heart on a photo belongs to the whole family, not to a person. It is stored on the home server and shows on every device. The heart is in the viewer. A marked photo shows a small heart on its tile. The "Favourites" chip filters to marked photos, and the year buttons then count only hearts. While the chip is on, the timeline offers "Download favourites". A heart on a photo that is later hidden, or whose event is removed, is kept but not listed; it returns when the photo does. A heart on a photo deleted for good is erased with it. Favourites do not affect the TV page. The admin cover suggestions use hearts as one signal.

### Choosing and downloading photos for print

| Where | What the person gets |
|---|---|
| "Download" in an event window | One zip archive with the photos the event shows now: the current filters applied, one photo per series. |
| "Download favourites" with the Favourites chip on | One zip archive of the hearted photos of the open year, one per series. |
| The download button in the viewer | One JPEG of that photo. For a video, its copy for watching (MP4). |

When the set also has videos, the page says how many and how large they are, and asks: "Photos only", "Photos and videos" or "Cancel". A set with only videos offers "Download videos". The archive gets the copies for watching.

How it works: the page sends the list of photo ids to `/api/download`. The service keeps the list for 10 minutes and answers with a one-time address. The browser fetches it as a stream. Up to 2,000 photos and videos go into one archive. The photos may have an estimated 3 GiB; other formats than JPEG count three times their size in the estimate. Videos do not count for this limit. An archive over 4 GB uses the ZIP64 form, which current systems open. A photo or video hidden after the list was made is left out.

What a download carries:

- The best file available: the original as it was uploaded when the album kept it, otherwise the album's largest copy.
- A plain JPEG keeps its picture bytes unchanged. The service removes every descriptive block (place, camera, date, comments, embedded previews). It keeps only what is needed to draw the picture: the JFIF header, the colour profile, the Adobe colour marker, and a minimal block that says how to turn the picture.
- Any other file (HEIC, PNG, WebP, a JPEG with a second picture or a gain map, a file the service cannot parse) is redrawn upright as a JPEG at quality 95, with the colour profile and no other metadata.
- No location, camera or text metadata is inside a downloaded file.
- The file name is the capture time, for example `2024-06-01_10-00-00.jpg` (the date only when no time is known, `photo` when no valid date); a video ends in `.mp4`. A repeated name gets `_2`, `_3`. The time stamps inside the zip are the capture time as well. The capture time is therefore visible in the name.
- The archive is named after the event title (letters, digits and a few signs, up to 80 characters), or "photos".
- Hidden photos, photos in removed events and photos deleted for good cannot be downloaded.

### Languages and decoration

English is the base language. Ukrainian pages are generated from the English ones.

- The language picker switches the album, admin or upload page between its English and Ukrainian addresses. It keeps the query and hash. Bookmarks always open in the language of their address, even on a browser that remembers an older preference.
- Fixed interface text is translated when the page is built (see below).
- Text stored in the album (titles, places, descriptions) is stored in English. The Ukrainian page translates it when it displays it, using the word list `locales/album.tsv` (and a family's own `config/album.tsv`): a text known as a whole is replaced as a whole, otherwise listed words are replaced as whole words, and a month after a day number takes its "3 квітня" form. An unknown word stays in English.
- An event title the family typed is shown literally. An automatic title carries a ready Ukrainian wording (`titleUk`).
- Service messages (errors) are looked up in `locales/messages.tsv`. Counts use the plural rules of the language. Dates use the page language.
- Family member names come from the album settings (an English and a Ukrainian name for each person).
- Every colour in `album/dist/style.css` is defined once as a named CSS custom property in `:root` so design templates can swap the palette without changing layout rules.
- The album design (`site.design`: `light`, `dark` or `christmas`, chosen in Album settings) applies to the album, upload, admin and TV pages for the whole family. `site-settings.js` runs in `<head>` to set `data-design` before first paint (avoiding a flash of another template), falls back to `site.festive` when `design` is absent, coerces unknown names to `light`, and keeps `data-festive` in sync for rollback. Printing always uses Light.
- The album's name, caption and icon letter are set on the admin page and applied to every page at load.

### How the pages are built and translated

| Step | What happens | Where |
|---|---|---|
| Sources | The English `index.html`, `app.js`, `upload.html`, `upload.js`, `admin.html`, `admin.js`, `admin-setup.js`, `admin-welcome.js`, `admin-videos.js` are written by hand. | `album/dist/` |
| Translate | `python3 build_locales.py` writes `uk.html`, `app.uk.js`, `upload-uk.html`, `upload.uk.js`, `admin-uk.html`, `admin.uk.js` and `locale-data.js`. It replaces English text only where people read it (between tags, in `aria-label`, `placeholder`, `title`, `alt`, and inside strings in scripts) with the Ukrainian pair from `uk.tsv` (album and upload pages) or `uk-admin.tsv` (admin). It stops on a repeated line and reports pairs no page uses. | `album/build_locales.py`, `album/locales/` |
| Family names | The same command writes the family members from `config/family.json` into `family-filter.js` and `locale.js`. The committed copies carry the example family. | `build_locales.py` |
| Build the site | `frontend()` copies each script, style sheet and data file into `assets/` under a name made from its content hash, so a browser never shows an old copy. It writes `family-settings.json` for the service, marks `index.html` and `uk.html` with `data-read-only="true"` and the library address, writes the album name, caption and icon into `data-site` marks, and sets the festive flag. It also writes the admin pages, `tv.html`, the upload guide, `world.json`, `known-limits.txt`, `https-guide.txt` and the upload helper with the family's server address. Old hashed files are deleted. | `album/refresh_static_frontend.py` |
| Run | The service reads `family-settings.json` and answers `/api/settings.js`. Name, caption, festive flag and members edited on the admin page replace the built values at load time without a rebuild. | `album/hosting/shared_edits.py` |

The page source still contains an older code path for a page without the `data-read-only` mark (it loads `/api/album` and offers "Set as cover" and "Remove from event" on tiles). The service has no `/api/album` route, and every built page carries the mark, so that path is not reached.

For the translation rules and the other word lists, see [album/locales/README.md](../../album/locales/README.md).

## Its functions

| Function | Where the person finds it | What it changes |
|---|---|---|
| Browse a year | Year list, "Newer", "Older", year select | Nothing |
| Jump to a month | Month rail | Nothing |
| Filter by kind | "All moments", "Trips", "Moments" | Nothing |
| Search | "Find a place or a memory" | Nothing |
| Filter by place | "Where we have been" | Nothing |
| Filter by people | "Who is in the photo", "Select everyone", match mode | Nothing |
| Filter by favourites | "Favourites" chip | Nothing |
| Reset filters | "Reset filters", or the brand link | Nothing |
| Places map and list | "Places" tab | Nothing |
| Open an event | An event card, a map pin, a place-list row, or a link ending `#event=` | Nothing |
| Read the story | Event window | Nothing |
| Event map and route | Event window, "Our places" | Nothing |
| Open the viewer | A photo tile | Nothing |
| Next and previous | Buttons, arrow keys, swipe | Nothing |
| Open a series | The sign with a number on a tile | Nothing |
| Review similar photos | "Review similar photos", "Choose the photo to show" | Opens the admin page (sign-in needed) |
| Mark a favourite | Heart in the viewer, key `F` | The family's shared favourites |
| Download an event or favourites | "Download", "Download favourites" | Nothing stored; a 10-minute download address |
| Download one photo | Download button in the viewer | Nothing |
| Edit title, place, description | "Edit", "Add a memory" | The event's saved edits |
| Remove a photo from the album | "Edit", "Remove from album" | Hides the photo on every device |
| Remove an entire event | "Edit", "Remove entire event" | Hides the event on every device |
| Switch language | Language picker | Language in the page address |
| Add photos | "Add photos" link | Opens the upload page |
| Go to the admin page | "Just for us" link | Opens the admin page. A signed-in browser also sees the number of waiting items on the link. |

## How it connects to other parts

- The [album service](album-service.md) answers every address the page uses: `/api/library`, `/api/library/year/YYYY`, `/api/settings.js`, `/api/album-edits`, `/api/admin/events/<id>` (POST, administrator), `/api/favourites`, `/api/download`, `/api/download/<token>`, `/api/download/photo/<id>`, `/api/upload-media/...` and `/api/admin/session`. See the [HTTP API reference](../reference/http-api.md).
- The [admin page](admin-page.md) restores what people hide here and holds the controls this page does not have.
- The [TV page](tv.md) reads the same year data and edits, so a hidden photo or removed event disappears there too.
- Imports and the upload page put photos into the events this page shows. See [Import](../flows/import.md) and [Series](../flows/series.md).
- The flow [Watch and share](../flows/watch-and-share.md) follows a family member through these pages.

## Limits

- One year is loaded at a time. Searching "all years" is not possible.
- Hearts and downloads need the service; without it the heart, the "Favourites" chip and the download buttons stay hidden.
- The edit window asks to be saved as a whole. Two people editing the same event at once get a conflict message and must copy their text.
- A photo can be hidden by anyone but returned only by an administrator.
- The map shows photos with GPS coordinates only, on country outlines, and has no street detail.
- Ukrainian display of stored text depends on the word lists. Place names not in the lists stay in English.
- The page uses `dialog`, `IntersectionObserver` and look-behind regular expressions, so it needs a browser that supports them.

## Where the code is

| Item | Path and names |
|---|---|
| Page structure | `album/dist/index.html`, `album/dist/uk.html` (generated) |
| Page logic | `album/dist/app.js`: `render`, `renderEvent`, `openStack`, `openLight`, `updateEvent`, `loadFavourites`, `toggleFavourite`, `paintMap` |
| Videos | `album/dist/album-video.js`: `badge`, `label`, `show`, `stop`, `owns`, `save` |
| Downloads | `album/dist/album-download.js`: `start`, `choose`; `album/hosting/downloads.py`: `Downloads.prepare`, `files`, `photo`, `zip_stream` |
| On this day | `album/dist/on-this-day.js`: `cards`, `ago`, `render`; `album/hosting/on_this_day.py`: `find`, `answer`, `reply` |
| Pure rules | `album/dist/album-core.js`: `visible`, `urlState`, `searchState`, `countYear`, `itemWords`, `yearCounts`, `yearWords`, `cardTitle`, `stackTiles`, `tucked`, `cropPosition` |
| People filter | `album/dist/family-filter.js`: `create`, `matches`, `fromSettings` |
| Language | `album/dist/locale.js`, `album/dist/locale-data.js` (generated), `album/locales/*.tsv` |
| Name and design templates | `album/dist/site-settings.js`, `album/dist/seasonal.css`, `album/dist/theme-dark.css`, `album/dist/theme-christmas.css` |
| Build | `album/build_locales.py`: `build`, `family`, `translate`; `album/refresh_static_frontend.py`: `frontend`, `site_texts`, `hashed_copy` |
| Edit rules | `album/hosting/store.py`: `Store.save`; `album/hosting/edit_rules.py`: `public_edit`; `album/hosting/shared_edits.py`: `Admin.public_year`, `print_copy` |
| Hearts | `album/hosting/favourites.py`: `Favourites`, as `Admin.favourites` |

## Tests that cover it

- `album/test_album_core.js`: address round trip, year counts, card titles, place fallback, stacks, crop position.
- `album/test_album_video.cjs`: a video waits for the person, leaving it ends its transfer, a video that cannot play, the keys and swipes of the player, the saved file, both languages.
- `album/test_album_download.cjs`, `album/test_downloads.py`: the question about videos, an archive with videos, files that go through memory in pieces, the large form of a zip, and what was hidden since.
- `album/test_on_this_day.py`, `album/test_on_this_day.cjs`: the right days around New Year and 29 February, only visible photos, a hidden photo disappears at once, the words in both languages.
- `album/test_family_filter.cjs`: any and all-together matching, aliases, hidden photos and removed events.
- `album/test_locales.cjs`: Ukrainian plurals, language switch, stored text translation, service messages, generated pages are current.
- `album/test_theme_tokens.cjs`, `album/test_dark_theme.cjs`, `album/test_christmas_theme.cjs`: no hardcoded colours outside `:root`, every colour variable defined, Dark overrides every admin token without tinting photos, Christmas stays print-safe and pauses when hidden, and text/background pairs meet 4.5:1 WCAG AA contrast.
- `album/test_shared_edits.py`, `album/test_admin.py`, and `album/test_admin_pages.py`: edit rules, conflicts, favourites, downloads and what public edits may not do.
- `album/test_local_album.py`: the pages are served by the real service with a made-up family.
