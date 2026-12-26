---
title: Talk to the people who make Our Days
summary: Where the album and the demo ask how it went, what the links send (nothing), and what the report holds that you can copy when an import or a setup failed.
type: flow
audience: [family, admin, agent]
sources: [album/hosting/tell_us.py, album/dist/admin-tell-us.js, scripts/tell_us.py, scripts/try-demo.py, scripts/album-service.py]
verified: 29b163a5
---

# Talk to the people who make Our Days

Our Days gets better when families say what stopped them. The place for it is [GitHub Discussions](https://github.com/nixvvk/OurDays/discussions): questions, ideas, or how it went. Everybody can read there. To write you need a GitHub account.

```mermaid
flowchart LR
    A["The first import is finished"] --> B["Overview asks once"]
    B -->|Tell us| C["A new tab opens, the question is gone"]
    B -->|Not now| D["The question is gone"]
    E["An import or a setup failed"] --> F["You read the report"] --> G["You copy it and paste it yourself"]
```

## What the links send: nothing

- **The album contacts nobody.** It does not count, report or look for a new version, not even when you press a button. You can use it for years without hearing from us.
- **A link only opens a page.** Your browser opens it in a new tab after you click. The address is the same for everybody and holds nothing about you or your album. The browser is told not to pass on where you came from.
- **GitHub then sees a visitor,** as any website does. What you write there is public, so leave out names, photos, dates and addresses.

## Where you meet them

| Where | What you see | When it goes away |
|---|---|---|
| **Admin → Overview** | "How did it go?" after the first finished import. Only administrators see it, and never while an import runs. | For good, for all administrators, after "Tell us" or "Not now" |
| **The bottom of Admin** | One quiet link | It stays |
| **Admin → Overview**, when an import failed | "Copy a report" | When the failed files are marked done, or the check succeeded |
| **The terminal**, when `scripts/album-service.py` stopped with an error | The lines of the report, and the link | It is only printed |
| **The log in Docker**, when the start or its downloads stopped with an error | The lines of the report, and the link | It is only printed |
| **The terminal**, at the end of the demo, also in Docker | "What stopped you?" with the link | It is only printed |

The album, the page for adding photos and the TV never ask. Nothing depends on an answer.

## The report

You see every line before you copy it. The album does not send it: you paste it where you like.

```text
Our Days 0.1.0-preview.6, database version 18
System: Linux, Intel or AMD, Docker
Python: 3.13.1
Error: photo: format
Error: faces: timeout (TimeoutExpired)
```

- It holds the versions, the system, and which check failed with which error code.
- It holds no names, no numbers of photos, no addresses, no folders and no file names. The album chooses each word from a fixed list and never copies the text of an error.
- The error above the report in the terminal can name a folder of yours. Copy only the lines below it.

For more detail see [Reporting a problem](../../PRIVACY.md#reporting-a-problem). Report a security problem [privately](../../SECURITY.md).
