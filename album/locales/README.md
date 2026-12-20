# Translations

The album and upload pages are written in English (`dist/index.html`, `dist/app.js`, `dist/upload.html`, `dist/upload.js`). `python3 build_locales.py` writes their Ukrainian copies (`dist/uk.html`, `dist/app.uk.js`, `dist/upload-uk.html`, `dist/upload.uk.js`). Edit the English sources or `uk.tsv`, run the command, and commit both.

| File | What it is |
|---|---|
| `uk.tsv` | English interface text of the album and upload pages and its Ukrainian translation, one pair per line, separated by a tab. The build stops on a duplicate and reports pairs no page uses. |
| `uk-admin.tsv` | The same for the admin page (`dist/admin.html`, `dist/admin.js` → `admin-uk.html`, `admin.uk.js`). It is a separate list so a short admin word cannot change the album pages. |
| `messages.tsv` | Every message the service can answer with (English) and its Ukrainian wording; `{}` stands for a value such as a number or a name. Published as `AlbumMessages` in `dist/locale-data.js`; Ukrainian pages look messages up there. A test fails when the service has a message that is not listed. |
| `album.tsv` | English album text (place and country names, months, words the service writes into titles) and its Ukrainian wording. Published as `AlbumEnglish`; Ukrainian pages translate stored English text with it, whole words only. A month has a third column: its form after a day number. Add a line here when a place any family may meet should read in Ukrainian; one family's own places and titles go into `config/album.tsv`, which git ignores and the build reads after this file. |
| `occasion-names.json` | Words in English and Ukrainian that name New Year, Christmas and birthdays in an event title. [Highlights](../hosting/highlights.py) take such events whole for those occasions, even outside the dates. |

## Event suggestions

`event-names.json` contains paired English and Ukrainian templates used by [the service](../hosting/event_names.py). Each pattern has an ordered list of alternatives. Keep indices stable when adding another wording. A stored recipe contains the pattern, wording index and only the paired public words it uses. Do not put home coordinates, face counts, dates of birth or family configuration here. A place or a name in Ukrainian stays in its supplied form.

The service input uses a verified home or away classification. Unknown location does not authorize either. A weekend includes Saturday and Sunday. A two-week title needs precisely fourteen days. A rare visitor appears in at most one tenth of at least ten previous home events and a majority of the current photos. A person always needs three confirmed photos and at least one fifth of the event. Birthday suggestions require explicit opt-in and a full matching date. The calendar deliberately covers a small set of countries. Other calendars can add family dates. The first implementation accepts a prepared snapshot only.

## How the Ukrainian copy is made

The build replaces English text only where a page holds text for people: between tags and in `aria-label`, `placeholder`, `title` and `alt` attributes, and inside strings in the scripts. A word that is part of code is left alone: inside a class name, an id, an address or a data attribute, or a string that is nothing but one lowercase word (a key such as `'event'`).

When you add interface text, write it so it cannot be mistaken for code: a phrase, or a word starting with a capital letter. The tests check that the Ukrainian copies are up to date and that every pair in `uk.tsv` is used.
