# Library check

From a clean checkout, run `bash scripts/library-check.sh`. Grant Photos access if requested and choose the active System Photo Library. The check is also available on the start screen. Choose **Save numbers** for a local JSON file. Never include a household report in an issue or commit.

This action reads catalog metadata without rendering or exporting images. No report contains a path, library ID, card name, coordinates, image or raw error. An absent optional metric is -1. Layout 1 uses the legacy pair of face keys and layout 2 uses the FORFACE keys. An unsupported or ambiguous layout stops the scan.

| failedCheck | Meaning |
|---|---|
| 0 | Metadata scan completed |
| 1 | Library package or read-only database unavailable |
| 2 | Face key layout unknown or ambiguous |
| 3 | Asset totals query failed |
| 4 | Person or pet query failed |
| 5 | Unnamed card query failed |
| 6 | Full Photos permission missing |

The database totals exclude trash. Photos are still assets, including Live Photos. Bursts count distinct burst groups. Named and unnamed counts use visible stills and distinct person records, with group sizes measured in distinct photos. Unassigned individual detections without a stable person record are not counted as groups. Shared items count library-scope links. The cloud-only estimate counts full-size cloud placeholders (kind 3). It is an estimate, not an availability guarantee. The actual transfer must independently check PhotoKit without network access before requesting any downloads.

The report cannot guarantee that PhotoKit and the internal catalog agree. Validate the People screen separately without sharing its contents.
