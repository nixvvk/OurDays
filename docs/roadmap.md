---
title: "Roadmap: from a home album to an album for every family"
summary: The next milestones in order, what each one gives a family, what has to be true before it starts, and what the platforms allow. Plans, not promises.
type: overview
audience: [viewer, administrator, developer, agent]
sources: [album/IMPORT.md, album/home_album.py, album/hosting/uploads.py, Sources/AlbumCore/Transfer.swift, album/dist/tv.html]
verified: a12f1f11
---

# Roadmap: from a home album to an album for every family

**Plans, not promises.** What the album does today is in the [feature list](features.md). The tasks of each milestone are on [GitHub](https://github.com/nixvvk/OurDays/milestones).

**What matters most now:** a few dozen families who run Our Days at home and talk to us about it. Their answers may change everything under "Later". Phone apps and a hosted album wait for them.

| | Milestone | A family gets | It is finished when |
| --- | --- | --- | --- |
| **Done** | [Easy start](#1-easy-start) | An album that starts without editing a file, "On this day" | released on 22 December 2026 as Preview 4.4 |
| **Done** | [Preview 5: videos and Docker](#2-preview-5-videos-and-docker) | Videos next to photos, an album in one container, a signed Mac app | released on 23 December 2026 |
| **Done** | [Preview 6: people of the album](#preview-6-people-of-the-album) | An album that knows the family by itself, and knows who sends the photos | released as [Preview 6](https://github.com/nixvvk/OurDays/releases/tag/v0.1.0-preview.6) |
| **Now** | [First 10 families](#3-first-families) | An album improved by people who use it | 10 families have told us that it runs at home |
| **Next** | [30 families](#3-first-families) | The same, with strangers who help each other | 30 families have told us, and in 10 of them somebody other than the installer uses it |
| Later | [Phone apps](#4-phone-apps) | New photos that arrive at home by themselves | see below |
| Later | [TVs and other homes](#5-tvs-and-other-homes) | Grandparents who watch the album at their own home | see below |
| Later | [Hosted album](#6-hosted-album) | The same album without a home computer, for a fee | see below |

**How a milestone works.** It is one release, or one result with people. It closes on the day it is reached. A task that is built is closed, and what is left over becomes a small task of its own in the milestone where it belongs. So an open milestone always means that something in it is still being done.

## 1. Easy start

Released on 22 December 2026 as [Preview 4.4](https://github.com/nixvvk/OurDays/releases/tag/v0.1.0-preview.4.4). See the [plan](plans/easy-start.md).

- A new album starts without a settings file. The first administrator uses a one-time code.
- Setup asks everything first, and then works alone.
- "On this day" on the album and on the TV.
- The Mac app is signed by its developer since Preview 5.

Whether a person who has never seen the project gets a working album without help is something only such people can tell us. That question belongs to [First families](#3-first-families).

## 2. Preview 5: videos and Docker

Released on 23 December 2026 as [Preview 5](https://github.com/nixvvk/OurDays/releases/tag/v0.1.0-preview.5). See the [design](plans/preview-5-design.md) and the [import contract](plans/preview-5-contract.md).

- Videos are received in pieces, checked, stored and played on the web and on the TV.
- The import apps ask: photos, videos or both. A second import makes no second copies. The new Windows app waits for the Microsoft Store.
- `docker compose up` starts an album. The ready image and a demo in one line came with Preview 6: see the [guide](guides/docker.md).

**Later milestones stand on two parts of it.** The upload in pieces is what a phone on weak Wi-Fi needs. The container is what a hosted album would run.

## Preview 6: people of the album

The tasks are in the [milestone on GitHub](https://github.com/nixvvk/OurDays/milestone/7), in this order.

1. **It learns from names that are there.** Apple and Google already named most faces. The album tests itself on those library names and adds people it knows well by itself on new photos, after an administrator confirms the first announcement. The same goes for videos, when nobody who must stay out can be in them. **Photos and videos the album added by itself** lists them and lets any wrong one go back.
2. **People of the album.** An administrator makes a one-time 12-digit code under **Family → Computers that send photos**. Mac and Windows apps connect over an encrypted port (`8780` by default) and the album remembers what each person sent last so a new computer can continue. The updated Windows app follows through the Microsoft Store.
3. **Photos without names.** On a connected Mac with Apple Photos, **Also find my family in photos without names** shows the album small local copies (kept only in memory, never stored) and sends the ones that show the family while leaving strangers on the Mac; unsure ones wait in **Perhaps your family**. This search is for Apple Photos on Mac only, and nobody has tried it on a real weak home server yet.
4. **Weeks at home, photo shoots, old videos and guessed dates.** Short everyday events at home can join their week in **Homes and trips** with a preview and Undo; **Photo shoot** keeps a shoot as one separate event with optional names; old family videos (3GP, AVI, WMV, MPEG, MTS, DV, MKV, WebM) convert with deinterlacing and guessed days; and dateless photos (such as from WhatsApp or Telegram) wait in **Sort imports** with a guessed saved day and one-click **Accept guessed dates** (with Undo).

## 3. First families

This is about people more than about code. It has two steps: **10 families, then 30.**

- **An easy first step.** The new Windows app comes from the Microsoft Store, and the album from a ready Docker image, once its licences are settled.
- **An honest answer about small computers.** The tests run on ARM Linux, but nobody has tried the album on a Raspberry Pi or on an old home server yet.
- **A place to talk.** Questions, ideas and "this is how it went" go to [Discussions](https://github.com/nixvvk/OurDays/discussions), mistakes to [Issues](https://github.com/nixvvk/OurDays/issues).
- **We learn from every start.** We write down the step where each new family stopped, and fix the first one that stopped two of them.

There is no telemetry, and there will be none. We count what people tell us.

## 4. Phone apps

**The idea.** The Mac and Windows apps bring the whole library once. That is their job, because tens of thousands of photos take a phone very long, and many originals are only in the cloud. After that the phone adds what is new.

### What the apps do

1. **Connect once.** The album shows a QR code to an administrator. It holds the album's addresses, the fingerprint of its certificate and a one-time code. The phone gets its own key, and an administrator can take it back.
2. **Find the album again.** The router may change the address. The app then looks for the album by its name in the home network, and accepts it only with the right fingerprint. In a container this search may not work, so an address typed by hand stays possible.
3. **Add new photos.** At home, on Wi-Fi, the app sends what is new since the last time. The rules are the same as in the import apps, and the album checks everything again.
4. **Look.** The first version opens the album's own pages. Native screens come later, if families miss them.

### What the platforms allow

| | iPhone | Android |
| --- | --- | --- |
| Which photos | The phone's library with iCloud | The photos on the phone. Since April 2025 other apps [cannot read a whole Google Photos library](https://developers.google.com/photos/support/updates) |
| Sending in the background | Apple's [background upload](https://developer.apple.com/documentation/PhotoKit/uploading-asset-resources-in-the-background) wants the server's address inside the app, and every home has a different one. A home album therefore uses ordinary background time: the phone decides when, often at night while charging | A background job that waits for Wi-Fi |
| Who is in the photo | As far as we know, an app cannot read the names from Photos. New photos go to the album as photos without names, and the album recognises the family. The design checks this first | The same |
| Store | TestFlight first, then the App Store | A new personal account needs [12 testers for 14 days](https://support.google.com/googleplay/android-developer/answer/14151465) before the store. Access to all photos needs a [declaration](https://support.google.com/googleplay/android-developer/answer/14115180) |

**We will not promise "at once".** The app says when it last sent something and how many photos wait. One tap sends them now.

**iPhone first.** It shares its transfer code with the Mac app. Android follows when the iPhone app has worked in several homes for a month.

**Done when** a family has not opened the Mac or Windows app for a month and its new photos are in the album.

## 5. TVs and other homes

Today one Samsung launcher is tested, and the album is seen only at home.

1. **Viewers.** A TV or a person gets a name, for example "Granny", its own key, and a choice of what it may see: everything, or chosen trips, events and highlights. This comes first, because everything else in this milestone needs it.
2. **Another home, privately.** A private network between two homes, without an open port. A TV that cannot join such a network needs a small streaming box beside it.
3. **More TVs.** Hisense with VIDAA first through the TV's own browser, because the TV page already exists. One app for Google TV and Android TV. Then LG.

**This changes a decision.** [D1](decisions.md) says that the album stays on the home network. It stays in force until the design of this milestone is approved, with its own security review.

**About the TV stores.** Google TV uses the same store account as the phone app. LG [accepts individual sellers](https://webostv.developer.lge.com/distribute/app-ecosystem). At Samsung a seller without a partnership can publish [only in the United States](https://developer.samsung.com/tv-seller-office/guides/membership/becoming-seller-office-member.html). VIDAA, the system of many Hisense TVs, runs web pages and no Android apps. We found no open registration for its store.

**Done when** a grandparent opens the album in another home with the remote, and sees only what the family chose.

## 6. Hosted album

**Two ways to have the same album:**

- **At home, free.** Everything, with all our apps. This does not end when a hosted album exists.
- **Hosted, for a fee.** For a family that does not want to run a computer. The fee pays for the servers and for the work.

The apps are the same. Only the address differs.

**What it adds:** links to an event or a highlight that expire, or do not; viewers in any home without a private network; phone uploads that start by themselves, because the address is known; TV apps from the TV's own store.

**What must be true before we build it:**

1. Milestone 3 is done, and at least 10 families say that they would pay.
2. There is a company. A store shows the full address of a person who earns money with an app.
3. A lawyer has looked at it. Recognised faces are sensitive data in Europe, and many of them are children's.
4. Every recognition model may be used in a paid service. For [one of them](../THIRD-PARTY-NOTICES.md) this is unclear today, so it is replaced or left out.
5. The cost of one family is measured, with videos.

**The first version is small:** one container and one storage for each family, so that no mistake in the code can show one family another's photos. A family can move its album from home to the hosted one and back.

## What we do not plan

- To replace a photo library or a backup.
- To read a cloud library with somebody's password.
- To train anything on family photos.
