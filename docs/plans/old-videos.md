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
- **DVD, tape and older camcorders** hold two half pictures in one. Shown as they are, everything that moves has teeth. FFmpeg joins them with its filter `bwdif`. In a clip of 500 such pictures in 1080i, its own detector found all 500 before and 4 after, and reading the clip did not take longer. On slow cores this still has to be measured, with one minute of DVD and one of DV.
- **A cut file** gives a copy of the part that is left, or is refused as damaged. Most spoiled files are refused too. In some the program fails, and then the album tries three times and gives up. None of them stopped the trial.
- **The album found the length of every whole file.** A Mac cannot open AVI or MKV itself, and the Windows app reads only the length of MOV and MP4.
- **A date is mostly missing.** Few of these formats have a place for it.

## 2. Which formats

| Take | Endings | Why |
|---|---|---|
| Yes | `avi`, `divx`, `3gp`, `3g2`, `wmv`, `asf`, `mpg`, `mpeg`, `mts`, `m2ts`, `dv`, `mkv`, `webm` | Cameras, phones and camcorders of a family, and files that somebody converted from them. |
| No | `vob` | A DVD cuts its film into parts of 1 GB, often in the middle of a scene, without a date. The guide says how to make one file of it. |
| No | `flv`, `ogv` | From web pages, not from cameras. Each needs a reader of its own, and each reader is one more way in for a harmful file. |

The apps go on counting the three that stay out.

**Only named readers.** The first bytes of the file choose the reader, from a closed list in the code. The same list serves the poster, the copy, the pictures and the faces. A reader that opens other files or addresses never gets on it: playlists, `concat`, HLS, DASH, image sequences. A test sends such a file under the name `film.avi`, and the album refuses it.

**A reader that crashes** gets one more try and not two, when it fails at once and in the same way.

## 3. The import contract

The version stays `1`. Nothing in the request changes for a video with a sure date.

| Field | Change |
|---|---|
| `formats` in `info` | Gets the new endings, but only those that the FFmpeg of this album can read. |
| `fileTime: true` in `info` | New: the album knows the next field. |
| `fileTime` at the start of a transfer | New and optional: the last change of the file, with an offset. Only when the app knows no other date. |
| `seconds` | Stays optional. An app that does not know the length leaves it out. |

| | Album of Preview 5 | Newer album |
|---|---|---|
| **App of Preview 5** | As now. | The album names more formats. The app offers only MOV, MP4 and M4V, and goes on counting the others. |
| **Newer app** | The album names three formats and no `fileTime`. The app sends only those three, without the new field, and counts the others as now. | Everything on this page. |

An album of Preview 5 refuses a request with an unknown field, so the app has to look at `fileTime: true` first.

## 4. The date

In this order:

1. Apple's date in the file.
2. The date that the app sends, from Google or from the photo library.
3. The date of recording in the file. **A guess.**
4. `fileTime`. **A guess.** Copying a file often changes it.
5. Nothing. The video waits in **Videos to check** and asks for the day, as today.

**A camera without a set clock** is no source. These count as no date, in the file and in `fileTime`, for MP4 and MOV too:

- 1 January of 1970, 1980 or 2000;
- a day in the future;
- a day before 1990, because no camera wrote such a file then.

A date that the app sends from Google or the photo library stays as it is: a person can have set it there, for a film from 1975 for example.

**What the family sees.** A guess never puts one of the new videos into an event by itself. The video waits in **Videos to check** with the day filled in and the words "This day is a guess. Please check it." An administrator keeps or changes the day. After that it counts as given by an administrator, and nobody else has to know.

MP4 and MOV go into events as in Preview 5, also with a date of kind 3. The album marks these dates today but shows it nowhere. The viewer then says "Date from the file, may be wrong" to administrators.

## 5. The length, before sending

- The apps read the length of AVI from its first bytes. 3GP they can read already, once they look at it.
- For WMV, MPG, MTS, DV and MKV the app does not know it. It says so before sending: "Length not known: N, together 3.2 GB. To send them, include videos longer than 10 minutes." Without that tick they stay out, as in the Windows app today.
- The album finds the length after the video has arrived. It refuses nothing for being long, as today.

## 6. The picture

- **Half pictures** are joined in the copy for watching when the file says that it has them. DV always has them. The original stays as it is. The checks and the faces use the copy, so they get whole pictures too.
- **Very small pictures,** for example 176 × 144 from an old phone, are never enlarged in the copy. The viewer now fills the screen with any video. A small one should be shown at no more than three times its own size, on the album page and on the TV.
- **Faces and private pictures** are harder to see in so few points. The checks run as for every video. Before part 1 is merged, the private check and the face reader have to be measured on clips made that small. If the private check finds clearly less, small videos always wait for an administrator.

## 7. What stays

The limits of size (4 GB), length and memory, one video at a time, the private check, and the original as it arrived. Tape is large: 4 GB of DV are about 20 minutes. Both previews count a larger file among the videos that are left out.

## 8. In this order

1. The album: readers, joined half pictures, small pictures, `formats`, refusals in plain words.
2. The date: `fileTime`, guesses in **Videos to check**, the words in the viewer.
3. The apps: which files they offer, the length of AVI, the preview.

Each part is a pull request of its own. They wait as drafts until Preview 5 is out.
