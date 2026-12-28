"""The list "Faces in videos": hosting/video_people.py. Invented tracks: no video is read here."""
from contextlib import closing
import unittest

from hosting import video_people as vp
from test_video_people import PATH, vector
from test_video_places import HOME, Placing


class Faces(Placing):
    def film(self, client, *seen, batch=None):
        """A video that waits for names, with one face for each number: how many seconds it is seen."""
        batch = batch or self.new_batch(library=client)         # each video finishes an import of its own
        video = self.ready(client, where=HOME, batch=batch)
        self.finish(client, batch=batch, members=[], recognize=True)
        self.tracks(video, *seen)
        return video

    def tracks(self, video, *seen):
        with closing(self.store.connect()) as db, db:
            vp.save(db, video, [(n, 1000 * n, vector(n), b'crop', n, 1000 * long) for n, long in enumerate(seen, 1)])

    def ask_faces(self, status=200, **body):
        code, data = self.admin(PATH, body or None)
        self.assertEqual(code, status, data)
        return data

    def faces(self, view='todo', **body):
        return self.ask_faces(action='list', view=view, **body)['faces']

    def counts(self):
        counts = self.ask_faces()['counts']
        return tuple(counts[key] for key in ('todo', 'named', 'aside', 'ready'))


class FaceList(Faces):
    def test_the_list_gets_shorter_and_an_answer_can_be_changed(self):
        self.film('v-1', 9, 5, 2)
        first, second, third = self.faces()
        self.assertEqual(self.counts(), (3, 0, 0, 0))
        answer = self.ask_faces(action='teach', face=first['id'], member=self.member)
        self.assertEqual(([face['id'] for face in answer['faces']], answer['total']), ([second['id'], third['id']], 2))
        self.ask_faces(action='aside', face=second['id'])
        self.assertEqual(self.counts(), (1, 1, 1, 1))
        named, = self.faces('named')
        self.assertEqual((named['id'], named['member']), (first['id'], self.member))
        aside, = self.faces('aside')
        self.assertEqual((aside['id'], aside['member']), (second['id'], None))
        self.ask_faces(action='teach', face=second['id'], member='')            # Return to review
        self.ask_faces(action='teach', face=first['id'], member='')
        self.assertEqual([face['id'] for face in self.faces()], [first['id'], second['id'], third['id']], 'each at its old place')
        self.ask_faces(action='aside', face=third['id'])
        self.ask_faces(action='teach', face=third['id'], member=self.other)     # it was somebody from the family after all
        self.assertEqual(self.counts(), (2, 1, 0, 1))
        self.ask_faces(400, action='list', view='all')
        self.ask_faces(409, action='aside', face=999)

    def test_the_overview_counts_the_faces_without_a_name(self):
        inbox = lambda: self.admin('/api/admin/inbox')[1]
        self.assertNotIn('videoFaces', inbox())
        total = inbox()['total']
        self.film('v-1', 9, 5, 2)
        first, second, _ = self.faces()
        self.assertEqual(inbox()['videoFaces'], 3)
        self.assertEqual(inbox()['total'] - inbox()['held'].get('video', 0), total, 'faces are no task that has to be done')
        self.ask_faces(action='teach', face=first['id'], member=self.member)
        self.ask_faces(action='aside', face=second['id'])
        self.assertEqual(inbox()['videoFaces'], self.counts()[0])
        for face in self.faces():
            self.ask_faces(action='aside', face=face['id'])
        self.assertNotIn('videoFaces', inbox())

    def test_a_name_from_a_video_is_confirmed_and_no_library_tag(self):
        video = self.film('v-1', 9, 5)
        self.decide('allow', video)
        self.settled(video, 'published')
        first, second = self.faces()
        self.ask_faces(action='teach', face=first['id'], member=self.member)

        def views(member):
            pages = {view: self.admin(f'/api/admin/recognition/results/{member}?view={view}') for view in ('confirmed', 'found', 'tagged')}
            return {view: [(card['photo'], card['fixIn']) for card in data['photos']] for view, (_, data) in pages.items()}
        mine = {'confirmed': [('upload-' + video, 'videos')], 'found': [], 'tagged': []}
        self.assertEqual(views(self.member), mine)
        self.assertEqual(views(self.other), {'confirmed': [], 'found': [], 'tagged': []})
        with closing(self.store.connect()) as db, db:       # a check that passed gives the second face its name
            db.execute("INSERT INTO video_check(member,state,total,planned,enabled) VALUES(?,'passed',1,1,1)", (self.other,))
            db.execute('INSERT INTO video_draw(round,face,video,position) VALUES(1,?,?,0)', ( second['id'], video))
            db.execute('INSERT INTO person_birthday VALUES(?,?)', (self.other, '1980-01-01'))       # a child needs a confirmed year nearby
        self.assertEqual(views(self.other)['found'], [('upload-' + video, 'videos')])
        self.assertEqual(views(self.member), mine)
        self.ask_faces(action='teach', face=first['id'], member='')
        self.assertEqual(views(self.member)['confirmed'], [])

    def test_a_member_named_in_a_video_cannot_be_removed(self):
        self.film('v-1', 9)
        face, = self.faces()
        self.ask_faces(action='teach', face=face['id'], member=self.member)
        family = self.server.admin.members()
        self.assertTrue(next(m for m in family['members'] if m['id'] == self.member)['linked'])
        rest = [{key: m[key] for key in ('id', 'name', 'aliases', 'group')} for m in family['members'] if m['id'] != self.member]
        with self.assertRaisesRegex(ValueError, 'confirmed faces'):
            self.server.admin.save_members(rest)
        self.ask_faces(action='teach', face=face['id'], member='')
        self.server.admin.save_members(rest)

    def test_a_crowded_video_does_not_fill_the_first_page(self):
        crowd = self.film('v-1', *[60] * 20)
        others = [self.film(f'v-{n}', 12) for n in range(2, 8)]
        page = self.faces()
        self.assertEqual([face['video'] for face in page[:5]], [crowd] * 5)       # 60, 30, 20, 15 and 12 seconds
        self.assertEqual(len(page), vp.PAGE)
        seen = page + self.faces(offset=8)
        self.assertEqual({face['video'] for face in seen if face['video'] != crowd}, set(others))
        self.assertEqual(self.faces(offset=1000)[-1]['video'], crowd, 'a page that is gone shows the last one')
        self.assertEqual(self.counts()[0], 26)

    def test_a_face_that_is_seen_often_counts_all_its_times(self):
        video = self.film('v-1')
        with closing(self.store.connect()) as db, db:
            for track, long, question in ((1, 4000, 1), (2, 3000, 2), (3, 2000, 2)):
                db.execute('INSERT INTO video_face(video,track,play,vector,crop,question,seen) VALUES(?,?,0,?,?,?,?)', (video, track, vector(track), b'x', question, long))
            often, once = db.execute('SELECT id FROM video_face WHERE track IN (1,2) ORDER BY track DESC').fetchall()
        self.assertEqual([face['id'] for face in self.faces()], [often[0], once[0]])
        self.ask_faces(action='aside', face=often[0])
        self.assertEqual(self.counts(), (1, 0, 1, 0), 'one answer for all its times')

    def test_a_video_with_a_name_can_be_added_from_the_list(self):
        video = self.film('v-1', 9, 5)
        other = self.film('v-2', 3)
        face = self.faces()[0]
        self.ask_faces(action='teach', face=face['id'], member=self.member)
        answer = self.ask_faces(action='list', view='ready')
        self.assertEqual((answer['faces'], answer['total']), ([], 1))
        self.assertEqual(answer['videos'], [{'id': video, 'names': [self.member], 'left': 1, 'preview': f'/api/admin/held-media/{video}/preview'}])
        answer = self.ask_faces(action='place', video=video, names=[self.member], view='ready')
        self.assertEqual((answer['videos'], answer['counts']['todo']), ([], 1))
        self.settled(video, 'published')
        self.assertEqual(self.where(video)[0]['photos'][0]['people'], [self.store.family_rules.members[self.member]])
        self.assertEqual(self.where(other), [])

    def test_a_saved_name_goes_along_when_the_video_is_allowed_elsewhere(self):
        video = self.film('v-1', 9, 5)
        self.assertTrue(self.waiting()['videos'][0]['unnamed'])
        self.ask_faces(action='teach', face=self.faces()[0]['id'], member=self.member)
        self.assertFalse(self.waiting()['videos'][0]['unnamed'], '"Add all" is only for videos without names')
        before = self.state(video)
        step = self.decide('allow', video)[1]['batch']
        self.settled(video, 'published')
        self.assertEqual(self.where(video)[0]['photos'][0]['people'], [self.store.family_rules.members[self.member]])
        self.assertEqual(self.admin('/api/admin/held/undo', {'batch': step})[0], 200)
        self.assertEqual((self.state(video), self.counts()), (before, (1, 1, 0, 1)))

    def test_a_video_without_a_day_is_added_where_the_day_is_asked(self):
        for client, batch, names in (('v-1', self.new_batch(library='LIB-1'), [self.member]),
                                     ('v-2', self.new_batch(library='LIB-2', minimumMembers=2), [self.member, self.other])):
            video = self.ready(client, day='', batch=batch)
            self.finish(client, batch=batch, members=[], recognize=True)
            self.tracks(video, 9, 5)
            mine = [face['id'] for face in self.faces() if face['video'] == video]
            for name, face in zip(names, mine):
                self.ask_faces(action='teach', face=face, member=name)
            self.assertEqual((self.state(video)[0], self.counts()[3]), ('similar', 0))
            self.ask_faces(400, action='place', video=video, names=names)
        first = self.waiting()['videos'][0]['id']
        self.assertEqual(self.decide('allow', first, date='2026-07-04')[0], 200)
        self.settled(first, 'published')
        self.assertEqual(self.where(first)[0]['photos'][0]['people'], [self.store.family_rules.members[self.member]])

    def test_a_face_put_aside_is_not_one_of_two(self):
        batch = self.new_batch(library='LIB-2', minimumMembers=2)
        video = self.film('v-1', 9, 5, 2, batch=batch)
        first, second, third = self.faces()
        self.ask_faces(action='teach', face=first['id'], member=self.member)
        self.ask_faces(action='aside', face=second['id'])
        self.assertEqual((self.where(video), self.counts()), ([], (1, 1, 1, 0)), 'it waits for a second name')
        self.ask_faces(action='teach', face=third['id'], member=self.other)
        self.settled(video, 'published')

    def test_a_name_leaves_the_album_with_a_face_put_aside(self):
        video = self.ready(where=HOME)
        self.finish(members=[], recognize=True)
        self.decide('allow', video)
        self.settled(video, 'published')
        self.tracks(video, 9)
        face, = self.faces()
        self.ask_faces(action='teach', face=face['id'], member=self.member)
        self.assertEqual(self.where(video)[0]['photos'][0]['people'], [self.store.family_rules.members[self.member]])
        self.ask_faces(action='aside', face=face['id'])
        self.assertEqual((self.where(video)[0]['photos'][0]['people'], self.counts()), ([], (0, 0, 1, 0)))

    def test_a_face_named_by_a_passed_check_needs_no_answer(self):
        video = self.film('v-1', 9, 5)
        first, second = self.faces()
        with closing(self.store.connect()) as db, db:
            db.execute("INSERT INTO video_check VALUES(1,?,'passed',1,1,1)", (self.member,))
            db.execute('INSERT INTO video_draw(round,face,video,position) VALUES(1,?,?,0)', ( second['id'], video))
        self.assertEqual(self.counts(), (1, 1, 0, 1))
        named, = self.faces('named')
        self.assertEqual((named['id'], named['member'], named['automatic']), (second['id'], None, self.member))
        self.assertEqual(self.ask_faces(action='list', view='ready')['videos'][0]['names'], [self.member])
        self.ask_faces(action='aside', face=second['id'])
        self.assertEqual((self.counts(), self.faces('aside')[0]['automatic']), ((1, 0, 1, 0), None))

    def test_forgetting_a_person_takes_the_faces_put_aside_too(self):
        self.film('v-1', 9)
        self.ask_faces(action='aside', face=self.faces()[0]['id'])
        with closing(self.store.connect()) as db, db:
            vp.clear(db, self.member)
        self.assertEqual(self.counts(), (0, 0, 0, 0))


if __name__ == '__main__':
    unittest.main()
