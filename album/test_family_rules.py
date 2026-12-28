"""Two albums in one process, each with its own family: their names, homes and settings never mix (hosting/family_rules.py).

The families are made to get in each other's way: "Anna" is another person in each of them, and the home of one is the
place where the other was on a trip."""
from contextlib import closing
import hashlib
import http.client
import io
import json
from pathlib import Path
import pkgutil
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

import album_config
import hosting
from hosting import trip_places, uploads as rules
from hosting.shared_edits import serve
from hosting.uploads import find_series
from hosting.video_names import choices
from test_admin_base import admin_cookie
from test_uploads import checked, photo, photo_at

HERE, THERE = (10.0, 10.0), (40.0, 40.0)


def member(ident, name, *aliases):
    return {'id': ident, 'name': name, 'aliases': list(aliases)}


def home(name, place):
    return {'id': name.lower(), 'name': name, 'place': f'{name}, Homeland', 'lat': place[0], 'lon': place[1], 'from': None, 'until': None}


def family(language, homes, members, **grouping):
    """The settings that the service reads for a made-up family. The site build leaves out where home is; a checkout has it."""
    data = json.loads((Path(__file__).parent / 'fixtures/small-family.json').read_text(encoding='utf-8'))
    data['site'].update(sourceLanguage=language, languages=['en', 'uk'], title={'en': 'Our Days', 'uk': 'Наші дні'}, caption={'en': 'Album', 'uk': 'Альбом'})
    return {**album_config.Config({**data, 'homes': homes, 'members': members, 'grouping': grouping}).service(), 'homes': homes, 'grouping': grouping}


LANTERN = family('en', [home('Hometown', HERE)], [member('anna', {'en': 'Anna'}, 'Anna'), member('ben', {'en': 'Ben'}, 'Ben')],
                 awayKm=60, bridgeKm=300, coastKm=25, weeklyHomeGroups=True)
HARBOUR = family('uk', [home('Faraway', THERE)], [member('nora', {'uk': 'Нора', 'en': 'Nora'}, 'Нора', 'Anna'), member('lea', {'uk': 'Лея', 'en': 'Lea'}, 'Лея', 'Lea')],
                 awayKm=90, bridgeKm=50, coastKm=200, weeklyHomeGroups=False)
FAMILIES = {'lantern': LANTERN, 'harbour': HARBOUR}


class TwoFamilies(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        self.enterContext(patch.object(trip_places, 'gazetteer', lambda path=None: None))      # the places are invented
        self.servers = {}
        for name, family in FAMILIES.items():                   # both are open from here on, `harbour` came last
            self.servers[name] = self.open(Path(tmp.name) / name, family)
        self.lantern, self.harbour = (self.servers[name].uploads for name in FAMILIES)

    def open(self, web, family):
        """An album with six photos of "Anna" at (40, 40), as one trip."""
        (web / 'assets').mkdir(parents=True)
        (web / 'media').mkdir()
        (web / 'media/base.jpg').write_bytes(photo(1))
        shots = [{'id': f'trip-{n}', **dict.fromkeys(('src', 'preview', 'thumb'), '/media/base.jpg'), 'date': f'2015-09-1{n}T10:00:00',
                  'place': 'Far city, Farland', 'country': 'Farland', 'people': ['Anna'], 'selections': [], 'lat': THERE[0], 'lon': THERE[1]} for n in range(6)]
        trip = {'id': 'trip', 'title': 'Far city', 'place': 'Far city, Farland', 'kind': 'trip', 'start': '2015-09-10', 'end': '2015-09-15',
                'cover': 'trip-0', 'photos': shots}
        square = [[[5, 5], [15, 5], [15, 15], [5, 15], [5, 5]]]
        for path, content in {'world.json': {'features': [{'properties': {'name': 'Homeland'}, 'geometry': {'type': 'Polygon', 'coordinates': square}}]},
                              'assets/manifest.json': {'schema': 2, 'years': [{'year': '2015', 'url': '/assets/2015.json'}]},
                              'assets/2015.json': {'events': [trip]}, 'family-settings.json': family}.items():
            (web / path).write_text(json.dumps(content), encoding='utf-8')
        (web / 'index.html').write_text('<html data-album-url="/assets/manifest.json">', encoding='utf-8')
        server = serve(web, web.parent / f'{web.name}.sqlite3', 0, hosts={'127.0.0.1'}, uploads=True)
        server.uploads.available, server.uploads.ocr_function = True, lambda path: {'suspected': False, 'reason': ''}
        thread = threading.Thread(target=server.serve_forever, args=(.02,), daemon=True)
        thread.start()
        self.addCleanup(lambda: (server.shutdown(), thread.join(), server.server_close(), server.uploads.close()))
        return server

    def ask(self, name, path, payload=None):
        server = self.servers[name]
        with closing(http.client.HTTPConnection('127.0.0.1', server.server_port, timeout=20)) as connection:
            connection.request('GET' if payload is None else 'POST', path, None if payload is None else json.dumps(payload),
                               {'Cookie': admin_cookie(server), 'Content-Type': 'application/json'})
            answer = connection.getresponse()
            body = json.loads(answer.read())
        self.assertEqual(answer.status, 200, body)
        return body

    def send(self, store, seed, place, *members, target='trip'):
        """Put one new photo into an event. Returns it as the album shows it."""
        batch = store.create({'title': 'New', 'place': '', 'target': target, 'kind': 'day'})['id']
        content = photo_at(seed, '2015-09-12T19:00:00', place)
        ident = store.receive(batch, hashlib.sha256(content).hexdigest(), 'p.jpg', io.BytesIO(content), len(content))['id']
        store.process_one()
        checked(store, batch)
        store.publish(batch, {'photos': [{'id': ident, 'members': list(members), 'date': '2015-09-12T19:00:00', 'differentPhoto': True}]})
        return next(p for event in store.events() for p in event['photos'] if p['id'] == 'upload-' + ident)

    def test_a_name_means_the_person_of_this_album(self):
        said = {'people': ['Anna', 'Ben', 'Лея'], 'selections': []}
        self.assertEqual(self.lantern.family_rules.family(said), ['anna', 'ben'])
        self.assertEqual(self.harbour.family_rules.family(said), ['lea', 'nora'])
        facets = {name: self.ask(name, '/api/library')['years'][0]['facets'] for name in FAMILIES}
        self.assertEqual({name: list(found['Farland']) for name, found in facets.items()}, {'lantern': ['anna'], 'harbour': ['nora']})

    def test_only_a_member_of_this_album_can_be_named(self):
        self.assertEqual(self.send(self.lantern, 3, THERE, 'anna')['people'], ['Anna'])
        self.assertEqual(self.send(self.harbour, 3, HERE, 'nora')['people'], ['Нора'])
        for store, seed, stranger in ((self.lantern, 5, 'nora'), (self.harbour, 5, 'anna')):
            with self.assertRaisesRegex(ValueError, 'Tag the people'):
                self.send(store, seed, None, stranger)

    def test_names_inside_a_photo_are_read_with_this_family(self):
        inside, found = {(2, 25): ['Anna'.encode(), 'Лея'.encode(), b'Stranger']}, []
        from hosting import upload_hints
        with patch.object(upload_hints.IptcImagePlugin, 'getiptcinfo', return_value=inside):
            for store, who in ((self.lantern, 'ben'), (self.harbour, 'lea')):
                self.send(store, 3, THERE if store is self.lantern else HERE, who)
                with closing(store.connect()) as db:
                    found += [json.loads(said)['people'] for said, in db.execute('SELECT payload FROM upload_files')]
        self.assertEqual(found, [['Anna'], ['Anna', 'Лея']])

    def test_a_trip_is_away_from_the_home_of_this_family(self):
        with self.assertRaises(rules.TripDoubt) as refused:         # taken at home, during a trip to the other place
            self.send(self.lantern, 7, HERE, 'anna')
        self.assertEqual(list(refused.exception.photos.values()), ['home'])
        self.send(self.lantern, 9, THERE, 'anna')
        self.send(self.harbour, 7, HERE, 'nora')                    # here the "trip" was taken at home, so it is not judged
        self.assertEqual([[h['lat'] for h in store.trip_settings()[0]] for store in (self.lantern, self.harbour)], [[10.0], [40.0]])

    def test_new_photos_are_placed_by_the_settings_of_this_album(self):
        self.assertEqual([(store.trip_settings()[1], *store.group_settings()) for store in (self.lantern, self.harbour)],
                         [(60, 300, True), (90, 50, False)])
        offshore = {'lat': 10.0, 'lon': 16.0}                       # some 110 km from the coast of Homeland
        self.assertEqual([store.country(offshore) for store in (self.lantern, self.harbour)], ['', 'Homeland'])
        shots = [{'id': f'upload-{n}', 'date': f'2019-05-0{n}T10:00:00', 'people': [], 'lat': HERE[0], 'lon': HERE[1]} for n in (7, 8)]
        kinds = [[(g['kind'], len(g['photoIds'])) for g in store.auto_groups([dict(p) for p in shots], 'x')] for store in (self.lantern, self.harbour)]
        self.assertEqual(kinds[0], [('day', 2)])                    # one week at home
        self.assertEqual(kinds[1], [('trip', 2)])                   # the same place is far away for the other family

    def test_a_series_needs_the_same_people_of_this_family(self):
        """"Anna" and "Нора" are two people in one album and one person in the other."""
        shots = [{'id': f's{n}', 'date': f'2019-05-07T10:00:0{n}', 'people': [name]} for n, name in enumerate(('Anna', 'Нора', 'Anna'))]
        prints = {p['id']: {'hash': 'a' * 16, 'rgb': [110] * 768, 'ratio': 1} for p in shots}
        found = [[s['photos'] for s in find_series([{'id': 'e', 'photos': shots}], prints, store.family_rules.family)] for store in (self.lantern, self.harbour)]
        self.assertEqual(found[1], [['s0', 's1', 's2']])
        self.assertNotEqual(found[0], found[1])

    def test_videos_know_the_people_of_this_album(self):
        said = {'keepOut': ['anna', 'nora']}
        self.assertEqual(self.lantern.videos.kept_out(said), {'keepOut': ['anna'], 'keepOutOthers': True})
        self.assertEqual(self.harbour.videos.kept_out(said), {'keepOut': ['nora'], 'keepOutOthers': True})
        everybody = LANTERN['members'] + HARBOUR['members']
        self.assertEqual([[m['id'] for m in choices(everybody, store.family_rules.members)] for store in (self.lantern, self.harbour)],
                         [['anna', 'ben'], ['nora', 'lea']])

    def test_a_change_on_one_admin_page_stays_in_that_album(self):
        page = self.ask('lantern', '/api/admin/members')
        members = [{key: m[key] for key in ('id', 'name', 'aliases')} for m in page['members']]
        before = dict(self.harbour.family_rules.members), dict(self.harbour.family_rules.aliases)
        self.ask('lantern', '/api/admin/members', {'members': [*members, member('mia', {'en': 'Mia'}, 'Lea')]})
        self.assertEqual(self.lantern.family_rules.family({'people': ['Lea']}), ['mia'])
        self.assertEqual((self.harbour.family_rules.members, self.harbour.family_rules.aliases), before)
        self.assertEqual(self.harbour.family_rules.family({'people': ['Lea']}), ['lea'])
        self.assertEqual(self.send(self.lantern, 11, THERE, 'mia')['people'], ['Mia'])

    def test_no_module_keeps_a_family(self):
        """What a module remembers belongs to every album of the process."""
        self.send(self.lantern, 13, THERE, 'ben')
        self.send(self.harbour, 13, HERE, 'lea')
        seen = 0
        for found in pkgutil.iter_modules(hosting.__path__):
            module = sys.modules.get('hosting.' + found.name)
            classes = [value for value in vars(module).values() if isinstance(value, type) and value.__module__ == module.__name__] if module else []
            for place in [module, *classes] if module else ():
                for name, value in vars(place).items():
                    if not name.startswith('__') and isinstance(value, (dict, list, tuple, set, frozenset, str)):
                        seen += 1
                        for word in ('Нора', 'Лея', 'Hometown, Homeland', 'Faraway'):
                            self.assertNotIn(word, repr(value), f'{place.__name__}.{name} belongs to the whole process, not to one album')
        self.assertGreater(seen, 100)


if __name__ == '__main__':
    unittest.main()
