---
title: Admin page
summary: Every section and button of the admin page (admin.html), what each one changes, whether it can be undone, and what needs sign-in.
type: part
audience: [family, developer, agent]
sources: [album/dist/admin.html, album/dist/admin.js, album/dist/admin-setup.js, album/dist/admin-welcome.js, album/dist/admin-overview.js, album/dist/admin-overview.css, album/hosting/unreadable_files.py, album/dist/admin-tell-us.js, album/hosting/tell_us.py, album/dist/admin-family.js, album/dist/admin-family.css, album/dist/admin-videos.js, album/dist/admin-video-people.js, album/dist/admin-held-names.js, album/dist/admin-own-adds.js, album/dist/admin-short-home.js, album/dist/admin-held-dates.js, album/dist/admin-aside.js, album/hosting/aside.py, album/dist/admin-import-people.js, album/hosting/held_names.py, album/hosting/own_adds.py, album/hosting/video_people.py, album/dist/admin-space.js, album/dist/admin-counts.js, album/dist/admin.css, album/dist/admin-videos.css, album/hosting/shared_edits.py, album/hosting/uploads.py, album/hosting/video_review.py, album/hosting/video_album.py, album/hosting/trip_questions.py, album/locales/uk-admin.tsv, album/test_admin.py, album/test_admin_review.py, album/test_admin_training.py, album/test_admin_people.py, album/test_admin_naming.py, album/test_admin_series.py, album/test_admin_stacks.py, album/test_admin_covers.py, album/test_admin_inbox.py, album/test_admin_pages.py, album/test_admin_highlights.py, album/test_admin_db.py, album/test_uploads.py, album/test_admin_tokens.cjs, album/config/README.md, album/hosting/date_edits.py, album/hosting/highlights.py, album/hosting/old_prints.py, album/hosting/pet_review.py, album/hosting/home_rules.py, album/hosting/home_refs.py, album/hosting/trip_places.py]
verified: 8aacec4d
---

# Admin page

The admin page (`/admin.html`, Ukrainian `/admin-uk.html`) is where an administrator sorts photos that wait for a decision, restores what was hidden, deletes for good, fixes photo dates, edits private home places and grouping rules, reviews who sent each import, and manages the family list, album settings, design template, backup and administrator accounts. Everything on it needs a sign-in.

## Finding a tool

If you leave while editing home places, grouping rules, album settings or a music track, choose **Cancel** to keep editing. **Discard changes** leaves your saved data intact. A grouping preview takes effect only after you apply it.

To start a **Highlight**, choose people or pets and build a private draft. Expand **Dates, music, playback and titles** for more control. If you have unsaved choices, cancel the exit prompt to finish your draft before opening Music. Only approval changes what the family sees.

In **Settings → Activity log**, filter the recent activity table by its displayed text. The imports list above it has its own pages. Each import says how many of its photos or videos are in the album, wait in Sort imports, were in the album already, were set aside or removed, and could not be read. Overview shows the same for the last three. **Open tool** leads to the relevant screen. It does not undo an action. Open **Experimental tools** and **Is everything ready?** under **Settings → Album settings** to see which local readers, backup and HTTPS checks are ready.


In **Events & trips**, open **Find an event in the album**, select a year and filter the visible events by title, type or date. If the title already contains the event’s date range, the second line shows just the photo count. Searching still uses the dates. Show more loads the next 24 links. The event opens in the album editor with the year and language preserved. Stacks have an event link too. The list is separate from **Photos to decide**. Expand **Homes and trips** to edit home periods and preview changes to grouping. The preview does not apply itself.


In **People**, open **Compare with a confirmed photo** for a suggested name with examples. The album looks for a different visible face among the most recent 24 confirmed photos. The example is separate from the selection. **Round details** shows progress and the reason for the question. **Results** is for revisiting earlier answers. Each Training topic links to its review tool. Open **How suggestions are made** for background information.

Open **Family** to view and edit people, pets, photo-library names, birthdays and connected computers. Use **Save changes** before leaving. If the browser needs a correction, the relevant profile opens again.


Overview shows the album state first (waiting uploads such as Sort imports, or "Everything is up to date" when nothing waits and nothing is running), unreadable files, backup or HTTPS notices only when needed, the album in numbers (photos, videos, events, trips, years, and non-empty family groups and pets, each linking to its place), the last three imports with a link to all imports, and a quiet last-backup line. The totals name photos and videos apart, for example "8 photos, 1 video". Readiness checks live under **Settings → Album settings**. Sort imports opens from Overview (and `#admin-held` marks Overview in the menu with a visible way back). Privacy check and Documents live under **Recognition**, after Training.

In **Hidden photos and videos**, choose a reason to narrow the list. Filters and return instructions appear only when at least one photo is hidden. A photo with two reasons appears under each but counts once in All. Older records can show **Reason not recorded**. Switching reasons clears the selection. Only All offers a whole-event return. Returning a photo from Hidden photos clears **every** reason for hiding it. To change one check, open its own review instead.


The menu stays in place on a computer. On a phone, open **All tools**. Choose a section, then use the links above its heading. Browser Back and Forward revisit a screen without submitting an answer.

![Admin overview with the seven-section menu](../admin-overview.png)

- **Overview** opens the album state, waiting imports (Sort imports, with the waiting count as its badge), the album in numbers, the last three imports and the last backup.
- **Family** opens people and pets, their photo-library names, birthdays and computers that send photos.
- **Recognition** keeps People, Pets, Training, Privacy check and Documents together. Return to People in the same tab to resume a group. If the faces have changed, check them again. Signing out clears the selection. Links to Quick setup or All groups still open that particular view.
- **Events & trips** opens Homes and trips, Event covers and Removed events.
- **Photo tools** groups Similar photos (including stacks), Rotate photos, Fix dates and Hidden photos and videos.
- **Highlights** gives access to Highlights and Music.
- **Settings** groups Album settings (with **Is everything ready?** and secure connection), Backup, Administrators, Activity log and Preview limits. Every earlier address (`#admin-members`, `?people=1`, `#admin-tools`, `#admin-old-photos`, `#admin-places`, `#admin-years`, `#admin-log`, `#admin-ready`) keeps working.

## Following an import

Open **Overview** for file checks and album-wide organization. If the server briefly goes offline during an update, progress polling waits and retries. The page never resubmits an edit. Each bar counts distinct photos in unfinished batches for that stage. A photo in two open batches for the same stage counts once and is finished when both checks have passed it. The numbers can fall as batches close. Checking photos for covers counts candidate pictures. It does not count events or selected covers. When processing finishes, the bars disappear. Album totals count visible pictures and events. Sort imports and file errors show the current queues across imports. Time estimates need recent samples for all unfinished stages. Pauses, restarts or new work can change the estimate. A sender who closed the app before upload finished may need to resume. After a failure, check Training or Import history.

Leave this tab open for a completion message. Where browser notifications are available over HTTPS, choose **Notify me when done** during processing and allow notifications. This choice lasts for the current watch. No photo details are sent. Once processing finishes, review any outstanding private photos in Sort imports.

## What it does

- Shows how much waits for the administrator and a suggested next step ("Overview").
- Sorts uploads that were held back at import, including unfinished browser uploads and recorded senders ("Sort imports").
- Decides on photos the privacy checks flagged ("Privacy check").
- Shows documents and screenshots that wait for a decision or are hidden as documents, and returns them to the album ("Documents").
- Confirms who is in a face ("Quick setup", "People"), when the optional face index exists.
- Reviews and arranges series of near-identical photos ("Similar photos").
- Chooses event covers ("Event covers").
- Sets exact, year-only, or unknown dates for photos or entire events with preview and Undo ("Fix dates").
- Returns hidden photos to the album, hides archive photos for good, and deletes uploaded photos for good ("Hidden photos and videos").
- Restores events that were removed ("Removed events").
- Edits private home places and trip grouping rules with preview and Undo ("Homes and trips"), the family list and computers that send photos ("Family"), the album name, caption, design template (Light, Dark, Christmas) and readiness checklist ("Album settings"), the backup folder ("Backup"), and the administrators ("Administrators").
- Lists recorded imports with senders and reversible hide/undo controls, plus the last 200 actions ("Activity log").

See [Pets](#pets-admin-pets) for reviewing animal photos, possible matches and corrections across imports.

## What it does not do

- It cannot delete a removed event for good. "Removed events" offers only "Restore event".
- It does not import photos. "Add photos" goes to the upload page; imports come from the apps ([Import](../flows/import.md)).
- It does not rename, split or merge events, or edit a single photo's place. Event title, place and description are edited on the album page; photo dates can be corrected in "Fix dates", and grouping rules in "Homes and trips" (the server CLI `shared_edits.py homes-set` and regroup scripts also remain available for headless use).
- It does not set a family member as a pet, or edit anyone's birthday except as a field of the Family list.
- It cannot list the files that "Hide for good" leaves on the server, except as a list of photo ids ("List of these photo IDs").
- It does not change the sign-in method or the network rules. Those belong to the service and the web server.

## How it works

### Signing in

| Rule | Value |
|---|---|
| Who can open the data | Only a caller whose address is a private (home network) address. The service checks `X-Real-IP` and `X-Forwarded-For`. Others get "This page is available only from the home network". |
| A new album | The page asks for the setup code, a name and a new password (twice). The code is shown where the album was started: in the terminal or the container log. It makes the first administrator and signs that person in. |
| Before any account exists, in an older installation | One shared password, set at installation. The page shows only a password field. |
| After the first account | Everyone signs in with a name and a password. Creating the first account turns the shared password off and signs every browser out. |
| Session | 12 hours. A per-album cookie (`album_admin_<port>` or `album_admin_<port>_<id>`), HTTP-only, same-site strict, `Secure` over HTTPS, valid for the admin address only, so two albums on one computer do not sign each other out. For import apps up to Preview 4.4, sign-in also sends the same token in `album_admin`; each album reads its own cookie first and sign-out clears `album_admin` only when it holds that session's token. A restart of the album does not end a named sign-in, except with the shared setup password. An expired session shows "Your session has ended. Please sign in again." |
| Wrong setup codes | Ten wrong codes cancel the code. A restart of the album makes a new one. |
| Wrong passwords | Five wrong tries in 15 minutes pause sign-in on all devices (the service answers "Too many wrong attempts. Wait 15 minutes."). Each wrong try also waits one second. |
| Plain HTTP | On an address that is not this computer, the page warns that the connection is not encrypted. |
| Forgotten password | Cannot be reset on the page. It is set again with a command on the server (see `album/hosting/README.md`). |
| Read without sign-in | `GET /api/admin/session`, `/api/health`. Everything else under `/api/admin/` answers 401. |

**The welcome page.** After the first sign-in to an album that nobody has set up (no people, no homes, the name it started with), three questions come before the tools:

1. the album's name, in each of its languages; the main language is required;
2. the people and pets, each with a name;
3. the town the family lives in, found by name in the album's own list. Nothing is sent outside the home.

Each step saves at once, can be skipped, and can be changed later in "Album settings", "Family" and "Events & trips". The browser remembers the step, so a restart in the middle continues there; when the questions are done or skipped, that browser does not ask again. If a home would move photos that are already in events, the page changes nothing and points to "Events & trips", which shows the changes first.

The page is not indexed by search engines. The album page shows a number on its "Just for us" link for a signed-in browser: the total waiting items (the same number as the "Next step" on the overview).

### Structure

The rail groups tools by task. Open All tools for the directory. The address hash (`#admin-held`, `#admin-hidden`, …) chooses the tool. Only the tool that is open is loaded, so a private thumbnail is not sent until its tool opens. A confirmation dialog (`askAdmin`) guards the actions marked "asks first" below. It is cancelled by closing it, by navigation or by an expired session, and only an explicit press of its button runs the action.

Other ways in: `?people=1`, `?people=discover` and `?people=checks` open the people review in the workspace; `?event=<id>&year=<year>` opens the series review of one event (the link "Review similar photos" in an event window); `?stack=<id>` opens "Groups and covers" at one stack.

### Sections and buttons

In each table "Undo" says how the change is taken back. "None" means the page has no way to do it.

The admin page shows every photo directly, private and document photos included, because only an administrator can open it. There is no "Show photo" step in Training rounds, Event covers, Sort imports, Privacy check or Hidden by filter.

Click a review photo, or focus it and press Enter, to open it full size. This works in Privacy check, Sort imports, Documents, Hidden by filter, Training rounds, Check trip photos and Photos to decide. The viewer has previous/next (arrow keys), Zoom (Z, or click the photo) and Close (Escape). Below the photo it repeats the decision buttons of that photo's card, so you can decide while looking at it.

#### Overview (`#admin-overview`)

The summary and header show the same number of visible photos. Privacy review has its own count. Processing failures can be retried separately from import file errors. Activity log shows the five most recent imports first. Expand Earlier imports for the rest. The older link `#admin-places` opens Homes and trips. When untouched everyday home events with stacks, similar photos or a chosen cover can join their week, Overview shows a one-time dismissible notice linking to Homes and trips (`POST /api/admin/homes/dismiss-short` hides it without moving photos; applying the change clears it too).

Counts waiting items and offers one "Next step". The order it chooses: held uploads, then privacy proposals, then a first setup for an empty album, then people, then similar photos, then backup.

| Control | What it does | Undo |
|---|---|---|
| "Add photos" | Opens the upload page. | n/a |
| Suggestion button (for example "Review uploads", "Check photos", "View suggestions") | Opens the matching tool. | n/a |
| Task rows | Open the matching tool. Each row shows a count or a state ("Up to date", "Not available", "Backup failed"). The row "People" says how many faces in videos wait for a name. | n/a |
| "Refresh" | Reloads the counts. | n/a |
| "How did it go?" | Once, after the first finished import and never while one runs. "Tell us" opens GitHub Discussions in a new tab, "Not now" closes the question. Both end it for good. The album sends nothing. | No |
| "Copy a report" | Only when an import failed. Shows a few lines with versions and error codes, then copies them. See [Talk to the people who make Our Days](../guides/talk-to-us.md). | n/a |

#### Training (`#admin-training`)

Upload summary (`#training-summary`) appears here when `/api/admin/training` reports active counts (`ready`, `waiting`, `background`, `failed`, `blocked`, `blockedModules`, or `faceRevisionRetries`), separating ready photos, held decisions, background checks, optional improvements, blocked stages, technical failures, and how many times face processing paused while new photos were arriving (continuing on its own) without blocking the album. It offers "Retry failed jobs" (`POST /api/admin/processing/retry`) when failures exist and `jobs.revision` is present.

Cover buttons and shortcuts use the order of the displayed choices. If the current cover is also a candidate, it appears just once. The keys follow the remaining choices without gaps.

After an import, start with Quick setup when the face index is available. The next links open Documents and screenshots, then Private review. Check flagged items and incomplete scans before sharing. All review tools remain available in any order.

Choose a module action to open its result below the cards. The page moves focus to the requested panel or an error. An empty round, scoring in progress or a paused round leaves a message with the next action. Expand the comparison with library labels on the People card to see individual results.

Short rounds of up to 10 questions across five modules (People, Documents and screenshots, Private content, Similar photos, Event covers) using the shared round screen and run history. When a module reports `readerState` (`done`, `off`, `needs`, `unknown`) on `documents`, `nudity`, or `faces`, the card shows whether that reader is active, missing, unavailable, or unverified with one plain next step (falling back cleanly on older services). When a module reports `startingParameters: true`, the card shows that it starts from built-in starting parameters that the family's answers fine-tune. When `jobs.faceRevisionRetries` lists positive counts for active face jobs, the People card (and Overview summary) explains in plain words how many times face processing paused while new photos were arriving and that it continues on its own. Stays hidden when `/api/admin/training` is unavailable.

| Control | What it does | Undo |
|---|---|---|
| "Start round" / "Another round" | Continue the open questions with "Start round" (read-only `GET /round`). When there are none, "Another round" requests a new set (`POST /more`). For People, "Quick setup" opens guided review when the face index is available. | "Back" inside the round |
| Answer buttons (`1–4` hotkeys on desktop) | Submits the decision (`POST /answer`) with an idempotent retry key. If another administrator already answered the same card, shows their decision and moves on. | "Back" (`POST /back`) |
| "Start verification" (Documents and Private content) | Draws a fixed verification sample (`POST /audit`). Shown only when the module reports `candidates >= audit.minimum` (60) and no sample is already drawn for the current rule (`audit.planned` empty), with no open round, no run in progress, and no check running or passed. Below `audit.minimum`, the card says "Too few photos to check yet (N of 60)" and offers no check; after an insufficient or paused check whose sample was drawn, the card says another learning round is needed first; with no sample and no fresh photos left, it says there are no new photos to check yet. | n/a |
| "Turn on auto-hide" / "Turn off auto-hide" (Documents and Private content) | Shown only when `audit.state === "passed"` and `audit.enabled` is a boolean. Sends `POST /api/admin/training/<module>/toggle` with `{enabled, revision, retry}` and refreshes the dashboard on success or `409`. A passed check stays in "Suggestions only" until switched on; turning off stops new holds and keeps existing holds for explicit return in "Hidden by filter". | "Turn off auto-hide" / "Hidden by filter" |
| "Later" / "Finish for today" | Closes the active round view without discarding saved answers. | n/a |
| "Run history" → "Undo this run" / "Restore previous rule" | Lists automatic runs (`GET /runs`), reverses a run per group (`POST /runs/<id>/undo`, reporting restored counts and skipped reasons `laterEdit`, `laterUndo`, `changed`), or restores an earlier rule version (`POST /restore`). | n/a |
| "Hidden by filter" (`#training-hidden`) | Lists photos auto-hidden by Documents or Private content (`GET /api/admin/training/hidden`), each photo shown directly (the list is emptied on logout). "This is an ordinary photo" / "Return to the family album" (`POST /api/admin/training/hidden/return`) removes only that filter's hold, teaches the filter not to hide it again, pauses auto-hide for that filter until verified again (without stopping a check already running), and reports any photos still hidden for another reason. | Hide again on the album or Privacy check |
| "Other faces" (`#training-other-faces`) | Browse 24 groups per page with "Previous page" and "Next page". Lists unnamed face groups sorted by photo count (`GET /api/admin/people/other-faces`) showing up to 6 faces, photo and event counts, years, and frequent companions. All admin crops are visible. Tick the faces you have checked. If the selection or a new name is missing, a message appears on the card. "This is…" starts at a blank "Choose a person" and its Confirm stays disabled until a person is chosen; the family list is read when Other faces opens. Confirming "This is…" or "New person" (defaults to Relatives) confirms only ticked faces on the card and sends remaining faces to short rounds; non-naming actions (`later`, `not_relative`, `return`) omit `faces` and act on the whole group. On the Faces card, when `readerConfigured === false`, the page shows "No face reader set up." | "Not a relative" / face checks |
| "Automatic naming" (`#training-autoname`) | Shows per-person honest audit bounds (`checked N of M, no errors, upper bound X%`) from `GET /api/admin/people/auto-name`. The upper bound is shown only once a check has finished; before that only the progress (`checked N of M needed`). A "Not sure" answer in a running check means that check cannot pass, and a new check is needed later. Before starting, optionally select "Apply this name automatically if the check passes". You can cancel this choice during verification. Otherwise turn it on yourself after the check passes. One confirmed error pauses automatic naming. The page marks system-assigned faces "Set by the system" with one-click "Remove name" (`POST /api/admin/people/auto-name/remove`). Each card says how many names the system set and how many faces no check has used yet (`audit.remaining`). "Show more system names" asks for the next page with `?member=…&offset=…` until `nextOffset` is null; after a removal the list starts again from the first page. After a failed or inconclusive check, "Start a new check" requires at least 100 fresh candidates. | "Turn off automatic naming" / "Remove name" |

#### Sort imports (`#admin-held`)

Photos sent without people labels can wait here for identification. A suggestion alone leaves them private. Choosing a name and adding the photo here, or confirming a match in **Confirm people**, can share it. A document or privacy hold still needs its own review.

The group buttons, individual cards and import suggestions use the current names from Family. Reopen Sort imports or change pages to pick up additions and renames. Choosing a name still tags the same member after a rename. If a suggestion no longer has a matching name, check the library names before adding that photo.

When the album recognizes somebody in a photo that came without names, the name is already chosen on the card and marked with ✦. Check it: a click takes a wrong name out, and it stays out. Names the album is not sure about are only listed as "Perhaps also, not filled in", and "Faces without a sure name" says how many people may still be missing. **Select photos with suggested names** selects all such photos on this page, and **Add selected** adds them with the names on their cards. Nothing is shared before that. The album remembers which names were its own suggestions and does not learn from them. Private photos and documents get no suggestions here.

The album suggests names on every waiting photo, also on one marked "May be intimate", as a document or as a pet. Those are read only for the names on their card: they are not in Confirm people and never go into the album by themselves. Adding a private photo after **Safe to share** also teaches the privacy check. **No longer marked as private** counts the waiting photos that lost the mark after such answers ([what an answer can change](privacy-check.md#what-it-learns-from-your-answers)). A card without a name says whether the faces are not read yet or no face can be compared.

**Photos and videos the album added by itself** appears when there are any. Each has **Back to Sort imports**. See [People](../flows/people.md#photos-and-videos-the-album-added-by-itself). The first time the album has learned somebody from the names in the photo library, the overview says so in one line with **Got it**, and no photo moves before that is pressed. Later people are only announced there, with a link to this list. **Automatic naming** says for each person why the album still asks, and whether a missing birthday holds it back (`OwnAdds` in `admin-own-adds.js`). When names of the photo library look like a mistake, the overview says how many, with **Answer the questions**. Each question shows the face, the name of the library and whom it looks like, with **Yes, this is Ben** and **No, this isn’t Ben**. The same questions stand under **Automatic naming**. See [People](../flows/people.md#names-the-album-has-learned-from-the-photo-library).

A photo that came without a capture date has a date field on its card. When only the day of saving is known, as for many pictures from WhatsApp, the card says "Date is a guess: saved on …" and fills in that day. **Accept guessed dates** adds, in one click, all photos shown there that have a name and such a day. Change a wrong day first. You can keep adding photos while the album compares faces again. Each click checks the current suggestions. If a suggested name is no longer current, that photo stays in Sort imports. The page reports how many stayed and adds the rest. Papers, private photos and look-alikes are left out. Is it an old picture, saved long after it was taken? **Add to Old photos** on the same card adds it without a day. For several photos, select them and use **Capture date for every selected photo without one** above the list. It changes only the selected photos that have no date of their own. The dates and names stay while you add other photos, until you reload the page or sign out. **Add selected** needs a date and at least one name for every selected photo, and the text beside it says what is still missing. Photos of one day go into the same event. **Undo this step** makes the photos wait again without a date.

In **All waiting**, use **Add to Old photos** directly on a cleared print, or tick several pictures and press it once above the list. It takes any picture that is not marked as private: one with a guessed or a recorded date (the day somebody photographed the print again), a look-alike, and one flagged as a document. It needs no date. The normal date and name controls remain available. **Documents and screenshots** offers the same shortcut for prints. Select the old photos on this page and press **Add to Old photos**, or use that button on one picture. Confirm that the selection contains no documents or screenshots and is safe for the family. For pictures with a recorded date, the dialog warns that the album will use **Year unknown**. The source date stays intact. Names are optional. **Undo this step** returns the pictures to document review. Resolve any separate privacy hold first.

For a folder of prints, open **Sort imports → Old photos**. The server suggests undated prints using the existing face index and colour samples. These clues can also match modern photos. Use **Other undated photos** for colour prints and during indexing. Select only old family pictures, check the previews, then confirm **Add to Old photos**. The selection covers the current page. Leave other pictures unchecked. Use **Undo this step** to return the last group to the inbox.

Names are optional. To add one later, open **Fix dates → Without a date**, select uploaded photos from the same event and choose **Add name**. You can also give a picture a year or an exact date when you learn it.

**Videos to check** appears below the photos when a video waits. Above the videos the page asks, once for each import that came without a list of people to keep out, **Is there anybody who must stay out of these videos?** **Nobody, add the ones you are sure about** lets the album add the sure ones of that import. The other answer, and no answer, leave them waiting. A line below says how many videos the album still looks at and why the others wait ([the rule](../flows/people.md#videos-the-album-adds-by-itself)). Videos that the check of their pictures holds come first. Each card says why the video is held and lists the times to look at. Neighbouring times with the same reason are one line, for example "0:00–0:10". A video with less than 240 pixels on its short side, as from an early phone, always waits, and its card says in one sentence that the private check is less sure. "Looks the same as a hidden video" means a likely copy of a video that somebody hid. Opening a time shows that picture and moves the player to two seconds before it. The album checks pictures only, not the sound, so watch the whole video. Each card has the family members as buttons. The chosen ones go into the album with the video, also when no face was found. Such a name says who is in the video, not which face it is, so it teaches the album nothing and stays when a face is corrected. A suggested person is already chosen and marked "suggested name"; nothing is saved before **Add to album**. A person who is named in "Faces in videos" cannot be changed on the card. With more than 12 members, relatives and friends come after **More names**. The card also says how far the search for faces is: "Looking for faces, not ready yet", "No face found", "Only people outside the family" or how many faces wait for a name, with a link to the faces of this video. While the page is open, it asks again every 20 seconds and changes only the names. **Add videos without names** leaves out a card on which somebody chose a name, and never saves a suggestion.

**No face found** and **Only people outside the family** count the videos without anybody to name. **Look through them** shows such a group in small pictures, 48 on a page, each with a button to play it. Nothing is ticked at first. **Tick all on this page** and **Set aside those I ticked** set many aside in one step. A video is there only after the album really looked for faces in it, and "Only people outside the family" needs an answer for every face. Undo is offered for the newest step first, and brings the whole step back. The album then looks for the faces again before a video is back in its group.

Two more lists hold videos that are in the album already and that the family can see, 12 on a page, the newest first. **In the album without names** has those in which nobody is named. **In the album with names chosen by hand** has those with a name that an administrator chose on a card. They show also when no video waits. Their cards have the same buttons for the members and **Save names**, which can be pressed after a change. It changes only the names: the video keeps its event, its day and its place, also when its import asked for two family members and fewer are left. A name from the import, from a face or from a passed check cannot be pressed. **Correct names** opens the same buttons at a video in the Results of a person in Recognition. The list needs no face recognition, so a name chosen by hand can always be corrected. Such a correction has no Undo: press the names again.

**Add to album** (**Allow this video** when the check holds it) needs a tick for a private one, and a day for one without a date. When the album only guesses the day, it is filled in, with "This day is a guess. Please check it." **Set aside** keeps it out of the album. The last step can be undone.

"Nobody is named in this video yet" means that the checks found nothing and only the names are missing. **Add videos without names** adds these videos without names, up to 12 at a time, and **Undo all** takes them back while the page stays open. After a reload each step is undone on its own. A held video, or a copy of a hidden one, is never part of it. Videos from an import that asked for two family members are not listed at first: the page says how many wait for names. **Show them** lists them after all others. An administrator can add one, or all of them on the page with a button of their own. The page says that the rule of two is not checked for these. The other way is to name two people in the video, in Recognition under **Faces in videos**: it then goes into its event by itself. **Add videos without names** never includes them.

The files of a video that was set aside are deleted after 30 days, because one can have 4 GB. To free the space sooner, delete them under [Hidden photos and videos](#set-aside-in-sort-imports).

Open **Private review** to see private thumbnails and compare saved exposure results. Every tab, **All waiting** included, shows private thumbnails directly. Viewing photos never approves them. If a confirmation arrives while the same session is still receiving that photo, the server waits up to one second for a successful send. If the preview fails or takes longer, open the photo again and confirm it. Choose **Resume cleared imports** to return eligible pictures across all pages in one confirmation. See [Privacy check](privacy-check.md#recheck-earlier-imports).

Uploads held back when they were checked and not yet decided. Photos here are private: the album does not show them. See [Review inbox](../flows/review-inbox.md) for the work flow.

| Control | What it does | Undo |
|---|---|---|
| Tabs "All waiting", "Private review", "Needs details", "Documents and screenshots" | Filter the waiting list. "Private review" and "Needs details" appear only when the privacy screening is set up. | n/a |
| "Set them aside" (the same picture is already in the album) | Sets aside every held upload whose picture the album has. Asks first when more than one. | "Undo this step" |
| "No exposure flagged" → "Resume cleared imports" | Confirm once to return matching photos across all pages of finished imports. The service rechecks each group via `POST /api/admin/held/resume-cleared`. Only ready photos are shared. | "Undo this step" returns immediately added photos to private review. Other checks continue independently. |
| "Unfinished browser uploads" → "Discard upload" | Lists unfinished browser uploads from `GET /api/admin/uploads/batches` and discards a chosen upload via `POST /api/admin/uploads/batches/<batch>/discard` after confirmation, setting its pictures aside privately and clearing waiting files from that upload. | None |
| "Add them behind their photos" (another frame of a moment the album shows) | Adds only frames counted at confirmation (up to 500 per step) that still qualify as another photo of the series behind the album photo it repeats, with its people and place. Asks first. | "Undo this step" |
| "Set aside all waiting photos (N)" | Sets aside every waiting upload on all pages. Shown only when no private review is pending. Asks first. | "Undo this step" |
| "Previous page", "Next page", "Per page" | Page through cards (24, 48 or 96). Asks to clear a selection first. | n/a |
| Person buttons on a card, "Capture date" | Name who is in the photo; give a missing date. | n/a |
| "Add to the album" | Adds one photo to the album with the chosen people. Needs at least one person and a date. Asks first and shows the photo. For a private photo the dialog asks you to confirm it is safe for everyone. | "Undo this step" |
| "Set aside" | Sets one photo aside. Asks first only when several are selected. | "Undo this step" |
| "Select all eligible", "Select private photos", "Clear selection", "In every selected photo" | Select cards and tag them together. Select all eligible skips every private photo that is not confirmed. Select private photos ticks exactly those on this page, to set them aside together. While one of them is ticked, "Add selected" is off: confirm it with “Safe to share · select” or untick it. Leaving the page clears these confirmations. | n/a |
| "Add selected" | Adds the selected photos with the chosen people. Asks first and requires you to confirm you checked for documents and screenshots. | "Undo this step" |
| "Set aside selected" | Sets the selected photos aside, private ones too. No confirmation for each photo is needed. The privacy check learns nothing from it. Asks first. | "Undo this step" |
| "Undo this step" | Takes back the last step only (copies set aside, frames added, photos added or set aside). Frames hidden since then stay hidden. | The undo itself has none |
| Links "Match library names", "Check privacy in the album", "Fix missing dates" | Go to Family, Privacy check and the upload page. | n/a |

Set aside by itself never erases a photo. It stays on the server until an administrator [deletes it for good](#set-aside-in-sort-imports). (A video goes after 30 days, see above.) A photo that looks like a document or a screenshot is never part of the two group buttons; it waits for a decision one by one or in a selection.

#### Documents (`#admin-documents`)

Always in the menu, even when nothing waits. "Waiting for a decision" counts documents and screenshots held at import (`GET /api/admin/held?category=document`). "Review waiting documents" opens them in Sort imports. "Hidden as documents" lists photos the document check hid (`GET /api/admin/training/hidden?module=documents`).

| Control | What happens | Undo |
|---|---|---|
| "Check all photos again" / "Stop checking" | Asks first, then checks every visible photo again for documents and screenshots with what the check has learned (`POST /api/admin/document-scan`). Matches are hidden as documents and appear under "Hidden as documents". Photos someone already kept, showed in the album or answered in a round are left alone. Progress, found, unsure, skipped and errors show while it runs. If another administrator already started a check, the page shows that check's progress; after a network error it reads the status again with a short backoff and never repeats a start or stop. | "Show in the album" for each photo it hid. |
| "Show in the album" / "Show selected in the album" | Removes the document hold (`POST /api/admin/training/hidden/return` with `module: "documents"`). The photo goes back to its event, and the check learns that it is an ordinary photo. Asks first when several are selected. A photo hidden for another reason stays hidden. | Hide it again on Privacy check or in its event. |

#### Privacy check (`#admin-review`)

Proposals made by the checks that run on the home server: "Possible documents" and "Possibly intimate photos". You can start [a fresh exposure check](privacy-check.md#check-the-entire-album) even when the list is empty. Choose the threshold and confirm **Check entire album**. Each match is hidden immediately. Use **Refresh results** to see new matches during a pass. **Stop checking** finishes the current picture and leaves existing holds in place.

| Control | What it does | Undo |
|---|---|---|
| "Select all shown" | Selects the shown cards. | n/a |
| "Hide selected" / "Hide from the album" / "Keep it hidden" | Hides the photos in the album. Asks first when several are selected. Closes the proposal for good. | Return it on "Hidden photos and videos". A later manual scan can flag a visible photo again. |
| "Keep selected" / "Keep for this check" | Clears only this check's hold. If a photo is still hidden for another reason (or manually), it stays hidden and the notice reports how many remain hidden; use "Hidden photos and videos" for a global restore. Closes the proposal for good. | Hide it again in the event editor. A fresh check can flag it again. |
| "Open larger" | Opens the larger picture in a new tab. | n/a |

#### People (`?people=1`), Results (`?people=results`) and All groups (`?people=discover`)

Training has separate entries for **People** and **Pets**. People needs the optional private face index. The settings show “Off” or “No faces indexed” when the index is unavailable. See [Recognition](recognition.md).

**Faces in videos** includes cleared videos waiting for names and visible unnamed videos already in events. **Save name in album** updates a published video where it is. Hidden videos are excluded. Teach shows how many videos the album still has to read. After three failed reads it lists the affected videos separately for playback. The album reads them in the background after photos. Clear repeat appearances in one video share one question. Use **Play from here** to see a face in context, then select the person and save the name.

The list gets shorter as you work. Four tabs show their numbers:

| Tab | What is in it |
| --- | --- |
| **Waiting to be named** | The faces that still need an answer. Those seen longest come first, and one crowded video does not fill the first pages. When the album thinks that it knows the person, it asks **Is this the right person?** and **Yes** saves the name. It needs examples of that person from three events or videos. |
| **With a name** | Saved names, and names from a passed accuracy test. Choose another person or **No name** to correct one. |
| **Not a family member** | The faces put aside with this button. Such a face teaches nothing, gets no suggestion and is not one of the two people that an import can ask for. **Return to review** takes it back. |
| **Videos to add** | Videos with a name that are not in the album yet. |

Results has the accuracy test for videos of each person: the answers so far, the videos that a passed test covers, and the switch for the names. When more new videos match than the answers are enough for, **Start accuracy test** begins another one. The names from the last test stay meanwhile. Correcting a name that the album gave asks first, because it pauses all video names of that person until another test. See [how a test goes on](recognition.md#video-tracks).

**Undo** beside "Saved." takes back the last answer. A second name that adds the video to the album has no Undo here.

Keep at least two examples from different videos for each person you want to check. A video without a usable face stays private.

In Results, start a [separate accuracy test for videos](recognition.md#video-tracks) for a person when enough new matches are available. Answer Yes, No or Not sure. A passed test for photos never turns on video names. After a passed test for videos, turn on names for that person if you want to use them on the checked group. You can turn them off again. Taking back a name that a test learned from ends that test. A name that is added later does not.

In **Videos to add**, **Add this video to the album** shows all saved names for confirmation. A video without a day is not listed there: **Videos to check** in Sort imports asks for the day. A video that is allowed there also gets its saved names. For an import that requires two people, saving the second distinct name sends the video straight to event placement. Repeated appearances of one person count once. Teaching examples stay with their videos after placement.

**Teach** opens the main rounds. After those rounds, the next visit opens **Results**. Choose **Teach** to continue with optional groups. The old Find a relative link opens **All groups**. Select a suggested name or **No name yet** there.

**Results** shows separate photo counts for confirmations, names applied by the album, suggestions waiting for review and library tags. Choose a count to see the photos, 24 at a time. Open a photo to check its date and place. A video counts too, says how long it is, and plays there. **This isn’t …** asks before removing a name. The photo stays in the album. Correcting an automatic name can pause automatic naming for that person. **Undo** reverses the last correction. For a manually labelled pet, **Correct a pet label** takes you to the matching photo under **Teach**. Library tags are edited in the original library. For names added through an import approval, check the approval in the import app under **Check for changes → History**. To resume, follow **Accuracy test and automatic naming** on that person’s card. The service sets the sample size. Automatic naming requires a passed accuracy test and permission to apply the names.

Overview and the two tabs show a running check. A completed check only covers the names included in that pass. **Not family** and **Later** reopen the corresponding Other faces lists, where you can return a group for another look. The **Later** filter in All groups holds postponed face decisions.

| Control | What it does | Undo |
|---|---|---|
| Tabs "Face checks", "Quick setup", "All groups", "Reviewed" | Choose the queue. "Face checks" shows only when a check run exists. | n/a |
| "Short rounds for" | Focus on one person. Use "Check accuracy and automatic naming" to check that person without leaving the review. | n/a |
| "All groups" | Page through suggested and unnamed groups by photo count. Check how many different photos and events each group covers. Open one to review the examples. | n/a |
| "Pets · confirmed examples" | When filtering legacy face suggestions by a pet, select a pet to see pending examples. If there are none, use "Browse unnamed groups" and choose the pet below the examples. Imported photo tags alone do not teach pet recognition. | n/a |
| "All pending", "Suggested name", "No name yet", "Later" | The list shows pending groups by default. Choose a filter or a specific name. Later holds undecided groups until you name or reopen them. A completed setup does not require clearing the list. | n/a |
| "Yes, confirm", "No", "Not sure", "Choose a different person" with "Save correct name" | Answer one face check. | "Undo last decision" |
| "Confirm selected" with a pet under "Pets" | Adds the pet to the selected photos. Only confirmed pet examples inform pet suggestions, which always need a human decision. This uses boxes already found by the face reader and can miss animals. Pet examples do not train human recognition or count toward automatic naming. | "Undo last decision" or reopen under "Reviewed" |
| "Confirm selected" with a name | Confirms the ticked faces as that person. A large group can stay on the list while you review it in batches. The saved count covers only the selected faces. If the list changes during a save, check the refreshed selection and submit again. The page never resends your answer on its own. | "Undo last decision" |
| "This isn't X" / "None of these are X" | Rules out that name for all examples shown. The faces go to "Later". | "Undo last decision" |
| "Review later" | Puts ticked faces in "Later". If the album cannot verify a face, you can still set it aside. To name the others, uncheck that face and confirm again. | "Undo last decision" |
| "Not a family member" | Sets ticked faces aside as not family. Their photos are not hidden. | "Return to review" or "Undo last decision" |
| "Return to review" | Reopens faces from "Later" or "Reviewed". | "Undo last decision" |
| "Select all faces", "Refresh groups", "Previous group", "Next group", "View full photo", "Close picture" | Navigate and inspect. | n/a |
| "Start round N", "Try optional round N" | Start the next short round (up to ten groups). | n/a |
| "Review matches" | Follows one person across more groups. | n/a |
| "Add to family" (under "People") | Adds a new person to the family list. Asks first. The name appears on all devices; no photo is tagged until you confirm faces. | Edit the Family list (a person with no photos can be removed) |
| "Undo last decision" | Takes back your last decision. | None |

Library tags stay in place; setting faces aside never hides their photos.

#### Similar photos (`#admin-series`) and Groups and covers (`#admin-stacks`)

Two tabs, "Review groups" and "Groups and covers". See [Series](../flows/series.md).

| Control | What it does | Undo |
|---|---|---|
| "Group similar photos" / "More series rounds" | Compares scenes in every year in the background and builds stacks of near-identical photos. Nothing is hidden. Asks first. "More series rounds" opens series rounds in Training. | "Undo the last automatic run" |
| "Refresh groups" | Looks again for groups that need an answer. | n/a |
| A frame (click) | Toggles it between "Shown in stack" and "Tucked in stack". | Before confirming only |
| "Collapse into stack (N shown, M tucked)" / "Keep all separately" | Default action (Enter): collapses extra frames into an expandable stack without hiding any photo (`collapse: true, hide: false`). Offered only when the series reply says `collapse: true`; an older service hides unticked frames, so there only "Keep all separately" and the confirmed "Hide extra frames" are shown. | "Undo last decision" |
| "Hide extra frames (M)" / "Hide all N frames" | Separate explicit button: hides unchecked frames from the album (`hide: true`). Always asks for confirmation first. | "Undo last decision" (your last one), or return the frames on "Hidden photos and videos" |
| "Mark none to keep" | Unmarks every frame. | Before confirming only |
| "Different moments" | Keeps every frame and records that they are different moments. | "Undo last decision" |
| "Review later" | Moves to the next group and records nothing. Disabled when only one group is open. | n/a |
| "Start next round", "Review ten more", "Continue" | Continue the short rounds. After ten answers or the last group the album learns and checks again. | n/a |
| "Undo last decision" | Takes back your last answer if nothing changed since. Frames it hid return. | None |
| Keyboard Enter, A, S | Confirm, "Different moments", "Review later". | n/a |
| "Look for more similar photos" / "Back to standard review" | In the event review, switch between the standard and the wider search. | n/a |
| In "Groups and covers": a frame (click) | Makes that frame the one the album shows and records one cover-preference signal per stack (latest choice wins). A stack of videos records no signal, here and in the rows below; its frames carry the length. Nothing is hidden. | Click the previous frame |
| "Show all separately" | Ends the stack and records a different-moments signal. The photos show on their own. The group is not stacked again. | None. |
| "Hide the others" | Keeps the shown photo, hides the others, and records a single-frame preference for that stack (unlike general photo hides, which never train series). Asks first. | Return them on "Hidden photos and videos" |
| "Show more stacks" | Lists more. | n/a |
| "Undo the last automatic run" | Undoes the stacks of the last automatic run group by group: earlier stacks come back as they were, photos that were separate show separately again, and groups changed later stay as they are (reported as restored and skipped counts). Nothing is hidden or deleted. Asks first. | None |

#### Event covers (`#admin-covers`)

Two screens. The page reads `GET /api/admin/training` first and runs cover rounds through the shared Training `covers` routes only when the module entry with `module` `covers` has `questions: true`. Otherwise (the field is missing, the summary fails or answers 404, or `GET /api/admin/training/covers/round` answers 404) it shows the event-covers screen from `/api/admin/event-covers` exactly as before, with its own lead text. In rounds, earlier choices count as saved choices; choices train the cover rule for events without a manual cover; automatic runs report how many covers changed (`Covers changed: N`), and every run can be undone. Logout or an expired session forgets the round, its Back target and the run history, and drops replies that arrive later. Each write keeps one retry key per intent (`covers:answer:<question>:<answer>`, `covers:back:<question>`, `covers:more:<revision>`), so a repeat after a lost connection replays and a different answer is a new request.

While cover questions are scored in the background, the screen asks again every 3 seconds, only while Event covers is open, and shows the round as soon as a question arrives. When the question names the event's current cover (`question.current`), that photo appears once, on the "Keep current cover" card.

| Control | What it does | Undo |
|---|---|---|
| "Use cover 1", "Use cover 2", "Use cover 3", "Keep current cover" (keys `1–4`) | One card per choice the question offers, in the service's order: `first`, `second` and `third` show that photo and carry its number, `current` keeps the cover. Sends exactly that code (`POST /api/admin/training/covers/answer`). A private question shows its photos directly too. | "Back" |
| "Not sure" | Answers `unsure`. | "Back" |
| "Back" | Shown when the round says `canBack` (or, without it, after your own answer here). Retracts your latest answer: sends the round's `lastQuestion`, else the question you last answered on this page. | Answer again |
| "Later", "Finish for today" | Pause the round: "Round paused. Your answers are saved." with "Continue round". The questions stay open. | "Continue round" |
| "Start next round" / "Another round" | Opens a new cover round (`POST /api/admin/training/covers/more`). | "Back" inside the round |
| "Run history" | Lists cover runs with `Covers changed: N`, "Undo this run" and "Restore previous rule". Both ask first under the Event covers header. | "Undo this run" |
| "Keep current cover", "Use this cover" (event-covers screen) | Records the choice as the event's cover for everyone. Asks first. | "Undo last choice" |
| "Skip this event" | Shows the next close call. Records nothing. | n/a |
| "Undo last choice" | Takes back your last choice. | None |
| "Start next round", "Review five more" | Continue. | n/a |

#### Rotate photos (`#admin-turns`)

Click **Check photos** to look for visible pictures whose faces look more upright at a different angle. The local face detector compares four views of a thumbnail without identifying anyone. There are no downloads. You can leave the page during the check or stop after the current batch. Suggestions last until the next scan or server restart.

Use **Previous page** and **Next page** above or below the photos. The range counts remaining suggestions. Each page shows up to 24. Saved or dismissed suggestions leave the queue, so more photos can move onto the page.

**Rotate left** and **Rotate right** adjust a preview. **Save changes** saves all photos you adjusted by hand across pages. It leaves untouched suggestions pending. Save before leaving the tool or signing out. You can also use **Save rotation** for a single preview or **Keep original** to dismiss a suggestion. **Undo last rotation** reverses the last saved rotation or group of rotations while this tool is open. For landscapes, missed pictures and previous decisions, use **Browse by year**, choose an event, then rotate a photo or restore its original view. The manual controls also work without the detector.

Saved choices are backed up with album edits. They do not rewrite originals, move face boxes in the recognition index or change files downloaded for printing. Reload an open album or TV page to get the new display.

#### Fix dates (`#admin-dates`)

**Without a date** opens first. It shows undated album photos from all events, 24 at a time. Select pictures from one event and preview an exact date or just the year. A year is already a date for this list. If the date is unknown, the photo can stay in Old photos. Pending imports stay separate in **Sort imports**.

Use **Browse by year** to correct a known date or change an entire event. A stack containing a dated frame cannot be moved in the undated view.

Set an exact date (`YYYY-MM-DD`), a year alone (`YYYY`, never shown as 1 January), or an unknown date (`Old photos` / `Старі фото`) for one photo, several photos, or an entire event without changing the original image files.

| Control | What it does | Undo |
|---|---|---|
| Year, Event, photo selection or "Apply to entire event" | Chooses photos from one source event. | n/a |
| "Date kind" (`Exact date`, `Year only`, `Year unknown`) | Chooses the target date precision. | Edit again or undo |
| "Preview date change" → "Apply date" | Previews the total photo count (including any extra stack frames that travel together) and destination year (`POST /api/admin/dates/preview`) before applying (`POST /api/admin/dates/apply`). | "Undo last date change" (`POST /api/admin/dates/undo`) |

#### Hidden photos and videos (`#admin-hidden`)

Photos hidden from the album, listed by year and event, and above them what was set aside in Sort imports. This is the only page where a photo is deleted for good. A photo marked "Uploaded photo" is an upload; "Archive photo" came from the archive. A hidden video says "Video" with its length and can be played there. See [Hide, restore and delete](../flows/hide-restore-delete.md).

| Control | What it does | Undo |
|---|---|---|
| "Return to album" | Puts the photo back in every event that hid it. Asks first. | Hide it again in the event edit window |
| "Return all (N)" | Returns every hidden photo of the event. Asks first. | The same |
| "Select all photos", the checkboxes, "Clear selection" | Select photos. | n/a |
| "Return selected" | Returns the selected photos. Asks first. | The same |
| "Delete for good" (uploaded photos) | Deletes the photo files and records from the home server. The upload cannot be added again. Asks first, with a picture. | None |
| "Hide for good" (archive photos) | Keeps the photo hidden permanently. The files stay on the server. It cannot be restored from the page or uploaded again. Asks first. | None on the page |
| "List of these photo IDs" | Downloads `album-deletions.json`, the ids hidden for good from the archive (shown when there are any). | n/a |

##### Set aside in Sort imports

This part says how many videos and photos were set aside and how much space their files take. It is not shown when there are none. **Look through them** opens small pictures, 48 on a page: the largest videos first, or the photos that were set aside last. The photos include copies that the album set aside by itself at an import.

| Control | What it does | Undo |
|---|---|---|
| "Videos", "Photos" | Choose the kind. | n/a |
| "Play", "Open full size" | Look at one before you decide. | n/a |
| "Tick all on this page", the checkboxes | Select. | n/a |
| "Return to Sort imports (N)" | The ticked ones wait there again, as before. | Set them aside again |
| "Delete for good (N)" | Deletes the files of the ticked ones from the home server. Asks first, with their number and the space. | None |
| "Delete all set-aside videos", "Delete all set-aside photos" | The same for all pages of the kind. If the list changed after it was shown, nothing is deleted and the page asks you to refresh. | None |

The next backup removes its copies too, without a question about many removals. The same file is not accepted again. A copy of a photo that the album shows can be deleted: the photo in the album stays, and so does its own file. A picture saved again as another file can still arrive and wait in Sort imports.

#### Removed events (`#admin-removed`)

Events someone removed whole. The list holds events whose photos are in no live event.

| Control | What it does | Undo |
|---|---|---|
| "Restore event" | Shows the event again for everyone. Photos hidden inside it stay hidden. Asks first. | Anyone can remove the event again in its edit window |

#### Highlights (`#admin-highlights`)

Select **New highlight**. Pick one to twelve people or pets, then choose whether each photo must show everyone selected. Leave dates empty for the whole album. Choose an occasion or add specific events. For a birthday, choose one person with a full birthday saved in Family.

Set minutes and seconds per photo. Add tracks in the order you want them played. **Fit to music** adjusts the number of photos. Choose whether the playlist repeats or the rest of the show plays in silence. You can also turn off age captions, slow zoom and year cards.

Videos take part by the same rules as photos. A video counts as one item and plays for at most 10 seconds, without its sound when the highlight has music. At most a quarter of the items are videos, so a show of up to three items has none. A video takes the time of photos of its own day first, and never the last item of another day. A highlight that exists already gets videos only when you refresh its selection.

**Build highlight** saves a draft. The result shows how many photos were found, how many were selected and how long the show lasts. **Watch** plays the working copy. Select a thumbnail to start there. An item that is a video says so, with the seconds it plays. Replace a photo with a suggested alternative, pin it to keep it during a refresh, set a cover or remove it from this highlight. Drag or use arrows to change the order.

**Approve for the album and TV** shows the selection to the family. Further edits stay private until you approve again. **Discard changes** goes back to the last approved version. **Hide from the family** removes the show from the album and TV and keeps your working copy as an administrator-only draft. A finished video that still matches the selection remains available to administrators.

**Undo last change** names the last edit to this highlight. It is also available in the confirmation message after a change. You can undo that edit once, even after reopening the highlight. Undoing the first approval makes it private again. Undoing a hide brings the last approved version back for the family after confirmation. Deleting a highlight or a video cannot be undone. Deleting a music track also clears any undo step that depended on it.

**Refresh selection** shows the proposed photos, additions and removals. **Apply selection** accepts this working copy. Check the order again before approving.

Video export needs the rendering service. Choose 1080p or 4K; 4K needs about 2 GB of free memory on the album computer. The file plays the same part of each video as the show, with its own sound only when the highlight has no music. A video that cannot be read is shown as its picture. The export runs at low priority and waits while new photos and videos are added, for half an hour at most in one export. You can stop an export or delete the video separately. Deleting the highlight also removes its video. Neither operation deletes album photos or music.

#### Music (`#admin-music`)

Choose an audio file, give it a title and optionally enter the artist. Select **Add track**. The album computer needs ffmpeg and ffprobe to check each track. The service uses the ffmpeg that setup recorded, then the service PATH, then the usual folders, and the ffprobe beside it. MP3, AAC, M4A, OGG, WAV and FLAC are supported up to 50 MB. WAV and FLAC are converted to AAC. Use music for personal family listening at home.

Play a track or use **Edit track** to change its labels. **Delete track** asks for confirmation and removes the track from drafts. There is no undo. First remove it from any approved highlights and stop any active export using it. Backup includes the music.

#### Homes and trips (`#admin-homes`)

Type a city, region or island in "Find the place by name" and pick it: the place name (when empty) and both coordinates are filled from the place list that ships with the album. Copy a latitude and longitude together from a map and paste into either coordinate field. For example, `12.34567, -23.45678` fills both fields. Individual values accept a decimal point or comma. For two decimal commas, use a semicolon between the values. The album splits the text locally. It never contacts a map provider. Only a home label and two coordinates are required. Dates include both endpoints. Leave the end date blank for a current home and avoid overlapping periods.

| Control | What it does | Undo |
|---|---|---|
| Home places (label, place, coordinates, optional from/until dates) | Private list of where the family lived, used to tell trips apart from everyday home days. Visible only to signed-in administrators and cleared on sign-out. | Edit again or "Undo last grouping change" |
| "Distance that counts as away (km, 1–2000)" and "Group everyday photos near home by week" | Grouping rules applied across the album while preserving manual event titles, splits and merges. | Edit again or "Undo last grouping change" |
| Photos to decide | Open the count from Overview or the import guide. Check the date, people and reason for each suggestion. Open the thumbnail for a larger view. Apply one choice to join a trip, put a photo in its home week or give it its own event. Decide later leaves it on the list and skips it when you add all suggested photos across pages. An answer moves only the chosen photos in the events as they are stored; events that a new grouping would make differently stay as they are. Add all places every photo whose suggestion still fits. The others stay on the list, and the page names their days and the reason. If the album changed meanwhile, a single answer is tried once more on the fresh list when the same choice is still offered; Add all needs a new click. | Undo last choice restores one answer or the whole batch. A new placement or regroup replaces the last placement undo. |
| "Preview changes" → "Apply changes" | Shows visible event and trip totals before and after the change, plus the number of visible photos moving between events (`POST /api/admin/homes/preview`). A day with stacks, a series or a cover choice can become a trip without moving photos; when weekly home grouping is on, untouched automatic everyday events whose located photos are all at home join their home week together with their stacks, series, series choices and cover votes (when two chosen covers land in one week, the newest stays and the preview notes how many rest; a short event spanning two weeks stays out rather than cutting a stack or series). The preview explains which events stay together and why, including missing home dates, mixed groups, hand-edited events, no-location referenced events and cross-week stacks. Review single-photo trips here. Photos needing a decision appear in their own list after applying. Editing a home field clears the preview. Only Apply changes saves the rules and regroups photos in one transaction (`POST /api/admin/homes/apply`). | "Undo last grouping change" (`POST /api/admin/homes/undo`); survives automatic covers, automatic stacks and album-closed series, and refuses with a clear message after a manual change or new import into the week |

**Update trip names** names each automatic trip after its city, island or region when the album can tell, else its country (`POST /api/admin/homes/names/preview`). **Preview new names** lists old → new names and how many trips keep theirs: a person wrote the title (in the event editor or an import), corrected the trip's dates, or set its place in the event editor, or the trip carries a family place name. A cover vote, a series, stacked shots or another edit does not keep a name. **Apply new names** goes ahead when the same renames are still due; otherwise preview again. It changes only the titles and places of those trips: no photo moves, and they stay regroupable. **Undo new names** restores the latest rename while those trips are unchanged. New imports and regroups use the same names. The place list ships with the album, built from GeoNames (CC BY 4.0), and photo coordinates never leave the server.

#### Pets (`#admin-pets`)

Choose **Pets → Teach** to review tagged photos and local reader suggestions across imports. Tick matching pictures in one or several groups, leave mistakes unticked and select a pet or enter a new name. Save to give the selected photos one name. **Correct a pet label** removes a label assigned here. If hidden or removed photos prevent removing a pet from Family, check the count and confirm **Remove unavailable labels** for that pet. Restoring those photos later will not restore these labels. Original library tags are preserved.

If you are unsure about a suggestion, select it and choose **Later**. Open **Later** and use **Review again** to bring it back without assigning a name.

**Not our pet** takes the selected photos, for example a whole group of a neighbour's dog, out of the list to name. Nothing is deleted and no pet is added to the family. They are listed under **Not our pets**, where **Our pet after all** puts a photo back. Each tile has a full-size button (⤢) that opens the photo in the viewer. Clicking the photo itself still selects it.

Every photo in People and Pets (face groups, the group being named, the quick round, Other faces and pet tiles, and the full-size viewer caption) shows its date and place: the photo's own place, else its event's place, else "Place unknown". A pet photo still waiting in Sort imports shows the date from its upload. A photo with only a year shows the year, and an undated one "Year unknown". This helps tell similar photos apart.

**Examples from each import** counts visible single-pet examples, unnamed photos and waiting uploads by batch. Waiting photos still need a separate decision in **Sort imports**. A hint compares similar frames and, where available, local CLIP image vectors with named pet examples across imports. Different views may have no match. The background can influence a suggestion. Check every picture before naming it. Choose **Later** to put a reader suggestion aside. **Results** opens by default when there are no groups left. Open a pet’s photo count to review its labels. **Later** shows dismissed suggestions, including older dismissals. Choose **Review again** to return one. **Not our pets** has its own list.

A current local screening reader checks new imports for dogs and cats even if the importer sent no pet tag. Update the local readers to install the additional prompts. An older prompt table with an updated worker provides only a generic pet check. Older workers still support marked photos. Existing originals are never scanned automatically.

For an existing album, select **Check earlier photos** and confirm. The local reader checks visible, published uploads with a clear privacy and document history and no saved pet comparison. It skips any photo it cannot clear again. You can leave the page, check progress when you return, or stop and continue later. **Show updated groups** reloads the list after the check. The count of possible pets includes earlier examples that already have a name. The check never publishes, hides or names photos.

#### Family (`#admin-members`)

![Family page with read-only cards and Computers that send photos](../admin-family.png)

People and pets are grouped under **Family**, **Relatives**, **Friends** and **Pets** as read-only cards showing each person's names, photo counts, library names, optional birthday, and **Computers that send photos** right beside them. Choose **Edit** on a card to open its fields (`↑` / `↓` reorder cards); when you have unsaved edits, a bottom bar offers **Save changes** and **Cancel**.

| Control | What it does | Undo |
|---|---|---|
| Person fields ("Person's name" per language, "Group", "Show in the album and on TV", "Names in the photo library", "Birthday", "Person's code") | Edit one person after pressing **Edit** on their card. "Show in the album and on TV" appears for Relatives and Friends: off keeps the person recognised and available for highlights, but out of the album's people filter and the TV. Group chooses Family, Relatives or Friends (defaulting new people to Relatives); pets (`kind: 'pet'`) are locked to Pets. Older `family.json` files without `group` load with defaults derived from `kind`. The code is fixed after saving. A birth year is enough to skip face suggestions on earlier photos. Birthdays are visible only here. | Edit again |
| "A photo library name belongs to somebody else" ("Take from", "Which name from the photo library", "Give to") | For a name tied to the wrong person, or one person listed twice. Preview the tag counts before moving an alias or all names. The receiving person keeps their code and group. A missing birthday is filled from the duplicate. Reopen confirmed faces first. | Use "Undo this step" before leaving Family or saving another change. |
| "+ Add person" / "+ Add pet" | Adds a new person or pet card in edit mode. | Cancel before saving |
| Photo counts | Each card shows how many photos the person is on and how: tagged in photo libraries, confirmed by you, found by the album, and waiting for an accuracy test. | None |
| "Remove from the family" | Shown only for a person who is on no photos by any of those routes and whom no saved decision keeps. A person kept only by decisions on hidden photos or a paused check shows "Kept by earlier decisions on hidden photos or in a paused check." Removes the block until saved. | Add the person again |
| "Computers that send photos" | Shown right beside each person's card. Press **Make a code for a computer** to make a one-time 12-digit code for that person. The code is shown once, works for one computer and for 7 days. The page notices by itself when the computer connects and lists each connected computer (with its name, if the app sent one) beside that person. "Needs a new code" means that the computer cannot reach the album any more: the album was restored, or it has HTTPS of its own now. In an album with HTTPS a computer waits after a restore until you press "Let it send again". See [Connect a computer](../guides/connect-a-computer.md). | "Cancel the code"; "Disconnect" (asks first, photos stay, a new code connects again). "Remove" takes a computer that needs a new code out of the list |
| "Save changes" / "Cancel" | Saves names, aliases, birthdays and order (or discards unsaved edits). Refused when a name still tags photos, or a person has confirmed faces. Takes effect on all devices without a rebuild. | Edit again |

The section is also where "Match library names" leads: aliases connect the names used in the photo library to a person.

#### Album settings (`#admin-settings`)

![Settings showing Album settings and the Settings tabs](../admin-settings.png)

| Control | What it does | Undo |
|---|---|---|
| "Album name", "Caption under the name", "Note on the upload page" (per language) | Texts shown on every page. A blank translation uses the main language. | Edit again, or "Reset to original" |
| "Album design" (Light, Dark, Christmas cards) | Previews the chosen template on the admin page at once; "Save settings" applies `site.design` (and keeps `festive` in sync for rollback) across album, upload, admin and TV pages. Leaving Album settings without saving restores the saved design. Dark switches every page, form, warning, map and sign-in to a high-contrast dark palette without tinting photos; Christmas adds warm lights under the top bar and a fir branch without snow over work lists; printing always uses Light. | Edit again, or "Reset to original" |
| "Save settings" | Saves and applies for everyone. The activity log records which settings changed, never the texts. | Edit again |
| "Reset to original" | Returns name, captions and decoration to the family settings file. Asks first. | Edit again |
| "Experimental tools" (read-only) | Shows whether the face index and the sensitive-photo screening are on. | n/a |
| "How photos are counted" (read-only) | Fresh comparison of published uploads and the visible album. Hidden pictures, removed events and missing links are listed separately. Every visible frame in a stack counts. Videos count as photos in this list, and the list says so when the album has any. This check changes nothing. | n/a |
| "Is everything ready?" (`#care-ready`) | When the service answers `/api/admin/ready`, shows the status points in order (sign-in, secure connection, free disk space, backup on another disk, last restore check, files still waiting, missing originals, unreadable archive pictures when there are any and whether uploads wait because of them, document check, private content check, and face recognition and videos when reported by the service). Files still waiting also counts videos that are arriving or being prepared. Each point reads Done, Needs you, Off, or Unknown; checks that are off are never shown as done. For the three local readers (`documents`, `privacy`, `faces`), each state (`done` active, `off` missing, `needs` unavailable, `unknown` unverified) includes one plain sentence on what to do without showing local directory paths, and points needing action link to the matching section. The line about videos gives the same reason as the import apps when the album takes none. It is then Off, not Needs you, and links to the video guide. The line about disk space names what is free and what photos, videos and music take. It asks for more room below 20 GB, or below a tenth of a smaller disk. Stays hidden when the route is unavailable. | n/a |

#### Backup (`#admin-backup`)

| Control | What it does | Undo |
|---|---|---|
| "Backup folder", "Save folder" | Chooses a folder on another drive for the daily copy (a full path on the album computer; the album writes only inside an `album-backup` folder there). Empty switches backups off. The folder cannot be inside the album's own folders. | Choose another folder or clear it |
| "Back up now" | Starts a copy at once. A copy is also due 24 hours after the last good one, retried an hour after a failure. | None |
| "Remove them from the backup too" | Confirm pending removals only after checking them. A missing source folder or required photo still stops the backup. | None |

"Files to resend after restoring" counts transfers that were still pending when this backup started. Keep those files on the sending device. The running album continues processing them.

The page shows progress, the last result, a stalled warning after 15 minutes without progress, and a warning when the backup shares a volume with the database, uploaded photos or site data. You can still use "Back up now". If the disk status is unknown, save the folder again to check it. Different volumes can still be on one physical drive. A backup holds uploaded pictures and originals, the archive media and catalogue, and seven dated copies of the database.

The Backup section shows the [last recorded restore check](../flows/backup-and-restore.md#show-the-result-in-backup) beside a successful backup. A new copy needs its own restore check. If a check did not finish, run it again. Failed checks of the current copy appear on the overview with the mismatched categories. Keep the original until the problem is resolved.

#### Administrators (`#admin-accounts`)

| Control | What it does | Undo |
|---|---|---|
| "Create your own account" / "Add an administrator" | Adds a named administrator. Needs your current password. The first account replaces the shared password and signs everyone out. | "Remove administrator" |
| "Change your password" | Changes your password. Other devices signed in as you must sign in again. | Change it again |
| "Remove administrator" | Removes an administrator. Needs your current password. The only administrator cannot be removed. | Add them again |

New passwords need at least 10 characters.

#### Activity log (`#admin-history`)

When the service supports import senders, the top of this section lists recorded imports with who sent each one (`Sent by NAME`, `Sent by a removed member`, or `Sender not recorded`) and offers "Hide everything from this import" (which asks for a count preview first and leaves photos also sent in another import visible) plus "Undo hiding this import". The preview counts waiting photos and videos separately from those being hidden. Waiting items stay in Sort imports for manual addition. Undo restores automatic placement eligibility. Sort imports cards also display the sender when recorded. The album and TV pages never receive or show sender information.

Below that sits a table of the last 200 recorded actions: time, administrator, what happened, event title, photo id. It records ids and actions, never passwords, texts or folder names. Edits made on the album page are not in it.

#### Footer

"Preview limits" opens `known-limits.txt`. The footer line shows the album version and the database version. Above it a link leads to GitHub Discussions; it sends nothing.

## Its functions

| Function | Section | Needs sign-in | Reversible |
|---|---|---|---|
| Count waiting items | Overview | Yes | n/a |
| Sort held uploads | Sort imports | Yes | Yes, the last step |
| Decide on flagged photos | Privacy check | Yes | Yes, by hiding or returning |
| Confirm faces | Quick setup, People | Yes | Last decision |
| Review and build series | Similar photos | Yes | Mostly, see the table |
| Choose covers | Event covers | Yes | Last choice |
| Fix photo dates | Fix dates | Yes | Last change (Undo) |
| Return hidden photos | Hidden photos and videos | Yes | Yes |
| Delete for good, hide for good | Hidden photos and videos | Yes | No |
| Restore a removed event | Removed events | Yes | Yes |
| Homes and grouping rules | Homes and trips | Yes | Last change (Undo) |
| Family list | Family | Yes | Edit again |
| Name, caption, design template | Album settings | Yes | Yes |
| Backup | Backup | Yes | Partly |
| Accounts | Administrators | Yes | Partly |
| Imports & Activity log | Activity log | Yes | Hide import has Undo |

## How it connects to other parts

- The [album service](album-service.md) answers every action under `/api/admin/` (see the [HTTP API reference](../reference/http-api.md)) and keeps the data. The admin page holds no data of its own.
- The [album pages](album-pages.md) link here ("Just for us", "Review similar photos", "Choose the photo to show") and show what is decided here.
- The [privacy check](privacy-check.md) and [recognition](recognition.md) produce the proposals and face suggestions.
- Imports ([Import](../flows/import.md)) fill "Sort imports" and make series.
- [Backup and restore](../flows/backup-and-restore.md) explains the copy made by "Backup".

## Limits

- One administrator action at a time per list: each action reloads the list.
- A request whose view is out of date (another administrator acted first) is refused with "The event has just been changed. Refresh the page and try again." or a similar message.
- Reversing a step is possible only for the last step of a kind, and only for the administrator who made it in the people, cover and series tools.
- Private photos are never bulk-selected and are shown only after a click.
- "Set aside all waiting photos" is not offered when private review photos wait.
- The Ukrainian admin page is generated from the English one with `locales/uk-admin.tsv`.

## Where the code is

| Item | Path and names |
|---|---|
| Page | `album/dist/admin.html`, `album/dist/admin-setup.js` (the setup-code form), `album/dist/admin-welcome.js` (the welcome page), `album/dist/admin-overview.js` and `album/dist/admin-overview.css` (progressive Overview, unreadable files list with Done, conditional backup and HTTPS notices), `album/hosting/unreadable_files.py` (unreadable files API and same-disk backup acknowledgment), `album/dist/admin-family.js` and `album/dist/admin-family.css` (people-first Family cards, inline Edit, conditional Save changes), `album/dist/admin-videos.js` (held videos), `album/dist/admin-space.js` (the disk space line), `album/dist/admin-counts.js` (the totals of photos and videos), `album/dist/admin-held-names.js` (suggested names in Sort imports), `album/dist/admin-own-adds.js` (photos the album added by itself, and names of the library that look like a mistake), `album/dist/admin-tell-us.js` and `album/hosting/tell_us.py` (the question after the first import and the report to copy), `album/dist/admin-short-home.js` (Overview short-home offer and Homes preview details), `album/dist/admin-held-dates.js` (typed dates and the controls for the selection in Sort imports), `album/dist/admin-aside.js` (what was set aside, under Hidden photos and videos), `album/dist/admin-import-people.js` (codes and computers under Family), `album/dist/admin.js` (`openTool`, `renderHeld`, `renderReview`, `renderSeries`, `confirmAction`, `confirmMany`, `askAdmin`, `carePlan`) |
| Sign-in and routes | `album/hosting/shared_edits.py`: `Handler.admin_request`, `Admin.verify`, `login`, `guard` |
| Hide, restore, delete | `Admin.listing`, `restore`, `restore_event`, `restore_many`, `delete`, `delete_many`, `restore_removed_event` |
| Held uploads | `Admin.held_list`, `held_decide`, `held_add`, `held_add_many`, `held_undo`; `album/hosting/uploads.py`: `held_dismiss`, `held_add_behind`, `held_return` |
| Privacy proposals | `Admin.review`, `review_decide` |
| People | `PeopleReview.state`, `change` |
| Series and stacks | `Admin.scene_run`, `stack_list`, `stack_cover`, `stack_decide`, `stack_undo`, `event_series_change` |
| Covers | `Admin.cover_review` |
| Family, settings, accounts | `Admin.save_members`, `save_settings`, `reset_settings`, `add_account`, `remove_account`, `change_password` |
| Backup | `Backup` class: `status`, `begin`, `_locked_run` |

## Tests that cover it

- `album/test_admin.py` and `album/test_admin_*.py` (`review`, `training`, `people`, `naming`, `series`, `stacks`, `covers`, `inbox`, `pages`, `highlights`, `db`): sign-in and limits, hidden list, restore and delete, review, held uploads, training and people, series and stacks, covers, highlights and music, family, settings, accounts, database locks, and the generated admin pages.
- `album/test_uploads.py`: held uploads, removal records and later uploads.
- `album/test_locales.cjs`: the Ukrainian admin page matches its source.
- `album/test_admin_tokens.cjs`: no hardcoded colours outside the `.admin-page` token block in `admin.css` or inline SVG colours in `admin.html`, every colour variable defined, and default Light text/background pairs meet 4.5:1 contrast.
