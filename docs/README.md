---
title: Documentation
summary: The index of all product documentation, by question and by role.
type: index
audience: [family, developer, agent]
sources: [README.md, AGENTS.md]
verified: a12f1f11
---

# Our Days documentation

New here? Read the [product overview](overview.md), then the flow that matches what you want to do.

| I want to | Read |
| --- | --- |
| Know what the product is | [Product overview](overview.md) |
| Find out whether it can do something | [Function catalogue](features.md) |
| Install it for a family | [Set up](flows/setup.md), then [Agent setup](Agent-setup.md) or [Automatic startup](Home-service.md) |
| Understand how it is built | [Architecture](architecture.md), then the part you need |
| Change the code | [AGENTS.md](../AGENTS.md), [album/AGENTS.md](../album/AGENTS.md), [Checks](reference/checks.md) |
| Look up a route, table, setting or command | [Reference](#reference) |
| Know why something is the way it is | [Decisions](decisions.md) |
| Understand a word | [Glossary](glossary.md) |

## Flows

What people do from beginning to end.

1. [Set up a family album](flows/setup.md)
2. [First import](flows/import.md)
3. [Review the inbox](flows/review-inbox.md)
4. [Events and trips](flows/events-and-trips.md)
5. [Series of similar photos](flows/series.md)
6. [People](flows/people.md)
7. [Watch and share](flows/watch-and-share.md)
8. [Importing again](flows/import-again.md)
9. [Hide, restore and delete](flows/hide-restore-delete.md)
10. [Backup and restore](flows/backup-and-restore.md)
11. [Training and post-import processing](flows/training.md)

## Parts

What each component does, what it does not do, and how it works inside.

- [Album service](parts/album-service.md)
- [Album pages](parts/album-pages.md)
- [Admin page](parts/admin-page.md)
- [TV page and Samsung launcher](parts/tv.md)
- [Mac app](parts/mac-app.md)
- [Windows app](parts/windows-app.md)
- [People recognition](parts/recognition.md)
- [Privacy check](parts/privacy-check.md)
- [Scripts and demo](parts/scripts-and-demo.md)

## Reference

Exact facts, complete by rule: `scripts/check-docs.py` fails when a route, table, setting or command is missing here.

- [HTTP API](reference/http-api.md)
- [Data model](reference/data-model.md)
- [Settings](reference/settings.md)
- [Commands](reference/commands.md)
- [Checks](reference/checks.md)
- [Speed measurements](reference/speed.md)
- [Code signing policy](code-signing.md)
- [Build a TV app for another brand](guides/build-a-tv-app.md)
- [Run the long macOS checks on your own Mac](guides/home-mac-runner.md)
- [Our Days in Docker](guides/docker.md)
- [Try Docker for us](guides/try-docker.md)
- [Connect a computer and find family in photos without names](guides/connect-a-computer.md)
- [Videos in the album](guides/videos.md)
- [Talk to the people who make Our Days](guides/talk-to-us.md)
- [Export photos from Google Photos (Google Takeout)](guides/google-takeout.md)
- [Fresh-agent rehearsal and owner test script](guides/rehearsal-and-test.md)

## Plans in progress

Not in the album yet. Each page says so at the top, and shrinks as its parts are built.

- [Roadmap: from a home album to an album for every family](roadmap.md)
- [The main user scenario: a new family tries the album](plans/self-running-album.md)
- [Ready Docker image: licences and source code](plans/docker-image-licences.md)

## Guides and plans written earlier

These stay where they are. Where one describes a plan, the page itself says so.

| Page | What it is |
| --- | --- |
| [Agent setup](Agent-setup.md) | The playbook an assistant follows to install the album |
| [First install](First-install.md) | Rehearsing the first installation |
| [Update drill](Update-drill.md) | Rehearsing an upgrade |
| [Package preview](Package-preview.md) | Preparing the app downloads |
| [Preview 3](Preview-3.md) | Release checklist |
| [Easy start: a shorter way in, and signed apps](plans/easy-start.md) | Plan for easy start and signed apps (released from Preview 4.4 / Preview 5) |
| [Preview 5: videos, repeat imports and Docker](plans/preview-5-design.md) | Design for videos, repeat imports and Docker (built in Preview 5) |
| [Preview 5: import contract v2.2](plans/preview-5-contract.md) | Import contract notes for Preview 5 |
| [Preview 6: import contract for people of the album](plans/preview-6-people-contract.md) | Contract notes for 12-digit codes and photo search (built in Preview 6) |
| [Old family videos: AVI, 3GP, MKV and others](plans/old-videos.md) | Design notes for old family video formats (built in Preview 6) |
| [Library check](LibraryCheck.md) | Counting a Mac library without exporting |
| [Selective import](Import.md) | Import and privacy design, with planned work |
| [Series](Series.md) | Design for learning from series decisions, with planned work |
| [TV platforms](TV-platforms.md) | Plan for other TVs |
| [TV testing](TV-testing.md) | Test steps for the Samsung launcher |

The [import contract](../album/IMPORT.md) is the agreement every import app follows. The [change record](../album/CHANGELOG.md) says what changed and why.

## For assistants

- [llms.txt](llms.txt) lists every page with one line about it. Load only the pages you need.
- Each page starts with the same front matter: `title`, `summary`, `type`, `audience`, `sources` (the code it describes) and `verified` (the commit it was checked against).
- The code wins. If a page and the code disagree, fix the page in the same pull request.

## Keeping it true

1. A change to behaviour changes its page in the same pull request. Find the page with `python3 scripts/check-docs.py --for <file>`. A new file goes into the `sources` of the page that describes it.
2. Update `verified` only on pages you compared with the code.
3. Run the check. It reads files only.

```sh
python3 scripts/check-docs.py --write
```

4. Cite code by file and function name, never by line number. Use made-up names and places.
