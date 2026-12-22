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

Today a family copies `config/family.example.json`, writes names, latitude and longitude in it, and the album refuses to start without it.

**Which settings a start uses**, first match wins:

1. the file given with `--family`. If it is missing, the album stops, as today;
2. `config/family.json`, when it exists;
3. the album folder's own `family.json`, from an earlier start;
4. built-in settings for a new album: the title "Our Days" and the caption "Family album" in both languages, no members, no homes.

An existing album that lost every settings file stops and asks for `--family`. It never starts with an empty family.

An album that has a settings file behaves exactly as today.

**The first administrator.** Anyone on the home network can open a new album first, so the page must not hand the album to whoever comes first.

- A new album without an administrator makes a one-time setup code. It is shown in the terminal and in the container log, never on a page.
- The automatic start has no visible output, so its installer keeps asking for the first administrator in the terminal, and no code is made there.
- The sign-in page of such an album asks for the code, a name and a password.
- The album stores only a hash of the code. Ten wrong tries cancel it, and a restart makes a new one.
- The code and its route stop working when the first administrator exists. They never return, also when every administrator is removed later.
- Adding an administrator in the terminal still works and cancels the code.

**The welcome page.** After the first sign-in, one page asks for the album's name in both languages (English is required, as today), the people and pets, and the home town by name instead of coordinates. It does not ask for the main language: that stays a choice for the settings file. Every step can be skipped and changed later. It uses the existing routes for settings, members and homes. The text is in English and Ukrainian, and it works at 375 pixels.

**Checks:** a new album starts with no file; an old one keeps its file; a wrong, used or old code is refused; the route is gone after the first administrator; a restart in the middle continues; the folder holds nothing half-written after a refused start.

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
