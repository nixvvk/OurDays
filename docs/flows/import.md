---
title: First import from a photo library
summary: What happens from choosing people in a photo library to seeing new events in the album, including every check the album runs, what is held, and the two other ways to add photos.
type: flow
audience: [family, developer, agent]
sources: [Sources/OurDays/Wizard.swift, Sources/OurDays/Send.swift, Sources/AlbumCore/Transfer.swift, Sources/AlbumCore/Finish.swift, Sources/AlbumCore/Selection.swift, windows/Import/AlbumClient.cs, windows/Import/Selection.cs, album/hosting/uploads.py, album/hosting/shared_edits.py, album/hosting/agent_upload.py, album/dist/upload.html, album/dist/upload.js, album/dist/upload-guide.txt, album/IMPORT.md, album/test_import.py, docs/Import.md, docs/First-install.md, windows/README.md]
verified: ede4ff4
---

# First import from a photo library

A family member picks, on their own computer, the people whose photos should go into the album. The import app sends those photos to the album at home. The album checks each file, puts it into an event, and holds back anything that needs a parent. Nobody types event titles or places. This page follows the Mac app from Apple Photos. The Windows app differs only in the first steps, which the section "On Windows" lists.

## Who and goal

- Who: a family member with a photo library on a Mac (or on a Windows PC), and a parent who runs the album.
- Goal: the family's photos of the chosen people appear in the album as events and trips, and anything doubtful waits for a parent.

## Before you start

- The album runs and answers on the home network. Its admin page shows that uploads are on. Without the text checker (Tesseract), a standalone home album (`home_album.py`) still accepts photos and skips document checks (holding nothing back as a document); only the managed server (`shared_edits.py --uploads`) refuses uploads with "Document recognition is not enabled yet". Setup is in [setup](setup.md).
- The family members, their kinds (person or pet) and their aliases are set in the family settings. An alias is a name that photo libraries use for that member, such as "Hanna" for Anna. The app uses aliases to match its cards to members.
- The photo library has the people named in its own People cards. The import apps read those existing People labels; on the server, standard setup activates the local face reader so the album suggests names for parent confirmation after import (automatic naming stays off unless explicitly enabled per person after a blind check).
- The import app is installed: [Mac app](../parts/mac-app.md) or [Windows app](../parts/windows-app.md). Step-by-step install and run commands are in [Agent-setup.md](../Agent-setup.md) and [First-install.md](../First-install.md).
- The computer is on the same network as the album. The person has the album's address (an `https://` address, or `http://` with a private IPv4 address).
- Start with all years so the album can learn from the whole library. You can still narrow the dates.
- On People, **Include all** applies to named results across all pages of the current search. It preserves Keep out and Only together. Windows includes only unambiguous matches to album members. Review unmatched labels separately.

## Steps

On Mac, use **Choose photo folder…** for [ordinary photos without labels](../parts/mac-app.md#import-a-folder-without-people-labels). For a Google export, use **Google Photos Takeout** and enable **Include photos without names**. New unnamed photos wait privately until confirmed or reliably identified by an enabled rule. See **Sort imports** for unresolved pictures.

The numbers follow the Mac photo flow. "Album" means the album service. Choose **What to import** on top of People. [Videos only](../parts/mac-app.md#import-videos) skips the People index and photo transfers. **Photos and videos** sends photos first, followed by separate video batches when the connected album supports them.

1. In Our Days, check the suggested System Photo Library. Use **Browse…** or drag the library from Finder to change it. Choose **Use this library** and allow full Photos access. If the library takes more than 20 seconds to open, look for a macOS permission request and check **System Settings → Privacy & Security → Photos**. Use **Stop** to return and try again. If the library still won’t open, restart the Mac.
   System: the app opens the library's database read-only, reads the People and pets, lists the visible still images, and loads the history file kept for that library on the Mac. Photos still missing from the index are skipped and counted. The scan stops if more than 1% of visible stills are missing or no usable match is found.
2. Person: on "People" sets "Include" on the people whose photos should come in and "Keep out" on anybody whose photos must stay out.
   System: "Keep out" blocks the whole photo, even when an included person is also in it. A line shows how many photos match. A person without a name in Photos may be missing from the list. To keep them out, the person names them in Photos, presses "Refresh" and marks the new card "Keep out". Unnamed faces do not block a photo.
3. Person: on "Rules" chooses **Everything** or **Since a date** ([later imports begin at the day of the last one](import-again.md#where-the-next-import-begins)), the minimum number of included people, favorites and named pets. A separate dog and cat search starts off. Rules shows the number of previews before a search. They paste the album address, press "Connect", and review each included card. On the Mac, a compatible HTTPS album can add named cards as members in the selected groups with one administrator sign-in at Send. A comparison alone leaves the list unchanged.
   On a local HTTP album that offers name suggestions, review unmatched names in Rules (Mac) or expand **Suggest new names to the administrator** on People (Windows Takeout). Send only the names and groups you want the administrator to see. HTTP carries them unencrypted on the home network. No password or photos accompany this request. In **Admin → Family**, edit names or groups, leave unwanted rows unchecked and choose **Add all** or **Add selected names**. Refresh the album in the app and check the matches. A renamed entry may need manual linking.
   System: the app reads the album name and members (`/api/import/info`). It matches cards to members by name and alias when exactly one member fits. It saves the choices on the Mac.
4. Person: presses "Preview".
   System: Preview opens immediately with the named selection and a sample. The optional pet search can run alongside it. Choosing **Skip search** keeps the named selection. Only an administrator can release extra matches after Send. "Check this album" asks the album which selected photos this library already sent. No picture is sent.
5. Person: presses "Send to album".
   System: the app rechecks the library, the rules and the album's member list, asks `/api/uploads/status` for the limits (the album must report `enabled`, `indexReady` and `keepsOriginals` as true), and asks `/api/import/known` which photos the album has from this library already. For the rest it creates a batch of up to 300 photos, saves the batch on the Mac, and uploads the files one request each. Each file travels with its library ID, edit time, capture time and location.
6. Album: receives each file, stores it, and puts it in a queue. A worker checks the files one at a time. See [checks the album runs](#checks-the-album-runs-on-each-file).
7. When the album offers `backgroundImport`, the Mac sends the member choices for each batch to `/queue` and continues uploading. Once the server confirms the full file count, the Mac shows **Upload complete**. It is safe to close the app. Follow progress on the Mac or in the admin activity log. The server finishes accepted batches independently.
   On the original protocol the app polls the batch once a second until no file is queued or processing, then calls finish with the member IDs of every received photo.
   Album: at finish it places every photo that passed into an event, settles the plain repeats, and marks photos that need a parent. See [how events are formed](#how-events-are-formed) and [what is held and what is published](#what-is-held-and-what-is-published).
8. App: shows the totals: "Added", "Already handled by the album", "Waiting for a parent's look", "Only in iCloud", "Failed". It records a receipt on the Mac for each photo. "Open album" opens the album.
9. Family: sees the new events in the album at once. The year list and the event cards show them.
10. Parent: opens the admin page, "Sort imports", and decides about the held photos. See [review inbox](review-inbox.md).

```mermaid
sequenceDiagram
    participant P as Person
    participant A as Import app
    participant S as Album service
    participant W as Album checks
    P->>A: choose library, people, rules
    A->>S: info, status, known
    S-->>A: members, limits, known IDs
    A->>S: create batch
    loop each new photo
        A->>S: send file
        S->>W: queue file
    end
    alt Mac with background import
        A->>S: queue batch with members and private run key
        S-->>A: accepted count, continue sending
        A->>S: confirm total after last batch
        S-->>A: upload complete, safe to close
        W-->>S: checks complete
    else Original protocol
        W-->>S: ready, duplicate, similar, document, error
        A->>S: poll batch
        S-->>A: statuses
        A->>S: finish with members
    end
    S->>S: place in events, settle repeats
    S-->>A: added, already, waiting, failed
    P->>S: open album, sort held photos
```

### On Windows

1. Person: chooses "Google Photos Takeout" (folder or ZIP parts) or "Photo folder on this PC". For step-by-step instructions on requesting and downloading a Google Photos export, see [Export your photos from Google Photos (Google Takeout)](../guides/google-takeout.md). The folder or ZIP parts are scanned in place (including JPEG/PNG EXIF dates and Takeout sidecars).
2. Person: reads the counts, optionally presses "Copy counts only", then pastes the album address and presses "Connect".
3. On Step 3 ("Who belongs in the album?"): the person chooses [what to import](../parts/windows-app.md#videos), photos, videos or both, and how many included people each photo needs, one or two. When the album advertises `recordsSenders: true`, the person can pick "Who is sending these photos?" or leave "Rather not say" (remembered per album, visible only to administrators). When the album advertises `scans: true`, the person can tick "Are these scans of old photos?" to ignore scanner dates and give the folder one year or "Year unknown". On a PC without history, a start date 30 days before the album's newest visible photo may be suggested. For Takeout, the person maps each Google label to an album member (either "Include" or "Only together with others", which imports a photo only when another included member is also in it) or "Keep out" ("Keep out" blocks the whole photo); for an ordinary folder no labels exist, and the same "Only together with others" rule applies to people tagged by hand.
4. Person: reviews the photos page by page, ticks photos, ticks members and presses "Apply to checked". Nothing starts selected.
5. Choose "Review import". Optionally use "Check this album" to compare import records without sending pictures. A new PC can show zero matches for pictures the album already holds. "Send to album" checks again before sending, saves choices and unfinished batch state atomically per album in `%LOCALAPPDATA%\OurDays` (keyed by `albumId` and 64-bit `generation`) so closing or stopping offers **Resume import**, and sends batches of up to 100 photos. Steps 7 to 11 above follow unchanged. The Windows app always sends `pet: false`.

### Checks the album runs on each file

A background worker handles one file at a time in the order received. The checks run in this order for every file of an app import. The same worker handles files from the browser page and the helper.

| Order | Check | Result |
|---|---|---|
| 1 | The same bytes (SHA-256) were deleted for good by a parent earlier | `removed`. The file is not kept |
| 2 | The same bytes as another file in the album's upload records that is ready, held, published or set aside | `duplicate`. The file is not kept |
| 3 | The file can be decoded: JPEG, PNG, HEIC/HEIF or WebP, one frame, at most 60 million pixels | If not: `error` with a reason, and the file is not kept |
| 4 | Date, place and tags are read from the file (EXIF capture date and GPS; IPTC keywords that match a family alias). Where the file has no date or no place, the sender's `X-Taken-At` and `X-Location` fill the gap. The batch state then says `dateFrom` or `placeFrom` is `sender` | A time inside the file always wins. The clock time is kept as written and its offset is dropped |
| 5 | The fingerprint uses the original upright RGB pixels so earlier imports still match. When a usable RGB profile and LittleCMS are available, the service converts the display copies to sRGB. Otherwise it keeps the decoded colours. It strips the profile and camera metadata from all three JPEGs with long edges up to 2000, 800 and 400 pixels. The uploaded original is kept on the server and is never served as it is | |
| 6 | Screenshot check, on the file before metadata is stripped: a description or file name that says screenshot or screen capture, or a PNG with the exact pixel size of a known phone screen and no camera data. Otherwise Tesseract reads the text: a phone clock with lock-screen words, or a home indicator in a tall image, also counts | Marked as a screenshot |
| 7 | Document check on the same text: independent document fields (passport, invoice, boarding pass, medical), an identity-card text line, a bank number, or a dense page of readable text | Marked as a document |
| 8 | Deleted-for-good match: a re-saved or resized copy of a picture a parent deleted for good (similarity score below 4) | `removed`. The copies are deleted |
| 9 | Pixel match: the decoded picture, rotated upright and converted to RGB, is identical to a picture already in the album or to another received upload | `duplicate` |
| 10 | A screenshot or document mark from steps 6 and 7 | `document` (held) |
| 11 | Look-alike check: a close fingerprint (similar hash, similar proportions, small colour difference) to a picture in the album or in another upload | `similar` (held). Up to three look-alikes are remembered |
| 12 | None of the above | `ready` |

The server receives each upload into its own temporary file. While a phone sends the bytes, other checks can finish. At the end it checks the batch again, including whether another sender finished the same item, whether the batch closed and whether it is full.

For the look-alike check, the service keeps only photo IDs and small image hashes in memory. It asks the database which photos are eligible on each check. A missing hash gets a full comparison. Possible matches use the original colour, shape and pixel checks and the current batch and privacy decision. Deleting a photo for good removes it from this lookup. The separate record preventing a reimport still applies. Restarting rebuilds the lookup. If it cannot be built, the service uses the full comparison.

Before a photo can be ready or held, the service saves its original and compares the stored SHA-256 with the digest it recorded on arrival. If storage or verification fails, the photo counts as failed and stays out of the album and the list of known photos. Check free space and write access, then try again. Once the service verifies the newest waiting copy, it removes earlier copies of the same bytes. It retains a file it cannot read for verification. An earlier sender can retry using the same file and key. Each sender keeps their own import details. A successful resend clears the waiting copy. Staging is outside the backup. Keep the source library until a restore check succeeds.

Standard setup installs and activates the local privacy and visual document/screenshot worker by default (`album/setup_readers.py`, unless `--manual-readers` was used; see [SETUP.md](../../album/SETUP.md#1-get-the-code) and [album/IMPORT.md](../../album/IMPORT.md#optional-local-privacy-check)). When active, the worker reads each 2000 pixel copy locally and can add a hold for private content, a document or a screenshot, changing the last rows as described below. The service runs offline after setup and never sends a picture outside the machine.

Private holds: the Mac app does not screen documents or private content (it skips Apple Photos Hidden and Takeout trash/archived items by default). The album's local checks screen uploads as far as Tesseract and the local worker can, though they can miss things. The Windows app says the same: "Review before sending."

### How events are formed

At finish the album places every `ready` photo (`auto_groups`) by these rules. Distances and homes come from the family settings, stored in the service. A home has a place and a validity period. "Away" means farther than `grouping.awayKm` (default 60 km) from the home of that day.

| Photo | Where it goes |
|---|---|
| Taken at home (has a place, close to the home of that day) | An existing event that already holds photos of that day within 35 km, other than a trip. Otherwise the week group of that home, such as "Bristol · 7–13 July 2026". If weekly groups are off in the family settings: an event of that one day. It never joins a trip |
| Taken away from home | The trip that covers its day and is nearest. Else an event with photos of that day within 35 km. Else a trip that ended the day before or starts the day after, and a trip two days away when the places are closer than `grouping.bridgeKm` (default 300 km). Otherwise a new event with the other new away photos of those days. Three or more photos, or two or more days, make it a trip (`kind: trip`) |
| Has no place | A trip of its day when it shows somebody who travelled on that trip. Otherwise the only everyday event of that day, otherwise the week group of the home of that day |
| No home is known for the day | An event with photos of that day within 35 km. Otherwise a new everyday event of that place; photos taken within three days and 120 km join the same new event |

A new trip is named after a place the album already uses within about 20 km, otherwise after the country. The title reads "Place · dates", for example "Porto · 6–12 July 2026". New events carry a generated title, so a parent can rename them.

The trip rule: a trip holds only photos taken on the trip. If the album refuses a photo for a trip because it was taken at home or shows nobody who travelled, the album places that photo as if the trip did not exist. It retries up to six times.

When a photo is placed, the album also looks for a verified copy at another size or encoding, if the optional privacy check is on. It puts such a copy behind its matching photo as a stack and keeps both files.

### What is held and what is published

The album decides by the status of each file at finish.

| Status after checks | Without the optional privacy check | With it |
|---|---|---|
| `ready` | Published into an event. Counted "Added" | Published only when its privacy verdict is clear and it has a capture date. Otherwise it becomes `similar` and waits |
| `duplicate` | Not placed. Counted "Already in the album" | Same |
| `removed` | Not placed. Counted "Already in the album" | Same |
| `similar` | Settled at once when plain: a copy of a picture in the album (score below 1.0) is set aside as `dismissed` ("Already in the album"); another frame taken within 60 seconds of a visible album photo goes behind that photo as a stack, with the same people and place, and counts as "Added". Everything else waits for a parent ("Waiting") | No automatic settling. Waits for a parent |
| `document` (including screenshots) | Waits for a parent. Never settled automatically | Same |
| `error` | Counted "Failed" | Same |
| App import without a date | Appears under Old photos after approval | Cleared folder imports wait for approval. A hold still needs review |

A held photo is not shown to the family. It waits on the admin page under "Sort imports" with the people the app named. Each automatic step ("copy set aside", "frame added behind") shows there as the last step and a parent can undo it. Photos of an import that is still at work are not in this list yet: the album lists them once their batch is finished, or after a day if the app never came back.

The four counts in the answer always add up to the number of photos the app named. A photo the app named but never sent counts as failed.

A photo with no capture date: in the file's EXIF there is no date, and the app sent no date. The Mac app sends a capture date whenever Photos has one. The Windows app sends one only for a Takeout photo with a sidecar time or for a photo to which the person gave a "Missing date". For a screened folder import, use **Sort imports → Old photos** to review suggestions. A clear face with black-and-white or sepia tones is a clue. Blur by itself does not establish age. Colour prints and missed faces are available in **Other undated photos**. Only approved pictures appear in the album. No date or name is required. The browser has separate controls. The browser upload page can take such a photo because a person can type the date there.

### The other two ways in

Both ways use the same album and the same checks. Both start from the "Add photos" page (`/upload.html`, see [album pages](../parts/album-pages.md)) or from the guide it serves.

**Browser upload page.** A person opens the page, chooses an existing event or enters a title, place, description and kind for a new event, chooses up to 300 photos (40 MB each), and presses "Upload and check". When `/api/uploads/status` reports `documentCheck: false`, the page shows a notice that automatic document and screenshot checks are off and reminds the person to check for private papers themselves (when `documentCheck` is `true` or absent, no notice is shown). The page uploads each file with a random ID. When the checks finish, the page lists every file with a badge: Ready, Document or screenshot, Similar photo, Duplicate, Error, and with the optional privacy check also "Private review" and "Needs a date". The person ticks the photos to include, sets who is in each photo and a capture date where missing, and confirms documents ("I checked: this is a photo I want to share") and look-alikes ("This is a different photo worth keeping too") one by one. "Add selected photos to album" publishes them all into the one chosen event. A trip refusal ("Taken at home, not on this trip") needs a tick per photo. "Continue an upload" lists only unfinished uploads started in this browser, keeping each upload's review choices separate while the page is open; completed or missing entries are removed. "Discard this upload" asks first (defaulting to Keep) and then calls `POST /api/uploads/batches/<batch>/discard` once checks finish, setting its pictures aside privately, removing any waiting files for that upload, and forgetting it from this browser. Older unfinished browser uploads can also be listed and discarded on the admin page under Sort imports. These batches carry no library ID, so apps and the upload page cannot answer "already imported" by library; only the byte and pixel checks apply.

**Upload helper for an assistant (`agent_upload.py`).** A person gives the assistant the guide `/upload-guide.txt` and the script `/agent_upload.py`, both served by the album. The assistant exports photos into one folder per family member ID (for example `photos/anna/2026/batch-001/`), then runs `python3 agent_upload.py upload '<folder>'`. The helper uses only the Python standard library.

- It lists the supported files, skips any file not inside a folder that is named with a member ID (it records them as "unlabelled"), and merges files that have the same content once JPEG metadata segments are ignored, combining the members of their folders.
- It creates batches of up to 300 files, uploads them with the content hash as the upload ID, waits up to an hour for the checks, and writes `family-upload-state.json` beside the folder. Running the same command again resumes: files already sent are not sent again.
- For each batch it asks the album for a proposal (`/plan`) and writes `family-upload-plan-<batch>.json`: the `ready` photos that have a date, the proposed groups, and a list of what needs a decision. The file says `approved: false`. Photos that are held, documents or without a date are not in the plan.
- After a person or the assistant reviews the plan and sets `approved: true`, `python3 agent_upload.py publish '<plan file>'` posts it to the album's publish route. The helper never publishes on its own.
- It does not send a library ID or edit time, so the album cannot tell later that these files came from this folder. It also does not set `pet`.

When to use which:

| | Mac app | Windows app | Browser page | Upload helper |
|---|---|---|---|---|
| Source | Apple Photos library or Google Takeout export (folder or ZIP parts) | Google Takeout export (folder or ZIP parts) or a folder | Files chosen in a browser | A folder of exported files, one folder per member |
| Who picks the people | The app, from the library's People cards | Takeout labels, or by hand | By hand, per photo or per selection | The folder names |
| Who picks the event | The album, by date and place | The album, by date and place | The person: one event per batch | The album proposes in a plan; the person approves |
| Photos reviewed before they are visible | No, except held ones | No, except held ones | Yes, each batch | Yes, the plan |
| Remembers what it sent | Yes (receipts on the Mac and at the album) | At the album, if the folder, key and edit time are unchanged | Only unfinished uploads started in this browser | A state file beside the folder; album knows file bytes only |
| Best for | A large library, repeated imports | A Takeout archive or old folders | A few photos for one event; a person with no app | An assistant doing a bulk export with checks |
| Size per batch | 300 | 100 | 300 | 300 |
| Needs capture date | Photos has one; fails without | Sidecar or a date the person types; fails without | Can be typed in the page | Plan lists only dated photos |

## What can go wrong and what the person sees

| Problem | What the person sees |
|---|---|
| The address is wrong or not allowed | "Enter the album's HTTPS address. HTTP requires a private IPv4 address or loopback." |
| The Mac cannot reach the album | "Cannot reach this album. Check Wi-Fi and System Settings → Privacy & Security → Local Network, then refresh." |
| The certificate is not trusted | "The Mac could not verify the album certificate. Check the address and certificate trust." |
| The album is not v2 | "The album returned an unexpected response. Check that it supports import version 2." |
| Uploads are off or still indexing | "This album is not accepting uploads yet. Check the admin page and try again." (Windows: "Uploads are unavailable. Check album indexing, original storage and upload settings.") |
| A card with a rule vanished from the library | The Mac pauses at **Review saved choices**. Refresh after restoring the card in Photos or replace it. Only an included choice can be removed |
| The member list or the selection changed since the preview | "The album, member list or pending selection changed. Reconnect and review your choices." |
| Photo only in iCloud, downloads off | Counted "Only in iCloud". Offered again next time |
| A file is too big or in a format the album cannot store | That photo fails with a message. The rest go on |
| The connection drops mid-send | A message, and "Resume" (Windows: "Resume", with the same window open) |
| Checks are slow | Mac users can close the app after the upload is confirmed and check back later. With an older server the Mac offers Resume after 10 minutes without progress. Windows: "Checks are taking longer than expected. Retry later." after 30 minutes |
| A photo has no date | Review a cleared folder import in Sort imports. The browser upload page can still request a date. |
| The album's member list changed | The album refuses finish: "The list of family members has changed. Connect to the album again" |

## How to undo

- Before sending: nothing has left the computer. "Start over" clears the window. The Mac still keeps its history file.
- After sending: completed batches cannot be stopped from the app. A parent can hide a photo or an event, or delete it for good, on the admin page. See [hide, restore, delete](hide-restore-delete.md). A photo deleted for good cannot be added again by an import: it comes back as `removed`.
- Automatic steps at finish (a copy set aside, a frame put behind a photo) can be undone one step at a time under "Sort imports".
- Restoring the whole album from a backup is in [backup and restore](backup-and-restore.md).

## Code and routes involved

| Piece | Where |
|---|---|
| Routes `GET /api/import/info`, `POST /api/import/known`, `POST /api/import/batches`, `POST /api/uploads/batches/<batch>/files`, `GET /api/uploads/batches/<batch>`, `POST /api/import/batches/<batch>/finish`, `POST /api/import/batches/<batch>/queue`, `POST /api/import/runs/status`, `GET /api/uploads/status` | `album/hosting/shared_edits.py` (`do_GET`, `upload_request`) |
| Checks and placement | `album/hosting/uploads.py`: `UploadStore.receive`, `process_one`, `import_finish`, `auto_groups`, `adopt`, `import_summary`, `known`, `create_import`, `sender_view`, `held_add_behind`, `held_dismiss`; `read_document`, `capture_marker`, `fingerprint`, `similarity`, `clean_hints` |
| Settling plain repeats | `album/hosting/shared_edits.py`: `Admin.import_settle`, `Admin.import_finish`, `held_undo` |
| Mac client | `Sources/AlbumCore/Transfer.swift`, `Finish.swift`, `Known.swift`; `Sources/OurDays/Send.swift` |
| Windows client | `windows/Import/AlbumClient.cs` |
| Browser page | `album/dist/upload.html`, `upload.js`; routes `POST /api/uploads/batches`, `.../publish` |
| Helper | `album/hosting/agent_upload.py`; guide `album/dist/upload-guide.txt`; routes `POST /api/uploads/batches`, `GET .../plan`, `.../publish` |
| Tests | `album/test_import.py`, `album/test_uploads.py`, `demo/test_reconnect.py`, `scripts/check-weekend.sh --service`, `windows/check_service.py` |

Related pages: [Mac app](../parts/mac-app.md), [Windows app](../parts/windows-app.md), [import again](import-again.md), [review inbox](review-inbox.md), [events and trips](events-and-trips.md), [http-api](../reference/http-api.md).
