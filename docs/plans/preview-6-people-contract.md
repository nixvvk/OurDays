---
title: "Preview 6 plan: import contract for people of the album"
summary: The Preview 6 additions to the import contract, so that a computer sends for one person, the album keeps up to which day this person's library is complete, and a Mac can ask whether photos without names show the family.
type: reference
audience: [developer, agent]
sources: [album/IMPORT.md, album/hosting/uploads.py, album/hosting/import_queue.py, album/hosting/shared_edits.py, Fixtures/LastImport.json]
verified: 8aacec4d
---

# Preview 6 plan: import contract for people of the album

**Built for Preview 6.** The encrypted port (section 1), `connect` (section 2), the key (section 3), the days of a person's libraries (section 4), the codes and computers page (section 5), `people` in `info`, the Mac and Windows screens, and the Mac small-copy search (section 10) are in place. See [Connect a computer](../guides/connect-a-computer.md) for the family guide, [album/IMPORT.md](../../album/IMPORT.md) for the import contract, and [issue 630](https://github.com/nixvvk/OurDays/issues/630) for the design decisions.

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

## 1. The encrypted port

Codes and keys never travel over plain HTTP. An album at home gets a second port for them, which only the apps use. Browsers and TVs keep the address they have, and nobody changes the trust settings of a device.

- **It opens with the first code** that an administrator makes, and only then. It opens again at each start while there is a code or a connection. Without them it stays closed.
- **It stays at home.** It listens on the same address as the album and answers only callers from the home network, with the same checks.
- **It answers only `/api/import/` and `/api/uploads/`:** no pages, no photos, no `/api/admin/`.
- **Its certificate is the album's own.** The album makes it once, without `openssl`, for 20 years. It is a file of its own beside the database, readable only for the album. It is not the certificate of `--https`.
- **The app compares the fingerprint,** SHA-256 of the whole certificate, and nothing else: no name, no date, no trust list. So the connection goes on when the album gets another home address.

`GET /api/import/info` says how to reach it, on every port of the album:

| `info` has | The app uses |
|---|---|
| `"people": 1, "secure": {"port": 8780}` | This port, at the IPv4 address where it reached the album |
| `"people": 1` alone | The same address. Only over `https` with a certificate that the computer trusts already, or on `127.0.0.1` |
| no `people` | No code and no key |

- `people` is there only when the album has an administrator, and with an encrypted port only while this port is open. Before the first code there is nothing to connect with. `8780` is the first choice. If it is taken, the album keeps another free port.
- `info` over plain HTTP can be forged, so the app believes nothing from it but where to try. A wrong port only ends in an error.
- The app remembers the addresses where it reached the album of a connection. If the answer there has another `albumId`, or none, it sends nothing at all, also not without a key. Otherwise somebody in the home network could ask for the photos in plain HTTP under another name. For a real new album at the old address, the person enters a new code or decides to send without a name.
- The app never sends a code, a proof or a key over plain HTTP to another computer, and it never falls back to it.
- In Docker the port needs a line of its own in `compose.yaml`. The file that comes with Preview 6 has it from the start. An update with `git pull` brings it. Only a family with a file of its own adds it by hand. Until it is there, the page for administrators says so instead of showing a code.
- A connection that was made with a fingerprint stays with it. If `secure` is missing from `info` later, the app does not try another way.

## 2. Connect a computer

The person types only the code. It is too short to hold a fingerprint, so both sides prove that they know the code and mean the same certificate. A computer in between that shows a certificate of its own gets no code, no key and no right answer.

`POST /api/import/connect`

```json
{"albumId": "…", "generation": 3, "keyHash": "<64 hex digits>", "proof": "<64 hex digits>", "app": "mac", "name": "Anna's Mac"}
```

`201 {"connection": "<32 hex digits>", "member": "anna", "proof": "<64 hex digits>"}`

| Value | How it is made |
|---|---|
| `keyHash` | SHA-256 of the key as it is sent later, in text form. The key itself is not in this request |
| `secret` | PBKDF2 with HMAC-SHA-256, 600,000 rounds, 32 bytes. Password: the 12 digits. Salt: `ourdays-connect-1`, `albumId` and the fingerprint that the app **saw**, in lower-case hex digits, joined by line ends. Without the encrypted port the fingerprint is empty. It is never sent |
| `proof` of the app | HMAC-SHA-256 with `secret` over `app`, `keyHash` |
| `proof` of the album | HMAC-SHA-256 with `secret` over `album`, `keyHash`, `connection`, `member` |

- The parts of a proof are joined by line ends, too.
- **The app keeps the fingerprint only after the album's proof is right.** Otherwise it forgets the key and says that this was not the album, or that the code is wrong.
- The album keeps `secret` instead of the code, for its own fingerprint. The code itself is shown once and not kept.
- `app` is `mac`, `windows` or `phone`. The administrator sees it beside the date.
- `name` is the computer's name, so that two computers of one person can be told apart. It goes only into this request, over the way of section 1. At most 60 characters, counted as Unicode code points, without control characters, line ends and marks that turn the direction of text. It may be empty. The app takes out what is not allowed, and the album refuses it with `400`. Only administrators see the name: it is in no log and in no answer to an app. The app says in one line that it sends the name, and does not ask. The proofs do not cover it, because it gives no right.
- The app saves its key **before** it sends the request. The same code with the same `keyHash` gives the same answer again with `200`, so a lost answer does no harm.
- A code that was used with another key, has expired, was replaced or never existed, and a proof for another certificate, all get one and the same answer: `403` with `"code": "code"`.
- After five wrong codes the album takes none for 15 minutes: `429`. This counts for the whole album, not for each caller.
- Another `albumId` or `generation`: `409`. The app reads `info` again.
- Over plain HTTP an album with an encrypted port answers `403` with `"code": "encrypted"`.
- When a family later gives the album HTTPS of its own, the encrypted port stays closed. The computers connected before cannot reach it then. The page for administrators shows each as "needs a new code".

## 3. Send with a key

The header `Authorization: Bearer <key>` goes with every call under `/api/import/` and `/api/uploads/`, except `info` and `connect`, and only over the way of section 1. The app checks the fingerprint on every connection before it sends anything. If it differs, the app stops, keeps the key and asks for a new code: this is another computer, or the album was restored on a new one.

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
- A library that another one has taken over (see `continues`) is left out, until the old computer sends from it again.
- After a restore that came without some videos, `videos` is `null` until they are back. Otherwise nobody would look for them again.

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
- **`run`** is left out when nothing was sent. With a run, the album waits until the app has said how many files belong to it (`seal`) and all of them are checked. If a photo failed, the day of the photos does not move, and the same for the videos. Every batch of the run must have come with a key of this person and from this library, otherwise `400`. A file that the album can never use is `refused` at the next import and then holds nothing. The app can be closed long before that.
- **The album moves the day,** not the app, with the rules of the shared table: never backwards, and never over a gap.
- **`continues`** is sent when the person said on a new computer that this is the same library. The album copies the days of the old entry to the new one before it applies this import. It works only for a library of the same person and the same source, otherwise `404`. The old days go over at once, also when the run is still being checked. When both entries have days with a gap between them, the earlier ones count.
- A `reach` later than tomorrow is refused with `400`: a wrong clock must not hide photos.
- The same run sent again changes nothing.
- When a later import is checked before an earlier one of the same library and only the earlier one can close a gap, it waits for it.
- `members` in the kept entry are those for whom the whole range is complete. An import of the last days cannot add a person to the years before, and an import of old years cannot add one to the years after.
- When a `start` lies after `reach`, or after the kept day, the day stays.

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
| `GET /api/admin/import/people` | For each person: connections (`id`, `app`, `name`, `created`, `used`, `state`), whether a code is waiting and until when, and the libraries as in section 4. Also how many finished imports came without a connected computer |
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
| `import_code` | Member, `secret` of section 2, its end, wrong tries |
| `import_connection` | Id, member, SHA-256 of the key, app, the computer's name, fingerprint, created, last used |
| `import_days` | Member, source, library, the days, `members`, `minimum`, the last import, and the library that took over |

- **After a restore** all codes are gone and all connections wait for an administrator. Otherwise a computer that was disconnected after the backup would be connected again.
- **A member who is removed** from the album's list loses connections, codes and days. If the person is added again, the next import starts from the beginning. When two members are merged, computers and days go to the one who stays, and an unused code ends. The album knows it by the names: all names of the removed person went to one other person.
- **The certificate and its key are not in a backup.** A backup is restored only into an empty folder, so a restored album makes new ones, also on the same computer, and each app needs a new code. The connections made for the old certificate give no right any more. They stay in the administrator's list as "needs a new code". The line goes when the computer with the same name connects again, or when an administrator removes it. In an album with HTTPS of its own the connections wait for an administrator.
- The app keeps the key and the album's fingerprint in the Mac Keychain, or protected for the Windows user. It never writes it into its history file or a log.

## 7. Old and new together

| App | Album | What happens |
|---|---|---|
| Preview 4.4 or 5 | Preview 6 | As today. The import counts as "without a connected computer" |
| Preview 6 | Older | No `people`, so no code is offered and no key is sent |
| Preview 6 without a code | Preview 6 | As today, with the optional label |
| Preview 6 with a key | Preview 6 whose encrypted port does not answer | The app sends no key and says why. The person can send without a name |
| Preview 6 with a key | Another album at the same address | `albumId` differs, so nothing is sent until the person enters a new code or decides to send without a name |

## 8. Shared cases for the tests

`Fixtures/LastImport.json` has the album as its third reader. Its part `computers` has the cases 1, 2, 3, 5, 7 and 9 for the apps and the album, and more about two kinds of files and several libraries. The Windows app reads it with its own connection. The album has tests of its own for the others:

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

A second file, `Fixtures/ImportConnect.json`, holds invented codes, keys and fingerprints with their `secret` and both proofs. The album and both apps read it. One case has a computer in between: the app saw another fingerprint, and neither side accepts the other. `names` shows what an app sends for a computer's name, and `refusedNames` what the album refuses.

`Fixtures/ImportPreview5.json` holds what the real engine of Preview 5 sends without a code, and the form of the answers it got. The album of today has to answer the same.

A stopped port says nothing about the reason. When an administrator removes the last computer, the port closes, so its app cannot learn that its key was taken back. It says that the album does not answer over the encrypted connection, and that a new code may be needed.

## 9. Not in this contract

- The invitation page, the QR code and the offer "37 new photos". They need no other routes for the key and the days.
- A switch "only with an invitation". It has to cover the upload page and the upload helper too.
- E-mail. The owner decided against it for Preview 6.

## 10. Ask about photos without names

A photo without a name is not sent today. With this question the app shows the album a small copy first, and sends only photos that show the family. The reasons are in [issue 629](https://github.com/nixvvk/OurDays/issues/629). The answer is no name: the photo is then sent like every other one, and every check still follows.

**Only with a key,** over the way of section 1. Without one the answer is `401`, `"code": "key"`.

### What the album can do now: `GET /api/import/look`

`{"members": ["anna", "leo"], "left": 9992, "rule": 3}`

- `members` are the people the album can find: those with names from at least 10 different occasions. It is empty while there is nobody, without a face reader, and after a restore until the Forgets are applied again.
- The app offers the question only when somebody this import is for is in the list. Otherwise it says: "Later the album can look for your family in photos without names. It needs more photos with names first."
- The app keeps the list beside its answers. When somebody new is in it, old answers `unsure` and `no` are worth another question.
- `left` is the number of copies that this computer may still ask about today.
- `rule` changes when the album is `unsure` for other reasons than before. The app then asks once more about photos with the old answer `unsure`. An album without the field counts as one more rule.

### Ask: `POST /api/import/look`

The body has the type `application/octet-stream`. It is one line of JSON that ends with a line feed, at most 16 KB, and then the copies one after the other:

```json
{"albumId": "…", "generation": 3, "members": ["anna", "leo"], "keepOut": ["ben"], "minimum": 1,
 "pictures": [{"bytes": 312044, "date": "2024-05-03", "guess": false}, {"bytes": 287113, "date": null, "guess": true}]}
```

`200 {"answers": ["family", "unsure"], "left": 9990}`, one answer for each copy in the same order.

- **A copy** is a JPEG with at most 1600 pixels on the long side and 2 MB, upright, without place, file name and other details. At most eight in one request.
- `members` are the people this import is for, `keepOut` those marked "Keep out", and `minimum` is 2 for "At least two". Only people, no pets.
- `date` is the day of the photo, or `null`. `guess` is true when it is only the day of saving.

| Answer | Meaning | What the app does |
|---|---|---|
| `family` | Enough people this import is for are on it | Sends the photo |
| `unsure` | Perhaps | Keeps it, counts it in the preview, and lets the person look |
| `no` | Nobody of them, or somebody to keep out | Keeps it |
| `refused` | The album cannot open this copy | Keeps it, and does not ask again before the photo changes |

`Fixtures/FamilyLook.json` has the cases.

| Status | When | What the app does |
|---|---|---|
| `409`, `"refresh": true` | Another `albumId` or `generation`, or a person who is no longer in the album's list | Reads `info` again |
| `409`, `"code": "learning"` | The album does not know anybody of `members` well enough | Stops asking and reads `GET` again at the next import |
| `503`, `"code": "busy"`, `Retry-After` | New photos are being read, or the reader works on something else | Waits so many seconds and asks the same again |
| `503`, `"code": "reader"`, `Retry-After` | The reader failed on these copies | Leaves them without an answer and goes on with the next. After three times in a row it stops until the next import |
| `429`, `"code": "limit"`, `Retry-After` | The limit of this day is reached | Goes on the next day |

- **`wait`** in the answers `busy`, `reader` and `limit` is the number of seconds until the app may ask again. `Retry-After` says the same.
- **After `reader`** the app asks about these copies once more at the next import, one by one, because only one of them may be broken. Then they stay without an answer until the photo changes. This second try counts only when the reader answered something else in the same pass and did not fail three times in a row. Otherwise the fault may not be in the picture.
- **New photos go first.** The album also breaks off a running question for them and answers `busy`. Such a question does not count.
- **The limit** is 10,000 copies in 24 hours for each connection. It is counted in memory and begins anew when the album starts.
- **Nothing is kept:** no copy, no face print, no answer and no line in a log. The copies never touch the disk.
- **What a connected computer can learn:** with a picture of a face, whether this person belongs to the family. The answer has no name and no number. But the computer chooses the `members` it asks about, so with one member in each question it also learns who it is. The limit makes trying slow, and "Disconnect" ends it at once. Give a code only to a computer that may know this.

## What was tried

The trial and its limits are in [issue 630](https://github.com/nixvvk/OurDays/issues/630). A Mac app with our `Info.plist` and .NET on Windows both take a pinned certificate at a home address and refuse another one. Both make the same `secret`, in about 0.1 seconds.

- macOS refuses a pinned certificate at a normal domain name. That does not matter here: at home the apps take only an IPv4 address without `https`, and the app uses the same address for the encrypted port.
- The album and the engine of the Mac app make the same proofs of section 2 for the shared table, and OpenSSL gives the same values. `scripts/check-connect.py` lets both work together with real certificates. The Windows app has not made them yet.
- **The Keychain and a Mac app that somebody built without our Developer ID.** macOS ties an entry of such an app to the very build that wrote it. After an update it asks for the password of the Mac before the new build can read the key. If that is refused, the app stops and says so, and a new code replaces the entry. The released app is signed with a Developer ID, and macOS should let its updates read the entry without a question. That is not tried yet with two signed builds.

## What this does not protect

Who can read the home network while an administrator makes a code on a page without HTTPS can read the code, as with the administrator's password today. The code can be made on the album's own computer instead.

A computer in between that answers the app gets the app's proof and can try codes against it on its own. The 12 digits and the 600,000 rounds make that slow: by a rough estimate, about a year with one fast graphics card, while a code ends after 7 days or its first use. What a guessed code would give is small, the right to send photos and to read the days of one person, and everybody at home may send without a code anyway. The question of section 10 is a little more: somebody with a guessed code could find out whether a face belongs to the family. For a right that shows photos this would not be enough.

## Decided in the review

1. A second encrypted port only for the apps. It opens with the first invitation and stays inside the home network.
2. A failed file holds the day.
3. The days of a removed person are deleted.
