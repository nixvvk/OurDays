"""The hearts alone (hosting/favourites.py): no server, no sign-in and no photo files. test_admin_pages.py asks for them as a
page does."""
import sqlite3
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest

from hosting import favourites


class FavouritesTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        store = SimpleNamespace(connect=lambda: sqlite3.connect(Path(tmp.name) / 'album.sqlite3'))
        self.album, self.looks, self.version = {}, 0, 1
        for number, extra in enumerate(({}, {}, {'media': 'video'})):
            self.album[f'p{number}'] = ({'start': f'201{number}-05-01'}, {'id': f'p{number}', **extra}, False)
        self.connect = store.connect
        self.hearts = favourites.Favourites(store, self.look, lambda: str(self.version))
        db = store.connect()
        with db:
            favourites.create_table(db)
        db.close()

    def look(self):
        self.looks += 1
        return self.album

    def hide(self, photo, hidden):
        self.album[photo] = (*self.album[photo][:2], hidden)
        self.version += 1

    def test_a_hidden_photo_keeps_its_heart_but_does_not_show_it(self):
        self.hearts.change({'photo': 'p0', 'on': True})
        self.hide('p0', True)
        self.assertEqual(self.hearts.listed(), {'photos': {}})
        with self.assertRaises(LookupError):
            self.hearts.change({'photo': 'p0', 'on': True})
        self.hide('p0', False)
        self.assertEqual(self.hearts.listed(), {'photos': {'p0': '2010'}})

    def test_a_video_is_named_as_one(self):
        self.hearts.change({'photo': 'p1', 'on': True})
        self.assertEqual(self.hearts.change({'photo': 'p2', 'on': True}),
                         {'photo': 'p2', 'on': True, 'photos': {'p1': '2011', 'p2': '2012'}, 'videos': ['p2']})

    def test_the_album_is_read_again_only_after_a_change(self):
        self.hearts.change({'photo': 'p1', 'on': True})
        before = self.looks
        self.hearts.listed()
        self.hearts.years()
        self.assertEqual(self.looks, before)
        self.version += 1
        self.hearts.listed()
        self.assertEqual(self.looks, before + 1)

    def test_a_photo_deleted_for_good_takes_its_heart_along(self):
        for photo in ('p0', 'p1'):
            self.hearts.change({'photo': photo, 'on': True})
        db = self.connect()
        with db:
            self.hearts.forget(db, [('p0',)])
        db.close()
        self.assertEqual(self.hearts.years(), {'p1': '2011'})


if __name__ == '__main__':
    unittest.main()
