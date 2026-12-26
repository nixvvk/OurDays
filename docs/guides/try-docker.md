---
title: Try Docker for us
summary: A five-minute list for a volunteer with Docker Desktop on a Mac or a Windows PC, or with a NAS. Our checks run on Linux only.
type: reference
audience: [contributor, admin]
sources: [docker/compose.yaml, Dockerfile, album/container.py, docs/guides/docker.md]
verified: 29b163a5
---

# Try Docker for us

Our automatic checks start the album in Docker on Linux, on Intel and ARM. **Nobody has told us yet how it goes on these computers:**

| Computer | What we would like to know |
|---|---|
| Docker Desktop on a Mac | Does the demo open? Does your own album open on a phone at home? |
| Docker Desktop on a Windows PC | The same, and whether the commands work in PowerShell as written. |
| A NAS (Synology, QNAP, Unraid, TrueNAS and others) | Whether its Docker takes the file, and what its memory allows. |

You need no photos: the first part shows a made-up family.

## Part 1: the demo, about five minutes

1. Write down the system and the version of Docker: `docker version` and `docker compose version`.
2. Run this line. When Docker does not find the image, use the note in [step 1 of the guide](docker.md#1-start-the-album) first.

   ```sh
   docker run --rm -p 127.0.0.1:8770:8770 ghcr.io/nixvvk/ourdays:v0.1.0-preview.6 demo
   ```

   On a NAS without a screen, open the demo through SSH from your computer: `ssh -L 8770:127.0.0.1:8770 you@nas`. The demo answers only to the name `localhost`.
3. Open `http://localhost:8770`. Do you see photos? Open an event and a photo.
4. Open `http://localhost:8770/tv.html` and use the arrow keys.
5. Press Ctrl+C in the terminal. Does it stop within some seconds? Is `docker ps -a` without it?

## Part 2: an album of its own, if you have more time

The first start downloads about 1 GB, so the time depends on your connection.

1. Follow [step 1 of the guide](docker.md#1-start-the-album) in a new folder. Does the page say "still preparing", and does the log show a setup code later?
2. Sign in and add one photo that is not private.
3. Follow [step 2](docker.md#2-open-it-on-the-other-devices). Does the album open on a phone in the same Wi-Fi?
4. Write `/data/backup` as the backup folder on the admin page and press **Back up now**. Is there a folder `album-backup` in `backup`?
5. Run `docker compose down`, then `docker compose up -d`. Is the photo still there?
6. To remove everything: `docker compose down -v`. **This deletes the album of this folder for good,** so do it only with the one you made for this test. If you already have an album in Docker on this computer, do part 1 only.

## Tell us

Open an [issue](https://github.com/nixvvk/OurDays/issues) with the system, the two versions, and the number of the first step that did not work, with the words that you saw. "Everything worked" helps just as much: then we can write that somebody has tried it.

Leave out addresses, names, passwords, the setup code and photos.
