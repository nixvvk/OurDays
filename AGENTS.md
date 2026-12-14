# Working with Our Days

## When a family asks you to install or run the product

Start with [the setup playbook](docs/Agent-setup.md). It covers a disposable demo, the persistent home album, import apps, a private Samsung build, checks, recovery and handoff. Follow the sections the family requested. A setup request alone does not grant permission to import a library, publish photos, process faces, open a public port, interrupt a TV or replace an existing installation.

- Inspect the existing installation and checkout first. Reuse an existing server and data directory when appropriate. Keep the product website separate from the household's album.
- Let the owner handle private prompts on their own device. Keep passwords, tokens, certificates, device IDs, photos, people labels, home locations, biometric data and signed app packages out of chats, git, issues and public logs. Never ask for a real-library screenshot.
- Use the repository's `album/home_album.py` for a new home installation. Do not run legacy host provisioning scripts. For an existing managed server follow that host's documented deployment and rollback procedure.
- Check only the origin the household selected. From the repository root, `python3 scripts/check-install.py ORIGIN` reports readiness without displaying family information. Report what you tested and any unverified device steps.

## When changing the project

Read [the Preview 3 release checklist](docs/Preview-3.md). The feature freeze applies until the Preview 3 tag. Keep branches on a separate fictional test instance. The family installation follows reviewed main only, after the owner approves an update.

Read [album/AGENTS.md](album/AGENTS.md) before touching the album or TV. Its review, privacy, testing, change-record and localization rules apply there. Keep examples and test fixtures fictional. A guide should work for a new household from a clean checkout, without relying on the maintainer's machine, SSH aliases or domain.
