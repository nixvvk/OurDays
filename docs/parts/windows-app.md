---
title: Windows import app
summary: What the Windows app "Our Days" reads from a Google Takeout export or a photo folder, what it sends to the album, what it keeps on the PC, and how selection, pause and resume work.
type: part
audience: [family, developer, agent]
sources: [windows/README.md, windows/Directory.Build.props, windows/Desktop/MainWindow.xaml, windows/Desktop/MainWindow.xaml.cs, windows/Desktop/Review.cs, windows/Desktop/Rules.cs, windows/Desktop/Videos.cs, windows/Desktop/VideoAppList.cs, windows/Desktop/ConnectCode.cs, windows/Import/VideoApps.cs, windows/Desktop/Strings.cs, windows/Desktop/UiSelfCheck.cs, windows/Desktop/App.xaml, windows/Desktop/App.xaml.cs, windows/Desktop/Desktop.csproj, windows/Import/AlbumClient.cs, windows/Import/ConnectCode.cs, windows/Import/AlbumKeys.cs, windows/Import/ConnectedAlbum.cs, windows/Import/LibraryDays.cs, windows/Import/ExifDate.cs, windows/Import/Library.cs, windows/Import/Selection.cs, windows/Import/StateStore.cs, windows/Import/Takeout.cs, windows/Import/ZipArchivePool.cs, windows/Import/Movie.cs, windows/Import/VideoChoice.cs, windows/Import/VideoImport.cs, windows/Import/OtherVideos.cs, windows/Import/VideoState.cs, windows/Checks/Program.cs, windows/Checks/VideoChecks.cs, windows/Checks/VideoChoiceChecks.cs, windows/Checks/VideoServiceCheck.cs, windows/Checks/DesktopUiCheck.cs, windows/check_service.py, windows/check_ui.py, windows/store_pictures.py, album/IMPORT.md]
verified: bdb664e
---

# Windows import app

The Windows app is a window with five steps. It scans a folder on the PC — either multi-part `takeout-*.zip` Google Photos archives read directly without unpacking, an extracted Google Photos Takeout export, or an ordinary photo folder — lets a person choose which photos to share and who is in them, and sends the original files to the family album. It speaks import contract 2 (see [album/IMPORT.md](../../album/IMPORT.md)). It is a Windows x64 preview built with WPF and .NET 10 and has no third-party packages.

## What it does

- Shows the whole import with invented photos ("Try the demo"), for a family that has no album yet. See [The demo](#the-demo).
- If the connected album lacks support for scans or photos without names, the People page explains which option needs an album update.
- Scans a local folder and its subfolders for photos, or reads multi-part `takeout-*.zip` archives directly without unpacking them to disk. For a Takeout export it pairs each photo with its JSON sidecar across all archive parts and honours `trashed` (skipped), `archived` (**skipped by default** via `Selection.IncludeArchived = false`; turn on **Include archived Google Photos** to include them), and `favorited` (kept as ordinary photos; album favourites stay separate).
- Shows counts and local previews. "Copy counts only" puts totals on the clipboard. A person can stop here without any album.
- Connects to the album, reads its name, members (including an empty member list on a fresh album) and limits, and over HTTPS (`createMembers: true`) lets an administrator add new family members or pets directly inside the app.
- For Takeout: maps Google people labels to album members, marks a label "Keep out", or (when the album advertises `unlabelledImport: true`) optionally includes photos without names for private face recognition and review on the server.
- For both sources: lets a person check photos on a page and tag them with members — or send checked photos without names on `unlabelledImport` albums — one page at a time.
- Handles Takeout capture times: a time zone for the whole import and exceptions for single photos.
- Over HTTPS (`update: 1`, `exact`), offers administrator-approved **Check for changes** by SHA-256 checksum to link already-imported photos and add missing names without re-uploading image bytes.
- Sends the selected originals to the album in batches (using the asynchronous background import queue `POST /api/import/batches/<batch>/queue` and five-stage `processingProgress` tracking when advertised, or synchronous `/finish` on older servers), saves choices and unfinished batches per album in `%LOCALAPPDATA%\OurDays`, and can stop, close and resume across restarts.

## What it does not do

- It does not detect faces locally and does not sign in to Google. For Takeout it uses only the labels that Google wrote into the sidecar files; for photos without labels (or ordinary folders), photos are either tagged by hand or sent explicitly without names (`recognize: true` when `unlabelledImport` is advertised) for private identification on the server.
- It does not read photos from Apple Photos, a network drive or a cloud-synced folder. Choosing a network path fails with "Choose a local folder on this PC."
- It never sends links, hidden files, system files, offline cloud placeholders, dot-files or files with names that look like screenshots.
- It cannot send a pet-only photo without a named pet member. A pet appears only if the person tags it as a named album member (`kind: "pet"`). The app always sends `pet: false`.
- It does not screen documents or private content locally. The album checks files after it receives them. The app says "Check the pictures yourself for private content."
- Ordinary sending skips photos that are already in the album without changing them; adding missing names or source links to already-imported photos uses the separate HTTPS administrator-approved **Check for changes** comparison (`CompareExactBySha`). See [Import again](../flows/import-again.md).

## Comparison with the Mac app

Every function of the [Mac app](mac-app.md) and where the Windows app stands:

| Mac app function | Windows status | Reason / plan |
| --- | --- | --- |
| Read Apple Photos People index & PhotoKit library | Not needed | Windows imports extracted Google Takeout exports and local photo folders instead of Apple Photos. |
| Choose a specific System Photo Library package / iCloud download toggle | Not needed | Windows scans local folders directly and skips offline cloud placeholders. |
| Library check (`--library-check`) & copy/save counts | Has | Step 2 shows counts and "Copy counts only" without contacting an album. |
| Demo without photos or an album ("Try the demo") | Has | See [The demo](#the-demo). The Mac app starts it with `--demo` too, the Windows app only from the first page. |
| People rules: Include / Only together with others / No rule / Keep out (Keep out vetoes whole photo) | Has (W1) | Takeout labels map to Include / Only together with others / No rule / Keep out; manual folder tagging applies the same "Only together with others" check, counting distinct members including named pets, and warns if a single person is set to "Only together with others". |
| Unnamed face group review & Vision dog/cat detection (`pet: true`) | Not needed | Windows has no local face/animal vision index; named pets can be tagged as album members. |
| Note about people without names | Has (adapted) | The Mac app says it on its People step. Step 3 warns about missing/incorrect labels and Step 1 reminds to check private pictures yourself. |
| Included people per photo ("At least one" / "At least two") | Has | Chosen on the People step and remembered per album. The same rule and case table as the Mac app. |
| Favorites filter | Not needed | Google Photos favourites (`favorited`) are read but not carried into the album (the import contract has no favourite field); ordinary folders carry none. Manual review covers subsetting. |
| Skip screenshots & hidden files | Has | Skips hidden/system/offline/link/dot items and common EN/UK/RU screenshot filenames. |
| Start date filter (suggest 30 days before album's newest photo) | Has (P3) | Reads JPEG (`APP1`, including large ICC/XMP headers), PNG (`eXIf`), ISO-BMFF `.heic`/`.heif`/`.avif` and `.webp` EXIF dates plus Takeout dates during scan before sending, and suggests 30 days before the album's newest photo on a computer without history. |
| Check this album before sending (metadata only, "Not checked yet") | Has | Step 5 "Check this album" queries `/api/import/known` without creating a batch or sending bytes. |
| Check for changes by exact SHA-256 & in-app member setup over HTTPS | Has | Compares local SHA-256 hashes (`POST /api/admin/import/update/preview` and `/apply`) to add missing names or links without uploading bytes, connects cleanly to empty-member albums, and creates new people or pets via `POST /api/admin/import/members`. |
| Unlabelled photo import (`unlabelledImport` / `recognize: true`) | Has | Sends explicitly unlabelled Takeout or folder photos (`Include photos without names` / `Send checked without names`) for private server face recognition and review. |
| Background import queue & 5-stage progress (`backgroundImport` / `processingProgress`) | Has | Enqueues batches asynchronously via `POST /api/import/batches/<batch>/queue`, seals and polls `POST /api/import/runs/status` (`includeProcessing: true`) with 5-stage progress and safe-to-close / "Check progress" recovery, falling back to synchronous `/finish` on older servers. |
| Persistent per-album state, receipts & Resume import across restarts | Has (P1) | Atomic per-album JSON in `%LOCALAPPDATA%\OurDays` (current Windows user only), reusing batch and upload IDs. |
| Safe resume when files changed, deleted, deselected or now kept out (D3) | Has (P1) | Leaves changed/deleted/deselected/blocked files out of the old batch; never finishes a now-blocked photo; sends edited files in the next batch; keeps earlier receipts. |
| Continue past one bad/locked file or brief disconnect, bilingual errors | Has (P2) | Skips oversized (`> MaxFileBytes`), locked, or vanished single files with counts & reasons on the final page; resends once on `"Upload interrupted"` and stops with the album's own message (keeping the checkpoint) on any other HTTP 400 (such as low disk space); retries transient disconnects/restarts; translates all window messages to English and Ukrainian. |
| Album identity & restore generation memory (`albumId` / `generation`) | Has (H5) | Keys saved state by `albumId` instead of address; clears cached receipts and unfinished batches whenever `albumId` or `generation` changes, and only skips a photo when confirmed in the current run. |
| Ask who is sending ("Who is sending these photos?") | Has (E3) | Shown on Step 3 only when the album advertises `recordsSenders: true`; lists family people and "Rather not say", remembered per album and changeable anytime. |
| Scan-of-old-photos import option (ignore scanner dates, year or unknown) | Has (I2) | Shown on Step 3 only when the album advertises `scans: true`; asks "Are these scans of old photos?", and when enabled ignores file and sidecar dates, omits `X-Taken-At`, and sends one folder year or `year: null` (`Year unknown`) with folder/subfolder names. |
| Local copies export (`Local copies…`) | Not needed | Windows already reads from ordinary local folders on disk. |

## How it works

The app has three projects. `windows/Import` is the engine (scan, Takeout reader, selection rules, album client). `windows/Desktop` is the WPF window. `windows/Checks` is a console test program. The engine has no user interface code.

1. Library. The person chooses "Google Photos Takeout" or "Photo folder on this PC", then "Choose folder…". The engine scans the folder in a background task.
2. Album. The page "N photos found" shows the counts, up to five thumbnails and "Not checked yet" for previous imports. The person pastes the album address and presses "Connect". The engine reads `/api/import/info` and `/api/uploads/status`.
3. People. For Takeout the person sets a rule per Google label. For an ordinary folder this step says that no people labels exist.
4. Review. The person checks photos, applies tags, and sets time zones.
5. Send. The page shows the destination, the number and size of the selected photos and the count per member. "Check this album" can compare the selection first. "Send to album" checks again and starts the transfer.

### How a scan reads a folder

- It walks the folder and all subfolders. A subfolder, file or link that is hidden, a system file, offline, a reparse point (link), a cloud placeholder, or named with a leading dot is skipped and counted under "Files or folders skipped". A name that starts with "screenshot", "screen shot" or "screen capture", or with the Ukrainian or Russian words for a screenshot, is skipped too (case-insensitive).
- It takes files with the extensions `.jpg`, `.jpeg`, `.png`, `.heic`, `.heif`, `.webp` that are not empty. Everything else is ignored.
- The scan is read-only. Files are read in place and never moved.
- The scan reads EXIF capture dates (`DateTimeOriginal` / `DateTimeDigitized`) from JPEG (`APP1`, streaming past large ICC/XMP segments), PNG (`eXIf`), ISO-BMFF (`.heic`, `.heif`, `.avif` `Exif` metadata items) and WebP (`RIFF....WEBP` `EXIF` chunks) on both disk files and Takeout ZIP entries before sending so the start-date filter can skip older photos locally; the album still reads full EXIF timestamps after receiving each file.

For Takeout archives (`takeout-*.zip` in the chosen folder), the engine reads entries directly from the ZIP parts without extracting them to disk, matching photos and sidecars across parts by full relative folder path. Unsafe archive paths (absolute paths, drive prefixes, `..` traversal, symlinks) are rejected, total sidecar JSON reading is capped at 256 MiB, a corrupted entry is skipped without stopping the rest of the import, and missing numbered parts (`001`, `003` without `002`) show a warning and block sending unless the person explicitly chooses to continue with an incomplete export. When a folder contains both `takeout-*.zip` parts and loose photos, the app reads the Takeout archives and notes the skipped loose files.

For Takeout (both ZIP parts and extracted folders), the engine pairs each photo with a JSON sidecar in the same folder only. It tries the name variants Google uses: the plain `name.json`, `.supplemental-metadata`, numbered copies such as `photo(1).jpg`, names cut to 46 characters, and `-edited` copies (matched with lower rank), and also the `title` field inside the sidecar. If several sidecars tie, or a cut name could belong to more than one photo, or an archive part is missing, the match is "Ambiguous" and the photo gets no labels, no date and no location. A missing sidecar is "Missing", an unreadable one or one larger than 2 MiB is "Invalid". From a good sidecar it takes:

- `people[].name`, trimmed, unique ignoring case;
- `photoTakenTime.timestamp`, as an instant;
- `geoData`, or else `geoDataExif`, as latitude and longitude, unless both are zero or out of range;
- `trashed: true` (skipped completely, never selected or previewed), `archived: true` (**skipped by default**; turn on "Include archived Google Photos" to include them), and `favorited: true` (kept as an ordinary photo without setting family album favourites).

A Takeout export can also hold other Google products, such as `Takeout/Drive/` or `Takeout/Fit/`. When the ZIP parts contain a Google Photos folder (`Google Photos`, or a localized name such as `Google Фото`, under `Takeout/` or at the archive root), or an extracted folder holds one inside a folder named `Takeout` (up to four levels below the chosen folder, so parts extracted to separate folders all count), the app reads only those folders, never opens the other products' files, and reports their photos and JSON files as "Other Google products not read".

Exact copies of one picture (same size and SHA-256) are merged, and the labels of every copy are joined before any rule is applied, so a Keep out label on the year-folder copy also blocks the album-folder copy. Because a copy that could not be read may carry such a label, an export with any missing, unreadable, hidden or cloud-only ZIP part, any hidden, system, cloud-only or unreadable folder, photo or JSON file inside Google Photos, or any copy that could not be hashed counts as incomplete: the Album page names what is missing and Next stays off, and nothing can be chosen or sent until the parts are restored or access is given back and the export is chosen again. Every send (and every resume) first scans the export again, counting only what cannot be read (no dates or hashes, so a copy briefly held by another program never stops it), and stops if a part or copy went missing since. A missing *last* ZIP part cannot be noticed, because only gaps below the highest part number are visible. A merged photo where one copy's sidecar exists but is Ambiguous or Invalid is listed as a duplicate conflict ("labels unreadable on a copy") and is never chosen by rules.

The report on the Album page lists these counts: photos found, files skipped, Matched, Missing, Ambiguous and Invalid sidecars, photos with labels, photos with sidecar dates, photos with sidecar locations. It contains no names or paths. A Ukrainian window shows and copies the same lines in Ukrainian.

### Selection rules

The Selection object holds the choices of one review.

- Available photos. A photo is available when its size is within the album's `maxFileBytes` and its format is in the album's format list. Other photos count under "over limits or unsupported" and can never be selected.
- Nothing starts selected.
- Takeout rules. Each distinct label (ignoring case) has a rule: "No rule", "Keep out", "Include · member", or "Only together with others · member" (members are grouped by `group`: Family, Relatives, Friends, Pets, defaulting from `kind` on older servers). A photo whose labels include any "Keep out" label is excluded entirely, even when another label on it is included. A photo whose only included people are marked "Only together with others" is kept out unless another distinct included member (including a named pet) is also on the photo. Any other photo with at least one mapped label is selected with those members. A photo with no mapped label is not selected. The member list marks "(match)" where the label equals the member's name or an alias, ignoring case.
- Applying rules (pressing "Review photos" after a change) clears every earlier choice, including manual tagging on the Review step. The page says "Changing rules resets manual edits."
- Included people per photo. "At least one" is the start. "At least two" needs two different included members, or one and an included pet. Several labels of one member count once. Photos with fewer people stay on this PC. The Review and Send steps count them, "Show examples" shows some, and their tags come back when the rule goes back to "At least one".
  - Photos without names: the app sends them only when the album advertises `minimumMembers`. It then opens each batch with `minimumMembers: 2`, and the album applies the rule after recognition. An older album gets none of them, and the window says so.
  - An unfinished batch keeps the rule it was opened with. After a change of the rule, photos without names go into a new batch, and an unfinished video starts again.
  - The saved state of an album with this rule has version 3. An older app refuses to read it, because it would send photos with one person.
- Manual tags. On the Review step the person checks photos on the current page, ticks members, and presses "Apply to checked". This replaces the tags of those photos. A photo needs at least one member, and manual folders pass through the same "Only together with others" rule (if a photo has only one person marked "Only together with others", it is skipped until another member is added or the rule is changed). Excluded photos cannot be tagged. "Remove checked" unselects them.
- Each page shows 24 photos. Checks apply to the current page only. "Check page" ticks all on the page and "Clear checks" clears them. "Review import" is refused while any check mark is set ("Apply or clear the checkmarks on this page first.").
- Filter: "All available", "Selected only", "Not selected". The search box matches the relative path.
- Double-click on a photo opens a larger preview.
- The counter reads "N selected in total · N in view · N blocked · N over limits or unsupported".

### Capture dates

The album uses the date inside the photo first. The app adds a fallback only when it has one:

- For a Takeout photo with a sidecar time, the app sends `X-Taken-At` made from that instant in a time zone. The zone is the PC's zone at first. The offset is the one in force on the photo's own date, so daylight saving is applied correctly. The card shows the date that will be sent: the local time and the offset on a second line (for example `2026-07-04 18:30` then `UTC+01:00`), or only the day for a fallback date. The tooltip reads "Used only when the file has no capture date."
- "Takeout dates and time zones" appears when the Takeout export has sidecar times. "Set zone for checked" sets a zone for the checked photos that have a sidecar time. "Set zone for all" replaces the zone for the whole import and clears the exceptions, after a confirmation.
- The optional "Missing date" picker in the Review step sets a fallback date at 12:00 noon on the chosen day. It is stored only with "Apply to checked" and only for photos that are tagged then. It is used only when the file and the sidecar have no date. A Takeout photo with a sidecar time never uses it.
- A photo with no date in the file, no sidecar time and no fallback date is sent with no date. The album then cannot place it, and the photo fails. The result page says "Check missing dates or unreadable files before retrying."

### What it reads

| Source | What |
|---|---|
| The chosen folder | Names, sizes, modified times, attributes; for the photos selected, the bytes; for Takeout, the JSON sidecars |
| Windows imaging codecs | Thumbnails on screen (3 decodes at a time). If Windows has no codec for a format, the card says "Preview unavailable. Check the file or Windows codec." |
| `%LOCALAPPDATA%\OurDays\import.key` | The random key |
| The album | `/api/import/info`, `/api/uploads/status`, the batch state |

### What it sends

"Connect" reads the settings at the album address the person typed. "Check this album" rechecks those settings and asks for matching import records. The check creates no batch and sends no pictures. Only "Send to album" starts a transfer.

Until every page of the reply arrives, previous imports stay "Not checked yet". After a cancelled or incomplete check, retry or reconnect. A complete answer counts matching records, including photos held for review. Zero means the album found no matching records for this library. The same pictures may already be there under a different key or folder path. Changing the selection clears the result.

| Request | Content |
|---|---|
| `GET /api/import/info`, `GET /api/uploads/status` | Nothing |
| `POST /api/import/known` | `source` (`google-takeout` or `windows-folder`), a library ID, and for each selected photo an opaque ID and the file's modified time. Up to 2,000 per request |
| `POST /api/import/batches` | `source` and the library ID; `minimumMembers: 2` for "At least two" when the album supports it. For videos also `keepOut` and `keepOutOthers`, the people of **Keep out**, when the album advertises `video.keepOut` |
| `POST /api/uploads/batches/<batch>/files` | The original file bytes. Headers: `X-Upload-Id` and `X-Source-Id` (the opaque ID), `X-Source-Rev` (modified time, UTC), `X-File-Name` (opaque ID plus extension), `X-Taken-At` (when known), or `X-File-Time` for a photo without a name whose day is only a guess (when the album advertises `fileTime`), `X-Location` (Takeout location, when known) |
| `POST /api/import/batches/<batch>/queue`, `POST /api/import/runs/status` | Background handoff choices (`run`, `photos`, including `recognize: true` for explicitly unlabelled items) and run sealing / five-stage progress polling when `backgroundImport` is true |
| `GET /api/uploads/batches/<batch>` | Batch state and final file receipts |
| `POST /api/import/batches/<batch>/finish` | Fallback on older servers without `backgroundImport`: opaque ID, member IDs (or `recognize: true`), `pet: false` |
| `POST /api/admin/import/members`, `POST /api/admin/import/update/preview`, `/apply` | Optional HTTPS administrator requests: create new family members or pets, or preview and apply SHA-256 exact-match name and link additions |

Identical copies inside one export (the same bytes in an album folder and a year folder, for example) are found by size and then SHA-256 of the original bytes and sent once; the kept copy carries the people from every copy, and a Keep out label on any copy blocks them all. On a second computer an administrator can sign in and compare the export with the album by SHA-256. Photos the album already has are linked without sending their bytes, new names are added only after the administrator approves the preview, and sending files stays a separate step. The password is typed into the app, used for that comparison and never saved. Pages are previewed and applied one at a time against the album's current revision.

The opaque ID is a SHA-256 of the library key and the photo's path relative to the chosen folder. The library ID is a SHA-256 of the random key, the source type and the full folder path. These values reveal no path.

The app never sends:

- local paths or file names (the original name is replaced by the opaque ID);
- the Google label list, the person names from Google, or the keep-out rules;
- sidecar JSON text, other than the date and location it turns into headers.

The original bytes can themselves contain personal information, such as embedded GPS or names. The album reads and removes this from the copies it shows.

Address rules (`AlbumClient.Origin`): `https` with any host, or `http` only for a private IPv4 literal (10.x, 127.x, 172.16 to 172.31, 192.168) or loopback; no path, query, user or fragment; redirects are refused; no proxy; no cookies.

### What it remembers on the PC

- `%LOCALAPPDATA%\OurDays\import.key`: 32 random bytes created on the first album comparison or send, restricted to the current Windows user. It feeds the library ID and the photo IDs. If the key is lost or the folder path changes, the album sees a different library and the photos are sent again.
- `%LOCALAPPDATA%\OurDays\album-<hash>.json`: one JSON file per album address (atomic write via temporary file with `WriteThrough` flush + move, restricted to the current Windows user). It holds the saved source type, folder path, label rules, manual photo choices, what to import, previously seen file paths (so newly added files in the same folder still follow your rules while earlier manual choices stay intact), Takeout time zone choices, any unfinished batch checkpoint (saved when a batch begins and cleared when it ends), and earlier per-photo receipts. It holds no photo bytes or passwords.

### Connect with a code (hidden)

This PC can be connected to an album with the 12 digits of an administrator, by the same contract as the Mac app ([Connect a computer](../guides/connect-a-computer.md), [people of the album](../plans/preview-6-people-contract.md)). The People step shows the link "I have a code from the album" whenever the album advertises `people: 1`.

- The app looks at the certificate of the album's encrypted port, proves that it knows the code, and keeps the key only after the album has proved the same.
- From then on everything except `GET /api/import/info` goes over the encrypted port, and only to that certificate. The app never goes back to plain HTTP by itself.
- `%LOCALAPPDATA%\OurDays\keys\key-<hash>.json`: one file for each album. The album's ID and addresses are readable in it. The key and the certificate's fingerprint are protected by Windows for the current user (DPAPI).
- If a key file cannot be read, nothing is sent. A new code that the album has proved, or the choice to send without a name, removes that file.
- After an import the PC tells the album up to which day the photos and the videos of this person are complete. A report that does not get through waits in `%LOCALAPPDATA%\OurDays\reports-album-id-<hash>.json` and goes with the next import. It never holds up an import.
- On a new PC the engine reads those days and can go on from an older computer, 30 days earlier, when the person says that it is the same library. A folder has no name that other computers know, so the app always has to ask.
- The window then says "Sending for" and the name, and does not ask who sends. When the album refuses this PC, a page of its own says so, with a field for a new code. "Send without a name" is never the first button and asks once more, because the photos then go without encryption.

### Videos

The engine finds and sends videos by the rules of [album/IMPORT.md](../../album/IMPORT.md#videos).

**What to import** on the People step offers "Photos only", "Videos only" and "Photos and videos", with the words of the [Mac app](mac-app.md#import-videos). A new import starts with both when the folder has videos and the album takes them. Otherwise it starts with photos and says nothing. The choice is remembered for each album. An import from before the app knew videos stays with "Photos only".

1. When the choice includes videos, the app asks whether the album takes them, and then searches the same folder or export. An album without videos, or one that cannot count people for "At least two", still gets the photos. The page says which of the two it is: an album from before Preview 5 needs an update.
2. The start date, the archived choice and, in Takeout, the rules for labels also apply to videos. Labels that only videos carry join the list. A video without labels goes without names. In a plain folder all videos do, because tags are only for photos.
3. Videos over ten minutes, or of unknown length, stay out until "Include videos longer than 10 minutes" is ticked. The preview counts apart the videos of unknown length, those without clear details from Google and those that cannot be read. The search takes MOV, MP4, M4V and the old formats (AVI, 3GP, MKV and others) that the album names in `video.formats`. The others, and always VOB, FLV and OGV, are only counted, by format, in the preview (`OtherVideos.cs`). The report after the first scan does not know the album yet, so it counts every old format and says that not every album takes them. The app reads the length of MOV, MP4, M4V, 3GP and AVI, and sends the others without it. A video from a plain folder without a sure date carries the last change of the file (`fileTime`), only to an album that says `fileTime: true`. The files of a Takeout have the time of the export, so theirs is not sent.
4. The last page shows the count, length and size, what the album had before, what was left out and why, and the free space of the album. When at least one video is selected, a bold sentence beside the count says where they go: a newer album (`keepOut: true`) adds those by itself in which it is sure of somebody of the family, and the family does not see the others before an administrator adds them. With an older album all of them wait. Nothing has been sent at that point. When the name of a file says that a video came from WhatsApp, the page also shows "Where they came from": one line for each app with its count and a tick, and "App not known" for the rest. A video without a tick is not sent, and a later import can still send it. The choice is remembered for each album and stays on this PC. A renamed video cannot be recognised. In a plain folder, a copy under another name is a line of its own; in Takeout, copies are one video.
5. Photos go first. When the album finishes them in the background, the videos do not wait for that. The page shows the bytes of the current video. "Safe to close" appears only when everything has arrived.
6. If a video changes or disappears after preview, Start and Resume skip it and list its name in the summary. Other approved videos continue. Review the folder again to include a new or edited video. An incomplete Takeout export still blocks the import.
7. An unfinished photo import has to be finished before videos can be chosen. An unfinished video goes on when the same folder and videos are chosen again.

The album adds a video without names by itself when it surely recognises somebody of the family in it ([the rule](../flows/people.md#videos-the-album-adds-by-itself)). The others wait under "Videos to check", where an administrator adds them. With "At least two" they wait until two people are named in them, in Recognition → People under "Faces in videos", or until an administrator adds them by hand after "Show them".


- **Finding.** `Library.Scan(…, videos: true)` gives a library of its own that holds only MOV, MP4 and M4V files. Labels, sidecar dates, places, copies and Keep out follow the same rules as for photos. The scan for photos does not change. The moving part of a Live Photo is left out: a video of at most 10 seconds with the name of a photo in the same folder, and its copies in other folders. A longer one is a video of its own, because some cameras number photos and videos together. When the length cannot be read, as in a packed ZIP entry with its index at the end, a file of at most 40 MB counts as a moving part.
- **The date.** Only the sidecar and the date that an Apple camera writes count as sure. The plain creation time in a video file is often the time of an export, so the app leaves it to the album. In a ZIP part the camera's date is read only when the index of the video comes before its pictures.
- **Sending.** `AskVideos` asks whether the album takes videos now, or why not. `SendVideos` sends one video at a time in pieces of at most 8 MB, each video in a batch of its own. A video from a ZIP part is unpacked to a temporary file first, when the PC has the space. Nothing holds a whole video in memory.
- **Interruptions.** When the connection is lost, the app waits 5, 10, 20, 40 and then 60 seconds between tries, without an end. The place of a transfer is kept in a file `videos-*.json` beside the other import state, without the names of files. So a transfer goes on also after the app was closed. When the album has no more space, the app stops, shows the album's sentence and keeps the place.

### The demo

"Try the demo" on the first page opens the same window a second time with an invented library and an invented album, and hides the first one until the demo is closed. The five steps, the rules and the review page are the real ones. A sign on every page says that it is a demo, gives one hint for that page, and closes it.

- **Photos and people.** 28 drawn photos of the sample family of the Mac app. Mia, Alex, Sam and Leo are in the album, the other four people are not. "Google Photos Takeout" gives photos with names, an archived one and one in the trash. "Photo folder on this PC" gives photos without names. No folder is opened.
- **Nothing is sent.** The network of that window is replaced by one that refuses every request, and the last step only counts. The check of the album and "Open album" are not shown.
- **Nothing is written.** Choices are not saved, and no import key is made. A saved import is not shown and does not change.
- Videos are not part of the demo.

### Pause and resume

- "Stop" cancels the running scan, connect or send. A connection loss or closing the app leaves the last saved batch checkpoint on disk.
- Reopening the app offers **"Resume import"** on Step 1 when an unfinished batch exists, or on Step 5 after reconnecting to that album. Resume asks the album which files it already received, skips those files, and reconciles the waiting batch against the current folder and choices:
  - files that disappeared from the folder, or no longer match the current choices, are left out of the old batch;
  - files that were edited on disk are left out of the old batch and sent in the next batch with their new revision;
  - if the album already received any file in the old batch that no longer fits (edited, changed member, or now set to **Keep out**), the old batch is left unfinished so that file is never closed or published with it, and all current choices go into a new batch;
  - a photo that is now set to **Keep out** is never sent — and if the album had already received it in the unfinished batch, the app reports the count and leaves that batch unfinished;
  - if no waiting photos remain for the old batch, the old batch is not finished and earlier import receipts stay intact.
- Completed batches stay in the album and may be visible to the family at once. "Stop" cannot undo them.

## Its functions

| Function | Where | What it does |
|---|---|---|
| "Google Photos Takeout" / "Photo folder on this PC" | Step 1 | Chooses how the folder is read |
| "Choose folder…" | Step 1 | Opens the folder picker ("Choose a local photo folder") and starts the scan |
| "Copy counts only" | Step 2 | Copies the counts report to the clipboard |
| "Home album address" box and "Connect" | Step 2 | Reads album name, members (including empty member lists on fresh installations) and limits. Needs `enabled`, `indexReady` and `keepsOriginals` all true; over HTTPS with `createMembers: true`, Step 3 can also add new members or pets |
| "Filter labels" | Step 3 | Filters the label list. Labels list 24 per page with "Previous" and "Next page" |
| Per-label menu | Step 3 | "No rule", "Keep out", or "Include · member" |
| "Review photos" | Step 3 | Applies the rules (if they changed) and opens the review |
| "Photo filter" menu, search box, "Search" | Step 4 | Narrows the cards |
| Member check boxes, "Apply to checked", "Remove checked" | Step 4 | Tags or untags the checked photos |
| "Check page", "Clear checks" | Step 4 | Ticks or clears the page's boxes |
| "Missing date" picker | Step 4 | Fallback date at noon for photos with no date from any source |
| "Takeout dates and time zones": zone menu, "Set zone for checked", "Set zone for all" | Step 4, Takeout only | Time zone for sidecar times |
| Double-click on a photo | Step 4 | Larger preview window |
| "Review import" | Step 4 | Moves to the Send page. Needs at least one selected photo |
| "Check this album" | Step 5 | Compares the selected import records without uploading pictures |
| "Send to album" | Step 5 | Checks again before sending |
| "Stop", then "Resume" | Step 5 | Pauses and resumes |
| "Open album" | After sending | Opens the album address in the browser |
| "New import" | After sending | Resets to step 1 |
| "Back", "Start over" | Footer | Back one step; reset. Going back from People with photos selected asks "Reconnecting resets this selection. Continue?" |

The result page lists: "added", "already handled by this album", "waiting for review", "failed". "Waiting for review" are photos held on the album's admin page. See [review inbox](../flows/review-inbox.md).

## How it connects to other parts

- The [album service](album-service.md) answers the same `/api/import/*` and `/api/uploads/*` routes as for the Mac app and does the checks and placement. See [http-api](../reference/http-api.md).
- The [Mac app](mac-app.md) is the macOS sibling. Both importers read Google Photos Takeout exports (ZIP parts or extracted folders) and ordinary local photo folders, support background import queues, **Check for changes** over HTTPS, in-app member creation, and unlabelled photo imports; the Mac app additionally reads Apple Photos libraries, runs optional Vision dog/cat detection (`pet: true` / `petFound: true`), and exports standalone `Local copies…`.
- `windows/check_service.py` starts a disposable album and runs the engine against it (see [scripts and demo](scripts-and-demo.md)).

## Limits

- Windows x64. The build is unsigned ([code signing policy](../code-signing.md)). A Mac can run the engine checks but not the window.
- Automated UI checks run on GitHub's Windows runner with made-up photos and an injected folder path; native Windows Explorer folder dialog interaction, physical sleep/wake, high-DPI display scaling and real Google Takeout exports still require a real Windows PC.
- 40 MB per file and 300 files per batch on the album, but the app sends at most 100 files per batch. The formats come from the album: JPEG, PNG, HEIC, HEIF and WebP.
- Each original has 15 minutes to upload. Other requests time out after 3 minutes. The checks of one batch are polled every 0.75 seconds for up to 30 minutes.
- Reading a response is capped at 4 MB. A sidecar over 2 MiB is invalid.
- Takeout labels depend on what Google wrote. Real export compatibility is still under test, according to the app's own guide ([windows/README.md](../../windows/README.md)).
- Time zones of Takeout times are a guess unless the person chooses the zone.
- Before each send the app rescans the whole folder. A folder with many photos takes time.
- The album address is typed by hand. The app does not look for albums.

## Where the code is

| Path | Names |
|---|---|
| `windows/Import/Library.cs` | `Library.Scan`, `Library.Recheck`, `Library.Counts`, `Photo`, `ImportProblem` |
| `windows/Import/ExifDate.cs` | `ExifDate.Read`, `ExifDate.ReadBytes` (JPEG, PNG, HEIC/HEIF/AVIF ISO-BMFF and WebP EXIF capture day reader) |
| `windows/Import/Takeout.cs` | `Takeout` (`Find`, `Variants`, `Parse`), `Metadata`, `Match` |
| `windows/Import/Selection.cs` | `Selection` (`ApplyRules`, `Assign`, `Remove`, `SetTimeZone`, `DateHint`, `ExportState`, `RestoreFrom`, `IsBlocked`, `Reviewed`), `LabelRule`, `Choice`, `AlbumInfo`, `Member`, `Limits` |
| `windows/Import/ZipArchivePool.cs` | `ZipArchivePool`, `ZipLocation`: reading files inside ZIP parts |
| `windows/Import/Movie.cs` | `Movie.Read` (length and camera day; for AVI and 3GP the length), `LivePhotos` |
| `windows/Import/VideoImport.cs` | `AlbumClient.AskVideos`, `ForVideos`, `SendVideos` |
| `windows/Import/VideoChoice.cs` | `VideoChoice` (which videos), `ImportRun` (photos, then videos, and going on after a stop) |
| `windows/Import/OtherVideos.cs` | `OtherVideo` (which endings are old formats), `OtherFormats`: videos in a format that the album does not take, only counted |
| `windows/Import/VideoState.cs` | `StateStore.LoadVideos`, `SaveVideos` |
| `windows/Import/StateStore.cs` | `StateStore` (`Load`, `LoadLatestPending`, `Save`, `ClearPending`), `SavedAlbumState`, `PendingBatch`, `ResumeReport`, `SendOutcome` |
| `windows/Import/ConnectCode.cs`, `AlbumKeys.cs`, `ConnectedAlbum.cs` | Connect with a code, the protected key, and the encrypted way to the album (Preview 6) |
| `windows/Import/LibraryDays.cs` | The days of a person: reports to the album and going on from an older computer (Preview 6) |
| `windows/Desktop/ConnectCode.cs` | The field for the code, "Is this the same photo library?" and the page after a refusal (Preview 6) |
| `windows/Import/AlbumClient.cs` | `AlbumClient` (`Origin`, `Connect`, `Compare`, `Send`, `SendWithState`, `Upload`), `Summary` |
| `windows/Desktop/MainWindow.xaml`, `MainWindow.xaml.cs` | The window, steps, `NextClick`, `ProfileKey` |
| `windows/Desktop/Review.cs` | Label list, review cards, tagging, zones, thumbnails |
| `windows/Desktop/Rules.cs` | "Included people per photo" and the report of photos left out |
| `windows/Import/VideoApps.cs`, `windows/Desktop/VideoAppList.cs` | The app that a video came from, by the name of its file, and the ticks on the last page |
| `windows/Desktop/Videos.cs` | "What to import", the video preview, progress and result |
| `windows/Desktop/Demo.cs`, `DemoPictures.cs`, `DemoWindow.cs` | The demo: its library, album and simulated import, its drawn photos, and what the window shows differently |
| `windows/Desktop/Strings.cs` | Full English and Ukrainian window strings and error/progress translations |
| `windows/Desktop/UiSelfCheck.cs` | Automated WPF UI verification mode (`--verify-ui`) driving real controls via `ButtonAutomationPeer` |
| `windows/Desktop/UiDemoCheck.cs`, `windows/Checks/DemoUiCheck.cs` | The window check of the demo |
| `windows/Checks/DesktopUiCheck.cs` | Launches real `OurDays.exe` against a loopback album on Windows: all 5 steps, mid-import close, resume, repeat and Ukrainian UI |
| `windows/check_ui.py` | Launches real `OurDays.exe` against a disposable real album service on Windows and verifies counts, dates, people and repeat import |
| `windows/store_pictures.py`, `windows/Desktop/UiStorePictures.cs` | Take the pictures for the Microsoft Store page from the real app: four screens in both languages. Run by hand with the workflow `windows-pictures.yml` |

## Tests that cover it

| Check | How to run | Covers |
|---|---|---|
| `windows/Checks` | `dotnet run --project windows/Checks` (set `TMPDIR=/private/tmp` on a Mac) | Address rules, sidecar name variants, ties, ignored files, counts without names, time zone and daylight saving, joint veto, private by default, persistent resume (P1), resilience (P2), EXIF start-date filter (P3), optional sender picker (E3), album identity & restore generation (H5), and on Windows the real WPF window walk-through with mid-import close, resume, repeat and Ukrainian UI (P4) |
| `windows/Checks/MinimumChecks.cs` | runs with `windows/Checks` | "At least two": labels, tags, photos without names, saved state, batches and videos after a change of the rule |
| `windows/Checks/VideoChecks.cs` | runs with `windows/Checks` | Videos: length and camera day, damaged files, folders and Takeout in ZIP parts, pieces, lost answers, going on after a stop, refusals, the background queue |
| `windows/Checks/VideoAppChecks.cs` | runs with `windows/Checks` | Videos by app: the names in `Fixtures/VideoApps.json` (the Mac app has the same table), the counts, the remembered choice, and what is sent |
| `windows/Checks/OldVideoChecks.cs` | runs with `windows/Checks` | Old formats: the length of an AVI, damaged headers, a newer and an older album, unknown lengths, the time of a file, Takeout |
| `windows/Checks/VideoChoiceChecks.cs` | runs with `windows/Checks` | "What to import": rules and labels, ten minutes, preview, photos before videos, going on after a stop. `DesktopUiCheck.cs` walks the real window through it on Windows |
| `windows/Checks/DemoUiCheck.cs` | runs with `windows/Checks`, on Windows only | The demo with both sources in English and Ukrainian, beside a saved import: no request, no connection to the album, no new or changed file in the settings folders |
| `windows/check_service.py` | `python3 windows/check_service.py` | Both sources against a disposable real album on loopback: photos (originals, dates, tags, repeat) and Google Takeout videos with real FFmpeg (included event placement, kept-out veto, Videos to check, mid-video stop/resume, and repeat sending nothing), and a PC with a code: encrypted port, protected key, closed port, another certificate, a removed PC, the days after an import, a second PC that goes on; runs in the `windows` job of `.github/workflows/importers.yml` |
| `windows/check_ui.py` | `python windows/check_ui.py` (on Windows) | Real WPF desktop window end-to-end against a disposable real album service: all 5 steps, mid-import window close, Resume import, final counts/people, and repeat run sending nothing again |
| `album/test_import.py` | `python3 -m unittest test_import` in `album/` | The album side of each request |
