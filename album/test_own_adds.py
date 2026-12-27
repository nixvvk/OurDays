"""Photos the album added by itself: they can be seen, and a wrong name or an administrator sends them back to Sort imports."""
from contextlib import closing
import json
import unittest

import test_admin_inbox
import test_library_names
from hosting import auto_name, own_adds, recognition_results as results
from hosting.shared_edits import now, opened
from test_admin_base import AdminBase, HAVE_IMAGES
from test_library_names import exam
from test_uploads import photo

RULE = test_library_names.RULE
Waiting = test_library_names.WaitingPhotoTests
del test_library_names


@unittest.skipUnless(HAVE_IMAGES, 'needs Pillow and pillow-heif (.venv-upload)')
class OwnAdds(AdminBase):
    uploads = True

    def setUp(self):
        super().setUp()
        store = self.server.uploads    # the document reader is not on every computer
        store.ocr_function, store.available = lambda path: dict(suspected=False, reason=''), True

    pending_import = test_admin_inbox.HeldInboxTests.pending_import
    recognition_fixture = test_admin_inbox.HeldInboxTests.recognition_fixture
    publish = test_admin_inbox.HeldInboxTests.publish
    send = test_admin_inbox.HeldInboxTests.send
    state = test_admin_inbox.HeldInboxTests.state
    waiting, install, revision = Waiting.waiting, Waiting.install, Waiting.revision
    add_face, place, system = Waiting.add_face, Waiting.place, Waiting.system

    def sql(self, statement, *values):
        with opened(self.server.admin.store.db) as db:
            rows = db.execute(statement, values).fetchall()
            db.commit()
        return rows

    def added(self, second=False):
        """A photo that the album adds because it is sure of Ben, and with `second` of Anna too."""
        self.waiting(exams={'ben': exam(), 'anna': exam()})
        if second:
            self.sql("INSERT OR REPLACE INTO person_birthday VALUES('anna','1981-01-01')")
            self.add_face('anna')
        self.assertTrue(self.place())
        self.assertIn(self.key, self.admin.album_index())

    def face(self, member='ben'):
        return self.sql('SELECT face FROM person_system WHERE member=? AND photo=?', member, self.key)[0][0]

    def wrong(self, member='ben', view='found', face=None):
        with opened(self.server.admin.store.db) as db:
            revision = results.revision(db)
        return results.not_this(self.admin, member, dict(photo=self.key, face=str(face or self.face(member)), view=view,
                                                         revision=revision), now())

    def listed(self, query=''):
        status, answer = self.request('/api/admin/people/auto-name/added'+query)
        self.assertEqual(status, 200, answer)
        return answer

    def back(self, photo=None):
        return self.request('/api/admin/people/auto-name/back', dict(photo=photo or self.key))

    def assertWaits(self):
        status, payload = self.state(self.key[7:])
        self.assertEqual((status, payload.get('sentBack'), 'ownStep' in payload, 'held' in payload), ('similar', True, False, False))
        self.assertNotIn(self.key, self.admin.album_index())
        self.assertIn(self.key[7:], {p['id'] for p in self.request('/api/admin/held')[1]['unsure']})
        self.assertEqual([r for r in self.system() if r[0] == self.key], [])

    def test_the_list_shows_what_the_album_added(self):
        self.assertEqual(self.request('/api/admin/people/auto-name/added')[0], 401)
        self.added(second=True)
        answer = self.listed()
        self.assertEqual((answer['total'], answer['limit'], answer['doubts']), (1, 50, 0))
        first = answer['photos'][0]
        self.assertEqual((first['photo'], first['names'], first['canReturn'], first['date'][:10]), (self.key, ['anna', 'ben'], True, '2018-06-01'))
        self.assertTrue(first['eventTitle'])
        self.assertEqual([self.listed('?member='+m)['total'] for m in ('ben', 'anna', 'leo')], [1, 1, 0])
        self.assertEqual(self.request('/api/admin/people/auto-name/added?member=nobody')[0], 404)
        self.assertEqual(self.listed('?offset=50')['photos'], [])
        # It is no step of a person, and the import app hears nothing of it.
        self.assertIsNone(self.request('/api/admin/held')[1]['last'])
        self.assertEqual({p['member']: p['added'] for p in self.request('/api/admin/people/auto-name')[1]['people']}['ben'], 1)

    def test_a_photo_added_by_a_person_is_not_listed(self):
        self.waiting()
        self.assertEqual(self.request('/api/admin/held/add', dict(photo=self.key[7:], members=['ben']))[0], 200)
        self.assertEqual(self.listed()['total'], 0)
        self.assertEqual(self.back()[0], 404)

    def test_back_to_sort_imports_for_good(self):
        self.added()
        event = self.listed()['photos'][0]['event']
        self.assertEqual(self.back(), (200, dict(ok=True, sentBack=1, stayed=0)))
        self.assertWaits()
        self.assertNotIn(event, {e['id'] for e in self.admin.store.events()})
        self.assertEqual(self.back()[0], 404)
        self.assertEqual(self.listed()['total'], 0)
        self.assertEqual(self.sql("SELECT enabled FROM person_audit WHERE member='ben'"), [(1,)])   # nobody said that Ben is wrong
        self.install()
        self.assertFalse(self.place())
        self.assertWaits()
        # A person can add it. That is a step like any other.
        self.assertEqual(self.request('/api/admin/held/add', dict(photo=self.key[7:], members=['anna']))[0], 200)
        self.assertIn(self.key, self.admin.album_index())
        self.assertEqual(self.listed()['total'], 0)

    def test_a_confirmed_face_does_not_bring_it_in_again(self):
        self.added(second=True)
        face = self.face('anna')
        self.assertEqual(self.back()[0], 200)
        self.sql("INSERT INTO person_choice VALUES(?,?,'confirm','anna',1,'Test',?,'')", face, self.key, now())
        self.sql("INSERT OR REPLACE INTO person_face_link(photo,face,saved) VALUES(?,?,'1')", self.key, face)
        self.assertFalse(self.place())
        self.assertWaits()

    def test_a_wrong_name_sends_the_photo_back_with_every_other_name(self):
        self.added(second=True)
        answer = self.wrong()
        self.assertEqual((answer['paused'], answer['sentBack'], answer['stayed'], answer['others']), (True, 1, 0, 0))
        self.assertWaits()
        self.assertEqual(self.sql("SELECT member,state FROM person_audit ORDER BY member"), [('anna', 'passed'), ('ben', 'paused')])
        # Undo: Ben may be named again. The photo keeps waiting, without a hidden name on it.
        results.undo(self.admin, dict(batch=answer['batch']), now())
        self.assertEqual(self.sql("SELECT state FROM person_audit WHERE member='ben'"), [('passed',)])
        self.assertEqual(self.sql('SELECT count(*) FROM person_rejected'), [(0,)])
        self.assertFalse(self.place())
        self.assertWaits()

    def test_a_name_that_a_person_gave_does_not_keep_the_photo(self):
        self.waiting(minimumMembers=2)
        face = self.add_face()
        self.sql("INSERT INTO person_choice VALUES(?,?,'confirm','anna',1,'Test','2026-01-01','')", face, self.key)
        self.sql("INSERT INTO person_face_link(photo,face,saved) VALUES(?,?,'1')", self.key, face)
        self.assertTrue(self.place())
        self.assertEqual(self.listed()['photos'][0]['names'], ['anna', 'ben'])
        self.assertEqual(self.wrong()['sentBack'], 1)
        self.assertWaits()
        self.assertEqual(self.sql("SELECT member FROM person_choice WHERE action='confirm'"), [('anna',)])

    def test_other_photos_are_counted_and_stay(self):
        other = self.publish(photo(4))[1]
        self.added()
        self.sql("UPDATE upload_files SET payload=json_set(payload,'$.ownStep',json(?)) WHERE id=?",
                 json.dumps(dict(at=now(), log=10**6)), other[7:])
        self.sql("INSERT INTO person_system VALUES(987654,?,'ben',?,1,0)", other, RULE)
        self.assertEqual(self.listed('?member=ben')['total'], 2)
        self.assertEqual((self.wrong()['others'], self.listed('?member=ben')['total']), (1, 1))
        self.assertIn(other, self.admin.album_index())

    def test_a_photo_somebody_worked_on_stays(self):
        def log(admin):
            admin.log('restore', self.key, '', 'upload')

        def date(admin):
            self.sql("INSERT INTO photo_dates VALUES('a',?,'b','2018-06-02')", self.key)

        def confirm(admin):
            self.sql("INSERT INTO person_choice VALUES(5,?,'confirm','anna',1,'Test','2999-01-01','')", self.key)

        self.added()
        for work, undo in ((log, "DELETE FROM admin_log WHERE action='restore'"), (date, 'DELETE FROM photo_dates'),
                           (confirm, 'DELETE FROM person_choice')):
            work(self.admin)
            with self.subTest(work.__name__):
                self.assertFalse(self.listed()['photos'][0]['canReturn'])
                self.assertEqual(self.back(), (200, dict(ok=True, sentBack=0, stayed=1)))
                self.assertIn(self.key, self.admin.album_index())
            self.sql(undo)
        log(self.admin)
        answer = self.wrong()
        self.assertEqual((answer['sentBack'], answer['stayed'], self.system()), (0, 1, []))
        self.assertIn(self.key, self.admin.album_index())

    def test_the_last_photo_of_an_event_with_words_of_a_person_stays(self):
        """An event ends with its last photo. The name and the notes that somebody typed would be lost."""
        self.added()
        event = next(e for e in self.server.uploads.events() if any(p['id'] == self.key for p in e['photos']))
        self.assertEqual(len(event['photos']), 1)
        self.server.store.save(event['id'], {'revision': 0, 'notes': 'We walked to the lake.'}, True)
        self.assertFalse(self.listed()['photos'][0]['canReturn'])
        self.assertEqual(self.back(), (200, dict(ok=True, sentBack=0, stayed=1)))
        answer = self.wrong()
        self.assertEqual((answer['sentBack'], answer['stayed'], self.system()), (0, 1, []))
        self.assertIn(self.key, self.admin.album_index())

    def test_words_of_a_person_keep_only_the_last_photos_of_an_event(self):
        def event(name, *photos, **words):
            return name, json.dumps({'id': name, 'title': 'Day', 'photos': [{'id': p} for p in photos], **words})
        with opened(':memory:') as db:
            db.executescript('CREATE TABLE edits(id,payload);CREATE TABLE upload_timeline(id,payload)')
            db.executemany('INSERT INTO upload_timeline VALUES(?,?)', [
                event('plain', 'a'), event('named', 'b', 'c', titleSource='person'), event('more', 'd', 'x', notes='n'), event('edited', 'e')])
            db.execute("INSERT INTO edits VALUES('edited',?)", (json.dumps({'place': 'Lake'}),))
            self.assertEqual(sorted(map(sorted, own_adds.written(db, dict.fromkeys('abcde')))), [['b', 'c'], ['e']])
            self.assertEqual(own_adds.written(db, {'b': 0}), [])

    def test_a_hidden_photo_stays_hidden(self):
        self.added()
        self.admin.hide({self.key})
        self.assertEqual(self.listed()['total'], 0)
        self.assertEqual(self.back(), (200, dict(ok=True, sentBack=0, stayed=1)))
        self.assertTrue(self.admin.album_index()[self.key][2])

    def test_removing_the_name_under_automatic_naming_does_the_same(self):
        self.added()
        self.install()
        page = self.request('/api/admin/people/auto-name')[1]
        body = dict(member='ben', face=str(self.face()), photo=self.key, revision=page['revision'], retry='one')
        status, answer = self.request('/api/admin/people/auto-name/remove', body)
        self.assertEqual((status, answer.get('sentBack'), answer.get('stayed'), answer.get('others')), (200, 1, 0, 0), answer)
        self.assertWaits()
        self.assertEqual(self.request('/api/admin/people/auto-name/remove', body), (200, answer))    # a lost answer, sent again

    def test_a_no_in_a_later_spot_check_does_the_same(self):
        self.added()
        self.install()
        self.sql('UPDATE person_system SET control=1')
        page = self.request('/api/admin/people/auto-name/check?member=ben')[1]
        answers = [dict(face=i['face'], answer='no') for i in page['items']]
        status, answer = self.request('/api/admin/people/auto-name/check',
                                      dict(member='ben', answers=answers, revision=page['revision'], retry='two'))
        self.assertEqual((status, answer.get('sentBack')), (200, 1), answer)
        self.assertWaits()

    def test_the_page_can_turn_the_names_on_again(self):
        self.added()
        self.assertTrue(results.detail(self.admin, 'ben', 'found')['photos'][0]['own'])
        self.wrong()
        person = lambda: next(p for p in self.request('/api/admin/people/auto-name')[1]['people'] if p['member'] == 'ben')
        audit = lambda: next(m for m in self.request('/api/admin/recognition/results')[1]['members'] if m['id'] == 'ben')['audit']
        self.assertEqual((person()['paused'], person()['canTurnOn'], audit()['library'], audit()['enabled']), (True, True, 'paused', False))
        for n, (enabled, state) in enumerate(((True, 'passed'), (False, 'off'), (True, 'passed'))):
            self.sql('UPDATE people_generation SET ready=revision')
            status, answer = self.request('/api/admin/people/auto-name/toggle', dict(
                member='ben', enabled=enabled, retry=str(n), revision=self.request('/api/admin/people/auto-name')[1]['revision']))
            self.assertEqual(status, 200, answer)
            self.assertEqual((person()['enabled'], person()['library']['state'], person()['canTurnOn']), (enabled, state, True))

    def test_nothing_is_shown_or_moved_while_a_restore_waits_for_its_forgets(self):
        self.added()
        with opened(self.server.admin.store.db) as db:
            wrong = dict(photo=self.key, face=str(self.face()), view='found', revision=results.revision(db))
        self.admin.store.recognition_block = dict(count=1)
        for path, body in (('ben?view=found', None), ('ben?view=confirmed', None), ('ben/not', wrong), ('undo', dict(batch='x'))):
            with self.subTest(path):
                self.assertEqual(self.request('/api/admin/recognition/results/'+path, body)[0], 409)
        self.assertEqual(self.request('/api/admin/recognition/results/ben?view=tagged')[0], 200)
        for path, body in (('added', None), ('added?member=ben', None), ('back', dict(photo=self.key)), ('seen', dict(members=['ben']))):
            with self.subTest(path):
                status, answer = self.request('/api/admin/people/auto-name/'+path, body)
                self.assertEqual((status, 'photos' in answer), (409, False), answer)
        self.assertIn(self.key, self.admin.album_index())
        self.assertEqual(self.sql("SELECT value FROM settings WHERE key='people.announced'"), [('[]',)])
        self.assertEqual(self.sql("SELECT count(*) FROM person_system"), [(1,)])
        self.admin.store.recognition_block = None
        self.assertEqual((self.listed()['total'], self.back()[1]['sentBack']), (1, 1))

    def test_the_first_time_nothing_moves_before_an_administrator_has_read_it(self):
        self.waiting(exams={'ben': exam(), 'leo': exam(checked=40, passed=False, enough=False)}, started=False)
        self.assertFalse(self.place())
        answer = self.listed()
        self.assertEqual((answer['news'], answer['started'], answer['total']), (['ben'], False, 0))
        self.assertNotIn(self.key, self.admin.album_index())
        # The worker has looked and found nothing. Reading the line is enough to make it look again.
        with opened(self.server.admin.store.db) as db:
            again = lambda: self.live.place_imports(db, self.generation.revision, self.generation.token)
            self.assertFalse(again())
            self.assertEqual(self.request('/api/admin/people/auto-name/seen', dict(members=['ben']))[0], 200)
            self.assertTrue(again())
        self.assertIn(self.key, self.admin.album_index())
        # A person learned later is only announced: there is no second question.
        self.sql("UPDATE person_audit SET state='passed',enabled=1,planned=1 WHERE member='leo'")
        self.sql("INSERT INTO person_audit VALUES('leo','library-1',0,200,1,'passed',1) ON CONFLICT DO NOTHING")
        answer = self.listed()
        self.assertEqual((answer['news'], answer['started'], answer['total']), (['leo'], True, 1))

    def test_an_answer_of_a_person_moves_a_photo_without_the_first_announcement(self):
        self.waiting(started=False)
        with closing(auto_name.read_index(self.admin.people.path)) as index:
            face = index.execute('SELECT id FROM face WHERE photo=?', (self.key,)).fetchone()[0]
        self.sql("INSERT INTO person_choice VALUES(?,?,'confirm','ben',1,'Test','2026-01-01','')", face, self.key)
        self.sql("INSERT OR REPLACE INTO person_face_link(photo,face,saved) VALUES(?,?,'1')", self.key, face)
        self.assertTrue(self.place())
        self.assertEqual(self.listed()['total'], 0)

    def test_each_new_person_is_announced_once(self):
        self.added()
        self.assertEqual(self.listed()['news'], ['anna', 'ben'])
        self.assertEqual((self.listed('?member=ben')['news'], self.listed('?offset=50')['news']), ([], []))
        seen = lambda members: self.request('/api/admin/people/auto-name/seen', dict(members=members))
        for wrong in (None, [], 'ben', ['nobody'], [5], [['ben']]):
            self.assertEqual(seen(wrong)[0], 400, wrong)
        self.assertEqual(seen(['ben']), (200, dict(ok=True)))
        self.assertEqual(self.listed()['news'], ['anna'])
        self.sql("UPDATE person_audit SET enabled=0,state='off' WHERE member='anna'")
        self.assertEqual(self.listed()['news'], [])
        self.sql("UPDATE person_audit SET enabled=1,state='passed'")
        self.assertEqual(seen(['anna']), (200, dict(ok=True)))
        self.assertEqual(self.listed()['news'], [])

    def test_a_person_the_album_still_learns_is_marked_in_people(self):
        self.waiting(exams={'ben': exam(), 'leo': exam(checked=40, passed=False, enough=False), 'mia': exam(checked=0, passed=False, enough=False)})
        audits = {m['id']: m['audit'] for m in self.request('/api/admin/recognition/results')[1]['members']}
        self.assertEqual({m: (audits[m]['library'], audits[m]['learning']) for m in ('ben', 'leo', 'mia')},
                         dict(ben=('passed', True), leo=('none', True), mia=('none', False)))

    def test_the_page_learns_whether_a_birthday_is_missing(self):
        self.added()
        people = lambda: {p['member']: p['birthday'] for p in self.request('/api/admin/people/auto-name')[1]['people']}
        self.assertTrue(people()['ben'])
        self.sql("DELETE FROM person_birthday WHERE member='ben'")
        self.sql('UPDATE people_generation SET ready=revision')
        self.assertFalse(people()['ben'])

    def test_a_refused_change_moves_nothing(self):
        self.added()
        with self.assertRaises(FileExistsError):
            results.not_this(self.admin, 'ben', dict(photo=self.key, face=str(self.face()), view='found', revision='old'), now())
        for value in ('', 'upload-x', None, 5):
            self.assertEqual(self.request('/api/admin/people/auto-name/back', dict(photo=value))[0], 400)
        self.assertIn(self.key, self.admin.album_index())
        self.assertEqual(self.listed()['total'], 1)

    def test_added_skips_upload_files_scan_when_nothing_auto_named(self):
        from hosting import own_adds
        import sqlite3
        self.login()
        # With no auto-naming started, own_adds.steps() must not read upload_files at all.
        touched = []
        with opened(self.server.admin.store.db) as db:
            def guard(action, arg1, arg2, dbname, source):
                if action == sqlite3.SQLITE_READ and arg1 == 'upload_files':
                    touched.append(arg2)
                return sqlite3.SQLITE_OK
            db.set_authorizer(guard)
            self.assertEqual(own_adds.steps(db), {})
            self.assertEqual(own_adds.steps(db, 'ben'), {})
            # Even after announcement is recorded, empty person_system/person_choice still skips upload_files.
            db.execute("INSERT OR REPLACE INTO settings(key,value,updated_at) VALUES(?,?,?)",
                       (own_adds.ANNOUNCED, '["ben"]', now()))
            self.assertEqual(own_adds.steps(db), {})
            self.assertEqual(own_adds.steps(db, 'ben'), {})
            db.set_authorizer(None)
        self.assertEqual(touched, [])
        answer = self.listed()
        self.assertEqual((answer['total'], answer['photos']), (0, []))


del Waiting

if __name__ == '__main__':
    unittest.main()
