"""Answers about private photos in Sort imports and in the review list: what they teach, and how they are taken back.
Invented pictures and invented scores only."""
import io
import json
import time
from concurrent.futures import ThreadPoolExecutor
from threading import Event
import unittest
from contextlib import closing
from unittest.mock import patch

from hosting import private_answers, processing, screening as s, training, training_journal as journal
from test_admin_base import AdminBase, HAVE_IMAGES, checked
from test_uploads import photo_at

FEMALE, MALE, BREAST = s.ZONES


class PrivateBase(AdminBase):
    """An album whose privacy check answers with the scores in `self.values`. test_kept_verification.py uses it too."""
    uploads = True

    def setUp(self):
        super().setUp()
        self.store = self.server.uploads
        self.store.available = True
        self.store.ocr_function = lambda path: dict(suspected=False, reason='')
        self.worker = self.store.processing_handlers['nudity']
        case = self
        self.values = {}

        class Reader:
            def check(self, path):
                return s.admission({**dict.fromkeys(s.FIELDS, 0.), **case.values})

            def exchange(self, path):
                return {**dict.fromkeys(s.FIELDS, 0.), **case.values}

            def close(self):
                pass
        self.store.screening = Reader()
        self.seed = 0

    def waiting(self, count, members=('ben',), recognize=False, **values):
        """`count` photos of a finished import that wait because of these scores."""
        self.values = {dict(female=FEMALE, male=MALE, breast=BREAST).get(k, k): v for k, v in values.items()}
        batch = self.store.create_import({'source': 'photo-folder', 'library': 'TestBox'})['id']
        ids = []
        for n in range(count):
            self.seed += 1
            data = photo_at(self.seed, '2020-05-04T11:00:00')
            ids.append(self.store.receive(batch, str(n), 'sample.jpg', io.BytesIO(data), len(data))['id'])
            checked(self.store, batch)
        self.store.import_finish(batch, dict(photos=[
            dict(id=str(n), members=[] if recognize else list(members), recognize=recognize) for n in range(count)]))
        return ids

    def payload(self, ident):
        with closing(self.store.connect()) as db:
            row = db.execute('SELECT status,payload FROM upload_files WHERE id=?', (ident,)).fetchone()
        return row[0], json.loads(row[1])

    def privacy(self, ids):
        return [self.payload(i)[1]['privacy'] for i in ids]

    def add(self, ids):
        photos = []
        for i in ids:
            self.assertEqual(self.request(f'/api/admin/held-media/{i}/thumb', raw=True)[0], 200)
            proof = self.request('/api/admin/held/confirm', dict(photo=i, privacyChecked=True))[1]['confirmation']
            photos.append(dict(photo=i, members=['ben'], confirmation=proof, differentPhoto=True, notDocument=True))
        status, result = self.request('/api/admin/held/add-many', dict(photos=photos))
        self.assertEqual((status, result.get('added')), (200, len(ids)), result)
        return result['batch']

    def limits(self):
        with closing(self.store.connect()) as db:
            return s.limits(json.loads(journal.rule(db, 'nudity')[1]))

    def answers(self, everything=False):
        with closing(self.store.connect()) as db:
            return [tuple(r) for r in db.execute("SELECT signal,answer FROM training_answer WHERE module='nudity'"
                                                 + ('' if everything else ' AND undone IS NULL') + ' ORDER BY id')]

    def work(self, kind='run'):
        """Until no such job is left. The album's own worker takes jobs at the same time and may still be at one."""
        end = time.monotonic()+30
        with closing(self.server.admin.store.connect()) as db:
            while db.execute("""SELECT 1 FROM processing_job WHERE module='nudity' AND kind=?
                             AND state IN ('queued','working')""", (kind,)).fetchone():
                self.assertLess(time.monotonic(), end, 'the jobs did not finish')
                if not processing.work(db, dict(nudity=self.worker)):
                    time.sleep(.02)

    def review(self, photos):
        with closing(self.store.connect()) as db, db:
            db.executemany("INSERT INTO review_items(kind,photo,score,source,created_at) VALUES('sensitive',?,.5,'reader','2020')",
                           ((p,) for p in photos))

    def published(self, count, **values):
        """Photos of the album with these scores in the check's own store."""
        self.values = {}
        ids = []
        for n in range(count):
            self.seed += 1
            data = photo_at(self.seed, '2020-05-04T11:00:00')
            batch = self.store.create({'title': 'Day', 'place': '', 'target': '', 'kind': 'day'})['id']
            ident = self.store.receive(batch, 'f', 'f.jpg', io.BytesIO(data), len(data))['id']
            checked(self.store, batch)
            self.store.publish(batch, {'photos': [{'id': ident, 'members': ['ben'], 'differentPhoto': True}]})
            ids.append('upload-'+ident)
        self.store.close()
        self.values = {dict(female=FEMALE, male=MALE, breast=BREAST).get(k, k): v for k, v in values.items()}
        index = self.server.admin.review_index()
        for p in ids:
            self.worker.cache.erase(p)
            self.worker.score(p, index[p][1])
        return ids

    def decide(self, photos, action):
        self.review(photos)
        status, result = self.request('/api/admin/review/decide', dict(kind='sensitive', photos=photos, action=action))
        self.assertEqual((status, result.get('decided')), (200, len(photos)), result)


@unittest.skipUnless(HAVE_IMAGES, 'needs Pillow and pillow-heif (.venv-upload)')
class PrivateAnswers(PrivateBase):
    def test_confirmation_during_the_last_moment_of_sending(self):
        from hosting.shared_edits import Handler
        self.login()
        photo, = self.waiting(1, breast=.42)
        sent, release, confirming = Event(), Event(), Event()
        write = Handler.send_upload
        lock = self.server.admin.previews.lock
        wait = lock.wait

        def delayed(handler, *args, **kwargs):
            result = write(handler, *args, **kwargs)
            sent.set()
            release.wait(5)
            return result

        def waiting(timeout):
            confirming.set()
            return wait(timeout)

        with patch.object(Handler, 'send_upload', delayed), patch.object(lock, 'wait', waiting), ThreadPoolExecutor(1) as pool:
            try:
                self.assertEqual(self.request(f'/api/admin/held-media/{photo}/thumb', raw=True)[0], 200)
                self.assertTrue(sent.wait(2))
                future = pool.submit(self.request, '/api/admin/held/confirm', dict(photo=photo, privacyChecked=True))
                self.assertTrue(confirming.wait(2))
                self.assertFalse(future.done())
            finally:
                release.set()
            status, reply = future.result(timeout=3)
            self.assertEqual(status, 200, reply)
            self.assertIn('confirmation', reply)

    def test_a_stalled_send_waits_only_for_the_same_session_and_photo(self):
        checks = self.server.admin.previews
        release, started = Event(), Event()

        def hang():
            started.set()
            return release.wait(5)

        def refused(session, photo):
            with self.assertRaisesRegex(ValueError, 'Open this photo again'):
                checks.confirm(session, dict(photo=photo, privacyChecked=True))

        with ThreadPoolExecutor(1) as pool:
            future = pool.submit(checks.send, 'one', 'photo', hang)
            try:
                self.assertTrue(started.wait(2))
                with patch.object(checks.lock, 'wait', side_effect=AssertionError('unrelated request waited')):
                    refused('two', 'photo')
                    refused('one', 'other')
                with patch.object(checks.lock, 'wait', wraps=checks.lock.wait) as wait:
                    refused('one', 'photo')
                    self.assertGreater(wait.call_args_list[0].args[0], 0)
                    self.assertLessEqual(wait.call_args_list[0].args[0], 2)
                checks.forget({'photo'})
            finally:
                release.set()
            future.result(timeout=2)
            refused('one', 'photo')

    def test_a_broken_or_short_write_never_confirms(self):
        from hosting.shared_edits import Handler
        from unittest.mock import Mock
        checks = self.server.admin.previews
        image = self.root / 'small.jpg'
        image.write_bytes(b'example')
        for error in (BrokenPipeError(), ConnectionResetError(), None):
            handler = Mock(command='GET')
            handler.wfile.write.side_effect = error
            handler.wfile.write.return_value = 1
            checks.send('session', 'photo', lambda: Handler.stream_file(handler, image, 'image/jpeg', 'private'))
            self.assertTrue(handler.close_connection)
            with self.assertRaisesRegex(ValueError, 'Open this photo again'):
                checks.confirm('session', dict(photo='photo', privacyChecked=True))

    def test_adding_private_photos_teaches_and_clears_the_mark_of_others_without_adding_them(self):
        self.login()
        ids = self.waiting(7, breast=.42)
        strong = self.waiting(2, breast=.62) + self.waiting(2, female=.42)
        self.assertEqual(set(self.privacy(ids+strong)), {'hold'})
        self.add(ids[:s.SAFE_ANSWERS])
        self.assertEqual(self.answers(), [('upload-'+i, 'keep') for i in ids[:s.SAFE_ANSWERS]])
        self.assertEqual(self.limits(), {**s.START, BREAST: .45})
        self.work()
        self.assertEqual(self.privacy(ids[5:]), ['clear', 'clear'])
        self.assertEqual(set(self.privacy(strong)), {'hold'})
        for i in ids[5:]+strong:
            self.assertEqual(self.payload(i)[0], 'similar')
            self.assertEqual(self.request(f'/api/upload-media/{i}/full', raw=True)[0], 404)
        page = self.request('/api/admin/held?category=all')[1]
        self.assertEqual(page['totals']['cleared'], 2)
        self.assertEqual({p['id'] for p in page['unsure'] if not p['private']}, set(ids[5:]))
        # One click of an administrator adds them, as after a recheck, and it can be undone.
        page = self.request('/api/admin/held?category=recheck')[1]
        self.assertEqual(page['recheck'], dict(recheck=2, flagged=4, unverified=0))
        part, = page['resumeParts']
        self.assertEqual(self.request('/api/admin/held/resume-cleared', dict(part, confirmed=True))[1],
                         dict(resumed=2, added=2))
        self.assertEqual(self.request('/api/admin/held/undo', dict(batch=part['batch']))[1]['taken'], 2)
        self.assertEqual({self.payload(i)[0] for i in ids[5:]}, {'similar'})

    def test_undo_takes_the_answers_and_the_limit_back(self):
        self.login()
        ids = self.waiting(6, breast=.42)
        batch = self.add(ids[:5])
        self.work()
        self.assertEqual(self.privacy(ids[5:]), ['clear'])
        self.assertEqual(self.request('/api/admin/held/undo', dict(batch=batch))[1]['taken'], 5)
        self.assertEqual(self.answers(), [])
        self.assertEqual(self.limits(), s.START)
        self.work()
        # Also the photo that had lost its mark by the taken back answers has it again.
        self.assertEqual(self.privacy(ids), ['hold']*6)
        self.assertNotIn('privacyReview', self.payload(ids[5])[1])
        self.add(ids[:5])
        self.assertEqual(self.limits()[BREAST], .45)

    def test_photos_added_one_by_one_count_and_ordinary_ones_do_not(self):
        self.login()
        for i in self.waiting(5, breast=.42):
            status, result = self.request('/api/admin/held/add', dict(photo=i, members=['ben'], privacyChecked=True))
            self.assertEqual(status, 200, result)
        self.assertEqual(self.limits()[BREAST], .45)
        count = len(self.answers())
        ident, = self.waiting(1, recognize=True, breast=.1)
        self.assertEqual(self.request('/api/admin/held/add', dict(photo=ident, members=['ben']))[0], 200)
        self.assertEqual(len(self.answers()), count)

    def test_the_genital_limits_do_not_move_and_setting_aside_is_no_answer(self):
        self.login()
        ids = self.waiting(12, female=.30, context=.45)
        self.add(ids[:10])
        self.request('/api/admin/held/decide', dict(action='dismiss', photos=ids[10:]))
        self.assertEqual(len(self.answers()), 10)
        self.assertEqual(self.limits(), s.START)

    def test_a_photo_without_names_is_not_added_by_the_album_after_its_mark_went_away(self):
        from hosting.people_input import awaiting
        self.login()
        nameless, = self.waiting(1, recognize=True, breast=.41)
        self.add(self.waiting(5, breast=.42))
        self.work()
        status, payload = self.payload(nameless)
        self.assertEqual((status, payload['privacy'], payload['privacyReview']), ('similar', 'clear', 'limit'))
        self.assertNotIn('upload-'+nameless, awaiting(self.server.admin))
        with closing(self.store.connect()) as db, db:
            events = {e['id']: e for e in self.store.events(db)}
            with self.assertRaises(ValueError):
                self.store._place_held(db, events, nameless, [], '', False, '', recognized=nameless)

    def test_photos_without_the_mark_are_added_together_like_ordinary_ones(self):
        self.login()
        ids = self.waiting(6, recognize=True, breast=.41)
        self.add(self.waiting(5, breast=.42))
        self.work()
        cards = {p['id']: p for p in self.request('/api/admin/held?category=all')[1]['unsure']}
        self.assertEqual({(cards[i]['private'], cards[i]['category']) for i in ids}, {(False, 'unmatched')})
        count = len(self.answers())
        photos = [dict(photo=i, members=['ben'], differentPhoto=True, notDocument=True) for i in ids]
        status, result = self.request('/api/admin/held/add-many', dict(photos=photos))
        self.assertEqual((status, result.get('added')), (200, 6), result)
        self.assertEqual(len(self.answers()), count)  # nobody was asked about these
        self.assertEqual(self.request('/api/admin/held/undo', dict(batch=result['batch']))[1]['taken'], 6)
        self.assertEqual(set(self.privacy(ids)), {'clear'})

    def test_the_review_list_teaches_a_hide_at_once_and_one_click_is_worth_little(self):
        photos = self.published(9, breast=.23)
        self.login()
        self.decide(photos[:7], 'keep')
        self.assertEqual(self.limits(), s.START)
        self.decide(photos[7:8], 'hide')
        self.assertEqual(self.limits()[BREAST], .20)
        # Bringing the photo back takes the Hide back.
        self.assertEqual(self.request('/api/admin/restore', dict(photo=photos[7]))[0], 200)
        self.assertEqual(self.limits(), s.START)
        self.assertEqual([a for _, a in self.answers()], ['keep']*7)

    def test_purge_removes_a_safe_answer_and_leaves_the_bare_limit_of_a_hide(self):
        photos = self.published(7, breast=.23)
        self.login()
        self.decide(photos[:1], 'keep')
        self.decide(photos[1:2], 'hide')
        self.server.admin.hide({photos[0]})
        status, result = self.request('/api/admin/delete-many', dict(photos=photos[:2], confirm=2))
        self.assertEqual(status, 200, result)
        self.assertEqual(self.answers(), [(photos[1], 'hide')])
        self.decide(photos[2:3], 'hide')
        self.assertEqual(self.request('/api/admin/restore', dict(photo=photos[2]))[0], 200)
        self.assertEqual(self.limits()[BREAST], .20)

    def test_an_open_round_waits_only_when_it_has_an_answer(self):
        self.login()
        ids = self.waiting(12, breast=.42)
        self.work('index-new')
        with closing(self.store.connect()) as db, db:
            # The import has opened a round by itself. Nobody has answered it yet.
            self.assertTrue(training.pending(db, 'nudity'))
        self.add(ids[:5])
        self.assertEqual(self.limits()[BREAST], .45)
        with closing(self.store.connect()) as db, db:
            version = journal.rule(db, 'nudity')[0]
            training.answer(db, 'nudity', 0, version, 'Sky',
                            dict(answer='keep', question=training.pending(db, 'nudity')[0][0], retry='first'))
        self.add(ids[5:10])
        with closing(self.store.connect()) as db:
            self.assertEqual(journal.rule(db, 'nudity')[0], version)

    def test_other_writers_do_not_keep_the_check_from_learning(self):
        self.login()
        ids = self.waiting(5, breast=.42)
        read = self.worker.snapshot

        def slow(db, extra=()):
            view = read(db, extra)
            with closing(self.store.connect()) as other, other:
                other.execute("INSERT INTO admin_log(at,action,photo,event,kind,admin) VALUES('','other','','','','')")
            return view
        with patch.object(self.worker, 'snapshot', slow):
            self.add(ids)
        self.assertEqual(self.limits()[BREAST], .45)

    def test_a_failure_to_learn_does_not_undo_the_step_and_answers_are_not_logged(self):
        self.login()
        ids = self.waiting(6, breast=.42)
        with patch.object(self.worker, 'snapshot', side_effect=OSError):
            self.add(ids[:5])
        self.assertEqual(self.limits(), s.START)
        self.assertEqual({self.payload(i)[0] for i in ids[:5]}, {'published'})
        self.add(ids[5:])
        self.assertEqual(self.limits()[BREAST], .45)
        with closing(self.store.connect()) as db:
            log = json.dumps([[v for v in r if v != r['at']] for r in db.execute('SELECT * FROM admin_log')])  # a time may hold 0.42
        for word in ('keep', '0.42', 'nudity', 'private'):
            self.assertNotIn(word, log)

    def test_a_stricter_limit_marks_waiting_photos_and_hides_nothing_in_the_album(self):
        self.login()
        waits, = self.waiting(1, recognize=True, breast=.23)
        self.work()
        shown = self.published(2, breast=.23)
        self.assertEqual(self.privacy([waits]), ['clear'])
        self.decide(shown[:1], 'hide')
        self.work()
        self.assertEqual(self.privacy([waits]), ['hold'])
        self.assertEqual(self.server.admin.hidden_ids(), {shown[0]})


if __name__ == '__main__':
    unittest.main()
