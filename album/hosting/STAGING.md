# A separate test album

Try a branch here before it reaches a family. Only a reviewed main revision approved by the owner goes to the household album. A staging branch can execute code. A second port by itself does not protect a family. Use a disposable VM or a dedicated account with no access to production, its keys, credentials, mounts, disks or the LAN.

## Provision once with the host administrator

On Linux create a separate unprivileged service account `ourdays-demo` with no other groups, login secrets or sudo access. Use an isolated host if you cannot enforce this separation. Have an administrator place a **clean export** of the selected public commit in `/opt/ourdays-demo/review`, read-only to the service. In `/opt/ourdays-demo/venv` install only the [setup dependencies](../SETUP.md) for the corresponding Python. Keep private settings and git credentials off this account.

Example systemd unit for a host with filesystem and IP restrictions enabled. Review paths with the administrator. Deny every production and backup mount, including nonstandard ones. Verify the unit with `systemd-analyze verify` and test isolation with dummy files before running a branch. If the machine cannot enforce these controls, use a VM.

```ini
[Unit]
Description=Our Days fictional test album

[Service]
User=ourdays-demo
Group=ourdays-demo
WorkingDirectory=/opt/ourdays-demo/review
RuntimeDirectory=ourdays-demo
RuntimeDirectoryMode=0700
UMask=0077
ExecStart=/opt/ourdays-demo/venv/bin/python -I -B scripts/stage-album.py --state /run/ourdays-demo --port 8871
NoNewPrivileges=yes
PrivateTmp=yes
PrivateDevices=yes
ProtectHome=yes
ProtectSystem=strict
ProtectKernelTunables=yes
ProtectKernelModules=yes
ProtectControlGroups=yes
RestrictSUIDSGID=yes
CapabilityBoundingSet=
RestrictAddressFamilies=AF_INET
IPAddressDeny=any
IPAddressAllow=localhost
InaccessiblePaths=-/srv -/mnt -/media -/var/lib -/var/backups
MemoryMax=1G
CPUQuota=100%
```

The staging service has no automatic start at boot. Start only for a test. Keep it on loopback. Block connections from it to other local services, including the household album, using the administrator's network isolation controls. IPAddressAllow alone allows other loopback ports. Do not run staging on a shared server until the administrator has verified these restrictions. Never allow the test account to replace the service definition or deployment tooling.

## Try a revision

1. Stop **only** the test service, change the read-only export to the intended reviewed test revision and start the test service. Keep the prior export for rollback. The process creates a new temporary demo inside its empty private state folder. A restart resets the demo. No real library or client settings belong here.
2. On the host run `python3 scripts/check-install.py http://127.0.0.1:8871` from the test checkout. Check that the port is bound only on loopback, the page has fictional years and the signed-out admin endpoint is configured. The short-lived login stays in the private state directory's `demo-login` file. No password goes to the journal. Keep it out of chat.
3. For a remote test, use an existing authorized SSH connection from a trusted computer, e.g. `ssh -N -L 127.0.0.1:8871:127.0.0.1:8871 TEST_HOST`. Open the loopback address there. Verify the album, admin, upload and TV pages using only synthetic data. Leave DNS, production routing, the TV and real importers alone.
4. Stop the test service and close the tunnel. Verify the test port closed and the private temporary data disappeared. If startup refused a nonempty directory, inspect it privately rather than deleting anything automatically.

For a local rehearsal on macOS or Linux, from a clean checkout run `album/.venv/bin/python scripts/stage-album.py --state "$(cd "$(mktemp -d)" && pwd -P)"` and use the checker above in another terminal. Use Ctrl+C to stop. This tests the process, not the host's network controls.
