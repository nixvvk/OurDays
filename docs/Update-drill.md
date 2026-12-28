# Rehearse an upgrade with fictional pictures

Use a clean checkout of the candidate and the Python environment from [home setup](../album/SETUP.md). The repository must include the public Preview 2 tag. Verify the source you plan to run. The rehearsal checks the previous tag against a fixed commit. Both versions use the current Python environment.

From the repository root on macOS or Linux run the following (pass `--from TAG` to test another release tag):

```sh
album/.venv/bin/python scripts/rehearse-update.py
```

On Windows use `album\.venv\Scripts\python scripts\rehearse-update.py`.

To rehearse the real `scripts/album-service.py` update and rollback on a clean Linux computer (installs `--from TAG` with `--boot --manual-readers`, adds invented photos and edits, backs up, updates to `HEAD`, verifies videos without and then with FFmpeg, tests a broken-update rollback, checks the way back (an older release refuses a newer database version and leaves it unchanged, or opens an album with the same version and shows the same photos), and restores the pre-update backup into the older release), run the manual GitHub workflow `rehearse-update.yml` or on a clean Linux host:

```sh
sudo python3 -B scripts/rehearse-update.py --service --from v0.1.0-preview.5
```

**What each way needs**

| | Local, without `--service` | Real service, `--service` |
| --- | --- | --- |
| Computer | macOS, Linux or Windows | A Debian or Ubuntu computer that you can throw away, with systemd, `sudo`, `apt-get` and `git`. The workflow uses a fresh one from GitHub |
| Source | A full clone with the tag of `--from` (`git fetch --tags`) | The same, checked out at the commit to test |
| Python | `album/.venv` with the album's requirements. Both versions run in it | Python 3.12, 3.13 or 3.14 with `venv`, and the internet for the packages and the readers |
| FFmpeg | not needed | not installed at the start. The script installs it halfway |
| Time | some seconds | about three minutes |

The real service starts without the face and privacy readers and gets them in the update: about 660 MB to download and 1.6 GB on the disk. The local way never installs them. Neither way recognises a face, and the album has only a few pictures. So they say nothing about names or a large album.

1. The script opens the previous release in a temporary directory on loopback. It generates two images, starts an administrator account, records a keep decision and a hide decision, then stops the process.
2. With the service stopped, it copies the whole fictional album. It starts the candidate with a copy on an unused port, checks readiness, the album, admin and TV pages, compares the database and originals, then repeats after restart.
3. It tests recovery with the old release on another copy of the pre-upgrade snapshot, including after a candidate failure. A failed upgrade still fails the test. The older code never opens upgraded data.

The check requires both original hashes, upload IDs and states, the administrator record, saved review answers and visible counts to match. It reports only the result and schema versions. It removes its temporary folders on exit.

This is a release test. It does not install a startup job, upgrade an existing service or connect to a household. A production update still needs an independently verified backup, a maintenance window, the owner's approval and the host's supported update procedure. Keep incoming edits stopped until health and data checks succeed. If people have already written new data, preserve the changed database and files separately before considering a rollback.
