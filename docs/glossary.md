---
title: Glossary
summary: The words this documentation, the code and the pages use, with one meaning each.
type: overview
audience: [family, developer, agent]
sources: [album/hosting/shared_edits.py, album/hosting/uploads.py, album/IMPORT.md]
verified: f4e97d8
---

# Glossary

One word, one meaning. Use these words in code, pages and pull requests.

| Word | Meaning |
| --- | --- |
| Administrator | A person with a name and password for the admin page. In the pages: "parent" |
| Album service | The Python program that stores photos and answers pages and apps |
| Alternate | A photo in a stack that is not the one shown. It stays reachable |
| Archive (first archive) | Photos that were in the album before uploads existed, read from catalog files or from the database |
| Batch | One import or one browser upload: a set of files published together |
| Catalog | The JSON list of years, events and photos that pages read |
| Category | A filter group an event belongs to on the album page |
| Contract 2 | The agreement between import apps and the album, in [album/IMPORT.md](../album/IMPORT.md) |
| Cover | The photo shown for an event or for a stack |
| Edit | A change a person made to an event, stored apart from the photos |
| Event | A group of photos with a title, dates and a place |
| Fingerprint | A few numbers that describe how a picture looks, used to find copies and similar photos. It cannot identify a person |
| Held | Received but waiting for a parent's decision. Not visible in the album or on the TV |
| Hidden | Removed from the album by a person, can be restored |
| Home place | A place where the family lives. Photos there are home events, not trips |
| Import | Sending photos with an app |
| Keep out | A rule in an import app: a photo with this person is never sent |
| Library | A sender's photo collection, known to the album by an ID, not by its name |
| Member | A person or pet of the family, defined in the settings |
| Original | The file exactly as it was received |
| People recognition | The optional worker that suggests who is in a photo |
| Privacy check | The optional worker that flags pictures that may not belong in an album |
| Receipt | The album's record that it received a given photo from a given library |
| Revision | The edit date of a photo in its library. A new revision counts as a new version of the photo |
| Series | Photos of nearly the same moment, found by the album |
| Stack | A series folded behind one shown photo |
| Trip | An event away from the home places |
| Undo | Taking back one recorded step. Offered next to the step it belongs to |
| Visible | What the album pages and the TV may show: not held, not hidden, not in a removed event |
