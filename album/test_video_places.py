"""Videos in events: hosting/video_places.py. An invented family with a home at 10,10 and a trip to 40,40."""
from contextlib import closing
import json
import unittest
from unittest.mock import patch

from hosting import trip_places, uploads, video_places
from test_video_review import PRIVATE, Reviewing

HOME, AWAY = {'lat': 10.0, 'lon': 10.0}, {'lat': 40.0, 'lon': 40.0}
SETTINGS = {'homes': [{'id': 'hometown', 'name': 'Hometown', 'place': 'Hometown, Homeland', 'lat': 10.0, 'lon': 10.0, 'from': None, 'until': None}],
            'grouping': {'awayKm': 60, 'bridgeKm': 300, 'weeklyHomeGroups': True}}


class Placing(Reviewing):
    def setUp(self):
        super().setUp()
        self.enterContext(patch.object(trip_places, 'gazetteer', lambda path=None: None))       # the places are invented
        uploads.save_homes(self.root / 'album.sqlite3', SETTINGS)
        self.member = sorted(self.store.family_rules.members)[0]
        self.other = sorted(self.store.family_rules.members)[1]

    def ready(self, client='v-1', day='2026-07-04T20:30:00', where=None, batch=None, status='ready', **details):
        return self.held(client, status, batch, date=day, width=1280, height=720, **(where or {}), **details)

    def photo(self, number, day, where=None, event='photos', **more):
        item = {'id': f'{event}-{number}', 'src': '/x.jpg', 'preview': '/x.jpg', 'thumb': '/x.jpg', 'date': day, 'place': 'Far city, Farland',
                'country': 'Farland', 'people': [self.store.family_rules.members[self.member]], 'selections': [], **(where or {}), **more}
        return item

    def event(self, ident, photos, **more):
        self.change('INSERT INTO upload_events(id,payload) VALUES(?,?)', ident, json.dumps(
            {'id': ident, 'title': 'Our title', 'place': 'Far city, Farland', 'start': photos[0]['date'][:10], 'end': photos[-1]['date'][:10],
             'kind': 'day', 'cover': photos[0]['id'], 'photos': photos, 'hiddenPhotos': [], 'titleSource': 'person', **more}))

    def trip(self):
        self.event('trip', [self.photo(n, f'2026-07-0{n}T10:00:00', AWAY, 'trip') for n in range(1, 7)], kind='trip', title='Seaside with Anna')

    def finish(self, *clients, batch=None, **said):
        choice = {'members': [self.member], **said}
        return self.ask(f'/api/import/batches/{batch or self.batch}/finish', {'photos': [{'id': client, **choice} for client in clients or ('v-1',)]})

    def added(self, answer, *counts):
        self.assertEqual((answer[0], *(answer[1].get(key) for key in ('added', 'alreadyInAlbum', 'waiting', 'failed'))), (200, *counts), answer)
        return answer[1]['events']

    def where(self, video):
        """The events that list the video."""
        return [event for event in self.store.events() if any(item['id'] == 'upload-' + video for item in event['photos'])]

    def settled(self, video, status):
        self.until(lambda: self.state(video)[0] == status)


class PlaceTests(Placing):
    # --- which event

    def test_a_video_from_home_joins_the_week_and_a_later_one_too(self):
        first = self.ready(where=HOME)
        event, = self.added(self.finish(), 1, 0, 0, 0)
        self.assertEqual((event['id'], event['new'], event['photos']), ('uploaded-event-week-hometown-2026-06-29', True, 1))
        item = self.where(first)[0]['photos'][0]
        base = f'/api/upload-media/{first}/'
        self.assertEqual({key: item[key] for key in ('src', 'preview', 'thumb', 'play', 'media', 'seconds', 'width', 'height', 'date', 'people', 'lat')},
                         {'src': base + 'full', 'preview': base + 'preview', 'thumb': base + 'thumb', 'play': base + 'play', 'media': 'video',
                          'seconds': 8.0, 'width': 1280, 'height': 720, 'date': '2026-07-04T20:30:00', 'people': [self.store.family_rules.members[self.member]], 'lat': 10.0})
        batch = self.new_batch()
        second = self.ready('v-2', '2026-07-03T09:00:00', HOME, batch)
        event, = self.added(self.finish('v-2', batch=batch), 1, 0, 0, 0)
        self.assertEqual((event['new'], [entry['id'] for entry in self.where(first)]), (False, [entry['id'] for entry in self.where(second)]))
        week, = self.where(first)
        self.assertEqual([item['id'] for item in week['photos']], ['upload-' + second, 'upload-' + first], 'in the order of time')
        self.assertEqual(self.fetch(f'/api/upload-media/{first}/play')[0], 200)         # the family can watch it

    def test_a_trip_that_a_person_named_keeps_everything_and_gets_the_video(self):
        self.trip()
        video = self.ready(where=AWAY)
        event, = self.added(self.finish(), 1, 0, 0, 0)
        self.assertEqual((event['id'], event['new']), ('trip', False))
        trip = next(event for event in self.store.events() if event['id'] == 'trip')
        self.assertEqual([trip[key] for key in ('title', 'kind', 'start', 'end', 'cover', 'titleSource')],
                         ['Seaside with Anna', 'trip', '2026-07-01', '2026-07-06', 'trip-1', 'person'])
        self.assertIn('upload-' + video, [item['id'] for item in trip['photos']])

    def test_a_video_far_away_without_an_event_makes_a_trip(self):
        first, second = self.ready(where=AWAY), self.ready('v-2', '2026-07-05T10:00:00', AWAY)
        event, = self.added(self.finish('v-1', 'v-2'), 2, 0, 0, 0)
        self.assertEqual((self.where(first)[0]['kind'], event['photos'], event['new']), ('trip', 2, True))

    def test_two_trips_that_begin_on_one_day_stay_apart(self):
        here, there = self.ready(where=AWAY), self.ready('v-2', status='similar', where={'lat': -30.0, 'lon': 100.0}, **PRIVATE)
        self.added(self.finish('v-1', 'v-2'), 1, 0, 1, 0)
        self.decide('allow', there, privacyChecked=True)
        self.settled(there, 'published')
        self.assertEqual([len(event['photos']) for event in self.where(here) + self.where(there)], [1, 1])
        self.assertNotEqual(self.where(here)[0]['id'], self.where(there)[0]['id'])

    def test_a_video_without_a_place_on_the_days_of_a_trip_is_a_question(self):
        self.trip()
        video = self.ready()
        self.added(self.finish(), 1, 0, 0, 0)
        self.assertNotEqual([event['id'] for event in self.where(video)], ['trip'])
        status, answer = self.admin('/api/admin/homes/questions')
        self.assertEqual(status, 200, answer)
        self.assertIn('upload-' + video, json.dumps(answer))

    def test_a_video_alone_can_be_the_cover_and_a_photo_replaces_it(self):
        self.ready(where=HOME)
        event, = self.added(self.finish(), 1, 0, 0, 0)
        shown = json.loads(self.fetch('/api/library/year/2026')[1])['events'][0]
        self.assertEqual((shown['id'], shown['photos'][0]['media']), (event['id'], 'video'))

    # --- once, and what does not go in

    def test_asking_again_places_nothing_twice(self):
        video = self.ready(where=HOME)
        first = self.finish()
        self.assertEqual(self.finish(), first)
        self.assertEqual(len(self.where(video)[0]['photos']), 1)
        with closing(self.store.connect()) as db:
            self.assertEqual(db.execute('SELECT published FROM upload_batches WHERE id=?', (self.batch,)).fetchone()[0], 1)

    def test_a_stop_in_the_middle_is_repeated(self):
        video = self.ready(where=HOME)
        with patch.object(self.store, '_into_events', side_effect=OSError('stopped')):
            self.assertGreaterEqual(self.finish()[0], 400)
        self.assertEqual((self.state(video)[0], self.where(video)), ('ready', []))
        self.added(self.finish(), 1, 0, 0, 0)

    def test_a_video_the_app_does_not_name_is_not_shown(self):
        named, other = self.ready(where=HOME), self.ready('v-2', where=HOME)
        self.added(self.finish('v-1'), 1, 0, 0, 0)
        self.assertEqual((self.state(other)[0], self.where(other)), ('ready', []))
        self.assertFalse(video_places.place_next(self.store))

    def test_idle_video_reader_rechecks_when_timeline_changes(self):
        from hosting import video_people as vp
        video = self.ready(where=HOME)
        self.finish(members=[], recognize=True)
        self.decide('allow', video)
        self.settled(video, 'published')
        event, = self.where(video)
        hidden = dict(event, hiddenPhotos=['upload-' + video])
        self.change('UPDATE upload_timeline SET payload=? WHERE id=?', json.dumps(hidden), event['id'])
        with patch.object(self.store, 'events', wraps=self.store.events) as events, patch.object(vp, 'scan') as scan:
            for _ in range(60):
                self.assertFalse(vp.read_next(self.store, object()))
            self.assertEqual(events.call_count, 1)
            revision, _ = self.store.videos.face_idle
            self.store.videos.face_idle = revision, 0
            self.assertFalse(vp.read_next(self.store, object()))
            self.assertEqual(events.call_count, 2)
            scan.assert_not_called()
            self.change('UPDATE upload_timeline SET payload=? WHERE id=?', json.dumps(event), event['id'])
            self.assertTrue(vp.read_next(self.store, object()))
            self.assertEqual(scan.call_args.args[2], video)

    def test_video_names_follow_the_existing_event(self):
        from hosting import video_people as vp
        from test_video_people import PATH, vector
        video = self.ready(where=HOME)
        self.finish(members=[], recognize=True)
        self.decide('allow', video)
        self.settled(video, 'published')
        event, = self.where(video)
        self.assertEqual(self.admin(PATH)[1]['unread'], 1)
        with closing(self.store.connect()) as db, db:
            vp.save(db, video, [(1, 200, vector(1), b'crop', 1)])
        face, = self.admin(PATH)[1]['faces']
        self.assertTrue(face['published'])
        self.assertEqual(self.admin(PATH, dict(action='teach', face=face['id'], member=self.member))[0], 200)
        after, = self.where(video)
        self.assertEqual(after['photos'][0]['people'], [self.store.family_rules.members[self.member]])
        after['photos'][0]['people'] = []
        self.assertEqual(after, event)
        self.change("UPDATE upload_timeline SET payload=? WHERE id=?", json.dumps(dict(event, hiddenPhotos=['upload-'+video])), event['id'])
        self.assertFalse(self.admin(PATH)[1]['faces'])
        self.assertEqual(self.admin(PATH, dict(action='teach', face=face['id'], member=self.other))[0], 409)

    def test_a_video_without_names_waits_until_an_administrator_adds_it(self):
        video = self.ready(where=HOME)
        self.added(self.finish(members=[], recognize=True), 0, 0, 1, 0)
        before = self.state(video)
        self.assertEqual((before[0], self.where(video), self.fetch(f'/api/upload-media/{video}/play')[0]), ('similar', [], 404))
        answer = self.waiting()
        self.assertEqual((answer['total'], answer['few'], answer['videos'][0]['unnamed'], self.inbox()), (1, 0, True, 1))
        step = self.decide('allow', video)[1]['batch']
        self.settled(video, 'published')
        item, = self.where(video)[0]['photos']
        self.assertEqual((item['people'], self.waiting()['total'], self.inbox()), ([], 0, 0))
        self.added(self.finish(members=[], recognize=True), 1, 0, 0, 0)     # the app asks again later
        self.assertEqual(self.admin('/api/admin/held/undo', {'batch': step})[0], 200)
        self.assertEqual((self.state(video), self.where(video), self.waiting()['videos'][0]['unnamed']), (before, [], True))

    def test_a_video_that_is_being_prepared_is_a_file_still_waiting(self):
        def point():
            return next(row for row in self.admin('/api/admin/ready')[1]['points'] if row['id'] == 'waiting')
        self.assertEqual((point()['state'], point()['count']), ('done', 0))
        video = self.ready(where=HOME)
        for status in ('receiving', 'received', 'queued', 'processing'):
            self.change('UPDATE video_files SET status=? WHERE id=?', status, video)
            self.assertEqual((point()['state'], point()['count']), ('needs', 1), status)
        self.change("UPDATE video_files SET status='similar' WHERE id=?", video)
        self.assertEqual(point()['state'], 'done', 'it waits for a person now, in Videos to check')

    def inbox(self):
        return self.admin('/api/admin/inbox')[1]['held'].get('video', 0)

    def test_what_the_check_held_comes_first_and_is_one_decision(self):
        plain = self.ready('v-1', where=HOME)
        private, document = self.ready('v-2', where=HOME, status='similar', **PRIVATE), self.ready('v-3', where=HOME, status='document')
        self.added(self.finish('v-1', 'v-2', 'v-3', members=[], recognize=True), 0, 0, 3, 0)
        self.assertEqual([(card['id'], card['unnamed']) for card in self.waiting()['videos']], [(private, False), (document, False), (plain, True)])
        self.assertEqual(self.decide('allow', private)[0], 400, 'somebody has to watch it')
        self.decide('allow', private, privacyChecked=True)
        self.decide('allow', document)
        for video in (private, document):
            self.settled(video, 'published')
        self.assertEqual((self.state(plain)[0], self.waiting()['total']), ('similar', 1))

    def test_an_import_that_asks_for_two_family_members_waits_for_names(self):
        batch = self.new_batch(library='LIB-2', minimumMembers=2)
        plain, private = self.ready(where=HOME, batch=batch), self.ready('v-2', where=HOME, batch=batch, status='similar', **PRIVATE)
        self.added(self.finish('v-1', 'v-2', batch=batch, members=[], recognize=True), 0, 0, 2, 0)
        answer = self.waiting()
        self.assertEqual((answer['total'], answer['few'], [card['id'] for card in answer['videos']], self.inbox()), (1, 1, [private], 1))
        self.decide('allow', private, privacyChecked=True)                  # an administrator can add one, as with photos
        self.settled(private, 'published')
        self.assertEqual((self.state(plain)[0], self.waiting()['few']), ('similar', 1))

    def test_second_distinct_confirmation_places_the_video_once(self):
        from hosting import video_people as vp
        from test_video_people import PATH, vector
        batch = self.new_batch(library='LIB-2', minimumMembers=2)
        video = self.ready(where=HOME, batch=batch)
        self.added(self.finish(batch=batch, members=[], recognize=True), 0, 0, 1, 0)
        with closing(self.store.connect()) as db, db:
            vp.save(db, video, [(1, 100, vector(1), b'a', 1), (2, 200, vector(2), b'b', 2)])
        first, second = self.admin(PATH)[1]['faces']
        def confirm(face, member):
            return self.admin(PATH, dict(action='teach', face=face['id'], member=member))[0]
        self.assertEqual(confirm(first, self.member), 200)
        self.assertEqual(confirm(second, self.member), 200)
        self.assertEqual(self.where(video), [])
        self.assertEqual(self.waiting()['few'], 1)
        self.assertEqual(confirm(second, self.other), 200)
        self.assertIn(self.state(video)[0], ('ready', 'published'))
        self.settled(video, 'published')
        event, = self.where(video)
        item, = event['photos']
        self.assertEqual(set(item['people']), {self.store.family_rules.members[self.member], self.store.family_rules.members[self.other]})
        self.assertEqual(self.waiting()['few'], 0)
        self.assertFalse(video_places.place_next(self.store))

    def test_an_administrator_can_add_one_that_waits_for_two_names(self):
        batch = self.new_batch(library='LIB-2', minimumMembers=2)
        pairs = [self.ready(f'v-{n}', where=HOME, batch=batch) for n in (1, 2)]
        self.finish('v-1', 'v-2', batch=batch, members=[], recognize=True)
        plain, private = self.ready('v-3', where=HOME), self.ready('v-4', where=HOME, status='similar', **PRIVATE)
        self.finish('v-3', 'v-4', members=[], recognize=True)
        before = self.state(pairs[0])
        shown = self.waiting('?few=1')
        self.assertEqual([(card['id'], card['few'], card['unnamed']) for card in shown['videos']],
                         [(private, False, False), (plain, False, True), *((video, True, True) for video in pairs)], 'after all others')
        self.assertEqual((shown['total'], shown['few'], len(self.waiting()['videos']), self.inbox()), (2, 2, 2, 2))
        step = self.decide('allow', pairs[0])[1]['batch']
        self.settled(pairs[0], 'published')
        self.assertEqual((len(self.where(pairs[0])), self.state(pairs[1])[0], self.waiting()['few']), (1, 'similar', 1))
        self.assertEqual(self.admin('/api/admin/held/undo', {'batch': step})[0], 200)
        self.assertEqual((self.state(pairs[0]), self.where(pairs[0]), self.waiting()['few'], self.inbox()), (before, [], 2, 2))
        self.assertEqual(self.decide('dismiss', pairs[1])[0], 200)
        self.assertEqual((self.state(pairs[1])[0], self.waiting()['few']), ('dismissed', 1))

    def test_those_that_wait_for_two_names_have_their_pages(self):
        batch = self.new_batch(library='LIB-2', minimumMembers=2)
        pair = self.ready(where=HOME, batch=batch)
        self.finish(batch=batch, members=[], recognize=True)
        first = self.ready('v-2', where=HOME, status='similar', **PRIVATE)
        with patch('hosting.video_review.PAGE', 1):
            self.assertEqual([card['id'] for card in self.waiting('?few=1&offset=1')['videos']], [pair])
            self.assertEqual([card['id'] for card in self.waiting('?offset=1')['videos']], [first], 'without the question there is no second page')

    def test_a_pet_alone_is_enough(self):
        video = self.ready(where=HOME)
        self.added(self.finish(members=[], pet=True), 1, 0, 0, 0)
        item, = self.where(video)[0]['photos']
        self.assertEqual((item['pet'], item['people']), (True, []))

    def test_deleted_for_good_since_the_check_stays_out(self):
        video = self.ready(where=HOME)
        self.change('INSERT INTO removed_photos(id,sha,at) VALUES(?,?,?)', 'upload-' + 'b' * 32, self.row(video)['sha256'], '2026-07-05')
        self.added(self.finish(), 0, 1, 0, 0)
        self.assertEqual((self.state(video)[0], self.where(video), self.store.videos.target(video, 'play').exists()), ('removed', [], False))

    # --- what an administrator allows

    def test_an_allowed_video_is_placed_with_its_finished_import(self):
        self.trip()
        held, clear = self.ready('v-1', where=AWAY, status='similar', **PRIVATE), self.ready('v-2', where=AWAY)
        self.added(self.finish('v-1', 'v-2'), 1, 0, 1, 0)
        self.assertEqual(self.where(held), [])
        self.assertEqual(self.decide('allow', held, privacyChecked=True)[0], 200)
        self.settled(held, 'published')
        self.assertEqual([event['id'] for event in self.where(held)], ['trip'])
        self.assertEqual(self.where(held)[0]['photos'][-1]['people'], [self.store.family_rules.members[self.member]])
        self.added(self.finish('v-1', 'v-2'), 2, 0, 0, 0)                   # the app asks again later

    def test_undo_takes_a_placed_video_out_again(self):
        held = self.ready(where=HOME, status='similar', **PRIVATE)
        self.added(self.finish(), 0, 0, 1, 0)
        before = self.state(held)
        self.decide('allow', held, privacyChecked=True)
        self.settled(held, 'published')
        last = self.waiting()['last']
        self.assertEqual((last['videos'], last['allowed']), (1, 1))
        self.assertEqual(self.admin('/api/admin/held/undo', {'batch': last['step']})[0], 200)
        self.assertEqual((self.state(held), self.where(held), self.waiting()['total']), (before, [], 1))
        self.assertEqual(self.fetch(f'/api/upload-media/{held}/play')[0], 404)
        self.assertEqual(len([event for event in self.store.events() if event['photos']]), 0, 'its event had nothing else')
        self.decide('allow', held, privacyChecked=True)                     # and once more
        self.settled(held, 'published')

    def test_a_failing_import_holds_up_no_other(self):
        batch = self.new_batch(library='LIB-2')
        first = self.ready(where=HOME, status='similar', **PRIVATE)
        second = self.ready('v-2', where=HOME, status='similar', batch=batch, **PRIVATE)
        self.finish()
        self.finish('v-2', batch=batch)
        self.change("UPDATE video_files SET details=json_set(details,'$.date','not a day') WHERE id=?", first)
        for video in (first, second):
            self.decide('allow', video, privacyChecked=True)
        self.settled(second, 'published')
        self.assertEqual((self.state(first)[0], self.where(first)), ('ready', []))

    # --- a whole import

    def test_hide_restores_a_second_look_left_ready_by_an_earlier_build(self):
        video = self.ready(where=HOME, status='similar', **PRIVATE)
        self.ready('v-2', where=HOME)
        self.finish('v-1', 'v-2')
        with patch.object(video_places, 'place_next', return_value=False):
            details = self.state(video)[1]
            details['secondLook'] = dict(status='similar', privacy='hold', found=details.pop('found'))
            details['privacy'] = 'clear'
            self.change("UPDATE video_files SET status='ready',details=? WHERE id=?", json.dumps(details), video)
            path = '/api/admin/imports/'
            preview = self.admin(path+'preview', dict(batch=self.batch))[1]
            code, result = self.admin(path+'hide', dict(batch=self.batch, ticket=preview['ticket']))
            self.assertEqual(code, 200, result)
            status, details = self.state(video)
            self.assertEqual((status, details['privacy'], details['found']), ('similar', 'hold', PRIVATE['found']))
            self.assertNotIn('secondLook', details)

    def test_a_whole_import_of_videos_is_hidden_and_comes_back(self):
        video = self.ready(where=HOME)
        self.finish()
        listed = self.admin('/api/admin/imports')[1]['imports'][0]
        self.assertEqual((listed['photos'], listed['videos'], listed['undo']), (0, 1, None))
        said = {'batch': self.batch}
        preview = self.admin('/api/admin/imports/preview', said)[1]
        self.assertEqual((preview['count'], preview['shared']), (1, 0))
        status, done = self.admin('/api/admin/imports/hide', {**said, 'ticket': preview['ticket']})
        self.assertEqual((status, done['count']), (200, 1))
        self.assertEqual(self.fetch(f'/api/upload-media/{video}/play')[0], 404)
        self.assertEqual(self.admin('/api/admin/imports/undo', {**said, 'undo': done['undo']})[1]['count'], 1)
        self.assertEqual(self.fetch(f'/api/upload-media/{video}/play')[0], 200)

    def test_a_video_that_another_import_sent_too_stays(self):
        video = self.ready(where=HOME)
        self.finish()
        batch = self.new_batch(library='LIB-2')
        copy = self.ready('v-9', batch=batch, status='duplicate', duplicateOf=video)
        self.assertEqual(self.admin('/api/admin/imports/preview', {'batch': self.batch})[1]['shared'], 0, 'not finished yet')
        self.finish('v-9', batch=batch)
        self.assertEqual(self.state(copy)[0], 'duplicate')
        self.assertEqual({key: self.admin('/api/admin/imports/preview', {'batch': self.batch})[1][key] for key in ('count', 'shared')}, {'count': 0, 'shared': 1})

    def test_an_allowed_video_waits_for_its_import(self):
        held = self.ready(where=HOME, status='similar', **PRIVATE)
        self.decide('allow', held, privacyChecked=True)
        self.assertFalse(video_places.place_next(self.store))
        self.assertEqual(self.where(held), [])
        self.added(self.finish(), 1, 0, 0, 0)

    def test_two_copies_that_waited_together_become_one_video(self):
        first = self.ready(where=HOME, status='similar', **PRIVATE)
        batch = self.new_batch(library='LIB-2')
        second = self.ready('v-9', where=HOME, status='similar', batch=batch, **PRIVATE)
        self.change('UPDATE video_files SET sha256=(SELECT sha256 FROM video_files WHERE id=?),size=(SELECT size FROM video_files WHERE id=?) WHERE id=?', first, first, second)
        for clients, one in ((('v-1',), self.batch), (('v-9',), batch)):
            self.added(self.finish(*clients, batch=one), 0, 0, 1, 0)
        self.decide('allow', second, privacyChecked=True)
        self.settled(second, 'published')
        self.decide('allow', first, privacyChecked=True)
        self.settled(first, 'duplicate')
        self.assertEqual((self.state(first)[1]['duplicateOf'], self.where(first), len(self.where(second))), (second, [], 1))


if __name__ == '__main__':
    unittest.main()
