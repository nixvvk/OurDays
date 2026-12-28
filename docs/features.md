---
title: Function catalogue
summary: Every function of the product on one page, who uses it, where it is, and which page and route explain it.
type: overview
audience: [family, developer, agent]
sources: [album/hosting/shared_edits.py, album/hosting/uploads.py, album/dist/app.js, album/dist/admin.js, album/dist/upload.js, album/dist/tv.js, Sources/OurDays/Wizard.swift, windows/Desktop/MainWindow.xaml.cs]
verified: a12f1f11
---

# Function catalogue

Look here first to find out whether the product does something and where. "Parent" means a signed-in administrator. "Anyone" means anyone on the home network. "Album" means the service does it by itself.

Functions that are missing are in [known gaps](overview.md#known-gaps).

## Choose and send photos

| Function | Who | Where | Explained in | Route |
| --- | --- | --- | --- | --- |
| Try the app with a made-up library | Sender | Mac app | [Mac app](parts/mac-app.md) | none |
| Count a library without exporting photos | Sender | Mac app, "Library check…" | [Library check](LibraryCheck.md) | none |
| Read Apple Photos or a Google Photos Takeout export (folder or ZIP parts) | Sender | Mac app | [Mac app](parts/mac-app.md), [Google Takeout](guides/google-takeout.md) | none |
| Read a Google Photos Takeout export (folder or ZIP parts) or a folder | Sender | Windows app | [Windows app](parts/windows-app.md), [Google Takeout](guides/google-takeout.md) | none |
| Include, keep out, or include a person only together with others | Sender | Both apps | [First import](flows/import.md) | none |
| Review unnamed faces before sending | Sender | Mac app | [Mac app](parts/mac-app.md) | none |
| Include photos with a dog or cat | Sender | Mac app | [Mac app](parts/mac-app.md) | none |
| Choose a start date | Sender | Both apps | [Importing again](flows/import-again.md) | none |
| Filter to favourites only | Sender | Mac app | [Mac app](parts/mac-app.md) | none |
| Tag photos, set a missing date or time zone, or mark scans of old photos | Sender | Windows app | [Windows app](parts/windows-app.md) | none |
| Record who is sending an import (visible to administrators only) | Sender | Both apps | [Admin page](parts/admin-page.md) | `POST /api/import/batches` |
| Match library names to album members | Sender | Both apps | [First import](flows/import.md) | `GET /api/import/info` |
| See which photos the album already has | Sender | Both apps, "Check this album" | [Importing again](flows/import-again.md) | `POST /api/import/known` |
| Add missing names or links to already-imported photos | Parent | Both apps, "Check for changes" | [Importing again](flows/import-again.md) | `POST /api/admin/import/update/preview` |
| Send, stop and resume | Sender | Both apps | [First import](flows/import.md) | `POST /api/import/batches` |
| Connect a Mac or Windows computer with a 12-digit code over an encrypted port, remember who sends and where they left off, and disconnect or restore it | Parent / Sender | Admin → "Family" → "Computers that send photos", Both apps | [Connect a computer](guides/connect-a-computer.md) | `POST /api/admin/import/codes`, `POST /api/import/connect`, `POST /api/import/history` |
| Find family in photos without names before sending (Apple Photos on a connected Mac; small copies never kept; unsure photos wait in "Perhaps your family") | Sender | Mac app, "Also find my family in photos without names" | [Connect a computer](guides/connect-a-computer.md) | `POST /api/import/look` |
| Choose photos only, videos only, or photos and videos | Sender | Both apps, "What to import" | [Videos in the album](guides/videos.md), [Mac app](parts/mac-app.md#import-videos), [Windows app](parts/windows-app.md#videos) | none |
| Send videos (MOV, MP4, M4V, plus old formats 3GP, AVI, WMV, MPEG, MTS, DV, MKV, WebM when supported by FFmpeg), leave out WhatsApp videos by file name, pause and resume one at a time (on Windows, people rules apply only to labelled Takeout videos; unlabelled videos wait in "Videos to check") | Sender | Both apps | [Videos in the album](guides/videos.md) | `POST /api/import/batches` |
| Make private copies instead of sending | Sender | Mac app, "Local copies…" | [Mac app](parts/mac-app.md) | none |
| Add photos in a browser | Anyone | `/upload.html` | [First import](flows/import.md) | `POST /api/uploads/batches` |
| Add a folder with an assistant's help | Assistant | `agent_upload.py` | [Commands](reference/commands.md) | `POST /api/uploads/batches` |

## Check what arrives

| Function | Who | Where | Explained in | Route |
| --- | --- | --- | --- | --- |
| Recognise the same file or the same picture | Album | Service | [Importing again](flows/import-again.md) | during upload |
| Set aside a saved copy of a photo the album has | Album | Service | [First import](flows/import.md) | on finishing an import |
| Hold documents and screenshots | Album | Service | [First import](flows/import.md) | during upload |
| Hold private pictures | Album, optional | Worker | [Privacy check](parts/privacy-check.md) | during upload |
| Keep deleted photos out of later imports | Album | Service | [Hide, restore and delete](flows/hide-restore-delete.md) | during upload |
| Sort waiting photos, one by one or in groups | Parent | "Overview" → "Sort imports" | [Review the inbox](flows/review-inbox.md) | `GET /api/admin/held` |
| Hold dateless photos with a guessed saved day ("Date is a guess") and add ready ones in one click ("Accept guessed dates", with Undo) | Parent | "Overview" → "Sort imports" | [Admin page](parts/admin-page.md#sort-imports-admin-held) | `POST /api/admin/held/add-many`, `POST /api/admin/held/undo` |
| Review photos and videos the album added by itself after learning from library names, and send any wrong one back | Parent | "Overview" → "Sort imports" → "Photos and videos the album added by itself" | [People](flows/people.md) | `GET /api/admin/people/auto-name/added`, `POST /api/admin/people/auto-name/back` |
| Keep original video, make an MP4 copy for watching (with deinterlacing for tape/DVD formats) and pick a poster | Album | Service (needs FFmpeg) | [Videos in the album](guides/videos.md) | during upload |
| Check still pictures from a video before showing it | Album | Worker | [Videos in the album](guides/videos.md) | during upload |
| Review held, undated, unnamed or "At least two" videos, allow or set aside | Parent | "Overview" → "Sort imports" → "Videos to check" | [Videos in the album](guides/videos.md), [Admin page](parts/admin-page.md#sort-imports-admin-held) | `GET /api/admin/held` |
| Free the space of set-aside photos and videos, or put them back | Parent | "Photo tools" → "Hidden photos and videos" | [Admin page](parts/admin-page.md#set-aside-in-sort-imports) | `GET /api/admin/aside` |
| Decide about flagged photos already in the album | Parent | "Recognition" → "Privacy check" | [Review the inbox](flows/review-inbox.md) | `GET /api/admin/review` |

## Arrange the album

| Function | Who | Where | Explained in | Route |
| --- | --- | --- | --- | --- |
| Form events, week groups and trips | Album | Service | [Events and trips](flows/events-and-trips.md) | on finishing an import |
| Add a late photo to its event | Album | Service | [Events and trips](flows/events-and-trips.md) | on finishing an import |
| Title a new event with its place and days | Album | Service | [Events and trips](flows/events-and-trips.md) | on finishing an import |
| Change title, place and description | Administrator (signed in) | Event window | [Album pages](parts/album-pages.md) | `POST /api/admin/events/<id>` |
| Merge events, move photos between events | Assistant | Service | [Events and trips](flows/events-and-trips.md) | `POST /api/uploads/events/<id>/merge` |
| Choose an event cover | Parent | "Events & trips" → "Event covers" | [Admin page](parts/admin-page.md) | `POST /api/admin/event-covers` |
| Keep a photo shoot as one separate event | Parent | "Photo shoot" on the upload page, "This is a photo shoot" in the event window | [Events and trips](flows/events-and-trips.md) | `POST /api/uploads/batches` with `kind: shoot` |
| Fix photo or event dates (exact, year-only, or unknown) | Parent | "Photo tools" → "Fix dates" | [Admin page](parts/admin-page.md) | `POST /api/admin/dates/preview` |
| Set home places, grouping distances, and join short everyday home events into week groups with preview and Undo | Parent or assistant | "Events & trips" → "Homes and trips" or settings file | [Events and trips](flows/events-and-trips.md) | `POST /api/admin/homes/preview` |
| Put a plain repeat behind the photo it repeats | Album | Service | [Series](flows/series.md) | on finishing an import |
| Fold near-identical photos behind the sharpest | Parent starts it | "Group similar photos" | [Series](flows/series.md) | `POST /api/admin/stacks/compact` |
| Decide about doubtful similar photos | Parent | "Review groups" | [Series](flows/series.md) | `GET /api/admin/series/wider` |
| Change the shown photo of a group | Parent | "Groups and covers" | [Series](flows/series.md) | `POST /api/admin/stacks/cover` |

## Train the album

| Function | Who | Where | Explained in | Route |
| --- | --- | --- | --- | --- |
| See post-import processing status and module cards | Parent | "Recognition" → "Training" | [Training](flows/training.md) | `GET /api/admin/training` |
| Answer short rounds for documents, privacy or five-width series | Parent | "Recognition" → "Training" | [Training](flows/training.md), [Series](flows/series.md) | `GET /api/admin/training/<module>/round`, `POST /api/admin/training/<module>/answer` |
| Verify a filter and switch auto-hide on or off per filter | Parent | "Recognition" → "Training" | [Training](flows/training.md), [Privacy check](parts/privacy-check.md) | `POST /api/admin/training/<module>/audit`, `POST /api/admin/training/<module>/toggle` |
| Review and return photos held by an automatic filter | Parent | "Recognition" → "Training" → "Hidden by filter" | [Training](flows/training.md), [Hide, restore and delete](flows/hide-restore-delete.md) | `GET /api/admin/training/hidden`, `POST /api/admin/training/hidden/return` |
| Undo an automatic training run or restore an earlier rule version | Parent | "Recognition" → "Training" → "Run history" | [Series](flows/series.md), [Training](flows/training.md) | `GET /api/admin/training/<module>/runs`, `POST /api/admin/training/<module>/runs/<id>/undo`, `POST /api/admin/training/<module>/restore` |
| Review recurring unnamed faces and name only selected examples | Parent | "Recognition" → "Training" → "Other faces" | [People](flows/people.md), [Training](flows/training.md) | `GET /api/admin/people/other-faces`, `POST /api/admin/people/other-faces/decide` |
| Run the accuracy test (100 photos or more) and opt in to automatic names per person. Videos have a test of their own | Parent | "Recognition" → "Training" → "Automatic naming" | [People](flows/people.md), [Training](flows/training.md) | `GET /api/admin/people/auto-name`, `POST /api/admin/people/auto-name/audit`, `POST /api/admin/people/auto-name/toggle` |
| Forget learned faces for a person without changing library labels (and reconcile on restore) | Parent | "Recognition" → "Training" → "Automatic naming" | [People](flows/people.md), [Training](flows/training.md) | `GET /api/admin/people/auto-name/forget`, `POST /api/admin/people/auto-name/forget`, `POST /api/admin/people/auto-name/recover` |
| Teach event cover preferences in short rounds (automatic pass runs when a round closes or on restore) | Parent | "Recognition" → "Training" → Event covers | [Training](flows/training.md) | `GET /api/admin/training/covers/round`, `POST /api/admin/training/covers/answer`, `POST /api/admin/training/covers/more` |

## People

| Function | Who | Where | Explained in | Route |
| --- | --- | --- | --- | --- |
| Take names from the sender's library | Album | Service | [People](flows/people.md) | on finishing an import |
| Teach and check video faces separately for each person | Parent | "Recognition" → "People" → Teach and Results | [Video tracks](parts/recognition.md#video-tracks) | `GET` and `POST /api/admin/people/videos` |
| Name faces in videos, review video face suggestions (questions, not names), put strangers aside, or add named videos | Parent | "Recognition" → "People" → "Faces in videos" | [Videos in the album](guides/videos.md), [Admin page](parts/admin-page.md) | `GET` and `POST /api/admin/people/videos` |
| Suggest names for faces in groups | Album, optional | Worker | [People recognition](parts/recognition.md) | `GET /api/admin/people` |
| Confirm, reject or postpone a suggestion | Parent | "Confirm people" | [People](flows/people.md) | `POST /api/admin/people/decide` |
| Name a recurring unknown face | Parent | "Find a relative" | [People](flows/people.md) | `GET /api/admin/people` |
| Check accuracy on a random sample | Parent | "Face checks" | [People](flows/people.md) | `GET /api/admin/people` |
| Add a person to the family while naming faces | Parent | "Find a relative" | [People](flows/people.md) | `POST /api/admin/people/relative` |
| Keep the family list, member groups (`family`, `relatives`, `friends`, `pets`) and birthdays | Parent | "Family" | [Admin page](parts/admin-page.md), [Settings](reference/settings.md) | `POST /api/admin/members` |

## Look and share

| Function | Who | Where | Explained in | Route |
| --- | --- | --- | --- | --- |
| Browse by year, month and Old photos (unknown year) | Anyone | Album page | [Watch and share](flows/watch-and-share.md) | `GET /api/library/year/<yyyy>` |
| Filter by kind, place, people, favourites | Anyone | Album page | [Album pages](parts/album-pages.md) | none, in the page |
| Search in a year | Anyone | Album page | [Album pages](parts/album-pages.md) | none, in the page |
| See places on a map | Anyone | "Places" | [Album pages](parts/album-pages.md) | none, in the page |
| View a photo, step through a series | Anyone | Viewer | [Album pages](parts/album-pages.md) | `GET /api/upload-media/<id>/<size>` |
| Play a video | Anyone | Viewer, TV | [Album pages](parts/album-pages.md#videos), [Videos in the album](guides/videos.md) | `GET /api/upload-media/<id>/play` |
| Include short video clips in highlights (and export highlight videos) | Parent / Anyone | "Highlights" / Album & TV | [Admin page](parts/admin-page.md), [Album pages](parts/album-pages.md#highlights) | several |
| Mark a favourite | Anyone | Viewer | [Watch and share](flows/watch-and-share.md) | `POST /api/favourites` |
| Download photos (and videos on request) | Anyone | Event, favourites, viewer | [Watch and share](flows/watch-and-share.md), [Album pages](parts/album-pages.md) | `POST /api/download` |
| Switch between English and Ukrainian | Anyone | Every page | [Album pages](parts/album-pages.md) | none, in the page |
| Browse and play on a TV | Anyone | `/tv.html` | [TV](parts/tv.md) | `GET /api/library` |
| Open the album from the TV's home screen | Anyone | Samsung launcher | [TV](parts/tv.md) | none |

## Remove and bring back

| Function | Who | Where | Explained in | Route |
| --- | --- | --- | --- | --- |
| Hide a photo, remove an event | Administrator (signed in) | Event window, "Edit" | [Hide, restore and delete](flows/hide-restore-delete.md) | `POST /api/admin/events/<id>` |
| See and return hidden photos | Parent | "Photo tools" → "Hidden photos and videos" | [Hide, restore and delete](flows/hide-restore-delete.md) | `GET /api/admin/hidden` |
| Return a removed event | Parent | "Events & trips" → "Removed events" | [Hide, restore and delete](flows/hide-restore-delete.md) | `POST /api/admin/restore-removed-event` |
| Delete an uploaded photo or video for good (set-aside videos are deleted after 30 days) | Parent | "Photo tools" → "Hidden photos and videos", "Overview" → "Sort imports" → "Videos to check" | [Hide, restore and delete](flows/hide-restore-delete.md), [Videos in the album](guides/videos.md) | `POST /api/admin/delete` |
| Hide or undo an import's own photos | Parent | "Settings" → "Activity log" → Imports | [Admin page](parts/admin-page.md) | `GET /api/admin/imports` |
| Take back the last step | Parent | Next to the step | [Admin page](parts/admin-page.md) | several |

## Run and protect

| Function | Who | Where | Explained in | Route |
| --- | --- | --- | --- | --- |
| Try a made-up album | Anyone | `scripts/try-demo.py` | [Set up](flows/setup.md) | none |
| Start a family's album (or install automatic startup) | Parent or assistant | `home_album.py` / `scripts/album-service.py` | [Set up](flows/setup.md), [Start automatically](Home-service.md) | none |
| Run the album in Docker (includes FFmpeg and Tesseract) | Parent or assistant | `docker compose up -d` | [Our Days in Docker](guides/docker.md) | none |
| Serve over HTTPS and trust it on a device | Parent | `home_album.py --https` | [Set up](flows/setup.md) | `GET /api/tls/ca` |
| Check an installation or readiness checklist | Parent or assistant | `scripts/check-install.py` / "Settings" → "Album settings" ("Is everything ready?") | [Commands](reference/commands.md), [Admin page](parts/admin-page.md) | `GET /api/health`, `GET /api/admin/ready` |
| Manage administrators | Parent | "Settings" → "Administrators" | [Admin page](parts/admin-page.md) | `GET /api/admin/accounts` |
| Change name, caption and design (Light, Dark, Christmas) | Parent | "Settings" → "Album settings" | [Settings](reference/settings.md) | `POST /api/admin/settings` |
| Copy the album (photos, finished videos and database) to another disk every day | Album | "Settings" → "Backup" | [Backup and restore](flows/backup-and-restore.md), [Videos in the album](guides/videos.md) | `POST /api/admin/backup` |
| Rehearse a restore from a backup | Assistant | `restore_check.py` | [Backup and restore](flows/backup-and-restore.md) | none |
| Restore a backup into a new album | Parent or assistant | `home_album.py --restore`, `album-service.py install --restore` | [Backup and restore](flows/backup-and-restore.md#restore-for-real) | none |
| See what was done and when | Parent | "Settings" → "Activity log" | [Admin page](parts/admin-page.md) | `GET /api/admin/hidden` |
| Say how it went, or copy a report without family details | Parent | "Overview" → "How did it go?" or "Copy a report" | [Talk to us](guides/talk-to-us.md) | `GET`, `POST /api/admin/tell-us` |
| Report a problem without family details | Parent or assistant | `scripts/support-report.py` | [Commands](reference/commands.md) | none |
