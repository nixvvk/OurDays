---
title: Function catalogue
summary: Every function of the product on one page, who uses it, where it is, and which page and route explain it.
type: overview
audience: [family, developer, agent]
sources: [album/hosting/shared_edits.py, album/hosting/uploads.py, album/dist/app.js, album/dist/admin.js, album/dist/upload.js, album/dist/tv.js, Sources/OurDays/Wizard.swift, windows/Desktop/MainWindow.xaml.cs]
verified: f4e97d8
---

# Function catalogue

Look here first to find out whether the product does something and where. "Parent" means a signed-in administrator. "Anyone" means anyone on the home network. "Album" means the service does it by itself.

Functions that are missing are in [known gaps](overview.md#known-gaps).

## Choose and send photos

| Function | Who | Where | Explained in | Route |
| --- | --- | --- | --- | --- |
| Try the app with a made-up library | Sender | Mac app | [Mac app](parts/mac-app.md) | none |
| Count a library without exporting photos | Sender | Mac app, "Library check…" | [Library check](LibraryCheck.md) | none |
| Read Apple Photos | Sender | Mac app | [Mac app](parts/mac-app.md) | none |
| Read a Google Photos export or a folder | Sender | Windows app | [Windows app](parts/windows-app.md) | none |
| Include or keep out a person | Sender | Both apps | [First import](flows/import.md) | none |
| Review unnamed faces before sending | Sender | Mac app | [Mac app](parts/mac-app.md) | none |
| Include photos with a dog or cat | Sender | Mac app | [Mac app](parts/mac-app.md) | none |
| Choose a start date, favourites only | Sender | Mac app | [Mac app](parts/mac-app.md) | none |
| Tag photos and set a missing date or time zone | Sender | Windows app | [Windows app](parts/windows-app.md) | none |
| Match library names to album members | Sender | Both apps | [First import](flows/import.md) | `GET /api/import/info` |
| See which photos the album already has | Sender | Mac app, "Check this album" | [Importing again](flows/import-again.md) | `POST /api/import/known` |
| Send, stop and resume | Sender | Both apps | [First import](flows/import.md) | `POST /api/import/batches` |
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
| Sort waiting photos, one by one or in groups | Parent | "Sort imports" | [Review the inbox](flows/review-inbox.md) | `GET /api/admin/held` |
| Decide about flagged photos already in the album | Parent | "Privacy check" | [Review the inbox](flows/review-inbox.md) | `GET /api/admin/review` |

## Arrange the album

| Function | Who | Where | Explained in | Route |
| --- | --- | --- | --- | --- |
| Form events, week groups and trips | Album | Service | [Events and trips](flows/events-and-trips.md) | on finishing an import |
| Add a late photo to its event | Album | Service | [Events and trips](flows/events-and-trips.md) | on finishing an import |
| Title a new event with its place and days | Album | Service | [Events and trips](flows/events-and-trips.md) | on finishing an import |
| Change title, place and description | Anyone | Event window | [Album pages](parts/album-pages.md) | `POST /api/events/<id>` |
| Merge events, move photos between events | Assistant | Service | [Events and trips](flows/events-and-trips.md) | `POST /api/uploads/events/<id>/merge` |
| Choose an event cover | Parent | "Event covers" | [Admin page](parts/admin-page.md) | `POST /api/admin/event-covers` |
| Set home places and grouping distances | Assistant | Settings file | [Settings](reference/settings.md) | none |
| Put a plain repeat behind the photo it repeats | Album | Service | [Series](flows/series.md) | on finishing an import |
| Fold near-identical photos behind the sharpest | Parent starts it | "Group similar photos" | [Series](flows/series.md) | `POST /api/admin/stacks/compact` |
| Decide about doubtful similar photos | Parent | "Review groups" | [Series](flows/series.md) | `GET /api/admin/series/wider` |
| Change the shown photo of a group | Parent | "Groups and covers" | [Series](flows/series.md) | `POST /api/admin/stacks/cover` |

## People

| Function | Who | Where | Explained in | Route |
| --- | --- | --- | --- | --- |
| Take names from the sender's library | Album | Service | [People](flows/people.md) | on finishing an import |
| Suggest names for faces in groups | Album, optional | Worker | [People recognition](parts/recognition.md) | `GET /api/admin/people` |
| Confirm, reject or postpone a suggestion | Parent | "Confirm people" | [People](flows/people.md) | `POST /api/admin/people/decide` |
| Name a recurring unknown face | Parent | "Find a relative" | [People](flows/people.md) | `GET /api/admin/people` |
| Check accuracy on a random sample | Parent | "Face checks" | [People](flows/people.md) | `GET /api/admin/people` |
| Add a person to the family while naming faces | Parent | "Find a relative" | [People](flows/people.md) | `POST /api/admin/people/relative` |
| Keep the family list and birthdays | Parent | "Family" | [Admin page](parts/admin-page.md) | `POST /api/admin/members` |

## Look and share

| Function | Who | Where | Explained in | Route |
| --- | --- | --- | --- | --- |
| Browse by year and month | Anyone | Album page | [Watch and share](flows/watch-and-share.md) | `GET /api/library/year/<yyyy>` |
| Filter by kind, place, people, favourites | Anyone | Album page | [Album pages](parts/album-pages.md) | none, in the page |
| Search in a year | Anyone | Album page | [Album pages](parts/album-pages.md) | none, in the page |
| See places on a map | Anyone | "Places" | [Album pages](parts/album-pages.md) | none, in the page |
| View a photo, step through a series | Anyone | Viewer | [Album pages](parts/album-pages.md) | `GET /api/upload-media/<id>/<size>` |
| Mark a favourite | Anyone | Viewer | [Watch and share](flows/watch-and-share.md) | `POST /api/favourites` |
| Download photos for print | Anyone | Event, favourites, viewer | [Watch and share](flows/watch-and-share.md) | `POST /api/download` |
| Switch between English and Ukrainian | Anyone | Every page | [Album pages](parts/album-pages.md) | none, in the page |
| Browse and play on a TV | Anyone | `/tv.html` | [TV](parts/tv.md) | `GET /api/library` |
| Open the album from the TV's home screen | Anyone | Samsung launcher | [TV](parts/tv.md) | none |

## Remove and bring back

| Function | Who | Where | Explained in | Route |
| --- | --- | --- | --- | --- |
| Hide a photo, remove an event | Anyone | Event window, "Edit" | [Hide, restore and delete](flows/hide-restore-delete.md) | `POST /api/events/<id>` |
| See and return hidden photos | Parent | "Hidden photos" | [Hide, restore and delete](flows/hide-restore-delete.md) | `GET /api/admin/hidden` |
| Return a removed event | Parent | "Removed events" | [Hide, restore and delete](flows/hide-restore-delete.md) | `POST /api/admin/restore-removed-event` |
| Delete an uploaded photo for good | Parent | "Hidden photos" | [Hide, restore and delete](flows/hide-restore-delete.md) | `POST /api/admin/delete` |
| Take back the last step | Parent | Next to the step | [Admin page](parts/admin-page.md) | several |

## Run and protect

| Function | Who | Where | Explained in | Route |
| --- | --- | --- | --- | --- |
| Try a made-up album | Anyone | `scripts/try-demo.py` | [Set up](flows/setup.md) | none |
| Start a family's album | Parent or assistant | `home_album.py` | [Set up](flows/setup.md) | none |
| Serve over HTTPS and trust it on a device | Parent | `home_album.py --https` | [Set up](flows/setup.md) | `GET /api/tls/ca` |
| Check an installation | Assistant | `scripts/check-install.py` | [Commands](reference/commands.md) | `GET /api/health` |
| Manage administrators | Parent | "Administrators" | [Admin page](parts/admin-page.md) | `GET /api/admin/accounts` |
| Change name, caption and decoration | Parent | "Album settings" | [Settings](reference/settings.md) | `POST /api/admin/settings` |
| Copy the album to another disk every day | Album | "Backup" | [Backup and restore](flows/backup-and-restore.md) | `POST /api/admin/backup` |
| Rehearse a restore from a backup | Assistant | `restore_check.py` | [Backup and restore](flows/backup-and-restore.md) | none |
| See what was done and when | Parent | "Activity log" | [Admin page](parts/admin-page.md) | `GET /api/admin/hidden` |
| Report a problem without family details | Parent or assistant | `scripts/support-report.py` | [Commands](reference/commands.md) | none |
