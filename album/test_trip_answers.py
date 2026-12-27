"""An answer under "Photos to decide" moves the chosen photo in the stored events, whatever a fresh grouping of the whole
album would change elsewhere (hosting/trip_answers.py)."""
import json
import unittest

from hosting.shared_edits import opened
from test_admin_base import AdminBase

API = '/api/admin/homes/questions'
HOME, COAST, HILLS = (12, 12), (40, 40), (-35, 35)
TABLES = ('edits', 'photo_stacks', 'event_cover_vote', 'series', 'event_series_choices', 'automatic_cover', 'photo_hold')


class TripAnswers(AdminBase):
    uploads = True

    def setUp(self):
        super().setUp()
        from hosting.uploads import save_homes
        self.login()
        self.db = self.server.uploads.db
        self.server.uploads.processing_handlers.clear()
        save_homes(self.db, {'homes': [{'id': 'nest', 'name': 'Hillview', 'place': 'Hillview', 'lat': 12, 'lon': 12}],
                             'grouping': {'weeklyHomeGroups': True, 'awayKm': 60, 'bridgeKm': 300}})

    def shot(self, name, date, where=None, **more):
        place = dict(lat=where[0], lon=where[1]) if where else {}
        return dict(id='upload-' + name, date=date if 'T' in date else date + 'T10:00:00', thumb='/t/' + name, preview='/p/' + name,
                    src='/s/' + name, people=['Jo'], **place, **more)

    def put(self, name, *photos, **more):
        key, days = 'uploaded-event-' + name, sorted(p['date'][:10] for p in photos)
        event = dict(dict(id=key, title='Old name', titleSource='auto', kind='day', place='', notes='', start=days[0], end=days[-1],
                          photos=list(photos), cover=photos[0]['id'], hiddenPhotos=[]), **more)
        with opened(self.db) as db:
            db.execute('INSERT INTO upload_events VALUES(?,?)', (key, json.dumps(event)))
        return key

    def elsewhere(self):
        """Events that a grouping of today would make differently, in the ways of a real album."""
        self.put('mon', self.shot('mon', '2018-01-08', HOME))                     # two short home events of one week
        self.put('wed', self.shot('wed', '2018-01-10', HOME))
        self.put('june', self.shot('j1', '2018-06-01', HILLS), self.shot('j2', '2018-06-02', HILLS), kind='trip')
        self.put('later', self.shot('j3', '2018-06-03', HILLS), kind='trip')      # it came later and would join June now
        self.put('place', self.shot('p1', '2018-08-01', HILLS), self.shot('p2', '2018-08-01', HILLS))    # home was elsewhere then

    def coast(self, **more):
        """A trip with a name that a person gave, and three photos without a place on its days."""
        self.put('coast', self.shot('x', '2018-02-01', COAST), self.shot('y', '2018-02-02', COAST), kind='trip',
                 **dict(dict(title='Tide pools', titleSource='manual'), **more))
        self.put('wait', *(self.shot(n, '2018-02-01T1%d:00:00' % i) for i, n in enumerate('abc')))

    def events(self):
        with opened(self.db) as db:
            return {i: json.loads(raw) for i, raw in db.execute('SELECT id,payload FROM upload_events')}

    def rest(self):
        """What people did to the events, byte for byte."""
        with opened(self.db) as db:
            return {t: db.execute(f'SELECT * FROM {t} ORDER BY 1,2').fetchall() for t in TABLES}

    def where(self):
        return {p['id'][7:]: i.removeprefix('uploaded-event-') for i, e in self.events().items() for p in e['photos']}

    def questions(self):
        code, page = self.request(API)
        self.assertEqual(code, 200, page)
        return page

    def answer(self, photo=None, choice=None, expected=200):
        page = self.questions()
        body = dict(version=page['version'], **(dict(photo='upload-' + photo, choice=choice) if photo else dict(all=True)))
        code, done = self.request(API + '/apply', body)
        self.assertEqual(code, expected, done)
        return done

    def undo(self, done):
        code, answer = self.request(API + '/undo', dict(undo=done['undo']))
        self.assertEqual(code, 200, answer)

    def moved(self, before, expected, marked=()):
        """Exactly these photos moved. Every event that neither had nor got one of them is as it was stored.
        `marked`: photos that stayed in their event and now carry the answer."""
        after, was = self.where(), {p['id'][7:]: i.removeprefix('uploaded-event-') for i, e in before.items() for p in e['photos']}
        self.assertEqual({p: e for p, e in after.items() if was[p] != e}, expected)
        self.assertEqual(after.keys(), was.keys())
        touched = {'uploaded-event-' + e for p, new in expected.items() for e in (was[p], new)}
        touched |= {'uploaded-event-' + was[p] for p in marked}
        now = self.events()
        self.assertEqual({i: e for i, e in before.items() if i not in touched}, {i: e for i, e in now.items() if i not in touched})

    def test_one_answer_and_all_with_other_events_that_would_change(self):
        self.elsewhere()
        self.coast()
        start = self.events()
        one = self.answer('a', 'kept:uploaded-event-coast')
        self.moved(start, {'a': 'coast'})
        middle = self.events()
        every = self.answer()
        self.assertEqual((one['changed'], every['changed']), (1, 2))
        self.moved(middle, {'b': 'coast', 'c': 'coast'})
        self.undo(every)
        self.assertEqual(self.events(), middle)

    def test_the_trip_itself_would_be_built_differently_today(self):
        self.elsewhere()
        # One stay at the coast that is stored in two parts, because its second day came later.
        self.put('first', self.shot('x', '2018-02-01', COAST), self.shot('y', '2018-02-01', COAST), kind='trip', title='Coast · 1 Feb 2018')
        self.put('second', self.shot('z', '2018-02-02', COAST), kind='trip')
        self.put('wait', self.shot('a', '2018-02-01T11:00:00'), self.shot('b', '2018-02-02T11:00:00'))
        start = self.events()
        rows = {r['photo']: [o['key'] for o in r['options']] for r in self.questions()['rows']}
        self.assertEqual(rows, {'upload-a': ['x'], 'upload-b': ['x']})     # one trip in the plan
        done = self.answer()
        self.assertEqual((done['changed'], done['problems']), (2, []))
        self.moved(start, {'a': 'first', 'b': 'second'})     # each goes to the part that holds its day
        self.assertEqual([p['id'] for p in self.events()['uploaded-event-first']['photos']], ['upload-x', 'upload-y', 'upload-a'])
        self.undo(done)
        self.assertEqual(self.events(), start)

    def test_home_and_its_own_event_move_one_photo(self):
        self.elsewhere()
        self.coast()
        start = self.events()
        home = self.answer('a', 'home')
        week = self.where()['a']
        self.assertRegex(week, '^week-.*-2018-01-29$')
        self.moved(start, {'a': week})
        self.assertEqual(self.events()['uploaded-event-' + week]['kind'], 'day')
        middle = self.events()
        self.answer('b', 'home')     # the week is there now
        self.moved(middle, {'b': week})
        middle = self.events()
        own = self.answer('c', 'own')     # it is alone in its event already
        self.moved(middle, {}, 'c')
        self.assertEqual(self.events()['uploaded-event-wait']['photos'][0]['groupChoice'], 'separate')
        self.assertEqual(self.questions()['total'], 0)
        self.undo(own)
        self.assertEqual(self.events(), middle)
        self.assertTrue(home['undo'])

    def test_its_own_event_leaves_the_others_and_undo_brings_back_what_people_did(self):
        self.elsewhere()
        self.coast(hiddenPhotos=['upload-y'])
        with opened(self.db) as db:
            db.execute("INSERT INTO photo_stacks(id,event,cover,alternate,batch,members) VALUES('s','uploaded-event-coast','upload-x','upload-y','',?)",
                       (json.dumps(['upload-x', 'upload-y']),))
            db.execute("INSERT INTO event_cover_vote(event,photo,delta,actor) VALUES('uploaded-event-coast','upload-x','{}','Jo')")
        start, rest = self.events(), self.rest()
        for photo, choice in (('b', 'own'), ('b', 'home'), ('b', 'kept:uploaded-event-coast')):
            done = self.answer(photo, choice)
            self.assertEqual(done['changed'], 1)
            now = self.events()
            self.assertEqual({p: e for p, e in self.where().items() if p in 'acxy'}, dict(a='wait', c='wait', x='coast', y='coast'))
            self.assertEqual(now['uploaded-event-coast']['title'], 'Tide pools')
            self.assertEqual(len(now), len(start) + (choice in ('own', 'home')))
            self.assertEqual(self.rest(), rest)
            self.undo(done)
            self.assertEqual((self.events(), self.rest()), (start, rest))

    def test_home_without_weeks(self):
        from hosting.uploads import save_homes
        save_homes(self.db, {'homes': [{'id': 'nest', 'name': 'Hillview', 'place': 'Hillview', 'lat': 12, 'lon': 12}],
                             'grouping': {'weeklyHomeGroups': False, 'awayKm': 60, 'bridgeKm': 300}})
        self.elsewhere()
        self.coast()
        self.put('hearth', self.shot('h', '2018-02-01', HOME))
        start = self.events()
        self.answer('a', 'home')
        self.moved(start, {'a': 'hearth'})

    def test_photos_that_are_stored_inside_their_trip_are_answered_one_by_one(self):
        # They were put there without a question. The first answer keeps the trip as it is; the others stay open.
        self.elsewhere()
        self.put('stay', self.shot('x', '2018-02-01', COAST), self.shot('y', '2018-02-01', COAST),
                 *(self.shot(n, '2018-02-01T1%d:00:00' % i) for i, n in enumerate('abc', 1)))
        start = self.events()
        self.answer('a', 'x')
        self.moved(start, {}, 'a')
        self.assertEqual(self.events()['uploaded-event-stay']['kind'], 'trip')
        rows = {r['photo']: (r['protected'], [o['key'] for o in r['options']]) for r in self.questions()['rows']}
        self.assertEqual(rows, {f'upload-{n}': (False, ['kept:uploaded-event-stay']) for n in 'bc'})
        middle = self.events()
        self.answer('b', 'home')
        self.assertRegex(self.where()['b'], '^week-.*-2018-01-29$')
        self.moved(middle, {'b': self.where()['b']})
        done = self.answer()
        self.assertEqual((done['changed'], self.questions()['total']), (1, 0))
        self.undo(done)
        self.assertEqual([r['photo'] for r in self.questions()['rows']], ['upload-c'])

    def test_a_photo_that_cannot_be_placed_says_why_and_the_others_go_in(self):
        self.elsewhere()
        self.coast()
        # A trip whose photos are still in one event with photos from home.
        self.put('mix', self.shot('m1', '2018-03-01', HILLS), self.shot('m2', '2018-03-01', HILLS), self.shot('m3', '2018-03-01', HOME))
        self.put('lost', self.shot('q', '2018-03-01T12:00:00'))
        start = self.events()
        done = self.answer()
        self.assertEqual((done['changed'], done['skipped']), (3, 1))
        self.assertEqual([(p['photo'], p['date'][:10]) for p in done['problems']], [('upload-q', '2018-03-01')])
        self.assertIn('together with photos from home', done['problems'][0]['error'])
        self.moved(start, dict.fromkeys('abc', 'coast'))
        middle = self.events()
        self.assertEqual([r['photo'] for r in self.questions()['rows']], ['upload-q'])
        one = self.answer('q', 'm1', 400)
        self.assertEqual((one['error'], one['problems']), (done['problems'][0]['error'], done['problems']))
        self.assertEqual(self.events(), middle)
        self.answer('q', 'own')     # the other choices still work
        self.assertEqual(self.questions()['total'], 0)

    def test_the_other_trips_and_titles_stay(self):
        self.elsewhere()
        self.put('stay', self.shot('x', '2018-02-01', COAST), self.shot('y', '2018-02-03', COAST), kind='trip', title='Coast · 1–3 Feb 2018')
        self.put('wait', self.shot('a', '2018-02-01T11:00:00'), self.shot('b', '2018-02-05'), title='Family days · 1–5 February 2018')
        self.answer('a', 'x')
        event = self.events()['uploaded-event-stay']
        self.assertEqual((event['title'], event['start'], event['end']), ('Coast · 1–3 Feb 2018', '2018-02-01', '2018-02-03'))
        left = self.events()['uploaded-event-wait']     # its days follow the photos that are left
        self.assertEqual([left[k] for k in ('start', 'end', 'cover', 'title')],
                         ['2018-02-05', '2018-02-05', 'upload-b', 'Family days · 5 February 2018'])

    def test_undo_takes_a_photo_out_of_a_home_week_with_a_cover_vote(self):
        self.elsewhere()
        self.coast()
        self.answer('a', 'home')
        with opened(self.db) as db:
            db.execute("INSERT INTO event_cover_vote(event,photo,delta,actor) VALUES(?,'upload-a','{}','Jo')",
                       ('uploaded-event-' + self.where()['a'],))
        start, rest = self.events(), self.rest()
        done = self.answer('b', 'home')
        self.moved(start, {'b': self.where()['a']})
        self.undo(done)
        self.assertEqual((self.events(), self.rest()), (start, rest))


if __name__ == '__main__':
    unittest.main()
