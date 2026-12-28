# Changes to the album

Newest first. Each entry says what changed, why, what was checked and what was not.

## 2026-12-28 — Preview 6

- **The version** is `0.1.0-preview.6` in the album and both apps. The known limits, the roadmap, the guides and the Docker file name it.
- **What it brings** is in the entries below since Preview 5 and in the release text: the album learns a family from one import, adds what it is sure about and asks about the rest.
- **The way back.** Preview 5 opens the same database version, but may show videos that still wait. The safe way back is the backup made before the update.
- **Checked** on this exact commit: the complete run with every combination of system and Python version, and the update from Preview 5 on invented data. The owner updated a real family album to an earlier candidate and imported into it.
- **Not checked.** The Windows app by hand, a real weak home server, Docker Desktop and NAS systems.

## 2026-12-28 — What was set aside can be deleted for good, and its space is shown

- **Why.** Set-aside photos stayed on the server for ever, set-aside videos for 30 days, and no page listed either. Only the last step could be undone.
- **Now** the page Hidden photos and videos says how many videos and photos were set aside in Sort imports and how much space they take. An administrator can look through them, put them back on the waiting list, or delete the ticked ones or all of one kind for good. The page asks first and names the number and the space.
- **What stays out.** The same file is not accepted again. The album's own photo is safe when its copy is deleted: only the hash of the copy's file is kept, not the fingerprint of the picture.
- **Backup.** The next run removes these files too, without the question about many removals, because the administrator has confirmed the number.
- **Checked.** Tests for the list, return, deletion, undo afterwards, the same file sent again and the backup; the page in both languages, on a phone width and a desktop width in Chrome with invented pictures.
- **Not checked.** A real family's album, a phone, a weak server with thousands of set-aside photos.

## 2026-12-28 — The checks of a pull request take less time

- **What was slow.** GitHub ran the complete suite three times for every pull request, in jobs of uneven length. The longest took 16 minutes.
- **Now** a pull request runs the suite once on Linux and once on Windows, shared by measured time. Main then runs the other Python version and a Mac. A run by hand covers every combination and belongs to each release. Windows is now checked with Python 3.14, which families can use, and no longer with 3.15.
- **The tests themselves.** Test albums get a copy of the built pages, and one test compares such a copy with the real build. Fifteen tests that ran three times run once. No other test was removed.
- **Checked.** All tests on a Mac.
- **In the album** one line changed, which the quicker tests brought to light: when two imports of a library end in the same second, the later one is named as the last.
- **Not checked.** The Python versions that only a run by hand covers, until that run is done.

## 2026-12-28 — "Check entire album" works again

- **What was wrong.** The local reader sends more scores than it used to. "Check entire album" in Privacy check took such an answer for a failure. It stopped after five photos with "Could not finish the check", whatever threshold was set. No photo was checked and none was hidden.
- **Now** it understands these answers. The threshold you set counts for every exposed part of the body. A weak sign needs a second one, as in an import. The limit for a private scene stays the one your family has taught.
- **Checked.** Tests with invented scores, and the real local reader with an invented picture.
- **Not checked.** A complete pass over a large family album.

## 2026-12-28 — Many waiting videos added or set aside at once

- **What was missing.** Videos with faces where the album is sure of nobody could only be decided one by one, and there can be hundreds after the first import.
- **Now "Videos to check" has a third group,** "Faces, but nobody the album is sure of". In all three groups you look at small pictures, tick many videos and press "Add … to the album" or "Set … aside". One Undo takes the whole step back.
- **What never goes in with a group:** a video marked private, one that looks like a document, one without a date, and one that was deleted for good. They stay, and the page says how many and why.
- **Checked.** Tests with invented videos, also Undo before and after they appear in the album, and the page in Chrome at 375 and 1280 pixels, in English and Ukrainian.
- **Not checked.** A real album with hundreds of waiting videos, phones and other browsers.

## 2026-12-28 — Fewer ordinary photos marked private, and private photos set aside together

- **What was wrong.** One weak sign was enough to mark a photo "May be intimate", so many ordinary photos from the beach or the pool waited. And after some "Safe" answers the check became too easy: a few photos that really are private lost their only sign.
- **Now a weak sign needs a second one.** A low score for an exposed part of the body holds a photo only when the separate score for bare skin agrees. A strong score still holds it alone. A photo with both signs stays held whatever was answered "Safe". The scene check asks for more bare skin than before. Waiting photos are judged by the new limits at the first start after the update. They can only lose or get the mark. Nothing is added by itself.
- **The price.** Some photos of a bare breast without any other sign pass now. No check catches everything, so look before you share.
- **Private photos in Sort imports can be ticked** and set aside together with "Set aside selected". "Select private photos" ticks all of the page. To add such a photo, each one still has to be confirmed as safe.
- **Automatic hiding** of private photos needs a new verification, because the limits are different.
- **Checked.** Tests with invented scores on both sides of every limit, and the page with invented photos in Chrome at 390 and 1280 pixels, in English.
- **Not checked.** Phones and other browsers. Videos keep their own rule.

## 2026-12-28 — Photos lose "May be intimate" after a restart too

- **What was wrong.** The album keeps the scores of each photo and a mark that says which file they belong to. The mark also held the number of the disk, and a computer may number its disks anew when it starts. Then no saved score fitted any more. New limits, learned from "Safe" answers or brought by an update, no longer reached the waiting photos, and ordinary photos kept "May be intimate".
- **Now** the mark does not depend on the number of the disk. Marks of earlier versions still count where they fit, and are renewed on the way. Waiting photos whose scores do not fit are read once more in the background after the next start. A photo can only lose or get the mark. Nothing is added or shared by itself.
- **Checked.** Tests with invented photos: a new disk number, an old mark, and scores that no longer fit.
- **Not checked.** A family album on another computer. The limits themselves are the same as before.

## 2026-12-28 — Waiting photos are judged again after the update

- **What was wrong:** Photos that already waited in Sort imports kept their old mark "May be intimate" after an update, beach and pool photos too. The new check only saw new imports, or the waiting photos when somebody opened a training round.
- **Now** the album looks at the waiting photos once more by itself, in the background, after everything else that is due. Photos that are fine lose the mark and appear under "No longer marked as private". Nothing is added or shared by itself, and an answer that a person gave stays. The photos of the album are not read again.

## 2026-12-28 — A question is not "Nothing new"

- **What changed:** On a later visit the Mac app can find only photos that the album is not sure about, for example new ones from WhatsApp. It then said "Nothing new", with these photos below. Now it says "Review possible matches" and what to do with them.

## 2026-12-28 — The Windows check has time to finish

- GitHub's Windows computers needed 25 to 27 minutes for all tests, and the check stops after 30. Two jobs now share the tests and run at the same time. Each test still runs once. Nothing changes in the album.

## 2026-12-28 — A running import no longer blocks Sort imports

- Photos of an import that is still at work are not in Sort imports yet. Before, the list offered them too early, and adding one was refused with "Wait until all files have been checked". A note says that an import is running. If an app never comes back, its photos appear after a day.
- A group goes to Old photos even if the album has written a note of its own about one of the photos. The album still checks the picture itself, its date, privacy, documents and holds before it adds anything.
- If the list is out of date, the page refreshes it by itself and keeps the ticks, names and typed dates.
- A suggested name that the album has taken back leaves the card, and the photo can be added.

## 2026-12-27 — Videos of several imports go into the album one after the other

- **Why.** On a test album with a real library the album was sure of videos from eleven imports. The first one went in. The others stopped until something else changed in the album.
- **What.** A video that enters changes the photo input, so the last check rightly lets the videos of other imports wait again. The album had already noted that there was nothing more to look at, and that note did not count this change. Now it does: after the faces are compared again, the next import follows by itself.
- **Checked.** A test with three imports, which fails without the correction. Photos are not concerned.

## 2026-12-27 — Preview 6 measured on a weak home computer

- A check for a computer with one core and 1 or 2 GB of memory: a first import, the second reading after an update, a quiet evening and restarts in the middle of the work. Nothing was lost or done twice. At 1 GB a first import used all the memory, so the recommendation stays 2 GB. The numbers are in `docs/reference/speed.md`; the check runs by hand with `weak-host.yml`.
- The known limits describe Preview 6: small copies from iCloud only with a tick, names suggested to the administrator, and the safe way back to Preview 5.

## 2026-12-27 — Forgetting a person also stops a video on its way

- **Why.** The album could have just decided to add a video with somebody's name when an administrator forgot this person. The present version asks again before it adds the video. An older version, started again on the same folder, did not.
- **Now** such a video waits again in the same step that forgets the person.

## 2026-12-27 — The album asks when it finds one person twice on a photo

- **Why.** A child whom nobody ever named can look like a brother or sister in Family. The album could then give that child the wrong name, and its own test cannot notice it.
- **Now** the album looks for photos on which two faces both surely are the same person. When that happens at two or more events, it goes on asking about this person, in photos and in videos. Recognition says why, and what helps.
- **One event is not enough,** because a mirror, a collage or a picture on the wall can also show somebody twice. An answer about one of the two faces ends the doubt for that photo.
- **After the update** the album compares all faces once more.
- **Its limit.** It finds nothing when the two children are hardly ever on one photo.

## 2026-12-27 — The way back to Preview 5 is safe

- **Why.** A backup made by Preview 6 could not be restored with Preview 5: its list of decisions had one table more than Preview 5 compares.
- **Now** that list is as it was, and the answers about who is grown-up have a check of their own. Tests restore such a backup with the real tools of Preview 5 and 5.1.
- **Hiding an import, or turning off the names of a person,** lets videos wait again at once that were just about to go in. For a hidden import that is also true for a video that somebody had just allowed: the last decision counts. An older version cannot add them then.
- **The advice changed.** The safe way back is the backup made before the update. Going back in the same folder is only for an update that fails. See [Home service](../docs/Home-service.md).

## 2026-12-27 — The Mac app looks for the family by itself at every later import

- **Why.** "Also find my family in photos without names" should be on at every import after the first one. The app took the day of the last import as the sign. One photo that did not get through keeps that day unknown, so the box stayed off, and fresh photos that Photos had not named yet were left out without a word.
- **Now** the box is on as soon as this Mac has handed over any photo. Whoever switched it off keeps it off.
- **Not checked.** A real library.

## 2026-12-27 — An answer in "Photos to decide" moves only its own photo

- **Why.** An answer planned the whole album anew. When any other event would have come out differently, the page said "Other photos would move too", and no button worked.
- **Now** an answer moves exactly the chosen photo in the events as they are stored. Other events cannot block it, and they stay as they are.
- **A photo that cannot be placed** stays in the list, and the page names its day and the reason. The others go in.
- **Undo** also works for a photo that an answer put into a home week.
- **Not checked.** How long an answer takes in a very large album.

## 2026-12-27 — Any waiting picture can go to Old photos

- **Why.** Old prints that somebody photographed again with a phone carry a wrong day: a guessed one, or the day of the second photograph. The button **Add to Old photos** was missing on many of them, so a whole group could not be moved at once, and the page asked for a capture date that nobody knows.
- **Now** an administrator ticks the pictures and presses **Add to Old photos** once. It takes every picture that is not marked as private. Names stay, the day goes. The page says first that no date is needed.
- **Undo** brings the pictures back with the day they had.
- **Not checked.** A real phone.

## 2026-12-27 — One private-looking picture no longer holds a whole video

- **Why.** A video has up to 300 pictures. In a video of a beach, a pool or water skiing one of them nearly always looked private, so most of these videos waited for a person.
- **Now** a video waits as private when a part of the body shows in two of its pictures, or when at least half of its pictures look private. Documents and screenshots hold a video as before.
- **Videos that wait already** get one second look by themselves after the update, only at the pictures that held them.
- **The second look never goes against a decision.** The video keeps its place in the list until the new decision is ready, so a backup made meanwhile holds it too. It keeps waiting, and its original stays, when a check or the smaller copy is missing, when that copy has changed, when the import was hidden meanwhile, or when an administrator took the video back with Undo.
- **The price.** A private moment of a second or two can pass. The owner chose this rule with that in mind.
- **Not checked.** The rule was chosen on the videos of one family.

## 2026-12-27 — Fewer ordinary photos wait as private, and more identity cards do

- **Why.** On photos judged one by one, the private check held most beach and pool photos, and still let a few bare ones through.
- **Private photos.** Two new descriptions of the picture decide together with the old ones: a bare small child is held by itself, and the look of the scene alone holds a photo only if the picture also looks bare. The rules for body regions stay. No answer in the album can loosen the new limit.
- **Documents.** A photo that looks like paper and like an identity card at once now waits.
- **The code** that reads a photo's place from its data moved from `uploads.py` to `photo_place.py`, unchanged.
- **Not checked.** The limits were chosen on the same photos that they were measured on. Other families may see other numbers.

## 2026-12-27 — Nothing goes into the album against an earlier decision

An adversarial review of everything that puts a photo in front of the family by itself found six ways past a decision. All are closed.

- **After an update** the album waits for its new comparison of the faces before it adds a photo or a video by itself. The same holds after a person was switched on again. Names that were given before stay.
- **A failed comparison** no longer needs a click. The next new photo or answer starts another one, and a restart tries once more. When videos cannot be compared three times in a row, Sort imports says so.
- **Hide everything from this import** also holds for photos and videos of that import that still wait. They stay in Sort imports until somebody adds them by hand or takes the hiding back.
- **Add to stacks** adds only the frames that the page has counted, not one that arrived a moment later.
- **Accept guessed dates** no longer adds a photo with a suggested name that the album has taken back since. That photo keeps waiting, and the others go in.
- **Safe to share:** a very quick click right after the photo appeared could be refused. It works now.
- **Not checked.** A real update of a family's album, a phone, and Windows by hand.

## 2026-12-27 — The album adds photos with the family by itself, also in an ordinary family

- **Why.** Before the album gives names by itself, it tests itself on the names from the photo library. That exam wanted so much evidence for each person that an ordinary family could never pass it. Every photo waited for a click.
- **The exam is shared now.** The sure names of the whole family show together that at most 2 in 100 are wrong. Each person needs only 10 events of their own. Two people whom the album confuses are both left out, and nobody else.
- **The right time.** A face is compared with examples of that person from about the same time. A good example from another year no longer takes the name away.
- **Children.** The album keeps asking about a child while another child in Family, born within three years, has fewer than 10 events with a clear named photo. This needs the child's year of birth.
- **A doubtful name.** When a name of the photo library looks like a mistake, the album asks once: "Is this really Ben?" The name in the library itself never changes. Family also says why the album still asks about somebody.
- **For builders:** `scripts/measure-names.py` shows on a copy of an album what the rules would do. It prints counts, no names.
- **Not checked.** Relatives and friends who are not in Family, children without a year of birth, and the update of a real family's album.

## 2026-12-27 — A video is no document because of one blurred picture

- **Why.** The album looks at a picture of a video every two seconds, and one that looks like a page or a screen held the whole video. Small and blurred pictures without a single word look like a screen to the reader. So most ordinary videos waited as "document".
- **Now** such a picture counts only with at least 8 words on it, or with a clear sign such as the lines of a passport, a bank card or an identity card. Photos keep their rule, and a private picture still holds a video by itself.
- **Not checked.** A video that shows a real identity card.

## 2026-12-27 — The album asks once who is grown-up

- After the first import, Overview asks "Who is grown-up?", and Family keeps the question. A person ticked there is compared with their photos of all years, not only with those of about the same time, on photos and in videos. Until now that needed a birthday, and a new family has entered none.
- The answer holds from the year of the person's first photo on. If older photos arrive later, the album asks once more about that person. For a child, the year of birth can be entered instead or left empty. The album never makes up a birthday.

## 2026-12-27 — A video that should wait does not slip into the album

Three ways past the rule for videos, found by od-astra before anybody used it:

- The answer to "Is there anybody who must stay out?" counted for older imports too, also for one with the opposite answer. It now counts only for the imports that the question showed.
- An import that was still arriving when the page was read took over that answer. It is now a new question.
- Between the decision and the moment a video appears, somebody could switch automatic naming off, and the video appeared all the same. The album now asks its whole rule again in the step that shows the video. If the answer has changed, the video waits.

**Checked:** od-astra's cases are tests now, and the tests for the last point fail on the old code. **Not checked:** real videos with real faces. Written by ODlead; nobody else has read this correction yet.

## 2026-12-27 — The apps say what really happens to a video

- Before sending, both apps promised that the family sees no video before an administrator adds it. That is no longer true with this version of the album: it adds a video by itself when it is sure of somebody of the family. The apps now say so, and keep the old sentence only for an older album. A check in each app ties the sentence to what the album announces.
- Windows: one video that changed or disappeared after the preview no longer stops all the others, also after **Resume**. The app leaves it out and names it in the summary.
- Windows: when the album is too old for scans or for photos without names, the People page says that the album needs an update, instead of hiding the choice.

**Checked:** the checks of the Mac app here, the checks of the Windows app at GitHub. **Not checked:** nobody has used the Windows app by hand. The Windows correction was written by od-astra and read by ODlead; nobody else has read the new sentences.

## 2026-12-27 — A new album says everything once

- An album that is not set up yet shows no **Add photos** in the header. **Set up album** is the one thing to do there.
- The overview of an empty album names the missing backup once, not twice.
- In the settings, **Experimental tools** is closed at first, because **Is everything ready?** below says the same. The line about the backup leads to the backup page.
- **Checked.** The page tests in both languages, and pictures of the three pages with an invented family.

## 2026-12-27 — A video with somebody surely recognised goes into the album by itself

- **Why.** Every video from the import apps waited for an administrator. After a large import hundreds of them waited, although the album knew the people in them.
- **The rule is the one for photos.** The person has passed the test on the library's names, automatic naming is on, **Got it** was pressed once, and a clear face in the video is surely this person. The checks for private content and documents found nothing, and the date is a real one. One person at two places at the same moment holds the video.
- **People to keep out.** Both apps now say whom to keep out. A video in which the album cannot rule them out waits. For videos that came without this list, also from an older app, **Videos to check** asks once for each sender and library.
- **The way back.** These videos stand in the list "Photos and videos the album added by itself", with **Back to Sort imports**. A corrected name pauses automatic naming for that person.
- **Videos that wait already** are read once more, one at a time, and only while no import is being checked.
- **Checked.** The tests of the album, the pages, the readers and both apps. 14 conditions were switched off one by one, and the tests noticed each.
- **Not checked.** Real faces, the time of the second reading on a slow computer, and both app windows by hand.

## 2026-12-27 — Six first-install friction fixes from Step 0 walkthrough

- **What changed.**
  1. `Admin → Settings`: `optional_tools()` now reports `people: 'ready'` when the live face reader is active before any photos are scanned, and displays `Active` so `Experimental tools` no longer contradicts `Is everything ready?`.
  2. `Welcome step 3` / `/api/admin/places`: deduplicated place search results by displayed label (`name`, shown `region`, `country`), keeping the city ahead of a same-named region (e.g. a single `Lisbon, Portugal` instead of two identical rows).
  3. `Welcome step 2`: added a `Remove` button on additional Person/Pet cards and visible button borders on `Add a person` and `Add a pet`.
  4. `Admin → Family` pairing-code box only (`admin-import-people.js`): added `Copy code`, `Album address`, and `Copy address` beside the 12-digit code (EN + UK), sharing `TellUs.copy` from `admin-tell-us.js` so copying works over plain HTTP too, and hiding loopback addresses (`localhost`/`127.0.0.1`/`[::1]`) behind a one-line hint on where to find the home network address.
  5. `album/setup_readers.py`: prints `OCR: Tesseract (eng) is ready.` when Tesseract is found, and prints the next `home_album.py` command on manual setup.
  6. `album/hosting/agent_upload.py`: matches family folder names case-insensitively against member IDs, display names, and aliases, while treating names or aliases shared by two or more members as ambiguous (matching nobody).
- **What was checked.** `build_locales.py`, `node --test test_locales.cjs test_welcome.cjs test_admin_import_people.cjs test_admin_tokens.cjs`, `unittest test_step0_fixes test_config test_readers test_admin_inbox`, `scripts/check-size.py`, and `scripts/check-docs.py`.

## 2026-12-27 — A new family gets through its first import without HTTPS

- **People of the first import.** Over a plain home address an app cannot create people in the album, because the password would travel unprotected. Until now it said so only at the end. Now both apps send the wanted names, and whether each is family, a relative or a pet. **Admin → Family** shows the list with one button, **Add all**. Names can be changed or left out first.
- The list gives no rights. It stays in memory, for seven days at most, and a restart or a newer list replaces it. It is never in a backup, and family visitors never see it.
- **A library that does not open.** After 20 seconds the Mac app says what to check: a question from macOS, the access to Photos, and at last a restart. **Stop** works at once, also when macOS does not answer.

## 2026-12-27 — A first import takes the whole library, and everybody with one button

- The Mac app no longer advises a short date range for a first import. The album learns the family from the whole library.
- The People page of both apps has **Include all**. It takes the people of the current search, on every page. Choices that were made before stay, also "keep out". Unnamed groups are left alone, and pets come only when pets are switched on.
- On Windows it takes only names that fit exactly one person of the album, and says how many.

## 2026-12-27 — Clearer first-install and welcome text

- **What changed.** Added small text clarifications from the fresh-install walkthrough: setup-code format hint (`8 digits (spaces optional)`), translation fallback note on Welcome step 1, clearer "change later" notes and city placeholder on Welcome steps 2 and 3, explicit Mac/Windows app name in the pairing-code instruction, `(optional)` markers plus video/app note on `/upload.html`, and next-step / Python 3.15 reminder in `album/SETUP.md`. Updated English and Ukrainian copies together.
- **What was checked.** `build_locales.py`, `node --test test_locales.cjs test_admin_tokens.cjs`, `unittest test_config test_admin_pages` (59 tests), and `scripts/check-docs.py` (51 pages, 0 problems).

## 2026-12-27 — Automatic hiding stays on while its verification still holds

- When the check for intimate photos learns from an answer, automatic hiding no longer switches off each time. It stays on while the 60 photos that an administrator verified still prove the same.
- Stricter limits keep the verified list. Looser limits shorten it, and the verification ends as soon as one of the 60 is no longer found.
- The verification also ends when somebody calls a photo of the list safe, is not sure about it or brings it back.
- The card "Private content" says in one sentence why automatic hiding is still on, or why it went off.

## 2026-12-27 — Private bare-skin tables and paired paper+ID document rule (draft)

- **What changed.** Added two separate CLIP prompt tables (`bare.f32` and `bare_small.f32`, keeping `BARE_SMALL` out of competition with the rest of `BARE`, and leaving `prompts.f32` byte-identical) in `album/privacy_worker.py` on the same vision vector. In `album/hosting/screening.py`, `bare_small >= 0.70` holds by itself (a direct hold that Safe answers cannot weaken), and a scene-only hold (`context` + `scene_confirmed`) also requires `bare >= 0.05` when those two scores are present; without them, albums keep the #783 rule unchanged. In `album/hosting/document_scores.py`, added `PAPER_ID_HOLD = 0.90` and `ID_CARD_PAPER_HOLD = 0.60` so photos with `paper >= 0.90` and `id_card >= 0.60` also wait as documents in `visual_verdict`, `probabilities`, and `verdict`.
- **Updates & checks.** Updated `scripts/rehearse-update.py` (`rehearse_reader_tables`) and `scripts/check-readers.py` so reader updates on existing albums are verified to build all seven CLIP prompt tables without re-downloading cached models. Updated `docs/parts/privacy-check.md`, `docs/reference/commands.md`, `album/SETUP.md`, and `album/hosting/README.md`. All proposed limits remain draft pending owner approval.

## 2026-12-27 — Private photo check: outdoor and private-scene tables (draft)

- **What changed.** Added two separate CLIP prompt tables (`outdoor.f32` and `private_scene.f32`, the `v3_no_bath_no_undressing` competition) in `album/privacy_worker.py` on the same vision vector, leaving `prompts.f32` byte-identical. Put all privacy hold limits in one block in `album/hosting/screening.py`: when both tables are present, hold when genitals, anus, or buttocks reach `0.25` (never weakened by Safe answers), breast reaches `0.25` (same starting limit as today; Safe answers may raise it up to `0.70`, and explicit Hide ceilings tighten it down to `0.20`), or the scene score reaches the active `context` limit (`0.40` default, learned in `[0.35, 0.55]`) with `outdoor < 0.20` or `private_scene >= 0.50`.
- **Existing albums & learning.** Albums without both tables keep the previous rule unchanged, and installed albums build the new tables on update. Waiting uploads scored before the update are re-read at most once per photo and reader (`scene_checked` persisted); published album photos are not re-read. Safe answers on outdoor photos already cleared by the new sign (or held by anus/buttocks/breast) do not loosen the indoor `context` limit. The numbers remain a draft pending owner approval.
- **What was checked.** Full album Python test suite (`scripts/run-tests.py`), `album/test_private_outdoor.py`, live `privacy_worker.py --precompute` (verifying `prompts.f32` is byte-identical) and `--scores-v1` smoke test, `scripts/check-size.py`, `scripts/check-docs.py`, and old-vs-new evaluation on 350 openly licensed ordinary photos.

## 2026-12-27 — Document check: B2* ID head, single-owner limits and counting command

- **What changed.** Moved all document and screenshot starter limits into one block in `album/hosting/document_scores.py` (`screening.py`, `uploads.py` and `video_frames.py` defer to it). Added an optional separate CLIP identity/card head (`id_card.f32`) in `album/privacy_worker.py` on the same vision vector without changing `prompts.f32` or existing `paper`/`screen` scores, plus language-resilient secondary OCR cues (digits and multilingual ID terms including Portuguese and Ukrainian, working even when Tesseract has only `eng`) for the middle `paper` band. Added `scripts/count-documents.py` to count verdicts by deciding reason on a photo folder or album copy without printing any paths, filenames or text.
- **Existing albums & learned rules.** Saved scores without `id_card` keep their previous starter decision; existing albums do not re-read published photos (only new uploads and waiting uploads get the new reading), and saved 21-weight household rules stay valid. The numbers in `document_scores.py` remain a proposal until owner approval.
- **What was checked.** Full album Python test suite (`scripts/run-tests.py`), `album/test_document_b2.py`, `scripts/test_count_documents.py`, `scripts/check-size.py`, and end-to-end live runs with `scripts/count-documents.py --rule proposed` vs `--rule legacy`.

## 2026-12-27 — The check for intimate photos learns from Sort imports

- **Safe to share** followed by adding the photo, and the two buttons of the review list, now teach the check like an answer in a private round. Several answers are needed, one click on many photos counts as three, and newer answers can correct an old one.
- The limit for a private scene learns, too, once a family has given answers of both kinds.
- **No answer loosens the limits for exposed genitals.** Their starting value is also their highest. A limit that an earlier version had raised returns to it.
- Waiting photos are judged again after the limits changed. A photo that lost the mark still waits for a person.

## 2026-12-27 — A stranger beside the family does not hold a photo back

- A waiting photo goes into the album by itself when the album is sure of at least one person of the family on it. Faces that it does not know, or cannot compare, stay without a name. Before, one such face kept the whole photo in Sort imports.
- Still waiting: photos without a full date, the same person twice, a name from before the birth, fewer people of the family than the sender asked for, look-alikes, and every photo that the checks for private photos and documents hold back.
- People to keep out are left out by the import app, before anything is sent. The album itself does not learn who they are.

## 2026-12-27 — Names on flagged photos, and old photos with a guessed date

- **What was wrong.** A photo in Sort imports that is marked "May be intimate", as a document or as a pet never reached the face reader. Its card had no suggested name, however clear the face was, and did not say why.
- **Now** the album also reads the faces on these photos, on your server as before, and only for the names on their cards. They still wait for a person: they do not appear in Confirm people, are not added by themselves and are not used to test the album. A photo that an administrator hid is not read.
- **A card without a name says why:** the album has not looked at the faces yet, or it found no face that it can compare.
- **Add to Old photos** is now also on the cards of photos whose date is only a guess (the day of saving). Before, the guessed day took the button away, and old pictures from a phone could only be added under a wrong day.
- After the update the album reads the faces of the photos that wait already. That can take a while on a small server.

## 2026-12-27 — The list of imports says what became of every photo

- **What was wrong.** "Last imports" in Overview and the list in the activity log counted only photos that are in the album already. An import whose photos all wait in Sort imports said "0 photos", as if nothing had arrived.
- **Now** each import also says how many photos wait in Sort imports, with a link there, how many the album had already, how many were set aside or removed, and how many could not be read. The same holds for videos.
- The numbers follow what happens later: a photo that is added from Sort imports moves from "waiting" to the photos of its import. Imports from before this version show them too.

## 2026-12-27 — "Perhaps your family" shows far fewer strangers

- **What was wrong.** The limit for "a face like one in your family" was measured with a small family of 5 people and 12 examples each. With as many examples as a real album has, 1 to 2 of 100 strangers' faces passed it, and 12 to 14 of 100 photos with a crowd of eight strangers.
- **Now** a face must be more alike (0.50 instead of 0.40), and the album's own named faces raise that limit, at most to 0.60, for people whom others often look like. A face that is clearly more like somebody else in the album does not count, and neither does a face that is only like somebody to keep out.
- **Measured on a public set of faces of adults** (families of 5 to 20 people, 64 to 20 examples each): single strangers 0 to 1 of 3,200 instead of 1.5 to 2.0 %, crowds at most 0.1 %. Of 1,120 photos of the family itself, one more was left out. Children and relatives are not in that set.
- The import app asks once more about the photos it showed as "Perhaps". It needs no update for this, only the album does.

## 2026-12-26 — The search for the family can look at photos that are only in iCloud

- **A tick in the preview:** a Mac that saves space keeps most originals in iCloud, and the search left those photos out. When it finds such photos it now offers **Also look at photos that are only in iCloud**. The tick starts off. The app then loads small copies, four at a time, and loads in full only the photos that will be sent.
- **In the whole library** needs the tick again, because that can mean thousands of downloads. When iCloud does not answer, the app stops trying after a few photos, says how many are missing, and tries again at the next import.
- Ticks under **Perhaps your family** also stay when you change between the chosen days and the whole library.
- **Not checked:** real downloads from iCloud, and how long thousands of them take.

## 2026-12-26 — An import goes on when Photos has changed

- **The import no longer stops for a new photo:** Send compared the whole library with the one that the preview had read. A photo that arrived meanwhile, or a face that Photos found, was enough to stop everything, and **Resume** stopped in the same way. Now the app reads Photos again and sends what was approved and is still there and allowed. New photos wait for the next import. A photo or video that is edited while the import runs waits too, and the rest goes on.
- **Keep out still counts until the last moment.** When somebody of your rules was renamed, merged or removed in Photos, nothing more is sent, and **Read Photos again** shows what changed.
- **Nothing to choose twice:** the ticks under **Perhaps your family** stay after Rules, **Start over** and a stopped import. A stopped import has a way back to the preview.
- **Videos are checked in the preview,** with a bar, instead of on an empty page before it. Photos is asked only about videos that the album does not have, six at a time. **Leave the videos for later** sends the photos without them.
- **Not checked:** a real photo library.

## 2026-12-26 — “Perhaps your family” shows people who look like it, and shows them large

- **Fewer strangers:** a photo came up there when its largest face was too small or blurred to compare, even if it was like nobody. So slides, screenshots and passers-by were offered. Now only a face that is like somebody in your family counts. On a public set of faces, none of 480 strangers came up, and shrunken or blurred faces of the “family” still did in 96 to 100 of 100 pictures.
- **Large photos:** the tiles are twice as wide, and a click opens a photo as large as the window allows. The arrow keys go on, and the space bar ticks **Belongs in the album**.
- The Mac app asks once more about the photos on which the album was not sure before. Update the album first, then the app.
- **Not checked:** a real photo library, children, and faces turned away.

## 2026-12-26 — The preview says why the search for the family is missing

- The Mac app left out **Also find my family in photos without names** without a word when the Mac had no code from the album or the album did not answer. Now the preview says which of the two it is and offers the one step that helps: **I have a code from the album**, or **Try again**. While it asks the album, it says so.

## 2026-12-26 — Preview 5.1 is released, with one correction in the Mac app

- [Preview 5.1](https://github.com/nixvvk/OurDays/releases/tag/v0.1.0-preview.5.1) is Preview 5 with a working “Use this library”. Nothing else changes, and an album of Preview 5 does not need this update.

## 2026-12-26 — A normal installer for the Mac app

- **Mac app:** the download is now a disk image, `OurDays-macOS-arm64.dmg`. Open it and drag Our Days to Applications, as with other Mac apps. From a ZIP the app stayed wherever it was unpacked. The ZIP is still made.

## 2026-12-26 — “Use this library” opens the library again

- **Mac app:** “Use this library” did nothing and said nothing, unless an earlier import was unfinished. The app was still marked as busy with finding the library, and the next page refuses to open while the app is busy. This was a fault in our app and not a missing permission of macOS. It is in the released Preview 5 as well. A test now goes through this button, for photos and for videos only.

## 2026-12-26 — A demo album that opens in the browser, without an installation

- **`scripts/export-demo.py` turns an album with an invented family into plain files** for a website: the album, the TV page and the admin page, in English and Ukrainian. A visitor can look at events, play a video and a highlight, sort waiting photos, answer "Is this Lia?" and undo it. Changes stay in the open tab; nothing is sent anywhere.
- **The demo says what it is:** an invented family, AI-generated photos, example numbers for recognition. Tools that need a server say "Works in your own album".
- **The command deletes only its own earlier export,** never another folder.
- The photos are not in this repository. Nothing is published by this change.
- Checked in Chrome at 1280 and 390 px. Not checked: Safari, a real phone and a real TV.

## 2026-12-26 — The ready Docker image starts on a home server

- **Unraid, TrueNAS and others start a program with their own user, and give it folders that everybody may read.** Our Days refused such a folder for its readers, tried again for ever, and the page stayed at "still preparing". Now it makes the folder private by itself when the folder belongs to its user. It still needs no root and no extra rights. When a folder belongs to somebody else, the message says what helps: a named volume, or the right owner.
- **A server without a screen is opened from another computer first.** As long as `OURDAYS_HOME_ADDRESS` was empty, the browser showed `{"error": "Invalid site address"}`. Now a page says in English and Ukrainian what to fill in, and the log says it once. The album stays closed for other computers until then.
- **The backup check in Docker** now shows its result on the admin page. The command in the guide has `--report-dir /data/album`.
- **A restore that does not work says why,** with the last message and the line of our code. Before, it said only "Restored service did not start".
- **Going back to Preview 5:** the guide says what happens to names that the album gave by itself, and how they come back.

## 2026-12-26 — Four findings of the review of Preview 6

- **Photos beside a video:** on a computer with 2 GB of memory, new photos no longer wait for the copy of a video, which can take hours. With 1 GB they still do, because both do not fit into memory.
- **A week joined with a trip:** a later import with photos from home in that week no longer fails at every try. These photos get a week of their own beside the trip. Preview 5 has this fault too.
- **An import of old years** no longer makes the album say that the later years are complete for a new person. The app on a new computer offers **Everything** again.
- **Words are kept:** when a photo is sent back, the last photo of an event with a name, a place or notes from a person stays, and so do these words.
- Checked: each new test fails without its correction. Not checked: a real small computer, both memory needs measured together at 2 GB, Windows by hand.

## 2026-12-26 — TV: "1 group"

- The hint under the years says "Trips & people (1 group)" when an album has one group of people, not "1 groups".

## 2026-12-26 — The newest Python: a clear answer at the first step

- The big button on python.org gives Python 3.15, and an album does not work with it yet, because ONNX Runtime has no package for it. Every start now says so before it installs anything, with the link of the right installer for this computer and the command to run after it.
- The guides name 3.12, 3.13 or 3.14 with the three links (3.13 for a Mac with Intel), and `SETUP.md` has a section "The right Python". A test fails when a guide names another version than the code.
- The demo runs on 3.15 and says that an album of your own needs another version.
- Checked: the four starts on a Mac with Python 3.15 only and with the Python 3.9 that a Mac brings along, and that the three links exist. Not checked: a real installation with the Python from python.org, a Windows computer, a Mac with Intel.

## 2026-12-26 — Overview shows the whole album at a glance

- Overview and "New photos" are one page. Photos that wait stand first as "Sort imports" with their number; otherwise the page says that everything is up to date. The menu has seven entries, and "Privacy check" and "Documents" are in Recognition. Every old address still works.
- New on the page: photos, videos, events, trips and years, the people of the album by group with the pets, the last three imports with their sender, and the time of the last backup. Each number leads to its place. "Open album" is there once.
- The list of the last imports is found by an index, so it stays quick with 20,000 photos on one processor core.
- Checked with invented data in Chrome, in both languages, at the width of a phone too. Not checked: a real phone, a screen reader.

## 2026-12-26 — Docker: one short file, and a demo in one line

- `docker/compose.yaml` starts the album from a ready image, without Git and without building. To update or go back, a person changes the version in it. `compose.yaml` in the main folder still builds from the source.
- `docker run … demo` shows the made-up family. It downloads no models, keeps nothing, takes no options and refuses to start with a volume, so it cannot open the album of a family.
- The guide begins with these two ways. A new page asks volunteers with Docker Desktop or a NAS for five minutes.
- Checked on Linux with Intel and ARM, and with Docker on a Mac without Docker Desktop: a new album, an update from Preview 5, the way back, and an own build that moves to the ready image. Not checked: Docker Desktop, a NAS, Windows. The ready image is not published yet; until then one command builds the same image.

## 2026-12-26 — The album asks once how it went

- After the first finished import, Overview asks "How did it go?" once. "Tell us" opens GitHub Discussions in a new tab, "Not now" ends the question for good, for all administrators. A quiet link stays at the bottom of the admin page.
- When an import failed, Overview offers a short report to copy: versions, the system and error codes from a fixed list. `album-service.py` and the log in Docker print similar lines after an error, and the demo ends with "What stopped you?".
- The album still sends nothing and contacts nobody. An album that already has photos is asked once after the update.
- Checked with invented data in a browser, at the width of a phone too, in both languages. The lines after a failed start in Docker were tried in a container without internet. Not checked: Windows by hand.

## 2026-12-26 — The roadmap shows what is finished

- The [roadmap](../docs/roadmap.md) and the milestones on GitHub say what is done, what is being worked on now and what comes later. Easy start and Preview 5 are closed. What was left of them is a small task of its own.
- "First families" has two steps: 10 families, then 30. Phone apps, more TVs and a hosted album wait for them.

## 2026-12-26 — Small things from a bug hunt

- An album can have a Ukrainian name only. The main language is filled from it, and Preview 5 still opens the album after going back. On Ukrainian pages the Ukrainian field comes first, and the town picker names the country in Ukrainian.
- When two administrators change the same thing, the second one is told what was changed. A hidden photo can no longer be moved out of a photo shoot, which left an event without photos.
- A film that is being made stops together with the album.
- With the keyboard, the focus stays where the work is: after a new code for a computer, after a download, and in Sort imports after "Set aside". Sort imports has one stop for each picture instead of two.
- Checked with invented data in Chrome, also at the width of a phone. Not checked: a screen reader, a real phone.

## 2026-12-26 — Updating from Preview 5, step by step

- The guide for Ubuntu, Mac and Windows now has the update commands in order, and says what to do when Git answers "You are not currently on a branch". The warning about Preview 4.4 is only for people who come from 4.4.
- The Docker guide names port 8780 before the step that needs it, says where to click for the backup, and explains the line "pull access denied" of a first start.
- An update no longer speaks of a download of 660 MB when nothing is downloaded, and the start log stops asking for a backup folder once there is one.
- The box with a new code for a computer names the port when the album uses a second one for the apps.
- Ubuntu Server without the package `dbus-user-session` can run the album as a service. When a package for Python environments is missing, the installer says which command to run before it writes anything. This second case was tried only in a test, not on a server without the package.

## 2026-12-25 — Guides and hints follow the new admin menu

- Every guide, the hints on the admin page and in both apps name the places of the new menu, for example Admin → Settings → Backup and Recognition → People → Faces in videos.
- The description of the admin page has new pictures with an invented family.
- The words of the Windows app were not looked at on a Windows computer. The version in the Microsoft Store still has the old ones.
- The page check of the invented weekend waits for the words on the page and gives Chrome a home folder of its own. On our CI Mac Chrome had stopped while it made a folder, and the check failed without any change of the code.

## 2026-12-25 — Recognition on a computer with little memory

- **The problem:** with 1 GB of memory a 4K video could end the program that made its copies, because the photo check stayed in memory beside it. The video came through at the second try, in twice the time.
- **Now**, with 2 GB of memory or less, the album unloads the idle photo check before it reads faces or makes the copies of a video, and does one heavy task at a time. New photos then wait until the copies of the video are made. Computers with more memory work as before.
- **Recommended:** 2 GB of memory or more with recognition on. 1 GB works, with little room left.
- **Measured** with 5,000 invented photos and all readers on, at 1 and 2 GB, with one processor and with a quarter of one: [the numbers](../docs/reference/speed.md#on-a-small-computer-with-recognition-on).
- Not measured: a real small server with a slow disk, and a long film on it.

## 2026-12-25 — The admin overview is quicker on a small server

- The overview no longer asks for groups of similar photos, which it does not show, and asks only for the secure connection instead of every point of "Is everything ready?". Settings still shows every point.
- The list of photos that the album added by itself answers at once while there are none.
- **Measured** with 20,000 invented photos in Docker with 1 processor and 1 GB of memory, without face recognition: the whole overview took 3.1 seconds before and 1.3 seconds with the first of these changes. The useful part is there after half a second in both cases.
- Not measured: a slow processor, and an album with face recognition on.

## 2026-12-25 — Preview 5 starts again after going back

- **The problem:** a person without a name in the main language stopped Preview 5 from starting, on the same album folder and with a restored backup of Preview 6.
- **Now** a missing name in the main language is filled with the first name there is. The page shows it once. An album saved earlier is completed at the next start, with one line in the activity log.
- Tried with an invented album that used every new thing once: Preview 5 to Preview 6 and back, on the same folder and from a backup.
- [Going back to Preview 5](../docs/Home-service.md#going-back-to-preview-5) says what behaves differently there: photo shoots, home weeks, files marked "Done", computers connected with a code.

## 2026-12-25 — The pages are checked in a real browser

- CI opens the album, one event, the upload page and every tool of the admin page in Chrome, in English and Ukrainian, at desktop and phone width. It opens the question of every tool, and edits, cancels and saves on the Family page.
- It fails on any JavaScript error, an empty page, sideways scrolling or an English sentence on a Ukrainian page. It takes about half a minute.
- **Why:** a name used in the code but declared nowhere kept questions from opening, and no other test saw it.

## 2026-12-25 — The admin page in the order a family thinks

- **A new menu:** Overview, New photos, Family, Recognition, Events & trips, Photo tools, Highlights, Settings. Old addresses still open the right page. "New photos" shows how many wait for a decision.
- **Overview** appears at once and fills in part by part. It shows only what needs a decision, the files that could not be read and a backup that needs attention.
- **Files that could not be read** are listed by name, with the reason and what to do. "Done" takes one off the list for every administrator. It deletes nothing.
- **"I keep another copy"** stops the reminder about a missing backup or one on the same disk. A failed, stalled or old backup still shows. Settings → Backup brings the reminder back.
- **Family** is a page of its own: names, library names and birthday of each person, and beside them the computers that send photos. "Edit" opens the fields. "Save changes" and "Cancel" stay in sight at the bottom edge.
- "Is everything ready?" and "How photos are counted" are in Settings. Training results are in Recognition.
- Checked with an invented family in a real browser, English and Ukrainian, at desktop and phone width. Not checked: a real phone, an album with tens of thousands of photos on a weak server.

## 2026-12-25 — The first photos of a new family

- An album that is not set up yet says "Finish setting up this album", with one button. Before, it offered to add photos that nobody could publish.
- After the first people are entered, the admin page goes straight to "Add your first photos".
- A name in Ukrainian alone is enough for a person or a pet. An album with both names looks as before.
- Files that wait in an unfinished browser upload say so and point to "Continue an upload". They used to be called duplicates.
- On a phone the name of the album has more room, and the buttons of an event are shorter in Ukrainian. The footer shows the album's own name.
- The red number beside "Just for us" counts only what needs a decision. Optional rounds stay on the admin page.
- The Ukrainian TV page translates the country. With photos of one year there is no "All years".
- **Going back to Preview 5:** see the entry "Preview 5 starts again after going back". The album fills in a missing name by itself.
- Checked with an invented family of three and 30 photos, in a real browser at phone and desktop width. Not checked: a real phone.

## 2026-12-25 — An easier first start

- The README recommends one way to start for each kind of computer. Warnings that matter only later stand where they matter.
- Setup checks the free space before it downloads anything, and counts only what is still missing.
- With the wrong Python, setup on Linux names the command that installs the right one, or says plainly to use the system's package manager. The guides and hints have the commands for Fedora.
- If the service installer finds an album that was started by hand, it says how to go on with it. If Our Days is already installed for the account, it names the update command.
- Checked: installed as a stranger in clean Linux systems and with Docker before the change; all tests after it. Not checked: a full installation with the changed files on Fedora, and Windows by hand.

## 2026-12-25 — A photo without a date of its own waits for its day

- Pictures from WhatsApp or Telegram often have no date inside. Until now such a photo went to the day it was saved, as if it had been taken then.
- Now a photo without a name in the library, whose file has no date either, waits in **Sort imports**. The card says "Date is a guess: saved on …" and fills in that day. The album still finds the people by itself.
- **Accept guessed dates** adds all photos shown there that have a name and a day, in one click. Private photos, papers and look-alikes are left out and need their own decision. Undo puts the photos back.
- Photos that already have a name in the library go in as before. A first import of a large library does not ask more than it did.
- Needs a new Mac or Windows app. Older apps and older albums work together as before.
- Checked with invented photos. Not checked: a real library with pictures from WhatsApp.

## 2026-12-25 — Old family videos can come into the album

- The album now takes videos of old phones, cameras and camcorders: 3GP, AVI, WMV, MPEG, MTS, DV, MKV and WebM. It makes a copy that every browser and TV can play, and keeps the original. Which kinds it takes depends on the FFmpeg on the server; the apps ask first.
- Pictures from tape and DVD are joined, so that everything that moves no longer has teeth.
- Such files often carry the date of an export or of a clock that was never set. The album treats it as a guess: the video waits, the day is filled in, and a person accepts or changes it.
- A new Mac app and a new Windows app send these videos to an album that takes them. They say how many have no known length, no date, or more than 4 GB.
- Checked with invented films of every kind, on this Mac and on GitHub's Mac, Linux and Windows machines. Not checked: videos from a real old phone or camcorder, and a slow home server with a long film.

## 2026-12-25 — A photo shoot is one event of its own

- "Add photos" has a new event type, **Photo shoot**. All photos of the upload go into one event on one day, also when the photographer's files carry another date or none. The album fills in the day and a title; both can be changed. The files stay as they are.
- Nothing else gets mixed in: imports, home weeks and other photos of the same day do not join a photo shoot. More photos join only when a person chooses that event.
- Names are optional there, so pictures of details without people can go in. Private papers and look-alikes still wait for a decision.
- An event that is already in the album can become a photo shoot: "This is a photo shoot" in its editor. Photos that do not belong there can be moved out into their ordinary day or week. Photos of the very first archive cannot be moved.
- The database version stays the same. Preview 5 shows a photo shoot as an ordinary event.
- For maintainers: the update rehearsal now also covers two versions with the same database version. There the older one has to open the album, not refuse it.
- Checked with invented photos in English and Ukrainian, on a wide page and at phone width. Not checked: a real photographer's delivery, a real phone.

## 2026-12-24 — The Windows app has a field for the code

- Hidden until the album offers codes: on the People page a Windows computer can be connected with the 12 digits of an administrator. The app then says for whom it sends, and asks once whether this is the same photo library as on an older computer.
- When the album refuses the computer, nothing is sent without encryption by itself. A page says why, and offers a new code.
- For everybody: with large text, all five steps on the left stay visible. Ukrainian texts now call the page for sorting «Розібрати імпорт», as the album does.
- This needs a new version of the Windows app. The one in the Microsoft Store does not have it yet.
- Checked on GitHub's Windows machine through the real window, in English and Ukrainian: an import that the album stops in the middle goes on after a new code and sends nothing twice. Not checked: a Windows PC in a home.

## 2026-12-24 — The Windows app keeps the days it could not read

- When a folder or a file cannot be opened, the Windows app no longer counts those days as imported. The next import offers them again. Until now it went on after them, and nobody noticed the missing photos. Photos and videos count apart.
- One damaged video or photo in a Google Takeout is skipped, and the rest is sent, as before.
- Hidden for now: a Windows computer connected with a code tells the album up to which day its photos and videos are complete, and a new computer can go on from there. A report that does not get through waits for the next import.
- This needs a new version of the Windows app. The one in the Microsoft Store does not have it yet.
- Checked on GitHub's Windows machine with locked folders and files, a damaged Takeout and a real album with invented photos. Not checked: a Windows PC in a home.

## 2026-12-24 — The Windows app can connect with a code (hidden)

- The engine of the Windows app connects a computer with the 12 digits of an administrator, as the Mac app does. The window does not ask for a code yet, so nothing changes for a family.
- A connected computer sends its photos and videos over the encrypted port, and only to the album that proved it knows the code. It never goes back to the open way by itself, also when the port is closed, the certificate is another one or the computer was removed.
- Windows protects the key for the person who is signed in. The key and the addresses of an album stand in one file, so one cannot get lost without the other. If that file cannot be read, nothing is sent until there is a new code or the person chooses to send without a name.
- Checked on GitHub's Windows machine, also against a real album with invented photos. Not checked: a Windows PC in a home, two computers with a firewall between them, and the key after an update of the app from the Microsoft Store.

## 2026-12-24 — Short home events come together by week

- Short everyday events at home now join their week in "Homes and trips", also when they have stacks, similar photos, a chosen cover or videos. Until now those stayed apart, so a week at home could fall into pieces of two or three days.
- Nothing moves by itself. Overview offers it once, the preview shows what would change, and one Undo brings everything back, also after the album has made stacks and covers of its own in between.
- Events that a person changed stay as they are. So does an event across two weeks when a stack or a group of similar photos would be cut in two.
- When two chosen covers meet in one week, the newest stays. The other one comes back with Undo.
- A home event that is alone in its week gets the address of that week. An old bookmark to it no longer opens it.
- Checked with invented photos and videos on a real album database. The line in Overview takes 4 ms with 20,000 photos on a fast computer, 40 ms at worst. Not checked: a real family album.

## 2026-12-24 — The Mac app finds the family in photos without names (hidden)

- The preview of an import from Apple Photos has a new box, "Also find my family in photos without names". It shows how many photos show the family, and those are sent too. "Send to album" works at any time; the next import looks at the rest.
- The box is on for a later import and off for the first one, where the names come first. The person can also search the whole library, which may take several imports.
- Photos on which the album is not sure wait under "Perhaps your family". Nothing is chosen there. What the person chooses goes to Sort imports, and all others stay on the Mac.
- Only a computer connected with a code has this box, and no album offers codes yet. Everybody else keeps "Also send the photos without a name".
- In Ukrainian the app now calls Sort imports by the name that the album shows.
- Checked with invented photos and an invented album. Not checked: a real photo library, and how quick the window stays with 20,000 real photos.

## 2026-12-24 — The album can say whether a photo without names shows the family (hidden)

- A connected computer can show the album small copies of photos without names. The album answers "family", "unsure" or "no" for each, never a name. The Mac app has the engine for this but no window yet, so nothing changes for a family.
- The Mac drops photos without a face itself. The copy has no place, camera or other detail of the photo, and nothing is downloaded from iCloud for a question. The Mac keeps the answers, so it can stop and go on later.
- The copies stay in memory. The album keeps no copy, no face print and no answer. New photos go first, and one computer can ask about 10,000 photos a day.
- An album without the face reader starts as before.
- Measured on a public set of faces: none of 2,250 strangers was taken for family, 10 were "unsure". Of the family's own faces with at least 10 examples, 85 in 100 were found. Children, relatives and crowds were not measured.

## 2026-12-24 — The album names people it knows well on new photos

- The album learns people from the names in the photo library and tests itself on them. It names a person by itself only after about 150 different events with this person and 600 with others, without too many mistakes.
- A waiting photo then goes into the album by itself when the album is sure of every face on it. "Photos the album added by itself" lists them, and each one can go back to Sort imports.
- Nothing moves before an administrator has read the first announcement and pressed "Got it".
- Measured on a public set of faces: none of about 5,700 strangers got a family name. Children and relatives who are not in the album were not measured.

## 2026-12-24 — "Nothing was sent" says why, and what to do (hidden)

- When a connected Mac cannot reach its album the safe way, a page gives the reason and the ways on: try again, enter a new code, or send without a name. A computer that was removed sees the field for the code at once.
- "Send without a name…" asks once more when the album has no HTTPS. When another album answers at the address, the question says so.
- When the last connected computer is removed, the app says that the album does not answer, because the encrypted port is closed then.

## 2026-12-24 — The Mac window takes a code and greets a connected person (hidden)

- One quiet line, "I have a code from the album", opens the field for the 12 digits. It is there only when the album takes codes. No album offers them yet.
- A connected person sees at the start for whom this Mac sends, up to which day the photos are in the album, and one button. The button reads the library and goes straight to the preview with the number of new photos and videos. People opens first only when somebody new has a name, or when nobody has looked at the people of this library yet.
- On a new computer the app asks once whether this is the same photo library.
- Not tried: a real code between two computers, and a signed app after an update.

## 2026-12-24 — The Mac app can connect with a code (engine only, no screen yet)

- The engine of the Mac app connects with a code of 12 digits, keeps its key in the Mac's Keychain and sends over the encrypted port. It never goes back to plain HTTP by itself. If the album does not answer or another one answers at its address, it sends nothing and says why.
- It tells the album which days an import covered. On a new computer it can go on 30 days before the last day of the old one.
- No screen offers this yet, and without a code the app sends what Preview 5 sends.
- Not tried: the Keychain with two signed versions of the app, two computers, and the window with a key.
- `check-proxy-and-headless.py` lets nginx and Caddy listen only at its own test address. Before, it failed when GitHub's machine used port 443 at another address.

## 2026-12-24 — The album knows who sends and up to which day a library is complete (not visible yet)

- **Why:** on a new computer the import app will go on from the last day that arrived, and it does not have to be asked.
- A connected computer sends with its key. The photos then belong to its person, whatever the app says. An administrator can disconnect it at any moment.
- The album moves the day itself, and only when all files of the import have arrived and were checked. A broken connection or a damaged photo holds the day. In doubt the next import looks at a few days again.
- Whoever leaves the family list loses computers, codes and days at once. When two entries of one person are merged, they go to the one who stays.
- Sending without a code works as before. A test sends what the engine of Preview 5 sends and compares the answers.
- No app uses this yet. Not tried: a real app with a key, two computers.

## 2026-12-24 — A computer can be connected to a person of the album (first parts, not visible yet)

- **Why:** in Preview 6 the album will know who sends the photos and up to which day a library is complete. For that a computer needs a code and a key, and they must not travel over plain HTTP.
- The album opens a second, encrypted port for the import apps when an administrator makes the first code, and closes it when no code and no computer is left. Its certificate is made by the album itself. Pages, photos and the admin page do not answer there.
- A computer connects with a code of 12 digits. The app and the album each prove that they know the code and mean the same certificate.
- An administrator's page under Family makes the code and lists the computers of each person, with their names. A computer that can no longer reach the album after a restore, or after the album got HTTPS of its own, is shown as "needs a new code".
- The page is hidden and no app asks for a code yet, so nothing changes for a family.
- **Docker:** `compose.yaml` publishes port 8780 as well. If another program uses it, or if the album itself runs on 8780, set `OURDAYS_APPS_PORT` in `.env` before the update. Otherwise the album does not start.
- Not tried: two separate computers, the firewall question, and Windows by hand.
- `run-tests.py` now finds a missing encoding on every computer, as CI does.

## 2026-12-24 — People results wait while a restore has Forgets to repeat

- **Why:** a backup can be older than a "Forget this person". The album then stops recognition until an administrator has chosen what to do. **People results** did not stop: they still showed the photos on which the forgotten person had been found or confirmed.
- Until the choice is made, confirmed, found and waiting names answer `409`, and so do "This isn't Ben" and its Undo. The family list and the names from the photo library stay visible.
- Not tried: a real restore with a later Forget. The test sets the lock by hand.
- Preview 6 has a plan for the import contract: how a computer is connected to a person of the album, and how the album keeps up to which day a library is complete. Nothing of it is built.
- The roadmap says that Preview 5 is released.

## 2026-12-23 — Ready for a release with a signed Mac app only

- **Why:** the Windows app of Preview 5 comes through the Microsoft Store, after Microsoft's review. The album and the Mac app do not wait for it.
- `package-preview.sh` makes only the Mac ZIP with `OURDAYS_MAC_ONLY=1`.
- The known limits and the code signing policy say who signs what from Preview 5 on, and that the Windows app of Preview 4.4 still sends photos, but no videos.
- The roadmap has a new milestone, Preview 6: people of the album.

## 2026-12-23 — Sort imports fills in the names the album is sure about

- **Why:** photos from messengers arrive without names. The album often knew who was in them, but the page did not say so, and every photo had to be named by hand.
- **What changed:** names the album is sure about are already chosen on the card and marked with ✦. A click takes a name out. Names it is not sure about are only listed, with the number of faces that have no sure name. **Select photos with suggested names** selects all such photos on the page, and **Add selected** adds them. Nothing is sent before that button. The album remembers which names were its own suggestions and does not learn from them.
- **Not in it:** videos, private photos and documents, and names without a click.
- **Checked:** 14 new tests, and adding photos in headless Chrome in English and Ukrainian. **Not checked:** Safari, a real phone and real faces.

## 2026-12-23 — The Windows app asks one question less about videos

- The box "I've checked which videos may be sent" is gone, as on the Mac. The preview says beside the number of videos that people rules do not apply to them.

## 2026-12-23 — Date fields in the Windows app can be read

- A date field shows the date or its hint, never one over the other. The hint is in the language of the app.
- The app no longer says "Finish the photo import before adding videos" right after connecting when no import is unfinished.

## 2026-12-23 — An event takes its place from its photos

- An event no longer says "Location not yet set" when some of its photos have coordinates. It shows the place of the home when most of them were taken there, else the city, island or region, else the country. This also helps events that are already in the album.
- Nothing is written to the photos, a place that somebody gave stays, and a hidden photo does not give its place away.

## 2026-12-23 — Family says plainly how to give a library name to another person

- The section in **Family** for a photo library name that is tied to the wrong person now asks **Take from**, **Which name from the photo library** and **Give to**, and says that all photos with that name go along. What it does has not changed.

## 2026-12-23 — Two questions fewer before a Mac import

- **What to import** is now on top of the People page. Before, it was a page of its own with nothing else on it.
- The box "I’ve checked which videos may be sent" is gone. The preview shows how many videos go, says that the rules for people do not apply to them, and nothing is sent before **Start**.
- The number of matching photos on People names the days that it counts.

## 2026-12-23 — The Mac app can send new photos that have no names yet

- The preview has a tick for the photos of the chosen days in which nobody has a name in Photos. The album looks for the family in them, so a family does not have to wait until Photos on that Mac has found everybody. It is off at first and never takes the whole library.
- The rest is as for photos without names from a folder: what the album cannot place waits in **Sort imports**. A photo with a named person who is not included still stays out.

## 2026-12-23 — The Mac app finds the library by itself, says why new photos stay out, and answers at once

- The Mac app offers the Photos library whatever the language of the Mac. It looked only for the English name, so on other Macs the family had to drag the library from Finder. With several libraries it still asks.
- When the chosen days have photos that only the rule about people keeps out, the preview says how many, why, and shows the newest ones. Until now an import could say that nothing is left to send on a day full of new photos.
- After an import with an older app, every click and every typed letter waited for seconds on a large library: the day of the last import was worked out from a text for each sent photo. It is worked out from the latest moment now. On an invented history of 25,000 photos this took 2.2 seconds before and 1 millisecond after.

## 2026-12-23 — Undated photos are added together

- In **Sort imports**, dates typed for photos without a capture date stay when another photo is added. Before, each added photo emptied the date fields of the others.
- **Add selected** now accepts typed dates. It stayed off when one selected photo had come without a date, for example from Telegram.
- One date can be given to every selected photo that has none. The text beside the button says what is still missing.

## 2026-12-23 — Windows app: an unusable file no longer holds the day

- A photo or video that the album can never use holds the day of the last import once. From the next import on it no longer does. A file that failed for another reason, for example a broken connection, still holds it.
- Another photo or video under a file name that the album had before is sent. A camera that starts counting again made the app skip new videos as already in the album.

## 2026-12-23 — Photos that got a name after the last import

- Photos often finds a person days after the picture was taken. Rules in the Mac app now says how many photos from the 30 days before the last import match and were never sent, and "Include them" adds them to this import.
- A photo or video that the album can never use no longer keeps the next import from moving on in the Mac app.

## 2026-12-23 — The Windows app goes on from the last import

- The Windows app remembers the day of the last import too, with the same rules as the Mac app: photos and videos have a day each, and the day moves only over what was really handed over.
- A new Google Takeout usually comes in a new folder. The app then says how far another export for this album went and offers to start there. It never sets that day by itself.

## 2026-12-23 — The Mac app has four steps

- The question "Anyone else to keep out?" is gone. You choose who stays out on the People page, and a line there says what to do about somebody who has no name yet.
- For a plain folder, the tick that you checked it is now in Rules.

## 2026-12-23 — The Mac app goes on from the last import

- The Mac app remembers the day of the last import and begins the next one there. Photos and videos have a day each, and you can always choose another date.
- The day moves only over what was really handed over. It stays when an import was stopped, when something failed or when a photo or video was only in iCloud. After a restart in the middle of an import, videos that were not sent keep their day.
- A line says when you allow more people than last time, because their older photos need "Everything".

## 2026-12-23 — Sharp icons and text in the Windows app

- The Microsoft Store package has its icons in every size that Windows asks for, also for the taskbar in light and dark.
- The Windows app stays sharp when its window moves between screens with different scaling.

## 2026-12-23 — Sort imports opens faster when many documents wait

- **Sort imports** no longer asks the database again for each document that waits. With 2,200 of them it opened in 0.33 seconds instead of 2.4 on a fast computer. A document held as private is still never offered.

## 2026-12-23 — A package of the Windows app for the Microsoft Store

- GitHub builds the Windows app as a package for the Microsoft Store and tries it: install, a whole import, going on after a stop, the demo, and Microsoft's own test. Nothing is sent to the Store by itself.
- The Store app finds the import history of the app from the ZIP file, so it does not send the same photos again.

## 2026-12-23 — Correct the names of a video later

- "Videos to check" lists the videos in the album in which nobody is named, and those with names that an administrator chose by hand. Change the names there and press **Save names**. The video stays in its event.
- **Correct names** does the same at a video in the results of a person.
- A name from the import or from a face is corrected where it was made. A correction has no Undo, but it is in the change history.

## 2026-12-23 — Leave out the videos from WhatsApp

- The previews of the Mac and the Windows app show **Where they came from**: how many videos have a file name from WhatsApp, and how many come from an app that is not known. Take out a tick, and those videos are not sent.
- The choice is remembered for each album and can be changed before every import. It stays on your computer: the album never hears of it.
- Only the name of the file tells the app. A renamed video, and most videos that an iPhone saved from a chat, are under **App not known**.

## 2026-12-23 — Sort out videos without the family, many at once

- "Videos to check" has two new lists: **No face found** and **Only people outside the family**. They show small pictures, and nothing is ticked at first.
- **Set aside those I ticked** is one step, and one **Undo** brings all of them back for 30 days. After that their files are deleted.
- A video that is not read yet, or could not be read, is in neither list. Somebody seen from behind can still be in a video without a found face, and the page says so.
- After Undo the album first looks for faces in these videos again, then they come back to their list.

## 2026-12-23 — Name the people on the card of a video

- In "Videos to check" every card has the names of the family. Choose who is in the video and press **Add to album**, also when the album found no face.
- The card says how far the search for faces is: not ready yet, no face found, or how many faces wait for a name, with a link to the faces of that video.
- A suggested name is chosen from the start and marked. It is saved only with that button. A name from a card teaches the album nothing about faces.
- After the video is in the album, such a name can be taken back only with **Undo**, while that is the last step.

## 2026-12-23 — The Windows app shows its counts in Ukrainian

- The counts of a scan on the second page of the Windows app are in Ukrainian when the window is.

## 2026-12-23 — The Windows app has a demo

- "Try the demo" on the first page of the Windows app goes through a whole import with an invented family and drawn photos. It needs no album and no photos.
- Nothing is sent and nothing is saved: the window of the demo has no network, and an unfinished import on the same PC stays as it is.
- The demo has no videos. It is not checked by hand on a Windows PC yet.

## 2026-12-23 — The signing page tells the new plan

- **What:** The code signing page and the roadmap say that Preview 5 is planned with a Mac app signed with an Apple Developer ID, and with a Windows app from the Microsoft Store. The ZIP for Windows stays unsigned.
- **Why:** SignPath Foundation declined the first application. The owner chose the Microsoft Store and wants Preview 5 to wait for it.
- **Checked:** Apple accepted a signed trial build of the Mac app without remarks, and macOS accepted a copy marked as downloaded. **Not checked:** another Mac. There is no Store package yet.
- **Requested by:** owner. **Done by:** Claude.
- **Deployed:** Documentation only.

## 2026-12-23 — The import app says what is missing before Preview

- **What:** With videos, the Mac app says beside the Preview button what is still missing: the address, Connect, an update of the album, "At least one", or the box to tick. A press on the line scrolls there. With "Videos only" the page speaks of videos, and the connection part is in Ukrainian too. The Windows app names an album that is too old and scrolls to the box.
- **Why:** In the trial of Preview 5 the owner met a grey Preview button twice. Nothing said that the album was not connected, or that the box to tick was below the edge of the window.
- **Checked:** The wizard checks go through each state in both languages, and the page was drawn at the smallest and the usual window size. What may be sent did not change. **Not checked:** a click with a real mouse, VoiceOver and a real album. The reasons that the album itself gives are in English only.
- **Requested by:** owner. **Done by:** od-dev, reviewed by Claude.
- **Deployed:** With Preview 5.

## 2026-12-23 — The Mac app connects for videos only

- **What:** With "Videos only", Connect works again for somebody who chose people for photos before. The checks of the wizard now run on GitHub too. The code signing page says that SignPath Foundation declined our first application.
- **Why:** "Videos only" reads no people from Photos. The saved rules for people then had no cards, the app took that for a damaged library, and Connect did nothing and said nothing. The owner found this in the trial of Preview 5.
- **Checked:** A new check failed before the correction and passes now. The real wizard connected to an album on this computer with saved rules and sent three invented videos. For photos, missing cards still stop everything. **Not checked:** a real Photos library.
- **Requested by:** owner. **Done by:** Claude.
- **Deployed:** With Preview 5.

## 2026-12-23 — One command brings the album back after a power cut

- **What:** When the power fails during an update, or when its window is closed on Windows, `python3 scripts/album-service.py recover` brings the album back as it was before the update. If the new version already ran for the family, it stays. The command deletes nothing, can be repeated, and stops when the copy is not whole. After an installation that was cut off it says how to begin again. Every other command names it, and the guide has a part "When something goes wrong".
- **Why:** After a power cut the album stayed closed, and the way back was work by hand that a family cannot do.
- **Checked:** A real service on Linux with 20,000 invented photos, killed at 12 points of the update from 4.4, and the virtual computer switched off hard six times: 4.4 came back each time. In five of the six cases every photo was checked. All tests on the Mac mini. **Not checked:** Windows by hand, a real update on a Mac, a real computer that loses its power.
- **Requested by:** owner. **Done by:** od-dev, reviewed by Claude.
- **Deployed:** not yet, no release has it.

## 2026-12-23 — An update goes on when its terminal closes

- **What:** Closing the terminal or losing the SSH connection no longer cuts off an installation, an update or a removal on macOS and Linux. `status` names the result of the last update. One Ctrl+C brings the version from before back, and a second one can no longer leave the album closed. The update says how much space its temporary copy needs before it downloads anything.
- **Why:** A lost connection during the pause of an update left the album closed, and every command only said that a file exists. The same happens in Preview 4.4 and before.
- **Checked:** 14 interruptions of a real service on Linux with 20,000 invented photos: one version ran each time, with all photos. All tests on the Mac mini. **Not checked:** a real SSH connection that drops, a real update on a Mac or on Windows.
- **Requested by:** owner. **Done by:** od-dev, reviewed by Claude.
- **Deployed:** not yet, no release has it.

## 2026-12-23 — The update from Preview 4.4 is rehearsed, and the way back too

- **What:** A rehearsal on a clean Linux computer installs Preview 4.4 as a service, adds photos and edits, updates to the new version, turns videos on, breaks an update on purpose, and goes back to 4.4 from a backup. The guide has a short list to read before an update.
- **Why:** Preview 5 changes the database. A family has to know before the update that a backup is the only way back.
- **Checked:** All five steps passed at GitHub, everything was there afterwards, and 4.4 left the new database untouched. **Not checked:** a large album, a Mac, Windows.
- **Requested by:** owner. **Done by:** od-geminy, reviewed by Claude.
- **Deployed:** not yet, no release has it.

## 2026-12-23 — The installer takes a port that was just left

- **What:** After an album is removed, a new one can be installed on the same port at once. Before, the installer called the port in use for about a minute.
- **Why:** The rehearsal of a restore on a clean Linux computer stopped there, right when a family wants its album back.
- **Checked:** A test with a port in use, which is still refused on a Mac too, and a port that was just left. **Not checked:** Windows, where nothing changes.
- **Requested by:** owner. **Done by:** od-geminy found it, Claude corrected it.
- **Deployed:** not yet, no release has it.

## 2026-12-23 — Preview 5 for the album and both import apps

- **What:** The album, the Windows app and the Mac build report Preview 5. The README, the list of functions and the known limits describe videos: the rules for people that do not apply to them on a Mac, time, memory and formats. They also say that the database changes and that going back needs a backup.
- **Why:** The release candidate for the trial on a real family album.
- **Checked:** All tests on the Mac mini. **Not checked:** real family videos.
- **Requested by:** owner. **Done by:** od-geminy and Claude, reviewed by Claude.
- **Deployed:** not yet, the release needs the word of the owner.

## 2026-12-23 — The apps say which videos are in a format the album does not take

- **What:** Before sending, both import apps count videos in formats such as AVI, 3GP or MKV and name the formats. They only count them and never open them. The video guide says what to do meanwhile.
- **Why:** Old family videos are often in such a format, and they stayed behind without a word.
- **Checked:** The import checks of both apps with a Takeout, its ZIP parts and an ordinary folder. **Not checked:** the new line in the real windows of both apps, and such a video inside Apple Photos.
- **Requested by:** owner. **Done by:** od-dev, reviewed by Claude.
- **Deployed:** not yet, no release has it.

## 2026-12-23 — No video is left out in silence

- **What:** Both import apps say how many videos they leave out, and why: Google sent no clear details, the file cannot be read, or its length is not known. One unreadable video no longer stops the whole search on a Mac. “Files still waiting” counts videos in preparation, and the Overview shows how many faces in videos wait for a name. The pages say “photos and videos” where both are meant, and the check of a person is now the “accuracy test”.
- **Why:** An invented family lost a video without a word.
- **Checked:** The import checks of both apps, the whole way with the real models, and the changed pages in Chrome at phone and computer width in both languages. **Not checked:** the new lines in the real windows of the apps, Safari, a real phone.
- **Requested by:** owner. **Done by:** od-dev, reviewed by Claude.
- **Deployed:** not yet, no release has it.

## 2026-12-23 — The checks of the Windows app are split by subject

- **What:** `windows/Checks/Program.cs` had 5,339 lines. It is now the list of what runs, and each subject has a file of its own.
- **Why:** Whoever changed one check had to read all of them, and two builders could not work there at once.
- **Checked:** Every line is still there, except the headings that had to change. The same 24 checks run on Windows in the same order.
- **Requested by:** owner. **Done by:** od-geminy, reviewed by Claude.
- **Deployed:** checks only.

## 2026-12-23 — The way of a video, walked as a new family

- **What:** The admin page calls videos videos, a hidden one can be watched before it is returned or deleted, and the lists for videos lead to each other. “Is everything ready?” says whether the album takes videos, and why not. Buttons of these parts are at least 44 px high on a phone.
- **Why:** Every page was tested alone. An invented family went the whole way from the import to the TV for the first time.
- **Checked:** The whole way in Chrome at 375 and 1280 px, in English and Ukrainian, with drawn people. A TV page with the arrow keys. An album without FFmpeg. **Not checked:** a real phone or TV, Safari, Windows, and every admin page in Ukrainian.
- **Requested by:** owner. **Done by:** od-dev, reviewed by Claude.
- **Deployed:** not yet, no release has it.

## 2026-12-23 — A ready Docker image can be built and checked, and is not published

- **What:** A workflow that starts by hand builds the image for Intel and ARM, checks exactly these two images with the whole Docker journey, and lists what is inside. Publishing is a separate step behind a second confirmation, and it takes the checked images instead of building again. The Linux installation can also be rehearsed with the real reader files.
- **Why:** Today every family builds the image on its own computer. With a ready one, Docker is enough. Whether and when to publish is the decision of the owner.
- **Checked:** Both images: photos, backup, restore, another port, HTTPS and callers from outside. No models are inside. About 240 MB to download. The Linux installation with the readers took 32 s at GitHub, 765 MB of downloads and 1.7 GB of space. **Not checked:** the publishing step itself, and the new workflow, which can only start from `main`.
- **Requested by:** owner. **Done by:** od-geminy, reviewed by Claude.
- **Deployed:** nothing is published.

## 2026-12-23 — The Docker check keeps sign-ins the way a browser does

- **What:** The check in Docker remembers every cookie of the album, not only the first one. It now also runs before a merge when the sign-in code changes.
- **Why:** After two albums got their own sign-in, the check moved the album to another port and called itself signed out. A browser sends both cookies there and stays signed in.
- **Checked:** A test for the moved port. **Not checked:** a real browser at a changed port.
- **Requested by:** owner. **Done by:** Claude.
- **Deployed:** checks only.

## 2026-12-23 — The examples for an own web server run on a clean Linux computer

- **What:** A check on GitHub takes the nginx and Caddy examples out of the docs page and runs them in front of a real album with invented photos. It also follows the steps for a Linux account without a desktop.
- **Why:** Nobody had run these instructions, and a wrong line could let people outside the home in (GitHub issues 298 and 299).
- **Checked:** With both web servers: pages, sign-in, a photo of 7 MB, and an address outside the home is refused, also with a false forwarding header. The album without a desktop answers again after its service restarted. The examples needed no change. **Not checked:** a restart of the whole computer, the firewall rules, IPv6, and other versions of nginx and Caddy.
- **Requested by:** owner. **Done by:** od-geminy, reviewed by Claude.
- **Deployed:** docs and checks only.

## 2026-12-23 — Two albums on one computer keep their own sign-in

- **What:** Each album has a sign-in cookie with its own name, so signing in to one no longer signs the other out. The old name is still sent, because the Windows app of Preview 4.4 knows only that one. The docs have examples for nginx and Caddy in front of the album, firewall rules, and the steps for a Linux account without a desktop.
- **Why:** Browsers share cookies between the ports of one computer (GitHub issues 298, 299 and 301).
- **Checked:** Two albums in one browser, signed in and out in either order, and the way of the old app, in tests over HTTP. **Not checked:** the examples for nginx, Caddy and the firewalls have not run anywhere; the released Windows app itself.
- **Requested by:** owner. **Done by:** od-geminy, reviewed by Claude.
- **Deployed:** not yet, no release has it.

## 2026-12-23 — A slow computer has enough time for videos and for pages of text

- **What:** The album waits longer before it gives up on a check. Looking for faces in a one-hour video may take 10 hours, reading the text of one photo 5 minutes. Three other limits are longer as a precaution. `check-videos.py --slow` measures videos on the slower cores of a Mac.
- **Why:** On a computer four times slower than those cores, a good video or a photo of small print would have looked broken.
- **Checked:** The album tests, four of them new, and two whole runs of the measurement with invented films. One minute of 1080p takes 1.5 to 2.5 minutes there, one of 4K 2.5 to 3.5 minutes. **Not checked:** a real small computer, an old disk, little memory, a crowd in a video, Windows.
- **Requested by:** owner. **Done by:** od-dev, reviewed by Claude.
- **Deployed:** not yet, no release has it.

## 2026-12-23 — One clear way to install the album in the docs

- **What:** One table says what a family needs before the start, and the other pages link to it. A second table says which settings can wait for the Admin page. New: what to do when the computer has only one disk. The advice to write an own startup job is gone, because the installer does it.
- **Why:** The pages were written at different times and contradicted each other (GitHub issue 300).
- **Checked:** Each point of the issue against the code, the commands that need no installation, all links. **Not checked:** a whole installation by hand on Linux or Windows, and how long it takes.
- **Requested by:** owner. **Done by:** od-geminy, reviewed by Claude.
- **Deployed:** the pages are read on GitHub.

## 2026-12-23 — The tests of the Admin page are in twelve files

- **What:** `album/test_admin.py` had 11,093 lines. Its classes are now in twelve files by subject, without a changed line inside them.
- **Why:** Whoever changes one page had to open all of it, and two people often changed the same file.
- **Checked:** The same 454 tests before and after, each class compared line by line, and the whole run. **Not checked:** nothing else, only tests moved.
- **Requested by:** owner. **Done by:** od-geminy, reviewed by Claude.
- **Deployed:** not needed, only tests.

## 2026-12-23 — The import of videos on Windows is checked against the real album

- **What:** GitHub runs the import engine of the Windows app against the real album with real FFmpeg, on Windows. An invented Google Takeout has a video to send, one to keep out and one without a label. The import stops in the middle of a video and goes on. A second import sends nothing.
- **Why:** Until now each side was tested on Windows against a stand-in, and nobody in the team has a Windows computer.
- **Checked:** The check itself on GitHub, in half a minute. It found no fault in the app. **Not checked:** the window of the app by hand, the real privacy check on Windows, faces, videos from a phone.
- **Requested by:** owner. **Done by:** od-geminy, reviewed by Claude.
- **Deployed:** not needed, only a check.

## 2026-12-23 — A guide for families: videos in the album

- **What:** One page says what the album does with a video, what it needs, how to send videos, how long it takes, how to check them and name people, what a backup holds, and what does not work yet.
- **Why:** No guide explained videos.
- **Checked:** Every number and the words of the buttons against the docs. **Not checked:** the steps by somebody who has never seen the album.
- **Requested by:** owner. **Done by:** od-geminy, reviewed by Claude.
- **Deployed:** not yet, no release has it.

## 2026-12-23 — The album suggests who is in a video

- **What:** A face in a video can have the question whether it is the right person, with one button for yes. The album compares it with the confirmed faces of photos and other videos. Two people who look alike give no suggestion, and nobody is suggested before their birth. A suggestion is never a name. It is found in the background, after the photos.
- **Why:** Naming faces in many videos by hand is slow.
- **Checked:** The album, recognition and page tests with invented faces. od-dev ran the whole way of a video with the real face reader and drawn people. Comparing 8,000 faces in videos with 10,000 in photos takes about a second on a Mac. **Not checked:** how good the suggestions are on real faces, Windows, a small computer.
- **Requested by:** owner. **Done by:** od-dev, reviewed by Claude.
- **Deployed:** not yet, no release has it.

## 2026-12-23 — Automatic names in videos stay, and new videos get them

- **What:** After an administrator answered at least 100 questions about one person without a mistake, that person can be named in videos by the album. More names no longer end such a check, and new videos are covered while the answers still prove the limit of 1%. The names can be turned off at once. A corrected mistake pauses them for that person.
- **Why:** Before, one more name for anybody took all automatic names in videos away.
- **Checked:** The album and page tests with invented faces, and the page in Chrome in both languages. **Not checked:** a passed check with the real face reader, which needs 100 videos of one person; real faces; Safari.
- **Requested by:** owner. **Done by:** od-dev, reviewed by Claude.
- **Deployed:** not yet, no release has it.

## 2026-12-22 — Names from videos count as confirmed

- **What:** A person named in a video counts as confirmed on the page of that person, not as a library tag. A family member who is named only in a video can no longer be removed by mistake. The apps, the page Videos to check and the guides say how people in videos are named. The check of the whole way of a video now uses the real face reader and two drawn people.
- **Why:** The album can name people in videos now, and its texts still said that it cannot.
- **Checked:** The album and page tests and the checks of the Mac app. od-dev ran the whole way with the real face reader on a Mac: 7 to 10 seconds for each minute of video, 385 MB at most. **Not checked:** faces from a real camera, a small computer, the changed texts in the Windows window and in a browser.
- **Requested by:** owner. **Done by:** od-dev, reviewed by Claude.
- **Deployed:** not yet, no release has it.

## 2026-12-22 — The list of faces in videos gets shorter as you work

- **What:** Faces in videos has four lists: waiting to be named, with a name, not a family member, and videos to add. A face leaves the first list when it has its name. A stranger can be put aside and taken back. Most answers can be undone. The faces that are seen longest come first. A video allowed under Videos to check keeps the names that were saved for it, and a video without a day is no longer lost between the lists.
- **Why:** An administrator should see what is still to do.
- **Checked:** The album and page tests, and the page in Chrome at phone and desktop width, in both languages, with drawn pictures. **Not checked:** Safari, a real phone, faces from a real video.
- **Requested by:** owner. **Done by:** od-dev, reviewed by Claude.
- **Deployed:** not yet, no release has it.

## 2026-12-22 — People filters, pages and the TV count videos rightly

- **What:** The count beside a person names photos and videos apart. On a person’s page for administrators a video plays. On the TV, an event keeps a photo as its cover while one is left. A name that is added or taken away later changes all of them.
- **Why:** Now that videos can have names, they must be found by them.
- **Checked:** The album and page tests, and the album, person and TV pages in Chrome, in both languages. **Not checked:** Safari, a real phone, a real TV.
- **Requested by:** owner. **Done by:** od-dev, reviewed by Claude.
- **Deployed:** not yet, no release has it.

## 2026-12-22 — Videos that wait for two family members can be added by hand

- **What:** Videos to check can show the videos that wait until two family members are named in them. An administrator adds one or all on a page, and can undo it. The page says that the rule of two is then not checked.
- **Why:** Without this they could wait for ever when the album does not know the people in them.
- **Checked:** The album and page tests, and the page in Chrome at phone and desktop width, in both languages. **Not checked:** Safari, a real phone, the new sentence in the running Mac app.
- **Requested by:** owner. **Done by:** od-dev, reviewed by Claude.
- **Deployed:** not yet, no release has it.

## 2026-12-22 — The Windows app imports photos, videos or both

- **What:** The Windows app offers photos, videos or both, from Google Takeout and from folders, and remembers the choice. Labels and Keep out also apply to videos. Before sending, it shows how many videos there are, their length and size, and what stays out. After a stop it goes on without sending a photo again.
- **Why:** Families without a Mac have videos too.
- **Checked:** The Windows checks on GitHub; the real window goes through the whole import in both languages. **Not checked:** how the page looks, real videos from a phone, a very long video.
- **Requested by:** owner. **Done by:** od-dev, reviewed by Claude.
- **Deployed:** not yet, no release has it.

## 2026-12-22 — The Windows app can ask for at least two family members

- **What:** The Windows app has the rule of the Mac app: at least one or at least two included people in each photo. It is remembered for each album. An older app refuses saved choices with two, because it would send too much.
- **Why:** Families want the same rule on both computers.
- **Checked:** The Windows checks on GitHub, with the real window. **Not checked:** the app by hand on a Windows computer.
- **Requested by:** owner. **Done by:** od-dev, reviewed by Claude.
- **Deployed:** not yet, no release has it.

## 2026-12-22 — An administrator can name the people in a video

- **What:** The album looks for faces in its videos by itself, one video at a time and only while no photo waits. In People, an administrator sees each face, plays the video from that place and says who it is. The video stays in its event and gets the name. A video of an import that asked for two family members goes into the album when two are named. A separate check for each person comes before any automatic name in videos. A video that cannot be read is tried three times.
- **Why:** Families want to find people in videos too.
- **Checked:** The album, page and recognition tests with made-up faces. Four cases by hand with invented data: a photo that arrives while a video is read, a broken video, an album at rest, and forgetting everybody. **Not checked:** real faces, the reader with its models inside the album, how the new list looks, a weak computer.
- **Requested by:** owner. **Done by:** od-astra, reviewed by Claude.
- **Deployed:** not yet, no release has it.

## 2026-12-22 — A reader that finds the faces of a video

- **What:** `recognition.video_tracks` looks at a video twice a second, follows each face and keeps one clear picture of it with its time, in a private file. It is a part to build on: the album does not start it yet.
- **Why:** Families want to find people in videos too.
- **Checked:** The recognition tests with invented faces, and invented clips with other frame rates. **Not checked:** how well it finds real people.
- **Requested by:** owner. **Done by:** od-astra, reviewed by Claude.
- **Deployed:** not yet, no release has it.

## 2026-12-22 — Videos without names can be added, and the whole way of a video is checked

- **What:** "Videos to check" in Admin also lists videos in which nobody is named yet. An administrator adds all of them on a page at once, and can undo it. What the privacy or document check held comes first and stays one by one, and one decision is enough. Videos of an import that asked for two family members keep waiting, and the page says how many. `scripts/check-videos.py` sends an invented library from the Mac engine to the player in the browser with nothing replaced.
- **Why:** The Mac app sends videos without names, and the album kept every one of them where nobody could see or release it.
- **Checked:** The whole way with the real privacy check, FFmpeg, text recognition and Chrome: a stop in the middle, the same library again, a made-up invoice, a smaller copy from a second library. One minute of 1080p needs about 40 seconds on a fast Mac, one of 4K about 80, and the album at most about 1.4 GB of memory. **Not checked:** a really weak computer, real videos, Safari, the new words in the running Mac app.
- **Requested by:** owner. **Done by:** od-dev, reviewed by Claude.
- **Deployed:** not yet, no release has it.

## 2026-12-22 — A likely copy of a video goes behind the first one

- **What:** When the same video comes from two libraries with different bytes, the album shows one and keeps the other behind it, as it does with similar photos. Length, start and three pictures must agree. An administrator can choose the other one or separate them. A likely copy of a hidden video waits for an administrator.
- **Why:** Two parents often have the same video, one of them smaller, and both would show.
- **Checked:** The album and page tests, one of them with real FFmpeg clips; the changed pages in Chrome at phone and desktop width, in both languages. **Not checked:** real videos from two libraries, Safari, a real phone, Windows by hand.
- **Requested by:** owner. **Done by:** od-dev, reviewed by Claude.
- **Deployed:** not yet, no release has it.

## 2026-12-22 — The Windows app can find and send videos

- **What:** The Windows engine finds videos in folders and Google Takeout exports and sends them in pieces, one at a time, and an interrupted one goes on where it stopped. No screen offers them yet. A video of at most 10 seconds beside a photo of the same name counts as part of a Live Photo and is left out.
- **Why:** Families without a Mac have videos too. The engine comes first, so that the screen can be the same as on the Mac.
- **Checked:** The Windows checks on GitHub, and a run against the real album server with two invented clips that was stopped in the middle. **Not checked:** a real Takeout export with videos, a file of several gigabytes, the app by hand.
- **Requested by:** owner. **Done by:** od-dev, reviewed by Claude.
- **Deployed:** not yet, no release has it.

## 2026-12-22 — The Mac app sends videos

- **What:** "What to import" asks for photos, videos or both, for Apple Photos, Google Takeout and folders. Videos go one at a time and in pieces, and an interrupted one goes on where it stopped. The file from Photos is copied byte for byte, so HDR stays. An album with the background queue works on one video while the Mac sends the next.
- **Why:** The album could take videos, but no app could send them.
- **Checked:** The import checks with invented clips: a lost answer, a full disk, a missing and a damaged export, a video edited after it was sent, a long video beside a photo of the same name. **Not checked:** a real Photos library with an iCloud, an edited and a slow-motion video, and a real Takeout export with videos.
- **Requested by:** owner. **Done by:** od-astra, reviewed by Claude, who fixed the resume after an edit, old exports left on the Mac and long videos beside a photo.
- **Deployed:** not yet, no release has it.

## 2026-12-22 — The admin totals name videos, and the TV page is checked in a real browser

- **What:** The Overview says "19 photos, 4 videos" where it counted videos as photos. The check that walks through the TV page and its launcher with the remote works again, and GitHub runs it with the album tests. It fails when the page asks for something its invented album does not have.
- **Why:** The check had been failing unnoticed since the highlights got a new address, because nothing ran it.
- **Checked:** The album and page tests; the check with the right and the wrong address; the Overview in Chrome in both languages. **Not checked:** A real TV.
- **Requested by:** owner. **Done by:** od-dev, reviewed by Claude.
- **Deployed:** not yet, no release has it.

## 2026-12-22 — Videos in the MP4 of a highlight

- **What:** The exported file plays the videos too, with their own sound when the highlight has no music. An export in 1080p needs about 0.8 GB of memory, where the largest step needed 2.7 GB. It runs at low priority with few threads, and waits for new photos and videos for half an hour at most in one export. 4K needs about 2 GB, and the editor says so.
- **Why:** The file showed only a picture of each video, and an export could take the memory of a small home server.
- **Checked:** The album, page and service tests; real exports with invented videos, with and without music. **Not checked:** A weak computer, Windows by hand, a very long show, the file in an ordinary player.
- **Requested by:** owner. **Done by:** od-dev, reviewed by Claude.
- **Deployed:** not yet, no release has it.

## 2026-12-22 — Videos in highlights

- **What:** A highlight can hold videos, in the album, on the TV and in the editor. Each plays for up to 10 seconds, without its own sound when the highlight has music. At most a quarter of the items are videos, and no day leaves a show because of one.
- **Why:** A show of a trip without its videos leaves out a part of it.
- **Checked:** The album and page tests; the album, the TV page and the editor in Chrome with invented videos. **Not checked:** Safari, an iPhone, a real TV, Windows by hand, a slow network.
- **Requested by:** owner. **Done by:** od-dev, reviewed by Claude.
- **Deployed:** not yet, no release has it.

## 2026-12-22 — The TV plays videos
- **What:** In an event on the TV a video has a play sign with its length. OK plays it with sound and pauses it, Left and Right move 10 seconds, Back returns to its picture, and the next slide then waits for the person. Until somebody presses OK it moves on like a photo, so an unattended TV never stops at a video.
- **Why:** The TV showed only the first picture of a video.
- **Checked:** the suites, and Chrome at 1920 × 1080 with the keys of a remote in both languages. **Not checked:** a real TV, so sound, memory and a real remote are untested.
- **Requested by:** owner. **Done by:** od-dev, reviewed by Claude.
- **Deployed:** not yet, no release has it.

## 2026-12-22 — Counts name photos and videos
- **What:** Where the album or the TV counts what an event, a year, a place or the favourites hold, it says "8 photos, 1 video". Without a video the words are as before. The list of places on the map and the small badge on a TV card still show one number for both.
- **Why:** The album called videos photos.
- **Checked:** the suites, Chrome in a phone-wide and a desktop window, and the TV page in Chrome, in both languages. **Not checked:** Safari, a real phone or TV.
- **Requested by:** owner. **Done by:** od-dev, reviewed by Claude.
- **Deployed:** not yet, no release has it.

## 2026-12-22 — Admin says how much room the album takes
- **What:** "Free disk space" on the overview names the free space and what photos, videos and music take. The warning now comes below 20 GB, or below a tenth of a smaller disk. Before, it came when hardly one upload had room. The sizes are added up in the background, at most once an hour, so the page never waits for a slow disk.
- **Why:** Videos fill a disk much faster than photos.
- **Checked:** the suites, and the line with invented sizes on the demo album's page in Chrome, phone-wide, in both languages. **Not checked:** how long the adding up takes on a slow disk with a large album.
- **Requested by:** owner. **Done by:** Claude.
- **Deployed:** not yet, no release has it.

## 2026-12-22 — Download photos and videos together
- **What:** When an event or the favourites also have videos, the page says how many and how large they are, and asks: "Photos only", "Photos and videos" or "Cancel". The archive gets the copies for watching, without any place inside. An archive may be larger than 4 GB now, so no photo is left out for lack of room.
- **Why:** The download left videos out without a word, and a set with only videos could not be downloaded.
- **Checked:** the suites, a real archive of 5.2 GB in four programs on a Mac, and Chrome in a phone-wide and a desktop window in both languages. **Not checked:** Safari, a real phone, Windows Explorer with an archive over 4 GB, a slow disk.
- **Requested by:** owner. **Done by:** od-dev, reviewed by Claude.
- **Deployed:** not yet, no release has it.

## 2026-12-22 — The album takes videos from import apps
- **What:** The album tells import apps that it takes videos. It needs FFmpeg and the local privacy check for that; without one of them it says which is missing, and photos work as before. FFmpeg is checked when the album starts, so an app does not wait for it.
- **Why:** The parts are ready: receiving, checking the pictures, the review, events, backup and playing on the web.
- **Checked:** the suites. Two invented clips were sent to the demo album in the way of an import app, placed and played in Chrome, with a stand-in for the privacy check. **Not checked:** a real import app (the Mac app is in review, the Windows app has not begun), videos from real phones, a weak computer. The TV shows the first picture of a video until its own part is done.
- **Requested by:** owner. **Done by:** Claude.
- **Deployed:** not yet, no release has it.

## 2026-12-22 — The web album plays videos
- **What:** A video has a play sign with its length in an event, in "On this day" and among the favourites. The photo viewer plays it with the browser's own controls. Nothing is loaded before somebody presses play, and leaving the video ends its transfer. The download button saves the copy for watching.
- **Why:** The page showed only the first picture of a video.
- **Checked:** Chrome in a phone-wide and a desktop window, in both languages, with a short clip, a long one and one whose file is missing. **Not checked:** Safari, a real phone, full screen, Windows by hand.
- **Requested by:** owner. **Done by:** od-dev, reviewed by Claude.
- **Deployed:** not yet, no release has it.

## 2026-12-22 — Videos that were set aside do not fill the disk
- **What:** The files of a video that an administrator sets aside are deleted after 30 days, and the next backup drops them too. Undo works until then. The review page and the question before an import is dismissed say so. The same video stays out later. A video that was missing after a restore and then deleted for good is not offered again.
- **Why:** Such a video kept its original and its copies, up to 4 GB each, in the album and in the backup.
- **Checked:** invented videos in the tests, among them a backup that runs at that moment and a stop in between. **Not checked:** the page in a browser, Windows by hand.
- **Requested by:** maintainer. **Done by:** od-dev, reviewed by Claude.
- **Deployed:** not yet, no release has it. Videos are not switched on.

## 2026-12-22 — A Mac can back up to an exFAT disk
- **What:** The backup, its check and the restore no longer count the `._` files that a Mac puts beside each file on an exFAT disk. A disk with an unfinished backup needs no repair: the next run completes it. A new album can be restored onto such a disk too.
- **Why:** The backup stopped with "Check pending removals" and was never complete, so it could not be restored.
- **Checked:** a real exFAT disk image on a Mac before and after: three backups, the check and two restores. **Not checked:** a real USB disk, or the same disk moved to Linux or Windows.
- **Requested by:** maintainer. **Done by:** od-dev, reviewed by Claude.
- **Deployed:** not yet, no release has it.

## 2026-12-22 — Setup works with Python from python.org on a Mac
- **What:** The photo readers download without a manual step. A Python that has no certificates uses the list of its own pip, and the check stays on. A refused certificate says the one thing to do, in both languages.
- **Why:** In Preview 4.4 setup stopped at the download of the face models with a misleading message, until somebody ran "Install Certificates.command".
- **Checked:** the same command with Python 3.12 from python.org before and after, one model with Python 3.15, and two refusals over real connections. **Not checked:** a full setup from nothing, Windows and Linux by hand.
- **Requested by:** maintainer. **Done by:** od-dev, reviewed by Claude.
- **Deployed:** not yet, no release has it.

## 2026-12-22 — Preview 4.4 for the album and both import apps
- **What:** The album, the Windows app and the Mac build report Preview 4.4. The known limits name it and say what Docker cannot check. The release script can take the Windows ZIP that GitHub built from the same commit. The roadmap says what was released.
- **Why:** The owner decided to release "Easy start" with unsigned apps. Videos stayed out: they need a newer database version.
- **Checked:** the release itself: updates from 4.3.1 and back on an invented album, a trial on the owner's album, and the downloads against their checksums. **Not checked:** the Windows app by hand, Docker Desktop.
- **Requested by:** owner. **Done by:** Claude.
- **Deployed:** Preview 4.4, 22 December 2026.

## 2026-12-22 — Videos go into events
- **What:** A finished import puts its videos into events by the rules for photos: the week at home, the trip, or a new event. A video that an administrator allows later goes there by itself, and Undo takes it out again. "Hide everything from this import" includes videos. Videos are still switched off, so no app sends them yet.
- **Why:** The last step before families can import videos.
- **Checked:** a trip that a person named keeps its title, dates and cover; a stop in the middle, repeats, two copies, a failing import, undo and a hidden import. **Not checked:** a real app, videos from real phones, the admin page by hand.
- **Requested by:** maintainer. **Done by:** Claude.
- **Deployed:** not yet, no release has it.

## 2026-12-22 — The album tells an app about earlier edits and files it can never use
- **What:** The answer to "which of these do you have?" takes photos and videos, and has two more lists: items of which the album has only an earlier edit, and files it can never use. The code is in its own file, `hosting/known.py`.
- **Why:** Today an edited photo is sent again as a second picture, and a file the album cannot use is sent again with each import.
- **Checked:** every state of a photo and a video, edits before and after, a second library, a question with 2,000 items. **Not checked:** the apps do not read the new lists yet.
- **Requested by:** maintainer. **Done by:** Claude.
- **Deployed:** not yet, no release has it.

## 2026-12-22 — A video missing after a restore can be imported again
- **What:** When a backup on a small disk had no room for a video, the restored album takes that video again. It returns to its old place with the same date, event and hidden state, and the app counts it as already in the album. The restore command says so.
- **Why:** The album still knew the video, told the app that it had it, and the video stayed lost.
- **Checked:** a restored backup without one video, which was sent again and played, and a video deleted for good while it was on its way back. **Not checked:** a real app, a large video, Windows by hand.
- **Requested by:** maintainer. **Done by:** od-dev, reviewed by Claude.
- **Deployed:** not yet, no release has it.

## 2026-12-22 — An import with videos reports its progress and the time left
- **What:** An app and the Overview page see how many videos are ready and, once the album has measured its own speed, how long the rest takes. Imports of photos answer as before.
- **Why:** On a small home computer a video can take many minutes, and a silent import looks broken.
- **Checked:** the counts, the time left and a check that does not work. **Not checked:** a real app, the Overview page in a browser.
- **Requested by:** maintainer. **Done by:** od-dev, reviewed by Claude.
- **Deployed:** not yet, no release has it.

## 2026-12-22 — An administrator reviews the videos that the check holds
- **What:** Sort imports lists each held video with its player, the reason and the times to look at. "Allow this video" and "Set aside" can both be undone. A private video needs a tick, and one without a date needs a day.
- **Why:** The check makes mistakes, and only a person can decide.
- **Checked:** each decision and its undo, a discarded import, and the page in Chrome at phone and computer width in both languages. **Not checked:** Safari and a real phone.
- **Requested by:** maintainer. **Done by:** od-dev, reviewed by Claude.
- **Deployed:** not yet, no release has it.

## 2026-12-22 — The album checks the pictures of a video before anyone sees it
- **What:** The album takes one picture every 2 seconds and one at each change of the scene, at most 300 for one video, and checks each like a photo. One picture that would hold a photo holds the video. When a check does not work, the video waits. New photos go first. Videos are not switched on yet.
- **Why:** A private moment or a document in a video must not reach the family by accident.
- **Checked:** a photo and a video picture get the same answer in 352 combinations of results, stops and checks that fail. One minute of video took 12 to 14 seconds on a fast Mac. **Not checked:** a weak computer, real family videos. Something shown for less than 2 seconds can be missed, and sound is not checked.
- **Requested by:** maintainer. **Done by:** od-dev, reviewed by Claude.
- **Deployed:** not yet, no release has it.

## 2026-12-22 — A small backup disk still gets every photo
- **What:** When the backup disk has no room for all videos, the database, the photos and the posters are copied first, then as many videos as fit. Admin and "Is everything ready?" say how many are missing and how much space they need. A restore names them and goes on.
- **Why:** One large video must not stop the daily backup of the photos.
- **Checked:** a real 300 MB disk image with five videos: three were saved, two were named, and the restore finished. **Not checked:** a full network disk, the pages in a browser.
- **Requested by:** maintainer. **Done by:** od-dev, reviewed by Claude.
- **Deployed:** not yet, no release has it.

## 2026-12-22 — A full update needs no second space for originals and videos
- **What:** On a disk that cannot clone files, the copy for going back gets a second name for each original and video instead of a second copy. When the disk cannot do that either, it copies as before. If a failed update changed such a file, the message says so.
- **Why:** With videos, an album can fill more than half of its disk, and then it could not be updated.
- **Checked:** failed updates that delete, replace or write into files, a disk without links, and a real HFS+ disk image: the copy of a 130 MB album took less than 1 MB. No album code writes into an existing original or video. **Not checked:** a real ext4 or Windows disk by hand.
- **Requested by:** maintainer. **Done by:** od-dev, reviewed by Claude.
- **Deployed:** not yet, no release has it.

## 2026-12-22 — The backup holds videos, and a restore brings them back
- **What:** The daily backup copies each finished video with its poster and its copy for watching. Before the first one, Admin says how many videos come and how large they are. While files are copied it shows the gigabytes. A video deleted for good leaves the backup.
- **Why:** A backup without the videos would lose them.
- **Checked:** finished, unfinished, lost and deleted videos, a stop in the middle of a file, and a restored album that plays its video. **Not checked:** a large library, a slow network disk.
- **Requested by:** maintainer. **Done by:** od-dev, reviewed by Claude.
- **Deployed:** not yet, no release has it.

## 2026-12-22 — The poster of a video is never taken for a photo
- **What:** Faces, similar photos, covers, turning, privacy checks, highlights, printing and downloads leave videos out. A video is the cover of an event only when the event has no photo.
- **Why:** An event lists photos and videos together, and a poster looks like a photo.
- **Checked:** one event with three photos and a video, and every photo feature run on it. **Not checked:** the real face and privacy models.
- **Requested by:** maintainer. **Done by:** od-dev, reviewed by Claude.
- **Deployed:** not yet, no release has it.

## 2026-12-22 — A video plays from any place, and can be deleted for good
- **What:** The album sends the copy of a video in parts, as Safari and TVs ask for it. The family gets only a video that is in the album and not hidden. Deleting it for good removes every file, and the same video stays out later.
- **Why:** Players jump inside a video, and a deleted one must leave nothing behind.
- **Checked:** parts of a file, who may see a video in each state, deletion and a stop in the middle of it. **Not checked:** Safari, a TV, and deleting on Windows while somebody watches.
- **Requested by:** maintainer. **Done by:** od-dev, reviewed by Claude.
- **Deployed:** not yet, no release has it.

## 2026-12-22 — A video gets its date, a poster and a copy every browser can play
- **What:** The album reads when and where a video was made, takes the first clear picture as its poster, and makes a copy in ordinary colours at up to 1080p. The copy holds no place, date or camera name. FFmpeg runs at low priority with at most 4 threads, 2 on a small computer. Videos stay switched off.
- **Why:** Phones record formats that many browsers and TVs cannot play.
- **Checked:** generated clips: turned, HDR, black at the start, damaged, without sound, a full disk and a stop in the middle. A 4K HDR clip needs about 0.7 GB of memory instead of 1.5 GB. **Not checked:** videos from real phones, a computer that runs out of memory, Windows by hand.
- **Requested by:** maintainer. **Done by:** od-dev, reviewed by Claude.
- **Deployed:** not yet, no release has it.

## 2026-12-22 — The album checks a whole video after its last piece
- **What:** The album compares every video that arrived with the checksum its app named, in the background and at half speed, so a weak computer can go on showing photos. A wrong or lost file is asked for again. Finish and the queue wait for every video. Transfers of a discarded import go at once.
- **Deletes by itself:** videos that arrived but whose import was never finished, 30 days after the last new byte. Nobody has seen them, the person's own library still has them, and a later import sends them again. Imports in the queue are never touched.
- **Still switched off** and not announced to the apps, until the album can also check the content and play a video.
- **Checked:** 10 new tests; the check of a made-up 4 GB file took 9 seconds on a Mac and stops with the album. **Not checked:** a weak computer with a slow disk, Windows by hand.
- **Requested by:** maintainer. **Done by:** od-dev, reviewed by Claude.
- **Deployed:** not yet, no release has it.

## 2026-12-22 — The album can receive a video in pieces
- **What:** The first part of videos on the server: an app sends one video of up to 4 GB in pieces of 8 MB, and continues after a lost connection or a restart. An exact copy costs no upload. A transfer without new bytes is deleted after 7 days. **It is switched off** and not announced to the apps until the album can also check and play a video.
- **Database version 18.** Preview 4.3.1 refuses this database. Going back needs a backup made before the update. The release branch `release/easy-start` was set aside before this change.
- **Why:** Preview 5 brings videos, and a phone or a laptop often loses its connection during a long file.
- **Checked:** 20 new tests, and a made-up 4 GB file with the album killed halfway: the same content arrived and memory stayed at 69 MB. **Not checked:** a really full disk, 4 GB over Wi-Fi, Windows by hand.
- **Requested by:** maintainer. **Done by:** od-dev, reviewed by Claude.
- **Deployed:** not yet, no release has it.

## 2026-12-22 — The automatic start can begin from a backup
- **What:** `python3 scripts/album-service.py install --restore BACKUP` installs the automatic start and brings the album back, with its settings and administrators. It checks the computer, the space and the backup before any download, and registers the service only after the restore. If the old album used HTTPS, it asks how to open the new one and does not drop HTTPS silently.
- **Why:** Most families without Docker use the automatic start, and after a broken computer they had to restore by hand.
- **Checked:** a restore after a failed download, a damaged photo, Ctrl+C and a refused registration, with a made-up backup. GitHub's rehearsal also restores one with a real startup job on a fresh Mac and on Linux. **Not checked:** Windows by hand, and HTTPS to the end.
- **Requested by:** maintainer. **Done by:** od-dev, reviewed by Claude. The rehearsal on GitHub by Claude.
- **Deployed:** Preview 4.4, 22 December 2026.

## 2026-12-22 — A guide for the album in Docker
- **What:** One page for a family: the first start, the other devices at home, backup, update, going back, a restore or a move to another computer, and common problems. The backup folder is now a line in `.env`, so nobody changes `compose.yaml`.
- **Why:** Docker was described only in the reference, and a changed `compose.yaml` could stop the next update.
- **Checked:** the steps in real Docker in Linux on a Mac, with a made-up album. **Not checked:** Docker Desktop, Proxmox, a Windows path, and going back to an older version.
- **Requested by:** maintainer. **Done by:** od-dev, reviewed by Claude.
- **Deployed:** Preview 4.4, 22 December 2026.

## 2026-12-22 — One command restores a backup
- **What:** `home_album.py --restore BACKUP`, in Docker `docker compose run --rm album --restore /data/backup`, puts a backup into a new, empty album. It checks the copy against the backup's own record, opens it once, and moves the database into place last. The backup is only read, and the restored album has no backup folder until an administrator chooses one.
- **Why:** A restore was a page of copying by hand, at the worst moment for a family.
- **Checked:** backups made by Preview 4.3.1, an album of 20,000 made-up photos (18 seconds on a Mac), six kinds of damage, a stop in the middle, and a restore in Docker. **Not checked:** Windows by hand, and a disk that is really full. An album with the automatic start still has to be restored by hand.
- **Requested by:** maintainer. **Done by:** od-dev, reviewed by Claude.
- **Deployed:** Preview 4.4, 22 December 2026.

## 2026-12-22 — GitHub tries the album in Docker on Intel and ARM
- **What:** A new check starts the previous version with `docker compose up`, adds made-up photos, backs up, updates to the new version and restores into an empty album. It also tries another port, HTTPS, and on Linux the computer's own network, where a caller with a public address must be refused.
- **Why:** An update or a restore that loses photos must not reach a family. Docker runs on two kinds of processors, and we had tried only one.
- **Checked:** the first version of the check passed on GitHub's Intel and ARM machines, and the whole check passed in Linux on a Mac. When the restore left out the pictures on purpose, the check failed. **Not checked:** Docker Desktop on a Mac or Windows.
- **Requested by:** maintainer. **Done by:** od-dev, reviewed by Claude.
- **Deployed:** Preview 4.4, 22 December 2026.

## 2026-12-22 — GitHub can build the Windows app, and a code signing policy
- **What:** A workflow, started by hand with a release tag, builds the Windows ZIP on GitHub's machine, checks the program's name and version, and records the commit. A new page says who signs which app and how. The guide of the Windows app says how to remove it. The licence note now says that a few parts of .NET inside the program are not open source.
- **Why:** SignPath Foundation signs only builds that can be traced to the public source, and asks for such a page.
- **Checked:** GitHub built the ZIP with the program, the licence and Microsoft's notices, and its checksum matched. The importer checks and the window walk-through passed there. **Not checked:** the ZIP on a real Windows PC, and the signing itself. No app is signed yet.
- **Requested by:** maintainer. **Done by:** Claude.
- **Deployed:** Preview 4.4, 22 December 2026.

## 2026-12-22 — An album in Docker can serve the home network
- **What:** One line in a file `.env`, the computer's address at home, opens the album to the other devices. HTTPS and another port are one line each. On a Linux computer the album can use the computer's own network and then checks that callers are at home. Elsewhere the log and the admin page say that it cannot be sure.
- **Why:** An album that only one computer can open is no family album. Docker hides who calls, so the album must say what it cannot check.
- **Checked:** All album, page, service and installer tests on the exact combined result on a Mac, and the scan for private data. By od-dev in real Docker on an ARM Mac with made-up data: the home address, another port, HTTPS, wrong settings, and the Linux file inside Colima's Linux. **Not checked:** Docker Desktop, WSL, a second device at home.
- **Requested by:** maintainer. **Done by:** od-dev. Reviewed by Claude.
- **Deployed:** Preview 4.4, 22 December 2026.

## 2026-12-22 — The album can run in Docker on one computer
- **What:** `docker compose up -d` builds the image and starts an album at `http://localhost:8770`, for this computer only. The first start downloads the photo readers and shows a page meanwhile. The album opens only when the privacy check works.
- **Why:** People who run a home server asked for Docker. It is the shortest way in for them.
- **Checked:** All album, page, service and installer tests on the exact combined result on a Mac, and the scan for private data. With real Docker on an ARM Mac and made-up data: the first start, the setup code, a backup and its restore check, a start without a network, and one core with 1 GB of memory. **Not checked:** Docker on Linux and Windows, Docker Desktop, a real Intel computer. The home network comes with P5-K2.
- **Requested by:** maintainer. **Done by:** od-dev. Reviewed by Claude.
- **Deployed:** Preview 4.4, 22 December 2026.

## 2026-12-22 — The album shows this day in earlier years
- **What:** The first page shows a row of cards with events from the same day in earlier years, and the TV has a card that plays them. When the day has none, they look three days before and after. The people filter applies, and hidden photos stay out.
- **Why:** A family has a reason to open the album on an ordinary day.
- **Checked:** All album, page, service, installer and reader tests on the exact combined result on a Mac, and the scan for private data. The demo album in a browser at desktop, phone and TV size, in English and Ukrainian. Speed with 50,000 made-up photos: 0.011 seconds. **Not checked:** A real TV and a real phone.
- **Requested by:** maintainer. **Done by:** Claude. Nobody else reviewed it.
- **Deployed:** Preview 4.4, 22 December 2026.

## 2026-12-22 — Administrators stay signed in through a restart
- **What:** A sign-in lasts 12 hours, also when the album restarts. A sign-out, a new password, a removed account and a restored backup end it. "Is everything ready?" reminds 30 days before the certificate of the album ends.
- **Why:** Every restart signed all administrators out, and an expired certificate cut a family off without a warning.
- **Checked:** All album, page, service, installer and reader tests on the exact combined result on a Mac, and the scan for private data. A made-up album that was killed and started again: the sign-in stayed, and after a sign-out the old cookie was refused. **Not checked:** Windows by hand, and the reminder in a real browser.
- **Requested by:** maintainer. **Done by:** od-dev. Reviewed by Claude.
- **Deployed:** Preview 4.4, 22 December 2026.

## 2026-12-22 — A home at 0,0 is refused
- **What:** A home at 0,0 is refused in a new album and in "Events & trips". An album that already has one still starts.
- **Why:** 0,0 is what stays in a settings file when nobody filled in the home. It turns nearly every photo into a trip.
- **Checked:** All album, page, service, installer and reader tests on the exact combined result on a Mac, and the scan for private data. A new album, an existing album, the settings file and the admin route. **Not checked:** The message in a real browser.
- **Requested by:** maintainer. **Done by:** od-dev. Reviewed by Claude.
- **Deployed:** Preview 4.4, 22 December 2026.

## 2026-12-22 — The automatic start can set the backup folder
- **What:** `install --backup-folder DIR` sets the folder for automatic backups. It is checked before the questions and the downloads, and a disk that is gone at the end does not stop the finished album.
- **Why:** A family had to remember to choose a backup folder after the installation.
- **Checked:** All album, page, service, installer and reader tests on the exact combined result on a Mac, and the scan for private data. A complete new album with a made-up download and registration. **Not checked:** A real external disk and a real installation.
- **Requested by:** maintainer. **Done by:** od-dev. Reviewed by Claude.
- **Deployed:** Preview 4.4, 22 December 2026.

## 2026-12-22 — The automatic start checks and asks before it downloads
- **What:** The automatic start checks the computer and asks for the first administrator before it downloads anything. It can install without questions, and the reader files can be prepared in advance. With a Python version that does not fit, it names one that does and gives the command to copy.
- **Why:** The installer downloaded for a long time and could then stop because of something it could have known at the start.
- **Checked:** All album, page, service, installer and reader tests on the exact combined result on a Mac, and the scan for private data. The message for a wrong Python version on a real Python 3.15. **Not checked:** A real service registration, `py --list` on a real Windows computer, and a real `readers-only` download.
- **Requested by:** maintainer. **Done by:** od-dev. Reviewed by Claude.
- **Deployed:** Preview 4.4, 22 December 2026.

## 2026-12-22 — A new album asks three questions after the first sign-in
- **What:** After the first sign-in, a new album asks for its name, the people and pets, and the home town. Every question can be skipped.
- **Why:** A new family had to find three different pages before the album knew who they are.
- **Checked:** All album, page, service, installer and reader tests on the exact combined result on a Mac, and the scan for private data. Both languages in a browser at 375 px. **Not checked:** A real phone and other browsers. The Skip buttons, a restart in the middle, and an album that already has photos, in a real browser.
- **Requested by:** maintainer. **Done by:** od-dev. Reviewed by Claude.
- **Deployed:** Preview 4.4, 22 December 2026.

## 2026-12-22 — A new album makes its first administrator with a one-time code
- **What:** A new album shows a one-time setup code when it starts. Enter it on the admin page to make the first administrator. The terminal no longer asks for a name and password.
- **Why:** The question in the terminal cannot work in a container, and it stopped people at the first step.
- **Checked:** All album, page, service, installer and reader tests on the exact combined result on a Mac, and the scan for private data. Both forms in a browser at 375 px in English and Ukrainian. **Not checked:** A real phone, other browsers, and a real container.
- **Requested by:** maintainer. **Done by:** od-dev. Reviewed by Claude.
- **Deployed:** Preview 4.4, 22 December 2026.

## 2026-12-22 — The README shows the TV first
- **What:** The first screen says what Our Days is, shows the TV view of the demo, gives the three demo commands and says how the project is made. The details follow below in shorter form.
- **Why:** A visitor saw long technical text first, and a picture of the Mac importer.
- **Checked:** The three commands on a fresh clone on a Mac, the page as GitHub renders it, the documentation check, and the scan for private data. The picture was looked at: it shows only drawn people. **Not checked:** The commands on Windows and Linux, and the page on a phone.
- **Requested by:** maintainer. **Done by:** Claude. Nobody else reviewed it.
- **Deployed:** Preview 4.4, 22 December 2026.

## 2026-12-22 — The roadmap has six milestones
- **What:** `docs/roadmap.md` says what comes after Preview 5: first families, phone apps, TVs and other homes, and a hosted album.
- **Why:** The issues and milestones on GitHub needed one page that explains them.
- **Checked:** Together with the other changes of this batch: 807 album tests, 247 page tests, 40 service tests, 84 recognition tests, the fictional weekend with Chrome, 1,001 resumed uploads, the Mac build with its import and signing checks, and the documentation check. The owner's private words are not in it. **Not checked:** Dates: the page gives none.
- **Requested by:** maintainer. **Done by:** Claude. Nobody else reviewed it.
- **Deployed:** Preview 4.4, 22 December 2026.

## 2026-12-22 — Large source files stop growing
- **What:** A source file has at most 1,000 lines and 64 KB. The 15 larger ones have a ceiling of their own in `scripts/size-limits.txt`, with a little room for fixes. `check-size.py` runs on every pull request that changes source files.
- **Why:** Reading one of the largest files costs an agent about 90,000 tokens, and two people often change the same file.
- **Checked:** Together with the other changes of this batch: 807 album tests, 247 page tests, 40 service tests, 84 recognition tests, the fictional weekend with Chrome, 1,001 resumed uploads, the Mac build with its import and signing checks, and the documentation check. The owner's private words are not in it. **Not checked:** Nothing known.
- **Requested by:** maintainer. **Done by:** Claude. Nobody else reviewed it.
- **Deployed:** Preview 4.4, 22 December 2026.

## 2026-12-22 — The demo album has nine invented years to look at
- **What:** The demo that a person starts has 118 drawn pictures in 32 events from 2018 to 2026, with every member of the family always drawn alike. Tests keep the short set.
- **Why:** Fifteen pictures in four events did not show what the album is for.
- **Checked:** Together with the other changes of this batch: 807 album tests, 247 page tests, 40 service tests, 84 recognition tests, the fictional weekend with Chrome, 1,001 resumed uploads, the Mac build with its import and signing checks, and the documentation check. The owner's private words are not in it. **Not checked:** How long it takes to start on a slow computer. It took about 14 seconds on a fast Mac.
- **Requested by:** maintainer. **Done by:** Claude. Nobody else reviewed it.
- **Deployed:** Preview 4.4, 22 December 2026.

## 2026-12-22 — The fictional weekend can run on the household Mac
- **What:** The check uses the household Mac when `MAC_RUNNER` is `home`, like the other long Mac checks. That Mac needs Google Chrome.
- **Why:** GitHub had no free Mac and cancelled this check three times in one day.
- **Checked:** Together with the other changes of this batch: 807 album tests, 247 page tests, 40 service tests, 84 recognition tests, the fictional weekend with Chrome, 1,001 resumed uploads, the Mac build with its import and signing checks, and the documentation check. The owner's private words are not in it. **Not checked:** The guide for a household Mac on another computer.
- **Requested by:** maintainer. **Done by:** Claude. Nobody else reviewed it.
- **Deployed:** Preview 4.4, 22 December 2026.

## 2026-12-22 — The Mac app can be signed and notarized when the packages are made
- **What:** Packaging can sign the Mac app with a Developer ID, have Apple notarize it and check the result in the final ZIP. Without a certificate everything works as before.
- **Why:** macOS warns about an unsigned app, which stops many families at the first step.
- **Checked:** Together with the other changes of this batch: 807 album tests, 247 page tests, 40 service tests, 84 recognition tests, the fictional weekend with Chrome, 1,001 resumed uploads, the Mac build with its import and signing checks, and the documentation check. The owner's private words are not in it. **Not checked:** A real certificate, Apple's service, and the Photos permission in the signed app.
- **Requested by:** maintainer. **Done by:** od-astra. Reviewed by Claude.
- **Deployed:** Preview 4.4, 22 December 2026.

## 2026-12-22 — The Mac app keeps "At least two" for photos without names
- **What:** The choice stays visible and unchanged in Rules, and the app sends it to albums that support it. For an older album the app says that these photos are not sent.
- **Why:** The choice disappeared when photos without names were included.
- **Checked:** Together with the other changes of this batch: 806 album tests (4 skipped), 247 page tests, 40 service tests, the recognition journey, the Mac build and its import checks, and the documentation check. The owner's private words are not in it. **Not checked:** The page was not looked at in the window.
- **Requested by:** maintainer. **Done by:** od-astra. Reviewed by Claude.
- **Deployed:** Preview 4.4, 22 December 2026.

## 2026-12-22 — A new album starts without a settings file
- **What:** A new album starts as "Our Days" with no people and no homes, and they are added on the admin page. An album with a settings file behaves as before. An album that lost its settings stops and says so.
- **Why:** Writing the file was the hardest step of the setup.
- **Checked:** Together with the other changes of this batch: 806 album tests (4 skipped), 247 page tests, 40 service tests, the recognition journey, the Mac build and its import checks, and the documentation check. The owner's private words are not in it. **Not checked:** A real automatic start was not tried.
- **Requested by:** maintainer. **Done by:** od-dev. Reviewed by Claude.
- **Deployed:** Preview 4.4, 22 December 2026.

## 2026-12-22 — After a documents-only merge the next one can follow
- **What:** Rule 7 no longer asks the next merge to wait for the full jobs when only Markdown files changed.
- **Why:** The owner approved it, to save about 20 minutes each time.
- **Checked:** Together with the other changes of this batch: 806 album tests (4 skipped), 247 page tests, 40 service tests, the recognition journey, the Mac build and its import checks, and the documentation check. The owner's private words are not in it. **Not checked:** One line in the rules.
- **Requested by:** maintainer. **Done by:** Claude. Reviewed by Claude, nobody else.
- **Deployed:** Preview 4.4, 22 December 2026.

## 2026-12-22 — Plan for a small "Easy start" release
- **What:** A plan for an album that starts without a settings file, "On this day", and signed apps.
- **Why:** The way in is the hardest part for a new family.
- **Checked:** Together with the other changes of this batch: 806 album tests (4 skipped), 247 page tests, 40 service tests, the recognition journey, the Mac build and its import checks, and the documentation check. The owner's private words are not in it. **Not checked:** A plan only.
- **Requested by:** maintainer. **Done by:** Claude. Reviewed by Claude, nobody else.
- **Deployed:** Preview 4.4, 22 December 2026.

## 2026-12-22 — Error lines are kept with the automatic start
- **What:** The album keeps the last 100 lines about unexpected errors in a private file, without names or paths. Three tests of the error lines were repaired.
- **Why:** With the automatic start these lines were lost.
- **Checked:** Together with the other changes of this batch: 806 album tests (4 skipped), 247 page tests, 40 service tests, the recognition journey, the Mac build and its import checks, and the documentation check. The owner's private words are not in it. **Not checked:** An album that is already installed does not get this file through an update. A real automatic start was not tried.
- **Requested by:** maintainer. **Done by:** od-dev. Reviewed by Claude.
- **Deployed:** Preview 4.4, 22 December 2026.

## 2026-12-22 — No leftover display pictures for copies and failed files
- **What:** New uploads that are exact copies or fail their checks no longer leave three display pictures on the disk. Old files are not touched.
- **Why:** They took space, and nobody could see them.
- **Checked:** Together with the other changes of this batch: 806 album tests (4 skipped), 247 page tests, 40 service tests, the recognition journey, the Mac build and its import checks, and the documentation check. The owner's private words are not in it. **Not checked:** The placeholder was not looked at in a browser.
- **Requested by:** maintainer. **Done by:** od-dev. Reviewed by Claude.
- **Deployed:** Preview 4.4, 22 December 2026.

## 2026-12-22 — One unreadable archive picture no longer stops uploads
- **What:** The picture is left out and counted, and administrators see the number. When many are unreadable, uploads wait because the folder is probably missing, and the album says so.
- **Why:** One damaged file blocked every new photo without a word.
- **Checked:** Together with the other changes of this batch: 806 album tests (4 skipped), 247 page tests, 40 service tests, the recognition journey, the Mac build and its import checks, and the documentation check. The owner's private words are not in it. **Not checked:** A failing disk was not tried.
- **Requested by:** maintainer. **Done by:** od-dev. Reviewed by Claude.
- **Deployed:** Preview 4.4, 22 December 2026.

## 2026-12-22 — A photo is tried again when its result cannot be saved
- **What:** A photo whose result cannot be saved, for example on a full disk, goes back to the queue with a limit and no longer holds up its import. An unexpected error leaves one line with its type and place, never a path or a name.
- **Why:** Such a photo stayed "processing" until a restart, and errors left no trace.
- **Checked:** Together with the other changes of this batch: 806 album tests (4 skipped), 247 page tests, 40 service tests, the recognition journey, the Mac build and its import checks, and the documentation check. The owner's private words are not in it. **Not checked:** A really full disk was not tried. Three of its tests proved nothing until the entry "Error lines are kept with the automatic start" repaired them.
- **Requested by:** maintainer. **Done by:** od-dev. Reviewed by Claude.
- **Deployed:** Preview 4.4, 22 December 2026.

## 2026-12-22 — Test servers stop at once
- **What:** Tests no longer wait for their servers to stop.
- **Why:** More than half of the longest suite was waiting.
- **Checked:** Together with the other changes of this batch: 806 album tests (4 skipped), 247 page tests, 40 service tests, the recognition journey, the Mac build and its import checks, and the documentation check. The owner's private words are not in it. **Not checked:** Tests only.
- **Requested by:** maintainer. **Done by:** od-dev. Reviewed by Claude.
- **Deployed:** Preview 4.4, 22 December 2026.

## 2026-12-22 — Which pages describe a file, and today's speed
- **What:** `check-docs.py --for FILE` lists the pages about a file. The speed page has new measurements.
- **Why:** Builders find the right page without searching, and the old numbers were too slow.
- **Checked:** Together with the other changes of this batch: 806 album tests (4 skipped), 247 page tests, 40 service tests, the recognition journey, the Mac build and its import checks, and the documentation check. The owner's private words are not in it. **Not checked:** Measured on a fast Mac, not on a weak home server.
- **Requested by:** maintainer. **Done by:** Claude. Reviewed by Claude, nobody else.
- **Deployed:** Preview 4.4, 22 December 2026.

## 2026-12-22 — "At least two family members" for photos without names
- **What:** An import can ask that a photo without names joins the family album only when two different family members are recognised in it. The others wait in Sort imports.
- **Why:** Until now this rule could not be used together with photos without names.
- **Checked:** Together with the other changes of this batch: 806 album tests (4 skipped), 247 page tests, 40 service tests, the recognition journey, the Mac build and its import checks, and the documentation check. The owner's private words are not in it. **Not checked:** Not tried with a family's own photos.
- **Requested by:** maintainer. **Done by:** Claude. Reviewed by Claude, nobody else.
- **Deployed:** Preview 4.4, 22 December 2026.

## 2026-12-22 — The album's tests run on several cores
- **What:** `scripts/run-tests.py` runs every test, several groups at once, here and on GitHub.
- **Why:** A full run took over 6 minutes here and about 20 on GitHub.
- **Checked:** Together with the other changes of this batch: 806 album tests (4 skipped), 247 page tests, 40 service tests, the recognition journey, the Mac build and its import checks, and the documentation check. The owner's private words are not in it. **Not checked:** The same tests run as before.
- **Requested by:** maintainer. **Done by:** Claude. Reviewed by Claude, nobody else.
- **Deployed:** Preview 4.4, 22 December 2026.

## 2026-12-22 — The places menu no longer covers the search box
- **What:** On tablets the places menu covered the search box. Now they sit side by side.
- **Why:** Found while using the demo as a family member.
- **Checked:** Together with the other changes of this batch: 806 album tests (4 skipped), 247 page tests, 40 service tests, the recognition journey, the Mac build and its import checks, and the documentation check. The owner's private words are not in it. **Not checked:** Not tried in Safari or Firefox.
- **Requested by:** maintainer. **Done by:** Claude. Reviewed by Claude, nobody else.
- **Deployed:** Preview 4.4, 22 December 2026.

## 2026-12-22 — Preview 5 plan: the owner's decisions and weak home servers
- **What:** The plan records the owner's decisions, the rule for photos with at least two family members, and what weak home servers need.
- **Why:** Several people build from this plan.
- **Checked:** Together with the other changes of this batch: 806 album tests (4 skipped), 247 page tests, 40 service tests, the recognition journey, the Mac build and its import checks, and the documentation check. The owner's private words are not in it. **Not checked:** A plan only.
- **Requested by:** maintainer. **Done by:** Claude. Reviewed by Claude, nobody else.
- **Deployed:** Preview 4.4, 22 December 2026.

## 2026-12-22 — A check for private data before a push, a post or a merge
- **What:** `scripts/check-private.py` looks for the family's own words, birthdays, phone numbers and general signs such as tokens in the change, its commit messages and the whole checkout. The words stay in a file outside the repository, and a finding never prints them.
- **Why:** The repository is public.
- **Checked:** Together with the other changes of this batch: 806 album tests (4 skipped), 247 page tests, 40 service tests, the recognition journey, the Mac build and its import checks, and the documentation check. The owner's private words are not in it. **Not checked:** 13 tests of its own. A street or a phone number that is not in the list is not found.
- **Requested by:** maintainer. **Done by:** Claude. Reviewed by Claude, nobody else.
- **Deployed:** Preview 4.4, 22 December 2026.

## 2026-12-22 — Setup finds ffmpeg and says what is missing
- **What:** Setup finds ffmpeg and ffprobe, checks whether the build can handle family videos and HDR, and says in English and Ukrainian what is missing and how to install it. The recorded ffmpeg survives a Homebrew upgrade. Folders that any Windows account can create are not searched.
- **Why:** Videos in Preview 5 need both programs, and families should learn about a gap during setup.
- **Checked:** Together with the other changes of this batch: 806 album tests (4 skipped), 247 page tests, 40 service tests, the recognition journey, the Mac build and its import checks, and the documentation check. The owner's private words are not in it. **Not checked:** No real ffmpeg was used on the reviewer's Mac.
- **Requested by:** maintainer. **Done by:** od-dev. Reviewed by Claude.
- **Deployed:** Preview 4.4, 22 December 2026.

## 2026-12-22 — Plan Preview 5: import contract v2.2, videos, repeat imports and Docker
- **What:** Two new pages describe what Preview 5 will add: resumable video upload, batches of photos or of videos, how videos are stored, checked, played and placed, importing a library again without second copies, and the album in Docker. Nothing in them is built yet, and both pages say so.
- **Why:** The import contract and the database change, so the design comes before the code. Several people can then build at once.
- **Checked:** The documentation check, the album, page and service tests on the combined tree, and the whole change read for family data. The owner's privacy scanner did not run: the owner allowed this merge without it. Nobody else reviewed it, and nothing was tried in code.
- **Requested by:** maintainer. **Done by:** Claude.
- **Deployed:** not needed, documentation only.

## 2026-12-22 — Claude is the main approver and merges passed pull requests during Preview 5
- **What:** Claude is the only one who merges, and a change written by Claude needs no second reviewer. For Preview 5 the owner's yes to merges is given in advance: a pull request is merged once the review, the full local Mac run, the checks and the search for real family data have passed. Tags, releases, website changes and family updates still need the owner's word each time.
- **Why:** The owner asked for it, so that passed work does not wait.
- **Checked:** The album, page and service tests on the combined tree, the documentation check, and the whole change read for family data. The owner's privacy scanner did not run: the owner allowed this merge without it. Nobody else reviewed it.
- **Requested by:** maintainer. **Done by:** Claude.
- **Deployed:** not needed, rules only.

## 2026-12-20 — Prepare Preview 4.3.1 for the album and both import apps
- **What:** The album, the Windows app and the Mac build now report Preview 4.3.1. The known limits, in English and Ukrainian, name Preview 4.3.1 for Mac and Windows. Preview 4.3.1 is Preview 4.3 with two fixes: in Photos to decide, Add all places what still fits and answers go through on a busy album; Update trip names renames trips the album named; titles a person gave, trips with hand-corrected dates and trips named after a family place stay as they are.
- **Why:** The maintainer found while testing 4.3 that Add all did nothing, single answers were refused while background passes ran and Update trip names renamed nothing, and asked for a 4.3.1 release.
- **Checked:** Album tests, all interface suites, the documentation check and the version markers on the merged tree. No real photos.
- **Requested by:** maintainer. **Done by:** Claude.
- **Deployed:** not yet.

## 2026-12-20 — Update trip names renames trips the album named, even with covers, stacks or other edits
- **What:** Homes and trips → Update trip names now keeps titles a person gave (written in the event editor or named by an import), trips whose dates were corrected by hand and trips named after a place the family gave nearby events, as before. A cover vote, a series, stacked similar shots or a saved edit without a title no longer count as a changed title. Apply goes ahead when the same renames are still due under the write lock, instead of being refused by any background change since the preview.
- **Why:** The maintainer found on Preview 4.3 that Update trip names said all names were up to date and counted every trip as a title he had changed, although the album had named them.
- **Checked:** A new test on fictional data (cover vote and stack, a note, a family title) that fails on the 4.3 code and passes now, the existing trip names test, the album tests and the privacy scan. Not checked on the family album.
- **Requested by:** maintainer. **Done by:** Claude.
- **Deployed:** not yet.

## 2026-12-20 — Photos to decide: Add all places what still fits, and answers go through on a busy album
- **What:** Add all to suggested trips places every photo whose suggestion still fits and leaves only the others open, with a count of them, instead of refusing the whole answer when one suggested trip is no longer offered. When the album changed between the calculation and the write lock, the answer now uses the fresh calculation under the lock, with the same checks (each choice still open, only the chosen photos move); before, any difference in the events to write refused it. The admin page's counter no longer gives the trip list a new version when the list itself is unchanged. A refused answer is tried once more on the fresh list if the same choice is still offered. Each refusal names its reason in the service journal.
- **Why:** The maintainer found on Preview 4.3 that Add all never did anything and single answers were refused while background passes ran; the page only said the album changed and showed the same photos.
- **Checked:** Three new tests on fictional data that fail on the 4.3 code and pass now (one stale suggestion among four, a destination renamed between calculation and lock, the counter between the list and the answer), the existing trip question tests, the album tests and the privacy scan. Not checked on the family album.
- **Requested by:** maintainer. **Done by:** Claude.
- **Deployed:** not yet.

## 2026-12-20 — Prepare Preview 4.3 for the album and both import apps
- **What:** The album, the Windows app and the Mac build now report Preview 4.3. The known limits, in English and Ukrainian, use the new Events & trips names and add Highlights: drafts are private, Approve for the album and TV shows a highlight to the family and the TV, Hide from the family takes it back, Undo last change reverses one step, and videos need FFmpeg.
- **Why:** Preview 4.3 brings highlights with music and video, the reorganised admin area and the maintainer's requests from testing 4.2: Photos to decide, Documents select all and Show selected, plain Training texts, events editable only by administrators, relatives and friends kept out of album filters, places by name, merging events, reasons for hidden photos and video progress.
- **Checked:** Album tests, all interface suites, the documentation check and the version checks in the packaging script on the merged tree. No real photos.
- **Requested by:** maintainer. **Done by:** Claude; reviewed by Astra.
- **Deployed:** not yet.

## 2026-12-20 — Highlights: who sees them, Hide from the family and Undo last change
- **What:** Every highlight says who sees it: only administrators while it is a draft, the family in the album and on the TV once approved, or the last approved version while edits wait. Hide from the family makes an approved highlight private again; open album and TV pages drop it at once without a reload, and its finished video stays for administrators. Undo last change reverses one edit, approval or hiding, and says what it will undo. Photo card actions sit in a two by two grid and no longer break words.
- **Why:** In the first-use check the maintainer could not find where to control what the TV shows or how to undo the last action.
- **Checked:** Album tests including unpublishing (family and TV lists empty), exact restore by undo, a second undo refused and undo after approval; interface suites in English and Ukrainian; three browsers at once on fictional data; a repeat of the check task, passed by the maintainer.
- **Requested by:** maintainer. **Done by:** Astra; reviewed by Claude.
- **Deployed:** not yet.

## 2026-12-20 — Admin area reorganised into seven places
- **What:** The admin area has seven destinations: To review, People & pets, Events & trips, Highlights, Hidden photos, Other tools and Change history. People work in one workspace with Back and Forward, a comparison with a confirmed photo and folded family profiles. Hidden photos can be filtered by reason. Events & trips finds an event by year or title and keeps trip decisions apart from home and grouping rules. Leaving a page with unsaved profile, home, settings, music or highlight changes asks first. Change history can be searched.
- **Why:** The maintainer approved the redesign prototype so that each task has one obvious place.
- **Checked:** Each of five steps on its own: album tests, all interface suites, the documentation check, the privacy scan and a browser check on fictional data. The maintainer did five first-use tasks on a separate fictional album; four passed at once, the fifth after the fix above.
- **Requested by:** maintainer. **Done by:** Astra; reviewed by Claude.

## 2026-12-20 — Imports: no crash when two threads read the country map at once
- **What:** The album builds the country outlines first and marks them as loaded last, under a lock. Before, a second thread could see the map as loaded while its outlines were still missing and stop an import.
- **Why:** Astra found it as an intermittent failure in the Windows CI run for Preview 4.3.
- **Checked:** A new test that fails on the old order and passes now, eight threads loading the map at once, the album tests and the privacy scan.
- **Requested by:** Astra. **Done by:** Claude; reviewed by Astra.
- **Deployed:** not yet.

## 2026-12-20 — Highlights: making a video shows what is happening and how long is left
- **What:** After "Make video" the button says "Starting…", then the Video box shows the stage ("Preparing photos · 12/150", "Making the video", "Adding music", "Finishing the file"), the percentage and about how long is left. When the video is done a note and "Video ready" say so. A photo whose file cannot be read is now left out and counted ("1 photo could not be read and was left out of the video") instead of failing the whole video; "Video out of date" now says why and asks to make the video again. The service now moves the bar while it prepares the photos (the first quarter) and reports the stage with `stage`, `step` and `steps`.
- **Why:** The maintainer's 4.3 test: after "Make video" it was not clear what happened next, and a large highlight never offered a download while a small one did. The bar stood at 0% while the photos were prepared, which is the longest part for many photos or 4K.
- **Checked:** Full local run. Service tests: the stage and photo count during and after a render. Page tests in English and Ukrainian: stage names, counts, no estimate until the bar has moved, minutes left, a new estimate for a new video. A real ffmpeg render of a 65-slide show with music (three parts joined) on the Ubuntu job. An unreadable photo is left out and counted; none readable fails with a clear message.
- **Requested by:** maintainer. **Done by:** Claude.
- **Deployed:** not yet.

## 2026-12-20 — Admin: hidden photos say why they are hidden
- **What:** `GET /api/admin/hidden` now gives every hidden photo `reasons` (the reasons of its active holds: manual, documents, nudity, series, import) and `holds` (`{reason, source, at}`). Photos hidden before holds existed get `[]`. Read only; restoring is unchanged.
- **Why:** The maintainer asked for Hidden photos grouped by why they are hidden (privacy, documents, by hand). The new admin page needs the reason from the service instead of guessing.
- **Checked:** Full local run. Admin test with made-up photos: a hide by hand lists `manual`, an added documents hold lists both with its source, a photo without holds lists `[]`.
- **Requested by:** maintainer. **Done by:** Claude.
- **Deployed:** not yet.

## 2026-12-20 — Events: merge two into one from the event editor, and separate them again
- **What:** The album's event editor (administrators only) lists the events closest in date under "Merge with another event". "Merge" joins that event into this one: one event with this event's title, place and description, the other's description below under its title, the photos, hidden photos and stacks of both; a trip stays a trip. "Separate the merged events again" puts both back exactly as they were, as long as the merged event was not changed since. New routes: `GET /api/admin/events/<id>/nearby`, `POST …/merge`, `POST …/separate`.
- **Why:** The maintainer's 4.2 test: a trip that fell apart into two events could not be joined again from the album.
- **Checked:** Full local run. New test with made-up events: nearest first, administrators only, the same or an unknown event refused, one title and description after merging, both events back after separating, a second separate refused, and a change after merging blocks the automatic separate.
- **Requested by:** maintainer. **Done by:** Claude.
- **Deployed:** not yet.

## 2026-12-20 — Places by name: events and homes without coordinates
- **What:** In the album's event editor, typing in "Place" lists matching cities, regions and islands; picking one sets the place and its point. Photos of that event without their own location are then shown there, on the map and in its country; photos with coordinates keep theirs. Typing by hand or emptying the place takes the point away. In Homes and trips, "Find the place by name" fills a home's place name and coordinates. The search (`GET /api/admin/places`, administrators only) uses the place list that ships with the album, in English and Ukrainian; Russian and Ukrainian spellings meet. Nothing goes to an outside service.
- **Why:** The maintainer's 4.2 test: an event said "Location not yet set" and the only way to fix it was coordinates.
- **Checked:** Full local run. New tests on made-up places: search by first letters in either language, consonant matching across Cyrillic spellings, regions and islands, short queries; administrators only; a chosen point locates only photos without coordinates and is undone with `null`; invalid points refused; labels and escaping on the album page.
- **Requested by:** maintainer. **Done by:** Claude.
- **Deployed:** not yet.

## 2026-12-20 — Album: only a signed-in administrator edits events; music titles from the file name
- **What:** On the album page, Edit, Add a memory and the remove controls appear only when an administrator is signed in on the admin page. Visitors only look. Saves go to `POST /api/admin/events/<id>`, which needs the admin cookie. The old open address `POST /api/events/<id>` answers 401 for everyone. Music: choosing an audio file fills an empty track title with the file name without its extension.
- **Why:** The maintainer's 4.2 test: anyone on the home network could rename, re-place or empty an event. Most music files are already named after the track.
- **Checked:** Full local run. New tests: a visitor gets 401 on both addresses and nothing is saved; a signed-in administrator saves; the album page shows no editing to visitors; the title helper in both languages. Tests that edit events now sign in.

## 2026-12-20 — People: recognise relatives and friends without showing them in the album
- **What:** On the Family page, Relatives and Friends have "Show in the album and on TV". Off keeps the person recognised and available for highlights, but out of the album's people filter and the TV. Family and pets are always shown. Flows that do not send the choice keep the stored one.
- **Why:** Highlights need many recognised people, but children and grandparents only need the close family in the album and on TV.
- **Checked:** Tests with made-up people: the choice is saved for a friend and ignored for family and pets, survives a save without the field, is cleared when the person moves into the family, and leaves the album filter and the TV filter in English and Ukrainian.
- **Requested by:** maintainer. **Done by:** Claude.
- **Deployed:** not yet.

## 2026-12-20 — Trips: answers go through while the album works in the background
- **What:** "Add all to suggested trips" and "Apply choice" in Photos to decide work again on a busy album. If anything changed since the list was shown, the answer is calculated once more under the write lock. It is applied only if the events to write are the same, so an edit to an affected event, or a choice that no longer fits, still refuses it and nothing moves. The list also loads on a busy album, and each refusal is written to the service journal with its reason.
- **Why:** After an update, background passes (covers, privacy and document checks) change the album every few seconds. Every answer was refused as "The album changed" and the same photos stayed in the list.
- **Checked:** Tests with made-up photos: answers and "Add all" while covers, holds and uploads change in the background; a renamed destination trip is accepted; a deleted destination or an edited source event refuses the answer and nothing moves; undo still restores the queue.
- **Requested by:** maintainer. **Done by:** Claude; reviewed by Astra.
- **Deployed:** not yet.
## 2026-12-20 — Documents: show selected photos again, and plain words in Training
- **What:** In Organize → Documents, "Show selected in the album" now shows the photos again. It sends them in parts of 96 with a retry key, shows any refusal above the list, and has "Select all shown" and "Clear selection". Training filter cards say what "suggestions only" means: the album hides nothing by itself until its accuracy is checked and auto-hide is turned on.
- **Why:** The button asked for confirmation and then did nothing: the service refused the request without a retry key, and the error line was at the bottom of a long list. The line "Not checked yet — suggestions only" was unclear.
- **Checked:** Page tests in English and Ukrainian with made-up photos: one photo, 130 selected photos in two requests with their own keys and one confirmation, and a refusal that stays visible after the list reloads.
- **Requested by:** maintainer. **Done by:** Claude; reviewed by Astra.
- **Deployed:** not yet.

## 2026-12-20 — Highlights in the local TV preview and Samsung screen saver control
- **What:** The read-only desktop preview now passes Trips, Old photos and approved highlights with their music and videos. On Samsung TVs with the app API, leaving a highlight turns the system screen saver back on.
- **Why:** A family can try the same shows on a computer and a TV. A repeating show should keep playing on the TV.
- **Checked:** A generated album reproduced missing data in the preview. The corrected preview passed audio range requests, MP4 download and withdrawal after hiding a photo. Chrome checked the Samsung calls with a simulated remote. No physical TV test.
- **Requested by:** maintainer. **Done by:** Astra; reviewed by Claude.
- **Deployed:** not yet.

## 2026-12-20 — Highlights: watch approved shows in the album and on TV
- **What:** Approved highlights with visible photos appear in the album and between years and events on TV. Choose a show to play it with music. On TV, press Play to repeat and Back to return to the row.
- **Why:** The family can watch a finished show while an administrator works on the next version.
- **Checked:** Chrome playback in English and Ukrainian at desktop and phone widths, sound recovery, draft visibility, TV navigation, repeat, resume and Back. The tests used made-up data and a simulated remote.
- **Requested by:** maintainer. **Done by:** Astra; reviewed by Claude.
- **Deployed:** not yet.

## 2026-12-20 — Highlights: the editor and a shared player
- **What:** Administrators can build a show, fit the photos to music, preview it, choose a cover, pin, replace or reorder photos and approve the result. Refresh shows the proposed additions and removals. The editor uses the same player as the family album.
- **Why:** Families can check the order, music and timing before sharing a selection at home.
- **Checked:** Album and translation tests, installed pages in Chrome in both languages and themes, desktop and phone widths, edit and discard, refresh and approval, audio timing and a real video export on generated media. No physical phone test.
- **Requested by:** maintainer. **Done by:** Astra; reviewed by Claude.
- **Deployed:** not yet.

## 2026-12-20 — Highlights: export a show as a video file
- **What:** An approved highlight can be saved as an MP4 video in 1080p or 4K, to download and play anywhere. The video has the title card, a year card for each year, the photos with crossfades, the optional slow zoom and age captions, the end card and the highlight's music, looped or played once. Frames are drawn again from the album's web copies, never the originals, and the file carries no date, place or camera data. One video is made at a time, with progress, Stop and Delete. A video is offered only while it still shows exactly the approved photos: a later change, or a photo hidden since, withdraws it. Videos are kept outside the backup and deleted with their highlight. ffmpeg is optional: setup checks for it and explains how to install it.
- **Why:** The maintainer asked for highlights of a person or a holiday, for example New Year or a birthday, shown on the TV and also as a video file for places without the album or Wi-Fi.
- **Checked:** Album tests with a stand-in for ffmpeg: commands for both sizes and both music endings, no EXIF in any frame, one render at a time, Stop, a change or a hidden photo during and after a render, a missing file, restart recovery, long titles inside the frame and year cards after a manual move. A real render with ffprobe checks of length, codecs, size and metadata runs where ffmpeg is installed; Astra ran it on made-up photos. Not checked: a real render with music.
- **Requested by:** maintainer. **Done by:** Claude; reviewed by Astra.
- **Deployed:** not yet.

## 2026-12-20 — Highlights: a private music library for shows
- **What:** Administrators can upload music for highlights, rename tracks and delete them. Each track is checked and remuxed without tags or artwork, so no names, dates or pictures from the file reach the album. Tracks are kept in the backup. Family members hear a track only within an approved highlight that uses it.
- **Why:** The maintainer asked for highlights of a person or a holiday, for example New Year or a birthday, with music, shown on the TV and as a video file.
- **Checked:** Album tests for upload, rename, delete, a track still used by an approved highlight, refused files, tag and artwork removal, backup and restore, and family access only through an approved highlight; interface tests in English and Ukrainian. No real music or photos.
- **Requested by:** maintainer. **Done by:** Astra; reviewed by Claude.
- **Deployed:** not yet.

## 2026-12-20 — Highlights: choose the best photos of a person or a holiday (server)
- **What:** The album server can build a highlight: the best photos of chosen people over a period or an occasion (New Year, Christmas, both, birthdays, trips or chosen events), fitted to a length and a time per photo. Photos are spread over the years, one per series, with the strongest from each event. The administrator can rebuild, pin, remove, replace with one of the suggested alternatives, reorder and pick the cover, then approve. Family members see only the approved version, and photos hidden later leave it at once.
- **Why:** The maintainer asked for highlights of a person or a holiday, for example New Year or a birthday, to show on the TV and as a video file.
- **Checked:** Album tests on a made-up family for selection, occasions, birthdays, edits, stale requests, approve and discard, the family view and hidden photos, plus Astra's review with all checks green. No real photos.
- **Requested by:** maintainer. **Done by:** Claude; reviewed by Astra.
- **Deployed:** not yet.

## 2026-12-20 — Prepare Preview 4.2 for the album and both import apps
- **What:** The album, the Windows app and the Mac build now report Preview 4.2. The known limits, in English and Ukrainian, point to Documents → Check all photos again, the Teach and Results tabs in People and Pets, and Homes and trips → Update trip names.
- **Why:** Preview 4.2 brings the maintainer's requests from testing 4.1. People and Pets separate teaching from results, with per-person photos and "Not X". Family counts confirmed and found photos. Photos show their date and place. Covers are cropped around faces. Photos to decide no longer refuses answers while recognition runs. Documents can be checked again. Trips are named after their city, island or region.
- **Checked:** Version checks in the packaging script, the album tests, all interface suites, both importer suites, the interruption and resume test and the documentation check on the merged tree. No real photos.
- **Requested by:** maintainer. **Done by:** Astra; reviewed by Claude.
- **Deployed:** not yet.

## 2026-12-20 — Trips: name them after their city, island or region
- **What:** Trips are named after the most precise place that fits all their photos: the city when most photos are near one city, a large island when they are all on it, the region when they share one, otherwise the country as before. Names come in English and Ukrainian from a place list built into the album, from GeoNames (CC BY 4.0), so photo locations never leave the server. Homes and trips has "Update trip names" with a preview and undo for trips imported earlier. Names you gave a trip yourself are never changed. The undo keeps only the old names, expires after 30 days, and leaves a later homes regroup undoable.
- **Why:** The maintainer asked for "city / province / country, whatever can be found", for example naming a trip after the island rather than the country.
- **Checked:** Album tests, all interface suites in English and Ukrainian, the documentation check, and tests with made-up places for cities, nearby towns, borders, islands, regions, the date line, family names, retitles, a second trip at the same place, undo after a regroup and an empty apply. Astra checked the page in Chrome in both languages, including a retry after a network error.
- **Requested by:** maintainer. **Done by:** Claude; reviewed by Astra.
- **Deployed:** not yet.

## 2026-12-20 — Documents and screenshots: "Check all photos again"
- **What:** Documents and screenshots now has "Check all photos again", like the Privacy check. It checks every visible photo with the reader and rule that new photos use. Matches are hidden as documents and listed under "Hidden as documents", where "Show in the album" returns them and teaches the check. Photos someone already kept, returned or answered are left alone. One check runs at a time, with Stop and progress. If another administrator already started a check, or a status request fails, the page shows the running check and never repeats a start or stop.
- **Why:** The maintainer asked for a way to run the document check again, as Privacy check allows.
- **Checked:** 722 album tests, all interface suites, the documentation check, and a test for consent, a match hidden and returned, a second check leaving a returned photo alone, one check at a time, and Stop, including Stop on the last photo. Astra checked the page in Chrome in English and Ukrainian with a 409 and failed status requests. Not checked: a real reader on a real album.
- **Requested by:** maintainer. **Done by:** Claude; reviewed by Astra.
- **Deployed:** not yet.

## 2026-12-20 — People and Pets: Teach and Results tabs
- **What:** People and Pets are separate entries in the menu and in Training. Each has two tabs. **Teach** holds the rounds and groups. **Results** shows each person or pet with the photos you confirmed, the photos the album found itself, the photos waiting for an accuracy check and library names, plus a photo list with date and place and an undoable "This isn't X". It also shows a progress bar while the album checks photos and "All photos checked" when it is done. "Find a relative" and "All groups" are now one All groups list. Not family, Not our pets and Later are folded below the results.
- **Why:** The maintainer asked to keep teaching separate from the results of recognition, and to see and correct the photos found for each person and pet.
- **Checked:** Album tests, all interface suites in English and Ukrainian, the documentation check, Chrome in both languages, and a joint run with the Results API and the People fix. No real photos.
- **Requested by:** maintainer. **Done by:** Astra; reviewed by Claude.
- **Deployed:** not yet.

## 2026-12-20 — People: show what was saved and let unverifiable faces leave the queue
- **What:** After each People answer the page says what was saved. If a face can no longer be verified, the answer names that face instead of failing silently. Such a face can still go to Later or Not a family member, with no guessed position, name or exclusion, and undo puts it back. A card with two faces of one photo can now be finished.
- **Why:** The maintainer reported groups that came back after he answered them. These are two causes that could make a group return. The data checked so far does not explain his two groups, so this is not marked as fixed for them.
- **Checked:** Album tests, interface suites in English and Ukrainian, Chrome, and tests for a lone unavailable face, an unavailable suggestion and two faces of one photo. Counts-only checks on a copy of a family album, with no pictures opened.
- **Requested by:** maintainer. **Done by:** Astra; reviewed by Claude.
- **Deployed:** not yet.

## 2026-12-19 — Results for People and Pets: counts, photo lists and an undoable "Not X"
- **What:** The server now gives People and Pets a Results view, separate from teaching. Each person or pet has counts: photos you confirmed, photos the album found itself, photos waiting for an accuracy check, and library names. It also shows whether the check of all photos has finished, with the not-family and later groups folded away. Each count opens its photos, newest first, with date, place and full size. "Not this person" removes a name from one photo: a confirmed face goes back to Later and the album keeps the refusal, and a found name pauses that person's automatic names until a new check. Undo restores exactly what changed, or says it can no longer be undone. Hidden and privacy-held photos are left out. Names without a face show where to change them.
- **Why:** The maintainer asked to see what recognition has learned and found per person and pet, and to correct it, instead of only answering rounds.
- **Checked:** 718 album tests, all interface suites, the documentation check, and tests for counts, paging, hidden photos, stale pages, undo after a later change, Forget and photo purge, and the pet check states. No real photos.
- **Requested by:** maintainer. **Done by:** Claude; reviewed by Astra.
- **Deployed:** not yet.

## 2026-12-19 — Count confirmed and found photos on the Family page
- **What:** Each person's card on the Family page counts three kinds of photos: library names, faces confirmed in People, and photos where the album found the person itself. "Remove" shows only while none of these exist. The server refuses to remove a member, or turn a person into a pet or back, while confirmed faces, names the album found, pet labels or approved name updates still point to them. It checks again under the write lock. Rows left behind for someone already removed no longer block other edits.
- **Why:** The maintainer saw "No photos with this person yet" and a Remove button for a grandmother whose faces he had confirmed in People.
- **Checked:** 717 album tests, all interface suites, the documentation check, and tests for a person only the album found, a decision saved while the page was open, an approved name update and a person turned into a pet. No real photos.
- **Requested by:** maintainer. **Done by:** Claude; reviewed by Astra.
- **Deployed:** not yet.

## 2026-12-19 — Show each photo's date and place in People and Pets
- **What:** Photos in People and Pets show "date · place": face groups, the group being named, the quick round, Other faces, pet tiles and the full-size viewer caption. The place is the photo's own, else its event's, else "Place unknown". A year-only photo shows its year, an undated one "Year unknown", and a pet photo still waiting in Sort imports shows the date from its upload.
- **Why:** The maintainer asked for the date and place to tell similar photos apart.
- **Checked:** 714 album tests, all interface suites in English and Ukrainian, server tests of the values, and the documentation check. No real photos.
- **Requested by:** maintainer. **Done by:** Claude; reviewed by Astra.
- **Deployed:** not yet.

## 2026-12-19 — Let trip answers through while the album works in the background
- **What:** In Homes and trips → Photos to decide, "Apply choice" and "Add all to suggested trips" work again while the album is busy. An answer is refused only when something grouping depends on changed: events, grouping rules, hidden or removed photos, manual edits, stacks, series or covers. That check runs again under the write lock, and a placement is never retried.
- **Why:** The maintainer found that every answer reloaded the page with "The album changed" and nothing moved. Recognition, pet and privacy checks write to the album all the time, and any write counted as a change.
- **Checked:** 716 album tests, all interface suites, the documentation check, a test that reproduces the maintainer's failure, and a test for an event edited just before the regroup. No real photos.
- **Requested by:** maintainer. **Done by:** Claude; reviewed by Astra.
- **Deployed:** not yet.

## 2026-12-19 — Keep faces in view on album and TV covers
- **What:** Covers in the album feed, on the event page and on the TV keep the people in frame. The album works out one focus point per photo from the faces it has found, fits the whole group when it can, and otherwise keeps the larger faces. Tiny background faces do not pull the crop. A focus or cover chosen by hand always wins. Photos without faces lean towards their main subject, else the upper third. The TV now crops for its real 16:9 card and again after a resize.
- **Why:** The maintainer saw covers that cut off faces and were centred on the middle of the photo.
- **Checked:** 716 album tests, all interface suites, the TV in Chrome, rotation and resize cases, and the documentation check. Only one point per photo reaches the album, never face boxes or names. No real photos, no physical TV.
- **Requested by:** maintainer. **Done by:** Astra; reviewed by Claude.
- **Deployed:** not yet.

## 2026-12-19 — Open visible photos full size in Pets and training rounds
- **What:** "Open full size" in Pets and in training rounds shows the photo again. The admin media route now also serves photos in events that are in the album, to administrators only. Photos deleted for good are still refused.
- **Why:** The maintainer found a broken image in the Pets viewer in Preview 4.1. The route served hidden photos only, and the earlier test checked only the address.
- **Checked:** 714 album tests, all interface suites, the documentation check, and a test that compares the bytes served. No real photos.
- **Requested by:** maintainer. **Done by:** Claude; reviewed by Astra.
- **Deployed:** not yet.

## 2026-12-19 — Prepare Preview 4.1 for the album and both import apps
- **What:** The album, the Windows app and the Mac build now report Preview 4.1. The known limits point to Homes and trips → Photos to decide, in English and Ukrainian.
- **Why:** A quick follow-up to Preview 4 after the maintainer's test: trips that stayed days after a regroup, a lasting list of trip photos to decide, full-size review photos, Documents in the menu again, and Pets' "Not our pet".
- **Checked:** Version checks in the packaging script, the album tests, all interface suites and the documentation check on the merged tree. No real photos.
- **Requested by:** maintainer. **Done by:** Astra; reviewed by Claude.
- **Deployed:** not yet.

## 2026-12-19 — Keep uncertain trip photos in a lasting list (Photos to decide)
- **What:** Homes and trips keeps a saved list of trip photos to decide, with a count, the reasons, full-size view, a preselected suggested trip, "At home that week", "Its own event" and "Decide later". One answer, or all current suggestions at once, can be applied and then undone. Overview and the post-import guide link to the list.
- **Why:** Undecided photos were visible only while previewing home settings, and "Keep separate" was unclear. The maintainer asked for a place to come back to.
- **Checked:** 714 album tests, all interface suites, synthetic HTTP cases (501 suggestions with one undo, source locks, hidden photos, stale choices, renamed and removed trips), and Chrome on fictional fixtures in both languages. No real photos.
- **Requested by:** maintainer. **Done by:** Astra; reviewed by Claude.
- **Deployed:** not yet.

## 2026-12-19 — Open review photos full size, bring Documents back, set aside pets that are not ours
- **What:** Review photos open in a full-size viewer with previous/next, zoom and the card's decisions, in Privacy check, Sort imports, Documents, Hidden by filter, Training rounds and trip questions. "Documents" is in the menu again, with waiting documents and documents that are hidden and can be returned. Pets has a full-size button on each tile and "Not our pet" for groups of animals that are not family pets, with a way back.
- **Why:** The maintainer needs to see details before deciding, missed the Documents page, and wants to set aside other people's animals without deleting them.
- **Checked:** 708 album tests, all 8 interface suites, viewer and Documents tests in both languages, a service test for Not our pet, and Chrome on fictional fixtures. No real photos.
- **Requested by:** maintainer. **Done by:** Claude; reviewed by Astra.
- **Deployed:** not yet.

## 2026-12-19 — Let kept trips follow their located photos and take doubtful photos
- **What:** An event that was changed by hand or is referenced elsewhere keeps its photos, but its kind now follows its photos that have a location, so photos without GPS no longer keep a trip as a day. The preview lists every event it leaves as it is, with the reason. Trip questions also offer kept trips on their dates, ranked by travellers and date. Answers can be placed one at a time without a full regroup, and only the events involved change. Undo covers all of it.
- **Why:** In local checks, several family trips stayed days after a regroup because of one photo without GPS or a lock from a stack, and doubtful trip photos had no trip to join.
- **Checked:** 708 album tests, all interface suites, fictional events covering type-only changes, missing homes, suggestions, apply and place with undo, removed and renamed trips, an untouched unrelated event, an exact GPS match and 501 picks. No real photos.
- **Requested by:** maintainer. **Done by:** Claude; reviewed by Astra.
- **Deployed:** not yet.

## 2026-12-19 — Prepare Preview 4 for the album and both import apps
- **What:** The album, the Windows app and the Mac build now report Preview 4. The known limits explain choosing the TV language, ongoing processing after a Windows import, and how trips treat photos without GPS, in English and Ukrainian.
- **Why:** This release gathers the night-shift work since Preview 3.2:
  - trips that follow each photo's location when only part of the family travels;
  - people and pets across imports;
  - a guided review after each import and the restored private-photo hold;
  - the TV language switch;
  - faster Mac scans;
  - Windows imports of unlabelled photos, with dark and high-contrast themes;
  - safer proxy, backup and blocked-import handling.
- **Checked:** Version checks in the packaging script, 707 album tests, 131 interface tests, 19 TV tests, the import journey, the service test and the documentation check, all on the merged tree. No real photos.
- **Requested by:** maintainer. **Done by:** Astra; reviewed by Claude.
- **Deployed:** not yet.

## 2026-12-19 — Hold private photos again with the zone and scene rule
- **What:** A photo is held for review when a direct detection of exposed genitals or exposed female breasts scores 0.25 or higher, or when the private-scene score is 0.40 or higher. The whole-album check starts at 0.25 and always includes the scene check. Thresholds learned under the 0.60 start are not reused. Learned Hide limits stay.
- **Why:** In local checks, the 17 December change to "direct detections at 0.60 only" missed most private photos. This rule finds far more, and it holds only a small share of ordinary photos. It is the maintainer's choice.
- **Checked:** Synthetic score fixtures at each boundary, old saved rules, learned limits and the document and screenshot checks. No images were used.
- **Requested by:** maintainer. **Done by:** Claude.
- **Deployed:** not yet.

## 2026-12-18 — Report failed processing to operators
- **What:** Status and the installation check warn about failed background jobs.
- **Why:** An available album may still need attention.
- **Checked:** A simulated failed job, recovery and an independent readiness probe.
- **Requested by:** maintainer. **Done by:** Astra.
- **Deployed:** not yet.

## 2026-12-18 — Recognize old prints during document review
- **What:** An administrator who has checked rephotographed prints can add them to Old photos from Documents and screenshots, individually or together. The album can ignore the date of the camera copy. Names are optional.
- **Why:** Scans of family photographs sometimes resemble sheets of paper. Neither a made-up date nor a known name should be needed to share them.
- **Checked:** Fictional folder imports, independent holds, explicit confirmation, stale records, rollback, undo, date preservation and both languages. No real photos.
- **Requested by:** maintainer. **Done by:** Astra.
- **Deployed:** not yet.

## 2026-12-18 — Follow the timeline through Old photos
- **What:** The archive is the last year choice. Administrators can also approve prints from All waiting, including scans mistaken for documents.
- **Why:** The year strip should agree with moving to older dates.
- **Checked:** Year ordering, deep links, archive-only albums and filters.
- **Requested by:** maintainer. **Done by:** Astra.
- **Deployed:** not yet.

## 2026-12-18 — Review photo orientation
- **What:** Administrators can check thumbnails for sideways or upside-down faces and correct the display of any visible album photo. Review one suggestion at a time or browse by year and event. Only saved choices affect the album and TV.
- **Why:** Scans and older pictures can arrive with no reliable orientation tag. The original files stay intact.
- **Checked:** Synthetic images and detector results, permissions, visibility changes, stale edits, original preservation and both languages. No real library or live model test.
- **Requested by:** maintainer. **Done by:** Astra.
- **Deployed:** not yet.

## 2026-12-18 — Compact admin forms and headings
- **What:** Admin headings use a smaller scale. The group menu and move controls have a separate row above names. Training takes you to the panel you opened and keeps the comparison with library labels folded until needed.
- **Why:** The year selector style had enlarged ordinary dropdowns.
- **Checked:** Shared styles and family controls in both languages on narrow and wide layouts.
- **Requested by:** maintainer. **Done by:** Astra.
- **Deployed:** not yet.

## 2026-12-18 — Private review with visible previews
- **What:** Opening Private review shows thumbnails and the count of eligible imports that can resume with one confirmation. All waiting keeps private thumbnails covered.
- **Why:** An administrator already in this view can compare pictures without opening every preview or finding another tab for the group action.
- **Checked:** Synthetic mixed holds, navigation, cancellation, individual approvals, current receipts and both languages. No family data or model downloads.
- **Requested by:** maintainer. **Done by:** Astra.
- **Deployed:** not yet.

## 2026-12-18 — Review old family prints before sharing
- **What:** Sort imports suggests undated black-and-white and sepia prints with a detected face. Administrators can review other undated imports, approve selected photos without names, and add names later. The album shows an Old photos shortcut before the years. Fix dates starts with undated pictures across events, with a separate option to browse by year.
- **Why:** Scans may have neither a date nor a known name. A suggestion or a face confirmation alone must keep an undated folder import private.
- **Checked:** Synthetic imports, held photos, undo, optional names, year navigation and both languages. No real library or model accuracy test.
- **Requested by:** maintainer. **Done by:** Astra.
- **Deployed:** not yet.

## 2026-12-18 — Run a fresh exposure check from Privacy check
- **What:** An administrator can set a threshold for one local pass over visible photos. Each match is hidden immediately for review. Existing holds stay in place.
- **Why:** A previous import decision or a missed detection should not prevent a new check.
- **Checked:** Synthetic scores, errors, fresh and stale decisions, saved rotations, concurrent changes and both languages. No real library or live model test.
- **Requested by:** maintainer. **Done by:** Astra.
- **Deployed:** not yet.

## 2026-12-18 — Explain the album total
- **What:** Overview shows how published uploads relate to visible photos.
- **Why:** Hidden items and removed events can leave published records behind.
- **Checked:** Overlapping reasons, counts compared to the catalog, administrator access and both languages.
- **Requested by:** maintainer. **Done by:** Astra.
- **Deployed:** not yet.

## 2026-12-18 — Current processing counts
- **What:** The overview counts distinct photos once per unfinished stage. It clears finished bars and shows pending review and file errors separately from visible album totals.
- **Why:** Historical passes could inflate every bar and look like numbers of people, private pictures or covers.
- **Checked:** Repeated and overlapping jobs, waiting and error records, notifications and both languages with fictional data.
- **Requested by:** maintainer. **Done by:** Astra.
- **Deployed:** not yet.

## 2026-12-18 — Keep updates visible and recoverable
- **What:** Full updates stage media online and report progress. Compatible label-only changes leave the service running. The proxy listener signals temporary unavailability and readers can retry.
- **Why:** Administrators need to see when the service will pause and whether recovery worked.
- **Checked:** Synthetic updates, changed media, simulated failure and rollback, temporary proxy responses and bilingual read retries.
- **Requested by:** maintainer. **Done by:** Astra.
- **Deployed:** not yet.

## 2026-12-18 — Review every page of rotation suggestions
- **What:** Rotate photos offers navigation above and below each page. Save changes applies hand-adjusted previews across pages together. Leaving with unsaved edits shows a warning.
- **Why:** Only the first 24 suggestions were reachable. Preview changes were easy to lose.
- **Checked:** Five pages of invented pictures, saving, canceling navigation, stale and hidden photos, undo and both languages.
- **Requested by:** maintainer. **Done by:** Astra.
- **Deployed:** not yet.

## 2026-12-18 — Browse unnamed groups and follow suggestion updates
- **What:** Find a relative lists unnamed groups by photo count with page controls and single photos last. Pet examples have their own shortcuts. All groups keeps the selected name and waits for current suggestions.
- **Why:** Sample sizes concealed larger groups. During a refresh, suggestions could appear temporarily unnamed and a filter could look empty.
- **Checked:** Fictional group sizes, pages, people and pet filters, stale decisions, background states and both languages. No real photos or live reader run.
- **Requested by:** maintainer. **Done by:** Astra.
- **Deployed:** not yet.

## 2026-12-18 — Personal rounds and permission before verification
- **What:** The admin page tracks discovery answers in personal rounds and waits for updated suggestions. In the service, a successful fixed check can apply names with prior permission. New automatic names require a per-person upper error bound of 1% or less.
- **Why:** The first group could look like the end of training while the reader was still working. A round counter cannot establish accuracy.
- **Requested by:** maintainer. **Done by:** Astra.
- **Deployed:** not yet.

## 2026-12-18 — Resume cleared imports
- **What:** In Sort imports, confirm one return across pages after rechecking private uploads. The service revalidates the preview and preserves independent holds.
- **Why:** Old automatic flags left cleared photos waiting for individual decisions.
- **Requested by:** maintainer. **Done by:** Astra.
- **Deployed:** not yet.

## 2026-12-18 — Confirm pets in face groups
- **What:** The admin page lists pets. The local reader uses confirmed pet examples for separate suggestions that always require a decision.
- **Why:** A group containing a pet could only be assigned to a person or dismissed.
- **Requested by:** maintainer. **Done by:** Astra.
- **Deployed:** not yet.

## 2026-12-17 — Match the album and importers for Preview 3.2

An unmatched name on Mac used to default to a new member. Creation now requires an explicit choice and administrator sign-in. Preview lists unresolved cards and lets the user mark the remaining names together. Tested with fictional cards in English and Ukrainian, including cancellation, saved choices and switching albums. A real Windows desktop and private photo libraries were outside these checks. Requested by the owner. Implemented and reviewed by Astra. No server deployment.

## 2026-12-17 — Prepare matching Preview 3.1 downloads

The previous tag predates the fix for unavailable Apple Photos libraries. Keep that tag intact and give the album and both importers a new version. The packaging script checks the versions, removes Mac build paths and verifies the archives. The known limits explain which sources each app can read. Tested with a fictional library, an interrupted import, both packages and separate rollback copies from Preview 2 and Preview 3. A physical Windows desktop and a second Mac library remain unverified. Requested by the owner. Implemented and reviewed by Astra. No server deployment.

## 2026-12-17 — Import unlabelled photos into private review

The Mac app accepts plain folders and unnamed Takeout photos. New unlabelled imports wait privately for screening and a saved name or a verified, enabled match. Older clients keep their existing contract. Tested with fictional files and face readings. Requested by the owner. Implemented and reviewed by Astra. No deployment.

## 2026-12-17 — Use only direct detections for scored privacy holds

Set the starting threshold to 0.60 for exposed genitals and exposed female breasts. Scene, pose and other region signals alone no longer delay scored imports. This can miss private images. Keep learned Hide limits, earlier decisions, failed checks and the legacy reader safeguards. Pending holds require manual action even after a recheck. Verify with synthetic scores at the boundary, mixed imports, training and prior audit checks. Requested by the owner. Implemented and reviewed by Astra. No deployment.

## 2026-12-17 — Compare old privacy holds without publishing

Sort imports can compare pending automatic holds with direct exposure signals from current local readings. Missing evidence and previous decisions remain separate. The intake filter and publication checks are unchanged. Tested synthetic scores, unavailable and stale readings, sign-in, both languages and private access. No real photos were used. Requested by the owner. Implemented and reviewed by Astra. No deployment.

## 2026-12-17 — Select individually checked private uploads together

A private card used to show a disabled checkbox even after opening it. In Sort imports, each opened photo can be confirmed as safe and selected. The service checks a separate session-bound confirmation for each private file and rejects the whole selection if one is missing. Checked with fictional uploads, including swapped confirmations, sign-in changes and undo. No household data used. Requested by the owner. Implemented and reviewed by Astra. No deployment.

## 2026-12-17 — Send a whole selection and let the album finish

The Mac used to wait for each batch before sending the next. Slow checks could leave the progress bar looking stuck. The Mac now shows separate upload and checking progress. With a compatible album it can close once the server confirms the whole upload. The album continues checking, including across a service restart. Check the last import on the Mac or see estimates and results in the admin activity log. Optional local notifications require the app to stay open.

Older servers keep their existing protocol. The Mac offers Resume after ten minutes without progress in checks. Reopening an accepted batch preserves its receipt.

Checked with fictional files, including interruption and retry, a server restart, private holds and older servers. Native notification delivery and real libraries were not tested. No deployment.

Requested by the maintainer. Built and reviewed by the coding agent with the maintainer’s approval.

## 2026-12-17 — Follow organization after the files arrive

Requested by the owner. Overview tracks file checks and the remaining work across the album. The Mac watches its own import. Both can notify while open. Per-stage timing waits for measured progress. Tested with fictional transfers, interruptions, separate senders, errors and both languages. Native notification delivery and real photos were not tested. Implemented and reviewed by Astra. No deployment.

## 2026-12-17 — Named pets need no extra scan

Pets you named in Apple Photos or Google are now imported like named people, without the long "Checking for dogs and cats" step. Looking for other dogs and cats is a separate option, off by default. Photos it finds wait for your decision in Admin. Checked: the import, admin and import app tests. No deployment.

Requested by the maintainer after his first install test. Built by the coding agent, reviewed and merged by the reviewer.

## 2026-12-17 — Show current names in Sort imports

A page that was open during an import could show codes for new people and pets. The bulk controls, individual photos and suggestions now use the names returned with the waiting photos. Selecting a name still applies its stable member ID.

Checked the English and Ukrainian controls, import additions, renames and older settings with fictional data. No deployment.

Requested by the maintainer. Built and reviewed by the coding agent with the maintainer’s approval.

## 2026-12-17 — Weekend check stays on GitHub's Mac

The fictional-weekend check opens the album pages in Google Chrome, which the family's own Mac does not have, so that one check stays on GitHub's machines. No deployment.

Requested by the maintainer. Built and merged by the reviewer.
## 2026-12-17 — Mac importer: first import adds new people

On the first import, people named in Apple Photos who are not in the album yet become new members after one admin sign-in. Every card shows what will happen to it, and Preview says what is missing instead of silently greying out its buttons. Checked: the import app checks. No deployment.

Requested by the maintainer after his first install test. Built by the coding agent, reviewed and merged by the reviewer.
## 2026-12-17 — The album accepts new members from the import apps

After one admin sign-in, the import apps can add the family's named people as album members, without setting them up in Admin first. Repeating it never adds anyone twice. Checked: the import and admin tests. No deployment.

Requested by the maintainer after his first install test. Built by the coding agent, reviewed and merged by the reviewer.
## 2026-12-17 — Run the album behind your own web server

The album can now sit behind your own nginx or Caddy, or use your own certificate, so the family can open it by a normal web address. An existing install moves over with one update command. Checked: the service, cookie and certificate tests. No deployment.

Requested by the maintainer after his first install test. Built by the coding agent, reviewed and merged by the reviewer.
## 2026-12-17 — One more test no longer races with background grouping

A test of copy stacks could fail on Windows while the album grouped photos in the background. Only the test changed. No deployment.

Requested by the maintainer. Built by the coding agent and merged by the reviewer.
## 2026-12-17 — Mac checks split in two

The long automatic check on Mac now runs the installer rehearsal as its own step, so neither step hits the time limit. Nothing is checked less. No deployment.

Requested by the maintainer. Built by the coding agent and merged by the reviewer.
## 2026-12-17 — Mac checks at home use the installed Python

The long Mac checks on the family's own Mac now use the Python installed there from python.org, in a fresh environment for every run, because the usual GitHub step needs administrator rights. Machines run by GitHub are unchanged. Checked: the import app checks passed on the home Mac. No deployment.

Requested by the maintainer. Built and merged by the reviewer.
## 2026-12-17 — Long Mac checks can run on the family's own Mac

The long automatic checks on Mac can now run on a Mac at home instead of waiting for shared machines. It is switched on with one setting and only for this project's own changes; changes sent from other copies of the project always run on GitHub's machines. A guide explains how to keep that Mac off the home network. Checked: a test run on the home Mac confirmed it cannot reach the home network or other users' files. No deployment.

Requested by the maintainer. Built and merged by the reviewer.
## 2026-12-16 — Two tests no longer race with background grouping

Two automatic checks sometimes failed on Windows while the album grouped photos in the background. Only the tests changed. No deployment.

Requested by the maintainer. Built by the coding agent and merged by the reviewer.
## 2026-12-16 — Series are stacked from the first import

Bursts of similar photos are folded into stacks right after the first import, using the built-in starting numbers. Every frame stays one tap away, your own choices always win, and Undo restores the import. Checked: the series and training tests. No deployment.

Requested by the maintainer. Built by the coding agent, first reviewed by the pages agent and merged by the reviewer.
## 2026-12-16 — The admin page says when faces paused

The admin page now says when face recognition waited for arriving photos, and that it continues by itself. Checked: the page and translation tests. No deployment.

Requested by the maintainer. Built by the pages agent and merged by the reviewer.
## 2026-12-16 — Faces keep going during a big import

When new photos keep arriving, face recognition now waits a minute and continues by itself instead of stopping with an error. Checked: the training, backup and recognition tests. No deployment.

Requested by the maintainer. Built by the coding agent, first reviewed by the pages agent and merged by the reviewer.
## 2026-12-16 — Guides checked by a fresh install with models

An independent install from zero with the real models passed. The few guide lines it found out of date are corrected. Checked: the documentation checks. No deployment.

Requested by the maintainer. Written by the pages agent and merged by the reviewer.
## 2026-12-16 — TV view: focus, counts and trips

The TV view highlights the first event when it opens, explains photos folded into stacks, and marks trips. Checked: the TV tests and a page check. No deployment.

Requested by the maintainer after his own test. Built by the pages agent and merged by the reviewer.
## 2026-12-16 — A clearer demo start

The demo now tells you where the TV view is, that no sign-in is needed to look around, and that the document check is optional. The README commands fit on a phone. Checked: the demo and documentation checks. No deployment.

Requested by the maintainer after his own test. Built by the pages agent and merged by the reviewer.
## 2026-12-16 — Guides describe the install with models

The setup and test guides now say that a normal install brings the face, privacy and document readers. They list what is downloaded and how to check that everything is ready before the first import. Checked: the documentation checks. No deployment.

Requested by the maintainer. Written by the pages agent and merged by the reviewer.
## 2026-12-16 — A flaky inbox test is fixed

An automatic check sometimes failed when a cover question arrived in the background. Only the test changed. No deployment.

Requested by the maintainer. Built by the coding agent, first reviewed by the pages agent and merged by the reviewer.
## 2026-12-16 — Better starting points for documents and covers

Documents and screenshots are caught more often on the first import. A new event gets a sharper first cover. Your own picks always stay. Checked: the document, cover and training tests. No deployment.

Requested by the maintainer. Built by the coding agent, first reviewed by the pages agent and merged by the reviewer.
## 2026-12-16 — More face suggestions from the start

The people page proposes more faces for you to confirm from the first import, without naming anyone automatically. Series grouping starts from refitted built-in numbers. Checked: the recognition and admin tests. No deployment.

Requested by the maintainer. Built by the coding agent, first reviewed by the pages agent and merged by the reviewer.
## 2026-12-16 — Starting privacy rule

New uploads that might be private now wait for you on broader evidence than the three exposure zones. Photos already in the album are only asked about, never hidden automatically. Your answers adjust the rule within small, safe steps. Checked: the upload and admin tests. No deployment.

Requested by the maintainer, who chose the rule. Built by the coding agent, first reviewed by the pages agent and merged by the reviewer.
## 2026-12-16 — Model setup prints safely on Windows

Setup no longer stops on a Windows console that cannot show Ukrainian text; it prints the English line instead. Checked: the reader tests with a forced Windows encoding. No deployment.

Requested by the maintainer. Built by the coding agent, first reviewed by the pages agent and merged by the reviewer.
## 2026-12-16 — The home service cannot reach the internet

On Linux the album service can now talk only to this computer and the home network. The photo readers run fully offline. If the document reader is missing, the admin page says how to install it. Checked: the reader and service tests. No deployment.

Requested by the maintainer. Built by the coding agent, first reviewed by the pages agent and merged by the reviewer.
## 2026-12-16 — The Mac app leaves hidden and trashed photos out

Photos you hid in Apple Photos, or that are in the Google trash, are never offered or sent. Archived Google photos are left out unless you include them. Checked: the Mac import checks. No deployment.

Requested by the maintainer. Built by the coding agent, first reviewed by the pages agent and merged by the reviewer.
## 2026-12-16 — The Windows app leaves hidden and archived photos out

When importing on Windows, archived, trashed and hidden photos are no longer offered unless you choose to include archived ones. Checked: the Windows import checks. No deployment.

Requested by the maintainer. Built by the pages agent and merged by the reviewer.
## 2026-12-16 — The admin page shows whether each photo reader works

The readiness list and the Training page show whether the document, private-content and face readers are active, and what to do if one is not. Checked: the page tests in English and Ukrainian. No deployment.

Requested by the maintainer. Built by the pages agent and merged by the reviewer.
## 2026-12-16 — Setup installs the photo readers

Setting up the album now also installs the readers that find documents, private photos and faces. You no longer set them up by hand. Every file is checked against a fixed fingerprint. After setup the album works without the internet. If a reader is missing or broken, the album still starts and the admin page says how to fix it. Checked: the reader tests, the service tests and the setup rehearsal. No deployment.

Requested by the maintainer. Built by the coding agent, reviewed by the pages agent and the reviewer, and merged by the reviewer.
## 2026-12-16 — The test guide was checked by a fresh agent and corrected

An agent with no history of this work followed the new test guide on made-up photos. Every part passed. It found eight places where the steps were unclear or wrong, and those are now fixed. A demo script that silently did nothing in some folders now works. Checked: the docs checker, the demo test and the rehearsal steps again. No deployment.

Requested by the maintainer. Written by the pages agent, cross-checked by the coding agent and merged by the reviewer.
## 2026-12-16 — The guides match what the album does now

The guides now describe face naming, event covers and the switch that lets a checked filter hide photos. A new guide walks through a full test of a fresh album, kept apart from the album the family uses. Checked: the docs checker on every page and the service code for each statement. No deployment.

Requested by the maintainer. Written by the pages agent, cross-checked by the coding agent and merged by the reviewer.
## 2026-12-16 — A switch for automatic hiding on the Training page

After a filter passes its check, the Training page shows "Turn on auto-hide". Until you press it, the filter only suggests. Checked: the page tests in English and Ukrainian. No deployment.

Requested by the maintainer. Built by the pages agent and merged by the reviewer.
## 2026-12-16 — Filters hide photos only after you switch them on

A document or privacy filter that passes its 60-photo check no longer starts hiding photos by itself. You now turn automatic hiding on yourself. It switches off again after a backup restore, after the rule changes, or when you return a photo it hid by mistake. Checked: the service tests with made-up data, including upgrade and restore. No deployment.

Requested by the maintainer. Built by the coding agent, first reviewed by the pages agent and merged by the reviewer.
## 2026-12-16 — Old face questions pause while a restore is being reconciled

After restoring an older backup, face questions wait until you reapply the forget requests or clear recognition data. Old questions are then closed. Checked: the service tests with made-up data. No deployment.

Requested by the maintainer. Built by the coding agent, first reviewed by the pages agent and merged by the reviewer.
## 2026-12-16 — Events with no visible photos show no cover

If every photo of an event is hidden, family pages get no cover for it, so a hidden photo can never appear as a cover. Checked: the service tests with made-up data. No deployment.

Requested by the maintainer. Built by the coding agent, first reviewed by the pages agent and merged by the reviewer.
## 2026-12-16 — The service tells the page whether a face reader is set up

The admin page can now tell "no face reader on this computer" apart from "nothing found yet". Agreement counts are measured on independent groups of photos. Checked: the service tests with made-up data. No deployment.

Requested by the maintainer. Built by the coding agent, first reviewed by the pages agent and merged by the reviewer.
## 2026-12-16 — Imported names are used the same way everywhere

Names you approved when importing photos are used by face recognition exactly as the album shows them. A name you removed is not used. Checked: the service tests with made-up data. No deployment.

Requested by the maintainer. Built by the coding agent, first reviewed by the pages agent and merged by the reviewer.
## 2026-12-16 — The admin page says when no face reader is set up

The Training page says when no face reader is set up on this computer. "Later" and "Not a relative" in Other faces apply to the whole group. A small filter check shows any errors it found. Checked: the page tests in English and Ukrainian. No deployment.

Requested by the maintainer. Built by the pages agent and merged by the reviewer.
## 2026-12-16 — A steadier series test

A series test that sometimes failed on Windows now waits for exactly one worker. Nothing changes for the family. Checked: the series tests on Linux and Windows. No deployment.

Requested by the maintainer. Built by the coding agent, first reviewed by the pages agent and merged by the reviewer.
## 2026-12-16 — Better event covers, never over your own choice

After a cover round, the album may replace a cover with a clearly better photo, but never a cover you picked yourself. Each such change can be undone. Checked: the service tests and the cover pages in English and Ukrainian. No deployment.

Requested by the maintainer. Built by the coding agent, first reviewed by the pages agent and merged by the reviewer.
## 2026-12-16 — Event covers learn from your choices, checked on separate events

The album records which cover options you saw and picked. It changes how it ranks covers only if that clearly does better on events it did not learn from. Earlier votes are kept. Checked: the service tests with made-up data. No deployment.

Requested by the maintainer. Built by the coding agent, first reviewed by the pages agent and merged by the reviewer.
## 2026-12-16 — Restoring an old backup does not bring forgotten faces back

If you restore a backup made before you asked the album to forget someone, face recognition pauses until you apply that request again or clear the recognition data. Checked: the service and home-service tests with made-up backups. No deployment.

Requested by the maintainer. Built by the coding agent, first reviewed by the pages agent and merged by the reviewer.
## 2026-12-16 — Forget a person in face recognition

"Forget" removes what the album learned about a person, keeps your own labels, and stops the album from learning those faces again. You see what will be removed before you confirm. Checked: the service tests with made-up data. No deployment.

Requested by the maintainer. Built by the coding agent, first reviewed by the pages agent and merged by the reviewer.
## 2026-12-16 — Switch on automatic names for one checked person at a time

After a passed check, you can let the album name one person by itself. Names it adds show as "set by the system" and can be removed. One mistake pauses it for that person. It stays off until you switch it on. Checked: the service tests with made-up data. No deployment.

Requested by the maintainer. Built by the coding agent, first reviewed by the pages agent and merged by the reviewer.
## 2026-12-16 — Face checks use only independent, correctly dated photos

A check of the face suggestions for one person uses only strong suggestions, one photo per scene, and leaves out photos taken before that person was born. Changing a birthday or the examples cancels an earlier permission. Checked: the service tests with made-up data. No deployment.

Requested by the maintainer. Built by the coding agent, first reviewed by the pages agent and merged by the reviewer.
## 2026-12-16 — Per-person checks before any automatic naming

Before the album may ever name a person by itself, a blind check must confirm the rule for that person. The check covers a fixed set of photos, and you have to switch it on yourself. One confirmed mistake pauses it. Automatic naming stays off. Checked: the service tests with made-up data. No deployment.

Requested by the maintainer. Built by the coding agent, first reviewed by the pages agent and merged by the reviewer.
## 2026-12-16 — Name only the faces you tick

In "Other faces", a name goes only to the faces you select, and the other faces in the group wait for later. "Later" and "Not a relative" can be undone. It is not switched on for the live album yet. Checked: the service tests with made-up data. No deployment.

Requested by the maintainer. Built by the coding agent, first reviewed by the pages agent and merged by the reviewer.
## 2026-12-16 — Recurring unknown faces are grouped, never merged across one picture

The new face reader can find people who appear often but have no name yet. Two faces in the same photo are never treated as the same person. It is not switched on for the live album yet. Checked: the service tests with made-up data. No deployment.

Requested by the maintainer. Built by the coding agent, first reviewed by the pages agent and merged by the reviewer.
## 2026-12-16 — Face suggestions are measured on separate events before they adapt

The album tunes face suggestions to your family only when the change clearly does better on events it did not learn from. The admin page shows how often suggestions agreed with you. Names are never set automatically. Checked: the service tests with made-up data. No deployment.

Requested by the maintainer. Built by the coding agent, first reviewed by the pages agent and merged by the reviewer.
## 2026-12-16 — Optional background face reading, with complete erasure

When a face reader is set up, new and changed photos are read in the background, and suggestions are refreshed after you change names. "Delete for good" also erases the photo's face readings. Without a reader, nothing changes. Checked: the service and home-service tests with made-up data. No deployment.

Requested by the maintainer. Built by the coding agent, first reviewed by the pages agent and merged by the reviewer.
## 2026-12-16 — The new face index switches over only when it is complete

The new face reader prepares each new index separately. It switches to it only after the finished file passes its checks, and otherwise keeps the previous one. It is not switched on for the live album yet. Checked: the service tests with made-up data. No deployment.

Requested by the maintainer. Built by the coding agent, first reviewed by the pages agent and merged by the reviewer.
## 2026-12-15 — Series learning keeps to your current choices

Going back to an earlier series rule now also brings back its cover style. Picking the automatic cover again cancels your earlier change. After a new import, the album may ask one short question round about new photos it is unsure of. Checked: the service tests. No deployment.

Requested by the maintainer. Built by the coding agent and merged by the reviewer.
## 2026-12-15 — Guides updated for filter checks and photo series

The guides now match the album on filter checks, held and returned photos, how series are grouped and learned, and what undo does. Face recognition is marked as coming later. Checked: the documentation check. No deployment.

Requested by the maintainer. Written by the pages agent and merged by the reviewer.
## 2026-12-15 — Clearer undo for photo stacks, and honest "too few photos" for filters

The admin page now says that undoing automatic grouping brings back earlier stacks and leaves groups you changed later alone. It reports what was restored and what was left. A filter with fewer than 60 photos to check says so instead of offering a check it could never pass. Checked: the page tests in English and Ukrainian. No deployment.

Requested by the maintainer. Built by the pages agent and merged by the reviewer.
## 2026-12-15 — The new face reader can plan suggestions offline

The new reader can prepare face suggestions from saved readings. It never shows a name on its own, never suggests someone you rejected for that face, and leaves out people who were not yet born when the photo was taken. It is not connected to the live album yet. Checked: the recognition tests on Linux and Windows, and a 10,000-face cleanup test. No deployment.

Requested by the maintainer. Built by the coding agent and merged by the reviewer.
## 2026-12-15 — Face readings run in a separate, limited process

New and changed photos can now be read for faces by a separate process. That process gets no secrets from the album service, keeps no files after a stop, and tries a photo again after a temporary read error. It is not switched on for the live album yet. Checked: the recognition and service tests on Linux and Windows. No deployment.

Requested by the maintainer. Built by the coding agent and merged by the reviewer.
## 2026-12-15 — The new face reader starts from your explicit answers only

The new face reader is not switched on yet. It learns only from faces you confirmed or rejected. "Later" and "open again" no longer count as a refusal, and when you change your mind, your newest answer is used. Checked: the service tests through the admin interface. No deployment.

Requested by the maintainer. Built by the coding agent and merged by the reviewer.
## 2026-12-15 — Stack corrections teach the album, once each

When you split a stack, hide a frame or pick a different cover frame, the album learns from it, and counts it only once. Undoing a correction takes the lesson back. A preferred cover style is used only after it proves better on events it did not learn from. Checked: the service tests. No deployment.

Requested by the maintainer. Built by the coding agent and merged by the reviewer.
## 2026-12-15 — Teach how photo series are grouped in three short rounds

The album asks about ten series at a time, from nearly identical frames to clearly different ones. After three rounds it applies what it learned to the whole album. It does so only if the learned rule does better than the default on events it did not learn from. Nothing is hidden, and the run can be undone. Checked: the service tests, including opposite answers giving opposite results. No deployment.

Requested by the maintainer. Built by the coding agent and merged by the reviewer.
## 2026-12-15 — Undo of automatic grouping keeps what you changed afterwards

Undoing an automatic grouping run now restores the earlier stacks for each group on its own. A group you changed after the run is left as you made it. Checked: the service tests. No deployment.

Requested by the maintainer. Built by the coding agent and merged by the reviewer.
## 2026-12-15 — Series collapse into a stack instead of hiding frames

When you review photos taken in quick succession, the default now gathers them into a stack under the frames you keep. Nothing is hidden. Hiding the extra frames is a separate button that asks first. Stacks you separated earlier stay separated. Checked: the service and page tests. No deployment.

Requested by the maintainer. Built by the coding agent and merged by the reviewer.
## 2026-12-15 — Series grouping learns from your choices, but only when it is shown to help

How photos taken in quick succession are grouped now adapts to the family's earlier choices. The family's own version is used only after it beats the default on separate events it did not learn from. Otherwise the default stays, and the Training card says so. Restoring hidden photos no longer fails while background work is running. Checked: the service tests. No deployment.

Requested by the maintainer. Built by the coding agent and merged by the reviewer.
## 2026-12-15 — A checked filter may hold photos, and every hold can be returned

Once a filter has passed its check on 60 photos, it can hold the remaining photos from that same checked set without asking. It never acts on photos that arrive later. Held photos are listed in a private admin list. Returning a photo from that list brings it back for good and pauses the filter until it is checked again. Checked: the service tests, including undo and concurrent uploads. No deployment.

Requested by the maintainer. Built by the coding agent and merged by the reviewer.
## 2026-12-15 — Clearer note when the default series rule stays

The Training card now says the learned series rule "did not beat" the default on checked examples. This is also true when they score the same. Checked: page tests in both languages. No deployment.

Requested by the coding agent. Built and merged by the reviewer.
## 2026-12-15 — A filter must pass a check before it may hide anything itself

Before the documents or private content filter may hide photos without asking, an administrator checks 60 photos it has never learned from. One mistake, or one "not sure", and it stays in suggestion mode. If the reader software changes, the permission pauses until checked again. Photos the administrator marks for hiding during the check are hidden right away. Checked: the service tests, including restore of older backups. No deployment.

Requested by the maintainer. Built by the coding agent and merged by the reviewer.
## 2026-12-15 — Private content check learns from short reviews

Administrators can teach the private content check in short rounds. Each kind of private content is tuned separately, and the check never becomes looser than a photo someone already confirmed should be hidden — even if that photo is later deleted or an older setting is restored. Nothing changes for photos without a person's answer. Checked: the service tests. No deployment; scanning the existing album waits for the owner's approval.

Requested by the maintainer. Built by the coding agent and merged by the reviewer.
## 2026-12-15 — Review held documents in short rounds

Photos that were held on upload because they looked like documents can now be reviewed in short rounds. Answering "ordinary photo" does not publish anything by itself: it puts the photo on a list an administrator can add to the album in one step. A photo with a passport line, bank account number or identity details is never put on that list. Checked: the service tests. No deployment.

Requested by the maintainer. Built by the coding agent and merged by the reviewer.
## 2026-12-15 — Training: "Start verification" only when a check can start

On the Training page, the "Start verification" button for documents and private content no longer appears when the album cannot start a new check. Instead the card says why: another learning round is needed first, or there are no new photos to check yet. Checked: the page tests in English and Ukrainian. No deployment.

Requested by the maintainer. Built and merged by the reviewer.
## 2026-12-15 — New uploads use what the family taught about documents

New photos are checked against what administrators taught in the document review rounds. A photo is let through only when the learned check is confident it is an ordinary photo; anything uncertain, and anything with a passport line, bank account number or identity details, waits for a person. If no text reader is installed, the album says the check is reduced. Checked: the service tests. No deployment.

Requested by the maintainer. Built by the coding agent and merged by the reviewer.
## 2026-12-15 — Stricter private photo check on upload

The private check that runs on new uploads now accepts only a complete, well-formed answer from its local reader. If the reader fails or answers anything unexpected, the photo waits for a person instead of being published. A photo held for privacy and also flagged as a document stays held until both are cleared. Checked: the service tests with old and new readers. No deployment.

Requested by the maintainer. Built by the coding agent and merged by the reviewer.
## 2026-12-15 — First review rounds for documents and screenshots

Administrators can now answer short review rounds about photos that look like documents or screenshots. A photo they mark as a document is kept out of the family album for that reason only; "keep" returns it unless something else still holds it. A photo that cannot be read is skipped instead of stopping the round. Nothing is hidden without a person's answer. Checked: the service tests, including restore and two administrators. No deployment.

Requested by the maintainer. Built by the coding agent and merged by the reviewer.
## 2026-12-15 — A new Mac does not send the same photos twice

If photos from a Google Takeout export were already sent from another computer, the Mac app can, with your permission, check which photos the album already has and send only the new ones. Name changes on photos that are already there are sent without the photo itself. Stopping and resuming the send keeps to the same choice. Checked: the Mac import checks, including a 30-photo export sent from Windows first. No release.

Requested by the maintainer. Built by the coding agent and merged by the reviewer.
## 2026-12-15 — Mac: archived and deleted Google Photos

The Mac import app never sends photos that were in the Google Photos trash. Photos you archived in Google Photos are offered by default, with one switch to leave them out, the same as on Windows. Checked: the Mac import checks with made-up exports. No release.

Requested by the maintainer. Built by the coding agent and merged by the reviewer.
## 2026-12-15 — The Mac app reads Google Takeout ZIP files directly

The Mac import app can now read a Google Takeout export as the ZIP files Google sends, in several parts, without unpacking them first. If a part is missing, unreadable or changed, nothing is sent. If the export was unpacked into folders such as "Takeout" and "Takeout 2", all of them are read, so a "Keep out" label in any copy still keeps the photo out. Checked: the Mac import checks with made-up exports. No release.

Requested by the maintainer. Built by the coding agent and merged by the reviewer.
## 2026-12-15 — The album stays usable while review questions are prepared

Preparing the next review questions no longer blocks other changes to the album. If a photo is hidden or decided on while the questions are prepared, that round is discarded and prepared again, so a hidden photo is never asked about. Checked: the service tests, including edits made during preparation. No deployment.

Requested by the maintainer. Built by the coding agent and merged by the reviewer.
## 2026-12-15 — Retry failed background work

When background processing fails, an administrator can retry it, and it continues where it stopped instead of starting again. If someone removed a photo in the meantime, that photo is skipped and the rest is still processed. Checked: the service tests, including two administrators retrying at once. No deployment.

Requested by the maintainer. Built by the coding agent and merged by the reviewer.
## 2026-12-15 — Background work no longer holds up uploads or overrides choices

New uploads take priority over background processing, and no background step can run for more than ten minutes at a time; a step that runs over retries in smaller pieces. Results for photo series and event covers are thrown away if someone hid a photo, deleted an event, voted for a cover or decided on a series while they were being computed. Editing a title or a note does not interrupt the work. Checked: the service tests and repeated race probes. No deployment.

Requested by the maintainer. Built by the coding agent and merged by the reviewer.
## 2026-12-15 — Windows guide: archived photos are included

The Windows import guide now says correctly that photos you archived in Google Photos are offered by default, with one switch to leave them out. Only the documentation changed. No deployment.

Requested by the maintainer. Written by the reviewer.
## 2026-12-15 — Admin choices are not refused because of background work

While the album works in the background, choosing which photos to import or regrouping homes no longer fails with "The event has just been changed" when nothing was actually changed by a person. Real conflicts between two people are still caught. Checked: the service tests, including the race repeated twenty times. No deployment.

Requested by the maintainer. Built by the coding agent and merged by the reviewer.
## 2026-12-15 — Groundwork for learning which photos are documents

The album service can now keep a few numbers about each photo that help tell documents and screenshots apart, and learn from the answers a person gives in training rounds. Nothing uses them yet to hide or show a photo. The numbers live in a separate cache that can be rebuilt at any time and contain no text read from photos. Checked: the service tests. No deployment.

Requested by the maintainer. Built by the coding agent and merged by the reviewer.
## 2026-12-15 — Restore checks that every decision came back

When the album is restored from a backup, the restore rehearsal now checks not only how many photos are held or hidden, but exactly which ones, and every decision a person made: hides, removals, date fixes, favourites and import choices. A backup made by a newer version of Our Days is refused with a clear message. Background work restarts exactly once after a restore and never holds up new imports. Checked: the service tests and restore drills of older backup versions. No deployment.

Requested by the maintainer. Built by the coding agent and merged by the reviewer.
## 2026-12-15 — The Mac app reads a Google Takeout folder

The Mac import app can now read a Google Photos export from Google Takeout, after it has been unzipped. It uses the people names, dates and places Google saved next to each photo, sends a photo found in several folders only once, and never sends it if any copy names someone you keep out of the album. If part of the export cannot be read, nothing is sent until it can. Checked: the Mac build and import checks under several time zones, and the Mac, Windows and weekend CI jobs. No deployment.

Requested by the maintainer. Built by the coding agent and merged by the reviewer.
## 2026-12-15 — Windows never sends an incomplete Takeout export

Google Takeout can put the same photo in two folders, and only one copy may name someone you keep out of the album. If any part of the export is missing, damaged, hidden or not downloaded from the cloud, the Windows app now sends nothing and says what to restore, instead of offering to import the parts it has. Checked: the Windows checks, including a missing part, a hidden folder, a locked copy and an unreadable description file. No deployment.

Requested by the maintainer. Built by the coding agent and merged by the reviewer.
## 2026-12-15 — See every name the system set

On the admin page, each person in Automatic naming now shows how many names the system set, with a button to see more of them, and how many faces are still unused by any check. After a check that did not pass, a new check can be started while unused faces remain. Checked: 140 page tests in English and Ukrainian. No deployment.

Requested by the maintainer. Built by the coding agent and merged by the reviewer.
## 2026-12-15 — Cover rounds on the admin page

The admin page is ready to ask which photo should be an event's cover, one short round at a time, as soon as the album service offers it. Earlier choices are kept, and the current cover is always one of the options. Until the service offers rounds, the existing cover screen works as before. Checked: 138 page tests in English and Ukrainian, and a browser rehearsal at phone width. No deployment.

Requested by the maintainer. Built by the coding agents and merged by the reviewer.
## 2026-12-15 — Other faces and automatic naming on the admin page

The admin page is ready for two new face screens, which appear once the album service offers them. Other faces groups recurring unnamed faces so you can name only the ones you have looked at. Automatic naming shows for each person how well a check went and can be switched on only after that person's check has passed; nothing turns on by itself, and any name the system set can be removed with one click. Checked: 130 page tests, in English and Ukrainian, and a browser rehearsal at phone width. No deployment.

Requested by the maintainer. Built by the coding agents and merged by the reviewer.
## 2026-12-15 — Windows import reads only Google Photos from Takeout

A Google Takeout download can include Drive, Fit and other Google products next to Google Photos. The Windows import app now reads only the Google Photos part and says how many other files it left alone, so a scanned document from Drive is never offered as a family photo. Checked: the Windows checks, including split and mixed exports. No deployment.

Requested by the maintainer. Built by the coding agent and merged by the reviewer.
## 2026-12-15 — Similar photos collapse instead of hiding

On the admin page, confirming a group of similar photos will put the extra frames into a stack you can open, without hiding anything, as soon as the album service supports it. Hiding extra frames is a separate button that always asks first. Until the service supports stacking, the page offers only the choices it has today. Checked: 126 page tests, in English and Ukrainian. No deployment.

Requested by the maintainer. Built by the coding agents and merged by the reviewer.
## 2026-12-15 — Training guide and updated stage pages

The documentation now has a guide to the Training tab that says plainly what works today and what is still to come. The pages for the album filter, the TV, the admin page, hiding and the Windows app match what is on main. Checked: the documentation check, 35 pages. No deployment.

Requested by the maintainer. Built by the coding agents and merged by the reviewer.
## 2026-12-15 — Hidden by filter list on the admin page

The Training tab can now list photos that a filter hid, once the album service offers that list. Private photos stay closed until an administrator taps Show. Returning a photo removes only that filter's reason, so a photo hidden for another reason stays hidden, and the filter stops hiding on its own until it is checked again. Checked: 124 page tests, in English and Ukrainian. No deployment.

Requested by the maintainer. Built by the coding agents and merged by the reviewer.
## 2026-12-15 — Training runs can be undone safely

The album service now keeps a journal of what each automatic run changes, so a run can be undone later without overwriting anything a person changed since. Changes made by hand are noticed whichever admin screen they come from. Nothing runs automatically yet: the checks that use this come next. The database moves to version 6. To go back, restore the backup taken before the update. Checked: 225 admin service tests and 9 queue tests. No deployment.

Requested by the maintainer. Built by the coding agent and merged by the reviewer.
## 2026-12-15 — Training answers are saved once

The album service now keeps the questions the Training tab asks. If two administrators answer the same question, one answer is kept and the other person is told who answered. A lost connection never records an answer twice. A private photo can be opened only while it is the question on screen. Rounds start only when someone asks for more; the checks that supply questions come next. The database moves to version 5. To go back, restore the backup taken before the update. Checked: 213 admin service tests, including two people answering at once. No deployment.

Requested by the maintainer. Built by the coding agent and merged by the reviewer.

## 2026-12-15 — Privacy check: "Keep for this check"

The Privacy check on the admin page now matches how hiding works since schema 3. Keeping a photo clears only that check, and the page says how many photos stay hidden for another reason. To return a photo completely, use Hidden photos. Checked: page tests in English and Ukrainian. No deployment.

Requested by the maintainer. Built by the coding agent and merged by the reviewer.

## 2026-12-15 — Background work resumes safely

The album now has a queue for the work it does after an upload (filters, faces, series, covers). If the computer restarts or the album is restored from a backup, the work continues where it stopped, without doing anything twice, and nothing computed before a restore is applied afterwards. If a photo is hidden, moved or changed while it is being processed, that result is not published. The admin page shows any stage that failed or is waiting. Nothing uses the queue yet; the checks that will use it come next. The database moves to version 4, and the previous release refuses it. To go back, restore the backup taken before the update. Checked: 238 service tests, including restart, restore, and deleting a photo mid-run. No deployment.

Requested by the maintainer. Built by the coding agent and merged by the reviewer.

## 2026-12-15 — Windows: no duplicates from Google Takeout

The Windows importer now finds identical copies inside one Takeout export (for example, the same photo in an album folder and a year folder) and sends each copy once, keeping all its names. On a second computer, an administrator can compare the export with the album by exact checksum. Photos the album already has are linked without sending their bytes, and new names are added only after you approve them. The administrator's password is typed into the app, used once and never saved. Checked: Windows checks, and a live test against the album service with three pages and a lost reply. No deployment.

Requested by the maintainer. Built by the coding agent and merged by the reviewer.

## 2026-12-15 — Admin page: Training tab

The admin page gets a Training tab. There the family will answer short rounds of at most ten questions, so the album learns its documents, private photos, faces, series and covers. Each module shows how much it has learned. A module claims nothing about automatic actions until its check has passed. Each automatic run can be undone, and an earlier rule restored. Private pictures stay covered until someone presses Show. The overview also says what the last upload left: ready, waiting for a decision, still being processed, or failed. The service side comes in later changes. Until then the tab says it is not available, and nothing else changes. Checked: page tests in English and Ukrainian. No deployment.

Requested by the maintainer. Built by the coding agent and merged by the reviewer.

## 2026-12-15 — TV: people groups

The TV view now filters by group (Family, Relatives, Friends and Pets), as the album does, instead of a long row of names. Friends start off. With the remote, press Down on a group to choose single people in it, and Up or Back to return. The choice is kept on that TV. Hidden photos stay hidden, and photos without people stay in. Checked: TV page tests, including remote navigation. No deployment.

Requested by the maintainer. Built by the coding agent and merged by the reviewer.

## 2026-12-15 — Install rehearsal waits for the right prompt

The automatic install rehearsal on GitHub could hang waiting for a password prompt that is no longer printed when input comes from a pipe. It now waits for the notice the account command prints and gives both password lines together. Rehearsal only; the album does not change. Checked: the macOS and Linux rehearsals and a local test. No deployment.

Requested by the maintainer. Built by the coding agent and merged by the reviewer.

## 2026-12-15 — Hidden photos keep each reason separately

Before, pressing Keep on a privacy or document check also showed a photo that was hidden for another reason, such as by hand or by another check. Now each reason is kept on its own. Keep releases only that check, and the page is told how many photos stay hidden. Restore in Hidden photos still returns a photo completely. The database moves to schema 3. The upgrade keeps every hidden photo hidden, and records why where that is known. Older code refuses the upgraded database, so keep the old database with the old code if you need to go back. Checked: both review orders, overlapping holds, restart, partial batch undo, series undo after the upgrade, deletion for good, backup, and the full local run. No deployment.

Requested by the maintainer. Built by the coding agent and merged by the reviewer.

## 2026-12-15 — Windows app: Google Takeout .zip parts read directly

A family no longer has to unpack a Google Takeout export before importing it. The Windows app reads the .zip parts as they are. It matches each photo with the information Google keeps beside it, in the same folder, across parts. If a part is missing or damaged, the app keeps only matches that are certain. A damaged photo is skipped and counted, and the import goes on. Photos in Google's trash are skipped, and archived ones are counted. Checked: the shared Takeout examples and the Windows checks, including a missing part and a damaged photo. No real export used. No deployment.

Requested by the maintainer. Built by the coding agent and merged by the reviewer.

## 2026-12-15 — Mac app: reading a Google Takeout export (first part)

The Mac app can now read the information Google Takeout keeps beside each photo, from every part of one export: people labels, capture time, place, and the favourite, archived and in-trash marks. It matches a photo to its information only when that is certain. Otherwise it reports the photo as uncertain and does not guess. A shared fictional export checks the Mac and Windows readers against the same expected answers. Choosing an export in the window comes in a later change. Checked: the shared examples, the Mac build and the full local run. No real export or account used. No deployment.

Requested by the maintainer. Built by the coding agent and merged by the reviewer.

## 2026-12-15 — More time for the Mac test jobs

The Mac test jobs on GitHub sometimes stopped at the 30-minute limit before they finished, so a full run looked red for no real failure. Mac jobs now get 45 minutes. Linux and Windows keep 30. The maintainer approved the higher limit. Checked: a full run with every Mac job green. No deployment.

Requested by the maintainer. Built by the coding agent and merged by the reviewer.

## 2026-12-15 — Album pages: filter by people groups

The album now shows people as four groups: Family, Relatives, Friends and Pets. Everything except Friends is on when the album opens. A click turns a whole group on or off, and a group can be opened to choose single people. The choice is kept on this device only. Landscapes and other photos with no tagged people always stay. A link to a selection still opens exactly that selection. After adding photos that the filter hides, the page offers to show them. Hidden photos stay hidden in every mode. Checked: page tests in English and Ukrainian and the full local run. No deployment.

Requested by the maintainer. Built by the coding agent and merged by the reviewer.

## 2026-12-15 — Windows app: "Only together" and groups

The Windows app now follows the same rule as the Mac app for "Only together with others", for Google Takeout labels and for folders tagged by hand. Members are counted once and a dog or cat takes one place. Keep out still blocks the whole photo. Skipped photos never leave the computer, and a few can be checked there. The people list is shown by group. Older versions of the app refuse the new saved-state file instead of sending photos the new rule skips. Checked: the shared examples and the Windows checks on GitHub. No deployment.

Requested by the maintainer. Built by the coding agent and merged by the reviewer.

## 2026-12-15 — Admin page: people groups

The Family section of the admin page now shows members in four groups: Family, Relatives, Friends and Pets. An administrator can move a person between Family, Relatives and Friends and change the order within a group. The groups only change how the album and TV sort and filter people, never who can see what. Saving once regroups the stored order. Checked: page tests in English and Ukrainian, and a local full run. No deployment.

Requested by the maintainer. Built by the coding agent and merged by the reviewer.

## 2026-12-15 — Mac app: "Only together" and distinct members

A family can now mark someone "Only together": their photos are sent only when another chosen person or an allowed pet is also in the picture. Before, two People cards for the same person could count as two people, and a dog in the picture was only used when no chosen person was there. Now members are counted once, a pet takes one place, and Keep out still blocks the whole photo. Skipped photos stay on the Mac; a few can be checked there. Moving to another album keeps only the exclusions. Checked: 20 shared examples at both minimums, the Mac build, import checks and the full local run. No real library used. No deployment.

Requested by the maintainer. Built by the coding agent and merged by the reviewer.

## 2026-12-15 — People and pets get display groups

The album, TV and import apps will let a family show or hide whole groups: Family, Relatives, Friends and Pets. The service now keeps a group for every member. Old settings without one load as Family for people and Pets for pets. Older import apps ignore the new optional field. Checked: new tests for old settings, an old editor, invalid pairs and contract 2, plus the full local run. No deployment.

Requested by the maintainer. Built by the coding agent and merged by the reviewer.

## 2026-12-15 — Guide: export photos with Google Takeout

Families who move photos from Google Photos had no guide for requesting the export. A new page in `docs/guides/` explains the Takeout settings, the wait, downloading every archive part, and the import on Windows, without sharing the Google account. Checked: the documentation check. No code change, no deployment.

Requested by the maintainer. Built by the coding agent and merged by the reviewer.

## 2026-12-15 — Plain messages from the upload helper

The upload helper printed a Python traceback when given an address that is not the album, or a progress file from another folder or album. It now prints one plain line in English or Ukrainian. The upload guide also includes the album's port in its HTTPS and other addresses. Found by a second rehearsal install with a made-up family. Checked: focused tests and the full run. No deployment.

Requested by the maintainer. Built by the coding agent and merged by the reviewer.

## 2026-12-15 — Adding an administrator from a script says what it reads

Adding an administrator without a terminal printed a Python warning about the password being shown. It now prints one plain line and reads the password twice from input. Found by a rehearsal install with a made-up family. Checked: a test through the real command and the full run. No deployment.

Requested by the maintainer. Built by the coding agent and merged by the reviewer.

## 2026-12-15 — Backups are readable only by their owner

New backup folders and files are created so only the account running the album can read them, because the backup holds the administrator sign-in data. Folders and unchanged files from older backups keep their access until they are rewritten. Found by a rehearsal install with a made-up family. Checked: a test of access on a fresh and a repeated backup, and the full run. No deployment.

Requested by the maintainer. Built by the coding agent and merged by the reviewer.

## 2026-12-15 — The upload helper keeps the album's address

The upload helper downloaded from the album could connect to a different address when a settings file sat in a folder next to it. It now uses the address the album wrote into it, and a failed connection prints one short line with the address and how to pass another one. Found by a rehearsal install with a made-up family. Checked: tests with settings files beside the downloaded copy and with an address that does not answer, and the full run. No deployment.

Requested by the maintainer. Built by the coding agent and merged by the reviewer.

## 2026-12-15 — A test proves scans land in their chosen year

A new end-to-end test makes a temporary album with made-up scans, imports one folder as 1994 and the rest as an unknown year, and checks that every scan lands where it was sent and none in the year it was scanned. Checked: the test on its own and in the full run. No deployment.

Requested by the maintainer. Built by the coding agent (Neon: a coding agent) and merged by the reviewer.

## 2026-12-15 — Documentation matches what was built

The guides and reference pages now describe the album as built tonight: designs, homes and trips, fixing dates, who sent each import, scans of old photos, the Windows app's languages and the TV build guide. Seven unclear or wrong places found by a rehearsal install with a made-up family are fixed, among them the config check, `add-admin` options, the restore check's backup folder and the import batch fields. Checked: the documentation check, links and spot checks against the code. No deployment.

Requested by the maintainer. Built by the coding agent (Neon: a coding agent) and merged by the reviewer.

## 2026-12-15 — Previews no longer fail while the album works in the background

Previewing a change to homes and grouping, or hiding an import, could fail with "changed while previewing" when the album saved something unrelated in the background, such as a photo quality score, twice during the preview. On a large library that is still being indexed this could repeat. A preview now always returns its result; applying still checks everything again under a lock before it changes anything. Checked: a test with two background writes during each preview, and the full run. No deployment.

Requested by the maintainer. Built by the coding agent and merged by the reviewer.

## 2026-12-15 — Fix dates on the admin page

The admin page has a "Fix dates" section. An administrator picks a year and an event, chooses some photos or the whole event, and gives them an exact date, a year only or "unknown". A preview shows how many photos move, where they go and which extra stack frames come along; nothing changes until Apply, and the last change can be undone. The original files are never changed. In English and Ukrainian. Checked: page and language tests and the service tests. Not checked: a real album. No deployment.

Requested by the maintainer. Built by the coding agent (Neon: a coding agent) and merged by the reviewer.

## 2026-12-15 — The album accepts scans of old photos

The album now tells import apps that it accepts scans. An app can say that a folder, or a single photo, is a scan with a known year or an unknown year. The album then ignores the date the scanner wrote, keeps the photos together under the folder's name in that year or in "Old photos", and keeps the originals. Privacy checks still hold back anything they would hold. Checked: service tests with dated and undated files, a repeated finish, different folders, invalid options, a private hold and a document released later, and a run of the Windows import library against a temporary album. Not checked: the Windows app on a real PC. No deployment.

Requested by the maintainer. Built by the coding agent and merged by the reviewer.

## 2026-12-15 — Correct dates with a preview and Undo

Signed-in administrators can give a photo, a selection or a whole event an exact date, only a year, or "unknown". The preview says how many photos move, including extra frames of a stack, and where they go. The original files stay unchanged, hidden photos stay hidden, and the last correction can be undone. Checked: service tests for a leap day, invalid dates, signed-out requests, part and whole events, a hidden photo, a stack, favourites, a repeated upload, a stale Undo and a backup rehearsal. Not checked: the admin page for it. No deployment.

Requested by the maintainer. Built by the coding agent and merged by the reviewer.

## 2026-12-15 — The home service survives a brief Windows file lock during an update

On Windows, the supervisor could stop if it read its instruction file at the moment that file was being replaced. It now tries again for about a second before giving up, and never reuses an older instruction. Checked: supervisor tests for a short and a lasting lock, other systems, a missing file and a damaged file. Not checked: a real Windows PC. No deployment.

Requested by the maintainer. Built by the coding agent and merged by the reviewer.

## 2026-12-15 — Homes and trips on the admin page

The admin page has a "Homes and trips" section where an administrator can add or change the family's home places and dates, how far away counts as a trip and whether home weeks are grouped. Preview shows how many events would change; Apply needs that preview, any edit clears it, and the last change can be undone. Older album services show the section as unavailable. In English and Ukrainian. Checked: page and language tests with made-up homes and the service tests. Not checked: a real album. No deployment.

Requested by the maintainer. Built by the coding agent (Neon: a coding agent) and merged by the reviewer.

## 2026-12-15 — Change homes and grouping with a preview and Undo

Signed-in administrators can change the family's homes, how far counts as a trip and how events are grouped, see how many events would change before applying, and undo the last change. Only automatic events that nobody has edited are regrouped; edits, covers, series, stacks, notes and hidden photos stay as they are. Home names and places stay on the admin side and never become event titles. Saved rules survive a restart. Checked: service tests with limits, changed rules, a manual split and title, a stale preview, Undo and a regroup of 24,000 made-up entries that Undo restored exactly. Not checked: the admin page for it and timing on a large real library. No deployment.

Requested by the maintainer. Built by the coding agent and merged by the reviewer.

## 2026-12-15 — Undoing an import hide keeps later choices

If an administrator hides a photo on purpose after hiding a whole import, undoing the import no longer shows that photo again. A review decision and an import change now wait for each other instead of overlapping. Checked: service tests that fail without the change. No deployment.

Requested by the maintainer. Built by the coding agent and merged by the reviewer.

## 2026-12-15 — The admin page lists imports and can hide one with Undo

The admin page shows each import with who sent it, when and how many photos it brought. An administrator can hide everything from one import after a question that says how many photos will be hidden and how many stay visible because someone else sent them too, and can undo it later. Held photos also show who sent them. In English and Ukrainian. Checked: page and language tests and the service tests. Not checked: a real album. No deployment.

Requested by the maintainer. Built by the coding agent (Neon: a coding agent) and merged by the reviewer.

## 2026-12-15 — The Windows app connects to albums with a real generation number

An album's generation is a large number taken from the clock, and the Windows app kept it in a field too small for it, so it could not connect to a real album at all. It now uses a large enough number, and its saved state and the import history follow. Checked: on GitHub's Windows computers with realistic values, and a run of the real Windows import library against a temporary album. Not checked: a real PC. No deployment.

Requested by the maintainer. Built by the coding agent (Neon: a coding agent) and merged by the reviewer.

## 2026-12-15 — Administrators can see who sent an import and hide it with Undo

Signed-in administrators can list imports with their sender and photo count, preview how many of an import's own photos would be hidden, hide them and undo it later. Photos also sent by someone else or already linked to names stay visible, and a photo deleted for good is never brought back. Checked: service tests with a second sender, a held document, a stale preview, an anonymous import, a manual return and signed-out requests. Not checked: the admin page for it, which follows. No deployment.

Requested by the maintainer. Built by the coding agent and merged by the reviewer.

## 2026-12-15 — The album and the TV show photos with only a year or no date

Photos known only by their year show the year alone, and photos with no date at all sit in a last section called "Old photos" (or the title the family chose). They never show a made-up day. The album pages and the TV use the same order. Checked: page and TV tests in both languages. Not checked: a real album with old scans. No deployment.

Requested by the maintainer. Built by the coding agent (Neon: a coding agent) and merged by the reviewer.

## 2026-12-15 — The Windows app can send scans of old photos

When the album supports it, the Windows app asks "Are these scans of old photos?". If so, it ignores the dates the scanner put in the files and sends either one year for the folder or "Year unknown", with the folder's name. Albums that do not support scans never show the question. In English and Ukrainian. Checked: on GitHub's Windows computers, with and without album support, a year, an unknown year and an invalid year. Not checked: a real PC. No deployment.

Requested by the maintainer. Built by the coding agent (Neon: a coding agent) and merged by the reviewer.

## 2026-12-15 — The TV follows the album's design

The TV menus now follow the design chosen in Album settings: Light gives a calm light menu readable from the sofa, Dark keeps the dark menu, and Christmas adds gold touches, a fir branch and a still row of lights. Nothing on the TV moves, so slow TVs stay fast, and slideshows always stay plain black. The TV picks up a change when it opens, wakes or refreshes. Checked: page tests for contrast, motion, the slideshow and outside files, and a look in a browser with made-up settings. Not checked: a real TV. No deployment.

Requested by the maintainer. Built by the coding agent (Neon: a coding agent) and merged by the reviewer.

## 2026-12-15 — The Windows app recognises a restored album

The Windows app now remembers each album by its id, not its address. When an album has been restored from a backup, the app keeps the family's choices but forgets what it thought was already sent and any unfinished import, so it checks again. Older saved choices carry over without their history. Checked: on GitHub's Windows computers, with a moved address, a restore, a second album and an old save. Not checked: a real PC. No deployment.

Requested by the maintainer. Built by the coding agent (Neon: a coding agent) and merged by the reviewer.

## 2026-12-15 — Old photos without a day are kept

A photo sent from an import app without a capture day is no longer dropped. If screening finds nothing to hold, it goes into a folder event at the end of its year, or into a final "Old photos" section when even the year is unknown. Its original is kept, and no day is invented. Folder events never mix with dated events, and hiding, undo and backups cover them. The section title can be changed in English and Ukrainian. Checked: service tests with partial dates, restart, grouping across imports, originals, visibility, restore and an upgrade. Not checked: the album and TV views, which follow separately. No deployment.

Requested by the maintainer. Built by the coding agent and merged by the reviewer.

## 2026-12-15 — The Dark design

Choosing Dark in Album settings gives the album, upload and admin pages a dark background with light text, including maps, forms, warnings and sign-in, with every pair of text and background colours readable to the common accessibility standard. Photos are never darkened or tinted, and printing stays plain. Checked: page tests for contrast, photos, printing and outside files, and a look in a browser with made-up settings. Not checked: Safari, phones, the signed-in admin lists and a full album. No deployment.

Requested by the maintainer. Built by the coding agent (Neon: a coding agent) and merged by the reviewer.

## 2026-12-15 — Check names on photos already in the album from the Mac

On an album reached over HTTPS, the Mac app's Preview offers "Check for changes…". An administrator signs in, compares the names the Photos library knows with what the album shows, can also check exact files, picks the proposals with local thumbnails and approves them. The same sheet shows the album's approval history and can undo an approval after asking. Sending new photos stays separate, and no picture is sent. Checked: the Swift build, the import checks, both demo languages and a temporary HTTPS album with a check, an approval, a repeat, history and undo. Not checked: real Photos libraries and a manual click through the signed-in sheet. No deployment.

Requested by the maintainer. Built by the coding agent and merged by the reviewer.

## 2026-12-15 — The Windows app can say who is sending

When the album records senders, the Windows app asks "Who is sending these photos?" with the family's people and "Rather not say" as the default. The choice is remembered for that album, can be changed at any time, and is sent only with new imports. Only administrators see it. In English and Ukrainian. Checked: on GitHub's Windows computers, including an album without senders, a removed member and saved choices. Not checked: a real PC. No deployment.

Requested by the maintainer. Built by the coding agent (Neon: a coding agent) and merged by the reviewer.

## 2026-12-15 — The reconnect test covers checking and applying names

The reconnect test now runs a temporary made-up album over its own HTTPS and goes through previewing names, applying them, asking again, reading the history and undoing, without sending a picture. Checked: the test on its own and in the full run. No deployment.

Requested by the maintainer. Built by the coding agent (Neon: a coding agent) and merged by the reviewer.

## 2026-12-15 — The Christmas design

Choosing Christmas in Album settings adds a row of warm lights under the top bar, a small fir branch, gold touches and slow snow in the header of the album and upload pages, never over admin lists. The snow stops in a hidden tab and for anyone who asks for less motion, and printing stays plain. Choosing Light or Dark removes it all at once. Checked: page tests for contrast, motion, printing and removal, and a look in a browser with made-up settings. Not checked: Safari, phones and a full album. No deployment.

Requested by the maintainer. Built by the coding agent (Neon: a coding agent) and merged by the reviewer.

## 2026-12-15 — Import apps can tell a restored album from the original

Every album has an id and a generation, and import apps now receive both when they connect. A backup copy carries a one-time marker. The first time a restored copy starts, it gets a new generation, even when the same old backup is restored twice. An ordinary restart keeps the generation, and a different album has its own id. Import apps can then recheck what a restored album really holds instead of trusting their own history. Checked: a made-up backup rehearsal, two restores of the same backup, a restart and a second album. Not checked: real devices and a clock set back. No deployment.

Requested by the maintainer. Built by the coding agent and merged by the reviewer.

## 2026-12-15 — The Mac app can check names without sending pictures

The Mac app has a separate, private connection for administrators to check names on photos already in the album, and optionally to remember exact matches. It works only over the album's own HTTPS, sends identifiers and optional checksums but never pictures, can retry a lost approval safely, and can show the history and undo. The screen for it follows separately. Checked: the Swift build, the import checks, both demo languages and a made-up exchange with exclusions, proposals, a lost reply, history and undo, with no picture sent. Not checked: real libraries and certificates. No deployment.

Requested by the maintainer. Built by the coding agent and merged by the reviewer.

## 2026-12-15 — The real Windows window is tested on every change

GitHub's Windows computers now build the Windows app and click through its real window against a made-up album on the same computer. The run covers all five steps, closing the window during an import, opening it again to resume without sending a photo twice, a repeat that adds nothing, and the window in Ukrainian. The test mode inside the app only connects to the same computer and keeps its own settings folder. Checked: on GitHub's Windows computers. Not checked: the system folder dialog, sleep and wake, display scaling and a real Google Takeout export. No deployment.

Requested by the maintainer. Built by the coding agent (Neon: a coding agent) and merged by the reviewer.

## 2026-12-15 — Administrators choose the album's design from three cards

Album settings shows Light, Dark and Christmas as preview cards instead of the Christmas tick box. Clicking one shows it at once on the admin page, and Save keeps it for the whole album. Pages set the design before they first appear, so there is no flash of another design, and printing always uses Light. The full Dark and Christmas looks follow in their own changes. In English and Ukrainian. Checked: page tests in both languages and the colour checks. Not checked: real phones and TVs. No deployment.

Requested by the maintainer. Built by the coding agent (Neon: a coding agent) and merged by the reviewer.

## 2026-12-15 — Approved name updates can be applied and undone

After the preview, an administrator can apply the chosen name updates. The album checks everything again before saving and keeps a private receipt for each operation. Asking again returns the saved answer. Any administrator can undo an operation, which removes only its names and links. A later "not this person" decision always wins over an applied name. Nothing is uploaded, and photos already in the album keep their own tags. Checked: stale choices, two administrator accounts, a repeat, undo by another administrator and an exclusion after applying, with made-up data and no photo sent. Not checked: recovery on another computer. No deployment.

Requested by the maintainer. Built by the coding agent and merged by the reviewer.

## 2026-12-15 — The admin page asks "Is everything ready?"

Under Care, administrators see the album's readiness: sign-in, secure connection, free space, backup on another disk, the last restore check, files still waiting, missing originals, and the document and privacy checks. Each shows Done, Needs you, Off or Unknown, with a link to the place to fix it. The upload page now says when the document check is off, so families check their photos themselves. Both pages are in English and Ukrainian. Checked: page tests in both languages, with a missing route and unknown values. Not checked: a phone browser. No deployment.

Requested by the maintainer. Built by the coding agent (Neon: a coding agent) and merged by the reviewer.

## 2026-12-15 — The Windows app can start from a date

The Windows app reads the capture date inside JPEG and PNG photos while it looks through the folder. A family can choose "Only photos taken on or after" a day. For a computer importing into an album that already has photos, the app suggests 30 days before the album's newest photo. Photos before that day or without a date are left out and counted. A damaged date block is ignored instead of stopping the scan. Checked: on GitHub's Windows computers, with made-up photos in both byte orders, a short damaged block, and new and returning albums. Not checked: the date picker on a real PC. No deployment.

Requested by the maintainer. Built by the coding agent (Neon: a coding agent) and merged by the reviewer.

## 2026-12-15 — The Mac asks the album about every photo, and keeps albums apart

The Mac app no longer skips photos because of its own import history. Every chosen photo is checked with the album on each run, so a moved, replaced or restored album gets exactly what it is missing. Choices and unfinished transfers are kept per album: an interrupted import can continue after the album moves to a new address, but never into a different album or an older backup. Checked: the Swift build, both demo languages and the import checks, with made-up albums for a move, a replacement, an older backup and a pending transfer. Not checked: personal libraries and real devices. No deployment.

Requested by the maintainer. Built by the coding agent and merged by the reviewer.

## 2026-12-15 — The erase command works on an older Windows console

On Windows with Python 3.12, a console or pipe that cannot show Ukrainian letters made `album-service.py erase` stop before its question. Letters it cannot show now become question marks. Folder names that cannot be shown are written in an escaped form, so two different folders never look the same, and the guide says to use a UTF-8 terminal to read them in full. Checked: the service tests, including one with a strict Windows code page, locally and on GitHub. No deployment.

Requested by the maintainer. Built by the coding agent and merged by the reviewer.

## 2026-12-15 — An administrator can preview name updates without sending photos

An import app can ask, over the album's own HTTPS and with an administrator signed in, which names it would add to photos already in the album. It sends only identifiers, and optionally exact checksums. The album answers per photo with "add", "unchanged", "review" or "unverified", and never matches hidden or removed photos or names that were rejected before. Nothing is saved yet. Checked: a replacement computer with made-up records, exclusions, exact and unresolved matches, with no photo sent. Not checked: saving, the Mac and Windows screens. No deployment.

Requested by the maintainer. Built by the coding agent and merged by the reviewer.

## 2026-12-15 — The album remembers its design

An administrator's choice of Light, Dark or Christmas is now saved for the whole album. The older Christmas switch keeps working in both directions, so an older version of the service still shows the right season. Theme stylesheets get a new address when they change, so pages refresh. The controls on the admin page follow separately. Checked: home builds, old and invalid settings, administrator saves and public reads, with a made-up album. Not checked: real TVs. No deployment.

Requested by the maintainer. Built by the coding agent and merged by the reviewer.

## 2026-12-15 — A retired home album can be erased after checking the exact list

`album-service.py erase` permanently removes the site, database, uploads and originals of a home album that was installed with this tool and has already been unregistered with `remove`. It first lists every folder with its file count and asks for `ERASE`. Then it checks every file again, deletes only what it listed, and confirms what remains. The address, certificates and service code stay. A backup is removed only when it is named and matches the album's last successful backup. Checked: 14 service tests with made-up albums, including a cancel, a change during the question, a link, a wrong backup and kept certificates. Not checked: real disks, power loss, Windows registration. No deployment.

Requested by the maintainer. Built by the coding agent and merged by the reviewer.

## 2026-12-15 — An unfinished browser upload can be discarded

The upload page has "Discard this upload" for a batch that is not yet in the album. It first asks, with the number of photos, and "Keep" is the default. Administrators see older unfinished browser uploads under Sort imports and can discard them after the usual confirmation. Both pages are in English and Ukrainian. Checked: page tests for both languages, including that one tap without confirming sends nothing. Not checked: a phone browser. No deployment.

Requested by the maintainer. Built by the coding agent (Neon: a coding agent) and merged by the reviewer.

## 2026-12-15 — The Windows app goes on past a bad file or a short disconnection, in English and Ukrainian

A locked, vanished or changed file, or one too large for the album, no longer stops a Windows import: it is left out and listed with its reason at the end. A lost connection or a restarting album is tried again a few times before the app asks to resume. A missing photo folder, a full album disk or any other refusal stops with a clear message and keeps the place to resume from. Every text of the window is now also in Ukrainian. Checked: on GitHub's Windows computers with a made-up album, for a locked, vanished and too-large file, a missing folder and a dropped connection. Not checked: the window in Ukrainian on a real PC. No deployment.

Requested by the maintainer. Built by the coding agent (Neon: a coding agent) and merged by the reviewer.

## 2026-12-15 — The Mac app can say who sent the photos

When the album records senders, the Mac app asks "Who is sending these photos?" with "Rather not say" as the default and only the album's people to choose from. The choice is remembered for that album on this Mac and goes with new batches; only administrators see it. Older albums are not asked. Checked: two albums, opting out, a pet, and older albums, against a made-up album. Not checked: a real second Mac. No deployment.

Requested by the maintainer. Built by the coding agent and merged by the reviewer.

## 2026-12-15 — An import can say who sent it

An import app may now name the family member who is sending, when the album says it records senders. The album keeps only the member's id, shows the name only to administrators, and shows a removed member as removed. The label never changes rights or who is tagged in a photo. Checked: an older app, people, pets, a wrong or missing choice, a renamed and a removed member, and what viewers see, with a made-up album. No deployment.

Requested by the maintainer. Built by the coding agent and merged by the reviewer.

## 2026-12-15 — The album tells administrators what is ready

A new admin-only address lists the album's readiness: sign-in, secure connection, free space, backup on another disk, the last restore check, unfinished transfers, photos without a stored original, and the optional checks. A check that is not set up is shown as off, never as passed; nothing is woken or started to draw the list. The upload status now also says whether documents are really checked. Checked: signed-out access, HTTPS, missing and failing checks, a stale restore check, waiting transfers and missing originals, with a made-up album. Not checked: a certificate held by a proxy, an offline backup disk. The admin page part follows separately. No deployment.

Requested by the maintainer. Built by the coding agent and merged by the reviewer.

## 2026-12-15 — The colours of the admin page have names

Every colour of the admin page, including its overview picture, is now named once, so the designs (light, dark and Christmas) can change it. The page looks exactly as before. Checked: every rule compared with the previous file after replacing the names by their colours; a test finds fixed colours, colours in places some browsers do not read, and text with too little contrast. Not checked: the page in Safari. No deployment.

Requested by the maintainer. Built by the coding agent (Neon: a coding agent) and merged by the reviewer.

## 2026-12-15 — A new home album can start by itself and update safely

`scripts/album-service.py` installs a new album for one account on a Mac, on Linux or on Windows, and starts it at sign-in, or at start-up if the family chooses. By default it answers only on that computer; the home network needs HTTPS. An update is prepared from the reviewed checkout and tested on the computer, with a full copy of the album, before the family's devices see it. If the test fails, the previous album comes back. `status` names the most likely cause when the album does not answer. Checked: twelve tests of the supervisor and the update, and the sign-in job registered, reloaded and removed on GitHub's Mac and Linux computers with a made-up family. Not checked: a real restart, start-up before sign-in, a real Windows task, real devices on a home network. Existing installations keep their own procedure. No deployment.

Requested by the maintainer. Built by the coding agent and merged by the reviewer.

## 2026-12-15 — A stack stays together when its cover is hidden

When the chosen cover of a stack of similar photos was hidden, the other photos fell apart into single pictures. The album and the TV now keep them together, with the next photo in the saved order as a temporary cover. A single remaining photo stands alone, and the chosen cover returns when the hidden photo comes back. Hidden photos are still never shown. Checked: stacks of three and twelve photos, several hides, and an administrator bringing a hand-picked cover back, with a made-up album. No deployment.

Requested by the maintainer. Built by the coding agent and merged by the reviewer.

## 2026-12-15 — Old unfinished transfers are cleared at start

A transfer that was cut off while receiving a file could leave a temporary file behind for good. When the album starts, it now removes such temporary files that are older than a day. Recent transfers, accepted files and originals waiting for another try stay. Checked: a stale and a recent temporary file, a complete retry, an unrelated file and a folder, with a made-up album. No deployment.

Requested by the maintainer. Built by the coding agent and merged by the reviewer.

## 2026-12-15 — One visibility rule for uploaded pictures and their print copies

An uploaded picture could be reached at another size, or as a print copy, under rules slightly different from those of the album. Every size and the print copy now follow one rule. Viewers get a published photo only while it is shown in a live event. A sender sees only the unfinished files of their own upload. A private hold always wins, and the administrator sees the rest on the admin page. A removed event reaches viewers without photos or title. An unfinished upload in the browser can be set aside; its pictures stay private and recoverable. Checked: the sender, another viewer and an administrator, through upload, review, publication, hiding, removal and return, with a made-up album. Not checked: the buttons for setting an upload aside (separate work), two real browsers at once. Uploads that were unfinished before this change can only be finished by an administrator. No deployment.

Requested by the maintainer. Built by the coding agent and merged by the reviewer.

## 2026-12-15 — The colours of the album and the TV have names

Every colour of the album, upload and TV pages is now named once at the top of its style file. This is the first step towards the three designs (light, dark and Christmas), which then only change the names' colours. The pages look exactly as before. Checked: every rule compared with the previous files after replacing the names by their colours; a new test finds fixed colours and checks the contrast of text. Not checked: a real TV. No deployment.

Requested by the maintainer. Built by the coding agent (Neon: a coding agent) and merged by the reviewer.

## 2026-12-15 — The Windows app remembers an unfinished import

The Windows app forgot everything when it was closed: choices, rules, time zones and an import that had stopped halfway. It now keeps one file per album for the current Windows user and offers "Resume import" when it starts again. Before going on it compares the old batch with today's folder and choices, in the same way as the Mac app: changed, deleted or now kept-out photos are left out, and a batch that the album already holds something unwanted in stays unfinished. Photos added to the folder later follow the saved rules. The page on the Windows app now compares it with the Mac app, line by line. Checked: on GitHub's Windows computers, with a made-up album, for unchanged, edited, deleted, deselected and kept-out photos, a held-back photo with a corrected person and a new photo in the folder. Not checked: the window on a real Windows PC. No deployment.

Requested by the maintainer. Built by the coding agent (Neon: a coding agent) and merged by the reviewer.

## 2026-12-14 — An interrupted Mac import continues with today's choices

If a photo was deleted, edited or kept out after an import had stopped, the app could not continue and had to be reset by hand. It now compares the unfinished batch with the current choices, sends only what still fits, and leaves the whole old batch unfinished when the album had already received something that no longer does. "Set aside this import…" forgets the unfinished batch after a question and keeps the earlier history. Checked: deleted, edited, deselected and kept-out photos, a lost acknowledgement, and a stopped program against a made-up album. Not checked: a real interrupted import. No deployment.

Requested by the maintainer. Built by the coding agent and merged by the reviewer.

## 2026-12-14 — Pets come in only when the family asks for them

"Include dogs and cats" was on for everybody and added photos of any animal, also other people's, even without a chosen person. It is now off for a new library, stands on the pages People and Rules, and says what switching it on adds. A choice saved earlier stays as it is, and "Keep out" still wins. Checked: new, saved-on and saved-off choices, a pet in a photo with a person who is kept out, both languages. Not checked: the detection on real pictures. No deployment.

Requested by the maintainer. Built by the coding agent and merged by the reviewer.

## 2026-12-14 — One new photo no longer stops a Mac import

A single photo that Photos had not finished preparing stopped the whole import with "No matching assets". Up to one photo in a hundred may now be missing from the people index: these photos are left out before anything is chosen, and the pages People and Preview say how many, and to try again later. If nothing matches, or more are missing, the app still stops, because it may be reading the wrong library. Checked: the limits on both sides with made-up libraries of 1 to 1,212 photos, an empty and a foreign library, both languages. Not checked: a real library while Photos is working. A library with fewer than 100 photos still stops because of one new photo. No deployment.

Requested by the maintainer. Built by the coding agent and merged by the reviewer.

## 2026-12-14 — Import only photos since a date on the Mac

A second computer could only offer its whole library, although the album already had most of it. "Since a date" now limits the import to photos from a chosen day on, and a Mac without history suggests 30 days before the newest photo of the album, so that nothing between two imports is missed. The preview counts the chosen photos by year. The small faces that help to decide about a person show a recent photo, or an older one if there is no recent one. Checked: the first and the last day, photos without a date, an interrupted import of 1,001 files without repeats and the weekend with two libraries, with made-up photos. Not checked: a real library. No deployment.

Requested by the maintainer. Built by the coding agent and merged by the reviewer.

## 2026-12-14 — A missing person card can be repaired before an import

When Photos renamed, merged or regrouped a person, the Mac app stopped with a general message, and the only way on was to start over. It now names each missing card and offers to replace it, or to remove the choice. A person who is kept out is never dropped silently: the app stays paused until the card is replaced, or until the owner answers the question "Stop keeping this person out?". After that the privacy question has to be answered again. All other choices stay. Checked: 20,000 random made-up libraries and 32,087 repairs lost no "Keep out" rule; the new question, two missing cards at once and going back, in both languages. Not checked: a real library. No deployment.

Requested by the maintainer. Built by the coding agent and merged by the reviewer.

## 2026-12-14 — The Mac app suggests the Photos library

Every import started with a file dialog in which the person had to find the System Photo Library. The app now shows the library at its usual place and one button, "Use this library"; "Browse…" and dragging from Finder stay. Only a real attempt to read the library decides: if it fails for the suggested one, the app asks once to select it by hand. If nothing is at the usual place, the card says "Choose your library". The library check uses the same choice. Checked: a readable file that is no database, a cancelled dialog, a wrong choice by hand and a file that is missing, with made-up libraries, in English and Ukrainian. Not checked: the permission question of macOS with a real library. No deployment.

Requested by the maintainer. Built by the coding agent and merged by the reviewer.

## 2026-12-14 — A guide for building the TV app for other brands

The TV app exists for one Samsung system only. `docs/guides/build-a-tv-app.md` now gives everything a developer or an assistant needs for another television: all screens and remote keys, what the small launcher does and what the album's own TV page does, the rules for the address and for security, chapters for Android TV and Google TV, LG webOS, Fire TV and any other brand, and a test list. Because every launcher opens the album's own TV page, all brands have the same functions. Checked: an assistant that knew nothing but this page built an LG launcher from it, and the 21 places where it had to guess were repaired; keys and times compared with the TV page. Not checked: nothing was compiled with the makers' tools or run on a television other than the one Samsung. Documentation only.

Requested by the maintainer. Built by a coding agent and merged by the reviewer.

## 2026-12-14 — A backup made during an upload can be restored

A backup taken while photos arrived could hold half of them: the database knew a photo whose file was not in the copy. A disconnected photo disk could even look like deleted photos and empty the backup. The service now copies the database first, takes exactly the files this copy names, checks every source again and only then replaces anything. Unfinished uploads are left out of the copy and counted, so the sender can send them again. If a photo disk is gone or a recorded file is missing, the backup stops, keeps the last good copy and says how many files are missing and what to do. A photo from an older version that never had a stored original is copied with its pictures and counted. A folder that holds the backup of another album is refused. The Backup section shows both numbers in English and Ukrainian. Checked: a backup during a running check, its restore and the sending again without duplicates; a disk that disappears before and during the copy; an empty folder in its place; a deleted photo; a photo without original. Not checked: a real disk pulled out, a network folder, a power cut. A backup folder from before this change whose record names no album needs a new empty folder. No deployment.

Requested by the maintainer. Built by the coding agent and merged by the reviewer.

## 2026-12-15 — The test of the full backup check no longer depends on timing

The test changed the last byte of a photo, which also made the picture unreadable. On a slow computer the restored album then waited for that picture, and the test stopped after 90 seconds, once on Windows and once on a Mac. The test now changes one byte that leaves the picture readable. The service, the backup and the restore check are unchanged. Checked: the standstill reproduced with a made-up album, only with an empty picture index and the old damage together. Not checked: how long the restore check waits when a backup really holds an unreadable picture. No deployment.

Requested by the maintainer. Built by the coding agent and merged by the reviewer.

## 2026-12-14 — An optional check of every picture in the backup

The restore check compared counts, sizes and IDs, so a picture damaged without changing its size stayed unnoticed. With `OURDAYS_BACKUP_MEDIA_DIGESTS=1` a backup now reads every picture, compares it with its source and stores a list of digests; `restore_check.py --verify-media` reads every restored picture again and compares it with that list. It says beforehand about how long this takes. The list holds no file names. Both are off by default, because they read everything. Checked: changed, renamed, missing and hidden pictures, a shortened or repeated list, a backup without a list and an empty album. Not checked: real disks, network folders and the time for a large library. No deployment.

Requested by the maintainer. Built by the coding agent and merged by the reviewer.

## 2026-12-14 — The Windows app shows what the album already has

The Windows app could not say before sending which of the chosen photos the album already knows. "Check this album" on the last page now asks the album and shows how many are known and how many are not, in English and Ukrainian. It sends only IDs and edit times, no pictures, and opens no import. Until the whole answer has arrived the app says "Not checked yet"; a change of the selection clears the result, and "Send to album" always asks again. Checked: the engine tests and the build on GitHub's Windows machine, with zero, some and all photos known, a broken answer, a lost connection, a stop and 2,001 photos on two pages. Not checked: the window on a real Windows computer. No deployment.

Requested by the maintainer. Built by the coding agent and merged by the reviewer.

## 2026-12-14 — A large import no longer slows down

Every new photo was compared with the stored data of all known photos, so each check took about 0.3 s longer with 10,000 photos in the album. The service now keeps photo IDs and small image hashes in memory and reads the stored data only for the few photos that can be alike. State, batch and privacy are still read fresh from the database for every check, and a photo deleted for good leaves the memory at once. If the memory cannot be built, the old full comparison runs. A slow phone also no longer holds up everyone else: the service receives a file first and takes its lock afterwards. Checked: the old and the new way give the same answers on 440 made-up records in 11 states, before and after hiding, undo, moving and deleting; two senders of the same file leave one photo; a batch that closes while a file arrives refuses it. Not checked: real phones and a real library. No database change. No deployment.

Requested by the maintainer. Built by the coding agent and merged by the reviewer.

## 2026-12-14 — Speed measured with up to 50,000 made-up photos

Nobody knew how the album behaves when it grows. `scripts/measure-speed.py` builds made-up albums with 1,000, 10,000 and 50,000 photos and times everyday work; the results are in `docs/reference/speed.md`. With 10,000 photos on a Mac, opening a year takes 0.03 s and the first TV picture 0.07 s without Wi-Fi and television. Adding one photo takes 0.7 to 1.3 s, depending on the picture. About 0.3 s of that grows with the album, because each new photo is compared with all known ones; a repair is being built. The album itself does not change. Checked: the reviewer repeated the runs with 1,000 and 10,000 photos and got similar numbers. Not checked: a slower home server, Wi-Fi and a real television. No deployment.

Requested by the maintainer. Built by a coding agent and merged by the reviewer.

## 2026-12-14 — GitHub checks the documentation and tries the restore guide

The documentation checker, its tests and the test that follows the restore guide ran only when somebody started them by hand. The Linux album jobs now run all three, on pull requests that change the album or the checker and after every merge. Only these jobs fetch the full history, because the checker compares the pages with it. There is no new job, package or permission. A pull request that changes only Markdown still has no hosted check, so the reviewer runs the same commands before the merge. Checked: the step passed on GitHub in the Linux jobs and was skipped on Windows, and it failed here as it should with a script missing from the commands page and with a row missing from the restore table. No deployment.

Requested by the maintainer. Built by the coding agent and merged by the reviewer.

## 2026-12-14 — Made-up scans of paper photos for tests

Importing scanned paper photos is planned, and it needs test pictures that no family owns. `demo/scans.mjs` draws six scans in two folders: three with the date of the scanner, two without any date and one with a real old date. Two tests check the files and that the album reads each date and keeps the six apart. The album itself does not change; a full import test follows when it can hold photos without a date. Checked: both tests, and the six scans sent through a made-up album with the text check on. Not checked: a real scanner or a family's own scans. No deployment.

Requested by the maintainer. Built by a coding agent and merged by the reviewer.

## 2026-12-14 — Backup shows the result of the last restore check

The admin page could say that a backup was copied, but not whether an album can be restored from it. The restore check can now leave a small private report, with `--report-dir`, and the Backup section and the overview show its date and result. A pass counts only for the backup that was tested; a newer backup asks for its own check. A check that could not start, for example because a folder is missing or full, names the problem and leaves the last result as it is. A check that stopped halfway says so and asks to run it again. "Failed" is kept for what the backup itself shows, such as a missing file or different counts. The report holds no photo IDs, file names or paths, and its digest never leaves the server. Checked: service and page tests, and a made-up album with a good backup, unusable folders, a disk that was too small and five kinds of damage, in English and Ukrainian. Not checked: carrying the report over from a second computer, and a family's own backup. No deployment.

Requested by the maintainer. Built by the coding agent and merged by the reviewer.

## 2026-12-14 — The builder proposes the change record, the reviewer writes it

Two branches that both added a line to this file collided each time. The builder now puts one sentence, "Change record:", in the pull request, and the reviewer adds the entry here when merging. The pull request form, both guides and the recording skill say the same. Rule 7 also says when a hosted Mac job on `main` that GitHub cancelled before it started counts as waiting: no step ran, GitHub names the missing runner, and the same checks passed locally on that commit. It never applies to a pull request, to a job that ran and failed, or before a tag. Checked: the documentation check and its tests, and a line-by-line read. Not checked: nothing else, because only text changed. No deployment.

Requested by the maintainer. Built by the coding agent and merged by the reviewer.

## 2026-12-14 — Colours of iPhone photos are right

Pictures in a wide colour range, such as photos from recent iPhones, looked dull in the album: the display copies lost the colour profile without converting the colours. New copies are converted to sRGB first. The originals stay as they are, and duplicates and photos deleted for good are still recognised, because the comparison uses the unconverted picture as before. Copies made before this change stay as they are. A picture without a usable profile, or in CMYK, is kept as it was. Also: when an original cannot be stored several times, the album keeps one verified waiting copy of the same file instead of one per attempt, and an earlier sender can still retry with the same file. Checked: service and page tests, and made-up Display P3 and Adobe RGB pictures, also as HEIC, compared with the macOS converter. Not checked: a physical display and a family's own album. No deployment.

Requested by the maintainer. Built by the coding agent and merged by the reviewer.

## 2026-12-14 — One restore guide that a test follows

The short restore instructions left out the two site folders, and an album restored that way refused to start. There is now one full guide, in `docs/flows/backup-and-restore.md`; the setup and server guides link to it and keep only what differs. It also says what to do when a folder is not in the backup, as with a brand-new album. A test copies exactly what the table in the guide names and starts the restored album in both archive modes; leaving out a row fails the test. Four wrong statements in the documentation are corrected: the upload page does not ask for a plan, the names route only adds people, a home album without Tesseract still accepts photos, and birth dates in the family file are not used. The documentation check is stricter: a route needs its own heading, the named revision must exist, and every page needs a header or a place on the list of exceptions. It needs the full git history. Checked: the new tests, and three made-up albums restored by hand with the guide after the originals were erased. Not checked: a managed server. GitHub does not run the documentation check or the new tests yet. No deployment.

Requested by the maintainer. Built by the coding agent and merged by the reviewer.

## 2026-12-14 — The upload page shows only the uploads of this browser

"Continue an upload" listed the unfinished uploads of everybody at home. The page now remembers the uploads started in this browser, up to 50, and no longer asks the service for the whole list. An upload leaves the list when its photos are added or when the album no longer has it; it stays when the service cannot be reached. Several open tabs share the list without erasing each other's entries. While photos are being checked, only the cards that changed are drawn again, so a date being typed is not lost. An unfinished upload started in another browser, or before this change, can no longer be opened from this page unless it was the last one opened here; a list for administrators is planned. The service still answers requests for the whole list until its own part of this work is done. Checked: page tests in both languages, and a made-up album in a browser with two tabs, a half-typed date, switching between uploads and uploads that no longer exist. Not checked: a phone. No deployment.

Requested by the maintainer. Built by the coding agent and merged by the reviewer.

## 2026-12-14 — Backup warns when it shares a disk with the photos

The admin page warned only when the backup was on the same volume as the database. An album that keeps its photos on another disk could have its backup next to those photos without any warning. Saving the backup folder and every run now compare the backup with the database, both upload folders and the site folders. "Back up now" still works with the warning. An installation that only compared the database shows the status as unknown until the folder is saved again or the next backup runs. The status page itself still never touches the backup disk. Checked: service and page tests, and a made-up album with database, photos and backup on three separate volumes, with the backup volume pulled out and plugged in again. Not checked: a network folder, Windows with several disks, and two volumes on one physical disk, which can look separate. No deployment.

Requested by the maintainer. Built by the coding agent and merged by the reviewer.

## 2026-12-14 — A series stays together when its shown photo is filtered out

A series of near-identical photos is one tile on the album page and one picture on the TV. When a filter took away the photo chosen to stand for the series, the whole series fell apart: a series of 12 became 11 separate tiles. Now the next photo of the series, in its existing order, stands in as long as at least two are left. With one left, it is a single photo. The saved series and the chosen photo are not changed, and the chosen photo is shown again when it returns. Checked: page and TV tests with a series of 12, and the album page in a browser with a made-up album, including the series window and the viewer. Not checked: a real TV. A series whose shown photo an administrator has hidden is still taken apart by the service; that is a separate change. No deployment.

Requested by the maintainer. Built by the coding agent and merged by the reviewer.

## 2026-12-14 — Keep the choices of each upload apart on the upload page

Switching to another unfinished upload, or starting a new one, carried the choices of the previous upload along, and adding the photos then failed. The upload page now keeps the choices of each upload separately while the page is open and shows them again on return. If an upload cannot be opened, the page says why. Checked: page tests in both languages and several uploads in a browser, with fictional data. Not checked: the optional privacy check and a phone. No deployment.

Requested by the maintainer. Built by the coding agent and merged by the reviewer.

## 2026-12-14 — Accept a photo only when its original is stored

When the original of an uploaded photo could not be stored, the album still accepted the photo and the sender saw success. The album now reads the stored original back and compares it with what arrived. If that fails, the photo counts as failed, stays out of the album and can be sent again. The received file is kept until then. Checked: a refused and an interrupted write, damaged bytes, missing write permission, restarts, and the full tests, all with fictional data. Not checked: a failing disk or a real loss of power. Originals missing from earlier uploads are not found by this change. No deployment.

Requested by the maintainer. Built by the coding agent and merged by the reviewer.

## 2026-12-14 — Resume an interrupted first setup, and name an unverified restore check

A first setup that stopped early could not be started again in the same folder. The album now marks the folder before it writes anything else and continues an empty, marked setup. Any other content is still refused and stays untouched. The restore check exits with code 3 when an older backup has no recorded counts, so it can no longer be taken for a verified restore. Checked: setups stopped at seven moments, four folders that must be refused, and the full tests, all with fictional data. Not checked: a real loss of power. No deployment.

Requested by the maintainer. Built by the coding agent and merged by the reviewer.

## 2026-12-14 — Merging while hosted Mac checks wait

Hosted Mac checks can wait for hours. The next merge now needs passing Linux and Windows jobs on main and a full local Mac run. Only the hosted Mac jobs may still be pending. Any failure pauses merging, except for its repair. Before a tag every job must pass. The rule reads the same in both guides and in the list of checks. Text only. No deployment.

Decided by the maintainer. Written by the coding agent and merged by the reviewer.

## 2026-12-14 — Replace superseded main checks

A slow hosted runner could hold up later checks. A new push to main now replaces an older run of the same workflow, including any jobs already running. A manually started check keeps its own place. The tests and the files that trigger them stay the same. Checked all four workflow groups locally. A live replacement needs successive pushes after merge.

Requested by the maintainer. Updated by the coding agent on a development computer. No deployment.

## 2026-12-14 — Release the fictional source database before a restore test

On Windows the backup tests tried to remove a database the source service still had open. The fixture now runs that service in a separate process and waits for it to exit. The tests verify that the source database existed and that the entire source folder is gone before running the restore. Checked file and database archives with fictional data.

Requested by the maintainer. Updated by the coding agent on a development computer. Test change only. No deployment.

## 2026-12-14 — Propose checking existing photos without uploading files

The contract proposal separates administrator approval of names and links from sending photos. It describes exact evidence, retries, Undo and a separate offline archive tool. Contract 2 stays unchanged. Checked the examples and cross-references against the current intake and Family code. No new routes or clients were run.

## 2026-12-14 — Preserve both import receipts when the second sender finishes first

Finishing a duplicate used to remove the first sender’s record. Keep a duplicate receipt and the correct library revision for each sender while retaining one original. The fictional replacement-computer test counts incoming image bytes, repeats both finish orders and retries both replies. No real library was used.

## 2026-12-14 — Report visible album size and latest capture day to import apps

A returning importer can offer a recent date range even on a new computer. The two optional fields keep contract 2. Fictional HTTP checks cover visible, hidden, removed, held and empty results. No real library was used.

## Unreleased — Test recovery from a backup alone

The managed recovery test reads the marked database and rebuilds its selector without borrowing the live page. A separate fictional drill checks a nonstandard file, an empty archive, database mode, a missing year and the legacy path requirement. Two catalogs with equal totals but different visibility must fail the comparison. The full drill needs the versioned writer and reader together. No household data was used.

Requested by the maintainer. Prepared by the coding agent on a development computer. No deployment.

## Unreleased — Rehearse the recorded archive and check visibility

The restore checker verifies the catalog and its year files, rebuilds both language pages with the saved choice and reports differences without printing IDs. Existing albums no longer start with a silently created empty archive. Both restore guides explain how to handle an older record. Checked synthetic counts, digest mismatches, missing files and restart behaviour. A real recovery requires a separate drill.

Requested by the maintainer. Prepared by the coding agent on a development computer. No deployment.

## Unreleased — Keep the archive choice in every backup

The backup service records the source catalog and verifies the files needed to open it. Saving totals and digests of both visible and hidden photo IDs with the database snapshot lets a restore catch swapped photos even when totals agree. Checked synthetic backups, stale files, unsafe paths and concurrent edits. Full media hashing remains separate.

Requested by the maintainer. Prepared by the coding agent on a development computer. No deployment.

## Unreleased — Shorter checks for album changes and Python 3.12 or newer

Album pull requests now run six Linux and Windows checks. Reviewers record the local Mac result at merge. The full checks run on the main branch and on manual request. Markdown-only pull requests skip CI. The home launcher, demo and guides now require Python 3.12 or newer. Tests cover both version gates and the workflow choices.

Requested by the maintainer to reduce waiting for hosted Macs. Prepared by the coding agent on a development computer. No deployment.

## 2026-12-14 — No feature freeze; a release waits for the maintainer's green light

- **What changed** — The Preview 3 checklist no longer freezes features. `main` keeps being built, fixes and features alike, each as a reviewed pull request. Nothing becomes public from it (no tag, no release, no new download, no invitation to another family) until the maintainer has tested `main` on the household album and gives the green light. The six conditions before inviting an outside family stay; the green light is added as the seventh.
- **Why** — The maintainer found more problems while using the album at home and decided that building continues until he has tested the result himself. A freeze that holds features back for a tag no longer fits: the tag is not near, and the decision to go public is his.
- **Requested by the owner.** Claude.
- **Checks** — The configuration tests pass; links in the changed files resolve. Text only: no code, page or workflow changes.

## 2026-12-14 — One review rule for the whole repository

- **What changed** — The repository rules gain "Review and merging": every change is a pull request, Claude reviews each one, nobody reviews or merges their own, the owner approves each merge, and a cancelled check is run again. The album rules point at it instead of naming a second reviewer. New: a short `CONTRIBUTING.md` and a pull request form.
- **Why** — Collaborators are joining. Until now the rule lived in handoff notes between two agents and the album rules named the owner as reviewer.
- **Requested by the owner.** Claude.
- **Checks** — Links in the new and changed files resolve; the configuration tests pass. Nothing on GitHub's side enforces the rule yet: `main` has no branch protection.

## 2026-12-14 — Restore conservative screening for new uploads

- **What changed** — Restore independent region and scene holds in the optional worker. Keep the specific scene check as extra protection. Disable runtime telemetry before loading the model runtime. Document checks and existing decisions are unchanged.
- **Why** — A stronger competing label or a swimwear scene could cancel a privacy warning. Ordinary photos can still need review.
- **Requested by the owner.** Codex on macOS.
- **Checks** — Synthetic boundary scores, runtime opt-out order, missing worker and mixed imports. No new photographic accuracy claim.
- **Deployed** — No. The optional worker is installed separately.

## 2026-12-14 — Compare candidate privacy checks offline

- **What changed** — A separate, opt-in evaluation tool compares first-use screening with a model trained in memory from explicit owner decisions. It reports counts and has no publishing or database access.
- **Why** — We need to measure missed privacy holds and avoidable reviews on independent events before changing the upload policy.
- **Requested by the owner.** Codex on macOS.
- **Checks** — Verified model hashes, CPU inference on synthetic JPEGs, telemetry opt-out at startup, input validation, separated folds and agreement between streamed and direct counts. Real-world accuracy remains unverified.
- **Deployed** — No. Research only.

## 2026-12-14 — Warn about stalled backups without polling the network drive

- **What changed** — Keep the current start time and elapsed time since progress locally. After 15 quiet minutes the dashboard, backup view and inbox flag the run. The same worker can finish and the previous result is preserved.
- **Why** — A network drive can stop responding during a normal copy. Checking the drive from the status page can block that page too.
- **Requested by the owner.** Codex on macOS.
- **Checks** — Simulated blocked storage, resume, single inbox count and duplicate-run prevention, plus dashboard tests in both languages. No live drive or service used.
## 2026-12-14 — Explain device trust and annual certificate renewal

- **What changed** — Correct the built-in signing key lifecycle, link to the public certificate over HTTPS only and explain Windows, Android and TV setup. Record the tested TV result and annual setup in both preview languages.
- **Why** — People need to know which certificate to transfer and what to repeat after renewal.
- **Requested by the owner.** Codex on macOS.
- **Checks** — Generated guide for a fictional household and HTTPS with a temporary home authority. TV guidance uses the previously recorded Tizen 10 test. No new device registrations.
- **Deployed** — No.
## 2026-12-14 — Keep SQLite snapshots local before copying to network storage

- **What changed** — The service checks the database next to the live file, then writes, flushes and verifies bytes on the destination. It retains the last success time on failure, adds one failed backup to the administrator inbox and starts scheduled checks for a configured quick-start folder.
- **Why** — A network share can accept file writes but stall SQLite locking. A first failure also left it unclear whether any backup existed.
- **Requested by the owner.** Codex on macOS.
- **Checks** — Simulated blocked SQLite connections on the share, failed flushes, retry, restore and both admin languages. No real network share or family database used.
## 2026-12-14 — Serve the standalone album over HTTPS

- **What changed** — An opt-in HTTPS listener creates an album-specific issuer, discards its signing key, serves only its public certificate and uses Secure admin cookies. The setup guide covers trust, a stable address and manual replacement. The checker accepts a verified CA file for one run.
- **Why** — Families using the direct server need encrypted connections without adding a separate web server or opening a public port.
- **Requested by the owner.** Codex on macOS.
- **Checks** — Temporary certificates on loopback, trusted and unknown CA, HTTP refusal, login cookie, repeated start, renewal and a missing OpenSSL tool. No device trust store or real installation changed.
## 2026-12-14 — Narrow the default local privacy check

- **What changed** — Separate swimwear from explicit and erotic prompts. Require stronger evidence and ignore weaker alternative labels for the same region. Keep document checks and existing decisions intact.
- **Why** — Ordinary beach and pool pictures were filling the private review queue.
- **Requested by the owner.** Codex on macOS.
- **Checks** — Synthetic region and scene scores, malformed inputs and import hold behaviour. Real-world accuracy needs human labels. The standalone worker needs a separate update.
- **Deployed** — No.

## 2026-12-13 — Rehearse recovery on an isolated computer

- **What changed** — Include private settings with a completed backup and run a loopback restore from a scratch copy.
- **Why** — The public settings omit homes and a database copy alone cannot recover the album.
- **Requested by the owner.** Codex on macOS.
- **Checks** — Fictional imports, admin records, answers, birthdays, stacks, modified settings and missing media. The scratch service exits before cleanup so Windows releases SQLite handles. A household drill still requires an off-host backup.
## 2026-12-13 — Separate test runs from family albums

- **What changed** — Add a disposable loopback staging launcher, host isolation guide and smoke test. Keep the sample invoice off the TV even when text detection misses it.
- **Why** — Testing a branch must never require the production database or real photos.
- **Requested by the owner.** Codex on macOS.
- **Checks** — Fictional launcher and local service tests. Host isolation requires an administrator.
## 2026-12-13 — Identify the album build and protect newer databases

- **What changed** — Expose version and schema in health and on admin. Run numbered transactional steps at startup instead of DDL on ordinary requests.
- **Why** — Avoid accidental downgrades and give support a verifiable version.
- **Requested by the owner.** Codex on macOS.
- **Checks** — Legacy data, rollback on interrupted upgrade, restart, future database refusal and API checks. No production upgrade.
## 2026-12-13 — Keep essential controls visible on small screens

- **What changed** — Restore mobile admin access. Explain uploads, mark unencrypted sign-in, enlarge TV focus cues and improve the desktop preview and keyboard controls.
- **Why** — Families should know when pictures leave their device and find the next step from any screen.
- **Requested by the owner.** Codex on macOS.
- **Checks** — Fictional browser flow, localized pages, TV controls and importer builds. No TV access or real Windows desktop confirmation.
## 2026-12-13 — Start an isolated sample from one command

- **What changed** — Give agents and owners a temporary setup with anonymous readiness checks and a clear route to a persistent album.
- **Why** — Let a household inspect a demo before creating settings, granting Photos access or running a home service.
- **Requested by the owner.** Codex on macOS.
- **Checks** — Fresh virtual environment on macOS and all nine HTTP probes. No fresh user, Linux VM or outside installer yet.
## 2026-12-13 — Make optional local tools explicit

- **What changed** — Show the indexed and configured states separately in Album settings. Remove shortcuts for a missing or empty face index.
- **Why** — A family can use the basic album without installing additional models. A previously enabled gate must keep protecting uploads when its files disappear.
- **Requested by the owner.** Codex on macOS.
- **Checks** — Signed-out and administrator requests, empty and populated synthetic index, absent worker and localized UI checks.
## 2026-12-13 — Keep preview limits next to the album

- **What changed** — Add one bilingual limits sheet to the admin menu, served locally and linked from the repository.
- **Why** — Give testers the actual scope of the preview and the checks to do before sending real pictures.
- **Requested by the owner.** Codex on macOS.
- **Checks** — Localized admin pages, local hosting and setup tests. No new platform claims.
## 2026-12-13 — Help testers report setup problems privately

- **What changed** — The troubleshooting guide links to a local support report, privacy guidance and a separate route for security concerns.
- **Why** — Command output and error messages can include private details. The report emits fixed fields and optional counts.
- **Requested by the owner.** Codex on macOS.
- **Checks** — A fictional database with private markers in its path and error payloads stayed byte-identical. Missing files and bad arguments returned fixed codes. No household data used.
- **Deployed** — No.

## 2026-12-13 — One place for similar photos and their covers

- **What changed** — Admin tools follow imports, privacy, people, similar photos and event covers in both languages. Short setup can focus on a person and shares a limit with family rounds. The page reports imports missing from the private face index. Screened imports can stack high-confidence resizes and re-encodes reversibly.
- **Why** — Keep real variations available for review without making families compare several copies of one picture. Distinguish the frame shown for a stack from the picture on an event card.
- **Requested by the owner.** Codex on macOS.
- **Checks** — Synthetic copies, local changes, repeated app finish, prior choices, cover swaps, round limits and responsive browser checks in both languages. No general accuracy claim. No automatic names, face rebuild or retrospective stacking.
- **Deployment** — Deployed for testing from `eb4cc1f` after [all twelve platform checks passed](https://github.com/nixvvk/OurDays/actions/runs/49172621644). Verified both languages over HTTPS and the installed service on a disposable album, including repeated finish, cover changes, separation and preserved originals. No merge requested.
## 2026-12-13 — Verify local screening models before loading them

- **What changed** — The optional worker checks four pinned files before starting. The hosting guide covers first setup, separate backups, verification, a synthetic self-test and recovery.
- **Why** — The worker lives outside the service deployment. Restoring a screened database without it holds new uploads.
- **Requested by the owner.** Codex on macOS.
- **Checks** — Synthetic damaged, missing and substituted files, symlinks, detector version and an isolated self-test with the pinned weights. No new dependency in the service. A clean host install was not exercised.
## 2026-12-13 — Choose short event names from known facts

- **What changed** — An isolated naming function proposes a public recipe and English and Ukrainian labels. The rules use supplied dates, location context and confirmed appearances. The inputs stay private.
- **Why** — Make a family timeline readable while avoiding unsupported claims or changes to a title someone wrote.
- **Requested by the owner.** Codex on macOS.
- **Checks** — Fictional home weeks, routes, returns, full and partial dates, holidays, both hemispheres, name thresholds, deterministic neighbouring titles and the TV length limit. No live title generation yet.
## 2026-12-13 — Keep a family title when an event changes

- **What changed** — Persist the recipe and prepared labels as part of a versioned event edit. Mark explicit renames as personal. Use the prepared wording in album cards and the editor. Regrouping respects personal titles.
- **Why** — A change of language, a saved note or a moved picture should not rename a memory.
- **Requested by the owner.** Codex on macOS.
- **Checks** — Synthetic revision, literal title, restart, move, regroup and localization checks. Combined with the separate suggestion engine on a disposable album in Chrome. No scheduling or existing album rewrite.
- **Deployment** — Review only. No installation or album changes.

## 2026-12-13 — Keep upright image dimensions in private readings

- **What changed** — The incremental reader in recognition/read.py stores upright pixel dimensions and changes the reader version. A single transaction protects the last complete generation across failures and interruptions.
- **Why** — A saved face needs the original aspect ratio to detect a changed picture, including images with no usable faces.
- **Requested by the owner.** Codex on macOS.
- **Checks** — Both reader tests passed with synthetic inputs. Real JPEG decoding covers all eight EXIF orientations on an asymmetric marker. The detector was a test double. The import scopes an encoding warning exception to the external OpenCV loader. No model or personal pictures were used.
## 2026-12-13 — Account for every saved face in interface 2

- **What changed** — The planner and sources validate current states and return one placement or explicit reason per ID. Faces retain their reading index, usability and saved ID. Review cards hold at most twelve references. The original interface remains available.
- **Why** — Detection order can change during indexing. Preserving fixed decisions, uncertain placements and vetoes prevents accidental reassignment or a new training example.
- **Requested by the owner.** Codex on macOS.
- **Checks** — Nine synthetic planner, placement, source and stand-in tests passed, including repeated bytes, invalid input, reordered and missing faces, collisions, aspect changes and atomic output. Also checked uniqueness and card kinds in combination with the named-card scheduler. Interface 2 needs the upright reader from #41. No household run.
## 2026-12-13 — Preserve face decisions independently of detector row IDs

- **What changed** — The service records original upright face positions and private IDs alongside new decisions. The people-faces command counts prior answers read-only by default. Explicit application links old rows or records one of four reasons in a single transaction. Undo retains positions and permanent deletion removes them.
- **Why** — A new detector generation can reorder faces. The album needs an immutable reference for each decision before changing readers. No worker dependency was added to the service.
- **Requested by the owner.** Codex on macOS.
- **Checks** — Sixteen fictional review tests passed, including idempotence, link reuse, neighbours, stale files, deletion, a forced rollback and review continuity. The command was also checked for numeric-only output. No live migration or deployment.
## 2026-12-13 — Separate live People setup from experimental worker instructions

- **What changed** — The recognition guide identifies the current review tool first, moves model verification ahead of indexing on both platforms and explains what hiding a picture does to its index row.
- **Why** — An agent installing an album needs to know which command updates review and which files must stay separate.
- **Requested by the owner.** Codex on macOS.
- **Checks** — Checked guide order, both offline commands and the model verification unit tests. No downloads or indexing.
## 2026-12-13 — Exercise a reader rebuild against known face positions

- **What changed** — The fictional legacy index generator uses indexer.SCHEMA and supplies expected positions. The separate rebuild_check suite exercises database replacement, changed stamps, detector version changes and deterministic planner output.
- **Why** — A migrated decision must be accounted for even after a crash, crop or detection reorder. A missing placement is safer than a wrong one.
- **Requested by the owner.** Codex on macOS.
- **Checks** — The legacy fixture test passed on main. In an isolated checkout combining #41 and #42, python -m unittest recognition.rebuild_check recognition.test_old_index recognition.test_interface2 passed all six tests, including zero wrong placements. Run the explicit rebuild suite with both dependencies present. No real photos.
- **Deployment** — Pending review.
## 2026-12-13 — Keep short People rounds separate from all possible matches

- **What changed** — Interface 2 keeps library questions beyond the first event and period. Missing names take priority. A parent confirmation can retrieve nearby faces from that event for review only. The setup helper suggests examples on separate occasions when references are sparse, rotates across people, offers up to ten cards per round and pauses after three. Two extra rounds require an explicit choice.
- **Why** — A library without face positions needs a few starting examples. Limiting the review screen should not discard later candidates or spend all the questions on existing tags.
- **Requested by the owner.** Codex on macOS.
- **Checks** — All 44 recognition tests on this branch, 220 service tests and 43 JavaScript tests passed. A separate integration with the interface-2 branches checked planning, vetoes, undo and the round limits on fictional data. The reader orientation test used an installed OpenCV environment. These tests do not establish recognition accuracy.
- **Deployment** — Pending review. The planner needs #42. The album service still needs to call the setup helper. Automatic naming stays off.
## 2026-12-13 — Compare withheld suggestions and saved face placements privately

- **What changed** — The recognition parity tool separates placement from a second replay with all answers withheld. It counts workload, veto repeats, missing placements, offers, and checked sure errors by face and independent block. The caller supplies the corresponding blinded baseline.
- **Why** — A small queue could simply mean previous answers were lost. Compare old and new rankings with explicit coverage denominators before choosing a cutover.
- **Requested by the owner.** Codex on macOS.
- **Checks** — Two synthetic tests passed, including incomplete accounting and confidence limits. With #41, #42, #46 and #47 together, sixteen worker tests and a synthetic end-to-end replay passed. Real accuracy and the previous ranker adapter require an authorized private run.
- **Deployment** — Pending review.
## 2026-12-13 — Screen captures and more selective document checks

- **What changed** — The upload reader checks screenshot metadata and phone interface cues. The optional local worker checks visual document and screen cues separately from private content. The document check uses independent fields, OCR confidence and line layout. Both kinds share one review category in English and Ukrainian. A private hold takes priority.
- **Why** — A phone wallpaper can contain a family face. Ordinary photos with fragmented text or a repeated keyword should not fill the document queue.
- **Requested by the owner.** Codex on macOS.
- **Checks** — Synthetic document fields, OCR noise, native and resized screenshots, an ordinary tall image, explicit release and overlapping holds. Historical keep and set-aside actions are imperfect labels. No precision guarantee.
- **Deployment** — Deployed for testing from `6575546` after [all twelve checks passed](https://github.com/nixvvk/OurDays/actions/runs/49170699264). Both languages, blocked anonymous access, worker recovery and a disposable import verified. No merge requested.

## 2026-12-13 — Private import checks and exact duplicates

- **What changed** — Optional offline screening for uploads, administrator-only previews and single-photo release. Sort imports separates private holds, documents and missing details, and counts exact duplicates. In screened imports, eligible near matches go straight into events and can join Similar photos after a saved grouping pass. Existing album proposals leave visibility unchanged. See [the import guide](IMPORT.md).
- **Why** — Keep sensitive uploads out of the family album while avoiding two separate decisions about the same series.
- **Requested by the owner.** Codex on macOS.
- **Checks** — Synthetic private holds, unavailable models, public and bulk release blocks, explicit release, mixed imports, replays, saved series decisions and responsive English and Ukrainian controls. No model accuracy guarantee.
- **Deployment** — Deployed for testing from `79701fc` on 13 December 2026 after [twelve checks passed](https://github.com/nixvvk/OurDays/actions/runs/49168952156). Verified managed backups, the offline runtime and private queues. Corrected read permissions on six new static assets and verified both language versions over HTTPS.

## 2026-12-13 — Prevent bulk import review from blocking the album

- **What changed** — In `hosting/uploads.py`, publication reads trip rules and checks for previously deleted photos on the same connection as the batch write. A missing settings table still uses the configured defaults. A database error now stops publication.
- **Why** — While adding many photos, SQLite can take an exclusive lock before the last item. Opening a separate reader then made the batch wait for itself and stalled unrelated requests.
- **Requested by the owner.** Codex on macOS.
- **Checks** — Reproduced the lock on fictional data. Tested a small SQLite cache, invalid selections, rollback, undo and uncommitted settings and removal records. A separate local exercise added and undid 96 items twice while polling favourites. No live photos submitted.
- **Deployment** — Deployed for testing from `bdf0485` on 13 December 2026 after [all twelve platform checks passed](https://github.com/nixvvk/OurDays/actions/runs/49162013120). Verified backups, upload readiness and the read-only review page. Repeated the bulk save and undo exercise on a disposable album using the installed service code.

## 2026-12-13 — Optional birthdays for private face review

- **What changed** — Admin → Family accepts a birth year or full date. The service and optional review worker exclude suggestions on earlier photos using their capture dates. Dates stay in a private table, outside public settings. No retroactive tag changes or automatic naming.
- **Why** — Children in a family can look alike at the same age. A known birth date rules out some impossible guesses without asking the family to sort them out.
- **Requested by the owner.** Codex on macOS.
- **Checks** — Synthetic service and worker tests for partial dates, the day itself, stale suggestions, privacy and existing decisions. Tested save, reload, invalid dates and clearing the field in English and Ukrainian in Chrome. No real birthdays entered or recognition accuracy measured.
- **Deployment** — Deployed for testing from `d182176` on 13 December 2026 after [all twelve platform checks passed](https://github.com/nixvvk/OurDays/actions/runs/49159615168). Verified the backups, service health, protected access, empty date fields, unchanged review totals and absence of birthdays from viewer settings.

## 2026-12-13 — Confirmation dialogs for album administration

- **What changed** — Both admin pages now share one confirmation dialog in `dist/admin.html`, `admin.js` and `admin.css`. It uses the current section's icon, a named action and a separate treatment for destructive choices. Photo previews and the administrator password check stay inside the dialog.
- **Why** — Browser prompts looked different on each device. The new dialogs show the consequences and keep Cancel and the action visible on short screens.
- **Requested by the owner.** Codex on macOS.
- **Checks** — Service and JavaScript tests, and synthetic browser checks in both languages for keyboard cancellation, previews, restoring a photo and narrow or landscape viewports. No live decisions made.
- **Deployment** — Deployed for testing with the birthday fields in `d182176` on 13 December 2026. [All twelve dialog checks passed](https://github.com/nixvvk/OurDays/actions/runs/49159026399). Verified the dialog markup, styles and scripts over HTTPS in both languages.

## 2026-12-13 — Mix questions and random face checks

- **What changed** — An optional offline worker in `recognition/prepare_checks.py` prepares one fixed draw. The service in `hosting/shared_edits.py` and both admin pages offer up to four rounds of ten. Only explicit choices change names. The report separates random checks by person. Automatic naming stays off.
- **Why** — Short rounds help a family resolve disagreements and spot overconfident matches without reviewing every suggestion.
- **Requested by the owner.** Codex on macOS.
- **Checks** — Fictional vectors, an end-to-end four-round exercise with the interface 2 worker and both languages in headless Chrome. Tests cover access control, undo, changed photos, training exclusions and separate counts. No accuracy claim or automatic naming policy.
- **Deployment** — Deployed for testing from `cc289c2` on 13 December 2026 after [all twelve platform checks passed](https://github.com/nixvvk/OurDays/actions/runs/49156047946). Verified backups, HTTPS, protected access, both admin pages and a new draw with no answers. Existing choices stayed unchanged. The optional worker uses the combined planner and scheduler described in `recognition/README.md`.

## 2026-12-13 — Refresh TV people and years after album edits

- **What changed** — The TV view reloads settings, aliases, years, edits and the selected year on Refresh and on resume. It drops stale requests and preserves valid filters. Updated the setup, agent and Samsung guides and the browser exercise.
- **Why** — A TV can stay open while someone adds a person or reviews photos. Old controls and cached years could hide those changes.
- **Requested by the owner.** Codex on macOS.
- **Checks** — The synthetic headless browser exercise covers a new person, refreshed tags, a renamed event, resuming with a filter, Trips, exact pairs and playback. Album JavaScript, launcher, staging and all 220 service tests passed. Physical playback was not tested.
- **Deployment** — Deployed for testing from `aa3fd1a` on 13 December 2026 after all twelve platform checks passed. Verified backup, unchanged service code, HTTPS health, hosted remote navigation, refresh and recently added filters across all years. The browser test blocked image requests and did not launch the physical TV.

## 2026-12-13 — GitHub runs the recognition tests

- **What changed** — `.github/workflows/album.yml` has a second job, on Windows, Mac and Linux with Python 3.13. It installs what `recognition/README.md` tells a family to install (the album's own packages plus NumPy and OpenCV) and runs every test in `recognition/`. A failed test fails the check, and so does a skipped one. No model file is needed or downloaded.
- **Why** — These tests skip themselves when NumPy or OpenCV is missing, and the album's own job installs neither on purpose. Until now they ran only where someone had the extra packages, and a plain run anywhere else reported success with nothing tested.
- **Requested by the owner.** Claude built it.
- **Checks** — The new step was run as written in two places. Without NumPy it fails and lists the nine skipped test files. With NumPy 2.5 and OpenCV 5.1 on Linux (Python 3.12) all 36 tests pass under the strict text-encoding settings. Not checked before the pull request: Windows, Mac and Python 3.13. The job's first run on GitHub is that check.
- **Deployment** — Nothing to deploy. No album code changed.

## 2026-12-13 — Organize the admin tools around five family tasks

- **What changed** — Both admin pages now lead with imports, series, people, event covers and finding a relative. The service in `hosting/shared_edits.py` compares unresolved imports against current visible fingerprints, keeps suspected documents out of bulk stacking, counts series rounds, learns cover preferences from explicit votes and keeps individual face rounds separate. See `hosting/README.md`.
- **Why** — A private upload can resemble a photo already in the album. Families need a comparison before sharing, a clear place to stop reviewing and a way to teach the album about someone new.
- **Requested by the owner.** Codex built and tested the change on macOS with fictional albums.
- **Checks** — Service tests cover protected access, hidden photos, stale choices, round boundaries, duplicates, document holds, cover ranking and undo. Browser checks cover both languages, mobile widths, category filters, adding a person and reviewing their matches. Household accuracy and physical device usability remain unmeasured.
- **Deployment** — Deployed for testing from `181db1d` on 13 December 2026 after all nine platform checks passed. Verified rollback and database backups, HTTPS pages in both languages and administrator access controls. Verified import comparisons, recurring groups, cover options and preserved decisions with read-only checks.

## 2026-12-13 — Guide People setup in short rounds

- **What changed** — `hosting/shared_edits.py` uses existing decisions and ranks suggestions across people, events and years. Shared progress is separate from the complete review queue. Both `dist/admin*` pages offer up to ten decisions per round, a summary, an early stopping point and at most two optional rounds after the first three. See `recognition/README.md`.
- **Why** — Parents should be able to teach the album from a small selection of useful examples and stop. A large archive of possible matches should not become an onboarding checklist.
- **Requested by the owner.** Codex built and tested this on macOS with a fictional album.
- **Checks** — Exercised eligibility, event diversity, the stopping rules, stale tabs, undo, partial groups, returning to the full queue and both languages at phone and desktop widths. No automatic names were enabled. The workload limits do not establish recognition accuracy.
- **Deployment** — Deployed for testing from `833c63b` on 13 December 2026 after all nine platform checks passed. Verified backups, service health, both languages, protected access, saved decisions and guided selection without making a decision.

## 2026-12-13 — Rule out a suggested name for an entire group

- **What changed** — Both People review pages in `dist/admin*` let a parent reject the suggested name before or after clearing all checks. The group goes to Later. The service in `hosting/shared_edits.py` remembers which name was ruled out for each face. Undo restores the previous state. See `recognition/README.md`.
- **Why** — Sometimes a whole suggestion is wrong. The faces might belong to another relative. Clearing all checks used to leave the parent without a way to answer.
- **Requested by the owner.** Codex built and tested the change on macOS using a fictional album.
- **Checks** — Service and browser tests cover empty and partial selections, a changed dropdown, name filters, a learned suggestion, a new identification, undo and stale pages. Both languages were tested at phone and desktop widths. No real group was decided.
- **Deployment** — Deployed for testing from `1929041` on 13 December 2026 after all nine platform checks passed. Verified backups, service health, both languages, protected People access and unchanged counts for photos, events and existing decisions.

## 2026-12-13 — Guide families through album administration

- **What changed** — The English and Ukrainian pages in `dist/admin*` now open with album totals, a recommended next step and a checklist. Each tool has its own view. New family members start with a name and get a suggested import code. See `locales/uk-admin.tsv` and `test_locales.cjs` for translations and checks.
- **Why** — Families need to know what to do first and what can wait. Privacy and waiting uploads take priority. Confirming faces is optional. Opening the overview never loads review images.
- **Requested by the owner.** Codex built and tested the interface on macOS with a fictional album.
- **Checks** — Service and JavaScript tests passed. Browser checks included both languages, narrow and wide layouts, setup, navigation, sign-out, grouped review and undo. Physical phones and tablets were not tested.
- **Deployment** — Deployed for testing from `5e65570` on 13 December 2026 after all nine platform checks passed. Verified both admin pages and their assets over HTTPS, the sign-in gate, the rollback snapshot and unchanged album totals. No change to the service.

## 2026-12-13 — Compact scenes before asking for review

- **What changed** — The service can compare existing stacks and new frames in the same scene, choose distinct covers and queue doubtful groups. Admin pages in both languages run the next pass after a round of answers. See [Series.md](Series.md) for what the model learns and what undo restores.
- **Why** — A long burst can leave many near-identical covers in an album. Families should spend their time on close calls.
- **Requested by the owner.** Codex built and tested the change on macOS.
- **Checks** — Fictional multi-year cases cover feedback, protected choices, stale plans, old stack restoration and pose differences. Both admin languages were exercised in a browser. Long-term agreement across households is unmeasured.
- **Deployment** — Deployed for testing from `5e3f129` on 13 December 2026. A full pass preserved photo and event totals and past decisions. The rollback snapshot was verified without rolling back.

## 2026-12-13 — Review waiting uploads in groups

- **What changed** — The English and Ukrainian admin pages let a parent select photos, mark people across the selection, change individual labels and add or set aside a batch. A separate confirmation can set aside the waiting list across pages. Both paths support undo.
- **Why** — Sorting large imports one photo at a time repeats the same work. The service rechecks the selection and commits the step together so an error cannot publish half of it.
- **Requested by the owner.** Codex built and tested the change on macOS with fictional examples.
- **Checks** — Service and JavaScript tests passed. Browser checks covered both languages, mobile and desktop widths, individual exceptions, cancelling, adding, setting aside and undo. No household selections were tested.
- **Deployment** — Deployed for testing on 13 December 2026.

## 2026-12-13 — Confirm people in groups on the admin page

- **What changed** — Optional local indexing in `recognition/`, signed-in English and Ukrainian review in `dist/admin*` and an additive tag overlay in `hosting/`. Parents can select part of a group, confirm or change a name, set it aside or undo the decision. Permanent deletion clears the corresponding face records and choices.
- **Why** — A parent should be able to teach the album from several similar shots in one step. The service uses confirmations and rejections on subsequent suggestions and never publishes an inferred name.
- **Requested by the owner.** Codex built and tested the change on macOS with fictional examples.
- **Checks** — The service, JavaScript and optional recognition tests passed. Browser checks covered both languages, mobile and desktop layouts, the full picture, partial decisions, learning and undo. Windows indexing and a household's own decisions still need verification.
- **Deployment** — Deployed for testing on 13 December 2026. Indexing is opt-in. No images, weights or private data ship with the code.
## 2026-12-13 — Try recognition with stand-in faces from the demo

- **What changed** — Add an opt-in geometry export to the fictional demo and run the same planner using deterministic artificial readings.
- **Why** — Keep the recognition engine independent of the web service and easy to check on fictional inputs.
- **Requested by the owner.** Codex tested the optional suite on macOS. End-to-end service integration is still pending.
- **Deployment** — None. This change is for standalone use.

## 2026-12-13 — Plan bounded face review cards and unknown groups

- **What changed** — Add deterministic, file-based suggestions and an unnamed-photo classification test. Automatic naming remains off.
- **Why** — Keep the recognition engine independent of the web service and easy to check on fictional inputs.
- **Requested by the owner.** Codex tested the optional suite on macOS. End-to-end service integration is still pending.
- **Deployment** — None. This change is for standalone use.

## 2026-12-13 — Resolve face evidence with parent answers first

- **What changed** — Resolve conflicts conservatively, exclude anomalous examples and keep inside-photo matching experimental.
- **Why** — Keep the recognition engine independent of the web service and easy to check on fictional inputs.
- **Requested by the owner.** Codex tested the optional suite on macOS. End-to-end service integration is still pending.
- **Deployment** — None. This change is for standalone use.

## 2026-12-13 — Read visible faces in an isolated worker

- **What changed** — Add an incremental, offline image reader with checksum checks, numeric progress and explicit pruning of an authoritative snapshot.
## 2026-12-13 — Verify pinned OpenCV models before local setup

- **What changed** — Provide a separate model verification command with opt-in fetching and tests using fake responses.
- **Why** — Keep the recognition engine independent of the web service and easy to check on fictional inputs.
- **Requested by the owner.** Codex tested the optional suite on macOS. End-to-end service integration is still pending.
- **Deployment** — None. This change is for standalone use.

## 2026-12-13 — Report independent occasions in recognition checks

- **What changed** — The offline benchmark reports block support by partition and outcome and checks cutoffs through 0.80. Its README clarifies the scope of CI.
- **Why** — Repeated frames can make an estimate look better supported than it is.
- **Requested by the owner.** Codex tested the optional suite on macOS with artificial data. No new accuracy claims.
- **Deployment** — Not applicable. This is a measurement tool.

## 2026-12-13 — Measure face matching offline

- **What changed** — `recognition/` adds an optional local OpenCV adapter, a matcher, an event-based benchmark and tools for an independent audit. It has no connection to the service.
- **Why** — Families need to know how often a suggestion could be wrong and how many cases need review. Similar frames from the same occasion can otherwise make test results look too good.
- **Requested by the owner.** Codex developed the experiment on a Mac.
- **Checks** — Artificial vectors and images exercise the split, scoring, abstention, review conflicts, model checks and audit. The existing album tests passed. No accuracy claim or test of automatic publication.
- **Deployment** — None. No service changes, model files or family data are included.
## 2026-12-13 — Share the orientation table between Swift and the album

- **What changed** — A single marker table checks all eight EXIF orientations. The Mac distinguishes raw pixel coordinates from the already upright, lower-left origin used by Photos.
- **Why** — The Mac and album need the same geometry and picture matching conventions before enabling a new import contract.
- **Requested by the owner.** Codex tested on macOS with fictional inputs.
- **Checks** — Swift ImportChecks and the Python marker and fingerprint tests passed. Real adjusted assets remain excluded.
- **Deployment** — None. No change to network payloads.

## 2026-12-13 — Compare upright RGB fingerprints across Mac and album

- **What changed** — Add the same size, pixel digest, luminance hash and colour grid in Swift as the album uses for match candidates. The shared table covers tiny, portrait and landscape pixel buffers.
- **Why** — The Mac and album need the same geometry and picture matching conventions before enabling a new import contract.
- **Requested by the owner.** Codex tested on macOS with fictional inputs.
- **Checks** — Swift checks cover eleven artificial samples and both axis orders. The server test selects the expected fingerprint for its installed Pillow version. Real decoder differences and the link API still need integration checks.
- **Deployment** — None. No change to network payloads.

## 2026-12-13 — Browse trips and filter people on TV

- **What changed** — The TV page in `dist/tv.html`, `tv.js` and `tv.css` has a Trips view, an All years option and photo filters using the album's family labels. Choose any selected person or only the selected people together. The same selection controls covers, stacks, counts, slideshows and Surprise me.
- **Why** — Families can find a trip without knowing the year or watch just the people they choose from the sofa.
- **Requested by the owner.** Codex tested on a Mac with a fictional album.
- **Checks** — The TV unit tests exercise hidden photos, tags, alternate frames and exact matches. The browser check covers both views, year changes, an empty result, resuming after Back and filtered playback.
- **Deployment** — Deployed the TV page from `1365f54` on 2026-12-13. On a Samsung TV over HTTPS, simulated remote keys verified Trips, both matching modes, changing years, playback, pause and Back. Returned the app to normal mode. Photo and event totals stayed unchanged.

## 2026-12-13 — Use a household’s HTTPS name on Samsung TVs

- **What changed** — `scripts/stage-tv.py` accepts fully qualified DNS names over HTTPS and explains invalid addresses. HTTP stays limited to private IPv4 addresses and single-label `.local` names. The launcher still uses a single origin for its probe and destination.
- **Why** — The previous staging rule rejected a home server’s trusted HTTPS name, leaving families dependent on a private certificate or plain HTTP.
- **Requested by the owner.** Codex tested the change on macOS and a Samsung TV.
- **Checks** — Five staging tests, ten launcher and TV tests, and a headless browser check passed. The TV loaded the HTTPS album and cover images. Simulated keys opened an event, paused and returned to the years. Physical remote input was not retested.
- **Deployment** — Installed 1.0.3 on one TV and relaunched normally on 2026-12-13.

## 2026-12-13 — An import that stopped and is sent again loses nothing

- **What:** when an import app finishes a batch, a file that repeats one of an earlier import that was never finished takes over the earlier file. This already held for files that had passed the checks. It now also holds for files that were held back as similar or as a possible document (`adopt` in `hosting/uploads.py`). `IMPORT.md` says so, and says that a file's status can change from `duplicate` at finish.
- **Why:** found while reviewing the Windows import app, which remembers an unfinished send only while it is open. With eight made-up photos sent, stopped before finish and sent again, five reached the album. The other three stayed on the parents' "Held at upload" list without the people the app had named and without settling themselves, while the app was told "already in the album" and the album reported them as known, so they were never sent again.
- **Now:** the same run gives what an import that never stopped gives: seven added and one waiting for a parent.
- **Unchanged:** a photo that waits for a parent after a finished import stays where it is; its repeat counts as already in the album.
- **Checked:** a new test sends four photos (one plain, another frame, a re-saved copy, a paper), stops, sends them again and compares with the uninterrupted result; 195 Python and 28 JavaScript tests pass in the strict mode GitHub uses. The eight-photo run was repeated by hand against the real service with tesseract, with and without the interruption.
- **Not checked:** the Windows and Mac apps themselves against this change. An app that keeps a result for each photo and does not read the batch again after finish can record such a photo as placed when it waits for a parent; the counts it shows are right.
- **Known limit:** photos of an unfinished import that are not sent again stay in the service's store, in no event. A held photo whose look-alike was not sent again waits for a parent as "unsure".

## 2026-12-13 — The album on Windows, tests on three systems, and the faults they found

- **What:**
  - GitHub now runs the album's tests on Windows, Mac and Linux, with Python 3.10, 3.13 and 3.15, for every change under `album/`, after installing exactly what `SETUP.md` installs (`.github/workflows/album.yml`). The run is strict: a text read or write that does not name its encoding fails.
  - Every text read and write in the album names UTF-8. On Windows before Python 3.15 the default is the computer's own code page, so the album would not have built its pages there.
  - Backup: the copy of the database was renamed while still open. Windows refuses that, so on Windows every backup failed with "The backup folder could not be read or written". The copy is now checked, closed and only then named (`opened()` in `hosting/shared_edits.py`).
  - Uploads: two threads could pick the same waiting photo; the second found the file gone and marked the photo as failed. One thread now claims a photo.
  - The family file may start with the invisible mark some Windows editors write; a file saved in another encoding gets a message that says how to save it.
  - `home_album.py` asks Windows for the port exclusively (Windows otherwise lets a second program listen on a port in use), and a letter the console cannot show no longer stops a command.
  - Three page texts said the photos and people tags come from Apple Photos. They now say "photo library", in English and Ukrainian.
  - `SETUP.md` has the Windows commands, the Windows network prompt, how far each system has been tried, and how to report a problem without sharing family data. `AGENTS.md` has the three rules that keep the album working on Windows.
  - Tests no longer need tesseract, a Mac font or file permissions; `.gitattributes` keeps line endings the same on every system.
- **Why:** the first families to try the album include one with Windows PCs only. The album had run on a Mac and on one Linux server.
- **Checked:** a run on GitHub with these fixes: 9 of 9 jobs pass, 194 Python and 28 JavaScript tests each (Windows skips two tests, Mac one, Linux none: the Linux machines install tesseract, so the album is tested with it and without it). The packages installed there from nothing: Pillow 13.0.0 and pillow-heif 1.9.0, or Pillow 12.3.0 and pillow-heif 1.8.1 on Python 3.10.
  The run after it failed in one of the nine jobs (Windows, Python 3.10): a test went on before the album's own checker had finished a photo. The tests now wait for it, as an import app does. With the test slowed by 2 ms, 120 of 120 photos were still unchecked at that point before the wait, and none after. The checks on the pull request show the run for the last commit.
  Before the fixes, the same run failed on Windows in the backup tests and, on two systems, in a different test each time because of the upload race. A trial with four threads checking 72 photos: 3 failed before the change, none after.
  In a browser, on a new album for a made-up family: sign-in on the admin page, a held photo added to the album, a backup folder set and a backup run, with no script errors.
  A fresh copy of the branch from GitHub runs all tests.
- **Not checked:** the album started by hand on Windows or Linux: only its tests ran there. The Windows network prompt, tesseract on Windows, and the Windows import app against an album on a Windows PC.

## 2026-12-13 — An album for your own family from one command, and an empty album that says so

- **What:**
  - `home_album.py` starts the album for a family of its own: it builds the pages for the family in `config/family.json`, keeps everything in one folder (`OurDaysAlbum` in the home folder), asks for the first administrator in the terminal, and prints the address other devices at home open. `SETUP.md` is the step-by-step guide. `add-admin NAME` adds an administrator or sets a new password.
  - It listens on the home network and refuses any caller whose address is not a home-network address (this computer, 10.x, 172.16-31.x, 192.168.x, link-local and their IPv6 counterparts). It answers to this computer's address and names and to the names in the family file; other site names are refused as before. With no home network it answers this computer only.
  - The family file's `server` section is not used for the address: this computer's own address is written into the copy the album keeps (`family.json` in the album folder, readable by its owner only), so the upload guide and helper carry an address that works.
  - `serve()` in the service takes the address to listen on (`bind`, default `127.0.0.1` as before). `add-admin` and `hash-password` say what to do when there is no terminal and nothing to read, instead of ending in a traceback.
  - It checks that the port is free and that the family file is accepted before it writes anything, so a refused start leaves a running album and its folder as they were. It refuses a folder that holds other files. The summary it prints shows the album's name and members as they are now, admin-page changes included.
  - An album with no photos now says "The album is empty" with a button to the "Add photos" page, in English and Ukrainian. Before, the page kept saying "Gathering memories…" and showed empty filters.
- **Why:** someone outside the first family had no written, tested way to start an album: the only installation was a hand-built home server. Colleagues who try the Mac and Windows apps need an album to send photos to.
- **Checked:** `test_home_album.py` (4 tests: which addresses count as home; a first start for another family, its pages, what is not downloadable, the names it answers to, a photo sent in, an administrator, a name changed on the admin page, a second album refused on the same port without touching the first, and a second start that keeps everything; refusal of callers from outside; messages for a missing or wrong family file and for a folder with other files). By hand on a Mac: a first start in a terminal with a made-up family, including the administrator questions; the album opened from this Mac by address and by name and from a second computer on the same home network; a made-up site name refused; the made-up weekend sent in by the Mac app's own client code (9 photos sent: 8 added and 1 waiting, the same result as on the local album); a stop and a second start that kept the photos and the administrator and asked nothing. In a browser: the empty album on a wide and a phone-sized screen in both languages, the "Places" view, the upload page, the admin sign-in page and the TV view of an empty album; then the album and the TV view with the weekend in.
  An independent run: a fresh assistant that had not seen the project followed `SETUP.md` from the start with a family it made up. Steps 1 to 4 worked at a terminal; it reported 20 rough edges, none a blocker there (wrong Python in hints, no word on languages, the admin link's real name, no restore steps, no retry after a mistyped password and others). The guide and the program were changed for them; two were left as they are: the family-file check counts members from zero, and a language the pages do not have is accepted without a warning.
  A restore rehearsal: the trial album was backed up to a folder, restored into a new folder by copying files as `SETUP.md` says, and started; events, photos as served (every file compared), stacks, the waiting photo and the administrator were identical.
- **Not checked:** Windows; a Linux computer; starting it automatically with the system; the `pip install` line on a computer that has never had the packages (the checks used an existing environment); the Windows app against it; signing in to the admin page of this album in a browser (the same page was tried on the local album).

## 2026-12-13 — A local album to try things on

- **What:** `local_album.py` starts the real album service together with its pages on `127.0.0.1`, with a made-up family and drawn pictures, and prints the address, plus a name and a fresh password for the admin page. Its starting photos go in through the import routes, so the album places them itself: two weeks at home, a trip with one photo taken at home meanwhile, three frames of one moment (a stack) and a paper that waits for a parent. Options: `--empty`, `--family FILE`, `--folder DIR`, `--port`. `fixtures/lantern-bay-family.json` is the family of the drawn weekend in `../demo`.
- **Why:** the Mac app and anyone changing the album need a real album to try against, without a home server and without real photos.
- **Checked:** `test_local_album.py` (2 tests: the starting album, its pages, refusals of paths outside its folder and of other site names, a second start in the same folder, another family, and that building pages for another family leaves this checkout's page sources untouched). In a browser: the album page, an event with its series sign, and the admin page after signing in with the printed test account. The weekend check from the Mac app's open branch ran against it with that branch's real client: two libraries, a private veto, a late addition and repeat runs pass; one drawing is held back as a look-alike, which that check does not allow for yet.
- **Not checked:** nothing further at the time; the pages of an album with no photos were tried with the next entry.

## 2026-12-13 — Show a readable error when the TV cannot reach the album

- **What changed** — The Samsung launcher now loads `tv/launch.css` and `tv/launch.js` from the widget. The staging script sets one destination for its connection check and navigation. The TV guide covers local name resolution and certificate trust.
- **Why** — Tizen blocked the inline styles, leaving the connection error invisible. The TV could not resolve a local name and rejected the private certificate when connecting by IP.
- **Requested by the project owner.** Codex tested the fix on a Mac and a Samsung TV.
- **Checks** — The offline test verifies readable retry instructions. A second browser test opens a fictional album. On the TV, the corrected build displayed the error screen and then loaded the album, year tabs and cover images with a reachable address.
- **Deployment** — Installed 1.0.2 on one TV on 2026-12-13 using an explicitly selected local HTTP address. The owner confirmed the album opened and the physical remote worked after a normal relaunch. No changes to the server or other devices.

## 2026-12-12 — Connect a Samsung TV and build a private launcher

- **What changed** — `tv/README.md` covers the on-screen keypad, the two IP addresses, a full restart and reconnecting an idle development bridge. `scripts/stage-tv.py` puts the selected server address in an ignored build folder. `tv/launch.js` checks reachability and supports retry and Back.
- **Why** — Families can build a launcher without putting their home address in tracked source files. The TV can show Develop Mode before the Mac can connect.
- **Requested by the project owner.** Codex tested the build on a Mac with the owner at the TV.
- **Checks** — The desktop tests used a fictional album. The Tizen web build succeeded and Smart Development Bridge connected to a TV running Tizen 10.0. Transferring a package whose filename contained a space worked, but installation failed. Copying the signed package to a name without spaces fixed installation.
- **Deployment** — Installed and launched on one TV on 2026-12-12. On-screen playback still needs confirmation.

## 2026-12-12 — The album takes photos from an import app and places them by itself

- **What:** the album's side of import contract 2, which the Mac app in this repository speaks (`IMPORT.md`).
  - New routes: `GET /api/import/info` (album name and members), `POST /api/import/known` (which photos of a library the album already received), `POST /api/import/batches`, `POST /api/import/batches/<id>/finish`.
  - A file may come with what the sender's library says about it (`X-Source-Id`, `X-Source-Rev`, `X-Taken-At`, `X-Location`). Time and place fill only what the file itself lacks.
  - At finish the album puts every photo that passed the checks into an event by itself (`UploadStore.auto_groups`): home photos into the week group of that home, away photos into the trip of their days or a new one, photos without a place by who is in them. Home photos never go into a trip.
  - Plain repeats settle themselves (`Admin.import_settle`): a copy of a picture the album has is set aside, another frame of a moment the album shows goes behind that photo. Each is a step a parent can take back. Documents and unsure look-alikes wait on "Held at upload", now with the people the app named.
  - A member may be marked `"kind": "pet"` in the family settings; a photo may be sent for a pet without naming a person.
  - `homes-set` also stores `grouping.bridgeKm` and `grouping.weeklyHomeGroups`, which the placing uses.
  - In a batch an app opened, files are listed by the app's own ids. The upload page does not list such batches.
- **Why:** importing has to be one step for a person: pick the people, press a button. Until now every upload needed someone to propose events and confirm them.
- **Checked:** `test_import.py` (15 tests: placing at home, on a trip, next to a trip, without a place, without homes; counts that always add up; repeats, documents, unreadable and undated files; finishing twice; what is known before and after; pets; refusals). All other tests still pass. The Mac app's real client (`Sources/AlbumCore`, built unchanged) imported nine made-up pictures into this service over the network three times: first run 8 added and 1 unreadable, second run sent only the failed one again, a freshly set-up app got "already in the album" for all 8.
- **Not checked:** speed on an album of tens of thousands of photos; the app's screens (only its client library was run).
- **Limits:** a new trip is named after the country unless the album already knows a place nearby. A capture time sent in UTC is stored as that UTC clock time; apps should send local time with its offset. An edited photo arrives as a second picture. A member's `kind` cannot be changed on the admin page yet, and the admin page does not yet show the named people on held cards.

## 2026-12-12 — The album's code moved into this repository

- **What:** the service (`hosting/`), the pages (`dist/`, `locales/`), the family settings (`config/`), the page build, the regrouping scripts, the skills and the tests were copied from the private repository where the album was built for its first family, without its history. The Samsung TV wrapper is in `../tv/`.
- **Changed on the way:**
  - the first family's names, home cities, trips and server address were replaced by a made-up family of five with two homes (`config/family.example.json`); code, pages and tests use it when `config/family.json` does not exist;
  - the guides served by the site (`dist/upload-guide.txt`, `dist/https-guide.txt`) are written for any family; the build fills in the album's address and members;
  - `locales/album.tsv` keeps country names, months and the words the service writes; a family's own places and titles go into `config/album.tsv`, which git ignores;
  - the upload helper's batch title is "Photo archive · batch N";
  - `plan_regroup.py` writes its plans into `data/`, which git ignores.
- **Left in the private repository:** the pipeline that built the first archive on a Mac, the first family's records and notes, and the server set-up scripts written for that one server (HTTPS, deploy).
- **Why:** to share the album with other families from clean code that names no family.
- **Checked:** all tests pass in this folder (28 JavaScript, 173 Python); a search of every file for the first family's names, places, addresses and accounts finds nothing.
- **Not done:** no install route for a new family yet; an album cannot start empty yet; the pages have not been built and opened from this copy.
