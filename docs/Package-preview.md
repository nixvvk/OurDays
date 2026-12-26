# Preparing both Our Days downloads

Use a native Apple Silicon shell on macOS 14 or newer with the Apple command line tools, Python 3.12 or later, a .NET 10 SDK with access to the Microsoft runtime packs on NuGet and the album's Python requirements. Keep the staging area private. The scripts use generated photos. They do not ask for your Photos library.

1. Run `python3 scripts/check-resume.py` from the repository root. It builds the Swift client, writes 1,001 distinct PNG files and starts a temporary album on loopback. A first process exits after upload 501. A second opens saved history and completes the transfer. A third checks the server recognizes every revision without reading the originals again. The test compares stored bytes and checks the final receipt for every original. It substitutes the document check and does not exercise Apple Photos permissions, iCloud or the graphical wizard.
2. Run `bash scripts/package-preview.sh --rehearse` to test packaging the **committed** HEAD in isolation. Uncommitted changes are excluded. Never distribute rehearsal output.
3. Before release, review the exact commit, update the Windows version, album version and Mac build number (5 for Preview 5, marketing version 0.1.0), and repeat the interruption test. Verify on a real Mac and Windows PC. Try a new install, interrupt a large import, reopen with the same account, library and choices, resume and reconcile the album and review inbox. Test a retry. Record aggregate counts and system versions only.
4. After the maintainer approves and tags Preview 5, check out that clean tag and run `bash scripts/package-preview.sh v0.1.0-preview.5`. Both packages use the same exported revision. The script runs both importer checks and verifies the archives and checksums. Without a .NET SDK, start the "Windows package" workflow with the tag, download its artifact and give the folder as `OURDAYS_WINDOWS_BUILD`. The script takes that ZIP only when its `revision.txt` names the same commit and version and its checksum is right. Inspect the sibling revision file and the Windows ZIP containing the upstream runtime notices from the exact SDK packs used. With `OURDAYS_MAC_ONLY=1` the script makes only the Mac downloads, for a release whose Windows app comes from the Microsoft Store. Windows is unsigned. The Mac app uses an ad hoc signature unless you configure Developer ID below. State the signing status of each download in the release notes.
5. On each target computer verify the checksum and test the actual downloaded candidate including launch and a small fictional upload. Compare against the release checklist. Publishing the Mac installer, the ZIP files and `SHA256SUMS.txt` requires separate maintainer approval. Update download links after confirming all public assets match.

The command never creates tags, edits a release or changes the website. For other marketing versions update the tag and version checks in the script as part of the release review.

## The Windows ZIP from GitHub

A signing service accepts only a build that it can trace to the public source. So the Windows ZIP of a release comes from the workflow "Windows package" and not from a Mac. In GitHub, open Actions, choose "Windows package" and run it with the release tag. An empty tag makes a rehearsal of the chosen branch. Download the artifact and check it on a Windows PC. The files are kept for 14 days. [Code signing policy](code-signing.md) describes the whole way.

## Mac signing on the release Mac

The local build and rehearsal use the hardened runtime with the [Photos Library entitlement](https://developer.apple.com/documentation/bundleresources/entitlements/com.apple.security.personal-information.photos-library) and the existing Photos usage description. The entitlement lets the app request access. The family still decides whether to grant it. Run `bash scripts/build-app.sh` then `bash scripts/test-app-signing.sh` to check the signature, ZIP, installer and simulated Apple responses without a certificate.

For an approved tag, the release owner needs a Developer ID Application identity in the local keychain and a saved notarytool keychain profile called `ourdays-notary`. In a private shell with tracing off, supply the full identity through `OURDAYS_SIGN_IDENTITY` and set `OURDAYS_NOTARY_PROFILE` to `ourdays-notary` for the package command only. Keep the identity out of shell history, logs, repository files and CI. The developer name is visible in the distributed signature. Do not copy keys or passwords out of the keychain.

Leave both variables unset for an ad hoc build. Supplying only one or requesting signing with `--rehearse` stops packaging. With both set on a clean reviewed tag, the script signs after stripping the executable, requests a secure timestamp and [submits the Mac ZIP to Apple](https://developer.apple.com/documentation/security/customizing-the-notarization-workflow). After acceptance it staples the ticket to the app and makes a fresh ZIP. It checks the extracted signature, ticket and Gatekeeper assessment before moving the ZIP into `assets`.

Then it makes the installer that families download, `OurDays-macOS-arm64.dmg`: a disk image with the signed app beside a link to Applications. The image gets a signature and an Apple ticket of its own, so Apple checks two files per release. The script opens the finished image, checks the app inside and closes it again. The ZIP stays as a second download with the same app.

Only distribute the files from the completed assets folder. If a check fails, inspect the local notary history and repeat from the clean tag.

Before release, verify the downloaded app on a separate Mac, including the Photos permission prompt, a small fictional library, local network access and resuming an interrupted transfer.
