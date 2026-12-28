"""Hearts on photos and videos: one list for the whole family.

One topic of the admin page as its own object. It says what it needs in `__init__`, and gets that instead of the whole
`Admin`: the database, what the album shows, and a mark that changes with it."""
import contextlib
import json

if __package__:
    from . import stills
    from .database import now
else:
    import stills
    from database import now


def create_table(db):
    """Photos the family marked with a heart. One list for the whole family; photo IDs and times only."""
    db.execute('CREATE TABLE IF NOT EXISTS favourites(photo TEXT PRIMARY KEY,at TEXT NOT NULL)')


class Favourites:
    def __init__(self, store, album_index, fingerprint):
        """`album_index()`: {photo id: (event, photo, hidden)}. `fingerprint()`: a text that changes whenever that may change."""
        self.store, self.album_index, self.fingerprint = store, album_index, fingerprint
        self.cache = None

    def years(self):
        """{photo id: year of its event} for the hearts on photos the album shows. A heart on a photo that was hidden or
        whose event was removed is kept but not listed, so it is back when the photo is."""
        with contextlib.closing(self.store.connect()) as db:
            marked = [r[0] for r in db.execute('SELECT photo FROM favourites ORDER BY at')]
        key = json.dumps([marked, self.fingerprint()])
        if not self.cache or self.cache[0] != key:
            index = self.album_index() if marked else {}
            shown = [i for i in marked if i in index and not index[i][2]]
            self.cache = (key, {i: index[i][0]['start'][:4] or 'unknown' for i in shown}, [i for i in shown if not stills.is_still(index[i][1])])
        return self.cache[1]

    def listed(self):
        """What the pages get: the hearts, and which of them are on videos."""
        photos = self.years()
        videos = self.cache[2]
        return {'photos': photos, **({'videos': videos} if videos else {})}

    def change(self, payload):
        """Put a heart on a photo the album shows, or take it off."""
        photo, on = payload.get('photo'), payload.get('on')
        if not isinstance(photo, str) or not 0 < len(photo) <= 200 or not isinstance(on, bool):
            raise ValueError('Invalid photo ID')
        if on:
            found = self.album_index().get(photo)
            if not found or found[2]:
                raise LookupError('Photo not found')
            with contextlib.closing(self.store.connect()) as db, db:
                db.execute('INSERT OR IGNORE INTO favourites VALUES(?,?)', (photo, now()))
        else:
            with contextlib.closing(self.store.connect()) as db, db:
                db.execute('DELETE FROM favourites WHERE photo=?', (photo,))
        return {'photo': photo, 'on': on, **self.listed()}

    def forget(self, db, rows):
        """Inside the transaction that deletes photos for good. `rows`: [(photo id,)]."""
        db.executemany('DELETE FROM favourites WHERE photo=?', rows)
