# Contributing to Our Days

Our Days is a family album that people run at home, with their own photos in it. That makes two things stricter here than in most projects: privacy and review.

1. **Read the rules first.** [AGENTS.md](AGENTS.md) holds the working rules for people and AI agents alike. For the album and the TV view, read [album/AGENTS.md](album/AGENTS.md) too.
2. **Made-up data only.** No real photos, names, places, addresses, server names, library files or logs: not in code, tests, screenshots, commit messages, pull request text or issues. Use the fictional family the repository ships with. Everything pushed here is public at once.
3. **Work on a branch or a fork and open a pull request.** Say what changed and why, what you checked and what you did not. Keep it to one thing.
4. **Every pull request is reviewed before it is merged**, and the owner approves each merge. See "Review and merging" in [AGENTS.md](AGENTS.md) for what the review covers. Reviews come in rounds, so a ready pull request can wait a little.
5. **Try changes on the fictional demo**, never on a family's own album: `python3 scripts/try-demo.py`.
6. **Keep the documentation true.** A change in behavior updates its page in [docs](docs/README.md) in the same pull request. `main` keeps being built; releases wait for the maintainer: see [the release checklist](docs/Preview-3.md).
7. **Security or privacy problems** do not belong in a public issue. See [SECURITY.md](SECURITY.md).
