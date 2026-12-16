---
title: Export your photos from Google Photos (Google Takeout)
summary: Step-by-step family guide to requesting a Google Photos export through Google Takeout, downloading the 50 GB ZIP archives, and importing them into Our Days without sharing your Google account.
type: flow
audience: [family, developer, agent]
sources: [windows/Import/Takeout.cs, windows/Import/Library.cs, windows/Import/Selection.cs, windows/README.md, docs/flows/import.md]
verified: ede4ff4
---

# Export your photos from Google Photos (Google Takeout)

Our Days imports from Google Photos using **Google Takeout**—an export you request yourself from your own Google account. You never sign in to Google inside Our Days, and your Google Photos library is never modified.

Why Takeout instead of a direct Google login? Google Photos exports via Takeout include the **capture times**, **GPS locations** (for home and trip grouping) and **people labels** when Google includes them in the export, stored beside each photo in `.json` metadata files.

```mermaid
flowchart LR
    A["1. Request Takeout (Google Photos only, .zip, 50 GB)"] --> B["2. Wait for email (hours to days)"]
    B --> C["3. Download all .zip parts locally"]
    C --> D["4. Keep all .zip parts in one folder (or extract them together)"]
    D --> E["5. Import with Our Days into home album"]
```

## 1. Request the export on Google Takeout

Do this on a computer with enough free disk space for your photo library (if you have 100 GB of photos, plan for at least twice that space while downloading and unpacking).

1. Open [takeout.google.com](https://takeout.google.com/) in your browser and sign in to your own Google account.
2. Under **Select data to include**, click **Deselect all** first so you do not export emails, Drive files or other Google data.
3. Scroll down and tick **only Google Photos**.
   - Optional: click **All photo albums included** if you want to limit the export to specific years or albums (for example, to try one year first). Keeping all year folders (`Photos from 2015`, `Photos from 2016`, etc.) gives the cleanest result.
4. Scroll to the bottom and click **Next step**.
5. Choose the delivery and archive settings:
   - **Destination:** `Send download link via email` (keeps everything on your own computer).
   - **Frequency:** `Export once`.
   - **File type:** `.zip` (do **not** choose `.tgz`).
   - **File size:** `50 GB` (fewer archive parts to download and keep together; if your internet connection drops often, `10 GB` is also fine as long as you download every part).
6. Click **Create export**.

## 2. Wait for Google to prepare the archive

- A small library (a few gigabytes) is usually ready in **minutes to a couple of hours**.
- A large library (tens or hundreds of gigabytes) commonly takes **several hours to a couple of days**.
- Google emails you when the export is ready. You do not need to leave the browser tab open while it prepares.
- Export download links typically expire after **7 days**, so download all parts promptly once the email arrives.

## 3. Download every archive part

1. Create a local folder on your computer **outside cloud-synced folders** (avoid OneDrive, iCloud Drive or Google Drive sync folders—for example use `C:\OurDays-Takeout` on Windows or `~/OurDays-Takeout` on a Mac).
2. Download **all** parts of the export (`takeout-...-001.zip`, `takeout-...-002.zip`, and so on) into that folder.
   - Do not skip a part: Google sometimes places a photo in one `.zip` part and its matching `.json` metadata file in another part.
   - If a download fails partway through, download that part again before continuing.
3. Keep the `.json` files alongside the photos. Never delete the `.json` files before importing—they carry the people tags, capture dates and locations.

## 4. Prepare the folder and open Our Days

1. **Keep all `.zip` parts together in one folder** (both the Mac and Windows import apps read the folder containing `takeout-...-001.zip`, `takeout-...-002.zip`, and so on directly, without unpacking; you can also extract all parts into one single folder, merging them when asked, so `Takeout/Google Photos/...` keeps every `.json` file next to its photo).
   - Check that you have enough free space before downloading (and before extracting, if unpacking), and keep the folder on a local disk.
2. Open the **Our Days** import app on Mac or Windows and choose **Google Photos Takeout**, then pick the folder containing your Takeout `.zip` parts or extracted `Takeout` / `Google Photos` folder.
3. Wait for the local scan to finish. Nothing is uploaded during scanning—the app only counts photos, reads `.json` dates/places/people, and checks supported formats (JPEG, PNG, HEIC, HEIF, WebP).
   - You can press **Copy counts only** to check the totals before connecting to your home album.
4. Paste your home album address and press **Connect**.
5. On **Who belongs in the album?**:
   - Map each Google people label to the matching family member, or mark people to exclude as **Keep out** (**Keep out** blocks the whole photo even if an included family member is also in it).
   - Optional: choose **Who is sending these photos?** and a **Start date** if you want to start with recent years first.
6. Review the matched photos, check time zones for any trips if needed, then go to **Review import**.
   - Use **Check this album** to compare against photos already sent without uploading bytes.
   - Press **Send to album**. The app sends photos in batches and saves progress on your computer so you can stop and use **Resume import** later.
7. Once the import finishes and a parent checks any held photos on the admin page, verify your album backup before deleting the temporary Takeout files from your computer.

## Privacy and troubleshooting notes

- **Your Google account stays yours.** Never share your Google password, Takeout download links or raw Takeout archives with anyone else or upload them to an assistant or cloud service.
- **No originals are modified.** Our Days reads your Takeout folder read-only and leaves your Google Photos account untouched.
- **Photos in both a year folder and an album folder:** Google Takeout often exports the same photo twice (once in `Photos from YYYY` and once in an album folder). The home album detects exact duplicates by file hash so duplicates are never published twice.
- **A part is missing or cannot be read:** The same picture can sit in several folders, and only one copy may name a person you keep out. So when a `.zip` part is missing or damaged, or a folder or file inside Google Photos cannot be opened, the import app sends nothing. It names what is missing; download that part again or give access back, then choose the export again.
- **Missing dates or people:** Photos whose `.json` sidecar is not there use the EXIF date inside the image and need people tagged by hand during review.
- **Google Photos favourites:** Favourites marked in Google Photos are not carried over into the family album (the import contract has no favourite field); family members mark favourites inside Our Days instead.
- **Hidden, trashed, and archived photos:** Photos in Google Photos trash are never offered or sent. Archived Google Photos are skipped by default in Release 1 (on Windows, an opt-in checkbox appears only if you explicitly choose to include them). Google Photos Locked Folder is not included in Google Takeout exports. Files and folders marked hidden by the operating system (such as Windows Hidden/System attributes or dot-prefixed hidden entries) are also skipped automatically.
- **Private photos and screenshots:** Review your selection before sending. Common screenshot filenames are skipped locally, and on a standard installation the home album's local readers check uploads for documents, screenshots and private content offline (unless `--manual-readers` was used). See [First import](../flows/import.md) for the full list of checks.
