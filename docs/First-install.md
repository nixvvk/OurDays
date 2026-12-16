# First installation rehearsal

Start from an empty account with no prior copy of Our Days. Use only a fictional album. A maintainer can run the scripted checks. A separate person should try the guide on their own before a family uses real photos.

## Automated checks

The clean installation workflow uses fresh macOS and Linux runners. It creates a new Python environment with the commands in [SETUP.md](../album/SETUP.md) and runs the following from the repository root.

```sh
album/.venv/bin/python scripts/rehearse-install.py
```

The check opens the temporary demo, checks nine routes, starts a separate empty album using the example configuration, creates a temporary administrator, restarts that album and verifies login. It uses two private folders on loopback and removes them when done. It exercises the noninteractive command for account creation. The workflow also runs the one-command demo check when that script is available.

## Independent walkthrough

1. Open the public site, find setup, and follow the agent guide or manual steps with the made-up family. Note any unexplained term, prerequisite, setting or missing link. Stop if a step expects a real photo or secret.
2. Open the demo, browse the trip, open the administrator inbox and the TV page. Verify a keyboard can start a slideshow and return. Stop the demo.
3. Follow the persistent setup with the sample configuration and a fresh private folder. Use a throwaway password in the local terminal. Check that the album starts empty. Open it from a second device on a trusted network. Use loopback or trusted HTTPS for sign-in.
4. Add a few fictional pictures. Stop the album and restart with the same options. Confirm the same events, account and edits. Identify the backup location and explain how to restore a separate copy before attempting a real import.
5. Record only the platform and versions, guide section, result and unclear steps. Keep paths, login details, addresses and screenshots private. Repeat with a fresh account after fixing the guide.

Hosted runners cannot test a home router, operating system permission prompts or whether the instructions make sense to a new reader. Keep those results separate from the automated run.

For the full end-to-end rehearsal covering imports, Google Takeout preview, Training rounds, degraded/interrupted modes and the household owner's fresh-start test script, see [Fresh-agent rehearsal and owner test script](guides/rehearsal-and-test.md).
