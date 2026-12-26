# Our Days

**Your family's photo album, on your own computer at home and on the TV in the living room.**

Everyone's photos and videos become one album, sorted into trips and events. Nothing goes to a cloud. Free and open source, in English and Ukrainian.

<img src="docs/tv.png" width="720" alt="Our Days on a TV: events of 2026 with drawn pictures of a made-up family">

**Try it with a made-up family.** You need Git and Python 3.12, 3.13 or 3.14. The newest one, Python 3.15, runs the demo, but an album of your own does not work with it yet. Get the right one for a [Mac with an Apple chip](https://www.python.org/ftp/python/3.14.11/python-3.14.11-macos11.pkg), a [Mac with Intel](https://www.python.org/ftp/python/3.13.17/python-3.13.17-macos11.pkg) or [Windows](https://www.python.org/ftp/python/3.14.11/python-3.14.11-amd64.exe). Then:

```sh
git clone https://github.com/nixvvk/OurDays
cd OurDays
python3 scripts/try-demo.py --install
```

Open the address it prints, and add `/tv.html` for the TV view. `Ctrl+C` stops the demo and removes its album.

[Set it up at home](#quick-start) · [Known limits](album/dist/known-limits.txt) · [Roadmap](docs/roadmap.md) · [Ask or report](https://github.com/nixvvk/OurDays/issues)

**How it is made:** people design the album, review the work and check the result. A team of AI agents writes and tests the code, by the rules in [AGENTS.md](AGENTS.md).

> **This is a preview.** It holds photos and [videos](docs/guides/videos.md), and runs in [Docker](docs/guides/docker.md) too. Before you use real libraries, read the [known limits](album/dist/known-limits.txt), [what stays private](PRIVACY.md) and the [third-party notices](THIRD-PARTY-NOTICES.md), which include a licensing note on the optional screening detector. Keep your original libraries, and test a backup restore first.

---

## What it does

- **Stays at home:** It runs on a Mac, Linux computer or Windows PC (or in [Docker](docs/guides/docker.md)). Photos, videos, face data, home coordinates and decisions never leave your computer. There is no cloud account, no analytics and no telemetry.
- **You choose what goes in:** The [Mac](docs/parts/mac-app.md) and [Windows](docs/parts/windows-app.md) apps send photos and [videos](docs/guides/videos.md) from Apple Photos, Google Takeout and folders, using your own rules for who is included or kept out. Connect a computer with a 12-digit code so the album remembers what you sent, and on a Mac it can also find the family in photos without names ([guide](docs/guides/connect-a-computer.md)). A browser can add photos or a separate photo shoot too (`/upload.html`).
- **Sorts without the internet:** After a one-time setup, local workers hold documents, screenshots and private pictures for you to check and stack near-identical shots. The album learns from the names in your library and names people it knows well on new photos, while pictures without a capture date wait with a guessed day ([admin guide](docs/parts/admin-page.md)). Short everyday events at home can join their week with Undo ([events and trips](docs/flows/events-and-trips.md)).
- **Made for the sofa:** `/tv.html` works with a TV remote, and there is a [launcher for Samsung TVs](tv/README.md) and a [guide for other TVs](docs/guides/build-a-tv-app.md). The album has Light, Dark and Christmas themes.
- **Looks after the photos and videos:** Copies for printing and watching carry no location or camera data, and every daily backup (photos, finished videos and database) is checked by `restore_check.py`.

---

## Quick Start

### Start here

- **A computer that stays on at home (Linux, Mac or Windows):** [Start Our Days automatically](docs/Home-service.md).
- **Already using Docker:** [Our Days in Docker](docs/guides/docker.md): one short file, or a demo in one line.
- **Only want a look first:** run `python3 scripts/try-demo.py --install` (shown above, with made-up photos).

Want a foreground terminal run instead (or full requirements)? See [`album/SETUP.md`](album/SETUP.md). For guided setup with an AI assistant, see [`docs/Agent-setup.md`](docs/Agent-setup.md).

| Next step | Where to go |
| --- | --- |
| **Import photos and videos** | Connect the computer with a 12-digit code: [`docs/guides/connect-a-computer.md`](docs/guides/connect-a-computer.md)<br>macOS app (Apple Photos, Takeout, folders): [`docs/parts/mac-app.md`](docs/parts/mac-app.md)<br>Windows app (Takeout ZIPs/folders, folders): [`docs/parts/windows-app.md`](docs/parts/windows-app.md) · [`windows/README.md`](windows/README.md)<br>Exporting from Google Photos: [`docs/guides/google-takeout.md`](docs/guides/google-takeout.md) · Videos: [`docs/guides/videos.md`](docs/guides/videos.md) |
| **Explore architecture & docs** | Documentation index: [`docs/README.md`](docs/README.md) · Function catalogue: [`docs/features.md`](docs/features.md) · AI index: [`docs/llms.txt`](docs/llms.txt) |

### More about the demo

The demo opens a temporary album with drawn pictures on `127.0.0.1`. It uses no real photos and goes online only to install `Pillow` and `pillow-heif` into a temporary environment. On Windows, use `py` instead of `python3`.

You need no sign-in to look around. Switch between English and Ukrainian, try `/tv.html` with the arrow keys, or open `/admin.html` with the temporary sign-in from the terminal. `--check` tests the main pages and stops.

![The Mac app's People step with made-up people and private exclusions](docs/demo.png)

---

## Architecture

```mermaid
flowchart LR
    subgraph Senders["Devices Sending Photos & Videos"]
        Mac["macOS App (Swift)\nApple Photos · Takeout · Folders"]
        Win["Windows App (.NET 10 WPF)\nTakeout ZIPs/Folders · Folders"]
        WebUp["Browser /upload.html\n& agent_upload.py"]
    end

    subgraph Home["Home Server (Home LAN / HTTPS only)"]
        Service["Album Service (Python)\nhome_album.py / album-service.py\nalbum/hosting/"]
        DB["Local Storage\nalbum.sqlite3 · uploads/originals/\nuploads/images/ · uploads/video/"]
        Readers["Offline Local Readers (~/.ourdays-readers)\nCLIP + NudeNet · OpenCV YuNet + SFace\nTesseract OCR (zero network)"]
        Backup["Daily Verified Backup\nalbum-backup/ + restore_check.py"]
    end

    subgraph Viewers["Household Viewers on LAN"]
        Pages["Phones & Computers\nEnglish & Ukrainian Album"]
        TV["Living-Room TV\n/tv.html & Samsung App"]
        Admin["Admin & Training\n/admin.html (PBKDF2 auth)"]
    end

    Mac -- "Import Contract v2" --> Service
    Win -- "Import Contract v2" --> Service
    WebUp -- "Batched Uploads" --> Service
    Service <--> DB
    Service <--> Readers
    Service --> Backup
    Service --> Pages
    Service --> TV
    Service <--> Admin
```

---

## System Requirements

| Requirement | Details |
| --- | --- |
| **Home server OS** | macOS, Linux (Ubuntu/Debian/systemd and others) or Windows 10/11 (64-bit) on a computer that stays at home |
| **Python runtime** | **64-bit CPython 3.12, 3.13 or 3.14** (on a Mac with Intel 3.12 or 3.13), because `onnxruntime` for the local ML readers has packages for these. The core service alone is also tested on 3.15. |
| **Free disk space** | **~4 GB** free during setup (the service installer checks 4,224 MiB, or 640 MiB with `--manual-readers`), ~1.9 GB on disk afterwards (~660 MB of SHA-256-pinned models plus wheels in `~/.ourdays-readers`), plus room for your photos and videos (and watching copies) and a separate backup disk (full breakdown in [`album/SETUP.md`](album/SETUP.md#what-you-need)) |
| **Document OCR** | `tesseract-ocr` with English data (`eng`, Apache-2.0): `brew install tesseract` (macOS), `sudo apt install tesseract-ocr tesseract-ocr-eng` (Ubuntu/Debian), or the Windows Tesseract installer on `PATH` |
| **Videos & highlights (optional)** | `ffmpeg` (with `ffprobe`): `brew install ffmpeg-full` (macOS), `sudo apt install ffmpeg` (Ubuntu/Debian), or `winget install Gyan.FFmpeg` (Windows); already inside the [Docker image](docs/guides/docker.md). Photos work without it; old formats (3GP, AVI, WMV, MPEG, MTS, DV, MKV, WebM) depend on the installed FFmpeg. On slower cores one minute of 1080p takes about 1.5 to 2.5 minutes, and nobody has measured a real weak home server yet ([speed measurements](docs/reference/speed.md#on-a-slow-computer), [Videos in the album](docs/guides/videos.md)) |
| **Memory (videos)** | Measured peak: about 1,400 MB for the album with all its programs (one video at a time), or about 2,100 MB while checking photos at the same time ([speed measurements](docs/reference/speed.md#videos)) |
| **Importer OS** | **macOS 14+** for the Mac app ([build & usage guide](docs/parts/mac-app.md#build-on-another-mac)); **Windows 10/11 x64** for the Windows app, distributed through the Microsoft Store ([guide](windows/README.md)) |
| **Network & HTTPS** | Private home LAN only (`127.0.0.0/8`, `10/8`, `172.16/12`, `192.168/16`, IPv6 ULA/link-local). Computers connected with a 12-digit code use a second encrypted port (`8780` by default; `OURDAYS_APPS_PORT` in Docker). Also supports built-in private-CA HTTPS (`--https`, requires `openssl` CLI for creation/renewal), your own PEM chain (`--cert-file` / `--key-file`), or a same-host reverse proxy (`--proxy-url`). Never forward a public internet port to the album |

---

## Development & Verification

Every change uses **strictly fictional data** (`album/config/family.example.json` and synthetic images). Read [`CONTRIBUTING.md`](CONTRIBUTING.md) and [`AGENTS.md`](AGENTS.md) before opening a pull request.

```sh
# 1. Album service & reader unit tests (from album/, with hosting/requirements.txt installed)
cd album
PYTHONDONTWRITEBYTECODE=1 PYTHONWARNDEFAULTENCODING=1 PYTHONWARNINGS=error::EncodingWarning \
  python3 -B ../scripts/run-tests.py
python3 -B -m unittest test_restore_guide

# 2. Frontend, localization, TV & theme checks (from album/, Node 18+)
node --test test_family_filter.cjs test_album_core.js test_locales.cjs test_tv.cjs

# 3. macOS importer checks & local app bundle (from repo root, macOS 14+ with Command Line Tools)
cd ..
swift run ImportChecks
bash scripts/build-app.sh

# 4. Windows importer engine checks (from repo root, .NET 10 SDK; set TMPDIR=/private/tmp on macOS)
TMPDIR=/private/tmp dotnet run --project windows/Checks

# 5. Documentation & reference coverage check (from repo root, full git clone)
python3 -B scripts/check-docs.py
python3 -B scripts/test_check_docs.py
```

See [`docs/reference/checks.md`](docs/reference/checks.md) for the complete test matrix and [`Fixtures/Import-Cases.json`](Fixtures/Import-Cases.json) / [`Fixtures/Series-Cases.json`](Fixtures/Series-Cases.json) for cross-platform selection scenarios.

---

## FAQ

**Can I run it in Docker?**
Yes, with [one short file](docker/compose.yaml) and `docker compose up -d`: see [Our Days in Docker](docs/guides/docker.md). Our checks run on Linux with Intel and ARM. Docker Desktop on a Mac or a PC should work, but [nobody has told us yet](docs/guides/try-docker.md). You do not need Docker, though. On an ordinary Mac or PC the [automatic start](docs/Home-service.md) is simpler: it uses the computer's own Python, starts with your sign-in, and goes back by itself when an update fails. In Docker on a Mac or a PC the album also cannot be sure that a caller is at home, so there the rule matters even more: never forward its port.

**What downloads during `setup_readers.py`, and is runtime really 100% offline?**
Only the one-time setup step (`album/setup_readers.py`, also called by `scripts/album-service.py install` and `update`) contacts PyPI and Hugging Face over HTTPS to download pinned wheels and four SHA-256-verified models (~660 MB total: OpenCV YuNet, OpenCV SFace, Xenova CLIP ViT-B/32, and NudeNet `320n.onnx`) into `~/.ourdays-readers`. Once setup finishes, the server and reader subprocesses run with `HF_HUB_OFFLINE=1` and `ORT_DISABLE_TELEMETRY=1` and never make outbound network calls. Passing `--manual-readers` skips all model downloads and installs only the two base image wheels.

**How are privacy, biometric data and third-party model licenses handled?**
Uploaded originals stay private, display copies have location and camera data stripped, and home coordinates and birthdays never reach a browser. Face suggestions stay visible to administrators only, and the album adds automatic names only after passing its own accuracy test for that person ([people guide](docs/flows/people.md)). NudeNet 3.4.2 is not bundled and has conflicting upstream licences, so read [`PRIVACY.md`](PRIVACY.md), [`SECURITY.md`](SECURITY.md) and [`THIRD-PARTY-NOTICES.md`](THIRD-PARTY-NOTICES.md#screening-detector) before installing.

---

For support without exposing personal details, see [preparing a sanitized support report](PRIVACY.md#reporting-a-problem). To report a vulnerability privately, see [`SECURITY.md`](SECURITY.md).

**Code signing policy:** [who signs the apps, and how](docs/code-signing.md).

[MIT License](LICENSE)
