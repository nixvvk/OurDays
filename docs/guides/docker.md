---
title: Our Days in Docker
summary: Step-by-step family guide to the album in a container, from the first start to the other devices at home, backups, updates, going back and moving to another computer.
type: flow
audience: [family, admin, agent]
sources: [Dockerfile, compose.yaml, compose.linux.yaml, album/container.py, docs/reference/commands.md, docs/flows/backup-and-restore.md]
verified: 24e7c0af
---

# Our Days in Docker

> [!WARNING]
> **Never forward the album's port on your router, and never put it behind a public tunnel.** The album is for your home only. In Docker on a Mac or a Windows PC it cannot even be sure that a caller is at home.

Docker is one of three ways to run the album. Choose it when Docker is already part of your home, for example on a small Linux server. On an ordinary Mac or PC the [automatic start](../Home-service.md) needs less: no Docker, and it goes back by itself when an update fails.

| | |
|---|---|
| **Works on** | Docker on Linux, and Docker Desktop on a Mac or a Windows PC, with an Intel, AMD or ARM processor of 64 bits. |
| **Tried by our checks** | Linux on Intel and ARM, at every change of these files. Docker Desktop has not been tried yet: [tell us how it goes](../../album/SETUP.md#tell-us-how-it-went). |
| **You need** | Docker with Compose (`docker compose version` shows 2.24 or newer), Git, at least **2 GB of memory** for local recognition (1 GB works for photos and one video at a time, with little headroom left; see [speed measurements](../reference/speed.md#on-a-small-computer-with-recognition-on)), and about 5 GB of free disk for the program and its models (FFmpeg and Tesseract are already inside the image). Your photos come on top. For non-Docker requirements see [What you need](../../album/SETUP.md#what-you-need). |
| **Downloads** | About 1 GB in all for the first start: some 220 MB for the program itself, then 800 MB of models and their packages. Read [what the models are and their licences](../../album/SETUP.md#what-setup-downloads) first. In Docker the album does not start without them, because they check every photo for private pictures and documents. |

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

```sh
git clone https://github.com/nixvvk/OurDays.git
cd OurDays
mkdir backup
docker compose up -d
docker compose logs -f album
```

The first start takes some minutes. On the first start, Docker may print `pull access denied for ourdays-album ... may require 'docker login'` before building the image locally — this is not a login problem; wait for the build to finish. Meanwhile the address shows "still preparing". When the album is ready, the log shows a **setup code**. Ctrl+C leaves the log; the album goes on.

1. On the same computer, open `http://localhost:8770/admin.html`.
2. Enter the code, your name and a password of your own. You are now the first administrator. The code works once.
3. Answer the questions of the welcome page.

The album starts again by itself with Docker. In Docker Desktop, switch on that it starts when you sign in.

**On a Linux computer** the album runs as user 1000. When your own user has another number (`id -u` shows it), give that user the backup folder: `sudo chown 1000 backup`. The album writes `backup/album-backup` readable only by user 1000, so on the host another user needs `sudo` to list or copy it (for example `sudo ls backup/album-backup` or `sudo cp -a backup/album-backup /path/to/copy`); `docker compose exec album python restore_check.py ...` runs inside the container as user 1000 and needs no `sudo`.

## 2. Open it on the other devices

So far only this computer can open the album.

1. Find this computer's address at home, for example 192.168.1.20. Tell the router to keep it the same.
2. In the folder `OurDays`, make a file named `.env` with this line, and your own address:

   ```
   OURDAYS_HOME_ADDRESS=192.168.1.20
   ```

3. **Docker on a Linux computer:** add a second line. The album then sees who calls it and answers only your home.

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

   A path with spaces needs no quotes: `OURDAYS_BACKUP=/Volumes/My Disk/OurDays`. On Windows write it with `/`: `OURDAYS_BACKUP=D:/Backup/OurDays`. Without this line the album uses the folder `backup` in `OurDays`.
2. On the admin page (**Admin → Settings → Backup**), write `/data/backup` as the backup folder. The album then copies itself there once a day.
3. After the first backup, let the album check it:

   ```sh
   docker compose exec album python restore_check.py --backup /data/backup/album-backup --scratch /data/readers/tmp
   ```

   Six numbers mean that this backup can be restored. The check needs free space for a second copy of the album.

In a container, two folders of one disk can look like two disks. The album says so on the admin page. Make sure yourself that the folder is on another disk (for a computer with only one disk, see [single-disk backup advice](../flows/backup-and-restore.md#if-the-album-computer-has-only-one-disk)).

## 4. Update

1. Open **Admin → Settings → Backup** (on Preview 5: **Admin → Backup**), press **Back up now**, and wait until it is done.
2. Write down the version you have: `git rev-parse --short HEAD`.

**Updating from Preview 5 to Preview 6:** `compose.yaml` adds a second port (`8780/tcp`, `OURDAYS_APPS_PORT`) for connected Mac and Windows import apps. Check these before step 3:
- On a Linux computer with a firewall, allow `8780/tcp` from your home network alongside `8770/tcp`.
- If another program on the computer already uses `8780`, `docker compose up -d --build` stops with `"port is already allocated"`: add `OURDAYS_APPS_PORT=8790` to `.env` and run `docker compose up -d` again.
- If you keep your own edited `compose.yaml` instead of pulling the new one, **Computers that send photos** will say `"Docker does not open the port for the apps. Add both OURDAYS_APPS_PORT lines (under environment: and ports:) to compose.yaml and start the album again"`. Add **both** lines to `compose.yaml` (one under `environment:` and one under `ports:`), then run `docker compose up -d`:

```yaml
    environment:
      OURDAYS_APPS_PORT: "${OURDAYS_APPS_PORT:-8780}"
    ports:
      - "${OURDAYS_HOME_ADDRESS:-127.0.0.1}:${OURDAYS_APPS_PORT:-8780}:${OURDAYS_APPS_PORT:-8780}"
```

3. Get the new version and start it:

   ```sh
   git pull --ff-only
   docker compose up -d --build
   ```

   If `git pull --ff-only` says `"You are not currently on a branch"` (for example if you checked out a release tag or used `git switch --detach`), run `git switch main` first, then `git pull --ff-only`. After `docker compose up -d --build` finishes, wait a few seconds for the album to start (downloaded models stay in Docker and are not downloaded again); `docker compose logs -f album` shows when it is running.
4. Open the album. Photos, people and sign-ins are as before.

Your settings are in `.env`, which an update never touches.

The album never updates itself.

**To go back:** run `git switch --detach` with the version you wrote down, then `docker compose up -d --build`. When the newer version has already changed the database, the older one refuses to open it and says so in the log. Then restore the backup from before the update, as [below](#5-restore-a-backup-or-move-the-album). To follow new versions again later, run `git switch main`.

## 5. Restore a backup, or move the album

The same steps bring an album back after a loss, move it to a new computer, and move an album from outside Docker into Docker. You need the backup folder, with `album-backup` inside.

1. On a new computer, do the first three commands of [step 1](#1-start-the-album). Do not start the album yet. Write the file `.env` again, as in [step 2](#2-open-it-on-the-other-devices), with the address of the new computer. An album that used HTTPS needs `OURDAYS_HTTPS=1` there too.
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
| "bind source path does not exist" | The backup folder is missing. Make it (`mkdir backup`), or correct `OURDAYS_BACKUP` in `.env`. |
| The page says "still preparing" for more than half an hour | `docker compose logs album` shows why. After a failed download the album tries again by itself. |
| "port is already allocated" or "address already in use" | Another program uses 8770 or 8780. Write `OURDAYS_PORT=8771` (for the album) or `OURDAYS_APPS_PORT=8790` (for connected import apps) into `.env` and start again. |
| "Docker does not open the port for the apps" | Your `compose.yaml` is missing the two `OURDAYS_APPS_PORT` lines (under `environment:` and under `ports:`, see [step 4](#4-update)). Update `compose.yaml` from the current release (or add both lines) and run `docker compose up -d`. |
| `http://localhost:8770` does not open any more | After [step 2](#2-open-it-on-the-other-devices) the album answers only at its home address. Use that one on this computer too. |
| A phone cannot open the album | Check `OURDAYS_HOME_ADDRESS`, that the phone is in the same Wi-Fi and not in the guest network, and the firewall of the computer. |
| "cannot assign requested address" | The computer has another address now. Correct `.env`. |
| The backup folder cannot be written | On Linux: `sudo chown 1000` on that folder. In Docker Desktop: share the folder in its settings. |
| You forgot the password | `docker compose exec album python home_album.py add-admin NAME --folder /data/album` sets a new one. |

## Licences and source code

Our Days is MIT-licensed; the Docker image also contains Debian, Python, FFmpeg (GPL), Tesseract (Apache-2.0), Pillow (MIT-CMU and FreeType), and `pillow-heif` (BSD-3-Clause wrapper with LGPLv3 `libheif`/`libde265` and GPL-2.0-or-later `libx265`). Inside the image, you can read `/opt/ourdays/LICENSE`, `/opt/ourdays/THIRD-PARTY-NOTICES.md`, `/usr/share/common-licenses/`, `/usr/share/doc/*/copyright`, and the `.dist-info/licenses/` directories under `/usr/local/lib/python3.12/site-packages/`. See [THIRD-PARTY-NOTICES.md](../../THIRD-PARTY-NOTICES.md) for the full list.

When ready-made images are published on GitHub Container Registry (`ghcr.io/nixvvk/ourdays:<version>`), each tag has a matching companion source image at `ghcr.io/nixvvk/ourdays:<version>-source` containing the exact matching source code and licence notices. Keep each `<version>-source` image available for as long as the matching runtime image can be downloaded, and for three years after the runtime image is retired.

Related: [commands](../reference/commands.md#albumcontainerpy-dockerfile-and-composeyaml), [set up without Docker](../../album/SETUP.md), [backup and restore](../flows/backup-and-restore.md), [first import](../flows/import.md), [connect a computer](connect-a-computer.md).
