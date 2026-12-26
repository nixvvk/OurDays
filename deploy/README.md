# Home-server catalogue drafts (`deploy/`)

Draft submission packages for listing **Our Days** (`ghcr.io/nixvvk/ourdays:v0.1.0-preview.6`) in three home-server app catalogues:

1. [Unraid Community Applications](unraid/SUBMISSION.md) — `deploy/unraid/`
2. [CasaOS / ZimaOS AppStore](casaos/SUBMISSION.md) — `deploy/casaos/`
3. [TrueNAS Apps (Community train)](truenas/SUBMISSION.md) — `deploy/truenas/`

> [!IMPORTANT]
> **Drafts only.** Nothing in this folder has been submitted to any external catalogue, no external accounts have been created, and no maintainers outside this repository have been contacted. The project owner decides whether and when to submit each listing.

## Container image and runtime facts

All three drafts target the same release image and match [Dockerfile](../Dockerfile), [compose.yaml](../compose.yaml), and [album/container.py](../album/container.py):

| Setting | Value | Notes |
|---|---|---|
| Image | `ghcr.io/nixvvk/ourdays:v0.1.0-preview.6` | Pinned release tag (never `:latest`); `linux/amd64` and `linux/arm64` |
| Source image | `ghcr.io/nixvvk/ourdays:v0.1.0-preview.6-source` | Companion source & licence archive published alongside the runtime image |
| Container user | Default `ourdays` (`1000:1000`); also tested with `--user 99:100` (Unraid `nobody:users`) and `--user 568:568` (TrueNAS `apps`) | Non-root; named volumes auto-initialize for `1000:1000`; user-owned `0755` folders work automatically (`container.py` in `v0.1.0-preview.6` tightens `/data/readers` to `0700` and sets `HOME=/data/readers`) |
| Web / TV / Admin port | `8770/tcp` (`OURDAYS_PORT`) | Same port inside and outside; opens `/`, `/tv.html`, `/admin.html` |
| Encrypted import-apps port | `8780/tcp` (`OURDAYS_APPS_PORT`) | Same port inside and outside; stays closed until an admin creates the first 12-digit code |
| LAN address | `OURDAYS_HOME_ADDRESS` | Server's private IPv4 address on the home network (if left empty, opening from another device returns a bilingual HTTP 403 page pointing to `OURDAYS_HOME_ADDRESS`; in Linux host-network mode `OURDAYS_NETWORK=host` detects it automatically) |
| Built-in HTTPS | `OURDAYS_HTTPS` (`0` or `1`) | Optional self-signed HTTPS; devices must trust `ca.crt` |
| Persistent album data | `/data/album` | Originals, SQLite DB, thumbnails, videos — **do not delete**; checked by `os.path.ismount` |
| ML reader cache | `/data/readers` | ~660 MB models + Python packages (~1.9 GB unpacked) downloaded on first start; checked by `os.path.ismount` |
| Backup mount | `/data/backup` | Separate disk/pool recommended; enter `/data/backup` on the admin page |
| Security hardening | `read_only`, `tmpfs /tmp:size=64m`, `cap_drop: ALL`, `no-new-privileges:true`, `init: true`, `stop_grace_period: 1m` | Matches [compose.yaml](../compose.yaml) |
| First start & health check | Built-in `HEALTHCHECK` (`start-period=60m`) | Serves an HTTP 503 "still preparing" page while readers download, then prints a one-time setup code in container logs |
| Network exposure | **LAN-only** | Never port-forward `8770` or `8780` to the internet and never put behind a public tunnel |
| Minimum resources | 2 GB RAM recommended (1 GB tight minimum), ~5 GB disk + photos | FFmpeg and Tesseract OCR (English) are already inside the image |

## Icon and screenshots (invented family only)

Every graphic referenced by these drafts uses the project icon or the invented fictional family from the public site and repository — never real family photos:

- **Icon (256x256 PNG):** `https://ourdays.dev/icon.png` (512x512 PNG also at `https://raw.githubusercontent.com/nixvvk/OurDays/main/tv/icon.png`)
- **Web album view (2000x1428 PNG):** `https://raw.githubusercontent.com/nixvvk/OurDays/main/docs/demo.png`
- **Living-room TV view (1280x720 PNG):** `https://raw.githubusercontent.com/nixvvk/OurDays/main/docs/tv.png`
- **Admin overview (1280x967 PNG, live after Preview 6 ships):** `https://ourdays.dev/admin-overview.png` (and `docs/admin-overview.png` once `release/preview-6` merges to `main`)

## Honest AI-usage disclosure

If a catalogue form, reviewer, or PR template asks how AI was used in building Our Days or these templates, use the same plain disclosure we publish on [ourdays.dev/llms.txt](https://ourdays.dev/llms.txt):

> People design Our Days, review every change, and test the result. A team of AI agents writes and tests the code under repository rules (`AGENTS.md`). Sample photos on the website and in screenshots are AI-generated of an invented family; the app itself runs offline at home with local face, document, screenshot, and privacy models and sends no telemetry.

## Validation status

Run the local template check from the repository root:

```sh
python3 deploy/validate_templates.py
```

| Catalogue | Validated locally | Not yet tested (needs real NAS / OS) |
|---|---|---|
| Unraid CA | XML well-formedness, required `<Container version="2">` and `ca_profile.xml` fields, real Linux container run on `release/preview-6` (`f04e1046`) as `--user 99:100` (`--read-only`, `--cap-drop=ALL`, `no-new-privileges:true`: `0755 -> 0700` tightening on `/data/readers`, 503 preparing page, missing-dir root-ownership failure check, plus full E2E readers/setup/photo/backup/`restore_check.py`), live asset URLs | Installing through Unraid Community Applications UI, `[IP]` WebUI substitution, Unraid Forum support thread setup |
| CasaOS / ZimaOS | YAML parsing (Ruby Psych), `x-casaos` keys, EN/UK metadata, real Linux container run on `release/preview-6` (`f04e1046`) with named volumes (`ourdays_album`, `ourdays_readers`) + root-owned `0755` `/data/backup` (first start works with zero `chown`), live asset URLs | Installing in CasaOS / ZimaOS UI, `docker compose config` with Compose v2 CLI, verifying named-volume round-trip in CasaOS/ZimaOS Store importer and UI editor, `/data/backup` folder ownership on real CasaOS/ZimaOS |
| TrueNAS Apps | YAML parsing (Ruby Psych), `app.yaml` / `questions.yaml` / `docker-compose.yaml` structure, real Linux container run on `release/preview-6` (`f04e1046`) as `--user 568:568` (`--read-only`, `--cap-drop=ALL`, `no-new-privileges:true`: `0755 -> 0700` tightening on `/data/readers`, 503 preparing page, plus full E2E readers/setup/photo/backup/`restore_check.py`), live asset URLs | TrueNAS `truenas/apps` CI (`ix_apps` Python/Jinja2 renderer + schema CI), installing on TrueNAS SCALE (Electric Eel / Fangtooth), ZFS dataset ACL ownership for UID 568 |
