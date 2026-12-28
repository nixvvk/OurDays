"""Names that an administrator gives a video on its card in "Videos to check" (hosting/video_names.py): what the card knows,
where the names go, and what takes them away. Invented people; see test_videos_base.py."""
from contextlib import closing
import json
from types import SimpleNamespace
import unittest

from hosting import uploads, video_people, video_review
from test_video_people import PATH, vector
from test_video_places import HOME, Placing
from test_video_review import PRIVATE


class Cards(Placing):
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


class CardTests(Cards):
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


class GroupTests(Cards):
    """The three groups that an administrator can allow or set aside many at once (hosting/video_groups.py)."""
    def group(self, name='none', offset=0):
        status, answer = self.admin(f'/api/admin/videos/group?name={name}&offset={offset}')
        self.assertEqual(status, 200, answer)
        self.assertEqual(answer['total'], self.waiting()['groups'][name])
        return [video['id'] for video in answer['videos']]

    def aside(self, *videos, name='none', **more):
        return self.admin('/api/admin/videos/group', {'name': name, 'videos': list(videos), **more})

    def allow_group(self, *videos, name='faces'):
        return self.admin('/api/admin/videos/group', {'name': name, 'action': 'allow', 'videos': list(videos)})

    def many(self, count):
        return [self.unnamed(f'v-{n}', self.new_batch()) for n in range(1, count + 1)]

    def test_only_a_video_that_was_read_without_a_face_is_in_the_group(self):
        empty, unread, failed, some = self.many(4)
        self.faces(empty)
        self.change('INSERT INTO video_read_failure VALUES(?,3,0)', failed)
        self.faces(some, 1)
        private = self.held('v-9', batch=self.new_batch(), **PRIVATE)
        self.faces(private)
        self.assertEqual((self.group(), self.group('outside'), self.group('faces')), ([empty], [], [some]))
        for wrong in (unread, failed, some, private):
            self.assertEqual(self.aside(wrong)[0], 404)
        self.assertEqual(self.admin('/api/admin/videos/group?name=x')[0], 400)
        for wrong in ([], [empty, empty], ['x'], [1], None, [empty] * 49):
            self.assertEqual(self.admin('/api/admin/videos/group', {'name': 'none', 'videos': wrong})[0], 400, wrong)
        for wrong in ('x', None, 1):
            self.assertEqual(self.admin('/api/admin/videos/group', {'name': 'none', 'action': wrong, 'videos': [empty]})[0], 400, wrong)
        self.assertEqual(self.fetch('/api/admin/videos/group?name=none')[0], 401)

    def test_only_strangers_is_a_group_when_every_face_has_its_answer(self):
        video = self.unnamed()
        self.faces(video, 1, 1, 2)
        faces = [face['id'] for face in json.loads(self.as_admin(PATH)[1])['faces']]
        answer = lambda face, action, **more: self.assertEqual(self.admin(PATH, {'action': action, 'face': face, **more})[0], 200)
        self.assertEqual(self.group('faces'), [video])
        answer(faces[0], 'aside')
        self.assertEqual((self.group('outside'), self.group('faces')), ([], [video]), 'one face still waits for an answer')
        answer(faces[1], 'aside')
        self.assertEqual((self.group('outside'), self.group(), self.group('faces')), ([video], [], []))
        answer(faces[1], 'teach', member=self.member)
        self.assertEqual((self.group('outside'), self.group('faces')), ([], []), 'one of the family is in it')

    def test_faces_group_excludes_sure_named_forgotten_private_and_document(self):
        plain, suggested, sure, passed, paused, forgotten = self.many(6)
        self.faces(plain, 1)
        self.faces(suggested, 1)
        self.change('INSERT INTO video_suggestion(member,face,score) SELECT ?,id,0.9 FROM video_face WHERE video=?', self.other, suggested)
        self.faces(sure, 1)
        self.change('INSERT INTO video_sure(face,member) SELECT id,? FROM video_face WHERE video=?', self.member, sure)
        self.faces(passed, 1)
        self.faces(paused, 1)
        with closing(self.store.connect()) as db, db:
            f_passed, = db.execute('SELECT id FROM video_face WHERE video=?', (passed,)).fetchone()
            f_paused, = db.execute('SELECT id FROM video_face WHERE video=?', (paused,)).fetchone()
            r1 = db.execute("INSERT INTO video_check(member,state,total,planned,enabled) VALUES(?,'passed',120,104,1)", (self.member,)).lastrowid
            r2 = db.execute("INSERT INTO video_check(member,state,total,planned,enabled) VALUES(?,'passed',120,104,0)", (self.other,)).lastrowid
            db.execute('INSERT INTO video_draw(round,face,video,position) VALUES(?,?,?,110)', (r1, f_passed, passed))
            db.execute('INSERT INTO video_draw(round,face,video,position) VALUES(?,?,?,110)', (r2, f_paused, paused))
        self.faces(forgotten, 1, 2)
        with closing(self.store.connect()) as db, db:
            db.execute('DELETE FROM video_face WHERE video=?', (forgotten,))
        private = self.held('v-priv', batch=self.new_batch(), **PRIVATE)
        self.faces(private, 1)
        doc = self.held('v-doc', batch=self.new_batch(), status='document', privacy='clear', awaitPeople=True,
                        asked={'members': [], 'pet': False, 'recognize': True})
        self.faces(doc, 1)
        self.assertEqual(self.group('faces'), [plain, suggested, paused])

    def test_group_allow_mixed_page_and_refusal_rules(self):
        ok1, ok2, undated, removed, gone = self.many(5)
        for video in (ok1, ok2, undated, removed, gone):
            self.faces(video, 1)
        self.change("UPDATE video_files SET details=json_set(json_remove(details,'$.date'),'$.guess','2026-07-04T10:00:00') WHERE id=?", undated)
        self.change('INSERT INTO removed_photos(id,sha,at) VALUES(?,?,?)', 'upload-' + 'b' * 32, self.row(removed)['sha256'], '2026-07-05')
        self.add(gone)
        private = self.held('v-priv', batch=self.new_batch(), **PRIVATE)
        doc = self.held('v-doc', batch=self.new_batch(), status='document', privacy='clear')

        status, answer = self.allow_group(ok1, ok2, undated, removed, private, doc, gone, name='faces')
        self.assertEqual(status, 200, answer)
        self.assertEqual(answer['videos'], 2)
        self.assertEqual(answer['skipped'], 5)
        self.assertEqual(answer['reasons'], {'date': 1, 'removed': 1, 'private': 1, 'document': 1, 'gone': 1})
        self.assertTrue(answer['batch'])
        self.settled(ok1, 'published')
        self.settled(ok2, 'published')
        self.assertEqual(self.state(undated)[0], 'similar')
        self.assertEqual(self.state(removed)[0], 'similar')
        self.assertEqual(self.state(private)[0], 'similar')
        self.assertEqual(self.state(doc)[0], 'document')
        self.assertEqual(self.state(gone)[0], 'published')
        self.assertEqual(self.waiting()['last'], {'step': answer['batch'], 'videos': 2, 'allowed': 2})

        # A page where none can go in still says how many stayed and why, without changing anything.
        status, refuse = self.allow_group(undated, removed, private, doc, name='faces')
        self.assertEqual(status, 200, refuse)
        self.assertEqual((refuse['batch'], refuse['videos'], refuse['skipped']), (None, 0, 4))
        self.assertEqual(refuse['reasons'], {'date': 1, 'removed': 1, 'private': 1, 'document': 1})
        self.assertEqual(self.state(undated)[0], 'similar')
        self.assertEqual(self.state(removed)[0], 'similar')
        self.assertEqual(self.state(private)[0], 'similar')
        self.assertEqual(self.state(doc)[0], 'document')
        # Only videos that left the group -> 404.
        self.assertEqual(self.allow_group(gone, name='faces')[0], 404)

    def test_group_allow_undo_before_and_after_publishing(self):
        from hosting import video_places
        v1, v2 = self.many(2)
        for video in (v1, v2):
            self.faces(video, 1)

        # 1. Undo while both are still 'ready' (before publishing).
        self.store.index_ready = False
        try:
            status, answer = self.allow_group(v1, v2, name='faces')
            self.assertEqual((status, answer['videos']), (200, 2))
            self.assertEqual([self.state(v)[0] for v in (v1, v2)], ['ready', 'ready'])
            self.assertEqual(self.waiting()['last'], {'step': answer['batch'], 'videos': 2, 'allowed': 2})
            self.assertEqual(self.admin('/api/admin/held/undo', {'batch': answer['batch']})[0], 200)
            self.assertEqual([self.state(v)[0] for v in (v1, v2)], ['similar', 'similar'])
            self.assertEqual(self.group('faces'), [v1, v2], 'faces stay intact after allow undo')

            # 2. Undo when one is already published in the album and the other is still 'ready'.
            status, mixed = self.allow_group(v1, v2, name='faces')
            self.assertEqual((status, mixed['videos']), (200, 2))
            b1 = self.row(v1)['batch']
            with self.store.lock:
                video_places.place(self.store, b1)
            self.assertEqual([self.state(v)[0] for v in (v1, v2)], ['published', 'ready'])
            self.assertTrue(self.where(v1))
            self.assertEqual(self.admin('/api/admin/held/undo', {'batch': mixed['batch']})[0], 200)
            self.assertEqual([self.state(v)[0] for v in (v1, v2)], ['similar', 'similar'])
            self.assertEqual((self.where(v1), self.where(v2)), ([], []))
            self.assertEqual(self.group('faces'), [v1, v2])
        finally:
            self.store.index_ready = True

        # 3. Undo after all videos of the step are published.
        status, full = self.allow_group(v1, v2, name='faces')
        self.assertEqual((status, full['videos']), (200, 2))
        self.settled(v1, 'published')
        self.settled(v2, 'published')
        self.assertTrue(self.where(v1) and self.where(v2))
        self.assertEqual(self.admin('/api/admin/held/undo', {'batch': full['batch']})[0], 200)
        self.assertEqual([self.state(v)[0] for v in (v1, v2)], ['similar', 'similar'])
        self.assertEqual((self.where(v1), self.where(v2)), ([], []))
        self.assertEqual(self.group('faces'), [v1, v2])

    def test_a_group_is_one_step_and_undo_brings_all_of_it_back(self):
        videos = self.many(3)
        for video in videos:
            self.faces(video)
        self.assertEqual(self.decide('allow', videos[2])[0], 200)       # by somebody else, after the page was read
        self.settled(videos[2], 'published')
        status, answer = self.aside(*videos)
        self.assertEqual((status, answer['videos'], answer['skipped'], answer['reasons']), (200, 2, 1, {'gone': 1}))
        self.assertEqual([self.state(video)[0] for video in videos], ['dismissed', 'dismissed', 'published'])
        self.assertEqual(self.waiting()['last'], {'step': answer['batch'], 'videos': 2, 'allowed': 0})
        self.assertEqual(self.group(), [])
        self.assertEqual(self.admin('/api/admin/held/undo', {'batch': answer['batch']})[0], 200)
        self.assertEqual([self.state(video)[0] for video in videos], ['similar', 'similar', 'published'])
        self.assertEqual(self.group(), [], 'the faces are looked for again first')
        self.faces(videos[0])
        self.assertEqual(self.group(), [videos[0]])
        # Explicit action='dismiss' behaves identically to the old call without action.
        status, explicit = self.aside(videos[0], action='dismiss')
        self.assertEqual((status, explicit['videos']), (200, 1))
        self.assertEqual(self.state(videos[0])[0], 'dismissed')

    def test_the_files_go_after_thirty_days_as_for_one_video(self):
        video = self.unnamed()
        self.faces(video)
        self.assertEqual(self.aside(video)[0], 200)
        self.change("UPDATE video_files SET details=json_set(details,'$.held.at',json_extract(details,'$.held.at')-31*86400) WHERE id=?", video)
        video_review.forget_old(self.store)
        self.assertEqual(self.row(video)['status'], 'removed')
        self.assertFalse(self.store.videos.target(video, 'play').exists())

    def test_videos_of_an_import_that_asked_for_two_are_in_the_group_too(self):
        video = self.unnamed(two=True)
        self.faces(video)
        self.assertEqual((self.waiting()['videos'], self.group()), ([], [video]))

    def test_a_video_whose_faces_were_forgotten_is_not_one_without_faces(self):
        video = self.unnamed()
        self.faces(video, 1, 2)
        with closing(self.store.connect()) as db, db:
            video_people.clear(db, self.member)
        self.assertEqual((self.group(), self.group('outside'), self.card(video)['who']['state']), ([], [], 'forgotten'))

    def test_an_album_that_read_its_videos_before_counts_their_faces_once(self):
        empty, some = self.many(2)
        self.faces(empty)
        self.faces(some, 1, 2)
        with closing(self.store.connect()) as db, db:
            db.execute('ALTER TABLE video_read DROP COLUMN faces')
            video_people.create(db)
            self.assertEqual(dict(db.execute('SELECT video,faces FROM video_read')), {empty: 0, some: 2})


class AlbumTests(Cards):
    """Names of videos that are in the album already (hosting/video_album.py)."""
    def album(self, group='album'):
        status, answer = self.admin(f'/api/admin/videos/names?group={group}')
        self.assertEqual(status, 200, answer)
        self.assertEqual(answer['total'], self.waiting()['groups'][group])
        return [video['id'] for video in answer['videos']]

    def one(self, video):
        return self.admin(f'/api/admin/videos/names?video={video}')

    def correct(self, video, *members):
        return self.admin('/api/admin/videos/names', {'video': video, 'members': list(members)})

    def test_a_name_by_hand_is_corrected_and_the_video_stays_where_it_is(self):
        video = self.unnamed()
        self.faces(video)
        self.add(video, self.member)
        before = self.where(video)
        self.assertEqual(self.one(video)[1]['videos'][0]['who'],
                         {'state': 'read', 'faces': 0, 'aside': 0, 'named': [], 'automatic': [], 'suggested': [], 'chosen': [self.member]})
        self.assertEqual(self.correct(video, self.other)[0], 200)
        self.assertEqual((self.people(video), self.state(video)[1]['named']), (self.labels(self.other), [self.other]))
        plain = lambda events: [{**event, 'photos': [{**item, 'people': []} for item in event['photos']]} for event in events]
        self.assertEqual(plain(self.where(video)), plain(before))
        self.assertEqual((self.album(), self.album('hand')), ([], [video]))
        self.assertEqual(self.correct(video)[0], 200)
        self.assertEqual(self.album('hand'), [])
        self.assertEqual((self.people(video), 'named' in self.state(video)[1], self.album()), ([], False, [video]))
        self.assertEqual(self.correct(video, self.member, self.other)[0], 200)
        self.assertCountEqual(self.people(video), self.labels(self.member, self.other))

    def test_the_list_holds_what_the_family_sees_without_a_name(self):
        old, new, named = (self.unnamed(f'v-{n}', self.new_batch()) for n in (1, 2, 3))
        waits = self.unnamed('v-4', self.new_batch())
        self.change("UPDATE video_files SET details=json_set(details,'$.date','2019-05-01T10:00:00') WHERE id=?", old)
        self.add(old), self.add(new), self.add(named, self.member)
        self.assertEqual(self.album(), [new, old], 'the newest first')
        self.assertEqual(self.album('hand'), [named])
        self.assertNotIn(waits, self.album())
        self.assertNotIn('album', self.waiting('?again=1')['groups'], 'not counted again every few seconds')
        event, = self.where(old)
        status, answer = self.admin('/api/admin/events/' + event['id'], {'hiddenPhotos': ['upload-' + old], 'revision': 0})
        self.assertEqual(status, 200, answer)
        self.assertEqual(self.album(), [new], 'a hidden video is not in the album')
        self.assertEqual(self.one(old)[0], 404)

    def test_a_name_of_the_import_or_of_a_face_stays(self):
        sent = self.ready('v-1', where=HOME)
        self.finish('v-1')
        self.settled(sent, 'published')
        self.assertEqual(self.one(sent)[1]['videos'][0]['who']['named'], [self.member])
        self.assertEqual(self.correct(sent, self.other)[0], 200)
        self.assertCountEqual(self.people(sent), self.labels(self.member, self.other))
        self.assertEqual(self.correct(sent)[0], 200)
        self.assertEqual(self.people(sent), self.labels(self.member))

        face = self.unnamed('v-2', self.new_batch())
        self.faces(face, 1, named=[(1, self.member)])
        self.add(face, self.other)
        who = self.one(face)[1]['videos'][0]['who']
        self.assertEqual((who['named'], who['chosen']), ([self.member], [self.other]))
        self.assertEqual(self.correct(face)[0], 200)
        self.assertEqual(self.people(face), self.labels(self.member))
        # Somebody takes the name from the face. From then on it is free on the card too.
        ident = json.loads(self.as_admin(PATH, {'action': 'list', 'view': 'named', 'only': face})[1])['faces'][0]['id']
        self.assertEqual(self.admin(PATH, {'action': 'teach', 'face': ident, 'member': ''})[0], 200)
        self.assertEqual((self.people(face), self.album()), ([], [face]))
        self.assertEqual(self.correct(face, self.member)[0], 200)
        self.assertEqual(self.one(face)[1]['videos'][0]['who']['chosen'], [self.member])
        self.assertEqual(self.correct(face)[0], 200)
        self.assertEqual(self.people(face), [])

    def test_a_name_by_hand_stays_when_a_face_has_it_too(self):
        video = self.unnamed()
        self.add(video, self.member)
        self.faces(video, 1)
        ident = json.loads(self.as_admin(PATH, {'action': 'list', 'only': video})[1])['faces'][0]['id']
        teach = lambda member: self.assertEqual(self.admin(PATH, {'action': 'teach', 'face': ident, 'member': member})[0], 200)
        teach(self.member)
        self.assertEqual(self.one(video)[1]['videos'][0]['who']['named'], [self.member])
        self.assertEqual(self.correct(video, self.other)[0], 200)        # the page cannot take out what is sure
        teach('')
        self.assertCountEqual(self.people(video), self.labels(self.member, self.other))

    def test_undo_of_the_first_step_takes_a_corrected_name_too(self):
        video = self.unnamed()
        step = self.add(video, self.member)
        self.correct(video, self.other)
        self.assertEqual(self.admin('/api/admin/held/undo', {'batch': step})[0], 200)
        self.assertEqual((self.where(video), 'named' in self.state(video)[1]), ([], False))

    def test_wrong_requests_change_nothing(self):
        video, waits = self.unnamed(), self.unnamed('v-2', self.new_batch())
        self.add(video, self.member)
        for wrong in ('x', ['nobody'], [self.other, self.other], None):
            self.assertEqual(self.admin('/api/admin/videos/names', {'video': video, 'members': wrong})[0], 400, wrong)
        self.assertEqual(self.admin('/api/admin/videos/names', {'video': 'x', 'members': []})[0], 400)
        self.assertEqual(self.admin('/api/admin/videos/names?group=none')[0], 400)
        self.assertEqual(self.correct(waits, self.member)[0], 404)
        self.assertEqual(self.one(waits)[0], 404)
        self.assertEqual(self.people(video), self.labels(self.member))


if __name__ == '__main__':
    unittest.main()
