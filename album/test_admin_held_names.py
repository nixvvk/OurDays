"""Sort imports: a waiting photo shows the names the album suggests, and the album remembers which names were its own."""
import json
import unittest

try:
    from . import test_admin_inbox as inbox
except ImportError:
    import test_admin_inbox as inbox
from unittest.mock import patch
from hosting import forget, people_input
from hosting.database import opened

Base = next(c for c in vars(inbox).values() if isinstance(c, type) and hasattr(c, 'recognition_fixture'))


class HeldNames(Base):
    def test_stack_only_frames_counted_before_confirmation(self):
        event, _ = self.publish(inbox.held_scene(1))
        _, first = self.send(inbox.held_scene(1, 8, '2020-06-01T10:00:20'))
        self.login()
        frames = self.request('/api/admin/held')[1]['frames']
        self.assertEqual(frames, [first])
        _, later = self.send(inbox.held_scene(1, 6, '2020-06-01T10:00:30'))
        self.assertEqual(self.request('/api/admin/held/decide', dict(action='add-frames'))[0], 400)
        self.assertEqual(self.decide('add-frames', photos=frames)['added'], 1)
        self.assertNotIn('upload-'+later, [p['id'] for p in self.album(event)['photos']])
        self.assertEqual(self.counts()['frame'], 1)

    def test_old_suggestion_stays_but_manual_choice_goes_ahead(self):
        store = self.server.uploads
        receive = store.receive
        with patch.object(store, 'receive', lambda *args: receive(*args, hints={'fileTime': '2018-06-01T10:00:00'})):
            photo, other, _ = self.ready(undated=True)
        old = self.cards()[photo]
        self.assertEqual(old['names']['sure'], ['ben'])
        admin = self.server.admin
        revision = forget.request(admin, 'ben', None, 'Test')['revision']
        forget.request(admin, 'ben', dict(confirm=True, retry='erase2', revision=revision), 'Test')
        self.assertNotIn('ben', self.cards()[photo].get('names', {}).get('sure', []))
        entry = dict(photo=photo, members=['ben'], suggested=['ben'], date=old['guess'][:10],
                     notDocument=True, differentPhoto=True)
        for entries in ([entry], [entry, dict(entry, photo=other, suggested=[])]):
            status, reply = self.request('/api/admin/held/add-many', dict(photos=entries))
            self.assertEqual(status, 200, reply)
            self.assertEqual(reply['stayed'], 1)
            self.assertEqual(reply['added'], len(entries)-1)
            self.assertIn(photo, self.cards())
            self.assertNotIn('upload-'+photo, admin.album_index())
        self.assertIn('upload-'+other, admin.album_index())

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
        # These were read too, and nobody is on them.
        for other in (document, private):
            self.assertEqual(cards[other]['names'], dict(confirmed=[], sure=[], maybe=[], others=0))
        self.assertNotIn('upload-'+photo, self.server.admin.album_index())
        self.index(('DELETE FROM image WHERE photo=?', 'upload-'+private))
        waiting = self.cards()[private]
        self.assertNotIn('names', waiting)
        self.assertTrue(waiting['unread'])

    def suggest_ben(self, photo, document, private):
        with opened(self.path) as db:
            for n, ident in enumerate((document, private), 1):
                columns = [d[0] for d in db.execute('SELECT * FROM face').description]
                row = dict(zip(columns, db.execute('SELECT * FROM face WHERE photo=?', ('upload-'+photo,)).fetchone()))
                row.update(id=row['id']+n, photo='upload-'+ident)
                db.execute(f"INSERT INTO face({','.join(columns)}) VALUES({','.join('?'*len(columns))})", list(row.values()))
                db.execute("INSERT INTO proposal VALUES(?,'ben','sure')", (row['id'],))
                db.execute("INSERT INTO sure VALUES(?,'ben')", (row['id'],))
            db.commit()

    def three_suggestions(self):
        from hosting import screening
        clear = screening.admission(dict.fromkeys(screening.FIELDS, 0.))
        with patch.object(screening, 'admission', return_value=clear):
            ids = self.ready()
        self.suggest_ben(*ids)
        return ids

    def add_in_order(self, sizes, single=False):
        ids = self.three_suggestions()
        admin = self.server.admin
        for n in sizes:
            cards = self.cards()
            chosen, ids = ids[:n], ids[n:]
            entries = []
            for photo in chosen:
                self.assertEqual(cards[photo]['names']['sure'], ['ben'])
                entries.append(dict(photo=photo, members=['ben'], suggested=['ben'], differentPhoto=True))
            if single:
                status, result = self.request('/api/admin/held/add', entries[0])
            else:
                status, result = self.request('/api/admin/held/add-many', dict(photos=entries))
                self.assertEqual(result.get('added'), n, result)
            self.assertEqual(status, 200, result)
            for photo in chosen:
                self.assertIn('upload-'+photo, admin.album_index())
            if ids:
                with opened(admin.store.db) as db:
                    self.assertTrue(db.execute('SELECT revision!=ready FROM people_generation').fetchone()[0])

    def test_three_manual_clicks_before_another_comparison(self):
        self.add_in_order([1, 1, 1], single=True)

    def test_two_manual_groups_before_another_comparison(self):
        self.add_in_order([2, 1])

    def test_a_held_photo_gets_a_name_on_its_card_and_nothing_else(self):
        photo, document, private = self.ready(automatic=True)
        admin = self.server.admin
        self.suggest_ben(photo, document, private)
        cards = self.cards()
        self.assertTrue(cards[private]['private'])
        for ident in (document, private):
            self.assertEqual(cards[ident]['names']['sure'], ['ben'])
            self.assertNotIn('upload-'+ident, people_input.awaiting(admin))
            self.assertIn('upload-'+ident, people_input.awaiting(admin, held=True))
            self.assertEqual(self.request(f'/api/upload-media/{ident}/full', raw=True)[0], 404)
        shown = json.dumps(admin.people.state())
        self.assertNotIn(document, shown)
        self.assertNotIn(private, shown)

    def test_the_reader_takes_held_photos_but_never_a_hidden_one(self):
        photo, document, private = self.ready()
        admin = self.server.admin
        source = people_input.snapshot(admin, include_pending=True)
        events = {p['photo'][7:]: p['event'] for p in source.data['photos']}
        self.assertFalse(events[photo].startswith(people_input.HELD))
        for ident in (document, private):
            self.assertTrue(events[ident].startswith(people_input.HELD))
        self.store(("UPDATE upload_files SET payload=json_set(payload,'$.privacyReview','hide') WHERE id=?", private))
        later = people_input.snapshot(admin, include_pending=True)
        self.assertNotIn('upload-'+private, later.files)
        self.assertNotIn('upload-'+private, people_input.snapshot(admin).files)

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
