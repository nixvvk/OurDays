# Family settings

`family.json` describes the family this album belongs to. Git ignores it, together with `album.tsv` (the family's own place names and titles in Ukrainian, same format as `locales/album.tsv`). Until `family.json` exists, the code and the tests use `family.example.json`, a made-up family. Code reads it through `album_config.py`; nothing else in the project should name a family member, a home city or the server.

To set up an album for another family, copy `family.example.json` to `family.json` and edit it. Check it from `album/` with the setup environment's Python and the explicit file path (`.venv\Scripts\python` on Windows):

```bash
.venv/bin/python album_config.py config/family.json
```

Passing the file path prevents `album_config.py` from falling back to `family.example.json` if `config/family.json` is missing.

## Fields

| Field | Meaning |
|---|---|
| `site.languages` | Languages the site offers, two-letter codes. |
| `site.sourceLanguage` | The language titles and names are stored in. Must be one of `languages`. |
| `site.title`, `site.caption` | Album name and the line under it, per language. The source language is required; the others fall back to it. |
| `site.uploadNote` | Optional line shown on the upload page next to the people tags, per language. Useful when two family members share a name. |
| `site.design` | Optional: `"light"`, `"dark"`, or `"christmas"`. Also editable on the admin page under **Settings → Album settings**. |
| `site.festive` | Older switch: `true` shows the Christmas decoration when `site.design` is omitted. |
| `members[].id` | Short permanent id in small latin letters. Do not change it once photos are uploaded. |
| `members[].name` | Display name per language. Photos store the source-language name, so changing that one needs a data migration. |
| `members[].aliases` | Every name this person has in the family's photo libraries (People cards). Matching ignores case. An alias can belong to one person only. |
| `members[].born` | Optional birth date kept in the file for reference. Nothing in the code reads it; birthdays used by People review are entered on the admin page. |
| `members[].group` | Optional display group. People use `family` (default), `relatives` or `friends`. A pet always uses `pets`. The order within each group follows this list. |
| `members[].kind` | Optional: `"pet"` for the family's dog or cat. Left out, the member is a person. Import apps are told which is which (`IMPORT.md`). |
| `homes[]` | Where the family lived and when: `id` (short, small latin letters), `name` (used in titles), `place` (place label), `lat`/`lon` of the city, `from`/`until` dates or `null` for open-ended. Periods must not overlap. Photos taken near home are grouped by week; farther away they form trips. |
| `grouping.awayKm` | Distance from home beyond which photos count as a trip, from 1 to 2000 km. Default 60. Saved administrator rules survive restart. The explicit homes-set command replaces them and retires the last grouping Undo. |
| `grouping.bridgeKm` | Two trip days with one empty day between them join when they are closer than this. Default 300. |
| `grouping.coastKm` | A photo just off a country outline (coasts) still gets that country within this distance. Default 25. |
| `grouping.weeklyHomeGroups` | `true` groups home photos by week. `false` gives every day at home its own event when an app imports photos. |
| `server.url`, `server.host` | Where the album runs, for the scripts on a computer: the address to call and the host name the web server expects. |
| `server.otherHosts` | Other names the same server answers to. The upload helper refuses any address that is not one of these. |
| `server.ssh` | Optional ssh name of the server, used by the read-only drift check. |

## Privacy

Homes are never sent to browsers. The album service needs them for one rule (photos taken at home stay out of trips), so it keeps its own copy in its database, stored once with `shared_edits.py homes-set` (see `hosting/README.md`) and again whenever `homes`, `grouping.awayKm`, `grouping.bridgeKm` or `grouping.weeklyHomeGroups` change here. That copy is not part of any answer the service gives. Pages get only `Config.public()` (site texts and members). The file the site build writes for the service, `/family-settings.json`, adds the coast tolerance and the names the server answers to, which anyone opening the album already knows. Keep your own `family.json` and `album.tsv` private.
