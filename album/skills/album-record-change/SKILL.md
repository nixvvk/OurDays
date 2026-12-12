---
name: album-record-change
description: Write the required record of a change to the family album: a CHANGELOG.md entry for code, frontend, translation, settings or server changes, or a CONTENT-LOG.md entry for uploads and reorganization done by an agent. Use at the end of any session that changed the site or its content.
---

# Recording what changed and why

Nothing about a family's album changes without a record. The record must let someone a year from now understand what happened and why, without the chat history.

## Which file

- Changed code, pages, styles, translations, settings, build scripts, docs, or the server setup: **`CHANGELOG.md`**, in the same commit as the change.
- Changed what is in the album (uploaded, merged, moved, retagged, removed) as an agent: **`CONTENT-LOG.md`**, at the end of the session.
- Both happened: both files.

`CONTENT-LOG.md` names a family's events, so it is that family's own file: keep it with the family's settings, in a private place. It never goes into a public repository.

## CHANGELOG.md entry

Newest first, under the file's heading:

```markdown
## YYYY-MM-DD — Short title of the change
- **What:** what is different now, in plain words, with the main files.
- **Why:** the problem or request that led to it.
- **Requested by:** name. **Done by:** person or agent, and on whose device.
- **Deployed:** yes with date / not yet / not applicable.
```

"Why" is the part people skip and the part that matters. "Fix bug" is not a why. "HDR photos from recent iPhones were rejected as animations, so one family member's uploads failed" is.

When a change is deployed later, edit its **Deployed** line in the commit that follows the deploy.

## CONTENT-LOG.md entry

```markdown
## YYYY-MM-DD — Whose photos or what was reorganized
- **Session by:** agent and person it worked for.
- **Uploaded:** N files reviewed, N published, N exact duplicates skipped.
- **Held back:** N total: `document` N, `screen-junk` N, `explicit` N, ... (category codes from the screening skill).
- **Series compacted:** N frames in series, N kept.
- **Events:** created "Title" (N photos); extended "Title" (+N); merged "A" into "B"; renamed "Old" to "New".
- **Open questions:** what is waiting for a person's decision.
```

Allowed: dates, counts, event titles, member IDs, photo IDs. Not allowed: photos, what a photo shows, document text, anything about a held photo beyond its category.

## Committing

1. Work on a branch (`<your-name>/<short-description>`), never directly on `main` unless you are the maintainer.
2. `git status`: only text and code files may be listed. A photo or database in the list means stop.
3. Commit message: first line says what changed, body says why.
4. Push and open a pull request for the maintainer. Do not merge or deploy it yourself unless you are the maintainer.

A content-log entry goes into the family's own private log, never into a public repository.
