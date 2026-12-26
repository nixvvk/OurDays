# Set up Our Days with an assistant

**For a family** — Give your agent the prompt below. It can start with the demo on one computer. You can decide about your library after seeing the album.

> Help me run Our Days from https://github.com/nixvvk/OurDays. Read AGENTS.md and docs/Agent-setup.md in my checkout. Check what is already installed. Start with fictional photos. Then help me set up the home album, the importer appropriate for my computer and the TV view. If I have a Samsung TV, help me build a launcher for my own album. Ask one question at a time when you need a decision. Leave passwords, signing and photo selection to me. Keep my album private. Finish with the addresses, restart instructions, backup status and anything you could not verify.

**For an agent** — Continue from the first step the household still needs. Follow their stated preferences and existing authorizations. The [home setup guide](../album/SETUP.md) covers the standard installation. The commands below use the repository root unless a step says otherwise.

| Goal | Start here | Done when |
| --- | --- | --- |
| See the idea safely | [Demo](#1-run-the-demo) | Fictional events and the TV page open on one computer |
| Start a family album | [Home server](#2-create-the-home-album) | A second device can open the same album and the owner can sign in |
| Connect an existing server | [Checks](#3-check-the-installation) | The intended origin passes the checks and the owner recognizes the album |
| Add photos | [Import](#4-test-one-small-import) | A reviewed batch lands in the expected events and a repeat avoids duplicates |
| Watch together | [TV](#5-set-up-the-tv) | A person can browse, play, pause and go back with the remote |
| Maintain a working setup | [Operations](#6-leave-a-restart-and-recovery-plan) | Data survives restart and the owner knows where the backup is |

## Fast path from a website link

You need a terminal on the owner's computer or a trusted host on their LAN. A chat-only assistant can guide the owner through the same steps. Never ask them to upload a library or publish a local port for access.

1. Ask whether the family already has an album. If so, skip the demo unless requested. Check that specific origin using section 3 and the matching installed revision. An importer is a client. It cannot provide the album service.
2. On a new machine check Git and Python 3.12, 3.13 or 3.14 with venv and pip. Python 3.15 does not work for an album yet. With the owner's permission install Python 3.14 or 3.13 beside it: [Mac with an Apple chip](https://www.python.org/ftp/python/3.14.11/python-3.14.11-macos11.pkg), [Mac with Intel](https://www.python.org/ftp/python/3.13.17/python-3.13.17-macos11.pkg), [Windows](https://www.python.org/ftp/python/3.14.11/python-3.14.11-amd64.exe). Then use `python3.14` for `python3`, or `py -3.14` on Windows. In a new workspace run `git clone https://github.com/nixvvk/OurDays.git`, then `cd OurDays`. Inspect the checkout and its instructions. Linux distributions may package venv separately. On Windows use `py` for `python3`.
3. For a **demo only**, run `python3 scripts/try-demo.py --install`. It downloads the two declared dependencies into a temporary environment. Use `--port 8872` for an occupied port. Keep the terminal and temporary login with the owner. For an unattended test add `--check`. It starts the real demo, runs the nine installation probes and exits. This checks only this computer. Stop the interactive demo before continuing.
4. For a **lasting album**, ask at Step 1 whether the household wants **automatic startup** at sign-in/boot ([`Home-service.md`](Home-service.md), `scripts/album-service.py install` on a fresh, uncreated album folder) or **foreground manual startup** ([section 2](#2-create-the-home-album), `setup_readers.py` + `home_album.py`). Never run `home_album.py` into the target folder before `album-service.py install`, because the service installer refuses a non-empty destination. Have the owner create an administrator locally, and verify the backup and a second device before a real import. Choose [built-in HTTPS](../album/SETUP.md#built-in-https) when the household wants a standalone encrypted service.
5. For **TV only**, test the existing album's `/tv.html` first. The Samsung package is optional. Its signing profile and server address belong to the family.

## Before changing anything

1. Establish which computer should keep the album, its operating system, whether an album is already running and which devices should connect. Ask only for missing decisions. One household can use several importers with **one** server.
2. Check the current directory, `git status --short --branch`, `git rev-parse --short HEAD`, the installed Python version and the intended private data location. Look for an existing service or startup job before starting another. Never paste the contents of a real configuration, status response or process environment into chat.
3. For an existing installation, find its launch command, database, uploads, private configuration, backup and rollback procedure. Respect local ownership and preserve edits. If managed by another administrator, use that deployment path. Avoid installing a second copy, resetting credentials or replacing a family file.
4. Keep household data outside the checkout and cloud-synced folders. The public product site and GitHub Pages cannot host a private family album. Use a trusted home network. Album visitors can see family content and ordinary upload routes are available on that network. Do not expose it through port forwarding, a public tunnel or a public hosting service.
5. Explain any missing tools, downloads, licenses or changes to network and startup settings before making changes outside the requested scope. Use the owner's own operating-system prompts for access and account sign-in.

## 1. Run the demo

If no checkout exists, clone `https://github.com/nixvvk/OurDays.git` with Git and enter `OurDays`. Use Python 3.12, 3.13 or 3.14. These steps install the album dependencies in a local virtual environment. Reuse a suitable existing environment.

**macOS or Linux**

```sh
cd album
python3 --version
python3 -m venv .venv
.venv/bin/python -m pip install -r hosting/requirements.txt
.venv/bin/python local_album.py
```

**Windows PowerShell**

```powershell
Set-Location album
py --version
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r hosting\requirements.txt
.\.venv\Scripts\python.exe local_album.py
```

Open the loopback address printed by the program. Try an event, switch between English and Ukrainian, then open `/tv.html`. The demo uses made-up data and prints a temporary administrator password. Keep terminal output private. With the default options the demo disappears on exit. Never send real photos there. Stop it with Ctrl+C before using the same port for the home album.

## 2. Create the home album

**Choose the launch mode first — before creating an album folder:**

- **Automatic startup at sign-in or boot (`scripts/album-service.py install`):** Requires 64-bit CPython 3.12, 3.13 or 3.14 (on a Mac with Intel 3.12 or 3.13). Prepare `album/config/family.json` below, **do not run `home_album.py` first** (the service installer refuses an existing non-empty `OurDaysAlbum` directory), and follow [the automatic service guide](Home-service.md) from the repository root. Confirm the registration mode, local storage, reader downloads (`THIRD-PARTY-NOTICES.md`) and network scope with the owner, then return to section 3.
- **Docker (`compose.yaml`):** only when the household already uses Docker or asks for it. Follow [Our Days in Docker](guides/docker.md) and skip the Python steps below. Before the first start, review [the third-party notices](../THIRD-PARTY-NOTICES.md#screening-detector) with the owner: it downloads the readers without asking. Never run `docker compose down -v` or a volume prune on a family's computer. The owner reads the setup code in the log and types the password. Use `compose.linux.yaml` only on a Linux computer itself.
- **Foreground manual launch (`home_album.py`):** Follow the steps below in `album/`. Use one launch method per album.

**Skip this section for an existing album.** Stay in `album/`. Use 64-bit CPython 3.12, 3.13 or 3.14, on a Mac with Intel 3.12 or 3.13. The setup stops before any download with another one. On Windows substitute `.\.venv\Scripts\python.exe` for `.venv/bin/python`.

- Pick an unsynced, access-restricted directory with room for originals, renditions, the database and growth (plus ~4 GB free in the user's home folder for `~/.ourdays-readers`). The default album folder is `OurDaysAlbum` in the user's home directory. For a different location pass `--folder` with the same absolute path on every run. Do not put an album inside the web root.
- Install Tesseract with English (`eng`) before provisioning readers (`brew install tesseract` on macOS, `sudo apt install tesseract-ocr tesseract-ocr-eng` on Ubuntu/Debian, or the official Windows installer on `PATH`). Verify `tesseract --version`. Without it, OCR text checks on documents are unavailable (visual and screenshot checks still run).
- Optional: install ffmpeg for highlight videos and music (`brew install ffmpeg-full` on macOS, `sudo apt install ffmpeg` on Ubuntu/Debian, `winget install Gyan.FFmpeg` on Windows). Ask the owner first. Reader setup checks the build and names what is missing; report that line to the owner. Photos work without it.
- Review [the third-party notices](../THIRD-PARTY-NOTICES.md#screening-detector) with the owner (including the unclear MIT / AGPL-3 declarations on NudeNet 3.4.2), then provision the pinned base image packages and offline local ML readers (`~/.ourdays-readers`):

```sh
.venv/bin/python setup_readers.py
```

  (Append `--manual-readers` only if the owner declines the ~660 MB model downloads and wants base image packages alone. After installing Tesseract or ffmpeg later, rerun `setup_readers.py` and restart the album.)
- A new album can start without a settings file: it is called "Our Days" and has no people or homes until they are added on the admin page. Ask the owner whether to prepare the file. If not, start without `--family`.
- Otherwise create the private config **only if missing**. In a POSIX shell use `test -e config/family.json || cp config/family.example.json config/family.json`. In PowerShell use `if (!(Test-Path config/family.json)) { Copy-Item config/family.example.json config/family.json }`.
- Help the owner complete [the configuration](../album/config/README.md) locally. Replace sample people, aliases and sample homes. Keep member IDs stable. Use English as the source language with optional Ukrainian labels. Home locations and dates affect event grouping. Keep these private. Prefer an unsynced config outside the checkout for ongoing use. If using the default ignored location, check `git check-ignore config/family.json` before using real data. The standard launcher builds the pages in the data directory. Never generate tracked pages from a household config.

```sh
.venv/bin/python album_config.py config/family.json
.venv/bin/python home_album.py --family config/family.json
```

Replace both file arguments with the same absolute path if you kept the config outside the checkout. Passing a filename prevents validation from silently falling back to the fictional family. Keep these paths in a private local runbook.

A new album prints a one-time setup code. Tell the owner where to read it, and let the owner enter it on the admin page with a name and password of their own. Do not use the code yourself or copy it anywhere. For an existing album without an administrator, use `home_album.py add-admin NAME` in the same environment with the same folder and options. The owner types the password directly. Never put it in a command, transcript or environment variable.

Use `--this-computer-only` for an isolated test. For home use, confirm the normal launch prints a home-network address. Keep the process running. The basic quick start uses HTTP. Explain that this exposes the traffic on the LAN, including a password entered over HTTP. Reuse a trusted endpoint when one exists. Otherwise offer `--https` with a stable home address, a private album folder and OpenSSL. Leave certificate trust to each device owner. Never install a root automatically. Check the printed fingerprint outside chat. For one test without changing system trust, add `--ca-file PATH` to the checker with the verified public CA. Explain the yearly manual renewal and never persist `--renew-https` in a startup command. The `--address` option alone does not install a certificate or enable TLS.

## 3. Check the installation

In a second terminal at the repository root run the included [read-only check](../scripts/check-install.py). Replace the example with the approved album origin, including its port. A loopback address works only on the server computer.

```sh
python3 scripts/check-install.py http://127.0.0.1:8770
```

On Windows use `py scripts\check-install.py http://127.0.0.1:8770`. The script takes no credentials. It does not follow redirects, accept invalid certificates, read media or print response bodies. It checks the service, [import contract 2](../album/IMPORT.md), upload readiness, signed-out administrator status, album pages, admin, upload and TV. Exit 0 means every check passed. Exit 2 means the service answered but reported failed background work. Check **Admin → Recognition → Training** before retrying. Other failed checks take precedence and exit 1. Older servers may omit the background signal.

| Symptom | Next check |
| --- | --- |
| Localhost works but the phone fails | Use the server's printed LAN address and port, the same private Wi-Fi and the private-network firewall rule. Check for guest network isolation. |
| HTTP redirect, certificate error or a different album | Stop the import. Check the final origin, hostname and trust. Avoid disabling verification or silently switching to HTTP. |
| Import info fails | Verify the intended service version and the proxy route for `/api/`. A page loading alone does not prove the importer is ready. |
| Upload status is not ready | Allow the initial index to finish. Check server errors and installed dependencies locally, then rerun the check. |
| Admin session is not ready | Verify that an administrator was created for the correct data folder. Ask the owner to sign in on their own device. |
| The server restarted | Reopen the same address and sign in again. An unexpectedly empty album usually warrants checking the folder and startup arguments first. |

Open the site from a second device on home Wi-Fi. Have the owner verify the displayed family, then configure a backup on a separate private disk from **Just for us → Settings → Backup**. Check one completed backup before importing a large library.

## 4. Test one small import

Use the [release page](https://github.com/nixvvk/OurDays/releases) for available previews. Check the release notes, architecture and checksums. If building locally, work from a clean checkout of the intended revision. A preview may be unsigned or ad hoc signed. Keep platform protections enabled. A family can also start with **Add photos** in the browser.

**Apple Photos, Google Takeout or folders on macOS** — Follow the [Mac build and privacy notes](parts/mac-app.md#build-on-another-mac). On macOS 14+ with Apple Command Line Tools installed, run `bash scripts/build-app.sh` from the repository root. Open `build/Our Days.app` and choose **Try the demo**. For a real import have the owner check the suggested location, use **Browse…** if needed, choose **Use this library**, grant access and review People privately. Include the intended people and check duplicate cards, unnamed groups and **Keep out**. Avoid taking screenshots of the library.

**Google Takeout or folders on Windows** — Follow the [Windows guide](../windows/README.md). For a source build, use the .NET 10 SDK from the repository root.

```powershell
dotnet run --project windows/Checks
dotnet publish windows/Desktop -c Release -r win-x64 --self-contained true -p:PublishSingleFile=true -p:IncludeNativeLibrariesForSelfExtract=true -p:EnableCompressionInSingleFile=true -p:DebugType=none -o build/windows-x64
```

Open `build/windows-x64/OurDays.exe` on Windows. Extract all Takeout parts and keep the JSON sidecars beside pictures. Check label matches and dates near midnight. Missing labels require manual review. For ordinary folders, apply people to the checked pictures in batches.

**For both importers**

1. Connect to the approved origin, without a path. Confirm destination and person mappings. Use a short date range or a few non-sensitive test pictures. Include a known duplicate if possible. Verify excluded people stay out even in group shots. Missing or mistaken library labels can defeat an exclusion.
2. Pause at Preview for the owner to check the selected pictures. Explain that sending transfers originals including any embedded metadata, and completed batches may immediately become visible to the household. Send only when authorized.
3. Check dates, people filters, event placement, held items and counts. A repeat of the same completed selection should recognize existing items. Resolve differences before widening the date range. Each contributor can keep separate private source libraries.
4. **Local readers and People review** — Standard setup (`setup_readers.py` or `scripts/album-service.py install`) already provisions offline privacy/document screening and the live background face reader (`~/.ourdays-readers`). Open **Admin → Settings → Is everything ready?** to confirm **Documents**, **Privacy** and **Faces** report `done`. Never use a face suggestion to bypass exclusions, and leave all person confirmations and optional per-person automatic naming checks to the family. If the server was installed with `--manual-readers`, follow [`album/recognition/README.md`](../album/recognition/README.md) only with the owner's consent to persist a local biometric index.

## 5. Set up the TV

**Start in the TV browser.** Append `/tv.html` to the home origin. Confirm that the TV can reach the same server and accepts its certificate. A computer trusting a local certificate does not guarantee TV support. Try the remote before installing anything. For other platforms, see the [platform plan](TV-platforms.md). Samsung Tizen is the packaged launcher in this checkout.

### Build a private Samsung launcher

Use the [Samsung walkthrough](../tv/README.md) for screen-by-screen details. The launcher contains the household's server address. Build it for that household and keep it out of git and releases. An ordinary update to the TV page on the server usually requires no new package. A changed origin requires staging again.

After editing members or confirming faces, use **Refresh** at the far left of the top row. Compare the number of people with the admin page privately. Check a newly confirmed person in the relevant year. If Refresh is missing, fully exit and reopen the app to load the updated TV page. Verify the served page before considering a reinstall.

1. Check the TV operating system. Confirm the owner wants a developer installation. With the TV and computer on the same home network, install the [Samsung TV SDK components](https://developer.samsung.com/smarttv/develop/getting-started/setting-up-sdk/installing-tv-sdk.html), including Tizen CLI, SDB, Certificate Manager and Samsung Certificate Extension. Let the owner handle any licensing prompts. Verify `tizen version` and `sdb version`.
2. The owner opens **Apps → App Settings**, brings up **123** on the remote and enters **12345**. In [Developer Mode](https://developer.samsung.com/smarttv/develop/getting-started/using-sdk/tv-device.html) use the **build computer's LAN IP** as Host PC IP, confirm and restart the TV. The connection command below uses the **TV's IP**. The launcher needs the **server origin**. Those are three distinct roles.
3. Use a POSIX shell at the repository root. Replace the example addresses. The first two test commands need Python and Node. Verify the intended device is listed as connected.

```sh
python3 scripts/test-tv-stage.py
node --test scripts/test-tv-launch.cjs
tv=192.168.10.25:26101
origin=https://photos.example.org
sdb connect "$tv"
sdb devices
```

4. In Certificate Manager, the owner selects Samsung → TV, creates or reuses the `OurDays` signing profile, signs in privately and includes the target TV on the distributor certificate. Preserve the author key for updates. Never ask for a password, token, certificate file or device ID in chat.
5. Build from the staged folder. Use the exact origin the TV successfully loaded, without `/tv.html`. Use a LAN-only HTTP origin only after the owner accepts unencrypted TV traffic. Follow the [Samsung CLI reference](https://developer.samsung.com/smarttv/develop/getting-started/using-sdk/command-line-interface.html). Stop on a failed step.

```sh
umask 077
stage=$(python3 scripts/stage-tv.py "$origin")
out=$(mktemp -d "$PWD/build/samsung/private.XXXXXX")
tizen build-web -out "$out/result" -- "$stage"
tizen package -t wgt -s OurDays -o "$out" -- "$out/result"
```

6. Verify the actual signed package filename. The commands below assume `Our Days.wgt`. A copy without spaces avoids an installation problem observed on Tizen 10. If the file is already named `OurDays.wgt`, skip the copy. Only proceed on the selected TV when the owner has authorized interrupting playback and installing the app.

```sh
cp "$out/Our Days.wgt" "$out/OurDays.wgt"
tizen install -s "$tv" -n OurDays.wgt -- "$out"
tizen run -s "$tv" -p OurDaysTv1.OurDays
```

7. Confirm a normal launch, Trips, year selection, a person filter, opening a picture, OK to pause and Back to return. Relaunch with the build computer disconnected if it is separate from the server. If stuck, test the same URL on the TV first, then check the signed profile and package. Avoid exposing the service or bypassing TLS warnings. A successful package build alone is insufficient evidence of playback.

## 6. Leave a restart and recovery plan

- Record the working revision, private data folder, virtual environment, exact start command and port in a private local note. Keep secrets out. Tell the owner how to reach the album, admin and TV on their own network.
- For the quick start, Ctrl+C stops the process. Start it again with the same options. Confirm the same test data, admin access and backup settings. Only set up automatic startup if requested. Avoid two processes opening the same data folder.
- Before an update, verify a backup and record the current revision. Preserve uncommitted changes. Follow the existing deployment process. For a clean standard checkout on the intended branch, stop the album, use `git pull --ff-only`, review the updated dependencies and schema requirements, restart and repeat the checks. If startup fails, preserve the current data and logs. Review the [restore instructions](../album/SETUP.md#where-everything-is-kept) before any rollback. Never overwrite the only copy.
- Report **verified**, **still untested** and **needs the owner** separately. Give counts and pass/fail results. Keep personal details and private origins out of public support reports.
