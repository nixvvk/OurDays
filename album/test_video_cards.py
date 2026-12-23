"""Names that an administrator gives a video on its card in "Videos to check" (hosting/video_names.py): what the card knows,
where the names go, and what takes them away. Invented people; see test_videos_base.py."""
from contextlib import closing
import json
from types import SimpleNamespace
import unittest

from hosting import uploads, video_people
from test_video_people import PATH, vector
from test_video_places import HOME, Placing
from test_video_review import PRIVATE


class CardTests(Placing):
    def unnamed(self, client='v-1', batch=None, two=False, **more):
        """A cleared video that waits, because nobody has said who is in it."""
        video = self.ready(client, where=HOME, batch=batch, **more)
        if two:
            self.change("UPDATE upload_batches SET payload=json_set(payload,'$.import.minimumMembers',2) WHERE id=?", batch or self.batch)
        self.finish(client, batch=batch, members=[], recognize=True)
        return video

    def faces(self, video, *questions, named=()):
        with closing(self.store.connect()) as db, db:
            video_people.save(db, video, [(n + 1, 500, vector(n), b'crop', question) for n, question in enumerate(questions)])
            for question, member in named:
                db.execute('UPDATE video_face SET member=? WHERE video=? AND question=?', (member, video, question))

    def card(self, video, few=False):
        return next(card for card in self.waiting('?few=1' if few else '')['videos'] if card['id'] == video)

    def people(self, video):
        """The names that the event shows for the video."""
        event, = self.where(video)
        return next(item['people'] for item in event['photos'] if item['id'] == 'upload-' + video)

    def add(self, video, *members, **more):
        status, answer = self.decide('allow', video, members=list(members), **more)
        self.assertEqual(status, 200, answer)
        self.settled(video, 'published')
        return answer['batch']

    def labels(self, *members):
        return [uploads.MEMBERS[member] for member in members]

    def test_the_card_tells_what_the_album_knows_about_the_faces(self):
        video = self.unnamed()
        who = lambda: self.card(video)['who']
        empty = {'faces': 0, 'aside': 0, 'named': [], 'automatic': [], 'suggested': []}
        self.assertEqual(who(), {'state': 'off', **empty}, 'no reader is set up')
        self.store.processing_handlers['faces'] = SimpleNamespace(reader=object())
        self.addCleanup(self.store.processing_handlers.pop, 'faces')
        self.assertEqual(who(), {'state': 'looking', **empty})
        self.change('INSERT INTO video_read_failure VALUES(?,3,0)', video)
        self.assertEqual(who()['state'], 'failed')
        self.faces(video)
        self.assertEqual(who(), {'state': 'read', **empty}, 'no face found')
        self.assertTrue(self.card(video)['unnamed'])
        self.change('DELETE FROM video_read')
        self.faces(video, 1, 1, 2, 3)
        self.assertEqual(who()['faces'], 3, 'two tracks of one person are one question')
        self.change('UPDATE video_face SET aside=1 WHERE question=3')
        self.change('INSERT INTO video_suggestion(member,face,score) SELECT ?,id,0.9 FROM video_face WHERE question=2', self.other)
        self.assertEqual(who(), {**empty, 'state': 'read', 'faces': 2, 'aside': 1, 'suggested': [self.other]})
        self.assertTrue(self.card(video)['unnamed'], 'a suggestion is no name')
        self.change('UPDATE video_face SET member=? WHERE question=1', self.member)
        self.assertEqual(who(), {**empty, 'state': 'read', 'faces': 1, 'aside': 1, 'named': [self.member], 'suggested': [self.other]})
        self.assertFalse(self.card(video)['unnamed'])

    def test_a_name_from_a_passed_check_is_shown_as_one(self):
        video = self.unnamed()
        self.faces(video, 1, 1)
        with closing(self.store.connect()) as db, db:
            face, = db.execute('SELECT max(id) FROM video_face').fetchone()
            db.execute("INSERT INTO video_check(member,state,total,planned,enabled) VALUES(?,'passed',120,104,1)", (self.member,))
            db.execute('INSERT INTO video_draw(round,face,video,position) VALUES(1,?,?,110)', (face, video))
        self.assertEqual({key: self.card(video)['who'][key] for key in ('faces', 'named', 'automatic')}, {'faces': 0, 'named': [], 'automatic': [self.member]})

    def test_nothing_is_said_about_faces_while_the_check_holds_a_video(self):
        for client, more in (('v-1', PRIVATE), ('v-2', {'likeHidden': True, 'awaitPeople': True, 'asked': {'members': [], 'pet': False, 'recognize': True}})):
            video = self.held(client, **more)
            self.assertEqual(self.card(video)['who']['state'], '')
        members = {m['id']: m for m in self.waiting()['members']}
        self.assertTrue({self.member, self.other} <= members.keys())
        self.assertTrue(all(m.keys() == {'id', 'pet', 'close'} for m in members.values()))

    def test_people_can_be_named_without_a_face_and_undo_takes_the_names_back(self):
        video = self.unnamed()
        self.faces(video)
        step = self.add(video, self.member, self.other)
        self.assertCountEqual(self.people(video), self.labels(self.member, self.other))
        self.assertEqual(self.state(video)[1]['asked']['members'], [], 'they stay apart from the names of the import')
        with closing(self.store.connect()) as db:
            self.assertEqual(db.execute('SELECT count(*) FROM video_face').fetchone()[0], 0, 'the album learns nothing')
        self.assertEqual(self.admin('/api/admin/held/undo', {'batch': step})[0], 200)
        self.assertEqual((self.where(video), self.state(video)[0], 'named' in self.state(video)[1]), ([], 'similar', False))
        self.add(video)
        self.assertEqual(self.people(video), [])

    def test_a_private_video_keeps_its_own_check_and_the_names_of_its_import(self):
        video = self.ready(status='similar', where=HOME, **PRIVATE)
        self.finish()
        self.assertEqual(self.card(video)['who']['named'], [self.member])
        self.assertEqual(self.decide('allow', video, members=[self.other])[0], 400)
        self.add(video, self.other, self.member, privacyChecked=True)
        self.assertCountEqual(self.people(video), self.labels(self.member, self.other))

    def test_only_members_of_the_family_are_taken(self):
        video = self.unnamed()
        for wrong in ('x', ['nobody'], [self.member, self.member], [1], {self.member: 1}, None):
            self.assertEqual(self.decide('allow', video, members=wrong)[0], 400, wrong)
        self.assertEqual(self.state(video)[0], 'similar')
        self.assertEqual(self.decide('dismiss', video, members=[self.member])[0], 200)
        self.assertNotIn('named', self.state(video)[1])

    def test_a_video_named_by_hand_is_still_read_and_its_faces_can_be_named(self):
        named, sent = self.unnamed(), self.ready('v-2', where=HOME, batch=(batch := self.new_batch()))
        self.finish('v-2', batch=batch)
        self.add(named, self.member)
        with closing(self.store.connect()) as db:
            unread = dict(video_people.eligible(self.store, db, unread=True))
        self.assertEqual(unread, {named: True}, 'one that its import named is not read, as before')
        self.faces(named, 1, 2)
        face = json.loads(self.as_admin(PATH)[1])['faces'][0]
        teach = lambda member: self.assertEqual(self.admin(PATH, {'action': 'teach', 'face': face['id'], 'member': member})[0], 200)
        teach(self.member)
        self.assertEqual(self.people(named), self.labels(self.member))
        teach(self.other)
        self.assertCountEqual(self.people(named), self.labels(self.member, self.other), 'the name by hand stays when a face is corrected')
        teach('')
        self.assertEqual(self.people(named), self.labels(self.member))

    def test_a_confirmed_face_and_a_name_by_hand_go_in_together(self):
        video = self.unnamed(two=True)
        self.faces(video, 1, named=[(1, self.member)])
        self.assertEqual(self.waiting()['videos'], [])
        self.assertEqual(self.card(video, few=True)['who']['named'], [self.member])
        step = self.add(video, self.other)
        self.assertCountEqual(self.people(video), self.labels(self.member, self.other))
        self.assertEqual(self.admin('/api/admin/held/undo', {'batch': step})[0], 200)
        self.assertEqual(self.card(video, few=True)['who']['named'], [self.member], 'the face keeps its name')

    def test_the_results_of_a_person_say_where_the_name_comes_from(self):
        video = self.unnamed()
        self.add(video, self.member)
        page = lambda view: [(card['photo'], card['fixIn'], card['canRemove']) for card in
                             self.admin(f'/api/admin/recognition/results/{self.member}?view={view}')[1]['photos']]
        self.assertEqual((page('confirmed'), page('tagged')), ([('upload-' + video, 'card', False)], []))

    def test_the_list_of_faces_can_show_one_video(self):
        first, second = self.unnamed(), self.unnamed('v-2', self.new_batch())
        self.faces(first, 1, 2, named=[(1, self.member)])
        self.faces(second, 1)
        ask = lambda **more: json.loads(self.as_admin(PATH, {'action': 'list', **more})[1])
        self.assertEqual(ask()['counts'], {'todo': 2, 'named': 1, 'aside': 0, 'ready': 1})
        one = ask(only=second)
        self.assertEqual((one['counts'], [face['video'] for face in one['faces']]), ({'todo': 1, 'named': 0, 'aside': 0, 'ready': 0}, [second]))
        self.assertEqual(self.as_admin(PATH, {'action': 'list', 'only': 'x'})[0], 400)


if __name__ == '__main__':
    unittest.main()
