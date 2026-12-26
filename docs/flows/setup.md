---
title: Set up a family album
summary: How to go from nothing to a working family album, by hand or with a coding agent, and which steps only a person can do.
type: flow
audience: [family, developer, agent]
sources: [album/SETUP.md, docs/Home-service.md, docs/Agent-setup.md, album/setup_readers.py, album/readers.py, album/home_album.py, album/local_album.py, album/home_tls.py, album/album_config.py, album/config/family.example.json, album/hosting/shared_edits.py, album/hosting/requirements.txt, scripts/album-service.py, scripts/try-demo.py, scripts/check-install.py, scripts/rehearse-install.py, scripts/stage-tv.py, AGENTS.md]
verified: bdb664e
---

# Set up a family album

A family album runs on one computer at home. You can try a disposable demo first, then **choose at Step 1** between an automatic background service (`scripts/album-service.py install` on a fresh, uncreated destination folder — see [`docs/Home-service.md`](../Home-service.md)) or a foreground manual launch (`album/setup_readers.py` + `home_album.py` — see [`album/SETUP.md`](../../album/SETUP.md)), create the first administrator, open the album from a phone and a TV, turn on HTTPS, and check the installation with `check-install.py`. The step-by-step commands are in [`docs/Home-service.md`](../Home-service.md), [`album/SETUP.md`](../../album/SETUP.md) and [`docs/Agent-setup.md`](../Agent-setup.md). This page says what happens at each step and who must do it.

## Who and goal

- A family member, or a coding agent working for them, who wants an album that keeps the family's photos on a computer at home.
- The goal: an album that a second device can open, that has an administrator, that survives a restart and that has a backup.

## Before you start

See [What you need](../../album/SETUP.md#what-you-need) for the full table of supported computers, Python versions, download/installed/free disk sizes, and setup time. In short:

- A Mac, Linux computer, or Windows PC that stays on at home, with 64-bit CPython 3.12, 3.13 or 3.14 (Python 3.15 does not work yet; get 3.14 or 3.13 for: [Mac with an Apple chip](https://www.python.org/ftp/python/3.14.11/python-3.14.11-macos11.pkg), [Mac with Intel](https://www.python.org/ftp/python/3.13.17/python-3.13.17-macos11.pkg), [Windows](https://www.python.org/ftp/python/3.14.11/python-3.14.11-amd64.exe)), Git, and at least ~4 GB free during setup (~1.9 GB stays in use) plus room for photos.
- Your home network only, optional Tesseract (`eng`) for OCR, optional FFmpeg for highlights/music, and `openssl` for built-in HTTPS.

## What only a person does

A coding agent must stop at these steps and let the person act. `AGENTS.md` and `docs/Agent-setup.md` say the same.

| Step | Why |
|---|---|
| Choose the administrator password | It is typed on the admin page with the setup code, or in the terminal, and goes nowhere else. It must never be in a command, a chat or an environment variable. |
| Allow incoming connections when the operating system asks (Mac) or allow private networks (Windows) | Without it other devices cannot open the album. |
| Choose which devices trust the album's certificate | A certificate authority grants broad trust. The owner compares the fingerprint and decides. |
| Choose the family's people, homes and photos | These are private and decide how photos are grouped. |
| Choose the backup folder | It holds every photo. |
| Samsung TV developer mode, signing profile and installation | They need the owner's Samsung account and consent to interrupt the TV. |
| Decide about start-up jobs, a fixed address in the router, and any public network exposure | These change the household's network. The album is not meant to be reachable from the internet. |

## Steps

### 1. Try the demo

| Person does | System does |
|---|---|
| Runs `python3 scripts/try-demo.py --install` from the repository root. | Creates a temporary Python environment, installs `Pillow` and `pillow-heif` from `album/hosting/requirements.txt`, and starts `local_album.py` on 127.0.0.1, port 8770 (`--port` changes it). |
| Opens the printed address in a browser. Tries an event, the language switch and `/tv.html`. | Serves the album's pages and a made-up family with drawn pictures. It also prints the administrator name `test` and a new random password for this start. |
| Presses Ctrl+C. | The demo folder is a temporary folder and is removed when the demo stops. |

With a prepared environment, run `.venv/bin/python local_album.py` from `album/` instead. `--empty` starts without photos, `--folder DIR` keeps the demo between runs, and `--family FILE` takes another family file. The demo listens on this computer only and holds nothing real.

For an unattended test use `try-demo.py --install --check`: it starts the demo on a spare port, runs the nine probes of `check-install.py` and exits.

### 2. Choose startup mode and provision the lasting album

Choose **one** startup path before creating any album folder:

- **Automatic background service (starts at sign-in or boot):** Prepare `album/config/family.json` below, **do not run `home_album.py` first** (because `scripts/album-service.py install` refuses an existing non-empty `OurDaysAlbum` folder), and run `python3 scripts/album-service.py install` from the repository root; see [`docs/Home-service.md`](../Home-service.md). The service installer stages committed files, installs the pinned image wheels, and runs `album/setup_readers.py` automatically.
- **Foreground manual run (`home_album.py` in a terminal):**

| Person does | System does |
|---|---|
| Clones the repository. Installs `tesseract` with English (`eng`). | Makes local OCR available before reader setup records its path. |
| In `album/`, creates a Python 3.12, 3.13 or 3.14 virtual environment (`.venv`) and runs `.venv/bin/python setup_readers.py` (after reviewing [`THIRD-PARTY-NOTICES.md`](../../THIRD-PARTY-NOTICES.md); or appends `--manual-readers` to install only base image wheels without model downloads). | Installs `Pillow` and `pillow-heif` from `scripts/home_service/requirements.lock`, downloads and SHA-256-verifies the four pinned local models (~660 MB) and worker wheels (`album/workers.lock`) into `~/.ourdays-readers`, runs offline self-tests for privacy/documents and faces, says what the installed `ffmpeg` can do, and writes `<venv>/ourdays-readers.json`. Offline afterwards. |
| Optional: copies `config/family.example.json` to `config/family.json` and replaces the made-up family with the real one. | Git ignores `config/family.json`. Without it a new album starts as "Our Days", with no people and no homes. |
| With a settings file: runs `.venv/bin/python album_config.py config/family.json`. | Checks the file and prints the number of members, homes and languages, or names the wrong key. |

The keys are described in the [settings reference](../reference/settings.md). Giving the file name explicitly matters: without it the check silently reads the example family.

### 3. Start the album and create the first administrator

| Person does | System does |
|---|---|
| Runs `.venv/bin/python home_album.py` in a terminal. | Checks that the port (8770) is free, makes the album folder (`OurDaysAlbum` in the home folder, mode 0700), writes `family.json` with this computer's address into it, builds the pages into `web/`, creates the database, starts the service and stores the homes for the trip rule. |
| Allows the operating system's firewall question. | |
| Reads the printed addresses and leaves the program running. | Prints the one-time setup code, the album address, the admin page, the upload page, the TV page, the family, the photo counts, the state of the document check and the album folder. |
| Opens the admin page and enters the setup code, a name and, twice, a password of at least 10 characters. | Stores a PBKDF2 hash, signs the person in and closes the setup code for good. |
| Answers three short questions, or skips them: the album's name, the people and pets, the home town by name. | Saves each answer at once. See [the welcome page](../parts/admin-page.md). |

The setup code is made only for a new album without an administrator. It is also printed when the program runs without a terminal, for example in a container log. Ten wrong tries cancel it, and a restart makes a new one. An administrator can also be added with `home_album.py add-admin NAME`, in a terminal, with the same `--folder` and other options. A password is also accepted twice on standard input, one per line.

The album binds to the home network only when this computer has a home-network address; otherwise it binds to 127.0.0.1 and says so. Every request from an address outside the home ranges is answered with 403. `--this-computer-only` forces 127.0.0.1.

### 4. Connect a phone and a TV

| Person does | System does |
|---|---|
| Opens the printed address on a phone on the same Wi-Fi (not a guest network). | Serves the album pages. A new album says it is empty. |
| Opens `<address>/upload.html` ("Add photos") to add a few photos from the phone, or connects an import app to the address exactly as printed. | Receives the photos, checks them and places them in events by date and place. |
| Opens `<address>/tv.html` in the TV's browser. | Serves the TV view driven by the remote's arrows, OK and Back. |
| Optional: builds the Samsung launcher with `python3 scripts/stage-tv.py ORIGIN` and signs and installs it with Samsung's tools. | `stage-tv.py` writes a private staging folder under `build/samsung/` with the album's origin; see [TV platforms](../TV-platforms.md). |

The import apps accept an `http://` address only in the numeric form `home_album.py` prints. If the router changes the computer's address, the program prints the new one at the next start. Reserve the address in the router, or give the computer a name and start with `--address http://that-name:8770`. The `--address` option alone does not turn on TLS.

### 5. Choose how the album is protected on the network

| Option | What it is | When to use it |
|---|---|---|
| Plain HTTP on the home network | The default. Passwords and photos cross the network unencrypted. | A trusted network, or a trial on this computer only. |
| Built-in HTTPS | `home_album.py --https`. The album makes its own certificate authority and a server certificate, then deletes the signing key. | A lasting album on a home network. |
| A web server with a certificate in front | A custom reverse-proxy layout (`album/hosting/README.md`). There is no install script. | A host with its own administrator. |

Built-in HTTPS:

| Person does | System does |
|---|---|
| Chooses a stable address: a reserved private IPv4 address, `localhost`, or a name ending in `.local` or `.home.arpa` that already resolves on the devices. Checks that `openssl version` works. | |
| Stops the album and starts it with `home_album.py --https`, adding `--address https://NAME:PORT` for a fixed name. The port must equal `--port`. | `home_tls.host_for` checks the address. `home_tls.generate` makes `https/ca.crt` (valid 366 days), a signed `https/server.crt` (365 days) and `https/server.key` (mode 0600), and deletes the signing key. The album checks the certificate in memory before it binds. The port then answers HTTPS only. |
| Reads the printed SHA-256 fingerprint and the expiry date. | |
| Copies only `https/ca.crt` to each device by a trusted route, compares the fingerprint with `openssl x509 -in ca.crt -noout -fingerprint -sha256`, and decides whether that device trusts it. | The public certificate can also be fetched from `/api/tls/ca` over a connection that is already trusted. |
| Opens the full `https://` address, signs in and checks a photo and the TV page. | |

Renewal is manual: stop the album and run once with `--https --renew-https` (and the wanted address). The old folder is renamed `https-previous-<random>`. The old authority must be removed from each device and the new one trusted. Do not put `--renew-https` in a start-up command. An album that has an `https/` folder refuses to start without `--https`. Some TVs cannot install a private authority: test the TV before switching.

### 6. Check the installation

| Person does | System does |
|---|---|
| In a second terminal at the repository root runs `python3 scripts/check-install.py http://127.0.0.1:8770` (or the album's `https://` address, adding `--ca-file PATH` for a verified public authority). | Makes nine GET requests and prints one line per route, `ok` or a short reason. It follows no redirects, sends no credentials and prints no content. |
| Opens the album from a second device. Signs in on the admin page. Sets a backup folder under "Backup" and runs "Back up now". | Writes the first backup. |

`check-install.py` exits 0 when every route passes and 1 otherwise. The admin route passes only when an administrator exists, so a new album without one fails that line.

The nine routes: `/api/health`, `/api/import/info` (import contract 2 and a member list), `/api/uploads/status` (enabled, index ready, originals kept), `/api/admin/session` (configured, not signed in), `/` (album page), `/uk.html`, `/admin.html`, `/upload.html`, `/tv.html`.

`scripts/rehearse-install.py` runs steps 1 to 3 and 6 automatically with the example family for the continuous checks; see [checks](../reference/checks.md).

## Diagram

```mermaid
flowchart TD
    A["Demo: try-demo.py --install"] --> M{"Choose launch mode first"}
    M -- "Automatic service (fresh folder)" --> S["album-service.py install (family.json optional)"]
    M -- "Foreground terminal" --> B["setup_readers.py (family.json optional)"]
    B --> C["home_album.py (activates offline readers)"]
    S --> D["First administrator: setup code on the admin page, or the installer's question"]
    C --> D
    D --> E["Phone and TV open the address"]
    E --> F{"Encrypt?"}
    F -- "no" --> G["check-install.py"]
    F -- "yes" --> H["--https and device trust: person decides"]
    H --> G
    G --> I["Backup folder and first backup"]
```

## What can go wrong

| What the person sees | Cause and fix |
|---|---|
| `Port 8770 is taken...` | Another program or album uses the port. Stop it or pass `--port`. |
| `This is Python 3.15. Our Days needs 3.12, 3.13 or 3.14.` (Python 3.15 does not work yet) | Open the link in the message, install that Python beside the other one, and run the command below the link. Nothing was installed so far. |
| First start stopped before it finished | Run the same command with the same settings and folder. A marked, empty setup can resume. If it refuses, keep every file and check the folder before trying a new one. Never remove a database or create a marker by hand. |
| `... already holds other files` | `--folder` points at a folder without an album that has other content. Choose a new or empty folder. |
| `...: not found` with the name of a settings file | The file named with `--family`, or a link at `config/family.json`, leads nowhere. Correct it. A new album also starts without `--family`. |
| `... holds an album without its family.json` | The album's own settings copy is gone. Start with `--family FILE`; a backup keeps the file in `private/family.json`. |
| A message naming a key such as `members[1].aliases` | The file is invalid. The number counts from zero. |
| `No module named 'PIL'` | A different Python than the one of step 2. |
| `This album uses HTTPS. Start it with --https` | The folder has an HTTPS identity. |
| `HTTPS setup failed. ...` | `openssl` is missing, the address is not private, or the port differs from `--port`. |
| A phone cannot open the address | Wrong network, guest isolation, or a firewall that blocks Python. |
| `Invalid site address` (403) | The album was opened by a name it does not know. Use the printed address or list the name in `server.otherHosts`. |
| `The album answers on the home network only` (403) | The request came from outside the home ranges, for example over a VPN. |
| The admin page asks for a setup code | A new album. The code is in the terminal or log where the album was started. Start it again for a new one. |
| The admin page is closed | No administrator, and no setup code: ten wrong tries cancelled it, or every administrator was removed. Start the album again, or run `add-admin`. |
| `check-install.py` prints `certificate or TLS issue` | The device does not trust the authority. Use `--ca-file` for one check. |

## How to undo

- Stop the album with Ctrl+C. Nothing else is installed system-wide.
- To remove the album, delete the album folder. This deletes all photos and the database; take a [backup](backup-and-restore.md) first.
- To remove an administrator: `python hosting/shared_edits.py remove-admin NAME --db FOLDER/album.sqlite3`. To reset a password: `home_album.py add-admin NAME`.
- To drop HTTPS: not supported. An album with an HTTPS identity refuses plain HTTP.
- A demo disappears when it stops.

## Code and routes involved

- `album/setup_readers.py`, `album/readers.py`: `install`, `activate`, `probe`.
- `scripts/album-service.py`: `install`, `status`, `update`, `start`, `stop`, `remove`, `erase`.
- `album/home_album.py`: `main`, `build`, `family_for_home`, `home_handler`, `add_admin`, `home_address`.
- `album/container.py`, `Dockerfile`, `compose.yaml`: the start in Docker; `docker/compose.yaml` for the ready image; `compose.linux.yaml` for the home network of a Linux computer. See [commands](../reference/commands.md#albumcontainerpy-dockerfile-and-composeyaml).
- `album/local_album.py`: `main`, `build`, `build_pages`, `starting_photos`.
- `album/home_tls.py`: `host_for`, `generate`, `load`, `prepare`, `verify`.
- `album/album_config.py`: `load`, `Config`.
- `album/hosting/shared_edits.py`: `serve`, `add-admin`, `Admin`.
- `scripts/try-demo.py`, `scripts/check-install.py`, `scripts/stage-tv.py`.
- Routes the check uses: `/api/health`, `/api/import/info`, `/api/uploads/status`, `/api/admin/session`, `/`, `/uk.html`, `/admin.html`, `/upload.html`, `/tv.html`. The certificate route is `/api/tls/ca`.
- Tests: `album/test_home_album.py`, `album/test_setup_code.py`, `album/test_local_album.py`, `album/test_config.py`, `scripts/rehearse-install.py`.

Related: [commands](../reference/commands.md), [settings](../reference/settings.md), [backup and restore](backup-and-restore.md), [scripts and demo](../parts/scripts-and-demo.md).
