---
title: "Preview 6 plan: import contract for people of the album"
summary: The planned additions to the import contract, so that a computer sends for one person and the album keeps up to which day this person's library is complete. Nothing is built.
type: reference
audience: [developer, agent]
sources: [album/IMPORT.md, album/hosting/uploads.py, album/hosting/import_queue.py, album/hosting/shared_edits.py, Fixtures/LastImport.json]
verified: 5413db4f
---

# Preview 6 plan: import contract for people of the album

**Planned, nothing is built.** [album/IMPORT.md](../../album/IMPORT.md) describes what the album does now. The reasons and the owner's decisions are in [issue 630](https://github.com/nixvvk/OurDays/issues/630).

An administrator makes a code for Anna. She enters it once in the import app. From then on this computer sends for Anna, and the album keeps up to which day her library is complete. On a new computer the app goes on from there.

## What stays the same

- The contract number stays **2**. An app that sees no `people` in `GET /api/import/info` behaves as today.
- Everybody at home may send without a code, in old and new albums. Such an import has at most the label `sender`, as now. A label never reads or changes the days of a person.
- The apps of Preview 4.4 and 5 ignore fields they do not know, and send no key. Nothing changes for them.
- What the album already has is still decided by `known`, by bytes and by pixels. A day is only a proposal where to begin, never a proof.
- Excluded people are never mentioned to the album.

## Words used here

- **Code**: 12 digits, valid for 7 days and for one computer. Only digits, so that every keyboard has them.
- **Key**: 32 random bytes that the app makes for itself, sent as 43 characters of base64url.
- **Connection**: one computer that sends for one person.
- **Library**: the pair `source` and `library` that every batch names today.

## 1. When it is offered

`GET /api/import/info` has `"people": 1` only when the album has an administrator and the key can travel safely:

- over HTTPS, or
- from this same computer: the caller and the address are both loopback, and no proxy is in between. In Docker the album does not see that the caller is on the same computer, so there it needs HTTPS.

The app checks this too. It sends a code or a key only to an `https` address that it trusts or to `127.0.0.1`, and only after `info` showed the `albumId` that the key belongs to. It never falls back to HTTP.

How a home album gets HTTPS without work for the family is an open decision in issue 630. This page fits every answer.

## 2. Connect a computer

`POST /api/import/connect`

```json
{"albumId": "…", "generation": 3, "code": "123456789012", "key": "<43 characters>", "app": "mac"}
```

`201 {"connection": "<32 hex digits>", "member": "anna"}`

- `app` is `mac`, `windows` or `phone`. The administrator sees it beside the date, so that two computers can be told apart. The app sends no computer name.
- The app saves its key **before** it sends the request. The same code with the same key gives the same answer again with `200`, so a lost answer does no harm.
- A code that was used with another key, has expired, was replaced or never existed gets one and the same answer: `403` with `"code": "code"`.
- After five wrong codes the album takes none for 15 minutes: `429`. This counts for the whole album, not for each caller.
- Another `albumId` or `generation`: `409`. The app reads `info` again.

## 3. Send with a key

The header `Authorization: Bearer <key>` goes with every call under `/api/import/` and `/api/uploads/`, except `info` and `connect`.

- The album takes the sender from the key. A `sender` in the request is ignored.
- The batch keeps the connection beside the member. The answer to the app does not contain either, as today.
- The key gives no other right: no hidden photos, no settings, no `/api/admin/`.

| Answer | When | What the app does |
|---|---|---|
| `401`, `"code": "key"` | The key is unknown or was taken back, or the person is no longer in the album's list | Stops, says so and forgets the key. It never goes on without a name by itself. The person can choose that |
| `403`, `"code": "waiting"` | The album was restored, and no administrator has confirmed this computer yet | Stops, says so and keeps the key |

Only `Bearer` counts. Another kind of `Authorization`, for example from a proxy with a password of its own, is ignored. Without the header everything works as today. A run that began with a key goes on with it after a restart of the app.

## 4. The days of a person

### Read: `GET /api/import/history`

Only with a key, only for its own person:

```json
{"member": "anna", "libraries": [
  {"source": "apple-photos", "library": "8E1C6A0C-…",
   "photos": {"from": null, "to": "2026-12-01"}, "videos": null,
   "members": ["anna", "leo"], "minimum": 1,
   "last": {"at": "2026-12-01T18:20:00Z", "added": 37, "already": 2, "waiting": 1, "failed": 0}}]}
```

- `to` is the last day that arrived completely. `from` is the first day without a gap before it; `null` means from the beginning. `photos` or `videos` is `null` when nothing is known.
- `members` and `minimum` say for whom the photos were chosen. If the person now includes somebody who is not in the list, older photos of that person are missing, and the app suggests **Everything**.
- A library that another one has taken over (see `continues`) is left out.

### Write: `POST /api/import/history`

After an import, also when there was nothing new to send:

```json
{"albumId": "…", "generation": 3, "source": "apple-photos", "library": "5B7D…",
 "run": "<32 hex digits>", "start": "2026-11-01", "reach": "2026-12-23",
 "photos": true, "videos": false, "members": ["anna", "leo"], "minimum": 1,
 "continues": {"source": "apple-photos", "library": "8E1C6A0C-…"}}
```

`200` with the entry of this library as in the read, or `202` while the run is still being checked.

- **`start` and `reach`** are the first and the last day of this import, as in `Fixtures/LastImport.json`. `start: null` means from the beginning. Without a known last day the app leaves out the whole call.
- **`photos` and `videos`** say which of the two the app looked for and handed over without leaving anything out: nothing stopped, nothing failed to export, nothing only in iCloud.
- **`run`** is left out when nothing was sent. With a run, the album waits until all its files are checked. If one of them failed, the day does not move. The app can be closed long before that.
- **The album moves the day,** not the app, with the rules of the shared table: never backwards, and never over a gap.
- **`continues`** is sent when the person said on a new computer that this is the same library. The album copies the days of the old entry to the new one before it applies this import. It works only for a library of the same person and the same source.
- A `reach` later than tomorrow is refused with `400`: a wrong clock must not hide photos.
- The same run sent again changes nothing.

### A new computer

1. The app has no history of its own for this album. It reads the history and looks for libraries of the same `source`.
2. One is there: "Your Apple Photos are in the album up to 1 December. Is this the same library?" With several, the person chooses one or none.
3. **Yes:** the import begins 30 days before `to`, and the app sends `continues`. Those 30 days are not a gap.
4. **No, this is another library:** the app begins as with a first import and sends no `continues`. The first library keeps its day.
5. For `photos` and `videos` together the earlier day counts, as today.

An app that has a history of its own uses that and only reports to the album.

## 5. For administrators

All of these need a signed-in administrator.

| Route | What it does |
|---|---|
| `GET /api/admin/import/people` | For each person: connections (`id`, `app`, `created`, `used`, `state`), whether a code is waiting and until when, and the libraries as in section 4. Also how many finished imports came without a connected computer |
| `POST /api/admin/import/people/code` `{"member"}` | A new code: `{"code", "until"}`. It is shown this once. It ends an unused code of the same person. Only for a member of kind `person` |
| `POST /api/admin/import/people/code/cancel` `{"member"}` | Ends the unused code |
| `POST /api/admin/import/people/disconnect` `{"connection"}` | Ends a key at once. Photos and days stay |
| `POST /api/admin/import/people/confirm` `{"connections"}` | After a restore: these computers may go on |

The activity log says who made a code, which person was connected and who disconnected a computer. It never holds a code or a key.

When the album cannot offer `people`, the page says why instead of showing a code that would not work.

## 6. What the album stores

New tables in the album's database, so photos and days go back together in a restore:

| Table | Holds |
|---|---|
| `import_code` | Member, a slow hash of the code (as for passwords), its end, wrong tries |
| `import_connection` | Id, member, SHA-256 of the key, app, created, last used, state |
| `import_days` | Member, source, library, the days, `members`, `minimum`, the last import, and the library that took over |

- **After a restore** all codes are gone and all connections wait for an administrator. Otherwise a computer that was disconnected after the backup would be connected again.
- **A member who is removed** from the album's list loses connections, codes and days. When two members are merged, everything goes to the one who stays.
- The app keeps the key in the Mac Keychain, or protected for the Windows user. It never writes it into its history file or a log.

## 7. Old and new together

| App | Album | What happens |
|---|---|---|
| Preview 4.4 or 5 | Preview 6 | As today. The import counts as "without a connected computer" |
| Preview 6 | Older | No `people`, so no code is offered and no key is sent |
| Preview 6 without a code | Preview 6 | As today, with the optional label |
| Preview 6 with a key | Preview 6 over plain HTTP | The app sends no key and says why. The person can send without a name |
| Preview 6 with a key | Another album at the same address | `albumId` differs, so no key is sent |

## 8. Shared cases for the tests

`Fixtures/LastImport.json` gets a third reader, the album, and a new part `computers`:

1. Yes, the same library: the start is 30 days before `to`, and afterwards the new library has the later day.
2. No, another library: a first import, and the first library keeps its day.
3. The same person with another source: no question.
4. Another person with the same library id: neither sees the other's day.
5. A run with one failed file: the day stays.
6. A run that is still being checked: the day moves only at its end.
7. Nothing new to send: the day moves without a run.
8. A start after the kept day: the day stays.
9. A person included now who was not included before: the app suggests **Everything**.
10. A restore from an older backup: the older day counts again, and the computer waits for an administrator.

## 9. Not in this contract

- The invitation page, the QR code and the offer "37 new photos". They need no other routes for the key and the days.
- A switch "only with an invitation". It has to cover the upload page and the upload helper too.
- E-mail. The owner decided against it for Preview 6.

## Open points for the review

1. **The safe way for the key**: a second encrypted port, or only albums that have HTTPS already (issue 630).
2. **A failed file holds the day.** This follows the rule of the apps. A file that the album can never use is `refused` at the next import and then holds nothing.
3. **Days of a removed person are deleted.** If the person is added again, the next import starts from the beginning.
