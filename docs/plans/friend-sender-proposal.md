---
title: "Proposal: a friend who may send photos without being recognised"
summary: One-page design proposal for issuing a 12-digit import code to a non-family sender who is never recognised on photos, covering Family placement, app UI, arrival behavior, removal, and what today's people list already provides.
type: reference
audience: [owner, developer, agent]
sources: [album/hosting/import_codes.py, album/hosting/import_connect.py, album/hosting/import_history.py, album/hosting/shared_edits.py, album/dist/admin-import-people.js, docs/guides/connect-a-computer.md]
verified: 736883a9
---

# Proposal: a friend who may send photos without being recognised

**Goal:** Let an administrator give a 12-digit code to someone outside the family (for example a friend who came on a trip, or a photographer) so they can send photos to the album over an encrypted connection, while the album **never** adds them to face recognition, album filters, or the TV.

## 1. What today's list of people already gives us — and what is missing

| Capability | Already in Preview 6 (`members` + `import_codes`) | Missing for a non-recognised sender |
|---|---|---|
| Group & album visibility | `group: "friends"` + `album: false` already hides a person from album filters and TV | Still enters face recognition (`PeopleReview`, `build_index.py`, `people_input.py`, `import_look.py`) |
| 12-digit codes & encryption | `import_codes.py` already issues codes for any non-pet member; `apps_port.py` handles port `8780`/HTTPS | `GET /api/import/info` still lists them as a person to filter/tag in the import app |
| Computer tracking & history | `import_connect.py` and `import_history.py` already track connected computers, sender label, and last-imported day per ID | Removal is blocked if any photo carries their name (*"cannot be removed while such photos exist"*) |
| Arrival handling | Connected uploads pass duplicate, document, and privacy checks, then enter events directly | No option to hold a guest sender's photos for an administrator's yes in Sort imports |

**Design takeaway:** We do **not** need a new pairing protocol, port, or encryption scheme. We only need a clean flag or separate sender record (`sendOnly` / `senders`) that keeps the person **out of `members` for face recognition and photo tagging**, while reusing the exact same 12-digit code, key, and library-day tracking.

## 2. Where it stands in Admin → Family

Add a compact section at the bottom of **Admin → Family** titled **People who only send photos** (below Family / Relatives / Friends / Pets), with **+ Add a person who only sends photos**:

- Each card shows only their display name, a quiet label (*"Sends photos only · Not recognised"*), how many photos they have sent, **Computers that send photos** (with **Make a code for a computer** / **Disconnect**), **Rename**, and **Remove sender**.
- No aliases, no birthday, no "Show in album" toggle, and no face counts — because the album never looks for them on photos.

![Mockup of Admin Family page showing a separate People who only send photos card for Marta Novak](friend-sender-family.png)

## 3. What the friend sees in the Mac and Windows app

- **Same 12-digit code flow:** Enter the album address, click **I have a code from the album**, and type the 12 digits.
- **Clear guest banner:** Shows *"Sending as Marta Novak (guest sender)"* and up to which day her library was sent, over the same encrypted connection (HTTPS or port `8780`).
- **Only family members appear in the people list:** Marta sees Anna and Ben so she can pick photos of the family (or send a chosen trip folder). Marta herself is never listed as a person to search or tag.
- **Find family in unnamed photos (Mac):** Can still ask the album whether unnamed photos in a chosen folder show the family (if the album knows the family), without ever training on or searching for Marta.

![Mockup of the Mac import app connected as guest sender Marta Novak](friend-sender-app.png)

## 4. Where their photos land

Every photo from a friend still goes through duplicate, document/screenshot, and privacy screening first. Two options for clean photos:

- **Option A — Wait in Sort imports for an administrator's yes (recommended):** Clean photos from a guest sender land as one grouped batch in **New photos → Sort imports** (`Sent by Marta Novak`, showing which trip/event they fit), with one-click **Add all to album** or individual review.
- **Option B — Straight into the album:** Clean photos publish directly to events just like a parent's connected computer, relying on **Recent imports → Undo** if unwanted shots arrive.

![Comparison of Option A waiting in Sort imports vs Option B straight into the album](friend-sender-arrival.png)

## 5. What happens when the friend is removed

Pressing **Remove sender** (after one confirmation dialog):

1. **Immediately revokes access:** disconnects all their computers and cancels any waiting 12-digit code. Their app sees *"This computer is no longer connected to the album"* on the next try.
2. **Photos already in the album stay untouched:** removal is never blocked (unlike a tagged family member). Past import history keeps the plain sender label (`Marta Novak`) for auditability, or can show *"Former sender"* if preferred.
3. **Unapproved waiting photos (under Option A):** stay in Sort imports so the admin can still accept or discard them in one click.
4. **Zero impact on recognition:** because the friend was never in the face index, nothing has to be re-indexed or undone.

## 6. Question for the owner

> **Should photos sent by a non-recognised friend wait in Sort imports for a one-click administrator yes, or go straight into the album?**
>
> **Recommendation: Wait in Sort imports (Option A), with one-click "Add all to album".** A friend's camera roll often includes extra frames, strangers, or shots parents would rather not push straight onto the living-room TV; one click in Sort imports keeps the album curated with almost no friction.
