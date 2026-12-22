---
title: TV page and Samsung launcher
summary: What the read-only TV page shows, how the remote works, what never appears there, and how the Samsung launcher connects a TV to the home album.
type: part
audience: [family, developer, agent]
sources: [album/dist/tv.html, album/dist/tv.js, album/dist/tv-video.js, album/dist/album-video.js, album/dist/on-this-day.js, album/dist/highlight-player.js, album/dist/highlight-film.js, album/dist/highlight-player.css, album/dist/tv.css, album/dist/theme-tv.css, album/tv_preview.py, tv/index.html, tv/launch.js, tv/launch.css, tv/config.xml, tv/README.md, scripts/stage-tv.py, scripts/test-tv-stage.py, scripts/test-tv-launch.cjs, scripts/check-tv-browser.py, album/test_tv.cjs, album/test_tv_video.cjs, album/test_theme_tokens.cjs, album/test_tv_themes.cjs, docs/TV-platforms.md, docs/TV-testing.md, docs/guides/build-a-tv-app.md]
verified: cff8d0b
---

# TV page and Samsung launcher

The TV page (`/tv.html` on the home album) is a read-only view made for a remote control: browse events by year, filter by trips and people, and play a slideshow. The Samsung launcher is a small app that checks the home server can be reached and then opens that page full screen. Everything on screen comes from the album service. The TV changes nothing.

## What it does

- Lists events as cards, newest first, for one year or for all years.
- Filters to trips only, and by people groups (Family, Relatives, Friends, Pets) as the album does: Friends start off, photos without people stay in, and Down on a group opens its people for the remote. A mode button switches between "By groups", "Only selected" and "Only together". The choice is saved on that TV and shared with the album page opened in a browser on the same TV.
- Plays a slideshow of an event and the events after it, with a title card at the start of each event.
- Plays the videos of an event with sound when the person presses OK (see "Videos").
- Offers "Surprise me", which picks an event and plays it.
- The last button in the filter row switches between English and Ukrainian on this TV. It remembers the choice locally. A link ending in `/tv.html?lang=uk` or `?lang=en` overrides that choice for this visit. With no preference the album source language is used.
- Reloads the album when the person presses "Refresh" or when the TV wakes, applying the family's chosen design template (`Light` calm light menus, `Dark` dark menus, or `Christmas` dark menus with gold accents, a fir branch and a still row of warm lights; slideshows always stay black with no decoration and zero running animations).
- On a Samsung TV with the app API, the page asks the TV to turn its screen saver off during an event slideshow or highlight. Leaving the player turns it back on. Repeating highlights also request a browser wake lock where available. Hardware power settings can still interrupt playback.

## What it does not do

- It has no sign-in, no editing, no favourites, no downloads and no search.
- It never shows a hidden photo, a photo deleted for good, or a removed event. See "What never appears".
- User-written event titles stay as entered. Automatically generated titles use the Ukrainian version when supplied.
- It does not show the other photos of a series (see below).
- It does not cache photos on the TV. Each view reads the home server.
- It does not work away from home. The launcher shows a message and offers a retry.
- Only the Samsung launcher is packaged here. For other TV brands, see [Bringing Our Days to another TV](../TV-platforms.md) and the step-by-step [building guide for other TV brands](../guides/build-a-tv-app.md).

## How it works

### Data

The page reads data and media from the album origin. JSON requests use `cache: 'no-store'`.

| Address | Used for |
|---|---|
| `/api/library` | The list of years with photo and event counts and the address of each year's data. Years with no photos are dropped. |
| `/api/library/trips` | Trips across all years with the same visibility rules as the year view, if the catalog supports it. |
| each year's address (`/api/library/year/YYYY` or `/api/library/year/unknown`) | The events of a year. Up to three years load at the same time. |
| `/api/album-edits` | The latest edits: titles, hidden photos, removed events. One snapshot is applied to every year. |
| `/api/settings` | The album name, family members and their library names, so a settings change shows after "Refresh". |
| `/api/on-this-day?date=YYYY-MM-DD` | Photos from this day in earlier years. The page asks again after midnight. |
| `/api/highlights` and `/api/highlights/<id>` | The approved list and the current family version of the chosen show. An open TV watches for changes and stops a show withdrawn by an administrator. |
| `/api/highlights/<id>/audio/<track>` | Music for that show. A player can request part of a track. |
| photo addresses in the data | Covers use the preview, then the thumbnail, then the full image; slides use the full image. |

The year data is cached in the page for 10 minutes and dropped on "Refresh", on waking, or after 10 minutes of use.

### What never appears

Three rules, applied in this order:

1. The service leaves hidden photos and photos deleted for good out of the year data.
2. The page applies the edits snapshot again: an event with `deleted` is skipped, and photos listed in `hiddenPhotos` are removed. A photo hidden after the page loaded disappears at the next refresh or wake.
3. The page filters by people first, then picks the photo that stands for each series (the shown photo), so a matching alternate can replace a cover that was hidden or shows someone else.

An event with no photo left is not listed. If an event's chosen cover is no longer visible, the first visible photo is the cover.

### Series on the TV

Photos behind a series' shown photo are not played. The slideshow shows one photo per series. If a people filter (or a shared edit before reload) takes away the shown photo and at least two others remain, the next photo in the series' existing order stands in so the series stays one slide. A series whose shown photo is hidden on the server is handled as described in [Hide, restore and delete](../flows/hide-restore-delete.md).

### Screens

The page has two screens. The browse screen has the filter row, the year row, an optional Highlights row and the event grid. The slideshow screen covers everything.

- Filter row: "↻ Refresh", "All events", "Trips", "Everyone", one button per non-empty people group, the mode button and the language button. Down on a group shows a row with its people; Up or Back returns to the groups, and Down goes on to the years.
- Year row: "★ Surprise me", "All years", then one button per year, with the unknown-year section (`unknown`, labelled from `site.oldPhotosTitle` or "Old photos") always last. Events with only a year show the year alone without a day, and events with no date omit the date from cards, captions and title cards.
- Highlights shows approved selections with visible photos. Each keeps its own people and dates when you change the event filters.
- The first card in that row is "On this day", or "Around this day" when only the three days before and after have photos. It names the years and follows the people filter. OK plays the photos of that day from every year, newest first, and returns to the card. Without highlights the row is called "Memories".
- A status line says what is shown, for example the period, the number of events and photos, and the people selected. An empty result says "No matching events. Try another year or choose Everyone."
- A hint bar shows the keys that work in the current zone.

### Highlights

Press Up from the top of the event grid to reach Highlights. Move left or right to choose a show. OK starts playback. The media Play key starts a repeating screensaver. During a show, OK pauses or continues, Left and Right change the photo, Up toggles repeat, Down restarts and Back returns to the row. The player requests a screen wake lock during repeat if the TV browser supports it. TV power settings can still interrupt the show.

### Remote keys

| Key | In the browse screen | In the slideshow |
|---|---|---|
| Left, Right | Move along the row or the grid. In the year row they also change the year, so the grid follows. | Previous or next photo. In a playing video, 10 seconds back or forward |
| Up | In the grid, up one row; from the first row to the year row. From the year row to the filter row. | Nothing |
| Down | In the grid, down one row (the last row's key goes to the last card). From the filter row to the year row; from the year row to the grid. | Nothing |
| OK (Enter, Space) | Filter row: apply the filter. Year row: open the grid, or on "★ Surprise me" start one; on a failed load, retry. Grid: play from that event. | Pause or continue. On the picture of a video, play it |
| Back | Grid to year row; filter row to year row; year row exits the app on a Samsung TV | Stop and return to the grid. In a video, return to its picture |
| Play/Pause key | Start a repeating show in Highlights | Same as OK |
| Rewind, Fast forward | Nothing | In a playing video, 10 seconds back or forward |

The Back key is recognised as the Samsung back key (`10009`), `XF86Back`, Escape, Backspace and key code `461`. The play/pause key is recognised as `10252`, `415`, `19` and `MediaPlayPause`, rewind as `412` and `MediaRewind`, fast forward as `417` and `MediaFastForward`; the page registers these media keys with the TV. Holding OK or Back in the slideshow counts as one press. A mouse or touch also works: clicking a filter, year or card does what OK does, and in the slideshow the left quarter of the screen goes back, the right quarter forward and the middle pauses.

### Filters

| Button | Effect |
|---|---|
| "All events" | Every event, including days at home. Brings back the year you had before "Trips". |
| "Trips" | Only events of kind trip, across all years. |
| "Everyone" | Clears the people filter. |
| A name | Adds or removes that person. Selecting several shows photos with at least one of them. |
| "Any selected" / "Only together" | Switches the mode. "Only together" needs the people in the photo to be exactly the selected people, with no other tagged family member. Choosing it before any name selects the whole family. |

The line with the counts names photos and videos ("2 events · 8 photos, 1 video"); a card shows one number for both. The filters apply to the cards, the counts, the covers, the slideshow and "Surprise me". Reloading the page forgets them. People come from the tags in the album; a photo or a video without tags shows only under "Everyone". When a filter takes the chosen cover away, a photo stands in for it, and a video only when no photo is left.

### Slideshow

- Each photo shows for 6 seconds. At the start of each event a title card (title, dates, place) shows for 3.5 seconds and the first photo waits 1.5 seconds longer.
- A caption shows the title, the date and "n / total". A progress bar runs under the photo. Paused shows "Paused · press OK to continue".
- Photos cross-fade. The next photo is loaded ahead. A photo that fails to load is skipped.
- After the last photo of the last listed event the slideshow stops and returns to the grid. It continues into the following events of the grid otherwise.
- "Surprise me": with no filter and a single year open, picks a year weighted by its number of events, then an event with at least five photos if there is one. With a filter, or with "All years" open, it picks from the events that are shown.

### Videos

A video lies among the photos of its event. In the slideshow it shows its picture for the same 6 seconds, with a play sign, its length and "OK to play".

- OK or Play starts it with sound. Nothing of the video is loaded before that, and there is never more than one player.
- OK pauses and continues. Left and Right move 10 seconds. Holding the key moves the time on the screen, and the video follows when the key rests. The time and the progress bar show for 3 seconds after a press, and all the time during a pause.
- Back returns to the picture, and so does the end of the video. The next photo then waits until the person presses Right. After that the slideshow goes on.
- When a video cannot play, or has not started after 30 seconds, "This video cannot be played right now." shows for 4 seconds and the next photo opens.
- Leaving a video in any way ends its transfer and removes the player. Going to another app on the TV does so too.
- In a highlight, videos play by themselves for up to 10 seconds, as in the [album](album-pages.md#highlights). A repeating show never stops at a video. When the TV wants a press before it plays sound, "Press OK for sound" shows and the show goes on.

### Wake and refresh

When the page becomes visible again (the TV wakes, or the person returns from another app), a slideshow stops and the album reloads. The chosen year and people stay selected when they still exist. A failed load shows "Could not load the album. Check the home server and press OK on the year to retry." or "Could not reach the album. Check that the home server is on, then press OK."

### The Samsung launcher

The launcher is a small web app packaged for Samsung TVs (`tv/`, widget version 1.0.3, Tizen 6.0 or newer, landscape). It holds no photos and no data.

1. On start it shows "Opening the album…".
2. It sends a `HEAD` request without cookies to the album's TV page. The response is opaque (it cannot be read across origins), so success only proves the server answered.
3. On an answer it replaces itself with the TV page. After that the TV page runs the remote keys.
4. After 8 seconds without an answer, or on an error, it shows "The album is not reachable" with "Press OK to retry or Back to exit." OK retries; Back exits. It never switches from HTTPS to HTTP.

The package is built for one album address. `scripts/stage-tv.py <origin>` writes a private staging folder (`build/samsung/stage-…`, mode 0700) with the address written into the widget (`access origin`, `allow-navigation`, the launcher's content-security policy and the page address). The address must be one of:

- `https://` with a full DNS name (at least two labels);
- `http://` with a private IPv4 address (10/8, 172.16/12, 192.168/16) or a two-label `.local` name;
- `https://` with a private IPv4 address.

Any other address is refused. `--unsigned` also writes an inspectable archive that cannot be installed. The staged folder must be signed with a Samsung certificate for the target TV. The commands for developer mode, signing, installing and running are in [tv/README.md](../../tv/README.md). Desktop checks are in [TV testing](../TV-testing.md).

The widget asks for two privileges: `internet` and `tv.inputdevice`. Background support is off.

## Its functions

| Function | Key or control | What it does |
|---|---|---|
| Choose a year | Left or Right on the year row | Loads that year |
| All years | "All years" | Loads every year |
| Surprise me | "★ Surprise me" | Plays a random event |
| Trips only | "Trips" | Keeps trips, across all years |
| All events | "All events" | Returns to everything and the previous year |
| Filter by person | A name | Adds or removes the person |
| Everyone | "Everyone" | Clears people |
| Match mode | "Any selected" or "Only together" | Switches the match rule |
| Refresh | "↻ Refresh" | Reloads years, edits and people |
| Play | OK on an event card | Starts the slideshow at that event |
| Pause or continue | OK or the play/pause key | Toggles |
| Step | Left or Right | Previous or next photo |
| Stop | Back | Returns to the grid |
| Exit | Back on the year row | Closes the app (Samsung TV) |
| Retry | OK on the launcher or the failed year | Tries again |

## How it connects to other parts

- It reads the [album service](album-service.md) through the public read routes (see the [HTTP API reference](../reference/http-api.md)). It uses the same year data and edits as the [album pages](album-pages.md), and the same `album-core.js` and `family-filter.js` code.
- Decisions on the [admin page](admin-page.md) reach the TV through the edits and the year data: hide, remove, restore and stack choices.
- `refresh_static_frontend.py` builds `tv.html`, `tv.js`, `tv-video.js` and `tv.css` into the site (see [Album pages](album-pages.md)).
- `album/tv_preview.py` serves `dist/` on a computer and passes family read requests to the album service. It supports Trips, Old photos and Highlights, including music. It also passes the videos of events, and approved MP4 downloads for the album pages. It never forwards administrator requests.
- [Watch and share](../flows/watch-and-share.md) follows a family through the TV.

## Limits

- Playing videos was tried only in Chrome on a computer, with the keys of a remote. No TV has played one yet.
- The page needs a TV browser with Chromium 80 or newer. A test keeps newer JavaScript out of its scripts.
- Tested on one Samsung TV running Tizen 10.0. The physical remote was checked on version 1.0.2. Other models, other brands and other remotes are untested.
- That TV rejected a home certificate authority and a `.local` name. A certificate from a public authority worked, and so did a plain HTTP address on the home network (which is unencrypted).
- A TV that cannot resolve or trust the album address cannot open it. The Mac's trust does not carry over.
- The launcher's reachability check cannot tell that the page loaded.
- "All years" loads every year for ordinary browsing. In Trips it uses the single `/api/library/trips` response if the catalog advertises it, with a separate cache entry. Earlier services still work through the year list.
- The remote moves browser focus to the highlighted control. Tab also works. The year row fades at edges with more years. Long selections show a count with full names available in the status description.
- Pausing finishes the current crossfade immediately. OK, Enter or Space resumes playback.
- The TV page supports English and Ukrainian. The Samsung launcher uses English.

## Where the code is

| Item | Path and names |
|---|---|
| Page | `album/dist/tv.html`, `album/dist/tv.css`, `album/dist/theme-tv.css`, `album/dist/tv.js` |
| Pure logic | `tv.js` exports `visibleEvents`, `moveInGrid`, `dateRange`, `keyName` (as `TvCore`) |
| Screens and keys | `tv.js`: `browseKey`, `playerKey`, `play`, `show`, `surprise`, `changeFilter`, `memoryCard`, `start`, `resume` |
| Videos | `album/dist/tv-video.js`: `open`, `key`, `close`; `tv.js`: `sign`, `playVideo`; the badge, the words and `release` from `album/dist/album-video.js` |
| Launcher | `tv/index.html`, `tv/launch.js`, `tv/launch.css`, `tv/config.xml` |
| Staging | `scripts/stage-tv.py`: `album_origin`, `stage`, `unsigned` |
| Desktop preview | `album/tv_preview.py` |

## Tests that cover it

- `album/test_tv.cjs`: removed events and hidden photos never shown, newest first, grid movement, date ranges, key mapping, trips and people filters, filter before stacking, untagged photos.
- `album/test_tv_video.cjs`: nothing of a video loads before OK, every way out ends the transfer, the keys, a video that cannot play, the slideshow waits afterwards, both languages.
- `album/test_theme_tokens.cjs`, `album/test_tv_themes.cjs`: every colour in `album/dist/tv.css` and `theme-tv.css` comes from named custom properties with at least 4.5:1 contrast for sofa readability, zero running animations, and an untouched dark slideshow player.
- `scripts/test-tv-stage.py`: the accepted and refused origins, the single origin in the package, only widget files.
- `scripts/test-tv-launch.cjs`: the launcher's navigation, retry, failure message and Back.
- `scripts/check-tv-browser.py`: a browser run of the launcher and the TV page against a fictional album (see [TV testing](../TV-testing.md)).
