# Unraid Community Applications — Draft Submission

> **Status: Draft only.** Do not submit externally until the project owner approves and creates the required Unraid Forum support thread.

## Files in this folder

- [`ca_profile.xml`](ca_profile.xml) — Maintainer profile file read by Unraid Community Applications (`ca.unraid.net`).
- [`templates/ourdays.xml`](templates/ourdays.xml) — `<Container version="2">` template pinned to `ghcr.io/nixvvk/ourdays:v0.1.0-preview.6`.

## Form text (for the Unraid CA submission thread / repository registration)

- **App Name:** Our Days
- **Repository:** `ghcr.io/nixvvk/ourdays:v0.1.0-preview.6`
- **Category:** `MediaApp:Photos`
- **Project URL:** `https://ourdays.dev/`
- **Source URL:** `https://github.com/nixvvk/OurDays`
- **Support URL (draft):** `https://github.com/nixvvk/OurDays/discussions` *(Note: Unraid CA requires a dedicated thread in the official Unraid Forums under Docker Containers before acceptance — update `<Support>` in `ourdays.xml` and `<Forum>` in `ca_profile.xml` once the owner opens that thread.)*
- **Short description:**
  > Free, open-source (MIT) family photo and video album for your home network and TV. Each person picks what to share from Apple Photos, Google Takeout, folders, or the browser; Our Days organizes photos into events and trips with offline face, document, screenshot, and privacy checks (no cloud, no telemetry).
- **Template repository URL (if hosted from this repo):**
  `https://github.com/nixvvk/OurDays` (or a dedicated `nixvvk/unraid-templates` repository containing `ca_profile.xml` and `templates/ourdays.xml`, which is the cleanest layout for Unraid CA's automated feed parser).

## Icon and pictures (invented family only)

- **Template `<Icon>` (256x256 PNG):** `https://ourdays.dev/icon.png` (Unraid CA requires a direct PNG/JPG/WebP image URL, ideally square 256x256–512x512, not SVG).
- **Forum support thread screenshots (invented family, AI-generated photos):**
  - Album timeline: `https://raw.githubusercontent.com/nixvvk/OurDays/main/docs/album.png`
  - TV slideshow view: `https://raw.githubusercontent.com/nixvvk/OurDays/main/docs/tv.png`
  - Admin overview: `https://raw.githubusercontent.com/nixvvk/OurDays/main/docs/admin-overview.png`

## What Unraid Community Applications rules ask

Based on the Unraid Community Applications submission guidelines (`forums.unraid.net` / `ca.unraid.net`):

1. **XML Schema v2 (`<Container version="2">`):** Must include `<Name>`, `<Repository>`, `<Overview>`, `<Category>`, `<Icon>`, `<Project>`, `<Support>`, `<TemplateURL>`, and valid `<Config>` entries. Avoid `<Beta>` or empty placeholder tags that break CA XML parsing.
2. **Active support thread on Unraid Forums:** CA requires a real Unraid Forums support thread (linking only to GitHub Issues/Discussions is normally rejected during CA review). The owner must open an Unraid Forums account and thread before applying.
3. **No `:latest` ambiguity / pinned release updates:** Using `ghcr.io/nixvvk/ourdays:v0.1.0-preview.6` keeps installs reproducible; remember to bump the tag in `ourdays.xml` on each release.
4. **Permissions on Unraid (`--user 99:100`):** Unraid's `appdata` share uses `nobody:users` (`99:100`), so the template passes `--user 99:100` in `<ExtraParams>`. Verified on `release/preview-6` (`f04e1046`) in a real Linux container (`--read-only`, `--cap-drop=ALL`, `no-new-privileges:true`): `99:100`-owned `0755` folders work with no manual `chmod 700` (`album/container.py` tightens `/data/readers` to `0700` automatically). **Still required on Unraid:** also verified on `f04e1046` that when the host folder does not exist yet, Docker auto-creates it as `root:root` (`0755`) and the container exits with `"This container's user (uid 99) cannot write to /data/album"`. Users should still create the folder via Unraid's File Manager/Shares UI first (so it belongs to `99:100`), or use named Docker volumes if using Docker Compose Manager.
5. **Network mode choice:** The template defaults to `bridge` with `OURDAYS_HOME_ADDRESS` so port mappings appear cleanly in Unraid's Docker tab. Linux `host` mode (`OURDAYS_NETWORK=host`) is also supported by the image for automatic LAN IP detection and LAN-only source-IP filtering.
6. **No deceptive donation / affiliate links:** `<DonateText/>` and `<DonateLink/>` are left empty.

## AI-usage disclosure

Unraid Community Applications does not currently have a mandatory AI-disclosure checkbox, though forum reviewers appreciate transparency in the support thread. Include this note in the Unraid Forum post if asked:

> **How it is made:** people design the album, review the work and check the result. A team of AI agents writes and tests the code, by the rules in `AGENTS.md`. Sample screenshots show an invented family generated with AI; the app itself runs locally on your home network with offline models and sends no telemetry.

## Validated locally vs. untested without real Unraid

- **Validated locally:**
  - `ca_profile.xml` and `templates/ourdays.xml` parse cleanly with Python `xml.etree.ElementTree`.
  - Required CA v2 tags, ports (`8770`, `8780`), volumes (`/data/album`, `/data/readers`, `/data/backup`), env vars (`OURDAYS_HOME_ADDRESS`, `OURDAYS_PORT`, `OURDAYS_APPS_PORT`, `OURDAYS_HTTPS`), pinned `v0.1.0-preview.6` tag, and security `ExtraParams` verified against `Dockerfile`, `compose.yaml`, and `album/container.py`.
  - Verified in a real Linux container (`release/preview-6` `f04e1046`) with `--user 99:100 --read-only --tmpfs /tmp:size=64m --cap-drop=ALL --security-opt no-new-privileges:true --init`: `99:100`-owned `0755` `/data/readers` tightens automatically to `0700` and serves the HTTP 503 preparing page; missing bind dirs auto-created as `0:0 0755` exit cleanly with the UID-99 ownership message.
  - Icon and screenshot URLs verified HTTP 200.
- **Not tested (requires real Unraid OS):**
  - Rendering and installing `ourdays.xml` inside Unraid's Docker / Community Applications UI.
  - Verifying Unraid's `[IP]` and `[PORT:8770]` WebUI token substitution.
  - Testing `ExtraParams` (`--user 99:100 --read-only --tmpfs /tmp:size=64m --cap-drop=ALL --security-opt no-new-privileges:true --init`) on Unraid's Docker engine and verifying `os.path.ismount` on Unraid `/mnt/user/appdata` bind mounts.
