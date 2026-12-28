---
title: Mac import app
summary: What the Mac app "Our Days" reads from a local folder, Apple Photos or a Google Photos Takeout export, what it sends to the album, what it keeps on the Mac, and how selection, pause and resume work.
type: part
audience: [family, developer, agent]
sources: [Package.swift, Sources/OurDays/ImportOutcome.swift, Sources/OurDays/SearchChoice.swift, Sources/OurDays/LocalThumbnail.swift, Sources/OurDays/ReviewGrid.swift, Sources/OurDays/ReviewChoices.swift, Sources/OurDays/ReviewChecks.swift, Sources/OurDays/MediaPage.swift, Sources/OurDays/FamilyPage.swift, Sources/OurDays/FamilyChoices.swift, Sources/OurDays/FamilyRow.swift, Sources/OurDays/FamilyPageChecks.swift, Sources/OurDays/ImportShell.swift, Sources/OurDays/LibraryPage.swift, Sources/OurDays/AlbumPage.swift, Sources/OurDays/ImportEntryChecks.swift, Sources/AlbumCore/VideoImport.swift, Sources/AlbumCore/FileVideos.swift, Sources/OurDays/VideoRules.swift, Sources/OurDays/VideoStep.swift, Sources/OurDays/VideoCheck.swift, Sources/AlbumCore/Approved.swift, Sources/ImportChecks/ApprovedChecks.swift, Sources/OurDays/VideoAppChoice.swift, Sources/AlbumCore/VideoApps.swift, Sources/OurDays/AppleVideos.swift, Sources/AlbumCore/BackgroundImport.swift, Sources/OurDays/OurDays.swift, Sources/OurDays/Wizard.swift, Sources/OurDays/Library.swift, Sources/OurDays/LibraryChoice.swift, Sources/OurDays/ImportDates.swift, Sources/AlbumCore/ImportDates.swift, Sources/ImportChecks/ImportDates.swift, Sources/AlbumCore/LastImport.swift, Sources/OurDays/LastImport.swift, Sources/ImportChecks/LastImportChecks.swift, Sources/ImportChecks/LastImportRestart.swift, Sources/OurDays/CardRepairView.swift, Sources/AlbumCore/CardRepair.swift, Sources/OurDays/AlbumConnection.swift, Sources/AlbumCore/ConnectCode.swift, Sources/AlbumCore/AlbumKeys.swift, Sources/AlbumCore/ConnectedAlbum.swift, Sources/AlbumCore/LibraryDays.swift, Sources/ImportChecks/LibraryDaysChecks.swift, Sources/ImportChecks/ConnectChecks.swift, Sources/ConnectJourney/main.swift, Sources/OurDays/Send.swift, Sources/OurDays/Availability.swift, Sources/OurDays/Animals.swift, Sources/OurDays/VerifyDemo.swift, Sources/AlbumCore/Selection.swift, Sources/AlbumCore/Takeout.swift, Sources/AlbumCore/TakeoutLibrary.swift, Sources/AlbumCore/TakeoutFolder.swift, Sources/AlbumCore/TakeoutZip.swift, Sources/ImportChecks/TakeoutZipChecks.swift, Sources/ImportChecks/TakeoutRepeatChecks.swift, Sources/ImportChecks/TakeoutChecks.swift, Sources/ImportChecks/TakeoutBoundaryChecks.swift, Sources/AlbumCore/PeopleIndex.swift, Sources/AlbumCore/Transfer.swift, Sources/AlbumCore/Finish.swift, Sources/AlbumCore/Known.swift, Sources/AlbumCore/History.swift, Sources/AlbumCore/AlbumClient.swift, Sources/AlbumCore/LocalCopies.swift, Sources/AlbumCore/LibraryCheck.swift, Sources/AlbumCore/LinkedPositions.swift, Sources/AlbumCore/Fingerprint.swift, Sources/AlbumCore/Orientation.swift, Sources/ImportChecks/main.swift, Sources/ResumeChecks/main.swift, Sources/WeekendChecks/main.swift, album/IMPORT.md, docs/Import.md, docs/LibraryCheck.md]
verified: bdb664e
---

# Mac import app

The guided Mac import has five steps. It can read an ordinary photo folder, People cards from the System Photo Library or names in a local Google Photos Takeout export. Choose photos, videos or both, review the selection and send copies to your family album. It speaks import contract 2 (see [album/IMPORT.md](../../album/IMPORT.md)). The app runs only on macOS 14 or newer.

## Build on another Mac

On macOS 14 or newer with Apple’s Command Line Tools (Swift 5.9+ and the macOS SDK) installed, full Xcode and third-party packages are unnecessary. From a clean checkout at the repository root, run:

```sh
bash scripts/build-app.sh
open "build/Our Days.app"
```

This creates a local development build in `build/Our Days.app` with an ad hoc signature and no notarization. If macOS says it cannot verify the developer or check the app for malicious software, first confirm that you built it from a trusted checkout, then open **System Settings → Privacy & Security → Open Anyway** and confirm **Open** for this app only (stop if macOS reports damage or malware; see [Apple’s guidance for opening apps safely](https://support.apple.com/en-us/102445)).

- **Try the fictional demo first:** Open **… → Try the demo** on the first screen. No Photos permission is requested. Select the sample family, set Jo to **Keep out**, press **Refresh** to see Taylor appear and keep them out too, and run a simulation without writing any photo files.
- **Metadata-only count:** Run `bash scripts/library-check.sh` (or choose **… → Library check…**) to inspect counts without exporting pictures; see [Library check](../LibraryCheck.md).
- **Before opening a real Apple Photos library:** Start with a small non-sensitive test library, keep your originals, and verify a backup on the home server first. Real-library compatibility and large iCloud libraries depend on Apple's internal Photos SQLite schema (which the app opens strictly read-only alongside PhotoKit).

## What it does

- Reads the People and pets index of the System Photo Library the person picks, and lists the named cards with photo counts.
- Lets the person mark each person "Include", "Only together", "No rule" or "Keep out", and sets further rules (minimum people, start date, favorites, pets).
- Connects to the album, matches each included card to an album member, and shows a preview of how many photos are selected.
- Sends the selected photos to the album in batches and can stop and resume.
- Writes private local copies and a manifest to a new folder instead of sending.
- Runs a "Library check" that reports counts only.
- Offers a demo with a fictional library of 18,632 photos and no Photos access.

## What it does not do

- It skips hidden Apple Photos items and detected screenshots. Ordinary files can lack those markers. Live Photos stay still images. The app skips their paired videos. In a folder or a Takeout export, a video of more than 10 seconds beside a photo of the same name counts as a video of its own.
- It uses existing People labels from Apple or Google. It does not recognise faces on the Mac.
- It does not send local card IDs, exclusion lists or library paths. The album can receive the chosen two-person minimum and approved member changes.
- It does not screen documents or sensitive content. The album does that after it receives a file. The app says so on the Rules step.
- Ordinary sending skips photos that are already in the album without changing them; adding missing names or source links to already-imported photos uses the separate administrator-approved **Check for changes** flow below. See [Import again](../flows/import-again.md).
- It does not update the album when a photo's edit date is older than what the album knows.
- It does not send face positions. The code to verify and compute them (`LinkedPositionReview`, `PeopleIndex.memberPositions`, `UprightPosition`) exists in the library `AlbumCore` and has tests, but the sending code passes no positions. Contract 2 has no field for them.

## Import videos

Choose **What to import** on Media or on the previous layout’s People page. New libraries start with **Photos and videos**. Libraries with older settings start with **Photos only**. Preview saves your choice. With **Videos only** there is nobody to choose, so the dates and the album stand right under that choice. A later pass that starts with **Videos only**, or a switch to it, bypasses the photo index, photo comparisons and photo transfers. The app uses video identifiers to check the selected System Photo Library. In files and ZIPs it checks still filenames to skip matching Live Photo videos without opening the pictures.

1. Connect in Rules. The album needs to advertise video support under [import contract 2](../plans/preview-5-contract.md). Older albums can still receive photos. While **Preview** is grey because of the videos, one line beside it says what is missing: the address, **Connect**, or an update of the album. Press that line and the page scrolls to the place. **At least two** also needs support for checking the minimum after recognition.
2. To try a month, choose **Since a date** for the first day and **End on a date** for the last day. Both dates count. Undated items stay out when a date limit applies. Clips longer than ten minutes are off by default. Allow iCloud downloads if needed.
3. Review the scope. Apple Photos name rules do not filter videos. The preview says so beside their number, and nothing is sent before **Start**. The album checks them privately. The app sends no names with a video, so a video goes in by itself only when the album surely recognises somebody of the family in it ([the rule](../flows/people.md#videos-the-album-adds-by-itself)). For this the app sends whom **Keep out** names, when the album advertises `video.keepOut` and People had names to choose from. After a change of these people an unfinished video starts again. The others wait in **Videos to check**, below the photos in **Overview → Sort imports**. An administrator adds them there, many at once, and names people later in **Recognition → People**, under **Faces in videos**. With **At least two** a video waits until two people are named in it there. An administrator can also add it by hand in **Videos to check**, after **Show them**.
4. Choose **Preview** for a dry run. The page opens at once and checks the videos there, with a bar that shows how many are done. **Start** waits for it, and **Leave the videos for later** sends the photos without them. The app first asks the album which videos it has, and asks Photos about the size and place of the others only (`AppleVideos.measure`, six at a time). It compares source identifiers and edit times, without uploading media. It leaves out known items, earlier imports reported as `older` and revisions reported as `refused`. Check the duration, estimated bytes, iCloud count, long clips and available space. Sizes can be unknown before export. An edited clip can change size when rendered. When the name of a file says that a video came from WhatsApp, the preview shows **Where they came from**: one line for each app with its count and a tick, and **App not known** for the rest. A video without a tick is not sent, and a later import can still send it. The choice is kept with the other rules for this album and never leaves the Mac. A renamed video cannot be recognised. Two copies of one video count as WhatsApp when one of them has such a name.
5. Choose **Start** to send photo batches first and then one video at a time. The app copies the current Apple Photos file byte for byte, keeping its extension. If Photos has no file for the current edit or slow motion, the app renders an HEVC movie. The app reads local MOV, MP4 and M4V files in pieces, and the old formats (AVI, 3GP, MKV and others) that the album names in `video.formats`. For Takeout, include every part. The app checks matching sidecars, skips archived and trashed clips, and leaves out missing or ambiguous metadata. The summary counts those videos ("Videos left out, because Google sent no details"), and the ones that cannot be read. The moving part of a Live Photo and a copy of a video that has details are not counted. Videos in a format that the album does not name are only counted by format and never read, and so are VOB, FLV and OGV. One that is in the trash, or left out by the rules for another reason, is not in that count. A video from Apple Photos counts in the same way, within the chosen dates. It uses a temporary private file for one video at a time to check duration and copies.

   **Old formats** (`TakeoutSource.oldVideoFormats`): the length of AVI comes from its header (`AviLength`) and that of 3GP from macOS. For the others `Clip.seconds` is nil. Such a clip counts as a long one, the preview says how many there are and how large, and the request leaves out `seconds`. A file that macOS cannot open is not called unreadable: the album looks at it. The time in the header of a file (`Clip.unsure`) counts for the chosen dates and is not sent as `taken`: the album reads it itself and marks it as uncertain. Only the date of the camera (`com.apple.quicktime.creationdate`), Apple Photos and Google give a sure date. Without one, a clip from a plain folder carries the last change of the file (`fileTime`), sent only to an album that says `fileTime: true`. The files of a Takeout have the time of the export, so theirs is not sent. The guess is no date for "Since a date": the preview counts clips without a date. A video over 4 GB is counted and not read.
6. Keep the app open for videos. For photos alone, wait for the album to confirm handoff before closing. A steady photo upload can show an estimate after two eight-second intervals. A retry clears the estimate. The album estimates its own processing separately. A file receipt can become an addition or an item waiting for review. The final count includes each outcome once and lists local exclusions separately.

   **Stop** pauses sending. Choose **Resume**, or reopen the same library, reconnect and preview the same selection. The app keeps the exported bytes and a checkpoint in its private Application Support folder through interrupted transfers. Keep space for one exported clip. A restarted transfer asks for the album’s saved offset and continues from there. If the saved copy is missing or damaged, the app prepares a fresh copy. It removes the temporary export after handing it off or if the album rejects its size. A change of source revision, destination or minimum can leave an earlier export on the Mac. The next video import removes it when it is a week old. A video that was edited in Photos after the album had it is not sent again and does not stop the rest.

At Start, the app checks file stamps and reads Takeout metadata again. It checks each video’s contents as it prepares that file. Albums with background import can process one video while the Mac sends the next. After the last handoff the album can finish on its own. Otherwise keep the Mac awake while the album processes each video. There is no processing time limit.

**Local copies** and **Library check** still apply to photos only.

## How it works

The app has two Swift targets. `OurDays` is the window. `AlbumCore` is the logic: selection rules, People index reader, album client, transfer and history. The other executables (`ImportChecks`, `ResumeChecks`, `WeekendChecks`, `VideoJourney`, `ConnectJourney`) only run checks.

A new import starts with Library and Connect, followed by Family, Media and Preview. The header shows the current step, sender and app build. **…** offers larger text for the opening pages, the demo, Library check and **Use previous layout**. Returning senders, unfinished imports and saved choices needing repair keep their existing routes. **Local copies** or **Album import** shows the result.

**While reading** you can press Escape or choose **Stop**, including while macOS asks for access. After 20 seconds the page explains where to check permissions. If access was denied, open **System Settings → Privacy & Security → Photos**, give Our Days Full Access and choose **Try again**. A stopped read cannot change a later result.

1. Library. For an export, use [Google Photos Takeout](#import-a-google-photos-takeout-folder). For Apple Photos, the first screen offers the library in Pictures. Photos names it in the language of the Mac, so the app looks by type: `Photos Library.photoslibrary` first, else the only library in that folder. With several others it asks. Check that it is the System Photo Library. If it is elsewhere, open Photos → Settings → General → Show in Finder and drag the highlighted library into Our Days, or choose **Change…** in the Apple Photos panel. The picker uses the registered Apple Photos library type, so the library can have a localised name. **Photo folder → Choose…** is for ordinary folders and skips Photos libraries. Choose **Allow access…** the first time and grant Full Access. With permission already granted, choose **Open library**. Limited, denied or restricted access opens help immediately. The app checks again when you return from Settings. Both import and Library check try a read-only SQLite query first. If the suggested library cannot be opened, the picker appears once so macOS can grant access. Cancel returns to the first step. For an unreadable manual selection, use Change to choose again. It opens `database/Photos.sqlite` inside the package read-only and reads People, pets and unnamed groups. When photos are selected, it lists the visible still images through PhotoKit and joins them with the index by asset UUID.
2. Connect. Check the album address and enter the 12 digits supplied by the administrator. Leave the code blank to use a saved connection or connect without a code where supported. **Connect later** keeps the library open for offline work. You can connect later in Rules. Connecting reads the family names and limits. It sends no photos or videos.
3. Family. Names appear by photo count with a local crop or initials. Search for a name, select several to apply a group, or choose **Include all** for undecided names in the list. You can leave rare names for later. Open a row menu to match an included name to an album member. Several names can refer to one member. Expand matched names to review them. Resolve conflicting rules before continuing. **Keep out** still skips the whole photo.
   On albums that accept suggestions over HTTP, **Review names** jumps to the approval list. Choosing groups stays local until **Send names for approval** sends up to 40 entries (name, kind and group) over unencrypted HTTP and replaces any pending list. Choose **Refresh** after approval. Check remaining names here or leave them for later. HTTPS keeps the existing approval process. The link beside **Choose media** points to groups or the 40-member limit before sending, **Refresh** while waiting for approval, or the remaining name after a partial match. Back keeps the last submitted names during this import. A replacement supersedes them. Changing the source or album clears this reminder.
   **More options in People** opens the previous controls for pets, unnamed faces and sources. The person chooses photos, videos or both, and sets a rule on each card. The number of matching photos names the days that it counts, because a later import begins at the day of the last one. If the photos could not be read, the page offers another try or **Videos only**. If a saved choice needs attention, **Review saved choices** opens first. A local label or a short ID helps identify the affected rule. Refresh after fixing it in Photos, or choose a replacement. For an included card, **Remove choice** drops that choice alone. A missing **Keep out** card pauses import. Restore it in Photos, replace it, or choose **This person is no longer in my photos**. Check other cards and unnamed groups before confirming removal of that one rule. **Go back** is the default. Every other missing card still needs a decision. Confirm a changed card only after checking who it represents. Recheck album matches afterwards. A person without a name in Photos may be missing from this list. To keep somebody out, name them in Photos (View → Show Face Names), press **Refresh** and choose **Keep out**. For a Takeout, name them in Google Photos, make a new export and start over with it. After every new list, **Continue** on this page comes before Preview, so a new card is not passed by.
4. Media. Choose photos, videos or both. Switching media keeps the checked album. If it cannot take videos, the page explains why. Expand the dates to set the range and **People and rules** for photo filters. Photo rules do not filter videos. Apple Photos names are not sent with videos. Check the album and the folder confirmation when shown. **Check selection** saves these choices and opens Preview as soon as the checks finish. For eligible repeat imports, **Find family in photos without names** starts on unless you switched it off. This can send small copies of unnamed photos to the album during the check. You can turn it off on Media or before **Look for new photos**. The first import keeps its existing choice. Videos, Takeout, folders, unfinished imports and connections without a code do not start a search.
   The progress bar shows one operation at a time. Video measurements and searches for family or pets can overlap, so their counts are never added together. Once only the search for family in unnamed photos remains, **Review selection now** opens Preview while the search continues. You can send the current selection. **Stop** returns to Media and keeps your choices. Choose **Check selection** again to continue. The Mac reuses saved answers for unchanged photos when the search criteria still apply. It checks unanswered photos again. When there is no background work you go straight to Preview.
   In the previous layout this step is called Rules. The person sets the rules and, if wanted, connects to the album and matches cards to members. When the album supports sender labels, choose who is sending or leave **Rather not say**. The app remembers the choice locally for this album. Only administrators see the label. Changing it affects newly opened batches, including any needed after an interrupted import.
5. Preview. Scroll through the eligible photos and videos and use **Photo size** to resize the grid. Click a picture for a larger view, use the left and right arrows to browse, Space to change the tick and Escape to close. Unticked items stay visible. A video shows a frame when available. For folders and Takeout, open a video tile to extract a frame from a temporary local copy. Close the viewer to return to the same selection.
   **Import settings** opens Media. **Details** includes duplicate checks, video sources, date counts and local copy information. The family search has its own choices. Finish or skip a pet search before sending or preparing copies. A current exclusion always wins. On a return visit the grid leaves out photos already confirmed with the same revision.
   The Mac keeps unticked items by library, album, media type and item ID in a local review file beside the library history. Edits and restoring the same album preserve omissions. Connecting for the first time carries local choices to that album. Review leaves unticked items visible and dimmed. A click restores a tick. Family search skips omitted items. If the file cannot be decoded, the app sets it aside and asks you to review the newly ticked selection. A file access error blocks preview instead. A saved tick can never add an item excluded by the current rules. An unfinished batch uses its existing resume path. After an interruption check the confirmed count, reconnect to the same album if needed and choose **Resume**.

In **Rules**, match each included card to an existing member or choose **Not included** to remove its rule. **Keep out** in People excludes the whole photo. For an unmatched named card, **Create new member** starts unchecked. Check it to propose the library name and choose a group. Pets use the Pets group. Unnamed groups must be linked or skipped.

Preview lists undecided cards. Choose **Go to Rules** to resolve them individually or **Create all as new members** to mark the remaining named cards together. That action saves the selections locally. It leaves existing links, exclusions and chosen groups alone. **Check this album** can compare source IDs and dates before names are linked.

Review the names before **Send to album**. Creating members requires a compatible HTTPS address and one administrator sign-in. Cancel keeps your proposals without sending. The importer remembers completed links for the next import. Older history without an explicit choice never opts someone in.

**Check for changes** in Preview is a separate choice for mapped members on a compatible HTTPS album. Sign in as an administrator. A check sends library and photo IDs, revisions and chosen member IDs after rechecking the local rules. On a replacement Mac you can also compare exact file hashes. The app reads available copies locally and leaves unavailable originals in iCloud. No pictures are sent. The server may be unable to verify earlier exports.

Review one page at a time. Select the proposals you want and approve the displayed names and links together. History lists the album’s recent approvals, including those by other administrators. Match the approval code before confirming Undo. The photos stay in place. After an interrupted reply, retry the same approval or check History before trying again. Closing the sheet ends the private session. Use Send separately for new photos.

For photos the app checks the album, creates batches and uploads one file per request. With background import it hands each batch to the server and immediately sends the next. With older servers it waits and calls finish itself. The [import flow](../flows/import.md) describes what the album does with the files.

### Import a folder without people labels

1. Choose **Photo folder → Choose…** and select a folder with JPEG, HEIC, HEIF, PNG or WebP photos. Subfolders are included. Keep excluded pictures outside that folder. This mode ignores JSON, including Trash and archive markers. Use the Takeout option below for Google exports.
2. **Include photos without names** starts on in this mode. Review the counts. In Rules, tick **I checked this folder and its subfolders**. Connect to the album, review the preview and send. This path needs no Apple Photos access and no member mapping.
3. New photos wait privately for screening and identification on the server. An administrator can use **Sort imports** or confirm a suggestion in **Confirm people**. The app warns if automatic face processing is unavailable. Update an older album before sending unlabelled pictures. Reopening the same folder uses its own import history.

### Import a Google Photos Takeout folder

For photos with valid metadata but no names, switch on **Include photos without names**. This option works even when no person has been selected. Named photos still follow your rules. Missing or conflicting metadata cannot override an exclusion. For a plain collection with no Google metadata use the folder option above.

You can also read ZIPs directly. In **Library**, click **Choose…** beside **Google Photos Takeout**, choose the capture time zone, then **ZIP parts…**. Select every part from the same export at once. Confirm the selected count and last number against the download list before scanning. The app can spot a gap between numbered parts, but it cannot know whether another part follows the last file selected.

The reader checks the ZIP and ZIP64 directory and opens files in memory. An image and its JSON file can be in different parts if they share the same logical folder. Repeated, identical JSON files count once. For conflicting paths, check the extracted copies and preserve all exclusion labels. Keep the original ZIPs unchanged for resume. If an archive is damaged or a part changes, obtain a complete local copy and restart the scan.

If a ZIP has a Google Photos product at its root or directly under `Takeout`, only that product is read across the selected parts. For extracted parts, select the folder containing all the parts. The reader looks up to four levels down for Google Photos folders, including those in `Takeout`, `Takeout 2` and renamed parts. If an image and its JSON landed in different folders, choose the original ZIPs together or reunite the pair before scanning. A similarly named Drive folder cannot add pictures to a detected product.

For an extracted folder, follow these steps.

1. Request an export of Google Photos alone. Extract all the parts locally and keep each photo beside its original JSON sidecar. Make sure the files are available offline.
2. In **Library**, click **Choose…** beside **Google Photos Takeout**. Choose the time zone for pictures without a camera time, then **Extracted folder…**. This path uses no Google sign-in or Apple Photos permission. Camera times take priority. For a Google timestamp, the preview uses the chosen calendar day and the upload retains the chosen zone’s offset.
3. Review the labels, including pets and **Keep out**, and map included cards to album members. A new export can have a new history. Check exclusions again before sending. Trash is excluded. Archived photos are skipped by default, including for histories without an explicit choice. Turn on **Include archived Google Photos** in Preview to include them. A saved explicit choice is remembered. The count covers readable, non-Trash photos before other filters. A saved exclusion keeps the switch visible even at zero. This rebuilds the preview and clears the previous comparison. If a skipped image is marked archived, leaving archived photos out also pauses sending until that copy can be checked. Google favorite flags apply to local selection only.
4. In **Preview**, check the counts below. If a folder was skipped, restore access and scan again. You can still preview the readable pictures. Sending and local copies stay paused until the app can check every folder. If access or file details change after preview, scan again before sending.

| Preview count | Meaning |
|---|---|
| In Trash · excluded | Unique images with a Trash flag on any copy |
| Without names | Non-Trash images with no readable names |
| Unclear Google data | A copy has missing, ambiguous or invalid JSON. It cannot be selected automatically |
| Screenshots | Non-Trash images identified by filename |
| Invalid JSON files | Sidecars that could not be read or parsed, including oversized ones |
| Unreadable or oversized images | Skipped image files, including empty and offloaded files |
| Folders skipped | Inaccessible or offloaded subfolders. Their contents are unknown. This row appears only when needed |

These counts overlap. A byte-for-byte copy contributes its labels to the same picture. An exclusion on any copy wins. The app skips packages and symbolic links. An inaccessible export root stops the scan.

A skipped image may be a copy of any selected photo. The importer checks that image’s JSON even when its bytes are unavailable. In People, a name found only on a skipped file is marked **Skipped files only**. When the extra search is on, choose Person or Pet for every label on a skipped photo. With the search off, an untyped Include or No rule label alone does not block the rest. Keep out, including a linked name, still stops sending. A Trash or screenshot exclusion, or missing, unreadable or ambiguous metadata also stops it. Check access and the JSON files. For empty or oversized files, use a complete replacement export and scan again. The same check applies when resuming. Local copy manifests use the original capture instant when the export supplies it.

### Import a Takeout export again on a different computer

An ordinary preview checks what the album knows from this particular library. An empty local history says nothing about files uploaded from a different computer. If you have imported before, use **Check for changes** in Preview with a compatible HTTPS album and an administrator sign-in. Choose **Compare exact file hashes**. If the option is unavailable, the number of cross-computer repeats is unknown.

1. Complete every page of the exact comparison. It reads local files and sends hashes for comparison. No image bytes are uploaded during the check.
2. Review links and names separately. Even if you decline a proposed link, a matching file stays out of this send. Disputed files stay aside. **Still to check** counts unfinished comparisons.
3. Check **Unverified files to send** before sending. These files could still be repeats if the album has no exact match on record. A resized or edited copy can have a different hash. If you quit before Send, repeat the comparison when you return. With missing or incomplete checks, choose **Go back** to finish or explicitly **Send without checking**. This can resend unchecked photos. Known matches and disputes from the current check still stay out.
4. If the transfer stops, reopen the same export with the same time zone. The Mac saves the selected files’ local identifiers before the first transfer check. A restart cannot add other files to that send. Set aside the unfinished import to choose a different selection.

### Selection rules

`Policy.evaluate` decides one outcome per photo, in this order. The first rule that applies wins.

| Order | Outcome | Rule |
|---|---|---|
| 1 | paused | A card the rules use is missing from the People index, or the index could not be read. The whole run pauses. |
| 2 | hidden | The photo is hidden in Photos. |
| 3 | blocked | Any person or pet card on the photo is set to "Keep out". This blocks the whole photo, even when an included person is also in it. |
| 4 | no match or onlyAlone | Each selected member counts once across all their cards. A permitted pet adds one place at most. A lone "Only together" member is counted separately at either minimum. |
| 5 | skipped | The photo predates the start date or lacks a date when one is required, is a screenshot, is archived with **Include archived Google Photos** off, or fails the favorites filter. |
| 6 | held | `needsReview` is set. The real scan never sets this flag. Only the demo library does. |
| 7 | known | In a real import, selected revisions are checked against the album on this run. Only the demo simulates local matches. |
| 8 | ready | Everything else. |

Details:

- **Included people per photo** comes first in Rules. Choose **At least one** or **At least two**. History remembers your choice even when you turn **Include photos without names** on or off. For named photos, **At least two** requires two distinct selected members, including at most one permitted pet. If a repair leaves too few cards, the minimum stays at two.
- For photos without names, connect in Rules. If the album advertises `minimumMembers`, the app sends `minimumMembers: 2` when you choose **At least two**. These photos stay private in **Sort imports** until two different people are named or an administrator adds them. Pets do not count for this check. Older albums receive no new field and no unnamed photos with this rule. The app explains why. You can still import qualifying named photos or choose **At least one**.
- Unnamed faces never block and never count. A photo with an unnamed face is selected if the named rules pass. The preview shows how many selected photos contain unnamed faces.
- **My pets** starts on. Only selected pet cards count. Vision runs only with a separate opt-in for pictures without pet cards whose selection could change. Unknown results add nothing. A permitted pet alone qualifies only at minimum one.
- "Only together" needs another selected member or an allowed pet. If a label is missing, check up to 12 random skipped examples locally, correct the labels in Photos and refresh. Skipped examples stay on this computer.
- A different album gets its own choices. Check the rules again when switching destinations. Keep out remains in force. A restored generation requires fresh permission.
- These rules hold for this library only. Another person in the family who imports has a library and rules of their own, so tell them who should stay out.
- **Everything** applies the people and privacy rules across all dates. **Since a date** includes the selected day from local midnight and skips earlier and undated photos. The Mac still reads catalog metadata for People and exclusions. People, replacements and album mapping use the largest face in range, falling back to an older or undated example if needed. These crops stay on this Mac with network access off. The date still limits Preview matches, pet checks, export, receipt checks and sending. The separate optional library availability check still covers all visible stills.
- **When the chosen days have more photos than the preview selects,** the preview says how many stay out because of the people, and why: Photos on this Mac found nobody in them, somebody has no name there, or fewer of your people than the minimum are in them. It shows up to 12 of the newest. Each Mac looks for faces by itself, so a phone can be ahead. Name the people in Photos, go back to People and press **Refresh**.
- **To send new photos before Photos knows who is in them,** tick **Also send the photos without a name** in the preview. It is off at first, stands beside their number and the newest pictures, and works only with a first day under **Since a date**. The choice is kept with the rules for this album. The album looks for the family in them and treats them like [photos without names](../reference/http-api.md) from a folder: a photo that meets the minimum after recognition can join the album, the rest wait in **Sort imports**. Photos with a named person whom you did not include still stay out. **Keep out** cannot find anybody without a name, so look at the pictures first. An older album does not take them.
- **After an import that finished,** the next one begins at its day: Rules already shows **Since a date** with that day, included, and no end date. A line says why. Choose another day or **Everything** if older photos came to this Mac later, or if the line says that you allowed photos of more people since then. If Photos found names in older pictures since then, a line offers the matching ones of the 30 days before, with **Include them**. What you choose holds for this import. [How the app finds the day](../flows/import-again.md#where-the-next-import-begins).
- After connecting to an album with visible pictures and a usable newest day, a Mac with no receipts or pending batch offers a start day 30 calendar days earlier. You can accept it, pick another day or keep Everything. This overlap can catch recent additions. It can miss older pictures that have never been sent. A pending transfer keeps its date range.
- The "Skip screenshots" switch is on and cannot be turned off.
- Rules that have `skippedAlbum` and `rejected` flags exist in `Policy` and are tested by `Fixtures/Import-Cases.json`. The real scan never sets them.

### Matching cards to album members

After connecting, the app matches each included card to an album member of the same kind (person or pet). A match needs exactly one member whose name or alias equals the card name, ignoring case and spaces. Otherwise the person chooses a member in the picker "Album member". An unnamed group has no automatic match. A person can include an unnamed group and match it to a member by hand, using a face crop shown on screen. Crops stay on screen.

The picker groups members by family, relatives, friends and pets. Send stays disabled until every included card has a match and all cards mapped to the same member agree on the rule. Resolve conflicts in People.

### What it reads

| Source | What | Why |
|---|---|---|
| Google Photos Takeout folder | Image bytes, camera time, JSON names, capture time, coordinates and flags | Local selection, previews and upload of eligible photos |
| Photos library package, `database/Photos.sqlite`, read-only | People, pets, unnamed groups, which asset holds which face | Names of cards and the photos they are in |
| PhotoKit | For each visible still: local ID, creation date, edit date, location, favorite, screenshot flag, pixel size, adjustments flag | Selection rules and what is sent |
| PhotoKit thumbnails, network off | 160 pixel thumbnails and face crops | Shown on screen only |
| PhotoKit with Vision | 512 pixel preview, checked for dog or cat | Pet matching; the result stays in memory |
| PhotoKit full size | The current version's file bytes and type | Sending or local copies; network access only if "Allow iCloud downloads…" is on |
| Album over HTTPS | Name, members, upload limits and optional visible photo count and latest capture day | Matching, limits and a suggested start date |

The "Library check" reads only counts from the same database and, optionally, tests per photo whether the full-size file is on the Mac, with the network off and the data discarded.

### What it sends

Only to the album address the person entered, and only when the person presses "Send to album" (or "Check this album" for a smaller exchange).

| Request | Content |
|---|---|
| `GET /api/import/info` | Nothing |
| `GET /api/uploads/status` | Nothing |
| `POST /api/import/known` | Source, random library ID and up to 2,000 source IDs and revisions. Takeout uses a keyed digest of the image bytes and a fixed epoch revision. Apple uses a PhotoKit local ID and edit time |
| `POST /api/import/batches` | `source: apple-photos` or `source: google-takeout`, library ID and optional sender |
| `POST /api/uploads/batches/<batch>/files` | Image bytes, `X-Upload-Id`, generated `X-File-Name`, `X-Source-Id`, `X-Source-Rev`, optional `X-Pet-Found` and, when available, `X-Taken-At` and `X-Location` |
| `GET /api/uploads/batches/<batch>` | Polls older servers once a second. Retrieves individual receipts after background processing on newer servers |
| `POST /api/import/batches/<batch>/queue` | The finish choices and a private run key. The server acknowledges how many files it accepted |
| `POST /api/import/runs/status` | The private key with an optional batch to recover its receipt or a final count to seal the upload |
| `POST /api/import/batches/<batch>/finish` | Older servers only. For each received file: `id`, album member IDs, `pet`, optional `petFound` |

The file is the current full-size version. It keeps its embedded metadata. The album reads time and place from the file first and uses the headers only where the file has none. The app warns when the address starts with `http:`: files and locations then travel unencrypted.

The ordinary file transfer omits the following data.

- raw Photos card IDs or unselected names. Creating members sends the proposed names after an administrator signs in.
- inclusion rules, exclusions, minimum and date filters.
- face crops. The separate optional verification flow can send named positions.
- library and file paths.
- animal confidence scores and search previews.

A photo that the app does not select is never sent. The pet check reads a small preview only when a pet could change the result, and the optional iCloud check reads each visible still without keeping it.

The app contacts one origin only. Rules for the address (`AlbumAddress`): `https` with any host, or `http` only with a private IPv4 literal (10.x, 127.x, 172.16 to 172.31, 192.168) or loopback; no path, query, user or fragment; redirects are refused; no cookies; no cache.

### What it remembers on the Mac

Google exports use `~/Library/Application Support/OurDays/takeout-<hash>.json`. For ZIPs the first part in filename order identifies the history file. Each history file contains a private random key for local image and label identifiers, the chosen time zone, selection rules and transfer progress. Keep it private. The key stays on the Mac. To resume an unfinished transfer, use the same export and time zone or set the unfinished batch aside.

Apple Photos uses one JSON file per library at `~/Library/Application Support/OurDays/<hash>.json` (folder mode 0700, file mode 0600). The file name is a hash of the library package's volume, file number and creation time. It holds:

- `library`: the random UUID that identifies this library to the album;
- `address`: the album address;
- `policy`: rules by card ID, member matches by card ID, minimum, start date, pets, favorites and the optional `skipArchived` switch (missing or true skips archived photos).
- `pending`: the batch in progress (batch ID, items with local ID, edit time, member IDs and pet flag, which were received, skipped, unavailable);
- `receipts`: for each photo's local ID, the edit time and a result of `confirmed`, `waiting` or `failed`.

The optional `includedCards` field remembers local display labels of included cards to help repair a later change. Excluded names and face crops are never written to that field. Older histories with IDs alone still load. The file is written when connecting to an album, when pressing "Preview", before bytes are sent and during sending (after the first file, every 16th file and after each skipped file). The sidebar says "Rules and import history stay on this Mac."

"Start over" clears the window but does not delete this file. Choosing the same library again reloads it. The app stores rules, member matches, local included-card labels and receipts by album ID. Moving the album keeps those matches. A replacement album or restored generation needs a fresh check. A pending batch can resume only on the same album generation. For older albums without identity fields, an address change requires checking the mapping again. Local receipts never remove an eligible file from the server check.

The app also saves, only when the person presses "Save numbers…", a JSON file `OurDays-Check.json` with counts from the Library check.

### Send now and check later

A server advertising `backgroundImport` accepts one selection in several batches. Leave the app open while it sends files. Once the server acknowledges the whole transfer, the app says **Upload complete. You can close Our Days.** The server finishes the checks and places eligible photos even if the Mac is asleep. Check the separate skipped and failed counts. Photos unavailable on the Mac were never transferred.

The first estimate covers image checks. On albums with `processingProgress`, the Mac then follows organization for this transfer, including people, similar photos and event covers. A second estimate appears once each remaining stage has a measured speed. Other jobs can change this estimate. Older servers finish reporting after placement. **Stop watching** only closes the progress view. It cannot recall approved batches. Leave the app running for the final counts and a Dock alert if it is in the background. Choose **Notify me when done while the app is open** for an optional local macOS notification. The notification omits counts, names and the address. It requires permission and a running app. After quitting, use **Check last import** on the start screen on the same Mac, or look in **Admin → Activity log → Imports** on the album. No external notification service is used.

The private history holds the run key, submitted revisions and batch handles until the Mac reconciles receipts. A private `.last-delivery` file points to the most recent checkpoint. Checking status uses the saved destination and verifies album identity before sending the key. It opens no photo files. Choosing **Set aside** forgets the local checkpoint, not the work the server already accepted.

### Pause and resume

- "Stop" on the result screen cancels the work. The checkpoint is already on disk. The app shows "Import stopped" and the button "Resume". The same applies if a connection problem persists after retries: the message appears and "Resume" is offered.
- Quitting the app mid-send has the same effect. The next run shows "Resume import" instead of "Send to album" on the Preview step when a pending batch exists.
- Resume checks the destination, limits, People index and current Preview. Photos may change after Preview, because new photos arrive and faces are found all the time. **Send** and **Resume** therefore read the library again and send what was approved and is still there (`ApprovedPhotos`). New photos wait for the next import. Photos that were deleted, hidden or are kept out by the rules by now are left out and counted. A photo or video that is edited while the import runs waits for the next one and does not stop the rest. Only when somebody of the rules was renamed, merged or removed does nothing more go: **Read Photos again** then opens People with what changed. **Back to the preview** keeps everything that was chosen. An export that changed still stops the import. Unchanged items use the saved upload IDs even if the order changes. Removed, edited or newly excluded items stay out of the old batch. A selected edit goes through the normal check in a new batch.
- If the selection changed, the app checks server receipts, including any lost acknowledgements. If the server already received a dropped item, the app reports the count and leaves that entire batch unfinished. It checks the current selection again in a fresh batch. An eligible file may be transferred again. A new exclusion cannot recall files already sent.
- “Set aside this import…” is available even when no photo qualifies. Confirm to clear only the unfinished checkpoint on this Mac. The library key, earlier receipts, address and settings stay. No files are sent or removed. Ask the administrator to check any earlier server copies.
- Completed batches stay in the album and may be visible to the family at once. Stop cannot undo them.
- With an older server, the first bar counts photos with a final result for this run, including skips. The second shows sending, then how many received files the album has checked in this batch. A received file may still be under review.
- On that earlier protocol, checks can take longer than 10 minutes. The app offers Resume if the count of checked photos has not advanced for 10 minutes. Reconnecting and switching between queued and processing do not restart the timer.

### Local copies

"Local copies…" (in the demo "Run simulation") asks for a destination folder, then creates a new folder `OurDays-<UUID>` inside it with mode 0700. It refuses a destination inside a `.photoslibrary`. Each selected photo is written as `000001.<ext>` with its current bytes. A `manifest.json` lists, for each file, the local ID, capture time, edit time, location, pixel size, type and the names of the included cards. The manifest holds real names. No network request is made. Local copies create no import receipts, so a later send still offers the same photos.

## Its functions

Exact labels are in quotes.

| Function | Where | What it does |
|---|---|---|
| **Include archived Google Photos** | Takeout preview | Rechecks selection and switches off the extra pet search until you choose it again. Photos in Trash remain excluded even if archived |
| "Try the demo" | Library step | Loads the fictional library. No Photos access. The People step then has "Select sample family", and "Refresh" adds Taylor. The demo simulates holds and writes no files |
| "Allow access…" | Library step | Requests full Photos access, then loads the selected library’s history and People index |
| "Change…" or drop one library | Library step | Changes the suggested location. Reading starts when you choose to use or check the library |
| "Library check…" | Library step, or launch with `--library-check` | Uses the same library selection and access checks; shows counts as JSON text |
| "Check which photos need iCloud" | Library check sheet | Tests each visible still locally without network and discards the data. "Stop" cancels |
| "Save numbers…" | Library check sheet | Saves `OurDays-Check.json` |
| "Find a person", "Refresh" | People | Filters the list or rereads Photos. A missing card with a rule opens **Review saved choices** |
| "Include" / "Only together" / "No rule" / "Keep out" | People, per card | Sets the rule. For unnamed groups the neutral option reads "Nobody we need" |
| "Review largest unnamed groups", "Show 20 more", "Hide unnamed groups" | People | Lists unnamed groups with face crops, largest first, 20 at a time |
| Count line | People | "N included", "N kept out", "N matching photos" |
| "I checked this folder and its subfolders" | Rules, only for a plain folder | Required tick for photos. A folder has no people, so nobody can be kept out by name. "Preview" stays grey without it, and the line beside it says so |
| "Included people per photo" | Rules | "At least one" or "At least two" |
| "Everything", "Since a date", "Taken on or after" | Rules (outside the demo) | Choose all dates or an inclusive start day |
| "Selected by year" | Preview | Counts the current local selection by year, with undated photos grouped separately. Sending and album checks can reduce the number added |
| "Skip screenshots" | Rules | Always on |
| **My pets** | People and Rules | Use selected named pets directly. On by default |
| **Also look for other dogs and cats** | Rules | Show the number of eligible previews and search on the Mac during Preview. Off by default |
| "Only include favorites" | Rules | Favorites only |
| "Allow iCloud downloads for the optional search, local copies and sending" | Rules (not in the demo) | Allows network access for those reads. Off by default. If off, photos not on the Mac are skipped and counted |
| "Home album address", "Connect" / "Refresh", "Album member" picker | Rules, "Family album · optional" ("Family album" with **Videos only**) | Connects, then matches cards to members |
| "Press Connect to go on." and similar | Rules footer, beside **Preview** | Says what is missing before videos can be previewed, and scrolls there |
| **Preview** | Rules footer | Saves choices and shows the named selection immediately. **Skip search** cancels the optional check |
| Preview counts | Preview | "Photos scanned", "Selected by a named pet alone", "Extra pet matches for admin review", "Pet previews unavailable", "Blocked by Keep out", "Too few included people", "Other filters" |
| "Check this album" / "Stop checking" | Preview | Sends only the library ID and, per photo, ID and edit time to `/api/import/known`. Shows how many selected photos the album already knows from this library. Sends no pictures |
| Review grid | Preview | Scroll, resize, open a larger picture and tick items. Changes apply to the album selection and local photo copies. |
| "Send to album" / "Resume import" | Preview | Starts or resumes the transfer. Disabled while the album check runs, when the rules select nothing, or while an included card has no member. The send itself also refuses unless the Privacy answer is "No" |
| "Local copies…" / "Run simulation" | Preview | Writes local copies |
| Result rows | Album import | "Added", "Already handled by the album", "Waiting for a parent's look", "Only in iCloud", "Failed", what changed in Photos meanwhile, what is no longer there, and a message line |
| "Open album" | After sending | Opens the album address in the browser |
| "Back to the preview" | After a stop | Opens the preview again with the same choices |
| "Read Photos again" | After a stop, when somebody of the rules changed in Photos | Reads the library and opens People |
| "Resume" | After a stop | Resumes the transfer |
| "Stop" | During preparation or transfer | Cancels |
| "Show folder in Finder" | After local copies | Opens the folder |
| "Back", "Start over" | Footer | Moves back one step; clears the window |
| `--demo` | Command line | Starts in the demo |
| `--verify-demo` (debug builds) | Command line | Scripted demo run that exits with a status |

The import wizard follows the Mac’s light or dark appearance. When Ukrainian is the first preferred language, its steps, selection rules, demo controls, preview and local copy summary appear in Ukrainian. An existing library name, a path and the stored import rules keep their original values.

What the result numbers mean:

| Row | Meaning |
|---|---|
| Added | In the album now, including a frame placed behind a photo it repeats |
| Already handled by the album | The album had the picture, or a parent deleted it for good, or this library had already sent it |
| Waiting for a parent's look | Held on the admin page. See [review inbox](../flows/review-inbox.md) |
| Only in iCloud | The file is not on this Mac and downloads were off. Not recorded, offered again next time |
| Changed in Photos meanwhile | Edited while the import ran. Not recorded, offered again next time |
| No longer in Photos, or kept out by your rules now | Approved in the preview, but deleted, hidden or excluded before it was sent |
| Failed | Unreadable, over the size limit, a format the album cannot store, or no capture date anywhere. Recorded as failed, so a later run sends it again |

A photo without a name in the library whose file has no date goes to a new album with `X-File-Time` instead of `X-Taken-At`: Photos then knows only when it was saved. It waits in **Sort imports** for its day.

A photo that has no capture date in its file and none from Photos fails at the album. See [Import](../flows/import.md#checks-the-album-runs-on-each-file).

## How it connects to other parts

- The [album service](album-service.md) answers `/api/import/*` and `/api/uploads/*` and does the checks and event placement. See [http-api](../reference/http-api.md).
- The [admin page](admin-page.md) is where held photos are settled.
- The [Windows app](windows-app.md) speaks the same contract. Its source types differ.
- `scripts/check-weekend.sh`, `scripts/check-resume.py`, `scripts/check-connect.py` and `scripts/check-videos.py` build the Swift code and run it against a disposable album (see [scripts and demo](scripts-and-demo.md)).

## A connected computer

With Preview 6, an album offers codes to connect a computer (see the [family guide](../guides/connect-a-computer.md) and the [contract](../plans/preview-6-people-contract.md)). Without a code, every import still works as before.

What the person sees:

- **The code.** Under "Who is sending these photos?" in Rules stands one quiet line, "I have a code from the album". It is there only when the album takes codes. A click opens the field and says that the album also gets the name of this Mac. A wrong code is explained beside the field. After the right one the question about the sender is gone and the page says "Sending for Mia".
- **A new computer.** When the album knows a library of this person and this computer has no import of its own, the page asks once: "Is this the same photo library?" After "Yes" the import begins 30 days before the last day. "No" is kept in the history file, so the question does not come back.
- **Start.** For the library that Start shows, the page reads "Sending for Mia", up to which day the photos are in the album, and "Look for new photos". "Choose another library" leads to the page of everybody. This comes from the history file alone, without the Keychain, the network or the library.
- **Look for new photos** reads the library, opens the album and checks the selection before Preview. Open Preview during a family search to see the date range, new photos and videos and the Send button. People, Rules and the details are one click away. When nothing is new, one sentence says so. The number leaves out photos that this computer has handed over in their present version. All chosen photos are still offered to the album, which takes none twice.
- **Somebody new.** The app stops at People, with the new names on top, when the library has a named person who was not there at the last preview. It also stops there for a card that changed, for another album and before the first preview. Pets and groups without a name do not stop it. When a chosen person has no member in the album, it goes to Rules, where the choice is.
- **Nothing was sent.** When a connected computer cannot reach its album the safe way, a page says why. If the album does not answer: "Try again", "I have a new code", "Send without a name…" and a way to the address in Rules. If the computer was removed, or another album answers at the address, the field for a code is there at once. "Send without a name…" asks once more when the album's address has no HTTPS, because the photos then go through the home network without encryption. It never sends by itself: the preview comes first. After a way that worked, "Look for new photos" goes on where it stopped.
- iCloud downloads are allowed or not as at the last import. In an import without this button the choice starts as "off", as before.

What the history file keeps for this: the person's name and ID in the album, the IDs of the named cards that were seen (no names), the answer about the older library and the choice for iCloud.

How it works:

- `AlbumClient.connect` takes the 12 digits and the computer's name. It looks at the certificate of the encrypted port, proves that it knows the code, and keeps the key only after the album has proved the same.
- The key and the certificate's fingerprint are in the login Keychain, one entry for each album ("Our Days", service "OurDays album"). They are not in the history file, in a message or in a log.
- `AlbumClient.opened` and `saved` choose the way of an import. Without an entry in the Keychain nothing changes. With one, only the question for the album's details goes over the address that the person typed. All else goes over the encrypted port, or over HTTPS that the Mac trusts.
- The app remembers where it reached the album. Another album at such an address gets nothing until the person enters its code or decides to send without a name (`sendWithoutName`).
- After an import the app reports to the album which days it covered. With background import it does so as soon as everything is handed over, so the album moves the day itself after the app was closed. A report that does not get through waits in `<hash>.reports.json` beside the history file and goes with the next connection. It holds days, the library's random name and the album's names for people, no key and no file names.
- On a new computer `History.offers` lists the libraries that this one may continue. After a yes, `goOn` lets the next import begin 30 days before the kept day.
- The app never goes back to plain HTTP by itself. If the port does not answer, the certificate is another one, the key was taken back or the Keychain stays closed, it sends nothing and says why. After a taken key it waits for a new code or for the person's decision to send without a name.

### Photos without names

With Preview 6 ([issue 629](https://github.com/nixvvk/OurDays/issues/629)), a connected Mac can ask the album whether a photo without names shows the family (section 10 of the contract; see [Connect a computer](../guides/connect-a-computer.md#part-2-find-your-family-in-photos-without-names)).

What the person sees, in the preview of an import from Apple Photos:

- **The box "Also find my family in photos without names"** takes the place of "Also send the photos without a name" when the album knows somebody of this import. It is on for a later import and off for the first one, and stays as the person left it. An import counts as a later one as soon as this computer has handed over any photo, also when another photo did not get through and the day of the last import is therefore unknown. Before the album knows anybody there is only one sentence. Whoever had the old choice on keeps it until then; after that the new box is on and says so once. Without a code the old choice stays.
- **"In the chosen days" or "In the whole library"**, each with its number of photos that this computer has not sent yet. The whole library is never chosen by itself, and stays chosen, also without an import, until that search is finished.
- **The search runs in the preview.** "Send to album" works at any moment and takes what was found so far. The title counts everything that will be sent.
- **"Perhaps your family"** can be opened. A click shows a photo large, with the arrow keys for the next one and the space bar for "Belongs in the album". The circle on a tile ticks it too. Nothing is chosen there by itself. What the person chooses goes to Sort imports, all others stay on the Mac. The ticks stay after Rules, **Start over** and a stopped import (`SearchMemory.ticked`, then `Policy.found`).
- One line each for a busy album, the limit of a day, a broken face reader, an album that does not answer and photos that are only in iCloud.

How it works:


- **Which photos.** `Policy.lookable` takes the photos of the chosen days in which nobody has a name. Everything that stays out anyway, such as hidden photos and screenshots, is not asked about.
- **What leaves the Mac.** Apple Vision first drops photos without a face. For the others `SmallCopy` draws a new JPEG: upright, at most 1,600 pixels and 2 MB, without place, date, camera or any other detail of the file. The request adds only the day, and whether that day may be the one of saving.
- **iCloud.** Nothing is downloaded for a question, unless the person ticks **Also look at photos that are only in iCloud** (`SearchMemory.cloud`, off at first). The tick shows up when such photos were found. `CloudCopies` then asks Photos for a version of about 1,600 pixels, four at a time, and waits at most a minute for each. After eight failures one after the other it stops trying until the next search. Choosing **In the whole library** takes the tick away, because that can mean thousands of downloads. Photos that the search found are loaded in full at Send, also when the choice for iCloud in Rules is off. When Photos has only a smaller version on this Mac, the app takes it if its longer side has 1,000 pixels or more. Otherwise the photo is counted as not here and tried again at the next pass.
- **What is sent.** `Policy.found` holds the photos that were found or chosen. They pass the rules of the import like all others, only the day does not matter for them. What an import could not send goes with the next one, as long as the same people are chosen.
- **Where the next search goes on.** The history file keeps the day of the oldest photo of the chosen days without an answer (`SearchMemory`), and whether a search in the whole library is unfinished. Only the search goes back to it, not the import. A photo that three imports did not find on this Mac no longer holds that day back; "In the whole library" still finds it. A new computer begins without this day.
- **The answers** are in `<hash>.looks.jsonl` beside the history file (mode 0600), one line for each photo, written at once. So a pass can stop at any moment and goes on where it was. The file holds the ids of photos in this library, single words and the album's codes of people, no picture and no face print. A photo is asked about again when it was changed, when the choice of people changes, or when the album has learned somebody new and the answer could differ.
- **Waiting.** When the album is busy, the app waits as long as the album says. At the limit of a day it stops and names the time when it goes on. After three failures of the face reader in a row it stops until the next pass. A photo that was there at a failure is asked about once more, alone, and then not again until it changes.
- **Speed**, measured with drawn pictures of 12 megapixels on the development Mac: 20 ms (JPEG) or 42 ms (HEIC) to open a photo, 3 to 5 ms for Vision, 9 ms for the copy and about 85 ms for the album's answer. That is roughly 430 photos a minute when the album is on the same Mac. The drawings show no real faces, so real photos take longer, and a small home server is several times slower.

## Limits

- macOS 14 or newer. Apple Photos imports need full Photos access. The app is experimental and relies on a non-public Photos database layout. It recognises two layouts of the face tables and stops on any other layout instead of guessing.
- For Apple Photos, use the active System Photo Library. If up to 1% of visible stills are missing from the People index, the app leaves those photos out of every selection and shows the count on People and Preview. Refresh after Photos finishes indexing. More than 1% missing, no matching stills or no matching People cards stops the scan.
- For Apple photo imports the index must hold at least one named card or unnamed group, or the scan stops with "No named people found in visible still photos".
- Photo limits are 40 MB per file, 300 files per batch, JPEG, PNG, HEIC, HEIF or WebP. The app takes the limits from `GET /api/uploads/status`. A larger file or an unsupported format fails that photo with a message, not the whole run.
- The known check compares up to 2,000 source revisions per request.
- Network request timeout 60 seconds. After a lost connection, the app retries reads, file transfers and finishing a batch after 1, 2, 4 and 8 seconds. A temporary gateway error (408, 502, 503 or 504) during upload, polling or finish uses the same retry schedule. Before repeating a file transfer the app asks which files the album received. Creating a batch is never retried automatically. Stop cancels the wait.
- The optional search recognises a species. Someone else’s dog can match. Review extra matches privately in Admin under **Pet found by the app**. An older service without this hold cannot receive scan-only selections.
- The size of a library for the demo is 18,632 fictional photos.
- Sending a file again cannot by itself change names on existing photos. Exact matches can receive approved name updates through **Check for changes**. See [Import again](../flows/import-again.md).

## Where the code is

| Path | Names |
|---|---|
| `Sources/OurDays/OurDays.swift` | `OurDaysApp`, `ClassicWizardView`, `PersonRow`, `LocalThumbnail` |
| `Sources/OurDays/ReviewGrid.swift`, `LocalThumbnail.swift`, `ReviewChoices.swift`, `ReviewChecks.swift` | Preview, large viewer, local choices and regression checks |
| `Sources/OurDays/MediaPage.swift` | Guided media choices, check progress and cancellation |
| `Sources/OurDays/FamilyPage.swift`, `FamilyRow.swift`, `FamilyChoices.swift`, `FamilyPageChecks.swift` | Family groups, matches, approval and checks |
| `Sources/OurDays/ImportShell.swift`, `LibraryPage.swift`, `AlbumPage.swift` | `WizardView`, entry state, progress, source selection and connection |
| `Sources/OurDays/ImportEntryChecks.swift` | Repeated clicks, denied access, retry, code validation and Back |
| `Sources/OurDays/Wizard.swift` | `Wizard`, `Stage` |
| `Sources/OurDays/LibraryChoice.swift` | Suggested path, manual picker and drag and drop |
| `Sources/OurDays/Library.swift` | `SourceLibrary` (`scan`, `image`, `verify`, `prepare`), `Report` |
| `Sources/OurDays/AlbumConnection.swift` | `Wizard.connectAlbum`, `AlbumConnection` |
| `Sources/OurDays/ConnectedComputer.swift`, `Sources/AlbumCore/ConnectedPerson.swift` | The line for the code, "Is this the same photo library?", what the history keeps about a connected person |
| `Sources/OurDays/NotSent.swift` | "Nothing was sent" and its ways on |
| `Sources/OurDays/Returning.swift` | "Sending for …", `Wizard.lookForNew`, the short preview |
| `Sources/OurDays/Send.swift` | `Wizard.send`, `AlbumResult`, `previewText` |
| `Sources/OurDays/Availability.swift` | `Wizard.measureAvailability`, `SourceLibrary.availability` |
| `Sources/OurDays/Animals.swift` | `SourceLibrary.recognizePets` |
| `Sources/AlbumCore/Takeout*.swift` | ZIP and ZIP64 parts, local folder boundaries, JSON matching, keyed identifiers and capture times |
| `Sources/AlbumCore/Selection.swift` | `Person`, `Rule`, `Shot`, `Catalog`, `Policy`, `Plan`, `Outcome` |
| `Sources/AlbumCore/CardRepair.swift`, `Sources/OurDays/CardRepairView.swift` | Identify missing or changed choices and request explicit repairs |
| `Sources/OurDays/ImportDates.swift`, `Sources/AlbumCore/ImportDates.swift` | Date choices, suggested start and year totals |
| `Sources/AlbumCore/LastImport.swift`, `Sources/OurDays/LastImport.swift` | The day up to which photos and videos are in the album, and the range that the next import begins with |
| `Sources/AlbumCore/PeopleIndex.swift` | `PeopleIndex.read`, `memberPositions`, `ImportProblem` |
| `Sources/AlbumCore/Approved.swift` | `ApprovedPhotos`: what may still go when Photos changed after the preview |
| `Sources/OurDays/VideoCheck.swift` | The check of the videos on the preview page, with its bar |
| `Sources/AlbumCore/Transfer.swift` | `Transfer`, `ImportItem`, `PendingBatch`, `TransferProgress`, `AlbumClient.limits/create/send` |
| `Sources/AlbumCore/Finish.swift` | `Transfer.complete`, `poll` |
| `Sources/OurDays/VideoStep.swift` | What is missing before the preview: the line beside **Preview** and the place it scrolls to |
| `Sources/AlbumCore/VideoApps.swift`, `Sources/OurDays/VideoAppChoice.swift` | The app that a video came from, by the name of its file, and the ticks in the preview |
| `Sources/OurDays/VideoRules.swift`, `AppleVideos.swift` | Media choice, local PhotoKit inspection and current-version export |
| `Sources/AlbumCore/FileVideos.swift`, `VideoImport.swift` | File checks, video preview, checkpoints and transfer |
| `Sources/AlbumCore/Known.swift` | `AlbumClient.known`, `LibraryComparison` |
| `Sources/AlbumCore/History.swift` | `History`, `HistoryFile` |
| `Sources/AlbumCore/AlbumClient.swift` | `AlbumAddress`, `AlbumClient`, `AlbumInfo`, `Member`, `TransferError` |
| `Sources/AlbumCore/ConnectCode.swift`, `AlbumKeys.swift`, `ConnectedAlbum.swift` | Connect with a code, the key in the Keychain, and the encrypted way to the album (Preview 6, no screen yet) |
| `Sources/AlbumCore/LibraryDays.swift` | `AlbumLibrary`, reports of finished imports, a new computer (Preview 6, no screen yet) |
| `Sources/AlbumCore/FamilyLook.swift`, `LookList.swift`, `SmallCopy.swift`, `Sources/OurDays/LookReader.swift` | Photos without names: the question, the kept answers, the small copy and how a photo is read (Preview 6) |
| `Sources/OurDays/FamilySearch.swift`, `SearchWork.swift`, `Sources/AlbumCore/SearchMemory.swift` | The box in the preview, the search behind it and what the history keeps (Preview 6) |
| `Sources/AlbumCore/LocalCopies.swift` | `CurrentFile`, `Entry`, `LocalCopies` |
| `Sources/AlbumCore/LibraryCheck.swift` | `LibraryCheck` (see [Library check](../LibraryCheck.md)) |
| `Sources/AlbumCore/LinkedPositions.swift`, `Fingerprint.swift`, `Orientation.swift` | `LinkedPositionReview`, `PictureFingerprint`, `UprightPosition`. Not used by the sending path |

## Tests that cover it

`Sources/ImportChecks/LastImportChecks.swift` tests where the next import begins, with the table `Fixtures/LastImport.json` and with real history files. `LastImportRestart.swift` closes the app in the middle of photos and of videos. `ConnectChecks.swift` and `LibraryDaysChecks.swift` test codes, the encrypted way, reports and a new computer against invented albums, with `Fixtures/ImportConnect.json` and the part `computers` of `LastImport.json`. `LookChecks.swift` reads finished small copies and looks for details of the photo. `LookPassChecks.swift` tests a pass over photos without names: stop and go on, a busy album, the limit of a day, a broken picture and a broken reader. `Sources/ImportChecks/VideoAppChecks.swift` tests the choice by app: the names in `Fixtures/VideoApps.json` (the Windows app has the same table), the counts, the saved choice, and that nothing slips past it at Start. `Sources/ImportChecks/OldVideoChecks.swift` tests the old formats: a newer and an older album, unknown lengths, the time of a file, ZIP parts and the trash. `Sources/ImportChecks/VideoChecks.swift` generates a clip and tests Takeout, Live Photo pairs across ZIP parts, date limits, a lost reply, insufficient space, resuming from disk and a private receipt. `WizardChecks` exercises the video-only path without a Photos library.

| Check | How to run | Covers |
|---|---|---|
| `ImportChecks` | `swift run ImportChecks` | Name changes on direct HTTPS, exact local matches, exclusions, retry, history, Undo and zero image requests. Takeout fixture, replacement Mac, interrupted repeat transfer, split and damaged archives, changed ZIP parts, scope of mixed exports, locked subfolder, date and zone, file changes and exact-copy vetoes. The rule table in `Fixtures/Import-Cases.json`, demo and refresh, two People index layouts and an unknown layout, byte identity of local copies, destination safety, face position and fingerprint helpers |
| `WeekendChecks` | `bash scripts/check-weekend.sh`, with `--service` for the real album | Sending a fictional weekend: library IDs, exclusions, pets, members, dates, locations, batch limit, repeat run |
| `VideoJourney` | `album/.venv/bin/python scripts/check-videos.py` | Photos and videos of an invented Takeout to a real album: stop and resume, repeat, a smaller copy and an AVI from a second library |
| `ResumeChecks` | `python3 scripts/check-resume.py` | Interrupting a 1,001 file transfer, resuming, and replaying |
| `ConnectJourney` | `album/.venv/bin/python -B scripts/check-connect.py` | A computer with a code and a real album: every photo over the encrypted port and for the right person, no way back to plain HTTP, another certificate, a removed computer, the day after the app was closed, a new computer, small copies of photos without names, and the same calls as Preview 5 without a code |
| Wizard checks | `swift run -Xswiftc -DWIZARD_CHECKS OurDays` | Photos without names: when the box is there, what it sends, a search that breaks off, the whole library and where the next search goes on. A connected person: nobody new leads to Preview, somebody new to People, nothing new to one sentence, and without a code one line more. New, missing and kept-out people after a refresh, the first day of the next import in Rules, Preview, connecting for videos only with saved people rules, saved archive switch, partial checks, immediate Stop and Resume after a failed drive check with synthetic files |
| Demo run | `swift run OurDays --verify-demo` (debug build) | Wizard steps in the demo |
| `album/test_import.py`, `demo/test_reconnect.py` | `python3 -m unittest` in `album/` and `demo/` | The album side of every request above |
