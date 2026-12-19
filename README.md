# Our Days

**A self-hosted, offline-first family photo album that one household runs on a computer at home.**

Our Days brings separate private photo libraries together into one shared home album — browsable in **English and Ukrainian** on phones and laptops, playable from the sofa on a **living-room TV slideshow**, sorted locally by **offline ML and OCR workers** with zero cloud calls at runtime, fed by **native macOS and Windows import apps**, and protected by **verified daily backups**.

- **Private to your home network:** Runs on a Mac, Linux computer or Windows PC at home. Photos, face vectors, home coordinates and decisions never leave your computer. There is no cloud account, no analytics and no telemetry.
- **Selective native importers (import contract v2):** Pick who to **Include**, **Only together**, or **Keep out** (a Keep-out match vetoes the entire group photo) before anything leaves your library. Native apps for **macOS** ([`docs/parts/mac-app.md`](docs/parts/mac-app.md) — Apple Photos, Google Photos Takeout and local folders) and **Windows** ([`docs/parts/windows-app.md`](docs/parts/windows-app.md) — Google Photos Takeout ZIPs/folders and local folders), plus browser upload (`/upload.html`).
- **Offline local ML & OCR sorting:** A one-time setup downloads SHA-256-pinned models into `~/.ourdays-readers`. At runtime, isolated offline workers hold documents, screenshots and private exposure cues for administrator review, group near-identical bursts into expandable stacks, and build live face-review suggestions without ever assigning automatic names behind your back.
- **Bilingual web album & TV view:** Light, Dark and Christmas themes in English and Ukrainian, remote-driven `/tv.html` slideshow with English/Ukrainian remote controls and generated titles (user-written titles stay as stored, with an optional [Samsung Tizen launcher](tv/README.md) and [guides for other TVs](docs/guides/build-a-tv-app.md)), metadata-stripped print downloads, and daily snapshots verified by `restore_check.py`.

> **Before using real photos:** Read [known limits and tested devices](album/dist/known-limits.txt), [what stays private](PRIVACY.md), and [third-party notices](THIRD-PARTY-NOTICES.md) (including the licensing note on the optional screening detector). Keep your original libraries intact and test a backup restore first.

---

## Quick Start

Choose where you want to start:

| Path | Best for | Where to go |
| --- | --- | --- |
| **1. Set up a home server** | Installing a lasting family album on a Mac, Linux PC or Windows PC (choose automatic startup vs. manual terminal launch **before** creating the album folder) | Automatic sign-in/boot service: [`docs/Home-service.md`](docs/Home-service.md)<br>Foreground terminal launch: [`album/SETUP.md`](album/SETUP.md)<br>Guided setup with an AI assistant: [`docs/Agent-setup.md`](docs/Agent-setup.md) |
| **2. Import photos from Mac or Windows** | Selecting people, excluding bystanders or private rules, previewing counts and transferring photos to your home server | macOS importer (Apple Photos, Takeout, folders): [`docs/parts/mac-app.md`](docs/parts/mac-app.md)<br>Windows importer (Takeout ZIPs/folders, folders): [`docs/parts/windows-app.md`](docs/parts/windows-app.md) · [`windows/README.md`](windows/README.md)<br>Exporting from Google Photos: [`docs/guides/google-takeout.md`](docs/guides/google-takeout.md) |
| **3. Explore architecture & docs** | Understanding every user flow, component boundary, HTTP route, SQLite table and design decision | Documentation index: [`docs/README.md`](docs/README.md)<br>Function catalogue: [`docs/features.md`](docs/features.md)<br>Compact index for AI assistants: [`docs/llms.txt`](docs/llms.txt) |

### Try a disposable fictional demo in 60 seconds

With Git and Python 3.12+ installed, run these three commands to open a temporary **fictional** album on `127.0.0.1` (no real photos, no cloud calls beyond installing `Pillow` and `pillow-heif` into a temporary venv; on Windows PowerShell put the clone URL on one line and use `py` instead of `python3`):

```sh
git clone \
  https://github.com/nixvvk/OurDays
cd OurDays
python3 scripts/try-demo.py --install
```

Open the printed loopback address in your browser (no sign-in needed), switch between English and Ukrainian, try `/tv.html` with your arrow keys, or sign in to `/admin.html` using the temporary terminal login. Press `Ctrl+C` to stop — the temporary demo folder disappears automatically. (Add `--check` for a headless nine-probe verification.)

![Our Days People step with fictional sample records and private exclusions](docs/demo.png)

---

## Architecture

```mermaid
flowchart LR
    subgraph Senders["Devices Sending Photos"]
        Mac["macOS App (Swift)\nApple Photos · Takeout · Folders"]
        Win["Windows App (.NET 10 WPF)\nTakeout ZIPs/Folders · Folders"]
        WebUp["Browser /upload.html\n& agent_upload.py"]
    end

    subgraph Home["Home Server (Home LAN / HTTPS only)"]
        Service["Album Service (Python)\nhome_album.py / album-service.py\nalbum/hosting/"]
        DB["Local Storage\nalbum.sqlite3 · uploads/originals/\nuploads/images/ (EXIF stripped)"]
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
| **Python runtime** | **64-bit CPython 3.12+** (`CPython 3.12` recommended so prebuilt `onnxruntime` wheels are available for the local ML readers; the core service is tested on Python 3.12 and 3.15) |
| **Free disk space** | **~3 GB** for the isolated reader environment (`~/.ourdays-readers`, ~660 MB of SHA-256-pinned models plus wheels and staging space), plus local storage for original photos and a **separate disk or NAS share** for backups |
| **Document OCR** | `tesseract-ocr` with English data (`eng`, Apache-2.0): `brew install tesseract` (macOS), `sudo apt install tesseract-ocr tesseract-ocr-eng` (Ubuntu/Debian), or the Windows Tesseract installer on `PATH` |
| **Importer OS** | **macOS 14+** for the Mac app ([build & usage guide](docs/parts/mac-app.md#build-on-another-mac)); **Windows 10/11 x64** for the Windows app ([guide](windows/README.md)) |
| **Network & HTTPS** | Private home LAN only (`127.0.0.0/8`, `10/8`, `172.16/12`, `192.168/16`, IPv6 ULA/link-local). Supports built-in private-CA HTTPS (`--https`, requires `openssl` CLI for creation/renewal), your own PEM chain (`--cert-file` / `--key-file`), or a same-host reverse proxy (`--proxy-url`). Never forward a public internet port to the album |

---

## Development & Verification

Every change uses **strictly fictional data** (`album/config/family.example.json` and synthetic images). Read [`CONTRIBUTING.md`](CONTRIBUTING.md) and [`AGENTS.md`](AGENTS.md) before opening a pull request.

```sh
# 1. Album service & reader unit tests (from album/, with hosting/requirements.txt installed)
cd album
PYTHONDONTWRITEBYTECODE=1 PYTHONWARNDEFAULTENCODING=1 PYTHONWARNINGS=error::EncodingWarning \
  python3 -B -m unittest test_readers test_shared_edits test_admin test_uploads test_import test_local_album test_home_album test_https_client test_config test_restore_guide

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

**Why is Docker not required?**
Our Days is built for an ordinary home computer owned by a family, without requiring root daemons, container bridge networking on home Wi-Fi, or volume permission troubleshooting. The album service needs only Python 3.12+ and two base image wheels (`Pillow` and `pillow-heif`), and [`scripts/album-service.py`](docs/Home-service.md) registers a native per-user startup job (`launchd` on macOS, `systemd --user` on Linux, Task Scheduler on Windows) with verified rollback on updates.

**What downloads during `setup_readers.py`, and is runtime really 100% offline?**
Only the one-time setup step (`album/setup_readers.py`, also called by `scripts/album-service.py install` and `update`) contacts PyPI and Hugging Face over HTTPS to download pinned wheels and four SHA-256-verified models (~660 MB total: OpenCV YuNet, OpenCV SFace, Xenova CLIP ViT-B/32, and NudeNet `320n.onnx`) into `~/.ourdays-readers`. Once setup finishes, the server and reader subprocesses run with `HF_HUB_OFFLINE=1` and `ORT_DISABLE_TELEMETRY=1` and never make outbound network calls. Passing `--manual-readers` skips all model downloads and installs only the two base image wheels.

**How are privacy, biometric data and third-party model licenses handled?**
Uploaded originals stay off public routes, display and print copies have EXIF/GPS metadata stripped, home coordinates and birthdays never reach a browser, and shipped starter thresholds are aggregate numbers only — never trained weights from real families. Face recognition suggestions stay private to signed-in administrators and never auto-name anyone unless an administrator passes a 100-photo blind check and explicitly switches automatic naming on for that person. Note that NudeNet 3.4.2 carries conflicting upstream license declarations (MIT on PyPI vs. AGPL-3 in its repository) and is never bundled in this repository; review [`PRIVACY.md`](PRIVACY.md), [`SECURITY.md`](SECURITY.md) and [`THIRD-PARTY-NOTICES.md`](THIRD-PARTY-NOTICES.md#screening-detector) before installing.

---

For support without exposing personal details, see [preparing a sanitized support report](PRIVACY.md#reporting-a-problem). To report a vulnerability privately, see [`SECURITY.md`](SECURITY.md).

[MIT License](LICENSE)
