# CasaOS / ZimaOS AppStore — Draft Submission

> **Status: Draft only.** Do not open a PR against `IceWhaleTech/CasaOS-AppStore` (or the ZimaOS AppStore repository) until the project owner approves.

## Files in this folder

- [`Apps/OurDays/docker-compose.yml`](Apps/OurDays/docker-compose.yml) — CasaOS / ZimaOS Compose manifest with `x-casaos` service and store metadata (English and Ukrainian), pinned to `ghcr.io/nixvvk/ourdays:v0.1.0-preview.6`.

## Form / PR text (for `IceWhaleTech/CasaOS-AppStore` or ZimaOS AppStore)

- **PR Title:** `Add Our Days (private home family photo and video album)`
- **App Folder:** `Apps/OurDays/docker-compose.yml`
- **Image:** `ghcr.io/nixvvk/ourdays:v0.1.0-preview.6` (`amd64`, `arm64`)
- **Category:** `Gallery`
- **Project / Source:** `https://ourdays.dev/` · `https://github.com/nixvvk/OurDays`
- **Licence:** MIT (application code; container image third-party notices in `THIRD-PARTY-NOTICES.md`)
- **PR Summary text:**
  > Adds **Our Days** (`v0.1.0-preview.6`), a free, open-source (MIT) self-hosted family photo and video album built for home networks and living-room TVs (`/tv.html`).
  >
  > - Supports `amd64` and `arm64` via `ghcr.io/nixvvk/ourdays:v0.1.0-preview.6` (pinned release tag, no `:latest`).
  > - Runs as non-root `UID 1000 / GID 1000` with `read_only: true`, `cap_drop: [ALL]`, `no-new-privileges:true`, and built-in `HEALTHCHECK`.
  > - Uses named Docker volumes (`ourdays_album`, `ourdays_readers`) so first start works automatically with non-root `UID 1000` (zero `chown`, zero root), plus `/DATA/AppData/$AppID/backup` for daily verified backups.
  > - Includes both `en_US` and `uk_UA` metadata and `before_install` tips covering `OURDAYS_HOME_ADDRESS`, UID 1000 permissions, first-start model download (~660 MB), and LAN-only operation.

## Icon and pictures (invented family only)

- **Icon (256x256 PNG):** `https://ourdays.dev/icon.png` (or copy into `Apps/OurDays/icon.png` if submitting directly to `CasaOS-AppStore` where local CDN-mirrored assets are preferred).
- **Thumbnail & screenshots (invented family, AI-generated photos):**
  - `https://raw.githubusercontent.com/nixvvk/OurDays/main/docs/album.jpg` (web album timeline)
  - `https://raw.githubusercontent.com/nixvvk/OurDays/main/docs/tv.png` (1280x720 PNG — living-room TV view)
  - `https://raw.githubusercontent.com/nixvvk/OurDays/main/docs/admin-overview.png` (Admin Overview)

## What CasaOS / ZimaOS AppStore rules ask

Based on `IceWhaleTech/CasaOS-AppStore` contribution rules and ZimaOS AppStore guidelines:

1. **Directory & filename convention:** Apps live in `Apps/<AppName>/docker-compose.yml` (ZimaOS reads the same `x-casaos` Compose format).
2. **Pinned version tag:** Official store PRs reject `:latest` tags; this draft pins `ghcr.io/nixvvk/ourdays:v0.1.0-preview.6`.
3. **Named volumes for `/data/album` and `/data/readers`:** Real container tests confirmed that Docker auto-creates missing host bind paths as `root:root` (`0755`), which blocks non-root `UID 1000` on first start. Using named volumes (`ourdays_album`, `ourdays_readers`) lets Docker initialize both directories from the image's `0700 1000:1000` layout so first start succeeds on the first click with `--read-only`, `--cap-drop=ALL`, and `no-new-privileges:true`. Only `/data/backup` uses a host path (`/DATA/AppData/$AppID/backup`, optional at startup and best pointed at a separate drive writable by UID 1000).
4. **Architectures & health:** `x-casaos.architectures` lists `amd64` and `arm64` (matching the published GHCR multi-arch manifest).
5. **CasaOS/ZimaOS UI check needed:** Verify during real CasaOS/ZimaOS testing that named volumes in `docker-compose.yml` are preserved cleanly by the CasaOS/ZimaOS Store importer and UI editor.
6. **LAN address requirement:** Because CasaOS/ZimaOS launches containers in bridge mode, `OURDAYS_HOME_ADDRESS` must be set to the device's LAN IPv4 address (empty restricts access to `localhost` only).

## AI-usage disclosure

CasaOS / ZimaOS AppStore PR templates do not require a separate AI-disclosure field today. If asked by a store reviewer, include:

> **How it is made:** people design the album, review the work and check the result. A team of AI agents writes and tests the code, by the rules in `AGENTS.md`. Sample screenshots show an invented family generated with AI; the container runs locally with offline models and sends no telemetry.

## Validated locally vs. untested without real CasaOS / ZimaOS

- **Validated locally:**
  - `Apps/OurDays/docker-compose.yml` parses cleanly with Ruby `Psych` YAML parser and passes `deploy/validate_templates.py`.
  - Verified `x-casaos` top-level and service-level keys, `en_US` + `uk_UA` fields, pinned `v0.1.0-preview.6` image tag, ports (`8770`, `8780`), volumes (`/data/album`, `/data/readers`, `/data/backup`), env vars, security hardening flags, and HTTP 200 asset URLs.
  - Verified in a real Linux container (`release/preview-6` `f04e1046`) with named volumes (`ourdays_album`, `ourdays_readers`) + root-owned `0755` `/data/backup` under `read_only`, `cap_drop: [ALL]`, `no-new-privileges:true`, `init: true`: starts cleanly with zero `chown` and serves the HTTP 503 preparing page.
- **Not tested (requires real CasaOS / ZimaOS hardware or VM):**
  - Importing `docker-compose.yml` via CasaOS / ZimaOS "Custom Install" or AppStore UI.
  - Verifying `$AppID` variable expansion, named-volume round-trip in the CasaOS/ZimaOS UI editor, and ownership of `/DATA/AppData/$AppID/backup` for non-root UID 1000.
  - Running `docker compose config` against a full Compose v2 CLI on a Linux CasaOS/ZimaOS host.
  - Verifying `read_only: true` + `tmpfs` + `cap_drop: [ALL]` round-trip through the CasaOS/ZimaOS UI editor.
