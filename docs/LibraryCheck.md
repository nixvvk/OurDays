# Library check

From a clean checkout, run `bash scripts/library-check.sh`. This checks the usual library in Pictures. Grant Photos access if requested. If the System Photo Library is elsewhere, start the app normally, choose **Browse…** or drag the library from Finder, then choose **Library check…**. Choose **Save numbers** for a local JSON file. Never include a household report in an issue or commit.

The initial check reads catalog metadata without rendering or exporting images. No report contains a path, library ID, card name, coordinates, image or raw error. An absent optional metric is -1. Layout 1 uses the legacy pair of face keys and layout 2 uses the FORFACE keys. An unsupported or ambiguous layout stops the scan.

| failedCheck | Meaning |
|---|---|
| 0 | Metadata scan completed |
| 1 | Library package or read-only database unavailable |
| 2 | Face key layout unknown or ambiguous |
| 3 | Asset totals query failed |
| 4 | Person or pet query failed |
| 5 | Unnamed card query failed |
| 6 | Full Photos permission missing |
| 7 | Optional availability check stopped because the library, selection or permissions could not be verified |

The database totals exclude trash. Photos are still assets, including Live Photos. Videos are video assets (`videos`, and non-hidden `visibleVideos`), with `videosWithFaces` counting distinct visible videos where Photos detected at least one human face (excluding pet detections when `ZDETECTIONTYPE` is present) and `namedVideos` counting those with at least one named person. Bursts count distinct burst groups. Named and unnamed counts use visible stills and distinct person records, with group sizes measured in distinct photos. Unassigned individual detections without a stable person record are not counted as groups. Shared items count library-scope links. The cloud-only estimate counts full-size cloud placeholders (kind 3). It is an estimate, not an availability guarantee. The actual transfer must independently check PhotoKit without network access before requesting any downloads.

The report cannot guarantee that PhotoKit and the internal catalog agree. Validate the People screen separately without sharing its contents.

## When the cloud estimate is missing

The optional **Check which photos need iCloud** button measures the visible stills in the active PhotoKit library. It requests each full-size current version with network access disabled and immediately discards the data. This can take considerable time and disk I/O. Stop cancels after the current item and leaves the original report unchanged. Save numbers after the check to include the new fields.

`checkedStills` counts visible PhotoKit stills examined. `notOnMac` counts explicit cloud or network-required responses. `availabilityUnknown` counts other failures. These are separate from the metadata estimate. Hidden photos are never probed. The PhotoKit population can differ from SQLite totals. An unrun check reports −1. See [Apple’s explanation of resource availability](https://developer.apple.com/forums/thread/833066).
