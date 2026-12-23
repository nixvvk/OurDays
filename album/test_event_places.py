"""An event without a place takes the one its photos were taken at. All places and people here are invented."""
import unittest
from unittest.mock import patch

import test_uploads
from hosting import trip_places, uploads

HOMES = [{'id': 'h', 'name': 'Home', 'place': 'Hometown, Homeland', 'lat': 10.0, 'lon': 10.0, 'from': '0001-01-01', 'until': '9999-12-31'}]
CITIES = trip_places.Gazetteer({'cities': [['Seaside', '', 40.0, -30.0, 'XA', '01', 50000], ['Hillside', '', 44.0, -30.0, 'XB', '01', 50000]],
                                'regions': {}})


def shot(name, at=None, country='', **more):
    return {'id': name, 'date': '2015-09-12T10:00:00', 'country': country, **({'lat': at[0], 'lon': at[1]} if at else {}), **more}


class FromPhotos(unittest.TestCase):
    def place(self, photos, homes=(), place=uploads.PLACE_UNSET, gaz=CITIES, **more):
        event = {'id': 'e', 'place': place, 'photos': photos, **more}
        before = [dict(p) for p in photos]
        with patch.object(trip_places, 'gazetteer', lambda path=None: gaz):
            trip_places.from_photos([event], list(homes))
        self.assertEqual(photos, before, 'No photo gets coordinates or a place that it did not have')
        return event['place']

    def test_a_few_located_photos_name_the_event_for_all(self):
        self.assertEqual(self.place([shot('a', (40.01, -30.0)), shot('b'), shot('c'), shot('d')]), 'Seaside')
        self.assertEqual(self.place([shot('a', (40.0, -30.0)), shot('b', (40.01, -30.01)), shot('c', (44.0, -30.0))]), 'Seaside', 'most of them')
        for unset in ('', uploads.NO_LOCATION):
            self.assertEqual(self.place([shot('a', (40.0, -30.0))], place=unset), 'Seaside')

    def test_at_home_the_family_name_of_the_home_wins(self):
        self.assertEqual(self.place([shot('a', (10.01, 10.0)), shot('b', (10.0, 10.01)), shot('c')], HOMES), 'Hometown, Homeland')
        self.assertEqual(self.place([shot('a', (10.01, 10.0)), shot('b', (40.0, -30.0)), shot('c', (40.0, -30.0))], HOMES), 'Seaside')

    def test_the_country_is_the_last_answer(self):
        far = [shot('a', (0.5, 60.0), 'Farland'), shot('b', (0.5, 61.0), 'Farland'), shot('c', (20.0, 80.0), 'Otherland')]
        self.assertEqual(self.place(far), 'Farland')
        self.assertEqual(self.place([shot('a', (40.0, -30.0), 'Farland')], gaz=None), 'Farland', 'without the place list')

    def test_nothing_is_invented_and_no_hidden_photo_tells(self):
        self.assertEqual(self.place([shot('a'), shot('b')]), uploads.PLACE_UNSET)
        self.assertEqual(self.place([shot('a', (0, 0))]), uploads.PLACE_UNSET)
        self.assertEqual(self.place([shot('a', (40.0, -30.0)), shot('b')], hiddenPhotos=['a']), uploads.PLACE_UNSET)
        self.assertEqual(self.place([shot('a', (40.0, -30.0))], deleted=True), uploads.PLACE_UNSET)
        self.assertEqual(self.place([shot('a', (40.0, -30.0))], place='Grandma'), 'Grandma')


class InTheAlbum(unittest.TestCase):
    def setUp(self):
        self.base = test_uploads.TripRuleTests('event')
        self.base.setUp()
        self.addCleanup(self.base.tearDown)

    def test_an_event_that_began_without_a_place_gets_it_with_its_first_located_photo(self):
        base, store = self.base, self.base.store
        first, _, payload = base.upload(21, '2015-10-03', base.ids[:1], target='')
        store.publish(first, payload)
        event = next(e for e in store.events() if e['start'] == '2015-10-03')
        self.assertIn(event['place'], ('', uploads.PLACE_UNSET))
        second, _, payload = base.upload(22, '2015-10-03', base.ids[:1], base.HOME, target=event['id'])
        store.publish(second, payload)
        event = base.event(event['id'])
        self.assertEqual((len(event['photos']), event['place']), (2, 'Hometown, Homeland'))
        self.assertEqual(sum('lat' in p for p in event['photos']), 1)
        with uploads.closing(store.connect()) as db:
            stored = db.execute('SELECT payload FROM upload_events WHERE id=?', (event['id'],)).fetchone()[0]
        self.assertNotIn('placeFrom', stored)


if __name__ == '__main__':
    unittest.main()
