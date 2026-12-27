"""A name of the photo library that looks like a mistake: the question, its two answers, and what they change."""
from contextlib import closing
import json
import struct
import unittest

from hosting import auto_name, doubtful_names, people_generation as gen, people_input
from hosting.people_live import Live
from hosting.people_worker import Reader, VERSION
from hosting.shared_edits import opened
from test_admin_base import AdminBase, HAVE_IMAGES

URL = '/api/admin/people/auto-name'


@unittest.skipUnless(HAVE_IMAGES, 'needs Pillow and pillow-heif (.venv-upload)')
class DoubtfulNames(AdminBase):
    """Three photos with one face each. The library says Ben on all of them, and two look like Anna."""
    def extra_events(self, photos):
        for photo in photos:
            photo['people'] = ['Ben']
        return []

    def setUp(self):
        super().setUp()
        self.login()
        self.admin = self.server.admin
        self.reader = Reader(self.admin.store.db, self.root/'python', self.root/'models')
        self.live = Live(self.admin, self.reader)
        face = dict(x=.5, y=.5, width=.28, height=.32, size=45, usable=True, strong=True, vector=struct.pack('<128f', 1, *([0]*127)).hex())
        source = people_input.snapshot(self.admin)
        self.reader.save([(p, stamp, VERSION, json.dumps([face]), 300, 200) for p, (_, stamp) in source.files.items()])
        self.index([dict(photo=p, index=0, person='ben', other='anna') for p in ('photo-a', 'photo-b')])

    def index(self, doubts, faces=('photo-a', 'photo-b', 'photo-c')):
        source = people_input.snapshot(self.admin)
        result = dict(names=[], placements=[], cards=[], unknown=[], people={'ben': {}},
                      faces=[dict(photo=p, index=0, usable=True, saved=None, suggestion=None) for p in faces])
        if doubts is not None:
            result['doubts'] = doubts
        with opened(self.admin.store.db) as db:
            generation = gen.prepare(self.admin.store.db, self.reader.path, source, result, gen.revision(db))
            auto_name.prepare(self.admin.store, generation)(db)
            db.commit()
        gen.activate(self.admin.people)
        self.generation = generation

    def sql(self, statement, *values):
        with opened(self.admin.store.db) as db:
            rows = [tuple(r) for r in db.execute(statement, values)]
            db.commit()
        return rows

    def page(self, member='ben'):
        status, self.state = self.request(URL)
        self.assertEqual(status, 200, self.state)
        return next(p for p in self.state['people'] if p['member'] == member)['doubts']

    def answer(self, says, n=0, **more):
        photo = self.page()['photos'][n]
        return self.request(URL+'/label', dict(dict(member='ben', photo=photo['photo'], face=photo['face'], answer=says,
                                                    revision=self.state['revision'], retry='r'+photo['face']+says), **more))

    def saved(self, photo):
        return next((s for s in people_input.snapshot(self.admin).data['saved'] if s['photo'] == photo), None)

    def test_the_question_names_both_people(self):
        doubts = self.page()
        self.assertEqual((doubts['total'], [p['photo'] for p in doubts['photos']]), (2, ['photo-a', 'photo-b']))
        first = doubts['photos'][0]
        self.assertEqual((first['looksLike'], first['date'][:10], first['eventTitle']), ('anna', '2020-05-01', 'Summer'))
        self.assertEqual(first['crop'], f"/api/admin/people/{first['face']}/crop")
        self.assertEqual(self.page('anna'), dict(total=0, photos=[]))

    def test_no_takes_the_photo_out_of_what_the_album_learns_from(self):
        self.assertEqual(self.answer('no'), (200, dict(ok=True)))
        self.assertEqual([p['photo'] for p in self.page()['photos']], ['photo-b'])
        self.assertEqual((self.saved('photo-a')['is'], self.saved('photo-a')['is_not']), (None, ['ben']))
        # The name in the library is not the album's to change, and nobody becomes Anna by this.
        self.assertEqual(self.admin.album_index()['photo-a'][1]['people'], ['Ben'])
        self.assertEqual(self.sql('SELECT action,member FROM person_choice'), [('later', '')])

    def test_yes_keeps_the_name(self):
        self.assertEqual(self.answer('yes'), (200, dict(ok=True)))
        self.assertEqual([p['photo'] for p in self.page()['photos']], ['photo-b'])
        self.assertEqual((self.saved('photo-a')['is'], self.saved('photo-a')['is_not']), ('ben', []))

    def test_several_answers_without_waiting_for_a_new_index(self):
        self.assertEqual(self.answer('no')[0], 200)
        self.assertEqual(self.sql('SELECT revision!=ready FROM people_generation'), [(1,)])
        self.assertEqual(self.answer('yes')[0], 200)
        self.assertEqual(self.page()['total'], 0)
        self.assertEqual(len(self.sql("SELECT 1 FROM admin_log WHERE action IN ('person-reject','person-confirm')")), 2)
        # The next index can still name them. An answer counts once and for all.
        self.index([dict(photo=p, index=0, person='ben', other='anna') for p in ('photo-a', 'photo-b')])
        self.assertEqual(self.page()['total'], 0)

    def test_the_same_request_twice_is_one_answer(self):
        photo = self.page()['photos'][0]
        body = dict(member='ben', photo=photo['photo'], face=photo['face'], answer='no', revision=self.state['revision'], retry='one')
        self.assertEqual([self.request(URL+'/label', body) for _ in range(2)], [(200, dict(ok=True))]*2)
        self.assertEqual(self.sql('SELECT count(*) FROM person_exclusion'), [(1,)])
        self.assertEqual(self.request(URL+'/label', dict(body, answer='yes'))[0], 409)

    def test_only_an_open_question_can_be_answered(self):
        first, second = self.page()['photos']
        for more, status in ((dict(answer='maybe'), 400), (dict(face='0'), 400), (dict(face=5), 400), (dict(photo=second['photo']), 409),
                             (dict(face='999'), 409), (dict(member='anna'), 409), (dict(member='nobody'), 409), (dict(revision='old'), 409)):
            self.assertEqual(self.answer(**dict(dict(says='no', retry='x'), **{k: v for k, v in more.items() if k != 'answer'},
                                                **({'says': more['answer']} if 'answer' in more else {})))[0], status, more)
        self.assertEqual(self.sql('SELECT * FROM person_choice'), [])
        self.cookie = ''
        self.assertEqual(self.request(URL+'/label', dict(member='ben'))[0], 401)
        self.assertEqual(first['photo'], 'photo-a')

    def test_hidden_private_and_corrected_photos_are_not_asked_about(self):
        self.sql("INSERT INTO review_items(kind,photo,score,source,state,created_at) VALUES('sensitive','photo-a',.5,'','open','')")
        self.assertEqual([p['photo'] for p in self.page()['photos']], ['photo-b'])
        self.hide(['photo-b'])
        self.assertEqual(self.page()['total'], 0)

    def test_the_overview_counts_the_questions(self):
        self.assertEqual(doubtful_names.count(self.admin), 2)
        self.answer('no')
        self.assertEqual(doubtful_names.count(self.admin), 1)
        self.answer('yes')
        self.assertEqual(doubtful_names.count(self.admin), 0)
        self.index(None)
        self.assertEqual(doubtful_names.count(self.admin), 0)

    def test_an_index_without_questions(self):
        self.index(None)
        self.assertEqual(self.page()['total'], 0)
        with closing(auto_name.read_index(self.generation.path)) as index:
            self.assertEqual(index.execute('SELECT count(*) FROM doubt').fetchone(), (0,))
        with opened(self.generation.path) as index:     # as an earlier version wrote it
            index.execute('DROP TABLE doubt')
            index.commit()
        self.assertEqual((self.page()['total'], doubtful_names.count(self.admin)), (0, 0))

    def test_a_long_list_comes_in_parts(self):
        rows = [(n, 'p', 'anna') for n in range(9)]
        shown = doubtful_names.listed(rows, lambda i, p: dict(face=str(i)))
        self.assertEqual((shown['total'], len(shown['photos']), shown['photos'][0]), (9, 6, dict(face='0', looksLike='anna')))


if __name__ == '__main__':
    unittest.main()
