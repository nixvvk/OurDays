# Our Days album

The family album itself: a small service and a set of web pages that one family runs on a computer at home and opens from the home network. Photos never leave home.

This folder was moved here from the private repository where the album was first built for one family. It holds code and made-up examples only.

## What is here

| Part | Files |
|---|---|
| The service: shared edits, uploads and their checks, the admin page's data, backups, downloads | `hosting/shared_edits.py`, `hosting/uploads.py` (see `hosting/README.md`) |
| Album, upload and admin in English and Ukrainian. TV controls in English | `dist/`, `locales/`, `build_locales.py` |
| Family settings: members, homes, grouping distances, the album's address | `config/` (see `config/README.md`) |
| Building the pages for a server | `refresh_static_frontend.py` |
| An upload helper an assistant can run on a family member's computer | `hosting/agent_upload.py`, guide in `dist/upload-guide.txt` |
| Import from an app, such as the Mac app in `../Sources` or the Windows app in `../windows`: the album places the photos into events by itself | routes in `hosting/`, described in `IMPORT.md` |
| Maintenance scripts that plan and apply regrouping through the service | `plan_regroup.py`, `apply_regroup.py`, `regroup_home_places.py`, `regroup_trip_home.py` |
| Procedures for assistants | `skills/` |
| A local album to try things on: the real service and pages on your computer, with a made-up family and drawn pictures | `local_album.py` |
| The album for a family of its own, started with one command, for the home network | `home_album.py`, guide in `SETUP.md` |
| Rules for anyone changing this code | `AGENTS.md` |

## Set up the album for your family

- **Automatic background startup (sign-in or boot):** follow [Start Our Days automatically](../docs/Home-service.md) and run `python3 scripts/album-service.py install` from the repository root on a fresh destination folder.
- **Foreground manual launch:** follow [the setup guide](SETUP.md) (`setup_readers.py`, describe your family in one private file, then run `home_album.py`).
- **Encrypted connections:** follow [standalone HTTPS](SETUP.md#built-in-https) (`--https`) or local reverse-proxy mode (`--proxy-url`; see [`../docs/parts/album-service.md`](../docs/parts/album-service.md#choosing-the-family-address)).

## Try the album on your computer

```sh
python3 -m venv .venv && .venv/bin/pip install -r hosting/requirements.txt
.venv/bin/python local_album.py
```

It prints an address on `127.0.0.1`. Open it in a browser: an album of a made-up family with two weeks at home, a trip, a series of three frames and a sample document for testing local checks (the name and a fresh password for the admin page are printed too). Connect an import app to the same address. Nothing real is involved and nothing leaves the computer; by default the album lives in a temporary folder that is removed when you stop it. `--empty` starts without photos, `--family FILE` uses another made-up family, `--folder DIR` keeps the album between runs. The document check needs `tesseract`; without it nothing is held back as a document.

## Try the tests

Python 3.12, 3.13 or 3.14 and Node 18 or newer. From this folder:

```sh
python3 -m venv .venv && .venv/bin/pip install -r hosting/requirements.txt
node --test test_family_filter.cjs test_album_core.js test_locales.cjs test_tv.cjs
.venv/bin/python -m unittest test_shared_edits test_admin test_backup test_backup_restore test_uploads test_import test_local_album test_home_album test_setup_code test_https_client test_config
```

The tests use the made-up family in `config/family.example.json` and pictures they draw themselves. They need no text reader (tesseract): the one test that reads real text is skipped without it.

Album code changes run on Linux with Python 3.12 and 3.15 and on Windows with 3.15. Reviewers run the combined changes locally on a Mac. After each merge, [the full suite](../.github/workflows/album.yml) covers all three systems with both Python versions.

## Not here yet

- **A browser first-run setup wizard.** A new album starts empty and says how to add the first photos (`family.json` can start with `"members": []` when adding people over HTTPS from an import app), while the initial site settings and homes are still described in `config/family.json`. Notice that automatic startup, safe online/offline updates and removal are now provided by [`scripts/album-service.py`](../docs/Home-service.md), and standalone or custom-certificate HTTPS is built into `home_album.py --https` (external nginx/caddy reverse-proxy configs remain administered by the host owner).

## Privacy

The album is for the home network only. See "What the album promises a family" in `AGENTS.md`.
