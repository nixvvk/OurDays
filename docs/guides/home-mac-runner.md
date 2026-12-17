---
title: Run the long macOS checks on your own Mac
summary: Optional. Register a household Mac as a self-hosted GitHub Actions runner for the long macOS jobs, keep it off the home network, and switch it on or off with one repository variable.
type: reference
audience: [admin, agent]
sources: [.github/workflows/album.yml, .github/workflows/importers.yml, .github/workflows/journey.yml]
verified: 7ec4f12
---

# Run the long macOS checks on your own Mac

GitHub's own Mac machines are shared, so long macOS checks can queue or run slowly. A maintainer can register a household Mac as a **self-hosted runner** for two workflows: the album tests and the import apps. This is optional. Without it, every check runs on GitHub's machines as before.

> [!WARNING]
> A runner executes code from pull requests. The album trusts devices on the home network, so the runner must never reach that network, the album or the owner's files. Follow every step. If a check below does not hold, do not switch the runner on.

## Which jobs move, and which never do

- **Moved when switched on:** the macOS legs of `album.yml` (tests and recognition) and the Mac job in `importers.yml`.
- **Never moved:** `installation.yml` and `home-service.yml`. They register real system services and write into the home folder, so they stay on GitHub's clean machines.
- **Not moved yet:** `journey.yml`. Its page check runs Google Chrome, which a household Mac may not have. Install Chrome for the runner user and point `CHROME` at it before moving it.
- **Pull requests from forks** always run on GitHub's machines. Only pushes and pull requests from branches of this repository can use the household Mac.

## Set it up

1. **A separate standard user**, for example `ci`. It is not an administrator, is not signed in to an Apple Account, and has no automatic login. Check that it cannot read other users' home folders.
2. **Shared tools, installed by an administrator:** Xcode Command Line Tools (`swift`), Homebrew with `tesseract`, and **Python 3.12 and 3.15 from python.org** (the macOS installers put them in `/Library/Frameworks/Python.framework`). On this runner the workflows skip `actions/setup-python`, whose macOS builds need `sudo` and `/Users/runner`. Instead they make a fresh virtual environment from the python.org copy in the job's temporary folder, which the cleanup hook empties.
3. **Keep the home network closed to that user with pf.** Use an anchor that drops outgoing TCP and UDP from that user's UID to 10.0.0.0/8, 172.16.0.0/12, 192.168.0.0/16, 169.254.0.0/16 and 100.64.0.0/10, plus fc00::/7 and fe80::/10 for IPv6. Load the anchor from `/etc/pf.conf` and enable pf at boot with a LaunchDaemon. Then check, and check again after a restart:
   - as the runner user, `curl https://api.github.com/zen` **works**;
   - as the runner user, requests to the router and to the album's address **fail**;
   - as your own user, the same requests still work.
4. **Register the runner** as that user from GitHub → Settings → Actions → Runners → New self-hosted runner. Check the SHA-256 shown on the page. Pass `--labels ourdays-home`. Type the registration token yourself at the prompt; never put it on the command line or in a file.
5. **Start it without signing in.** `svc.sh` on macOS needs a signed-in user, so use a LaunchDaemon with `UserName` set to the runner user, running `run.sh` with `RunAtLoad` and `KeepAlive`.
6. **Clean up after each job.** Point `ACTIONS_RUNNER_HOOK_JOB_COMPLETED` in the runner's `.env` to a script that empties `$RUNNER_TEMP` and removes any album or service folders the tests left in the runner user's home. Add Homebrew's `bin` folder to `PATH` in the same file.
7. Keep the Mac awake: `pmset -a sleep 0 disksleep 0` and `pmset -a autorestart 1`.

## Switch it on and off

The workflows read the repository variable `MAC_RUNNER`, set under GitHub → Settings → Secrets and variables → Actions → Variables.

| Value | Effect |
|---|---|
| `home` | The moved jobs from this repository's own branches wait for a runner with the label `ourdays-home`. |
| unset or anything else | Everything runs on GitHub's machines. |

If the Mac is switched off while `MAC_RUNNER` is `home`, the moved jobs wait for it. Unset the variable to fall back. Check names stay the same either way, so required checks are not affected.
