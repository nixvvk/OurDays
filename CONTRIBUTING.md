# Contributing to Our Days

Our Days is a self-hosted family photo album that households run on their own home network with real family memories inside. That makes two things stricter here than in most open-source projects: **privacy** and **review**.

Before changing anything, read [`AGENTS.md`](AGENTS.md) (repository-wide rules and merge workflow) and [`album/AGENTS.md`](album/AGENTS.md) (album and TV invariants).

---

## 1. Strict Fictional-Data-Only Rule

Everything pushed to this repository — **including unmerged branches, commit messages, pull request descriptions, screenshots and issues** — becomes public immediately.

- **Made-up data only:** Never include real photos, names, nicknames, birthdays, home cities, street addresses, GPS coordinates, hostnames, SSH aliases, SQLite databases, upload plans, library manifests, face crops or unredacted terminal logs.
- **Use the shipped fictional fixtures:** Use [`album/config/family.example.json`](album/config/family.example.json), `python3 scripts/try-demo.py`, `album/local_album.py`, `demo/weekend.mjs` and `demo/scans.mjs`. Never test unreviewed branches against a household's real album.
- **Search before you push:** Check `git diff` and `git log -p` before every `git push` to verify zero personal names, paths or addresses slipped in. Use a GitHub `noreply` email address in `git config user.email` unless you want your personal email address public.

---

## 2. Repository Layout

| Path | What lives here |
| --- | --- |
| `album/` | Core Python album service (`home_album.py`, `local_album.py`, `setup_readers.py`, `readers.py`, `privacy_worker.py`, `restore_check.py`) |
| `album/hosting/` | HTTP handler, SQLite store, upload pipeline, background processing queue, live face generations, Training rounds and reversible action journals |
| `album/dist/` & `album/locales/` | Static HTML/CSS/JS frontend for the album, upload page, admin page and `/tv.html` (English sources + generated Ukrainian copies) |
| `album/recognition/` | Offline/worker OpenCV YuNet + SFace face detection, clustering, deterministic planning and blind accuracy evaluation |
| `album/config/` | `family.example.json` fictional fixture (`family.json` is git-ignored); validated by `album/album_config.py` |
| `Sources/`, `Package.swift`, `Fixtures/` | Native macOS Swift importer (`OurDays`, `AlbumCore`) and verification targets (`ImportChecks`, `ResumeChecks`, `WeekendChecks`) |
| `windows/` | Native Windows .NET 10 / WPF importer (`windows/Import` engine, `windows/Desktop` UI, `windows/Checks` console & UI test suite) |
| `tv/` | Samsung Tizen TV launcher template staged per household by `scripts/stage-tv.py` |
| `demo/` | Synthetic drawn-photo generators (`weekend.mjs`, `scans.mjs`) and end-to-end reconnect/scan tests |
| `scripts/` | Cross-platform background service installer (`album-service.py`, `scripts/home_service/`), install/update rehearsals, `check-docs.py` and `support-report.py` |
| `docs/` | Structured product documentation (`flows/`, `parts/`, `reference/`, `guides/`) and generated `docs/llms.txt` |

---

## 3. Running Local Test Suites

Run the suites covering every area you touch before marking a pull request ready.

### Python album, reader & service tests

Requires Python 3.12+ with `album/hosting/requirements.txt` (`Pillow`, `pillow-heif`) installed. CI enforces `EncodingWarning` as a hard error so missing `encoding='utf-8'` arguments fail immediately on every OS:

```sh
cd album
PYTHONDONTWRITEBYTECODE=1 PYTHONWARNDEFAULTENCODING=1 PYTHONWARNINGS=error::EncodingWarning \
  python3 -B -m unittest test_readers test_shared_edits test_admin test_uploads test_import test_local_album test_home_album test_https_client test_config test_restore_guide

# Standalone service supervisor & support-report privacy checks
PYTHONDONTWRITEBYTECODE=1 PYTHONWARNDEFAULTENCODING=1 PYTHONWARNINGS=error::EncodingWarning \
  python3 -B ../scripts/test-album-service.py
PYTHONDONTWRITEBYTECODE=1 PYTHONWARNDEFAULTENCODING=1 PYTHONWARNINGS=error::EncodingWarning \
  python3 -B ../scripts/test-support-report.py

# Recognition unit tests (install numpy and opencv-python-headless so zero tests skip)
PYTHONDONTWRITEBYTECODE=1 PYTHONWARNDEFAULTENCODING=1 PYTHONWARNINGS=error::EncodingWarning \
  python3 -B -m unittest discover -s recognition -t .
```

### Node.js frontend, localization, TV & theme tests

Requires Node 18+:

```sh
cd album
node --test test_family_filter.cjs test_album_core.js test_locales.cjs test_tv.cjs
node --test test_theme_tokens.cjs test_admin_tokens.cjs test_dark_theme.cjs test_christmas_theme.cjs test_tv_themes.cjs
node --test ../scripts/test-tv-launch.cjs
```

### macOS Swift importer checks

Requires macOS 14+ with Apple Command Line Tools (Swift 5.9+):

```sh
swift run ImportChecks
swift run OurDays --verify-demo
```

### Windows .NET 10 importer checks

Requires the .NET 10 SDK. The engine suite runs on macOS, Linux and Windows (on macOS pass `TMPDIR=/private/tmp` so temporary paths avoid the `/var` symlink; on Windows it also drives the live WPF `OurDays.exe` window):

```sh
TMPDIR=/private/tmp dotnet run --project windows/Checks
```

### Documentation & restore-guide verification

Requires a full Git clone (`fetch-depth: 0`) so `verified:` commit revisions in `docs/` front matter can be checked:

```sh
PYTHONDONTWRITEBYTECODE=1 PYTHONWARNDEFAULTENCODING=1 PYTHONWARNINGS=error::EncodingWarning \
  python3 -B scripts/check-docs.py --write
PYTHONDONTWRITEBYTECODE=1 PYTHONWARNDEFAULTENCODING=1 PYTHONWARNINGS=error::EncodingWarning \
  python3 -B scripts/test_check_docs.py
```

See [`docs/reference/checks.md`](docs/reference/checks.md) for every rehearsal script and GitHub Actions workflow.

---

## 4. Cross-Platform & Localization Pitfalls

### Generated Ukrainian files & `album/build_locales.py`

English files in `album/dist/` (`index.html`, `app.js`, `upload.html`, `upload.js`, `admin.html`, `admin.js`) are the hand-edited sources. Their Ukrainian counterparts (`uk.html`, `app.uk.js`, `upload-uk.html`, `upload.uk.js`, `admin-uk.html`, `admin.uk.js`) and `locale-data.js` are generated from `album/locales/` by running `python3 build_locales.py` inside `album/` — do not edit generated `*.uk.js` or `*-uk.html` files by hand.

> **CRITICAL PRIVACY WARNING:** `build_locales.py` also writes the active family's member list into the tracked files `album/dist/family-filter.js` and `album/dist/locale.js`. **NEVER run `build_locales.py` when a real `album/config/family.json` exists in your checkout or when `ALBUM_CONFIG` is set!** Run it only in a clean checkout backed by `album/config/family.example.json`, and always inspect `git diff album/dist/` before committing.

### SQLite `opened()` / `closing()` for Windows file locking

In Python's standard `sqlite3` module, `with sqlite3.connect(path) as con:` commits or rolls back the transaction **but leaves the database file handle open**. On Windows, an open SQLite handle prevents moving, renaming, replacing or deleting the database file or its temporary directory (`PermissionError: [WinError 32]`).

- Always wrap connections in `opened(path)` (from `album/hosting/shared_edits.py`) or `with contextlib.closing(sqlite3.connect(...)) as db, db:` so handles close deterministically on block exit.

### Explicit UTF-8 text encoding

On Windows, Python's default text encoding without UTF-8 mode is not UTF-8. Every `open()`, `Path.read_text()`, `Path.write_text()` and text-mode `subprocess.run()` must pass `encoding='utf-8'` explicitly.

---

## 5. Pull Requests, Documentation Sync & `Change record:`

1. **One focused change per PR:** Work on a branch or fork and open a pull request (`main` and `gh-pages` accept no direct pushes). Explain what changed and why, what you tested and what you could not test.
2. **Keep documentation in sync:** Every behaviour, route, table, environment variable, CLI command or workflow change updates its matching page under [`docs/`](docs/README.md) in the same PR. Run `python3 scripts/check-docs.py --write` so `docs/llms.txt` stays current.
3. **Do NOT edit `album/CHANGELOG.md` in your branch:** Leaving `album/CHANGELOG.md` untouched keeps parallel pull requests free of merge conflicts. Instead, include a proposed `Change record:` sentence in your pull request description:
   ```text
   Change record: Short plain-language sentence describing what changed for families or administrators.
   ```
   The reviewer records it in `album/CHANGELOG.md` at merge time (see [`AGENTS.md`](AGENTS.md#change-record)).
4. **Review & merge rounds:** Every PR is reviewed against the full test suite and checked for privacy boundaries before it is merged. The owner approves each merge, or gives that approval in advance for a named release; see [`AGENTS.md`](AGENTS.md#review-and-merging) and [`docs/Preview-3.md`](docs/Preview-3.md).
5. **Security or privacy issues:** Never open a public issue or PR for a suspected vulnerability or privacy leak — follow [`SECURITY.md`](SECURITY.md).
