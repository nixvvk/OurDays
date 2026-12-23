---
title: Architecture
summary: The components of Our Days, how data moves between them, where it is stored and where the trust boundaries are.
type: overview
audience: [developer, agent]
sources: [album/hosting/shared_edits.py, album/hosting/uploads.py, album/home_album.py, album/privacy_worker.py, album/recognition/build_index.py, Sources/AlbumCore/AlbumClient.swift, windows/Import/AlbumClient.cs]
verified: a408428
---

# Architecture

Our Days is one Python service with a SQLite database and a folder of images, a set of static pages that talk to it, and separate import apps that send files to it. Two optional workers on the same computer read pictures and leave suggestions. There is no cloud component.

## Components

```mermaid
flowchart LR
  subgraph senders["Senders' computers"]
    mac["Mac app"]
    win["Windows app"]
    helper["Upload helper"]
  end
  subgraph home["Home computer"]
    service["Album service"]
    db[("SQLite database")]
    files[("Images and originals")]
    site["Built pages"]
    people["People recognition (optional)"]
    privacy["Privacy check (optional)"]
    backup[("Backup folder")]
  end
  subgraph viewers["Viewers at home"]
    browser["Phone or computer"]
    tv["TV"]
    admin["Administrator"]
  end
  mac --> service
  win --> service
  helper --> service
  browser --> service
  tv --> service
  admin --> service
  service --- db
  service --- files
  service --- site
  people -- suggestions --> service
  privacy -- verdicts --> service
  service --> backup
```

| Component | Technology | Code |
| --- | --- | --- |
| Album service | Python standard library HTTP server, Pillow for images, SQLite | `album/hosting/shared_edits.py`, `album/hosting/uploads.py` |
| Launchers | Python | `album/home_album.py` (a family's album), `album/local_album.py` (made-up album) |
| Pages | Plain HTML, CSS and JavaScript, no framework | `album/dist/`, built by `album/refresh_static_frontend.py` |
| Translation | Ukrainian pages generated from the English sources | `album/build_locales.py`, `album/locales/` |
| Mac app | Swift, SwiftUI, PhotoKit, Vision | `Sources/OurDays`, `Sources/AlbumCore` |
| Windows app | C#, WPF | `windows/Desktop`, `windows/Import` |
| TV launcher | Samsung Tizen web app | `tv/` |
| People recognition | Python, NumPy, OpenCV | `album/recognition/` |
| Privacy check | Python worker in its own process | `album/privacy_worker.py` |

## Two ways to run the service

- **Standalone.** `home_album.py` builds the pages and serves everything itself on the home network, over HTTP or its own HTTPS certificate. It refuses callers whose address is not a home-network address.
- **Behind a web server.** The service listens on `127.0.0.1` only and a web server in front serves pages and images and forwards `/api/`. The layout is described in [album/hosting/README.md](../album/hosting/README.md).

Both run the same service code. The functions, the database and the pages are the same.

## How the album is put together

What a browser receives is computed from three layers, in this order:

1. **First archive.** An optional collection made before uploads existed: either catalog files in the site folder (`assets/*.json`) or the same events folded into the database (`archive_events`).
2. **Uploads.** Every photo sent by an app, the helper or the upload page: `upload_files`, `upload_batches`, `upload_events`.
3. **Edits.** Every change a person made, kept apart from the photos: event changes in `edits`, hidden photos, stacks, favourites, confirmed names.

Because edits are stored separately, an import never overwrites a family's corrections, and most administrator actions can be undone. The details are in [the data model](reference/data-model.md).

## The life of a photo

```mermaid
flowchart TD
  choose["Chosen in an app"] --> known{"Album already has it from this library?"}
  known -- yes --> skip["Not sent"]
  known -- no --> send["File received, original kept"]
  send --> checks["Checks: same file, similar photo, document, private"]
  checks -- clear --> place["Placed in an event"]
  checks -- doubtful --> inbox["Waits in Sort imports"]
  inbox -- parent adds --> place
  inbox -- parent leaves out --> out["Not in the album"]
  place --> album["Album pages and TV"]
  album -- administrator hides --> hidden["Hidden photos and videos"]
  hidden -- restore --> album
  hidden -- delete for good --> gone["Files erased, kept out of later imports"]
```

## Trust boundaries

| Boundary | What protects it |
| --- | --- |
| Internet to album | The standalone album accepts home-network addresses only. The project opens no port and uses no relay |
| Home network to album | No password for browsing, sending, favourites, event details, hiding a photo or removing an event. Bringing back and deleting for good need an administrator. The service checks the `Host` and `Origin` of requests, so another website open in a browser cannot act on the album |
| Family to administrator | Sign-in with a name and password. The administrator session is limited to `/api/admin/` |
| Album to browser | Hidden, removed and waiting photos, home places, originals and locations of downloads are left out on the server, not in the page |
| Optional workers | They run on the same computer and write suggestions. Only a person's decision adds a name |
| Backup folder | It holds everything, including originals and private settings. Protect it like the album |

Treat everyone who can reach the album at home as a viewer. See [PRIVACY.md](../PRIVACY.md).

## Where the family's details live

Code and pages in this repository contain a made-up family only. A family's name, members, homes and addresses come from a private settings file and from changes on the admin page, which are stored in the database. See [settings](reference/settings.md).

## What depends on what

- The album works without either optional worker, without the import apps and without a TV.
- The apps depend on the [import contract](../album/IMPORT.md), not on the service's code. A new app needs only that contract.
- The TV launcher opens the album's `/tv.html`. Changes to the TV view reach the TV with an album update, without reinstalling the launcher.
- The pages and the service are released together. The service refuses a database written by a newer version.
