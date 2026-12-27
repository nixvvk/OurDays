---
title: Start the album automatically
summary: Install a new home album at sign-in, or bring one back from a backup, verify it, update it safely, and remove its startup job.
type: part
audience: [family, developer, agent]
sources: [scripts/album-service.py, scripts/home_service/preflight.py, scripts/home_service/erase.py, scripts/home_service/manager.py, scripts/home_service/recovery.py, scripts/home_service/metadata.py, scripts/home_service/maintenance.py, scripts/home_service/native.py, scripts/home_service/host.py, scripts/home_service/runner.py, scripts/test-album-service.py, album/restore.py, album/setup_readers.py, album/readers.py]
verified: bdb664e
---

# Start Our Days automatically

Preview for a **new album on one computer**, starting at sign-in or boot. One installation per operating-system account. Start with a fictional family and an empty private folder.

## First install

1. Use a regular user account with private local storage, Git, and 64-bit CPython 3.12, 3.13 or 3.14 with `venv` and `pip`. **Python 3.15 does not work yet.** Python 3.14 or 3.13 for this computer: [Mac with an Apple chip](https://www.python.org/ftp/python/3.14.11/python-3.14.11-macos11.pkg), [Mac with Intel](https://www.python.org/ftp/python/3.13.17/python-3.13.17-macos11.pkg), [Windows](https://www.python.org/ftp/python/3.14.11/python-3.14.11-amd64.exe). When `python3 --version` shows another version, write `python3.14` instead of `python3`, or `py -3.14` instead of `py` on Windows (see [What you need](../album/SETUP.md#what-you-need) for disk space, Tesseract and FFmpeg). Run commands from the repository root of a reviewed checkout (`git status --short --branch` and `git rev-parse --short HEAD`).
2. Before downloading, note that first setup fetches about 660 MB of local reader models, including NudeNet 3.4.2 whose upstream licence is unclear (MIT on PyPI, AGPL-3 in its repository; see [the component notices](../THIRD-PARTY-NOTICES.md#screening-detector)) — pass `--manual-readers` to skip model downloads.
3. Run **one** command below (with the computer owner's permission, as this registers a startup job). It checks disk space (4,224 MiB, or 640 MiB with `--manual-readers`), port `8770`, and service permissions before downloading, asks for an administrator name and password in the terminal, and opens only on this computer at `http://127.0.0.1:8770`:

| System | Install | Update from the reviewed checkout |
| --- | --- | --- |
| macOS | `python3 scripts/album-service.py install` | `python3 scripts/album-service.py update` |
| Linux with systemd | `python3 scripts/album-service.py install` | `python3 scripts/album-service.py update` |
| Windows PowerShell | `py scripts/album-service.py install` | `py scripts/album-service.py update` |

If a check fails, nothing was written: correct it and repeat the same command. On a download failure, repeat the same command (verified downloads stay in `~/.ourdays-readers/downloads`); failed first stages are set aside beside the service folder, and a failed update leaves the current album running.

### Home network, HTTPS and install options

- **Opening on other devices at home (HTTPS):** The default loopback address uses unencrypted HTTP and answers only this computer. For other devices at home, choose the final HTTPS address **before installing** (using a revision with `album/home_tls.py`, `openssl version` available, and a private IPv4 or local name your devices resolve; get the owner's permission before changing certificate trust):

  ```sh
  python3 scripts/album-service.py install --lan --https --address https://pictures.local:8770
  ```

  Match the port to `--port`. There is no fallback to plain HTTP on Wi-Fi, and never forward this port. If an administrator already runs the album behind a custom web server or reverse proxy (see [`album/hosting/README.md`](../album/hosting/README.md)), keep that setup instead.
- **Album folder and earlier manual runs:** The album is created in `OurDaysAlbum` under your home folder (change it with `--folder DIR`; keep it out of synced folders and readable only by your account). `install` refuses a folder that already exists (such as `~/OurDaysAlbum` from a manual `home_album.py` run). To go on with that album, back it up in **Admin → Settings → Backup**, stop it and run `install --restore BACKUP --folder NEW-FOLDER`; for a new, empty album `--folder NEW-FOLDER` is enough.
- **Family settings (`family.json`):** Optional. Without `album/config/family.json` (or `--family FILE`), the album starts as "Our Days" and the welcome page asks for the album name, family members and home town ([what can be set later in Admin](../album/SETUP.md#2-describe-your-family)).
- **Unattended install:** Add `--admin NAME --password-stdin` and pipe the password as one line from a secret manager. Never put a password in a command, a chat, a log or shell history.
- **Backup folder at install time:** Optional — you can set this later in **Admin → Settings → Backup**, or pass `--backup-folder DIR` with an existing writable folder on another disk (for a single-disk computer, see [single-disk backup advice](flows/backup-and-restore.md#if-the-album-computer-has-only-one-disk)). It must not be a link or hold another album's backup; on the album's own disk it only warns. If the disk is unplugged by the time setup finishes, the install still completes and tells you to pick the folder in **Admin → Settings → Backup**. Check the first backup there and [rehearse a restore](flows/backup-and-restore.md).
- **Readers and offline installs:** Both `install` and `update` provision the pinned readers before switching the service unless you pass `--manual-readers` or [prepare the reader files in advance](#prepare-the-reader-files-for-later). Check all three reader states in **Admin → Settings → Is everything ready?** before adding photos.

The installer stages committed files in `~/.ourdays-service/releases`, installs the pinned image wheels (`scripts/home_service/requirements.lock`, verified by SHA-256) into an isolated environment, and runs `album/setup_readers.py` unless `--manual-readers` is passed (see [What setup downloads](../album/SETUP.md#what-setup-downloads) and [THIRD-PARTY-NOTICES.md](../THIRD-PARTY-NOTICES.md)). If a compatible wheel is missing or its SHA-256 digest differs, stop and keep any existing service running while checking the Python version, processor architecture, and package index. The service runs the same `home_album.py` code as the foreground setup, reads the album's private copy of `family.json` on restart, and runs **offline after setup**. Check Tesseract OCR (`eng`) availability from the service account.

### Sign-in or boot

The default job starts at sign-in. Append `--boot` at install time for an always-on server. The account and local disk must be available before login. Disk encryption may still require an unlock.

- macOS uses a [launchd agent or daemon](https://developer.apple.com/library/archive/documentation/MacOSX/Conceptual/BPSystemStartup/Chapters/CreatingLaunchdJobs.html) named `dev.ourdays.album`. Boot mode prompts for administrator approval to install the system definition. The job still runs under the installing user. Never run the whole installer with sudo.
- Linux uses `systemctl --user` and `ourdays.service`. Boot mode checks for [lingering](https://www.freedesktop.org/software/systemd/man/latest/loginctl.html) on this user. An administrator can enable it beforehand with `loginctl enable-linger USER`. This affects all user services. Do not change it without agreement. For a dedicated Linux account without a desktop sign-in, follow [Dedicated headless Linux account](parts/album-service.md#dedicated-headless-linux-account).
- Windows registers a [scheduled task](https://learn.microsoft.com/en-us/powershell/module/scheduledtasks/new-scheduledtasktrigger) named `OurDays-` followed by the user's SID. Boot mode may require an elevated terminal under the same account. The task runs with limited privileges and [S4U logon](https://learn.microsoft.com/en-us/windows/win32/taskschd/principal-logontype) without a stored password. This mode cannot access network shares or EFS-encrypted files. Use sign-in mode for those.

### Prepare the reader files for later

On a connected computer with the same system, processor type and Python version:

```sh
python3 scripts/album-service.py readers-only --readers-folder DIR
```

This saves and checks the packages and models, about 2 GB of space, and creates no service and no album. Copy the folder to the album computer and add `--readers-folder DIR` to `install` or `update`. The readers then come only from that folder. A missing or damaged file stops the setup. The folder fits only the version of Our Days that filled it.

## Restore a backup

After a broken computer, or for a move to a new one, one command installs the automatic start and brings the album back. Connect the disk with the backup, do step 1 of the [first install](#first-install), then run on macOS or Linux (on Windows with `py`):

```sh
python3 scripts/album-service.py install --restore "/path/to/the backup folder"
```

This is the folder chosen on the admin page, or `album-backup` inside it. The command asks nothing: the family settings and the administrators with their passwords come from the backup, even when this computer has an `album/config/family.json`. So `--family`, `--admin` and `--backup-folder` do not go with it.

1. **Before any download** it checks the computer, the port, the free space for the readers and for the whole backup, and the backup itself: the database and the settings against their digests, the number and size of all files, and that this version can read the database.
2. It downloads what an installation needs.
3. It copies the backup into the new album folder and checks the copy, as described in [Restore for real](flows/backup-and-restore.md#restore-for-real). The backup is only read.
4. Only then does it register the service. It starts the album and compares the number of photos and events with the backup once more.

**When something fails or you press Ctrl+C before step 4,** the album folder is empty again and no service exists. Correct the cause and repeat the same command. After a power cut, run [`recover`](#when-something-goes-wrong): it says what to rename before you repeat the command.

**The address is not taken from the backup,** because the new computer usually has another one. Without an option the album opens only on this computer. If the family used it with HTTPS, the command stops at once and asks for `--lan --https --address URL` or `--proxy-url URL`. With the album's own certificate every device has to [trust the new one](../album/SETUP.md#built-in-https).

**Afterwards** sign in with the old password and look at the album. Then choose the backup folder again on the admin page. It may be the same one.

**The album then checks all photos again in the background,** because a backup does not hold the results of the local readers. The photos stay visible, and you can use the album meanwhile. The text check of 17,000 invented photos needs [about an hour on a fast computer](reference/speed.md#updating-a-large-album). A small home server needs much longer.

**If it says that the automatic start is not ready,** the photos are all back, but the service could not be registered or did not start. Find the cause with [the help below](#when-status-cannot-reach-the-album). To begin again, run `remove` if the job is registered. Then rename `~/.ourdays-service` and the album folder, and repeat the command. Do the same to put a backup in the place of an album that is already installed here or to go back to an earlier release. Everything that was added or changed after the backup is then missing. Going back to Preview 4.4 or earlier, wait a minute after `remove`, or its installer calls the port in use. Delete the renamed folders only when the new album is right.

## Verify

Run `python3 scripts/album-service.py status`. Open the printed address, sign in privately, open **Admin → Settings → Is everything ready?** to confirm **Documents**, **Privacy** and **Faces** are active (**Done**), and check a fictional upload and the TV page. Verify a restart in the chosen startup mode. On HTTPS, follow [the certificate steps](../album/SETUP.md) including the fingerprint check. Transfer only the public `https/ca.crt` from the album folder using a trusted method. Never trust a certificate sent in chat. Check on a second home device. Set a private off-computer backup destination and verify a restore before importing a real library.

The [service rehearsal](reference/checks.md) on GitHub checks the per-user job on a disposable Mac and Linux runner. It reloads the job through the operating system. Still verify a real reboot, sign-in or pre-login mode, drive access and device trust on the computer that will host the album.

## Update

### Before you update

1. **Make a fresh backup.** Open **Admin → Settings → Backup**, choose **Back up now** and wait until it is finished. Keep a separate copy of this backup where scheduled backups cannot replace it. You need it to [go back to Preview 5](#going-back-to-preview-5). **If you are updating from Preview 4.4 or earlier:** Preview 5 changes the database, and Preview 4.4 cannot open it afterwards — the only way back from Preview 4.4 is this backup, without anything that was added or changed later. With 20,000 small invented photos the way back took [half a minute](reference/speed.md#updating-a-large-album). Real photos take as long as it takes to copy the whole backup, and the disk needs room for the album a second time.
2. **Check the free space.** The update asks for 4 GB on the disk of `~/.ourdays-service`, or 512 MB with `--manual-readers`. A release keeps about 95 MB of it. The local readers take another 1.6 GB if they were not installed before.
   **A large album needs more on ext4 (most Linux computers) and on Windows,** because the update copies the smaller pictures and the database for a while. Look at the size of `uploads/images` in the album folder, for example with `du -sh ~/OurDaysAlbum/uploads/images`. Expect up to 1 MB for each photo, so about 20 GB for 20,000 photos. All of it is free again after the update. The update says how much it needs before it downloads anything, and stops there when the disk has too little. A Mac and disks with Btrfs or XFS need almost nothing for this ([why](#what-happens-during-an-update)).
3. **Pick a quiet minute.** Stop imports first. In a rehearsal with an album of four photos the update took half a minute, and the album did not answer for 3 to 5 seconds. With 20,000 invented photos on a fast SSD the pause was about as long, but on a slow hard disk it can take minutes. Administrators stay signed in.
4. **Use the same options as before.** If you installed with `--manual-readers`, videos stay off. To turn them on, update without this option.
5. **Leave the computer on until the update is finished.** On macOS and Linux the terminal may close, for example when an SSH connection drops: the update goes on. Sign in again after a few minutes and run `status`. It names the result of the last update. What the update printed is in `~/.ourdays-service/last-command.txt`, which can hold private paths. While the update is still at work, `status` says so. On Windows closing the window ends the update, so keep it open. If the update was cut off anyway, see [When something goes wrong](#when-something-goes-wrong).
6. **To stop an update press Ctrl+C once.** The version from before comes back with all photos. This can take as long as the pause so far, and a second Ctrl+C is ignored.

**Connected computers (HTTPS):** Installations with `album-service.py` use HTTPS on the home network (or stay on this computer only), so connected Mac and Windows import apps use the album's own port and need no second port.

### Run the update

From the `OurDays` folder, run these commands in order (on Windows PowerShell use `py` instead of `python3`):

1. Write down the version you have:

   ```sh
   git rev-parse --short HEAD
   ```

2. Get the new version:

   ```sh
   git pull --ff-only
   ```

   If Git says `You are not currently on a branch` (for example after checking out a release tag or going back to an earlier version), run `git switch main` first, then `git pull --ff-only`.

3. Update the service (add `--manual-readers` or `--readers-folder DIR` if you installed with them):

   ```sh
   python3 scripts/album-service.py update
   ```

4. Check the result and open the printed address to confirm your photos:

   ```sh
   python3 scripts/album-service.py status
   ```

### What happens during an update

The command prints the phase, file counts, bytes, elapsed time and the duration of the pause. The byte estimate can change while the album is online. No photo paths are printed by the progress meter.

- **Version only.** After one full upgrade to this installer, if the staged album and service code are byte-identical except for the version literal, release notes and changelog, the command can update the version and plain-text notes while the album stays online. It verifies both over the local connection. A failed check restores the preceding display information. The running code ID stays the same. `status` also prints the display revision. Stop and start preserve it. Check out the earlier reviewed revision and run update to put its version back.
- **Full update.** A code or reader-mode change, a proxy change, a missing reader-mode record, or `update --full` uses the full procedure. Keep using the same reader options as on install. During preparation, originals, image copies and archived media are copied to private temporary storage beside the live album. After draining requests, the service walks the stopped data again and compares SHA-256 hashes. It recopies changed files, adds new files, omits deleted files and always copies and verifies the stopped database. A failed copy restarts the previous service. A failed activation restores the verified snapshot. Keep the separate backup and free space for the copy.
- **This copy is not a backup.** It lies on the same disk as the album, serves only this one update and is deleted afterwards. If the disk fails, both are lost.
- **Space for the copy.** On a Mac (APFS) and on Linux disks that can clone files (Btrfs, XFS) the copy of photos and videos takes almost no space. On other disks (ext4, Windows) the originals and the copies for watching get a hard link, a second name for the same file, and take no space either. Only the rest is copied: the database, the smaller pictures and the photos of the first archive. A disk without hard links, such as exFAT, needs as much free space as the whole album.

Before the new version starts, the update waits until the copy is really on the disk, so that a power cut cannot damage it. On a slow disk with tens of thousands of photos the pause can take a minute or two.

### When nginx fronts the album

The local proxy backend returns **503** and `Retry-After: 10` during the stopped copy and while testing a staged release. There can be gaps between listeners, including during startup or recovery. The album cannot answer while no process owns the port. To cover those gaps as well, add these directives to the **existing album proxy location** and add the named location next to it in the same dedicated server block. Keep all existing access restrictions, forwarded headers, TLS settings and upload limits. Do not retry writes automatically.

```nginx
# Inside the existing album proxy location
proxy_intercept_errors on;
error_page 502 503 504 =503 @ourdays_unavailable;

# In the enclosing server block, alongside the proxy location
location @ourdays_unavailable {
    default_type application/json;
    add_header Retry-After 10 always;
    add_header Cache-Control no-store always;
    return 503 '{"error":"Album temporarily unavailable"}';
}
```

Check any inherited `add_header` rules on the named location. Keep the previous configuration, test with `nginx -t`, and reload only if the check succeeds. On an isolated test instance stop the upstream briefly. Check a read through the proxy for 503, Retry-After and no-store, then restart and verify a normal response. To revert, restore the previous nginx configuration, test and reload. The installer does not change nginx. An unavailable upstream can also indicate a real outage. Investigate if the service does not resume.

See the nginx references on [intercepting upstream errors](https://nginx.org/en/docs/http/ngx_http_proxy_module.html#proxy_intercept_errors), [named error handlers](https://nginx.org/en/docs/http/ngx_http_core_module.html#error_page) and [response headers](https://nginx.org/en/docs/http/ngx_http_headers_module.html#add_header).

### Full update and recovery

Arrange an idle period. Verify a separate restorable backup. Check out the reviewed target commit, review changes to dependencies and run the update command above. It stages the release before interrupting the album. Before pausing the album the installer adds up its files and checks free space beside the album. If there is too little space, it prints the required and available bytes and leaves the album running. Keep extra room for filesystem overhead and concurrent writes. A later copy failure still brings the previous service back.

- The supervisor drains requests and confirms the previous process has stopped. A local temporary copy is verified by file hashes and a database integrity check. An original or video that the new version deletes or replaces comes back from its second name. A link cannot protect a file against a program that writes into it. The album never does that, but before a rollback the update compares the size and time of every linked file and names the number of changed ones. Restore those from the backup. Do not use links or nested mounts inside the album.
- During testing only read-only loopback probes are admitted. The checks cover the release identity, HTTPS trust when enabled, the service, administrator setup, album and TV pages and visible photo and event counts.
- On failed startup or health check the supervisor stops the candidate, restores the previous files and restarts the previous release. The command reports a failed update even after a successful recovery. A successful switch or verified rollback removes temporary private copies. Prior code environments remain for recovery.
- Recheck the devices and backup job. Updates change the album and its runner. The original boot supervisor and OS registration stay in place. Check release notes for changes to either.

If the service answers but a background job failed, `status` and `check-install.py` warn and exit 2. Open **Admin → Recognition → Training → Retry failed jobs** to retry all failed work when ready. Check again afterwards. A failure does not trigger an automatic retry or a rollback. Older servers may omit this signal.

### Going back to Preview 5

**After using Preview 6, stop imports and the album.** Keep the entire Preview 6 album folder intact, a separate current backup and the original photos and videos from every source library. [Restore the backup made before the update](#restore-a-backup) into an empty folder using your previous Preview 5 release. Leave the newer folder untouched until you have checked the restored album.

The restored album lacks everything added or changed since that backup, including new photos, videos, names, edits and review decisions. Something you hid or deleted later may be visible again. Check those items before reconnecting family devices. Reimport newer originals selectively and repeat any later edits.

**Use the same folder only if the update fails immediately**, before the new album has run or accepted changes. Return to your previous release and run `update`. Although Preview 5 can read a Preview 6 backup, its workers can publish videos that Preview 6 was still holding. Opening a newer backup in Preview 5 carries the same risk as reusing a working folder.

Other differences if you reopen Preview 6 data in Preview 5 include the following.

- **Photo shoots.** Existing photo shoots and their pictures stay in the album, and their separate mark stays saved in the database, but Preview 5 shows them as everyday moments instead of photo shoots. New photos imported in Preview 5 on the same day can merge into that event. **What to do:** avoid importing photos from the same day while on Preview 5, or split them back out after returning to Preview 6.
- **Home weeks.** Merged home weeks stay readable with all their photos, and the grouping switch stays on, but **Undo last grouping change** stops working in Preview 5 (it reports that an event has changed). **What to do:** leave the grouped weeks as they are until you return to Preview 6, or change the rules in **Admin → Events & trips** and preview again.
- **Unreadable files marked Done.** Preview 5 does not read the Done list, so files you dismissed in Preview 6 appear again under unreadable-file errors on the overview. **What to do:** ignore them while on Preview 5; your Done marks stay saved and hide those files again when you return to Preview 6.
- **Computers connected with a 12-digit code.** Preview 5 has no encrypted port for paired import apps, so those computers stop reaching the album. **What to do:** pause imports from paired apps while on Preview 5, or reconnect when you return to Preview 6 — your paired computer list stays saved in the database.
- **Names the album gave by itself.** Preview 6 can give names because it passed a test with your library's own names. Preview 5 does not know that test. After its next look at the faces these names disappear from the photos, and the photos stay in the album. The names also stay away after you return to Preview 6, until you switch them on. **What to do:** back on Preview 6, turn [automatic naming](flows/people.md#qualification-for-automatic-names) on again for each person. The same names come back, and names that you gave yourself never disappear.

## When something goes wrong

**The album does not open after a power cut during an update,** or after the window of an update was closed on Windows. The browser then cannot reach the album or shows `Album maintenance`. Run this in the folder from which you updated:

```sh
python3 scripts/album-service.py recover
```

On Windows: `py scripts/album-service.py recover`. Every other command names this line too when it finds an update that was cut off.

- **It brings the album back** as it was before the update, with all photos. If the new version was already running for the family, it stays.
- **It deletes nothing.** At the end it names a folder that is left over, next to the album. This folder holds private photos. Look at the album first, then delete the folder.
- **It can be repeated.** If the power fails again, run the same line again.
- **It stops and changes nothing when it cannot be sure,** for example when the copy that the update made is not whole. Then keep all folders and [restore your backup](#restore-a-backup).
- **It needs the service.** If the album starts at sign-in, sign in first. If `recover` ends with `Stop unconfirmed`, restart the computer and run it again.

Afterwards run `status`, look at the album, and start the update again when you like.

**After a power cut during `install`** there is no album to bring back yet. `recover` then removes a half-made registration and names the folders of the unfinished installation. Give them another name and repeat the install command. With `--restore` your backup is only read, so it is still whole.

**"Left from an older version of this command":** Preview 4.4 and earlier did not write down what they were doing, so `recover` cannot know which copy is whole. If no such command runs any more, do not move or delete anything, and ask for help with the folders `~/.ourdays-service` and `.ourdays-recovery-*` as they are.

## When status cannot reach the album

The supervisor keeps up to twelve recent startup error categories and the exit code in the private file `~/.ourdays-service/last-error.txt`. A fresh start clears it. Status prints up to five lines on failure. Tracebacks can include private paths, so the file omits arbitrary error text. A permissions error calls for checking that the account can open the drive. A missing module calls for checking the recorded Python environment. Keep the report on this computer.

While the album runs, an error nobody expected adds one line with its time to `~/.ourdays-service/recent-errors.txt`, for example `2026-03-20T14:00:00Z Unexpected error: OperationalError at uploads.py:1690`. The file holds the last 100 lines and survives a restart. It names only the type of the error and a place in the album's code. The supervisor drops every other line, because it could hold a private path. When the disk is full, the line can be lost.

An update keeps the original supervisor, so an album installed before this change does not write this file.

If the Python used for the job disappears after an upgrade, use a working CPython 3.12, 3.13 or 3.14 to run the status command from the original checkout. Leave the existing album in place.

1. Pause imports. Preserve the private service folder, the album and any recovery folder. Check the last independent backup. Never run another installation into the same folder.
2. On this computer only, read the `python` path in `~/.ourdays-service/registration.json`. Read the active release from `job.json`, then check `releases/<release>/python.json` and the base interpreter in `releases/<release>/runtime/pyvenv.cfg`. A paused job lists its previous release in `resume.json`.
3. With the computer owner's permission, use the original Python distributor to restore that same CPython version and architecture to its original location, or recover the missing runtime folder from a trusted copy of that release. Check both recorded executables with `--version`. Keep the job and private settings unchanged. Avoid pointing an old environment at a different Python version.
4. Sign out and back in for a sign-in job, or restart the computer for boot mode. If the service was intentionally stopped, use `start` once. Run `status`, open the album and check the counts and backup before resuming imports.
5. If the original paths cannot be restored, keep the service stopped and follow the [restore guide](flows/backup-and-restore.md) in a separate private folder. Check the recovered copy before deciding which installation to retain.

## Stop, resume and recover

Use `stop` to pause and `start` to resume in place of `status`. For certificate renewal, stop first and follow the standalone renewal procedure in [SETUP.md](../album/SETUP.md) with the same album directory, family file, address and port. Stop the foreground process before resuming the service.

Use `remove` to stop and unregister. This keeps the data, certificates, settings and code. Secure those files and retire any device trust separately. For a failed first install inspect the registration, private service directory and album before retrying. Never overwrite or discard a partial album. If staging failed before creating an album or registering a job, move the incomplete private service directory aside before retrying.

If the computer loses power during an update, or an update cannot finish the way back, use [`recover`](#when-something-goes-wrong). Do not clear `maintenance.lock` or start another writer. The folder `before` inside `.ourdays-recovery-*` next to the album may hold the only complete copy from before the update, so protect it like the originals. It does not replace a backup on another disk.

## Permanently erase a retired album

Use this only for an album installed with this tool. For an older custom web-server installation (`album/hosting/README.md`), use that server's own removal steps. **Deletion cannot be undone.** Check an independent restore first if anyone may need the photos again. Stop imports, give the backup time to finish and keep the folders private. Do this at the computer, with the owner's explicit agreement.

1. Run `python3 scripts/album-service.py remove` once. Wait for successful removal of the startup job. If it fails, stop here. This leaves all the files in place. Check that nobody is running a separate copy or editing the folders.
2. Run **one** of these commands, using `py` on Windows. The second form also deletes the current backup. Give the absolute destination from the backup settings, **without** its `album-backup` child.
   - Keep backups with `python3 scripts/album-service.py erase`.
   - Include the current backup with `python3 scripts/album-service.py erase --backup "/path/to/backup-disk"`.
3. Check every path and file count on the screen. If a Windows console shows question marks or escaped folder names, cancel and use a UTF-8 terminal to read the full list. The site and its media, generated pages, database including names and sign-ins, all uploads including held pictures and originals, and the installation's private family file will go. The optional target includes all dated databases and private settings inside that one backup folder. Type `ERASE` once to proceed. Anything else cancels deletion and leaves the job unregistered.
4. Wait for “Verified removal”. The command checks the remaining album folders and, if selected, the backup destination. It refuses unexpected top-level items, links within the deletion list, changes during confirmation and backups without a matching successful check. If interrupted or verification fails, some files may be gone. Keep the service off, inspect the listed paths privately and use a separate verified copy for recovery.

The removal list can include the album’s local screening scores, its sign-ins file and the certificate of the port for the import apps (`album.sqlite3.apps-port.pem`). An unrecognized file in their place stops removal. An older version of the service does not know these two files: after going back to one, delete `album.sqlite3.sign-ins.sqlite3` and `album.sqlite3.apps-port.pem` before `erase`. Computer settings, the address, certificates, screening software and service code remain. Secure the retained keys. Other backup destinations, recovery folders, the setup file you provided, source libraries, files on other devices and browser caches are outside this check. Remove those separately only if intended. This is file deletion and does not securely wipe a disk. Before a new installation, move the retired service state and the remaining album directory to private storage. Use a fresh folder and verify certificate trust again.
