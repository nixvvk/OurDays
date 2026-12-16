# Our Days

**Make a family album from separate private photo libraries.** Pick the people you want to include, keep others out and preview the result before making local copies or sending to an album.

Use the Mac app for Apple Photos or the [Windows preview](windows/README.md) for Google Photos Takeout and ordinary folders. Both importers work with the [self-hosted family album](album/README.md) using import contract v2. There is no telemetry.

**Before using real photos** — Read the [known limits and tested devices](album/dist/known-limits.txt). The downloadable importers are previews. Keep your originals and test a backup first.

**Setting up with an AI assistant?** [Copy the setup prompt and follow the playbook](docs/Agent-setup.md) for a demo, the home server, importers, checks and your own Samsung TV launcher. For a manual installation, start with [home setup](album/SETUP.md).

**Documentation** — [What the product does, how its parts work together and every flow](docs/README.md). Assistants can start from [docs/llms.txt](docs/llms.txt).

## See an album before sharing photos

Start on the computer that will stay at home. The album service lets you browse from a phone, laptop or TV. Install an importer later if you have a library to bring over.

With Git and Python 3.12+ installed, open a terminal in a new private workspace. Skip the clone if you already have this checkout.

Copy and run these commands to try a temporary fictional album (use the block’s Copy button; on Windows PowerShell put the clone URL on one line and use `py` instead of `python3`):

```sh
git clone \
  https://github.com/nixvvk/OurDays
cd OurDays
python3 scripts/try-demo.py --install
```

This downloads the two image packages into a temporary environment and opens a **fictional** album on this computer only. Visit the printed address (no sign-in needed), open an event and try `/tv.html`. The printed temporary login is only for `/admin.html` if you want to try the admin page; keep it private. Stop with Ctrl+C. The demo disappears. For a test with no login printed, add `--check`.

[Keep a real album](album/SETUP.md) · [Check a running installation](docs/Agent-setup.md#3-check-the-installation) · [Watch on TV](tv/README.md)

![Our Days People step with fictional sample records and private exclusions](docs/demo.png)

To browse the family album from the sofa, see the [Samsung TV guide](tv/README.md). Contributors can start with the [plan for other TV platforms](docs/TV-platforms.md).

Before installing optional tools, review [the third-party notices](THIRD-PARTY-NOTICES.md), including the differing license statements for the optional screening model.

## Build on another Mac

On macOS 14 or newer, start from a clean checkout with Apple’s Command Line Tools installed. Full Xcode and third-party packages are unnecessary. From the repository root, run one command.

```sh
bash scripts/build-app.sh
```

Open **build → Our Days.app** in Finder. This is a local development build with an ad hoc signature and no notarization. A local build may open immediately. If macOS says it cannot verify the developer or check the app for malicious software, first confirm that you built it from a trusted checkout. After attempting to open it, use **System Settings → Privacy & Security → Open Anyway** and confirm **Open** for this app only. Stop if macOS reports damage or malware. See [Apple’s guidance for opening apps safely](https://support.apple.com/en-us/102445).

Choose **Try the demo** before granting Photos access. For the numbers-only diagnostic directly, use `bash scripts/library-check.sh`. The library owner selects the package and saves the report privately.

## Try it

Use macOS 14 or newer and a Swift 5.9+ toolchain with the macOS SDK. From the repository root, run

```sh
bash scripts/build-app.sh
open "build/Our Days.app"
```

Choose **Try the demo**. No Photos permission is needed. Select the sample family, set Jo to **Keep out**, and try the missing-person step. Refresh to add Taylor, exclude that card and compare the totals. A simulated run writes no photos.

The build script creates an ad hoc signed development app. It has no third-party package dependencies. It is intended for local builds and has not been notarized.

For a metadata-only diagnostic, use [Library check](docs/LibraryCheck.md).

## Try a real library carefully

**Experimental reader.** The app combines PhotoKit and a read-only query of an Apple Photos database. Apple's internal schema and identifier mapping can change. Start with a test library that contains only non-sensitive sample photos. Real-library compatibility and large iCloud libraries still need validation.

1. Check the library shown and choose **Use this library**. For a different location, open Photos → Settings → General → Show in Finder. Drag the highlighted System Photo Library into Our Days or use **Browse…**. Allow full Photos access. macOS calls the access level read/write. Our Days makes no change requests.
2. Use **Include**, **No rule** or **Keep out** for each named card. Nothing is selected initially. One included card qualifies a photo by default. An exclusion blocks the entire picture, even when other people are included.
3. Choose **Review largest unnamed groups** to review 20 at a time. Include a group for mapping to an album member, block it, or leave it neutral. Each choice uses the local Photos group identifier. Crops appear only when local previews and valid face coordinates are available. No crop is saved. Check missing names. If necessary, [name a person in Photos](https://support.apple.com/en-asia/guide/photos/phtad9d981ab/mac), let indexing finish, then refresh. Check duplicate cards for the same person.
4. Choose how many included cards must match and whether to select only favorites. Screenshots and hidden photos always stay out. **Include dogs and cats** starts off for a new library. Saved choices stay as they were. Turn it on to include any dog or cat, even someone else’s. Photos with no included person are checked with [Apple Vision](https://developer.apple.com/documentation/vision/vnrecognizeanimalsrequest) on this Mac. A dog or cat label at 70% confidence qualifies a picture, even without a named pet. Keep out still wins. Downloads for matching and preparation require opt-in. The first pet check can take a while.
5. To connect, enter the HTTPS origin on Rules, then choose **Connect**. Grant Local Network access if prompted. For plain HTTP only private IPv4 literals and loopback are accepted. HTTP is unencrypted. Redirects are rejected. The Mac uses normal system certificate checks. Confirm the album name and each match. Add any missing member on the album admin page and choose **Refresh**.
6. Check counts and recent local thumbnails. **Send to album** sends selected IDs and revisions for a duplicate check, then transfers remaining files in batches. The album gets capture dates, location, embedded metadata and approved member IDs. Finishing the import can publish to the family. **Stop** pauses the transfer. Reopen the library and review your choices to resume. **Set aside this import…** clears an unfinished checkpoint on this Mac. Earlier receipts and files already on the server stay in place. Keep out rules and face crops are never sent as separate fields.
7. For private local copies instead, choose **Local copies** and an **unsynced private folder**. Each run creates a new subfolder with full-size current renditions and a private manifest listing file names, types, pixel sizes, asset IDs, edit dates, capture dates, locations when available and included names.

**Returning to an existing album?** Preview counts skips from this Mac’s import history, including items that were waiting for review. **Check this album** sends only the library ID, photo IDs and edit dates. It checks earlier imports from this library without transferring pictures. Send repeats that check. A new computer or an older export can lack matching records. Ordinary sending skips existing photos without changing them; to add missing names or links to already-imported photos, use **Check for changes** in Preview with an administrator sign-in. For recent pictures, connect in **Rules** and choose **Since a date**. A new Mac may suggest 30 days before the album’s newest visible picture. Check **Selected by year** before sending. Choose **Everything** to include older or undated pictures in the selection.

The album uses the date in the image first. For files without one, the app sends the Photos capture time in the Mac’s current time zone, using the offset on the date of the photo. Check dates near midnight if you travelled or moved. This does not change photos already in the album.

The app reads the index again before writing or sending. A changed selection stops the run. The **Stop** button lets the current item finish and leaves completed files in place. A later run creates a separate folder. Open the output and check it before sharing.

### Privacy and limits

- An unnamed bystander is allowed. Missed faces, mistaken labels or a stale index can let a person through. A rule applies only to this contributor’s library. The reader cannot guarantee exclusion by identity.
- Only visible still images returned by PhotoKit are considered. A Live Photo contributes its still image. Some assets may be unavailable locally. An unavailable or failed item is counted separately.
- This Mac does not check for documents, text or sensitive content. Review your selection before sharing.
- The app preserves the current file exactly as supplied by PhotoKit, including any embedded EXIF, GPS or other metadata. Treat the entire folder as private. No automatic transfer to a family album occurs. A cloud-synced destination may sync independently.
- Connecting or previewing saves card rules, included card labels for local repairs, album mappings, address and transfer history under `~/Library/Application Support/OurDays` with owner-only permissions. Local copies do not count as album transfers. A date limit excludes undated pictures. Private album exclusions, cross-library matching, automatic sync and adaptive series are future work. The sample library simulates previously known and held records.

For help, [prepare a report without family details](PRIVACY.md#reporting-a-problem) or [report a security concern privately](SECURITY.md).

## Development

```sh
swift run ImportChecks
swift run OurDays --verify-demo
```

The first command runs the selection fixtures, temporary SQLite compatibility checks, and synthetic image tests. The second runs a DEBUG-only wizard check in a macOS GUI session without requesting Photos access. Add `--render-sample` to capture a fictional People screen under the ignored build directory.

- [Import and privacy design](docs/Import.md)
- [Learning from series decisions](docs/Series.md)
- [Selection examples](Fixtures/Import-Cases.json) and [future personalization scenarios](Fixtures/Series-Cases.json)

Please use fictional data in issues, screenshots and tests. Do not attach real libraries, photo databases, manifests, faces or unredacted logs.

[MIT license](LICENSE)
