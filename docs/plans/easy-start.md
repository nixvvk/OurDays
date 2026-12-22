---
title: "Easy start plan: a shorter way in, and signed apps"
summary: How a family will start an album without editing a settings file, what "On this day" shows, and how the Mac and Windows apps get signed. Not in the album yet.
type: overview
audience: [developer, agent]
sources: [album/home_album.py, album/album_config.py, album/hosting/shared_edits.py, scripts/build-app.sh, scripts/package-preview.sh]
verified: 68b8a48
---

# Easy start plan: a shorter way in, and signed apps

**Planned, not built.** The owner approved a small release with these parts before Preview 5. Remove a section here when the page about that part describes it.

## 1. Start without a settings file

**Built:** a start without a settings file, the first administrator by a one-time code, and the welcome page. See [setup](../flows/setup.md), [the album service](../parts/album-service.md) and [the admin page](../parts/admin-page.md).

### Sign-ins and the certificate reminder

**Built.** Two small things that made a new family sign in again or lose the connection:

- **Sign-ins last through a restart.** They are in a file of their own beside the database, `<database>.sign-ins.sqlite3`, not in the database. So the database version stays 17, and a family that tries this release can go back without a backup.
  - One row is one sign-in: a hash of the token, the account, a proof made from the stored password hash, the start and the end 12 hours later.
  - A sign-out, a new password, a removed account and a restored backup end it.
  - The file is never in a backup. When it is missing, damaged or locked, the album starts and people sign in again. It never lets anybody in.
- **A reminder 30 days before the certificate ends.** "Is everything ready?" gets the date in an extra field, `expires`, which older pages ignore. It covers only a certificate that the album itself serves, not one of a proxy.

See [the data model](../reference/data-model.md) and [the HTTP API](../reference/http-api.md).

## 2. "On this day"

- The album's first page and the TV show events and photos from the same day in earlier years. When there are none, they look three days before and after. When there is still nothing, nothing is shown.
- Only what the family can see already: no hidden, held or removed photos.
- The server answers one small request, `GET /api/on-this-day?date=MM-DD`, and keeps the answer until the album changes or the day ends. The device sends its own date, because the server can be in another time zone.
- It must stay quick on a weak home server with 50,000 photos. Measure it with `scripts/measure-speed.py`.

## 3. Signed apps

- **Mac:** signed with a Developer ID certificate, checked by Apple (notarization), and the ticket attached to the app. The certificate and its key stay in the keychain of the owner's Mac. They never reach the repository, GitHub or an agent.
- `scripts/package-preview.sh` signs when it is given the name of a certificate and of a saved notary profile. Without them it makes the same unsigned rehearsal as today, so every contributor can still build.
- The app needs the hardened runtime. Prove on a real Mac that Photos access, sending on the home network, and resuming still work in the signed build.
- **Windows:** the ZIP is built by GitHub Actions from the tag, because signing services accept only a build that can be traced to the source. Who signs it is the owner's decision.
- A release is published only from signed files, or says plainly which app is not signed.
