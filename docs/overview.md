---
title: Product overview
summary: What Our Days is, who uses it, what its parts are and what it promises a family.
type: overview
audience: [family, developer, agent]
sources: [README.md, PRIVACY.md, album/AGENTS.md, album/README.md]
verified: 002d856
---

# Product overview

Our Days is a family photo album that one household runs on its own computer. Each family member chooses photos from their own library, the album checks and groups them into events, and everyone at home browses them on a phone, a computer or the TV. Photos stay on the home network.

## The problem it solves

A family's photos sit in several private libraries. Most pictures in those libraries are not for sharing, the same moment exists on two phones, and nobody has time to sort years of photos by hand. Our Days takes only the photos that match chosen people, keeps doubtful ones aside for a parent, and arranges the rest by time and place.

## Who uses it

| Person | What they do | Sign-in |
| --- | --- | --- |
| Family member | Browses, marks favourites, downloads photos for print, corrects event details, can hide a photo or remove an event | None. Anyone on the home network |
| Sender | Chooses people and sends photos with an import app or the upload page | None. Anyone on the home network |
| Administrator (a parent) | Decides about waiting photos, confirms people, brings back or deletes hidden photos, changes settings, runs backups | Name and password |
| Assistant (a coding agent) | Installs, checks and updates the album for the family | Works on the family's computer. Never receives passwords |

## The parts

| Part | Runs on | Purpose |
| --- | --- | --- |
| [Album service](parts/album-service.md) | The home computer | Stores photos, checks uploads, forms events, answers pages and apps |
| [Album pages](parts/album-pages.md) | Any browser at home | Browse, edit events, favourites, download |
| [Admin page](parts/admin-page.md) | A parent's browser | Everything that needs a decision or a password |
| [TV page and launcher](parts/tv.md) | A TV | Watch with the remote |
| [Mac app](parts/mac-app.md) | A sender's Mac | Choose and send from Apple Photos or a Google Photos Takeout export |
| [Windows app](parts/windows-app.md) | A sender's PC | Choose and send from a Google Photos Takeout export or a folder |
| [People recognition](parts/recognition.md) | The home computer, optional | Suggests who is in a photo |
| [Privacy check](parts/privacy-check.md) | The home computer, optional | Holds pictures that may not belong in an album |
| [Scripts and demo](parts/scripts-and-demo.md) | A developer's or agent's computer | Try, check, package and rehearse |

## The main scenario

1. **Set up.** A parent or their agent starts the album on a home computer and creates an administrator. See [setup](flows/setup.md).
2. **Import.** A family member picks people, previews the selection and sends it. See [first import](flows/import.md).
3. **Sort.** A parent looks at the photos the album was unsure about. See [review inbox](flows/review-inbox.md).
4. **Tidy and train.** The album groups photos into [events and trips](flows/events-and-trips.md), folds [similar photos](flows/series.md) behind one, proposes [names for faces](flows/people.md), and lets a parent teach documents, privacy, series grouping, per-person naming and event covers in short rounds under [Training](flows/training.md), all behind explicit verification and opt-in switches. A parent corrects what is wrong.
5. **Enjoy.** The family [browses, watches and downloads](flows/watch-and-share.md).
6. **Repeat.** Later imports add new photos only. See [importing again](flows/import-again.md).
7. **Protect.** The album copies itself to another disk and the copy is rehearsed. See [backup and restore](flows/backup-and-restore.md).

## What the album promises

The rules in [album/AGENTS.md](../album/AGENTS.md#what-the-album-promises-a-family) are binding for every change. In short:

- The album is for the home network. No part of the project publishes it or sends family photos to an outside service.
- A hidden photo, a removed event and a photo waiting for review never reach the album pages or the TV.
- The original file is kept as received and is never handed out as it is. Downloads carry no location.
- Deleting an uploaded photo for good erases its files from the album, and from the backup folder with the next backup. A photo from the first archive can only be hidden for good: its files stay on the server.
- Nothing similar is hidden automatically. It stays one tap away.
- Home places never reach a browser.

## Known gaps

These are facts about the current code, so that nobody plans around a function that is missing.

- New events are titled with their place and days. The library that writes richer names (`album/hosting/event_names.py`) is tested but not connected.
- Ordinary sending never changes a photo that is already in the album. Adding missing names or source links to already-imported photos is a separate administrator-approved **Check for changes** step on HTTPS albums (Mac and Windows apps).
- Search, Places and Favourites filter one year at a time.
- The Mac app has Ukrainian only in its import steps. The web album, upload page, admin page, TV page and Windows app support English and Ukrainian.
- The apps are previews, and only a Samsung launcher is packaged in this repository. For other TV brands, see the [building guide for other TV brands](guides/build-a-tv-app.md).

Tested devices and further limits: [known limits](../album/dist/known-limits.txt).
