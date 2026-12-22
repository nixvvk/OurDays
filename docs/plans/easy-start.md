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

**Built:** a start without a settings file, and the first administrator by a one-time code. See [setup](../flows/setup.md) and [the album service](../parts/album-service.md).

**The welcome page.** After the first sign-in, one page asks for the album's name in both languages (English is required, as today), the people and pets, and the home town by name instead of coordinates. It does not ask for the main language: that stays a choice for the settings file. Every step can be skipped and changed later. It uses the existing routes for settings, members and homes. The text is in English and Ukrainian, and it works at 375 pixels.

**Checks:** every step can be skipped; a restart in the middle continues.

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
