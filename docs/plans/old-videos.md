---
title: "Old family videos: AVI, 3GP, MKV and others"
summary: Plan for the release after Preview 5. Which old video formats the album will take, what the import apps send, and how an uncertain date stays visible.
type: overview
audience: [developer, agent]
sources: [album/hosting/video_copies.py, album/hosting/videos.py, album/hosting/video_review.py, Sources/AlbumCore/FileVideos.swift, windows/Import/Movie.cs]
verified: 9afdfe1
---

# Old family videos: AVI, 3GP, MKV and others

**Planned, not built.** For the release after Preview 5. Until then the import apps count these videos and leave them out. Remove a section here when the page about that part describes it.

## 1. What a trial showed

Seventeen invented clips of six seconds, made with FFmpeg with the codecs of that time, went through the album's own code on a Mac:

- **The album can make the poster and the copy for watching from all of them:** AVI (MJPEG, DivX, MS MPEG-4), 3GP and 3G2 (H.263 with AMR sound, MPEG-4), WMV and ASF, MPG, VOB, MTS and M2TS, DV, FLV, OGV, MKV and WEBM. The album chooses the reader of FFmpeg from the first bytes. The name of the file says nothing.
- **3GP needs no change in the album.** It is the same container as MP4. Only the apps leave it out.
- **DVD, tape and older camcorders** hold two half pictures in one. The copy has to join them, or everything that moves has teeth.
- **A cut file** gives a copy of the part that is left, or is refused as damaged. Most spoiled files are refused too. In some the program fails, and then the album tries three times and gives up. None of them stopped the trial.
- **The album found the length of every whole file.** A Mac cannot open AVI or MKV itself, and the Windows app reads only the length of MOV and MP4.
- **A date is mostly missing.** Few of these formats have a place for it.

## 2. The import contract

Nothing in the request changes for a video with a sure date. The version stays `1`.

| Field | Change |
|---|---|
| `formats` in `info` | Gets the new endings: `3gp`, `3g2`, `avi`, `divx`, `mkv`, `webm`, `wmv`, `asf`, `mpg`, `mpeg`, `vob`, `mts`, `m2ts`, `dv`, `flv`, `ogv`. The album names only those that its FFmpeg can read. |
| `fileTime` in the start of a transfer | New and optional: the last change of the file, with an offset. Only for a video without any other date. The app sends it only to an album whose `info` has `"fileTime": true` in `video`. |
| `seconds` | Stays optional. An app that does not know the length leaves it out. |

- **An older app** sends the three formats it knows. Both apps compare that list with their own.
- **An older album** has the short list, so a new app does not send it the others. It counts them, as now.
- **The reason `format`** then means "not a video that this album can read".

## 3. The date

In this order:

1. Apple's date in the file, as today.
2. The date that the app sends: from Google, or from the photo library.
3. The date of recording in the file. **Uncertain**, as today.
4. `fileTime`. **Uncertain.** Copying a file often changes it.

A video whose only date is `fileTime` does not go into an event by itself. It waits in **Videos to check** with the day filled in and the words "This day is a guess from the file. Please check it." An administrator keeps or changes it. After that the date counts as given by an administrator.

An uncertain date from the file itself (3) places the video as today, for MP4 too. The card and the viewer then say "Date from the file, may be wrong".

## 4. The length

- The apps read the length of AVI from its first bytes, because AVI is the most common of these. 3GP they can read already.
- For the other formats the length is not known on the computer of the family. Such a video stays out until "Include videos longer than 10 minutes" is ticked, as in the Windows app today. The preview says so.

## 5. What stays

The limits of size (4 GB), length and memory, one video at a time, the private check of the pictures, and the original as it arrived. Tape is large: 4 GB of DV are about 20 minutes.

## 6. In this order

1. The album: readers, joined half pictures, `formats`, refusals in plain words.
2. The date: `fileTime`, the guess in **Videos to check**, the words in the viewer.
3. The apps: which files they offer, the length of AVI, the preview.

Each part is a pull request of its own. They wait as drafts until Preview 5 is out.
