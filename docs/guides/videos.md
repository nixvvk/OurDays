---
title: Videos in the album
summary: Family guide to videos in Our Days (since Preview 5): FFmpeg setup, sending videos from Mac or Windows, processing time and space, Videos to check, Faces in videos, backups, and current limits.
type: flow
audience: [family, developer, agent]
sources: [docs/parts/admin-page.md, docs/parts/mac-app.md, docs/parts/windows-app.md, docs/reference/speed.md, docs/Home-service.md, docs/flows/backup-and-restore.md, album/SETUP.md]
verified: 467a7bc
---

# Videos in the album

Videos come with **Preview 5**. This guide is for anyone running Our Days at home.

```mermaid
flowchart LR
    A["1. Send from Mac or Windows app"] --> B["2. Album makes copy + poster and checks pictures"]
    B --> C["3. Sure ones go in, review the others in Videos to check"]
    C --> D["4. Name people in Faces in videos"]
    D --> E["5. Watch on web, TV, and highlights"]
```

## 1. What the album does with a video

When you send a video from the Mac or Windows app, the album keeps the original, makes an MP4 copy for watching (up to 1080p), and picks a still poster. Before anyone sees it, the album checks still pictures from the video privately on the album computer; it checks pictures only, not sound. With **Preview 6** a video in which the album is sure of somebody in your family goes in by itself. The others wait in **Videos to check**, and once allowed they play in their events on the web, on TV, and in highlights. After photos finish, the album reads faces in videos in the background so an administrator can name people in **Faces in videos**.

## 2. What you need

Your album computer needs **FFmpeg** (which includes **ffprobe**) and the local privacy check. Photos work without FFmpeg, and the album does not install it for you.

If you run Our Days in **Docker**, FFmpeg is already inside the image.

Otherwise, install FFmpeg on the album computer with one command:

- **Mac:** `brew install ffmpeg-full`
  Plain Homebrew `ffmpeg` lacks the `zscale` filter needed to turn HDR video into normal colours. Homebrew keeps `ffmpeg-full` out of `PATH`, and Our Days setup finds it there.
- **Linux (Ubuntu/Debian):** `sudo apt install ffmpeg`
- **Windows:** `winget install Gyan.FFmpeg`, then open a new PowerShell window. If you unpacked a build yourself, add its `bin` folder to `PATH`.

After installing FFmpeg, restart the album: `python3 scripts/album-service.py stop`, then the same with `start`. An album without the automatic start is closed and opened again. If you installed with `--manual-readers`, run `python3 scripts/album-service.py update` without this option instead, because videos need the local privacy check. The **Videos** line in **Admin → Settings → Is everything ready?** must say **Done** before you send videos. If it says **Off**, it gives the reason.

## 3. How to send videos

Use the **Mac** or **Windows** import app. Both send MOV, MP4, and M4V files, and old family videos such as AVI (see "Old family videos" below).

Under **What to import**, pick **Photos only**, **Videos only**, or **Photos and videos**:

- New imports start with **Photos and videos** (when the album accepts videos, and on Windows when the folder contains videos). Saved settings from older versions stay on **Photos only**.
- Pick **Videos only** for a second pass without scanning or comparing photos again.

Where each app reads videos from:

- **Mac app:** **Apple Photos** (System Photo Library), **Google Photos Takeout** (ZIP parts or extracted folder), or a plain folder (**Choose photo folder…**). Apple Photos name rules do not filter videos, and the Mac app sends no names with a video. You can set **Since a date** and **End on a date** (undated clips stay out when a date limit is on) and allow iCloud downloads if needed.
- **Windows app:** **Google Photos Takeout** (ZIP parts or extracted folder) or **Photo folder on this PC**. In Takeout, your start date, **Include archived Google Photos**, and label rules (**Include**, **Keep out**) apply to videos too. Unlabelled Takeout videos and all videos from a plain folder go without names.

Good to know on both apps:

- **Live Photos stay still pictures:** a clip up to 10 seconds beside a photo of the same name is skipped. A longer clip counts as a video of its own.
- **Long clips:** videos over 10 minutes stay off by default. Turn on **Include videos longer than 10 minutes** to include them.
- **Videos from WhatsApp:** when the names of the files show that some videos came from WhatsApp, for example `VID-20260101-WA0001.mp4`, the preview lists them under **Where they came from**. Take out the tick, and none of them is sent. The app remembers this for the next import, and you can set the tick again at any time. A video that somebody renamed cannot be recognised and is under **App not known**. On an iPhone, saved videos often get a new name.
- **Videos left out:** the preview says how many videos the app leaves out, and why. On a Mac, "Google sent no details" means that a Takeout has no `.json` file for the video, so the app cannot know whether it was archived or in the trash. First check that you chose every part of the Takeout. If the file is still missing, copy the video to an ordinary folder and import that folder. The Windows app sends such a video without a date from Google. A video that cannot be read is damaged, or not all of it was downloaded.
- **Old family videos:** AVI, DIVX, 3GP, 3G2, WMV, ASF, MPG, MPEG, MTS, M2TS, DV, MKV and WEBM work too, and a very small video (from an early phone) always waits in **Videos to check**. Three things are different:
  - **Length:** for most of these formats the app cannot read how long a video is. The preview then says "Length not known", how many there are and how large they are together. They go only when you include videos longer than 10 minutes.
  - **Date:** many old files have no date inside. From an ordinary folder the app then sends the last change of the file. That is a guess, so the video waits in **Videos to check** with this day filled in, and an administrator keeps or changes it. With a date limit in the app, such videos stay out, and the preview counts them.
  - **Album:** the album needs to be as new as the app. An older album takes only MOV, MP4 and M4V, and the preview counts the others.
- **Formats that stay out:** VOB (the files of a DVD), FLV and OGV. The preview says how many there are. A DVD cuts its film into parts, so make one MP4 file from it with a video converter that you trust. Do the same for FLV and OGV, keep the original, put the copy into an ordinary folder and import that folder. The album then asks for the day. A video over 4 GB also stays out. On tape (DV) that is about 20 minutes, so cut it or make an MP4 copy.
- **Preview and resume:** on a Mac the preview opens at once and shows how far the check of your videos is. With many videos it takes a few minutes. **Leave the videos for later** sends only the photos. Check the preview, then press **Start** (Mac) or **Send to album** (Windows). **Stop** pauses sending; **Resume** or **Resume import** continues one video at a time from where the album left off.

## 4. How long it takes, and how much space

**Photos go first.** During an import, photos are sent before videos, and videos arrive one at a time. On the album computer, the face reader works in the background, one video at a time, and gives way to photos.

Numbers measured in [Speed measurements](../reference/speed.md) on a fast Mac (Apple M5 Pro, 18 CPUs) with FFmpeg capped at 2 threads and the face reader at 1 thread:

| One minute of video | Original size | Copy for watching | Check of its pictures | Looking for faces |
| --- | --- | --- | --- | --- |
| 1080p | 78 MB | 14 s to 16 s | 14 s to 20 s | 5 s to 10 s |
| 4K | 299 MB | 23 s to 27 s | 14 s to 19 s | 8 s to 10 s |

Largest memory used (one video at a time): 370 to 385 MB for FFmpeg (with 4K), 355 to 415 MB for the face reader, and about 1,400 MB for the album with every program it starts, or 2,100 MB while it also checks photos.

**On a slow computer, a minute of video can take several minutes, and you can go on using the album meanwhile.** On the slower cores of the same Mac, one minute took 1 to 2.5 minutes in 1080p and up to 3.5 minutes in 4K, and new photos arrived only a little later. An old laptop or a small server can take several times longer than that; nobody has measured one yet. A real video can also take longer or shorter, and a crowd takes longer to scan for faces. The album keeps both the original and the copy for watching, so check the free space shown in the import app and under **Admin → Settings → Is everything ready?**.

## 5. Videos to check

Open **Admin → Overview** and choose **Sort imports** (or open `#admin-held`). **Videos to check** appears below the photos whenever videos are waiting.

**Some videos need no click.** The album adds a video by itself when it is sure of somebody in your family in it, the picture check does not hold it and the date is a real one. This works for people whom the album has learned well, and only after you pressed **Got it** once in the overview. **Photos and videos the album added by itself**, on the same page, lists them, and **Back to Sort imports** takes one out again. Strangers in the picture do not hold a video back.

**Is there anybody who must stay out?** The album asks this once for videos that came without a list from the import app: from an older app, from a folder without names, or before the update.

- **Nobody, add the ones you are sure about** lets the album add the sure ones among them.
- The other answer leaves them waiting. They also wait until you answer.
- When you keep somebody out in the import app, the album waits with every video in which it cannot rule this person out. It cannot compare a face that is very small, blurred or turned away. Watch the video yourself when it matters.

The other videos wait here: the picture check found a page or a screen, or private pictures (these come first), the video looks like a copy of a hidden video ("Looks the same as a hidden video"), it has no date or only a guessed one, it is very small, or the album is not sure of anybody in it. A line above the videos says how many the album still looks at and why the others wait.

- Each held card says why it is waiting and lists the times to look at. Neighbouring times with the same reason are one line, for example "0:00–0:10". Click a time to see that picture and jump the player to two seconds before it. Watch the whole video, because the album checks pictures only, not the sound.
- **A short private moment can pass.** Beach and pool videos look private in a picture now and then, so a video waits only when a part of the body shows in two of its pictures, or when half of them look private.
- **Say who is in it:** press the names on the card, one or more. This works even when the album found no face, for example for somebody seen from behind. A name marked "suggested name" is a guess of the album: press it to take it out. Nothing is saved until you press **Add to album**. You can correct such a name later, see below.
- The card also says what the album knows: "Looking for faces, not ready yet", "No face found", or how many faces wait for a name. That line opens the faces of this video.
- Press **Add to album** to place it in the album. When the picture check holds a video, the button is **Allow this video**. A private video asks you to tick a confirmation; a video without a date asks for a day.
- **A date can be wrong.** When only the video file itself says when it was made, an administrator who opens the video in the album reads "Date from the file, may be wrong". A camera whose clock was never set (1 January 2000, for example) counts as having no date.
- Press **Set aside** to keep it out of the album. Its files are deleted after 30 days.
- For cleared videos that only lack names, **Add videos without names** adds up to 12 at a time without names, also without the suggested ones, and leaves out a card on which you chose a name (**Undo all** takes them back while the page stays open; after a reload, undo one step at a time). Held videos and copies of hidden videos are never included.
- **Many videos without your family?** "No face found" and "Only people outside the family" show how many there are. Press **Look through them**, tick the videos you do not want, and press **Set aside those I ticked**. **Tick all on this page** helps with many. Look at the pictures first: somebody seen from behind or far away can be in them. You can undo the step for 30 days, the newest step first. After that the files are deleted from the album. The originals stay with the person who sent them.
- **Correct a name later:** "In the album with names chosen by hand" shows the videos for which you or another administrator chose names. Press **Look through them**, change the names and press **Save names**. "In the album without names" shows the videos in the album in which nobody is named yet, with the same buttons. Only the names change: the video stays in its event. The same is behind **Correct names** at a video in **Recognition → Results**. A name that cannot be pressed comes from the import or from a face; correct it there.
- If an import asked for **At least two** family members, those videos stay out of the list at first and the page shows how many wait. Press **Show them** to list them at the end and add one or all on the page with their own button (with fewer than two names the rule of two is not checked, and the page says so). Choose two people on the card, or name two people in **Faces in videos** so they enter their events automatically. **Add videos without names** never includes them.
- The last action can be undone.

## 6. Faces in videos

Open **Admin → Recognition → People** and scroll to **Faces in videos**. Repeat appearances of one person in the same video share one question.

- **Naming somebody:** press **Play from here** to see the face in context, pick the person (for example Lia or Dad), and save. For a video already in the album, **Save name in album** updates it where it is. **Undo** beside "Saved." takes back the last answer.
- **"Is this the right person?":** the album compares a face with the confirmed faces of your photos and other videos, and may suggest a name. **Yes** saves it. When it is wrong, pick another person. A suggestion is only a question: until you answer, the face has no name.
- **Automatic names for faces:** this is a second way, beside the videos that the album adds by itself, and only for a person who is in very many videos. An administrator answers at least 100 questions about that person under **Results** (the accuracy test). When every answer is right, **Turn on video names** lets the album name that person in videos. It can be turned off at any time.
- **Putting a stranger aside:** press **Not a family member**. That face does not teach anything and does not count toward **At least two**. Open the **Not a family member** tab and press **Return to review** if you change your mind.
- **Four tabs:** **Waiting to be named** (longest-seen faces first), **With a name** (pick another person or **No name** to fix a mistake), **Not a family member**, and **Videos to add**.
- **Adding named videos:** open **Videos to add** and press **Add this video to the album** to confirm the saved names. A video without a date is not listed there; give it a day in **Videos to check** first, and its saved names carry over.
- **"At least two":** when an import asked for two family members, saving the second different person's name sends the video straight to its event (no **Undo** here). Repeat appearances of one person count once. A video with no usable face stays private.

## 7. Backups, and what happens to a deleted video

- **What backups copy:** daily backups include finished videos—both originals and copies for watching—and their posters. Videos still arriving or still being processed are skipped until finished; after a restore, resend them from the import app.
- **First backup and small disks:** the first backup with videos can take hours and a lot of space. Before any video is backed up, **Admin → Settings → Backup** shows how many videos are due and their total size. If the backup disk is too small for all videos, the album still backs up the database, all photos, all video posters, and the smallest videos that fit, keeping room for future photos and databases. **Admin → Settings → Backup**, Overview, and **Is everything ready?** show how many videos were left out and how much space is missing. After a restore from that backup, missing videos still show their posters; resending the same file from an import app puts it back in its old event.
- **Set-aside videos:** the files of a video set aside in **Videos to check** are deleted after 30 days, and the next backup removes them too. Set-aside photos stay on the server. To free the space at once, open **Hidden photos and videos** on the admin page and delete them for good.
- **Hidden videos:** a video that somebody removed from its event waits in **Admin → Photo tools → Hidden photos and videos**, where an administrator can play it, return it or delete it.
- **Deleted videos:** **Delete for good** in **Admin → Photo tools → Hidden photos and videos** deletes the video files and records permanently (no undo), removes them from the next backup, and keeps the same file from being uploaded again.

## 8. What does not work yet

- **Sound is not checked:** privacy and document checks look at still pictures from a video, never the audio.
- **Some photo tools skip videos:** similar-photo stacking, photo rotation, document and privacy rechecks after import, and printing leave videos out. A video is used as an event cover only when the event has no photos.
- **Mac app:** Apple Photos people labels do not filter videos, **Local copies** and **Library check** cover photos only, and a video edited in Photos after import is not sent again.
- **Windows app:** manual tagging in a plain folder works for photos only, and an unfinished photo import must finish before you can choose videos.
- **HDR colours without `zscale`:** if FFmpeg lacks HDR filters, HDR videos play with paler colours.
- **Small home servers:** video speed has been measured only on the slower cores of a new Mac, not on a real small computer.
