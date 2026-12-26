---
title: Connect a computer and find family in photos without names
summary: Family guide to connecting a Mac or Windows PC to the album with a 12-digit code, continuing on a new computer, troubleshooting port 8780, and finding the family in photos without names.
type: flow
audience: [family, admin, agent]
sources: [album/hosting/import_codes.py, album/hosting/import_connect.py, album/hosting/import_history.py, album/hosting/import_look.py, album/hosting/apps_port.py, album/dist/admin-import-people.js, Sources/OurDays/AlbumConnection.swift, Sources/OurDays/Returning.swift, Sources/OurDays/NotSent.swift, Sources/OurDays/FamilySearch.swift, windows/Desktop/ConnectCode.cs, docs/parts/admin-page.md, docs/parts/mac-app.md, docs/parts/windows-app.md]
verified: 24e7c0af
---

# Connect a computer and find family in photos without names

This guide is for anyone sending photos to Our Days from a Mac or a Windows PC. You do not need to be an administrator to type in a code or to search your library — only to make a code on the album.

```mermaid
flowchart LR
    A["1. Admin makes a 12-digit code"] --> B["2. Type the code on Mac or Windows"]
    B --> C["3. Photos go encrypted, album tracks your day"]
    C --> D["4. Mac Apple Photos: search photos without names"]
    D --> E["5. Clear matches sent; doubtful ones wait in Sort imports"]
```

## Part 1: Connect a computer with a code

### 1. What the code is for

Anyone on your home network can still send photos without a code, just as before. Connecting a computer with a 12-digit code adds four things:

- **Encrypted transfer at home:** photos and videos travel over an encrypted connection even when the album itself does not use HTTPS.
- **The album knows whose library it is:** you do not have to pick your name on every import, and the album remembers up to which day your photos and videos are already in the album.
- **Continuing on a new computer:** if you move your library to a new Mac or Windows PC, the app can pick up from where the old one stopped instead of scanning everything from the beginning.
- **Finding your family in photos without names (Mac Apple Photos):** once connected, a Mac can ask the album whether unnamed photos show your family (see [Part 2](#part-2-find-your-family-in-photos-without-names)).

### 2. Make a code on the album (administrator)

An administrator creates the code on the album computer or from a browser on the home network:

1. Open **Admin → Family**.
2. Find the person's card and, under **Computers that send photos**, press **Make a code for a computer**.
3. Write down the 12 digits shown under **Code for one computer · \<Name\>**. The code is shown only this once, works for one computer, and stays valid for 7 days.
   - **Linux without HTTPS (Docker or manual install):** before walking to the other computer, make sure your firewall allows port `8780/tcp` (or the port shown in the code box) from your home network alongside `8770/tcp`. Albums with HTTPS use their own port and need no second port.
4. Keep the page open or come back later: as soon as the computer connects, the page updates on its own to **A computer is connected · \<Name\>**.

![Family page showing Computers that send photos beside each person](../admin-family.png)

Press **Cancel the code** if you made a code by mistake or no longer need it. Making a new code for the same person cancels any unused code waiting for them.

### 3. Type the code on your Mac or Windows PC

#### On a Mac

1. Open the Our Days Mac app and go to **Rules** (under **Family album**). Enter the album address if needed and press **Connect**.
2. Under **Who is sending these photos?**, click **I have a code from the album**.
3. Type the 12 digits into **12 digits** and press **Use code** (spaces are ignored; **Cancel** closes the field). As the note beside the box says, the album also receives your Mac's name, which only administrators see.
4. When the code is accepted, the sender menu is replaced by **Sending for \<Name\>**.

Next time you open the Mac app for that library, the start screen shows **Sending for \<Name\>**, up to which day your photos (and videos) are in the album, a single button **Look for new photos** (or **Look for new videos** / **Go on with the import**), and **Choose another library** if you want a different library.

#### On a Windows PC

1. Open the Our Days Windows app, choose your folder or Takeout export, and connect to the album address on Step 2 (**Connect**).
2. At the top of Step 3 (**People**), click **I have a code from the album**.
3. Type the 12 digits into **Code from the album (12 digits)** and press **Use code** (**Cancel** closes the field). The album also receives your PC's name, which only administrators see.
4. When the code is accepted, the page shows **Sending for \<Name\>**.

### 4. When it does not connect

A connected computer **never** falls back to plain unencrypted HTTP on its own. If it cannot reach the album safely, it stops and shows **Nothing was sent** (or **The import stopped** if the connection dropped partway through).

| What you see or suspect | What to check and do |
|---|---|
| *"This code is not valid. Check the 12 digits, or ask an administrator for a new code."* | Check for a mistyped digit, or whether the code was already used, cancelled, replaced by a newer code, or older than 7 days. Ask an administrator to press **Make a code for a computer** again. |
| *"Too many wrong codes. Try again in 15 minutes."* | Five wrong codes in a row pause code attempts for 15 minutes for everyone. Wait 15 minutes (or restart the album) and enter a fresh code carefully. |
| *"The album does not answer this computer."* — **two different networks** | Both computers must be on the same home network. Check that your Mac or PC is on the main home Wi-Fi, not a guest Wi-Fi, a phone hotspot, or a VPN. If the album computer got a new home address, click **Change it in Rules** (Mac) or **Change address** (Windows), update the address, and try again. |
| **Linux firewall (port `8780`)** | When the album runs without HTTPS, connected apps use a second encrypted port: `8780/tcp` by default (or the first free port from `8780` to `8799`). On Linux, allow `8780/tcp` from your home network in `ufw` or `firewalld`, just like `8770/tcp`. See [Home-network firewall](../parts/album-service.md#home-network-firewall). On macOS and Windows, allowing Python on private networks normally covers both ports. |
| **Docker (`OURDAYS_APPS_PORT`)** | If **Computers that send photos** says *"Docker does not open the port for the apps. Add both OURDAYS_APPS_PORT lines (under environment: and ports:) to compose.yaml and start the album again"*, update your `compose.yaml` with **both** `OURDAYS_APPS_PORT` lines (under `environment:` and under `ports:`, see [Our Days in Docker](docker.md#4-update)) and run `docker compose up -d`. If another program already uses `8780`, add `OURDAYS_APPS_PORT=8790` to `.env` and start again. See [Our Days in Docker](docker.md#if-something-goes-wrong). |
| *"The album cannot open its port for the apps. Another program may use it"* | Another program on the album computer is already using port `8780` (or every port from `8780` to `8799`). Close that program, or start the album with `--apps-port` (or `OURDAYS_APPS_PORT` in Docker) set to a free port. |
| *"This computer is no longer connected to the album."* | An administrator disconnected this computer, or it was removed. Ask for a new code and enter it in the field shown on the page. |
| *"The album was restored. An administrator has to let this computer send again."* (or *"This is not the album that this computer was connected to, or the album was restored."*) | The album was restored from a backup or switched to its own HTTPS. In an HTTPS album, an administrator presses **Let it send again** in **Computers that send photos**. Otherwise, ask for a new code. |

On **Nothing was sent** (or **The import stopped**), you can press **Try again**, click **I have a new code**, or click **Send without a name…**. When the album does not use HTTPS, **Send without a name…** asks **Send without a name?** (**Go back** / **Send without a name**) first, because your photos would then travel over the home network without encryption and you would need a new code to reconnect later.

### 5. Remove or disconnect a computer

To stop a computer from sending for a person (for example, when selling or replacing an old laptop):

1. Open **Admin → Family** and find the person’s **Computers that send photos** section.
2. Press **Disconnect** beside that computer, then confirm **Disconnect** on *"Disconnect this computer?"*.

Photos that already arrived stay in the album. The disconnected computer cannot send for that person again unless an administrator makes a new code.

After restoring a backup:

- **Album with HTTPS:** each earlier computer shows *"Waits for you, because the album was restored from a backup"*. Press **Let it send again** for computers that should continue, or **Disconnect** for any you no longer use.
- **Album without HTTPS (or newly switched to HTTPS):** each earlier computer shows *"Needs a new code, because the album was restored or now has its own HTTPS"*. Press **Remove** to clear the old entry from the list, and press **Make a code for a computer** to connect the computer again.

### 6. Moving to a new computer

When you connect a new Mac or Windows PC with a code for someone whose library is already known to the album, the app asks once:

**Is this the same photo library?**

- Press **Yes, go on from there** if you copied or synced the same library onto this computer. The next import starts **30 days before** the last day the album already has for that library. You will not get duplicates: the album still skips every photo it already received.
- Press **No, another library** if this computer has a different set of photos. The app remembers that answer and will not ask again.

---

## Part 2: Find your family in photos without names

Many photos in a library never get face tags in Apple Photos. Once your Mac is connected with a code, the album can check those unnamed photos for you so only the ones showing your family are sent.

### 7. When the album can do it

All four of these need to be in place:

1. **Connected with a code:** your Mac is connected to the album as in [Part 1](#part-1-connect-a-computer-with-a-code).
2. **Apple Photos on a Mac:** this search currently works in the Mac app for Apple Photos libraries (not yet on Windows or for plain folders).
3. **Face reader active on the album:** in **Admin → Settings → Is everything ready?**, **Faces** must say **Done**.
4. **Enough confirmed photos with names:** the album needs confirmed names from at least **10 different occasions** for at least one person included in your import.

Until the album knows at least one of those people well enough, the preview shows one quiet note instead of the switch:

> *"Later the album can look for your family in photos without names. It needs more photos with names first."*

### 8. What is sent to the album (and what is kept)

Your full unnamed photos stay on your Mac unless they show your family:

1. **No-face photos stay on your Mac:** Apple Vision runs on your Mac first and skips any photo that shows no face at all.
2. **Only small copies leave your Mac for the check:** for photos with a face, the Mac creates a fresh upright JPEG (at most **1,600 pixels** on the long side and **2 MB**), with location, camera details, original file name, and other metadata stripped out. It sends only that small copy, the day the photo was taken, and whether that day is a guess.
3. **Never saved by the album:** the small copies travel over the encrypted connection, are checked in memory only, and are discarded immediately. The album keeps neither the copies nor the answers, and writes nothing about them to any log.

### 9. Turning the search on and choosing where to look

On the preview screen of an Apple Photos import:

1. Turn on **Also find my family in photos without names**. Once the album knows your family, this replaces the older *"Also send the photos without a name"* option.
2. Choose where to look:
   - **In the chosen days:** looks only at unnamed photos from the dates of this import.
   - **In the whole library:** looks through unnamed photos across your whole Apple Photos library (*"This can take several imports."*). The whole library is never turned on by itself; once you pick it, the choice stays on until the whole library has been checked.
3. Watch progress right in the preview (*"Looking at X of Y photos. Z show your family."*).

**You do not need to wait for the search to finish.** You can press **Send to album** (or **Start**) at any moment to send your named photos plus everything found so far (*"You can send now. The next import looks at the rest."*). Your Mac records which photos were already checked so the next import picks up where this one stopped.

**No box on the page?** The preview says why. Without a code on this Mac it offers **I have a code from the album**. When the album did not answer, press **Try again**. While the album does not know your family well enough yet, one line says that it needs more photos with names first. If you see none of these, look in **Rules**: **Sending for** and your name means that the code works.

### 10. What comes in, and what waits in Sort imports

- **Clear matches (your family):** photos that clearly show the people you included (and at least two of them if **At least two** is turned on) are added straight into the import count and sent with your other photos. Once they arrive, they go through the album's usual duplicate, document, and privacy checks and enter their events.
- **Doubtful matches (**Perhaps your family**):** photos with a face like one in your family, where the album is not sure, appear in the preview under **Perhaps your family: N**. Press **Look at them** to see them (press **Close** to hide them again). Click a photo to see it large: the arrow keys go to the next one, and the space bar ticks **Belongs in the album**. You can also tick the circle in the corner of a photo, or press **Choose all** / **Choose none**. Nothing is ticked by default. The photos you choose are sent to the album and **wait in Admin → Overview → Sort imports** for an administrator to confirm or set aside. All other photos stay on your Mac.

### 11. What stays out

- **Photos only in iCloud:** the Mac app does not download photos from iCloud just to search them, unless you tick **Also look at photos that are only in iCloud**. If Apple Photos already has a local preview on your Mac with its longer side at least 1,000 pixels, the app checks that copy. Otherwise it says *"Only in iCloud and not looked at: N."* and offers the tick. With it the app loads small copies through Photos, which uses the internet and can take long, and the photos that will be sent are loaded in full. The tick starts off and is asked for again when you choose **In the whole library**.
- **Keep out:** if someone you marked **Keep out** is recognised in an unnamed photo, the photo stays on your Mac and is not sent.
- **Hidden photos, screenshots, and excluded rules:** photos already excluded by your import rules are never checked or sent.
- **Daily limit (10,000 copies in 24 hours):** each connected computer can ask the album about at most **10,000 small copies in 24 hours**. When you reach that limit, the search pauses with the time it can resume (*"That is enough for one day. An import after \<day, time\> looks at the rest."*). You can still send what was already found, and the next import after that time continues automatically.
- **When the album is busy:** new photo uploads come first. If the album is checking freshly uploaded photos, the search waits and starts again by itself (*"The album is busy with new photos. The search goes on by itself. You can also send now."*).

Related: [First import](../flows/import.md), [Importing again](../flows/import-again.md), [Our Days in Docker](docker.md), [Mac app](../parts/mac-app.md), [Windows app](../parts/windows-app.md).
