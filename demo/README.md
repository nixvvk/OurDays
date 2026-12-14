# A weekend at Lantern Bay

Run `node demo/weekend.mjs build-weekend` with a fresh output directory, or import `draw`, `members` and `photos` from the module in a Node test. Run `node demo/test.mjs` to check the fixture. No dependencies or network access.

The nine drawn PNGs accompany a fictional timeline in `weekend.json`. Use the metadata from the timeline for capture times and locations. The drawings have no embedded metadata. Both locations are fictional. The event, series and late fields are expected outcomes for tests, never clues to send to an album.

Load each camera separately, leaving the late frame out. Keep the two home days on the weekend separate from the trip. Expand the three frames at the lookout. Edit a title, cover and note, then add the last frame from the second camera and check that those choices survive. A service or demo UI can use these inputs without opening a photo library.

## Check a complete weekend

On a Mac with Swift, Node, Chrome, Tesseract with English data and the album Python environment, run from the repository root:

```sh
PATH="$PWD/album/.venv/bin:$PATH" bash scripts/check-journey.sh
```

This starts a temporary fictional album on loopback. The real Swift importer sends both libraries, a late arrival and a replay. The check compares the stored originals, a manual event split, notes and stack cover, verifies one pending upload in the authenticated inbox and uses headless Chrome to render the album, sign-in and TV pages. Set `CHROME` to override the local browser executable. No Apple Photos access, TV, real album address or account is used.

## Returning on a new computer

From the repository root, with the album test dependencies installed, run
`python3 -B demo/test_reconnect.py`. The test creates a temporary album on
loopback and counts image requests, image bytes read and metadata requests
at the server. It first verifies the counters against a known upload.
It then checks thirteen fictional source entries against twenty visible
pictures. The three local exclusions are simulated. The check does not
exercise a desktop UI or prove that a new library ID can recognise old files.

A second test overlaps two finish requests for the same file. Each handler
gets the first turn once. Both clients must receive repeatable results.

## Made-up scanned paper photos

Run `node demo/scans.mjs DIR` with a fresh output directory to write six drawn
scans across two subfolders (`box-1994/` and `loose-prints/`) plus `scans.json`:
three PNGs carrying a scanner's EXIF date from `2026`, two with no EXIF date,
and one with a real old EXIF date (`1994`). Run `node demo/test_scans.mjs` to
check the generated fixture without dependencies, or
`python3 -B demo/test_scans.py` with the album Python environment to verify
that `uploads.metadata` reads each date and `uploads.similarity` keeps every
scan distinct. End-to-end scan import assertions wait for undated-photo and
scan-import support in the album service.
