# Working with Our Days

## When a family asks you to install or run the product

Start with [the setup playbook](docs/Agent-setup.md). It covers a disposable demo, the persistent home album, import apps, a private Samsung build, checks, recovery and handoff. Follow the sections the family requested. A setup request alone does not grant permission to import a library, publish photos, process faces, open a public port, interrupt a TV or replace an existing installation.

- Inspect the existing installation and checkout first. Reuse an existing server and data directory when appropriate. Keep the product website separate from the household's album.
- Let the owner handle private prompts on their own device. Keep passwords, tokens, certificates, device IDs, photos, people labels, home locations, biometric data and signed app packages out of chats, git, issues and public logs. Never ask for a real-library screenshot.
- Use `scripts/album-service.py install` (automatic startup) or `album/home_album.py` (manual terminal run) for a new home installation. Do not run legacy host provisioning scripts. For an existing album run behind a custom web server or reverse proxy (see [`album/hosting/README.md`](album/hosting/README.md)), follow that host's own deployment and rollback procedure.
- Check only the origin the household selected. From the repository root, `python3 scripts/check-install.py ORIGIN` reports readiness without displaying family information. Report what you tested and any unverified device steps.

## When changing the project

Read [the Preview 3 release checklist](docs/Preview-3.md). There is no feature freeze: `main` keeps being built. Nothing is tagged, released or given to another family until the maintainer has tested `main` and gives the green light. Keep branches on a separate fictional test instance. The family installation follows reviewed main only, after the owner approves an update.

Find the part you are changing in [the documentation](docs/README.md): each page names the code it describes, and `python3 scripts/check-docs.py --for <file>` lists the pages for a file. A change in behavior updates its page in the same pull request. Run `python3 scripts/check-docs.py --write` before you push.

Keep source files small enough to read whole: at most 1,000 lines and 64 KB. Put new work into a file of its own. The larger files in `scripts/size-limits.txt` may be fixed, not extended; `python3 scripts/check-size.py` checks this. Do not join lines to fit, and do not raise a limit without the reviewer.

Read [album/AGENTS.md](album/AGENTS.md) before touching the album or TV. Its review, privacy, testing, change-record and localization rules apply there. Keep examples and test fixtures fictional. A guide should work for a new household from a clean checkout, without relying on the maintainer's machine, SSH aliases or domain.

## Review and merging

These rules apply to everyone who changes this repository: the owner, collaborators and AI agents.

1. Nothing goes to `main` or `gh-pages` directly. Every change is a pull request from a branch or a fork. A draft is not merged.
2. Every pull request is reviewed by Claude, the reviewing agent the owner works with, before it is merged. Claude is the main approver and the only one who merges. Nobody else reviews or merges their own pull request. A change written by Claude needs no second reviewer. It passes the same full run, checks and search for real family data, and its closing note says that nobody else reviewed it. A change to these rules waits for the owner's yes.
3. Mark a pull request ready when it is ready. The owner passes ready pull requests to the reviewer, so reviews come in rounds and not at once.
4. The reviewer reads the whole change, runs the full suite locally on a Mac against the exact combined result with `main` and the other pull requests waiting to merge, and searches files, commit messages and pull request text for real family data. Sign-in, anything that serves, hides, deletes or sends photos, upload checks, installers, workflows and these rules get a line-by-line read.
5. The review ends with a note on the pull request: the verdict, what was checked, what was not, and any follow-up. Fix findings on the same branch. A branch that changes after its review is reviewed again.
6. A passed review merges nothing by itself. The owner says yes to each merge. For Preview 5 the owner has given that yes in advance: the reviewer merges once the review, the full local Mac run, the checks and the search for real family data have all passed. A tag, a release, a website change and an update of a family's installation still need the owner's own word each time. Each pull request is merged as one commit. When that commit is made by hand on top of `main`, GitHub shows the pull request as closed and the closing note names the commit.
7. All applicable pull request checks must pass on the latest commit. Rerun any cancelled or skipped pull request check. A Markdown-only pull request has no scheduled checks. Record the local Mac result in the closing note for every merge. Read each job on `main`, even if the run still shows as queued. The next merge requires passing Linux and Windows jobs on `main` and a passing full local Mac run on the exact combined result. Only the hosted Mac jobs on `main` may still be pending. After a merge that changed only Markdown files, the next merge does not wait for the jobs on `main`: it needs the documentation check and the full local Mac run on the exact combined result, both passing. The jobs that ran before that merge must have passed. For a merge, count a cancelled Mac job on `main` as pending only if it ran zero steps, GitHub reports “not acquired by Runner” and the same checks passed locally on that exact commit. This exception never applies to a pull request or a job that ran and failed. Any failure, including a later Mac failure, pauses all merges except an owner-approved repair for that failure. Before a tag, every applicable job must run and pass on the exact commit.
8. One pull request does one thing and stays small enough to read. Say what changed and why, what you checked and what you did not.
9. Everything pushed here is public at once, a branch included. Search what you push before you push it, and use a GitHub no-reply address for your commits unless you want your own address public.
10. Changing these rules is itself a pull request under these rules.

## Change record

Put a proposed `Change record:` sentence in the pull request description. For changes recorded in `album/CHANGELOG.md`, the reviewer adds the line at merge. Leave that file to the reviewer so independent branches can be reviewed together.
