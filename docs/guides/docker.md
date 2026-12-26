---
title: Our Days in Docker
summary: Step-by-step family guide to the album in a container, from a demo in one line and the first start to the other devices at home, backups, updates, going back and moving to another computer.
type: flow
audience: [family, admin, agent]
sources: [Dockerfile, docker/compose.yaml, compose.yaml, compose.linux.yaml, album/container.py, docs/reference/commands.md, docs/flows/backup-and-restore.md]
verified: 29b163a5
---

# Our Days in Docker

> [!WARNING]
> **Never forward the album's port on your router, and never put it behind a public tunnel.** The album is for your home only. In Docker on a Mac or a Windows PC it cannot even be sure that a caller is at home.

**Only want a look first?** This one line shows an album of a made-up family. Open `http://localhost:8770` when it says that it is running, and stop it with Ctrl+C. It downloads about 250 MB and keeps nothing. If Docker does not find the image, see the note in [step 1](#1-start-the-album).

```sh
docker run --rm -p 127.0.0.1:8770:8770 ghcr.io/nixvvk/ourdays:v0.1.0-preview.6 demo
```

**Want your own album?** One short file and three commands: [start the album](#1-start-the-album).

Docker is one of three ways to run the album. Choose it when Docker is already part of your home, for example on a small Linux server. On an ordinary Mac or PC the [automatic start](../Home-service.md) needs less: no Docker, and it goes back by itself when an update fails.

| | |
|---|---|
| **Works on** | Docker on Linux, and Docker Desktop on a Mac or a Windows PC, with an Intel, AMD or ARM processor of 64 bits. |
| **Tried by our checks** | Linux on Intel and ARM, at every change of these files. **Not tried yet:** Docker Desktop on a Mac or a PC, and a NAS. [Five minutes of yours help](try-docker.md). |
| **You need** | Docker with Compose (`docker compose version` shows 2.24 or newer), at least **2 GB of memory** for local recognition (1 GB works for photos and one video at a time, with little headroom left; see [speed measurements](../reference/speed.md#on-a-small-computer-with-recognition-on)), and about 5 GB of free disk for the program and its models (FFmpeg and Tesseract are already inside the image). Your photos come on top. For non-Docker requirements see [What you need](../../album/SETUP.md#what-you-need). |
| **Downloads** | About 1 GB in all for the first start: some 250 MB for the program itself, then 800 MB of models and their packages. Read [what the models are and their licences](../../album/SETUP.md#what-setup-downloads) first. In Docker the album does not start without them, because they check every photo for private pictures and documents. |

```mermaid
flowchart LR
    A["1. Start: docker compose up"] --> B["2. Open it on the other devices"]
    B --> C["3. Switch the backup on"]
    C --> D["Add photos"]
    D --> E["4. Update: backup first"]
    E --> D
    C --> F["5. Restore on a new computer"]
```

## 1. Start the album

You need one file, [`docker/compose.yaml`](../../docker/compose.yaml), in a folder of its own, and beside it an empty folder `backup`:

```sh
mkdir -p ourdays/backup
cd ourdays
curl -fLO https://raw.githubusercontent.com/nixvvk/OurDays/main/docker/compose.yaml
docker compose up -d
docker compose logs -f album
```

On Windows write `curl.exe` instead of `curl`.

> [!NOTE]
> **"manifest unknown", "denied" or "unauthorized"?** Then Docker cannot get the ready image of this version. First compare the version in your `compose.yaml` with the [releases](https://github.com/nixvvk/OurDays/releases): a new image can come some hours after its release. You need not wait. This command builds the image on your computer, under the same name, and needs no Git. Afterwards the demo and `docker compose up -d` work as written here:
>
> ```sh
> docker build -t ghcr.io/nixvvk/ourdays:v0.1.0-preview.6 "https://github.com/nixvvk/OurDays.git#v0.1.0-preview.6"
> ```

The first start takes some minutes, because the album downloads its models. Meanwhile the address shows "still preparing". When the album is ready, the log shows a **setup code**. Ctrl+C leaves the log; the album goes on.

1. On the same computer, open `http://localhost:8770/admin.html`.
2. Enter the code, your name and a password of your own. You are now the first administrator. The code works once.
3. Answer the questions of the welcome page.

The album starts again by itself with Docker. In Docker Desktop, switch on that it starts when you sign in.

**On a Linux computer** the album runs as user 1000. When your own user has another number (`id -u` shows it), give that user the backup folder: `sudo chown 1000 backup`. The album writes `backup/album-backup` readable only by user 1000, so on the host another user needs `sudo` to list or copy it (for example `sudo ls backup/album-backup` or `sudo cp -a backup/album-backup /path/to/copy`); `docker compose exec album python restore_check.py ...` runs inside the container as user 1000 and needs no `sudo`.

## 2. Open it on the other devices

So far only this computer can open the album.

1. Find this computer's address at home, for example 192.168.1.20. Tell the router to keep it the same.
2. Beside `compose.yaml`, make a file named `.env` with this line, and your own address:

   ```
   OURDAYS_HOME_ADDRESS=192.168.1.20
   ```

3. **Docker on a Linux computer:** fetch a second file, and add a second line to `.env`. The album then sees who calls it and answers only your home.

   ```sh
   curl -fLO https://raw.githubusercontent.com/nixvvk/OurDays/main/compose.linux.yaml
   ```

   ```
   COMPOSE_FILE=compose.yaml:compose.linux.yaml
   ```

   Leave this line out in Docker Desktop, and when Docker itself runs inside a container of Proxmox (LXC). The album does not see the real network card there, and `compose.linux.yaml` refuses to start. The first line alone works. We have not tried Proxmox ourselves.
4. Run `docker compose up -d` again. The log shows the addresses for the family, the apps and the TV.

From now on, use the home address on this computer too, for example `http://192.168.1.20:8770/admin.html`. `http://localhost:8770` no longer opens.

**On Windows use Docker Desktop.** Docker installed inside WSL without Docker Desktop is not supported: it usually has an address of its own, so it cannot use the home address of the PC.

**Encrypted connections and connected computers:** `OURDAYS_HTTPS=1` in `.env` turns HTTPS on. Each device then has to trust the album's own certificate, and the album keeps HTTPS for good. Read [Built-in HTTPS](../../album/SETUP.md#built-in-https) first. Without HTTPS, somebody on your Wi-Fi could read a password. When an album runs without HTTPS, connected Mac and Windows import apps use a second encrypted port (`8780/tcp` by default, set with `OURDAYS_APPS_PORT` and already published in `compose.yaml`); on a Linux computer with a firewall, allow `8780/tcp` from your home network alongside `8770/tcp`. See [Connect a computer](connect-a-computer.md).

All settings are in [commands](../reference/commands.md#docker-on-the-home-network).

## 3. Switch the backup on

The photos live in a volume of Docker, not in a folder you can see. So a backup matters even more here.

1. Choose a folder on **another disk**. It must exist, and in Docker Desktop it must be shared with Docker. Write its full path into `.env`, then run `docker compose up -d`:

   ```
   OURDAYS_BACKUP=/Volumes/Disk/OurDays
   ```

   A path with spaces needs no quotes: `OURDAYS_BACKUP=/Volumes/My Disk/OurDays`. On Windows write it with `/`: `OURDAYS_BACKUP=D:/Backup/OurDays`. Without this line the album uses the folder `backup` beside `compose.yaml`.
2. On the admin page (**Admin → Settings → Backup**), write `/data/backup` as the backup folder. The album then copies itself there once a day.
3. After the first backup, let the album check it:

   ```sh
   docker compose exec album python restore_check.py --backup /data/backup/album-backup --scratch /data/readers/tmp --report-dir /data/album
   ```

   Six numbers mean that this backup can be restored. **Admin → Settings → Is everything ready?** then shows **Last restore check** as done. It counts for this one backup: after the next daily backup the page says "Check needed" again, with the day of your last check. You need not repeat it every day; do it again after an update, for example. The check needs free space for a second copy of the album.

In a container, two folders of one disk can look like two disks. The album says so on the admin page. Make sure yourself that the folder is on another disk (for a computer with only one disk, see [single-disk backup advice](../flows/backup-and-restore.md#if-the-album-computer-has-only-one-disk)).

## 4. Update

1. Open **Admin → Settings → Backup**, press **Back up now**, and wait until it is done.
2. In `compose.yaml`, write the new version behind the last colon of the line `image:`. The versions are on the [releases page](https://github.com/nixvvk/OurDays/releases). Remember the old one.
3. Run `docker compose up -d`. Docker downloads the new version and starts it. Models that did not change are not downloaded again.
4. Open the album. Photos, people and sign-ins are as before.

When the release notes say that `compose.yaml` itself has changed, download the file again instead of step 2. Your settings are in `.env`, which an update never touches. The album never updates itself.

**To go back:** write the old version into the line `image:` and run `docker compose up -d`. When the newer version has already changed the database, the older one refuses to open it and says so in the log. Then restore the backup from before the update, as [below](#5-restore-a-backup-or-move-the-album). Preview 6 is the first version with a ready image.

## 5. Restore a backup, or move the album

The same steps bring an album back after a loss, move it to a new computer, and move an album from outside Docker into Docker. You need the backup folder, with `album-backup` inside.

1. On a new computer, make the folder and fetch `compose.yaml` as in [step 1](#1-start-the-album), also `compose.linux.yaml` if you used it. Do not start the album yet. Write the file `.env` again, as in [step 2](#2-open-it-on-the-other-devices), with the address of the new computer. An album that used HTTPS needs `OURDAYS_HTTPS=1` there too.
2. Write the folder that holds the backup into `.env`, as in [step 3](#3-switch-the-backup-on): `OURDAYS_BACKUP=` and its path. On Linux, a backup that another user made, for example an album outside Docker, must belong to user 1000 first: `sudo chown -R 1000` on its `album-backup`.
3. Restore it, then start the album:

   ```sh
   docker compose run --rm album --restore /data/backup
   docker compose up -d
   ```

   The first command checks the backup, copies it, and says how many photos and events came back. It never changes the backup.
4. Sign in with your old password. When everything looks right, write `/data/backup` as the backup folder on the admin page again.

**When this computer already has an album in Docker,** even an empty one, the restore stops and changes nothing. Restore beside it instead: run `docker compose down`, add the line `COMPOSE_PROJECT_NAME=ourdays2` to `.env`, and go on with step 3. Keep that line from then on. The restored album downloads its models again at the first start, about 800 MB. The old album stays in Docker, unused, and its photos still need their space. Remove it only when you are sure: `docker volume ls` shows it as `ourdays_album`.

More about what is checked: [Backup and restore](../flows/backup-and-restore.md#restore-for-real).

## 6. Stop it or remove it

| Command | What happens |
|---|---|
| `docker compose stop` | The album stops. Everything stays. |
| `docker compose down` | The container is removed. Photos and models stay, and `docker compose up -d` brings the album back. |
| `docker compose down -v` | **Deletes the album with all its photos for good.** Only for an album you no longer want. |

Commands that clean up Docker, such as `docker volume prune -a` or "Clean / Purge data" in Docker Desktop, can delete the photos too.

## If something goes wrong

| What you see | What to do |
|---|---|
| "manifest unknown", "denied" or "unauthorized" for `ghcr.io/nixvvk/ourdays` | The version in `compose.yaml` has a typing mistake, or the ready image of a new release is not there yet. You can build it yourself: see the note in [step 1](#1-start-the-album). |
| "bind source path does not exist" | The backup folder is missing. Make it (`mkdir backup`), or correct `OURDAYS_BACKUP` in `.env`. |
| The page says "still preparing" for more than half an hour | `docker compose logs album` shows why. After a failed download the album tries again by itself. When you [ask us](talk-to-us.md), copy only the lines that the log offers for it. |
| "port is already allocated" or "address already in use" | Another program uses 8770 or 8780. Write `OURDAYS_PORT=8771` (for the album) or `OURDAYS_APPS_PORT=8790` (for connected import apps) into `.env` and start again. |
| "Docker does not open the port for the apps" | Your `compose.yaml` is missing the two `OURDAYS_APPS_PORT` lines (under `environment:` and under `ports:`, see [update your own build](#update-your-own-build)). Fetch the current `compose.yaml` (or add both lines) and run `docker compose up -d`. |
| `http://localhost:8770` does not open any more | After [step 2](#2-open-it-on-the-other-devices) the album answers only at its home address. Use that one on this computer too. |
| Opening `http://<server>:8770` from another device says "This album answers this computer only" | `OURDAYS_HOME_ADDRESS` is still empty. Set it to the server's local IPv4 address and restart the container (see [step 2](#2-open-it-on-the-other-devices)). |
| "cannot write to /data/album" or running under another user (`--user 99:100`, `--user 568:568`) | Use named volumes for `/data/album` and `/data/readers` (Docker gives them to the default uid 1000 automatically), or pass `--user UID:GID` matching the owner of your host folders. When the folder belongs to the container's UID, Our Days tightens `/data/readers` to `0700` on its own. |
| A phone cannot open the album | Check `OURDAYS_HOME_ADDRESS`, that the phone is in the same Wi-Fi and not in the guest network, and the firewall of the computer. |
| "cannot assign requested address" | The computer has another address now. Correct `.env`. |
| The backup folder cannot be written | On Linux: `sudo chown 1000` on that folder. In Docker Desktop: share the folder in its settings. |
| You forgot the password | `docker compose exec album python home_album.py add-admin NAME --folder /data/album` sets a new one. |

## Build it yourself, with Git

For developers, and for albums that started before the ready image. The [`compose.yaml`](../../compose.yaml) in the repository builds the image from the files around it:

```sh
git clone https://github.com/nixvvk/OurDays.git
cd OurDays
mkdir backup
docker compose up -d
docker compose logs -f album
```

Docker may print `pull access denied for ourdays-album ... may require 'docker login'` before it builds. This is not a login problem; wait for the build to finish. Everything else in this guide is the same, except the update.

### Update your own build

1. Back up, as in [step 4](#4-update), and write down the version you have: `git rev-parse --short HEAD`.
2. Get the new version and start it:

   ```sh
   git pull --ff-only
   docker compose up -d --build
   ```

   If `git pull --ff-only` says `"You are not currently on a branch"` (for example if you checked out a release tag or used `git switch --detach`), run `git switch main` first, then `git pull --ff-only`. After `docker compose up -d --build` finishes, wait a few seconds for the album to start (downloaded models stay in Docker and are not downloaded again); `docker compose logs -f album` shows when it is running.

**Updating from Preview 5 to Preview 6:** `compose.yaml` adds a second port (`8780/tcp`, `OURDAYS_APPS_PORT`) for connected Mac and Windows import apps. Check these first:
- On a Linux computer with a firewall, allow `8780/tcp` from your home network alongside `8770/tcp`.
- If another program on the computer already uses `8780`, `docker compose up -d --build` stops with `"port is already allocated"`: add `OURDAYS_APPS_PORT=8790` to `.env` and run `docker compose up -d` again.
- If you keep your own edited `compose.yaml` instead of pulling the new one, **Computers that send photos** will say `"Docker does not open the port for the apps. Add both OURDAYS_APPS_PORT lines (under environment: and ports:) to compose.yaml and start the album again"`. Add **both** lines to `compose.yaml` (one under `environment:` and one under `ports:`), then run `docker compose up -d`:

```yaml
    environment:
      OURDAYS_APPS_PORT: "${OURDAYS_APPS_PORT:-8780}"
    ports:
      - "${OURDAYS_HOME_ADDRESS:-127.0.0.1}:${OURDAYS_APPS_PORT:-8780}:${OURDAYS_APPS_PORT:-8780}"
```

**To go back:** run `git switch --detach` with the version you wrote down, then `docker compose up -d --build`. When the newer version has already changed the database, the older one refuses to open it and says so in the log. Then restore the backup from before the update, as in [step 5](#5-restore-a-backup-or-move-the-album). To follow new versions again later, run `git switch main`.

### Change to the ready image

The album stays where it is: both files use the same volumes of Docker.

1. Back up, as in [step 4](#4-update). The ready image must not be older than your own build, otherwise it may refuse the database. If you follow `main`, wait for the next release.
2. Make a new folder and fetch `compose.yaml`, as in [step 1](#1-start-the-album). Do not start it yet.
3. Copy your `.env` into the new folder. If it has no line `OURDAYS_BACKUP=`, add one with the full path of your folder `backup`. If it names `compose.linux.yaml`, fetch that file too. If you use a `family.json` of your own, copy it and its line in `compose.yaml` too.
4. In the old folder run `docker compose down`, **never with `-v`**. In the new folder run `docker compose up -d`.
5. Open the album. When everything is there, the old folder is no longer needed, except for the backups in it.

## Licences and source code

Our Days is MIT-licensed; the Docker image also contains Debian, Python, FFmpeg (GPL), Tesseract (Apache-2.0), Pillow (MIT-CMU and FreeType), and `pillow-heif` (BSD-3-Clause wrapper with LGPLv3 `libheif`/`libde265` and GPL-2.0-or-later `libx265`). Inside the image, you can read `/opt/ourdays/LICENSE`, `/opt/ourdays/THIRD-PARTY-NOTICES.md`, `/usr/share/common-licenses/`, `/usr/share/doc/*/copyright`, and the `.dist-info/licenses/` directories under `/usr/local/lib/python3.12/site-packages/`. See [THIRD-PARTY-NOTICES.md](../../THIRD-PARTY-NOTICES.md) for the full list.

Ready images are published on GitHub Container Registry (`ghcr.io/nixvvk/ourdays:<version>`). Each tag has a matching companion source image at `ghcr.io/nixvvk/ourdays:<version>-source` with the exact matching source code and licence notices. It stays available for as long as the image itself can be downloaded, and for three years after that.

You do not need the source code to use the album. To get it into a folder `ourdays-source` (about 1.5 GB):

```sh
docker create --platform linux/amd64 --name ourdays-source ghcr.io/nixvvk/ourdays:v0.1.0-preview.6-source -
docker cp ourdays-source:/ ourdays-source
docker rm ourdays-source
```

The source code is the same for every processor, so `linux/amd64` is right on an ARM computer too.

Related: [commands](../reference/commands.md#albumcontainerpy-dockerfile-and-composeyaml), [set up without Docker](../../album/SETUP.md), [backup and restore](../flows/backup-and-restore.md), [first import](../flows/import.md), [connect a computer](connect-a-computer.md), [try Docker for us](try-docker.md).
