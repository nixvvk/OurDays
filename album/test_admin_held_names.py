"""Sort imports: a waiting photo shows the names the album suggests, and the album remembers which names were its own."""
import json
import unittest

try:
    from . import test_admin_inbox as inbox
except ImportError:
    import test_admin_inbox as inbox
from hosting.database import opened

Base = next(c for c in vars(inbox).values() if isinstance(c, type) and hasattr(c, 'recognition_fixture'))


class HeldNames(Base):
    def cards(self):
        return {p['id']: p for p in self.request('/api/admin/held')[1]['unsure']}

    def ready(self, **more):
        """One waiting photo whose only face the album takes for Ben. The others wait for a private or document review."""
        live, key, b, c, source, result, install = self.recognition_fixture(**more)
        generation = install()
        self.path = generation.path
        return key[7:], b, c

    def index(self, *statements):
        with opened(self.path) as db:
            for sql, *values in statements:
                db.execute(sql, values)
            db.commit()

    def more_faces(self, *proposals):
        """Further faces in the same photo, each with (member, strength) or None."""
        with opened(self.path) as db:
            names = [d[0] for d in db.execute('SELECT * FROM face').description]
            row = dict(zip(names, db.execute('SELECT * FROM face').fetchone()))
            ids = [row['id']+n+1 for n in range(len(proposals))]
            for ident, proposal in zip(ids, proposals):
                db.execute(f"INSERT INTO face({','.join(names)}) VALUES({','.join('?'*len(names))})",
                           list({**row, 'id': ident}.values()))
                if proposal:
                    db.execute('INSERT INTO proposal VALUES(?,?,?)', (ident, *proposal))
            db.commit()
        return [row['id'], *ids]

    def store(self, *statements):
        with opened(self.server.admin.store.db) as db:
            for sql, *values in statements:
                db.execute(sql, values)
            db.commit()

    def test_only_a_photo_that_was_read_carries_names(self):
        photo, document, private = self.ready()
        cards = self.cards()
        self.assertEqual(cards[photo]['names'], dict(confirmed=[], sure=['ben'], maybe=[], others=0))
        self.assertNotIn('names', cards[document])
        self.assertNotIn('names', cards[private])
        self.assertNotIn('upload-'+photo, self.server.admin.album_index())

    def test_sure_unsure_and_unknown_faces_are_told_apart(self):
        photo = self.ready()[0]
        self.more_faces(('anna', 'ask'), ('ben', 'ask'), None)
        self.assertEqual(self.cards()[photo]['names'], dict(confirmed=[], sure=['ben'], maybe=['anna'], others=3))

    def test_an_answer_of_a_person_comes_before_the_suggestion(self):
        photo = self.ready()[0]
        key = 'upload-'+photo
        first, second, third = self.more_faces(('anna', 'sure'), ('anna', 'ask'))
        choice = "INSERT INTO person_choice VALUES(?,?,?,?,1,'Test','2026-01-01','')"
        self.store((choice, first, key, 'confirm', 'anna'),
                   ('INSERT INTO person_exclusion VALUES(?,?,?,1)', second, key, 'anna'),
                   (choice, third, key, 'dismiss', ''))
        self.assertEqual(self.cards()[photo]['names'], dict(confirmed=['anna'], sure=[], maybe=[], others=1))

    def test_nobody_is_suggested_before_birth_or_after_being_forgotten(self):
        photo = self.ready()[0]
        key = 'upload-'+photo
        self.store(("INSERT INTO person_birthday VALUES('ben','2019')",))
        self.assertEqual(self.cards()[photo]['names']['sure'], [])
        self.store(('DELETE FROM person_birthday',))
        self.assertEqual(self.cards()[photo]['names']['sure'], ['ben'])
        self.store(('INSERT INTO person_forgotten VALUES(1,?,?)', key, json.dumps([.5, .5, .28, .32])))
        self.assertEqual(self.cards()[photo]['names']['sure'], [])
        self.store(('UPDATE person_forgotten SET box=?', 'null'))
        self.assertNotIn('names', self.cards()[photo])

    def test_a_damaged_index_leaves_the_list_working(self):
        photo = self.ready()[0]
        self.index(('DROP TABLE proposal',))
        self.assertNotIn('names', self.cards()[photo])

    def mark(self, photo):
        with opened(self.server.admin.store.db) as db:
            return db.execute("SELECT json_extract(payload,'$.suggestedNames') FROM upload_files WHERE id=?",
                              (photo,)).fetchone()[0]

    def test_the_album_remembers_its_own_names_and_does_not_learn_from_them(self):
        from hosting import held_names, people_input
        photo = self.ready()[0]
        key = 'upload-'+photo
        entry = dict(photo=photo, members=['anna', 'ben'], suggested=['ben'], differentPhoto=True)
        for wrong in (['leo'], 'ben', [1], ['ben']*3, None):
            self.assertEqual(self.request('/api/admin/held/add-many', dict(photos=[dict(entry, suggested=wrong)]))[0], 400)
        code, added = self.request('/api/admin/held/add-many', dict(photos=[entry]))
        self.assertEqual(code, 200, added)
        self.assertEqual(json.loads(self.mark(photo)), ['ben'])
        admin = self.server.admin
        with opened(admin.store.db) as db:
            self.assertEqual(held_names.marked(db), {key: {'ben'}})
        row = next(p for p in people_input.snapshot(admin).data['photos'] if p['photo'] == key)
        self.assertEqual((row['named'], row['names'], row['suggested']), (True, ['anna', 'ben'], True))
        self.assertEqual(len(admin.album_index()[key][1]['people']), 2)
        # The way back forgets the mark too: the next time a person may give the same name.
        self.assertEqual(self.request('/api/admin/held/undo', dict(batch=added['batch']))[1]['taken'], 1)
        self.assertIsNone(self.mark(photo))
        self.assertEqual(self.request('/api/admin/held/add-many', dict(photos=[dict(photo=photo, members=['ben'],
                                                                                   differentPhoto=True)]))[0], 200)
        self.assertIsNone(self.mark(photo))
        row = next(p for p in people_input.snapshot(admin).data['photos'] if p['photo'] == key)
        self.assertEqual((row['names'], 'suggested' in row), (['ben'], False))

    def test_one_photo_added_alone_is_marked_as_well(self):
        photo = self.ready()[0]
        self.assertEqual(self.request('/api/admin/held/add', dict(photo=photo, members=['ben'], suggested=['anna']))[0], 400)
        self.assertEqual(self.request('/api/admin/held/add', dict(photo=photo, members=['ben'], suggested=['ben']))[0], 200)
        self.assertEqual(json.loads(self.mark(photo)), ['ben'])

    def test_sure_table_joins_per_face_and_works_when_absent(self):
        photo = self.ready()[0]
        second = self.more_faces(('anna', 'ask'))[1]
        self.index(('CREATE TABLE IF NOT EXISTS sure(face INTEGER PRIMARY KEY, member)',),
                   ('INSERT OR REPLACE INTO sure VALUES(?,?)', second, 'anna'))
        self.assertEqual(self.cards()[photo]['names'], dict(confirmed=[], sure=['anna', 'ben'], maybe=[], others=0))
        self.index(('DROP TABLE sure',))
        self.assertEqual(self.cards()[photo]['names'], dict(confirmed=[], sure=['ben'], maybe=['anna'], others=1))


def load_tests(loader, tests, pattern):
    # The base class brings its own tests, which test_admin_inbox.py already runs.
    return unittest.TestSuite(HeldNames(n) for n in vars(HeldNames) if n.startswith('test_'))


if __name__ == '__main__':
    unittest.main()
