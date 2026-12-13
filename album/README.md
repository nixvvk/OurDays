# Our Days album

The family album itself: a small service and a set of web pages that one family runs on a computer at home and opens from the home network. Photos never leave home.

This folder was moved here from the private repository where the album was first built for one family. It holds code and made-up examples only.

## What is here

| Part | Files |
|---|---|
| The service: shared edits, uploads and their checks, the admin page's data, backups, downloads | `hosting/shared_edits.py`, `hosting/uploads.py` (see `hosting/README.md`) |
| The pages: album, upload, admin and TV view, in English with a generated Ukrainian copy | `dist/`, `locales/`, `build_locales.py` |
| Family settings: members, homes, grouping distances, the album's address | `config/` (see `config/README.md`) |
| Building the pages for a server | `refresh_static_frontend.py` |
| An upload helper an assistant can run on a family member's computer | `hosting/agent_upload.py`, guide in `dist/upload-guide.txt` |
| Import from an app, such as the Mac app in `../Sources`: the album places the photos into events by itself | routes in `hosting/`, described in `IMPORT.md` |
| Maintenance scripts that plan and apply regrouping through the service | `plan_regroup.py`, `apply_regroup.py`, `regroup_home_places.py`, `regroup_trip_home.py` |
| Procedures for assistants | `skills/` |
| Rules for anyone changing this code | `AGENTS.md` |

## Try the tests

Python 3.10 or newer and Node 18 or newer. From this folder:

```sh
python3 -m venv .venv && .venv/bin/pip install -r hosting/requirements.txt
node --test test_family_filter.cjs test_album_core.js test_locales.cjs test_tv.cjs
.venv/bin/python -m unittest test_shared_edits test_admin test_uploads test_import test_https_client test_config
```

The tests use the made-up family in `config/family.example.json` and pictures they draw themselves.

## Not here yet

- **Installing on a home computer.** There is no install script or step-by-step guide yet. `hosting/README.md` lists the layout the service expects.
- **Starting an empty album.** The page build still expects an album that already has its first photos; a first-run page is planned.
- **HTTPS set-up scripts** for the web server.

## Privacy

The album is for the home network only. See "What the album promises a family" in `AGENTS.md`.
