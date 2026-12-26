# TrueNAS Apps (Community Train) — Draft Submission

> **Status: Draft only.** Do not open a PR or GitHub Discussion in `truenas/apps` until the project owner approves.

## Files in this folder

- [`apps/ourdays/app.yaml`](apps/ourdays/app.yaml) — Community-train app metadata (`app_version: v0.1.0-preview.6`, `run_as_context` UID/GID 568 `apps`, categories, icon, screenshots).
- [`apps/ourdays/questions.yaml`](apps/ourdays/questions.yaml) — Interactive TrueNAS UI configuration schema (home address, HTTPS, host network toggle, ports `8770`/`8780`, `/data/album`, `/data/readers`, `/data/backup`, resource limits).
- [`apps/ourdays/templates/docker-compose.yaml`](apps/ourdays/templates/docker-compose.yaml) — Reference container runtime contract matching `Dockerfile`, `compose.yaml`, and `album/container.py`.

## Form / PR text (for `truenas/apps` community train)

- **Train:** `community` (`trains/community/ourdays/`)
- **App Name:** `ourdays` (`Our Days`)
- **App Version:** `v0.1.0-preview.6`
- **Image:** `ghcr.io/nixvvk/ourdays:v0.1.0-preview.6` (`linux/amd64`, `linux/arm64`)
- **Category:** `media`
- **Home / Source:** `https://ourdays.dev/` · `https://github.com/nixvvk/OurDays`
- **PR / Request description:**
  > Adds **Our Days** (`v0.1.0-preview.6`), a free, open-source (MIT) private family photo and video album built for home networks and living-room TVs (`/tv.html`).
  >
  > - Non-root container running as TrueNAS `apps` (`UID 568`, `GID 568`), `read_only: true`, `cap_drop: [ALL]`, `no-new-privileges:true`, `tmpfs /tmp:size=64m`, built-in `HEALTHCHECK` (`start-period=60m` while first-start offline ML models download into `/data/readers`).
  > - Three storage mounts: `/data/album` (persistent photos + SQLite DB), `/data/readers` (~1.9 GB re-downloadable ML reader cache), and `/data/backup` (recommended on a separate ZFS pool/drive).
  > - Supports both bridge mode (with `OURDAYS_HOME_ADDRESS`) and optional Linux host-network mode (`OURDAYS_NETWORK=host`) for LAN-only source-IP filtering.
  > - Never meant to be exposed to the public internet (home LAN only, zero telemetry).

## Icon and pictures (invented family only)

- **Icon (256x256 PNG):** `https://ourdays.dev/icon.png` (TrueNAS Apps recommends square PNG or SVG icons hosted on a stable URL; `icon.png` is 256x256 PNG).
- **Screenshots (invented family, AI-generated photos):**
  - `https://raw.githubusercontent.com/nixvvk/OurDays/main/docs/album.png` (web album timeline)
  - `https://raw.githubusercontent.com/nixvvk/OurDays/main/docs/tv.png` (1280x720 PNG — living-room TV view)
  - `https://raw.githubusercontent.com/nixvvk/OurDays/main/docs/admin-overview.png` (Admin Overview)

## What TrueNAS Apps rules ask

Based on `truenas/apps` (`CONTRIBUTING.md` and community-train review guidelines for TrueNAS SCALE 24.10+ Docker-based apps):

1. **`ix_apps` Python renderer & generated files:** TrueNAS SCALE 24.10+ (Electric Eel / Fangtooth) renders Docker Compose manifests via `templates/docker_compose.py` using the shared `ix_apps` library (`library/base_v2_*`) and automatically computes `lib_version_hash`, `app_versions.json`, `metadata.yaml`, and `ix_values.yaml` via repo scripts. The `templates/docker-compose.yaml` in this draft captures the exact container contract so porting it into `templates/docker_compose.py` inside a fork of `truenas/apps` is mechanical.
2. **Non-root `run_as_context` (`568:568`):** TrueNAS SCALE's built-in `apps` user is `568:568`, with zero Linux capabilities (`capabilities: []`). Verified on `release/preview-6` (`f04e1046`) in a real Linux container (`--user 568:568`, `--read-only`, `--cap-drop=ALL`, `no-new-privileges:true`): `568:568`-owned `0755` datasets work with no manual `chmod 700` (`album/container.py` tightens `/data/readers` to `0700` automatically), serving the HTTP 503 preparing page and completing first start, reader install, photo upload, restart, backup, and `restore_check.py`.
3. **Storage & ACL permissions:** TrueNAS SCALE `ix_volume` datasets (owned by `568:568` automatically) or `host_path` datasets granting write access to `UID 568 / GID 568` satisfy `album/container.py`'s `os.path.ismount` and `os.access(..., os.W_OK)` checks on `/data/album` and `/data/readers`.
4. **No `:latest` tags & automated version bumps:** `truenas/apps` pins exact image tags (and digests via Renovate). `v0.1.0-preview.6` is pinned directly.
5. **Healthcheck & first-start time:** First start downloads ~660 MB of offline models into `/data/readers` and returns HTTP 503 ("still preparing") until ready; the image `HEALTHCHECK` sets `start-period=60m` so TrueNAS does not restart-loop the container during initial setup.
6. **App request / PR process:** New apps in `truenas/apps` follow the community-train contribution flow (opening an app request or PR against `truenas/apps` with unit test fixtures under `templates/test_values/`).

## AI-usage disclosure

TrueNAS Apps' [App Addition PR template](https://github.com/truenas/apps/blob/master/.github/PULL_REQUEST_TEMPLATE/app_addition.md) has an explicit **AI** section with a checkbox:

```markdown
# AI

- [ ] Part or All of this PR was generated by an LLM.
```

Always check this box (`- [x]`) openly, and include the exact explanation from our `README.md`:

> **How it is made:** people design the album, review the work and check the result. A team of AI agents writes and tests the code, by the rules in `AGENTS.md`. Sample screenshots show an invented family generated with AI; the app itself runs locally on your home network with offline models and sends no telemetry.

## Validated locally vs. untested without real TrueNAS SCALE

- **Validated locally:**
  - `app.yaml`, `questions.yaml`, and `templates/docker-compose.yaml` parse cleanly with Ruby `Psych` YAML parser and pass `deploy/validate_templates.py`.
  - Required container settings (`ghcr.io/nixvvk/ourdays:v0.1.0-preview.6`, UID/GID `568`, `read_only: true`, `cap_drop: [ALL]`, `no-new-privileges:true`, ports `8770`/`8780`, volumes `/data/album`, `/data/readers`, `/data/backup`) cross-checked against `Dockerfile`, `compose.yaml`, and `album/container.py`, and verified in a real Linux container (`release/preview-6` `f04e1046`).
  - Icon and screenshot URLs verified HTTP 200.
- **Not tested (requires `truenas/apps` repo tooling & real TrueNAS SCALE):**
  - Porting `templates/docker-compose.yaml` into `truenas/apps`'s `ix_apps` Python renderer (`templates/docker_compose.py`) and generating `lib_version_hash` / `app_versions.json` / `metadata.yaml` via TrueNAS's CI scripts.
  - Running TrueNAS's `ci.py` schema validation and `templates/test_values/` test suite.
  - Deploying on a real TrueNAS SCALE (24.10+) host, verifying ZFS dataset ACLs for UID 568, `OURDAYS_NETWORK=host` detection on a TrueNAS NIC, and portal URL rendering.
