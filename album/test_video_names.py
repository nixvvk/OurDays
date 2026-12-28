"""A video is found by the people in it, everywhere a photo is: the filter of the album and the TV, its counts, "On this day",
highlights and the page of a person for administrators. Invented people; see test_videos_base.py."""
from contextlib import closing
import json
import unittest

from hosting import video_people
from test_video_people import PATH, vector
from test_video_places import HOME, Placing


class NameTests(Placing):
    view = 'tagged'

    def setUp(self):
        super().setUp()
        self.video = self.ready(where=HOME)
        self.finish(members=[], recognize=True)
        self.decide('allow', self.video)
        self.settled(self.video, 'published')
        both = [self.store.family_rules.members[self.member], self.store.family_rules.members[self.other]]
        self.event('plain', [self.photo(n, f'2026-07-1{n}T10:00:00', people=both) for n in range(8)])    # a highlight is mostly photos
        self.id = 'upload-' + self.video

    def name(self, *members):
        """Names that come later, or are taken away: they are written into the event."""
        with closing(self.store.connect()) as db, db:
            for table in ('upload_events', 'upload_folders'):
                for ident, payload in db.execute(f'SELECT id,payload FROM {table}').fetchall():
                    event = json.loads(payload)
                    for item in event['photos']:
                        if item['id'] == self.id:
                            item['people'] = [self.store.family_rules.members[member] for member in members]
                    db.execute(f'UPDATE {table} SET payload=? WHERE id=?', (json.dumps(event), ident))

    def get(self, path):
        status, body, _ = self.fetch(path)
        self.assertEqual(status, 200, body)
        return json.loads(body)

    def page(self, member):
        status, answer = self.admin(f'/api/admin/recognition/results/{member}?view={self.view}')
        self.assertEqual(status, 200, answer)
        return answer['photos']

    def found(self, member):
        """Which ways lead from this person to the video."""
        year, = self.get('/api/library')['years']
        named = lambda facets: sum(n for people in facets.values() for key, n in people.items() if member in key.split(','))
        listed = lambda path: any(item['id'] == self.id and self.store.family_rules.members[member] in item['people']
                                  for event in self.get(path)['events'] for item in event['photos'])
        status, show = self.admin('/api/admin/highlights', {'people': [member]})
        self.assertEqual(status, 200, show)
        return {'count': named(year.get('videoFacets', {})), 'year': listed(year['url']), 'day': listed('/api/on-this-day?date=2027-07-04'),
                'highlight': any(item['photo'] == self.id for item in show['items']), 'page': any(card['photo'] == self.id for card in self.page(member))}

    def test_every_way_follows_a_name_that_comes_later_or_goes(self):
        here = lambda member: set(self.found(member).values())
        self.assertEqual((here(self.member), here(self.other)), ({0}, {0}))
        self.name(self.member)
        self.assertEqual((here(self.member), here(self.other)), ({1}, {0}), self.found(self.member))
        self.name(self.member, self.other)
        self.assertEqual((here(self.member), here(self.other)), ({1}, {1}))
        self.name(self.other)
        self.assertEqual((here(self.member), here(self.other)), ({0}, {1}))

    def test_a_name_from_a_passed_check_is_everywhere_and_goes_when_it_is_turned_off(self):
        ways = lambda: set(self.found(self.member).values())
        with closing(self.store.connect()) as db, db:
            video_people.save(db, self.video, [(1, 500, vector(0), b'crop', 1)])
            face, = db.execute('SELECT id FROM video_face').fetchone()
            db.execute("INSERT INTO video_check(member,state,total,planned) VALUES(?,'passed',120,104)", (self.member,))
            db.execute('INSERT INTO video_draw(round,face,video,position) VALUES(1,?,?,110)', ( face, self.video))
            db.execute('INSERT INTO person_birthday VALUES(?,?)', (self.member, '1980-01-01'))
        self.view = 'found'
        self.assertEqual(ways(), {0})
        turn = lambda on: self.assertEqual(self.admin(PATH, {'action': 'toggle', 'member': self.member, 'on': on})[0], 200)
        turn(True)
        self.assertEqual(ways(), {1}, self.found(self.member))
        with closing(self.store.connect()) as db:           # nothing is written into the event
            self.assertNotIn(self.store.family_rules.members[self.member], str([item for event in self.store.events(db) for item in event['photos'] if item['id'] == self.id]))
        turn(False)
        self.assertEqual(ways(), {0})
        turn(True)
        for born, expected in (('2020-01-01', {0}), ('2027-01-01', {0}), ('1980-01-01', {1})):      # a child changes, so it needs a confirmed year nearby
            with closing(self.store.connect()) as db, db:
                db.execute('UPDATE person_birthday SET born=?', (born,))
            self.assertEqual(ways(), expected, born)

    def test_the_page_of_a_person_plays_the_video(self):
        self.name(self.member)
        card, = [card for card in self.page(self.member) if card['photo'] == self.id]
        self.assertEqual((card['media'], card['seconds'], card['canRemove']), ('video', 8.0, False))
        for path in (card['thumb'], card['play']):
            self.assertEqual(self.as_admin(path)[0], 200, path)
        self.assertNotIn('play', next(card for card in self.page(self.member) if card['photo'] != self.id))


if __name__ == '__main__':
    unittest.main()
