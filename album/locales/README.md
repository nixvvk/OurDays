# Translations

The album and upload pages are written in English (`dist/index.html`, `dist/app.js`, `dist/upload.html`, `dist/upload.js`). `python3 build_locales.py` writes their Ukrainian copies (`dist/uk.html`, `dist/app.uk.js`, `dist/upload-uk.html`, `dist/upload.uk.js`). Edit the English sources or `uk.tsv`, run the command, and commit both.

| File | What it is |
|---|---|
| `uk.tsv` | English interface text of the album and upload pages and its Ukrainian translation, one pair per line, separated by a tab. The build stops on a duplicate and reports pairs no page uses. |
| `uk-admin.tsv` | The same for the admin page (`dist/admin.html`, `dist/admin.js` → `admin-uk.html`, `admin.uk.js`). It is a separate list so a short admin word cannot change the album pages. |
| `messages.tsv` | Every message the service can answer with (English) and its Ukrainian wording; `{}` stands for a value such as a number or a name. Published as `AlbumMessages` in `dist/locale-data.js`; Ukrainian pages look messages up there. A test fails when the service has a message that is not listed. |
| `album.tsv` | English album text (place and country names, months, words the service writes into titles) and its Ukrainian wording. Published as `AlbumEnglish`; Ukrainian pages translate stored English text with it, whole words only. A month has a third column: its form after a day number. Add a line here when a place any family may meet should read in Ukrainian; one family's own places and titles go into `config/album.tsv`, which git ignores and the build reads after this file. |

## How the Ukrainian copy is made

The build replaces English text only where a page holds text for people: between tags and in `aria-label`, `placeholder`, `title` and `alt` attributes, and inside strings in the scripts. A word that is part of code is left alone: inside a class name, an id, an address or a data attribute, or a string that is nothing but one lowercase word (a key such as `'event'`).

When you add interface text, write it so it cannot be mistaken for code: a phrase, or a word starting with a capital letter. The tests check that the Ukrainian copies are up to date and that every pair in `uk.tsv` is used.
