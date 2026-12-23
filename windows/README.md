# Our Days on Windows

A Windows x64 preview (English and Ukrainian, following your Windows display language) for Google Photos Takeout exports (all ZIP parts or an extracted folder) and ordinary photo folders. The importer is a native WPF app with a .NET 10 engine and no third-party packages. You can scan offline. Sending requires a family server with [import contract v2](../album/IMPORT.md).

## Look at it first

No album yet? Open the app and choose **Try the demo**. It goes through all five steps with invented photos and people and ends with a simulated result. It opens none of your folders, sends nothing and saves nothing.

## Try a small folder first

1. Extract the Windows ZIP into its own folder and open **OurDays.exe**. The build is unsigned. Only use a build you trust. If Windows blocks it, leave protections in place and use a local build from reviewed source.
2. Choose **Google Photos Takeout** or **Photo folder on this PC**. Choose a folder containing all the ZIP parts of one Takeout export, or extract them together and keep the JSON files next to the photos. Use a local copy outside cloud sync. Files are read in place. The scan includes subfolders.
3. Check the counts and local previews on your screen. **Copy counts only** puts totals on your clipboard. For a Takeout trial, you can stop here without a server. Please report only counts and whether your own spot check looked right. Never post photos, labels, paths, exports or screenshots of a real library.
4. To import, enter the HTTPS address of your own album. **Connect** reads its name, members and limits. Check the destination. Only private IPv4 literals and loopback can use plain HTTP, which is unencrypted. Redirects are refused.
5. On the **People** step: if the album records senders (`recordsSenders: true`), you can choose **Who is sending these photos?** (remembered per album and shown only to administrators) or leave **Rather not say**. If the album accepts scans of old photos (`scans: true`), you can tick **Are these scans of old photos?** to ignore scanner dates and set one year for the folder or **Year unknown**. For ordinary imports on a PC without history, the app can suggest a start date 30 days before the album's newest visible photo (you can adjust or untick it). For Takeout, match each desired label to an album member or choose **Keep out**. Unassigned labels do nothing. Keep out blocks the entire photo even when another person qualifies. Nothing starts selected. Changing rules resets manual edits.
6. Review **Selected only**, then **All available** to add missing pictures. For ordinary folders, check photos on one page, choose everyone shown and use **Apply to checked**. This replaces the tags on those pictures. An optional date at noon fills a missing capture date when neither the file nor the Takeout sidecar supplies one. **Remove checked** only changes this selection. Repeat for other groups. Inspect photos carefully, especially when labels are missing.
7. Check the Takeout dates on the cards, especially near midnight. If you travelled, open **Takeout dates and time zones** and choose the place where you took the photos. **Set zone for checked** changes the checked photos without changing their tags or selecting them for upload. **Set zone for all** replaces the zone for the whole import, including photos on other pages. Choose the main zone first and apply any trip exceptions afterwards.
8. **Review import** shows your selection. Previous imports stay **Not checked yet** until **Check this album** gets a complete reply. This optional check sends only the source type, opaque library and photo IDs and edit times. You can close the app here without sending photos. Matches include imports held for review. A new PC or a moved folder can produce zero matches even if the photos are in the album.
9. **Send to album** checks selected opaque IDs and edit times again, then sends new originals, including embedded metadata, approved member IDs, dates and locations. Completed batches may be visible to the family right away. Your choices and unfinished batch are saved per album in `%LOCALAPPDATA%\OurDays`, so closing or stopping lets you choose **Resume import** on reopening with the same batch and upload IDs. Files that changed, disappeared, no longer fit your choices, or are now set to **Keep out** are left out of the old batch (edited files go into the next batch).

## What to check on a Windows PC

Use a non-sensitive test folder and a test album. Try a tagged pair with one person kept out, an unlabelled photo and one named pet. Confirm the exclusion, thumbnail previews, assigned tags and final counts. Repeat the same selection. Previously handled photos should skip the transfer. Check a disconnected run, then reconnect and resume. Test the folder picker, larger previews and keyboard navigation at normal and high display scaling.

## Remove the app

The ZIP download has no installer. Close it, then delete:

1. the folder where you extracted the ZIP;
2. `%LOCALAPPDATA%\OurDays`, with your choices and unfinished imports;
3. `%TEMP%\.net\OurDays`, where Windows unpacks parts of the program when it runs.

Photos that you already sent stay in your album. A new copy of the app then no longer knows what you chose, but the album still recognizes photos that it has.

### Microsoft Store package (MSIX, planned)

A packaged Store build (`windows/Store/`, built by `.github/workflows/windows-store.yml`) wraps the same `OurDays.exe` as a full-trust desktop MSIX package signed by Microsoft when published. Uninstall it through Windows **Installed apps**; Windows removes the app and its packaged local cache automatically, while photos already sent stay in your album.

## Limits

- A pet can appear on its own if you tag it as a named album member. The Windows importer cannot send a pet-only picture without a matching member.
- Each original has up to 15 minutes to upload. Other requests time out after three minutes. Choices, receipts and any unfinished batch checkpoint are saved atomically per album in `%LOCALAPPDATA%\OurDays` (readable by your Windows user only) so reopening offers **Resume import**.
- Google may omit people labels. The reader matches nearby sidecars by filename and title, including numbered, shortened and edited variants. Ambiguous, missing or invalid matches supply no labels or hints. Real-export compatibility is still under test. This app does not sign in to Google or detect faces. Keep out relies on the labels actually present.
- JPEG, PNG, HEIC, HEIF and WebP are supported within server limits. Local previews depend on Windows codecs. MOV, MP4 and M4V videos can be sent when the album takes them: choose **What to import** after connecting. Links, offline placeholders and hidden files are skipped. Common screenshot names are skipped heuristically. Documents and other sensitive photos can still be selected. Review before sending.
- The album uses a date embedded in the photo first. A Takeout timestamp gives an instant without the camera’s time zone. The app starts with this PC’s zone, applying the offset for the date of the photo, including daylight saving. The card shows the fallback that will be sent. Check the zone for travel or after moving home. Reimporting does not redetermine the dates of photos already in the album. Photos with no capture date land under **Old photos** on current servers (and **Are these scans of old photos?** ignores scanner dates and assigns one folder year or **Year unknown**). The server checks duplicates, documents and similar photos after receiving the original.
- A random key in `%LOCALAPPDATA%\OurDays\import.key` and per-album state files (`album-*.json`, keyed by `albumId` and 64-bit restore `generation`) persist between sessions. Moving the same album to a new address keeps your saved choices and receipts; restoring an older backup bumps `generation` and clears stale receipts so missing photos are checked fresh. Changing the folder path or losing `import.key` can require another transfer. The app does not send local paths, filenames, original Google label lists or exclusion settings as separate fields. Original bytes may themselves contain personal information.

## Build and test

From the repository root with the Microsoft .NET 10 SDK, run the following. First restore uses Microsoft targeting and runtime packs from NuGet. The standalone executable includes its runtime.

```sh
dotnet run --project windows/Checks
dotnet publish windows/Desktop -c Release -r win-x64 --self-contained true -p:PublishSingleFile=true -p:IncludeNativeLibrariesForSelfExtract=true -p:EnableCompressionInSingleFile=true -p:DebugType=none -o build/windows-x64
```

On macOS, set TMPDIR=/private/tmp for tests so the temporary folder avoids the system symlink. On Windows, `dotnet run --project windows/Checks` also builds and launches the real WPF `OurDays.exe` window against a disposable loopback album (walking all five steps, closing mid-import once, resuming via **Resume import**, verifying a repeat run sends nothing again, and checking Ukrainian UI). To exercise the public album service after the first command, install the album test prerequisites (Python 3.12 with album/hosting/requirements.txt, Node and Tesseract with English data) and run `python3 windows/check_service.py` (engine) or `python windows/check_ui.py` (real WPF window on Windows). The test generates the fictional weekend, uses a disposable loopback server and compares the originals, dates and tags. Native Explorer folder dialog interaction, physical sleep/wake, high-DPI display scaling and real Google Takeout exports still require testing on a physical Windows PC.
