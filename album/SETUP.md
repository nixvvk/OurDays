# Set up Our Days for your family

This guide runs the album manually in a terminal. Most families should use [Start Our Days automatically](../docs/Home-service.md) or [Our Days in Docker](../docs/guides/docker.md) instead; for a temporary look with made-up photos, run `python3 scripts/try-demo.py --install` (`py scripts\try-demo.py --install` on Windows).

## What you need

Everything a family needs before starting (applies to both the automatic service and a manual terminal run):

| Need | Details |
| --- | --- |
| **Computer & OS** | A Mac, Linux computer (x64 or arm64, glibc 2.28+), or Windows 10/11 (64-bit) PC that stays on at home. |
| **Memory (RAM)** | At least **2 GB of RAM** is recommended when local photo and video recognition is on (the readers peak around 800–830 MB on a 5,000-photo album, so 1 GB works for photos and one video at a time with little headroom left for the system). |
| **Python & Git** | **64-bit CPython 3.12, 3.13 or 3.14** (on a Mac with Intel 3.12 or 3.13) and Git from git-scm.com. **The newest one, Python 3.15, does not work yet:** see [the right Python](#the-right-python). On a Mac the readers need macOS 15 or newer. On Ubuntu also install `python3-venv`. |
| **Download size** | About **660 MB** of SHA-256-verified models plus Python wheels (roughly 800 MB–1 GB in total; about 1 GB in Docker). |
| **Space on disk afterwards** | About **1.9 GB** in `~/.ourdays-readers` plus your photos (Docker recommends about 5 GB free for the image and models, plus photos). |
| **Free space during setup** | At least **4 GB free** (`scripts/album-service.py install` checks **4,224 MiB**, or **640 MiB** with `--manual-readers`). |
| **Time** | Mostly the download, so it depends on your connection. Each model has up to 30 minutes. If it stops, repeat the command: files that are complete stay. |
| **Home network** | Your local home network only. The album answers home-network devices and refuses outside callers. Never forward a public port. |
| **Optional tools** | Tesseract OCR (`eng`) for document text checks; FFmpeg (with `ffprobe`) for highlight videos and music; `openssl` for built-in HTTPS. |

### The right Python

The big button on python.org gives Python 3.15. It does not work yet, because one package for the photo checks (ONNX Runtime) is not ready for it. Take this one instead. It can stay beside another Python.

| Computer | Python | How to get it |
| --- | --- | --- |
| Mac with an Apple chip (M1 or newer) | 3.14 | [Installer](https://www.python.org/ftp/python/3.14.11/python-3.14.11-macos11.pkg) |
| Mac with Intel | 3.13 | [Installer](https://www.python.org/ftp/python/3.13.17/python-3.13.17-macos11.pkg) |
| Windows 10 or 11, also with an ARM processor | 3.14 | [Installer](https://www.python.org/ftp/python/3.14.11/python-3.14.11-amd64.exe) |
| Linux | 3.12, 3.13 or 3.14 | From your system, such as `sudo apt install python3 python3-venv` on Ubuntu 24.04 |

`python3 --version` shows the version (`py --version` on Windows). When it shows another one, write `python3.14` instead of `python3` in this guide, or `py -3.14` instead of `py`. With a Python that does not fit, every command stops before it downloads anything, and prints the link and the next command.

Automated checks run on Linux, macOS, and Windows (`.github/workflows/album.yml`, `installation.yml`, `home-service.yml`, `readers.yml`, and `docker.yml`). A full manual walkthrough on a real computer at home has been done on a Mac only; on Linux and Windows, tell us how it goes.

To look at the album with a made-up family without installing readers, run `python3 scripts/try-demo.py --install` from the repository root (or `.venv/bin/python local_album.py` from `album/` after step 1).

## 1. Get the code

Choose a regular user account with a private home folder and the free space listed under [What you need](#what-you-need). On Ubuntu install `python3-venv`, `tesseract-ocr`, and `tesseract-ocr-eng` first (see Tesseract commands below for other systems).

Before running `setup_readers.py`, review [the component notices](../THIRD-PARTY-NOTICES.md#screening-detector): NudeNet 3.4.2 carries conflicting upstream licences (MIT on PyPI, AGPL-3 in its repository), and passing `--manual-readers` skips the model downloads.

```sh
git clone https://github.com/nixvvk/OurDays.git
cd OurDays/album
python3 -m venv .venv
.venv/bin/python setup_readers.py
```

On Windows, in PowerShell:

```powershell
git clone https://github.com/nixvvk/OurDays.git
cd OurDays\album
py -m venv .venv
.venv\Scripts\python setup_readers.py
```

From here on, where this guide writes `.venv/bin/python`, write `.venv\Scripts\python` on Windows. Python 3.15 does not work yet. If `python3 --version` shows it, use `python3.14 -m venv .venv` (or `python3.12`, `python3.13`) instead.

Setup fetches pinned Python wheels from PyPI and about 660 MB of models from the NudeNet wheel and the OpenCV and Xenova repositories on Hugging Face. It checks SHA-256 hashes, builds a separate environment under `~/.ourdays-readers` and runs both workers on generated inputs. When it finishes with `Offline self-tests passed.`, continue to [Step 3](#3-start-the-album) (or [Step 2](#2-describe-your-family) if you prefer editing `config/family.json` upfront). Keep that folder private, outside your album and backups. Only the installer fetches files. If interrupted, repeat the setup command. Verified files are reused. Each model has a 30-minute download limit.

Each upgrade can leave an older environment under `~/.ourdays-readers`. Keep the current and previous environments for every server using this folder. To reclaim space, check the `directory` in each virtual environment’s `ourdays-readers.json` and remove only older folders you have verified are unused. If in doubt, keep them. The managed Linux service requests a systemd network filter for loopback and private LAN addresses. Enforcement depends on the host’s systemd and kernel support.

### What setup downloads

| Component | Role | Approximate size | License |
| --- | --- | --- | --- |
| [OpenCV YuNet](https://huggingface.co/opencv/face_detection_yunet) (`face_detection_yunet_2023mar.onnx`) | Local face detection | 233 kB | MIT |
| [OpenCV SFace](https://huggingface.co/opencv/face_recognition_sface) (`face_recognition_sface_2021dec.onnx`) | Local face comparison | 38.7 MB | Apache-2.0 |
| [Xenova CLIP ViT-B/32](https://huggingface.co/Xenova/clip-vit-base-patch32) (`text_model.onnx`, `vision_model.onnx`, `tokenizer.json`; setup precomputes `clip/prompts.f32` and optional `pets.f32`, `id_card.f32`, `outdoor.f32`, `private_scene.f32`, `bare.f32`, `bare_small.f32` alongside `vision_model.onnx`) | Local scene, document and screenshot cues | 608 MB | MIT (see [OpenAI CLIP](../THIRD-PARTY-NOTICES.md#people-and-screening-tools)) |
| [NudeNet 3.4.2](https://pypi.org/project/nudenet/3.4.2/) (`320n.onnx`, in the publisher's PyPI wheel) | Local exposure region checks | 12.2 MB | Unclear (PyPI says MIT; repo says GNU AGPL-3 — see [notices](../THIRD-PARTY-NOTICES.md#screening-detector)) |
| Pinned Python wheels (`workers.lock`, `scripts/home_service/requirements.lock`) | Pillow, pillow-heif, NumPy, OpenCV, ONNX Runtime, Tokenizers | Included in the ~1.9 GB installed | See [THIRD-PARTY-NOTICES.md](../THIRD-PARTY-NOTICES.md) |
| Tesseract OCR + English data (`eng`) | Local text checks on documents (system package below) | OS package | Apache-2.0 |
| ffmpeg and ffprobe (optional) | Saving highlights as MP4 videos and adding music for highlights (ffmpeg, with the ffprobe that comes with it) (system package below) | OS package | LGPL-2.1+ / GPL-2+, depending on the build |

**Offline after setup.** Only `setup_readers.py` (and `scripts/album-service.py install` / `update`) contacts PyPI and Hugging Face. Once setup finishes, the running album server and both reader workers operate strictly offline on your home computer and never download models or send photos outside your home.

**Built-in starting parameters.** The album ships with starting parameters (thresholds and weights for privacy holds, documents, series grouping, covers and face review) so screening and grouping work from the first import. These starting parameters are **aggregate numbers only** — no family photos, face prints, names or IDs are ever shipped in the repository. Your household fine-tunes them locally in **Admin → Recognition → Training** rounds, and person identities come only from your own imports and confirmations.

Install Tesseract with English for local text checks on documents.

- Mac: `brew install tesseract`
- Ubuntu / Debian: `sudo apt install tesseract-ocr tesseract-ocr-eng`
- Fedora: `sudo dnf install tesseract tesseract-langpack-eng`
- Windows: the installer linked from the tesseract project's installation page. Afterwards `tesseract --version` must work in a new PowerShell window; if it does not, add its folder to PATH.

Optional: install ffmpeg to save highlights as videos. It comes with ffprobe; the album uses both to add music for highlights. The album does not install ffmpeg itself. Without it the album installs and works for photos; only video export and adding music are unavailable.

- Mac: `brew install ffmpeg-full`. The plain `ffmpeg` of Homebrew also makes highlight videos, but it has no `zscale` filter, so it cannot turn HDR video into normal colours. Homebrew keeps `ffmpeg-full` out of PATH; setup finds it there.
- Ubuntu / Debian: `sudo apt install ffmpeg`
- Fedora: enable RPM Fusion and run `sudo dnf install ffmpeg`. Fedora's default `ffmpeg-free` lacks HEVC decoding and `libx264`; photos still work without it, or use [Docker](../docs/guides/docker.md) where full FFmpeg is included.
- Windows: `winget install Gyan.FFmpeg`, then open a new PowerShell window. For a build you unpacked yourself, add its `bin` folder to PATH.

Setup looks for ffmpeg on PATH and then in the usual folders, and records the most capable one. It encodes half a second of a generated picture and tone to see what works on this computer, needs no network for that, and says one of these in English and Ukrainian:

| Setup says | Meaning |
| --- | --- |
| ffmpeg is ready | It reads H.264 and HEVC, makes H.264 and AAC, and has the filters for HDR (`zscale`, `tonemap`). |
| ffmpeg works, but this build cannot turn HDR video into normal colours | Everything else works. |
| this ffmpeg is not enough for family videos | The message names what is missing. |
| ffmpeg was not found, or does not run | Photos work. Install ffmpeg and repeat setup. |

Setup also lists the H.264 encoders of the build and which of them work here. Saving highlights as videos needs `libx264`, which only GPL builds of ffmpeg have. Other builds are not refused.

After adding Tesseract or ffmpeg, repeat setup and restart the album. Check **Admin → Settings → Is everything ready?** before importing. If a reader fails, the album still starts. A failed privacy reader keeps new uploads waiting. Without OCR, text is unchecked even though the visual and screenshot checks can still run. The server works offline after setup. To repair an installation repeat setup from this same virtual environment, then restart.

## 2. Describe your family

**You can skip this step.** A new album starts without a settings file, with the name "Our Days", no people and no homes. After your first sign-in, the welcome page asks three things: the name of the album, who is in the family, and the town you live in. You can change them later in Admin, where the other settings are too. Without a home the album cannot tell a trip from a week at home, so add your home before the first import.

| Setting | Can be set later in Admin? | Where |
| --- | --- | --- |
| Album name, caption, upload note, design (`Light`, `Dark`, `Christmas`) | Yes | **Admin → Settings → Album settings**. The welcome page asks for the name. |
| Family members, pets, library aliases, birthdays, order | Yes | **Admin → Family**. The welcome page asks for the names. |
| Homes and their periods, the distance that counts as away (`awayKm`), weeks at home (`weeklyHomeGroups`) | Yes | **Admin → Events & trips → Homes and trips**. The welcome page asks for one town. |
| Backup folder | Yes | **Admin → Settings → Backup** |
| Languages (`site.languages`, `site.sourceLanguage`), `grouping.bridgeKm`, `grouping.coastKm`, `server.otherHosts` | File only | `config/family.json` (see [Settings reference](../docs/reference/settings.md#settings-the-admin-page-can-change)) |

Write `config/family.json` only if you prefer to prepare everything upfront or need one of the file-only settings above:

```sh
test -e config/family.json || cp config/family.example.json config/family.json
```

On Windows use `if (!(Test-Path config/family.json)) { Copy-Item config/family.example.json config/family.json }`. Save the file as UTF-8, which Notepad does by default.

Open `config/family.json` in a text editor and replace the made-up family with yours. `config/README.md` explains every field. The ones that matter on day one:

- **`site.title`, `site.caption`**: the album's name and the line under it.
- **`site.uploadNote`**: a line shown next to the people on the "Add photos" page. The example's text is about the made-up family: replace it or make it `{}`.
- **`site.design` / `site.festive`**: choose `"light"`, `"dark"`, or `"christmas"` (older files may use `site.festive: true` for Christmas). You can switch and preview the design anytime under **Admin → Settings → Album settings**.
- **Languages:** the pages come in English and Ukrainian, and the language picker offers both. Write names and titles under `"en"`; the `"uk"` versions are optional. Keep `sourceLanguage` as `"en"`.
- **`members`**: everyone whose photos belong in the album. `id` is a short permanent name in small latin letters, such as `"anna"`. `aliases` are the names this person has in your photo libraries (the People names in Apple Photos or Google Photos). A dog or a cat gets `"kind": "pet"`.
- **`homes`**: the city you live in, and earlier homes. Each has a short `id` in small latin letters, a `name` (used in event titles) and a `place` label, the city's `lat` and `lon` in decimal degrees (south and west are negative), and `from` and `until` dates written like `"2019-09-01"`, or `null` for "always" and "still". The album uses homes to tell a trip from a week at home. They never reach a browser.
- **`server`**: leave it as it is. `home_album.py` uses this computer's own address and port (default `8770`). When opening the album through another host name listed in `server.otherHosts`, include that same port.

Check the file before you start:

```sh
.venv/bin/python album_config.py config/family.json
```

Check the reported member count, home count and languages. If a field is invalid, the command names it. In such a message `members[1]` means the second member: counting starts at zero.

Git ignores `config/family.json`, so your family stays out of the repository.

## 3. Start the album

If you want the album to start automatically at sign-in or boot instead, stop here and follow [Start Our Days automatically](../docs/Home-service.md) before creating `OurDaysAlbum`.

```sh
.venv/bin/python home_album.py
```

The default uses unencrypted HTTP, so sign in on this computer first (`http://127.0.0.1:8770`) or turn on [Built-in HTTPS](#built-in-https) before signing in over Wi-Fi; keep the album on a trusted home network with no public port.

The first start:

1. makes the album folder, `OurDaysAlbum` in your home folder;
2. prints the album's address, for example `http://192.168.0.23:8770/`;
3. prints a **setup code** of eight digits. Open the admin page, enter the code, and choose a name and a password of at least 10 characters. This makes the first **administrator**: the person who looks at held photos, hides or returns photos and changes settings. Choose a parent. The code works once; keep it to yourself until then.

After the first sign-in the album asks for its name, the people and pets, and the town you live in. You can skip each question and change everything later on the admin page.

On a Mac, the system may ask whether Python may accept incoming connections. Allow it, or other devices cannot open the album. On Windows, Windows Security asks the same: allow it for private networks, and check that your home network is set as a private network in the Windows network settings. On Linux with a firewall (`ufw` or `firewalld`), allow `8770/tcp` from your home network — and `8780/tcp` as well when you connect an import app with a code (see [Home-network firewall](../docs/parts/album-service.md#home-network-firewall)).

Leave the program running. Stop it with Ctrl+C. Start it again with the same command: the album is kept.

Lost the code, or typed it wrong ten times? Stop the album and start it again: it prints a new one. To make the administrator in a terminal instead, see "Day to day".

## 4. Open it

Open the printed address in a browser on any phone or computer at home. A new album says "The album is empty".

## 5. Add photos

- **From a Mac (Apple Photos, Google Photos Takeout or folders) or Windows (Google Photos Takeout or folders):** the Our Days native import apps on the [releases page](https://github.com/nixvvk/OurDays/releases). In the app, enter the album's address exactly as `home_album.py` printed it, with the numbers. The apps accept an `http://` address only in that form. To encrypt transfers at home, track each person's library day, or search Apple Photos without names, connect the computer with a 12-digit code from **Admin → Family** (beside the person, under **Computers that send photos**; see [Connect a computer](../docs/guides/connect-a-computer.md)).
- **A handful of photos from any device:** the "Add photos" page of the album.

You choose who is in the photos; the album sorts them into trips and weeks at home by date and place. Sending can publish photos immediately. Try a short date range first. Check **Sort imports** for missing information, documents or exact duplicates. Use **Similar photos** to review stacks and their covers. Screening can miss sensitive content.

## 6. The admin page

The "Just for us" link in the album's header, signed in as the administrator from step 3. There you:

- check **Is everything ready?** under **Admin → Settings → Album settings** (sign-in, HTTPS, free space, backup disk, restore check, waiting files, originals, documents, privacy, faces and videos);
- look at photos that wait for a decision, and add them or set them aside;
- hide photos, return them, or delete them for good;
- edit private **Homes and trips** rules and **Fix dates** (exact date, year only, or unknown year) with a count preview and Undo;
- see who sent each import in **Activity log** and hide or undo an import's own photos;
- change the album's name, design template (Light, Dark or Christmas) and the family members;
- add other administrators and change passwords;
- set a **backup folder**: another disk or a private network folder that this computer has connected. If the album computer has only one internal disk, plug in an external drive or use a shared folder on another computer — see [single-disk backup advice](../docs/flows/backup-and-restore.md#if-the-album-computer-has-only-one-disk). Do this early.

A sign-in lasts 12 hours, also when the album restarts.

For details on face suggestions and grouped private confirmation, see [People review setup](recognition/README.md#enable-grouped-review-on-a-home-album).

## 7. The TV

Open the album's address followed by `/tv.html` in the TV's browser: a view driven by the remote's arrows, OK and Back. `../tv/` holds a small Samsung app that opens it from the TV's home screen; for Android TV, Google TV, LG webOS or Fire TV, see [Building a TV app](../docs/guides/build-a-tv-app.md).

After an admin edit, press **Up** from the years, go left to **Refresh** and press **OK**. The TV reloads people, trips and photos from your album. It also checks when you return from another app. A new person needs a tag or a confirmed face on a visible photo to have any matches. See the [TV guide](../tv/README.md) for the Samsung app.

## Day to day

- **Start again after a restart of the computer:** run the same command from step 3. If you want the album to start automatically at sign-in or boot, use [Start Our Days automatically](../docs/Home-service.md) (`python3 scripts/album-service.py install` on a fresh folder, or back up this album and restore it into the automatic service with `album-service.py install --restore`) rather than writing your own startup job by hand. The system's ordinary stop signal stops `home_album.py` cleanly, as Ctrl+C does.
- **Update** — Verify a restorable backup, record the installed revision, stop the album and check for uncommitted changes. For an unmodified main checkout use `git pull --ff-only`. Review dependency changes. Restart with the same folder and family file and repeat [the checks](../docs/Agent-setup.md#3-check-the-installation). When updating from Preview 5 to Preview 6 on Linux with a firewall, also allow `8780/tcp` from your home network if you plan to connect import apps with a code. If an administrator runs the album behind a custom web server or reverse proxy (see [hosting/README.md](hosting/README.md)), follow that host's own update procedure.
- **Change the family file:** edit `config/family.json`, then stop and start the album. Without that file the album uses its own copy, `family.json` in the album folder. One exception: once you have changed the album's name or the family members on the admin page, the album goes by what you set there, and later edits of that part of the file have no effect. Keep changing it on the admin page.
- **Another administrator, or a forgotten password:** `.venv/bin/python home_album.py add-admin NAME`, in a terminal (add `--folder DIR` if you used a custom album folder). It takes effect at once, also while the album runs. Without a terminal, give the password twice on standard input, one per line.
- **Another place for the album:** `--folder DIR`, a new or empty folder. **Another port:** `--port 8771` (and `--apps-port 8790` for the encrypted apps port when 8780 is taken). **This computer only:** `--this-computer-only`. Pass the same options when restarting the album; for `add-admin`, only `--folder DIR` applies.

## Where everything is kept

All of it is in the album folder (`OurDaysAlbum` in your home folder unless you chose another):

| In the folder | What it is |
|---|---|
| `album.sqlite3` | the album's database: events, people, decisions, administrators |
| `uploads/` | every photo as it was received, and the sizes the pages show |
| `web/` | the built pages |
| `family.json` | a copy of your family file with this computer's address, written at every start. What you change on the admin page is in the database |

The folder is readable by your account only. A backup is the backup folder set on the admin page, or a copy of the whole folder made while the album is stopped.

**Restoring from the backup folder.** On the new computer, do [step 1](#1-get-the-code). Do not start the album yet. Then run from `album/`:

```sh
.venv/bin/python home_album.py --restore "/path/to/the backup folder"
```

This checks the backup and copies it into a new, empty `OurDaysAlbum` (or `--folder`). It never writes to the backup, and it says when the album is ready to start. Then choose the backup folder again on the admin page. For an album that starts automatically, use `album-service.py install --restore` instead: [Restore a backup](../docs/Home-service.md#restore-a-backup). To only test a backup, use `restore_check.py --backup PATH --scratch FOLDER`. Details, and the restore by hand for older backups: [Backup and restore](../docs/flows/backup-and-restore.md#restore-for-real).

## Built-in HTTPS

For a standalone album, keep the same Python environment, folder, family file and port. Use a private, local disk accessible only to the server user. Confirm permissions on Windows before starting. If an administrator already terminates HTTPS on a reverse proxy (see [hosting/README.md](hosting/README.md)), keep that proxy setup. You do not need a public domain, public ports or a separate web server.

1. Choose a stable address. Reserve the computer's private IPv4 address in your router or use a name ending in `.local` or `.home.arpa` that already resolves on your devices. Check `openssl version` on the server. Creation and renewal require the OpenSSL command-line tool. Python handles subsequent HTTPS launches.
2. Stop the old standalone process. Start with `.venv/bin/python home_album.py --https` from the album directory. This uses the detected address. For a fixed name pass e.g. `--https --address https://pictures.local:8770`. Keep the same options on each start. The port must match `--port` (default 8770). The port serves HTTPS only. For a local test, use a separate fictional folder with `--this-computer-only`.
3. On the first run the server creates an album-specific certificate authority and a server certificate, then discards the signing key. It prints a SHA-256 fingerprint and expiry date. Only transfer the **public** `https/ca.crt` from the album folder, directly from the server using a trusted method. Never share the folder or `server.key`. A CA can grant broad trust. The owner should compare the fingerprint with the original computer and decide which devices should trust it. Avoid accepting browser warnings.
4. Verify the public copy with `openssl x509 -in ca.crt -noout -fingerprint -sha256`. Compare the hexadecimal digits, ignoring separators. On a Mac use [Keychain Access](https://support.apple.com/guide/keychain-access/change-the-trust-settings-of-a-certificate-kyca11871/mac) and allow SSL trust for this certificate. On iPhone or iPad follow [Apple's profile and trust instructions](https://support.apple.com/en-us/102390). On Windows import into the [current user's Trusted Root Certification Authorities](https://learn.microsoft.com/en-us/powershell/module/pki/import-certificate) only with that user's approval. On Linux use the browser's certificate authorities settings or your distribution's trust manager. Some TVs and apps cannot install a private CA. Check on the actual device before switching it. There is no HTTP fallback.
5. Open the full printed **https** address including its port. Check sign-in, a photo and the TV page. Update importer addresses after finishing any active batches. Browser state can change with the address. From the repository root, `python3 scripts/check-install.py https://pictures.local:8770 --ca-file /path/to/ca.crt` checks the verified CA for that command only. The existing `/api/tls/ca` route can supply the public certificate over a connection already trusted.

**Renewal is manual.** The server certificate lasts 365 days. Plan time before expiry: from 30 days before, **Admin → Settings → Is everything ready?** shows the date. For a new name, a changed IP used in the certificate, or renewal, stop the server. Run the same command once with `--https --renew-https` and the desired address. Verify the new fingerprint, replace device trust and remove the previous CA from each device. Omit `--renew-https` on every ordinary restart. Keep the prior private folder safe for recovery and retire it after verification. An album backup does not include TLS keys. A fresh restore needs a new certificate and trust step unless you separately restore the protected identity folder.

## Limits of this setup

- **HTTP remains possible for a fresh album.** Keep unencrypted trials local. An album with a built-in HTTPS identity refuses to restart in HTTP mode.
- **The address can change.** Your router may give the computer another address after a restart, and `home_album.py` then prints the new one. Reserve the computer's address in the router's settings to keep it. If the family should type a name instead, give the computer one on your network and start with `--address http://that-name:8770`. For plain HTTP the importers need a private numeric address. For built-in HTTPS use the certified name or address and port.
- **Nothing outside your home can open it,** by design: a caller whose address is not a home-network address is refused. Do not forward a port to it from the internet.
- **People suggestions stay under family control.** Standard setup activates the local face reader so suggestions refresh in the background after imports, seeded from your library tags and confirmations. Automatic naming stays off until you explicitly enable it for a person after a blind check. Use `--manual-readers` during setup if you want to manage or omit the local readers yourself.

## If something goes wrong

- **"The certificate of huggingface.co could not be checked":** the message says the one thing to do. Python from python.org has no certificates on a Mac, so setup takes the ones of its pip. If that fails, open `Install Certificates.command` in the folder of your Python in `/Applications`, such as `Python 3.14`, then repeat the command. The check is never switched off.
- **"Port 8770 is taken":** another program uses it. Add `--port 8771`. If connecting an import app reports that its port is taken, add `--apps-port 8790`.
- **A phone or import app cannot open the address:** check that the device is on the same network (not a guest network), and that the computer's firewall lets Python accept connections (on Linux, allow `8770/tcp`, plus `8780/tcp` for connected import apps).
- **"Invalid site address":** the album was opened by a name it does not know. Use the printed address, or list the name under `server.otherHosts` in `config/family.json` and start again.
- **"The album answers on the home network only":** the request came from outside the home network, for example through a VPN.
- **`config/family.json` is refused:** the message names the field and what it expected.
- **"No module named 'PIL'":** the command was run with another Python than the one of step 1. Use `.venv/bin/python`.
- **"… already holds other files":** `--folder` points at a folder with something else in it. Choose a new or empty one.

## Tell us how it went

For a setup problem, [open an issue](https://github.com/nixvvk/OurDays/issues/new/choose) and describe the step using the fictional demo. The [optional support report](../PRIVACY.md#reporting-a-problem) prints versions and can include counts. Review it before sharing.

The repository is public. Keep terminal output, screenshots, addresses and family files private. For a security issue follow [the private reporting guide](../SECURITY.md).
