"""Videos that the album may add by itself: hosting/video_own.py. Invented faces, and invented answers of the recognition worker."""
from contextlib import closing
import json
import os
import sqlite3
import subprocess
import sys
import threading
import unittest
from types import SimpleNamespace
from pathlib import Path
from unittest.mock import patch

from hosting import library_names, own_adds, uploads, video_own, video_people as vp, video_places
from test_video_matching import Comparing
from test_video_people import vector
from test_video_places import HOME


class Sure(Comparing):
    def setUp(self):
        # The tests take each step themselves. The album's own thread would take some of them first on a slow computer.
        self.enterContext(patch.object(uploads.UploadStore, 'background', lambda store: None))
        super().setUp()
        self.allow(self.member)
        self.read_news()
        self.change('UPDATE people_generation SET active=?', 'b'*32)
        self.live = SimpleNamespace(seen=None, verified_version='v', admin=self.server.admin, reader=self.reader,
                                    people=SimpleNamespace(path=self.root / 'checked'))
        self.live.people.path.touch()
        self.store.processing_handlers['faces'] = self.live

    def verified(self):
        self.change('UPDATE people_generation SET ready=revision')
        self.live.seen = tuple(self.change_and_read('SELECT revision,active FROM people_generation'))

    def allow(self, *members, **state):
        for member in members:
            self.change('INSERT OR REPLACE INTO person_audit VALUES(?,?,0,200,?,?,?)', member, library_names.RULE,
                        state.get('planned', 1), state.get('state', 'passed'), state.get('enabled', 1))

    def read_news(self):
        self.change('INSERT OR REPLACE INTO settings(key,value,updated_at) VALUES(?,?,?)', own_adds.ANNOUNCED, '[]', '')

    def waits(self, client='v-1', faces=((1, 0, 9000),), sent=None, asked=None, **details):
        """A video of an import of its own, with (number of the person, since when, how long) for each face."""
        batch = self.new_batch(library=client)
        said = {'keepOut': []} if sent is None else sent
        self.change("UPDATE upload_batches SET payload=json_set(payload,'$.import',json_patch(json_extract(payload,'$.import'),?)) WHERE id=?", json.dumps(said), batch)
        video = self.ready(client, where=HOME, batch=batch, **details)
        self.finish(client, batch=batch, **(asked or dict(members=[], recognize=True)))
        self.read(video, *faces)
        return video

    def rows(self, *faces):
        return [(n, start, vector(who), b'crop', n, long, start, 1) for n, (who, start, long) in enumerate(faces, 1)]

    def read(self, video, *faces):
        with closing(self.store.connect()) as db, db:
            vp.save(db, video, self.rows(*faces))

    def ids(self, video):
        with closing(self.store.connect()) as db:
            return [face for face, in db.execute('SELECT id FROM video_face WHERE video=? ORDER BY track', (video,))]

    def compare(self, sure=None, doubt=()):
        """One matching. `sure` and `doubt` are what the worker says."""
        self.sure, self.doubt = sure or {}, list(doubt)
        self.assertTrue(self.step())
        self.verified()

    def words(self):
        with closing(self.store.connect()) as db:
            found = {video: why for video, (why, _) in video_own.judge(db).items()}
        self.assertLessEqual({*found.values()}, video_own.REASONS.keys(), 'the dry run has no words for it')
        return found

    def word(self, video):
        return self.words()[video]

    def change_and_read(self, sql, *values):
        with closing(self.store.connect()) as db:
            return db.execute(sql, values).fetchone()


class Judge(Sure):
    def test_a_sure_face_goes_in_and_everything_else_has_its_reason(self):
        video = self.waits()
        self.assertEqual(self.word(video), 'comparing')
        self.compare()
        self.assertEqual(self.word(video), 'nobody')
        face, = self.ids(video)
        self.change('UPDATE video_match SET revision=revision+1')
        self.compare({face: self.member})
        self.assertEqual(self.word(video), 'go')
        with closing(self.store.connect()) as db:
            self.assertEqual(video_own.judge(db, {video}), {video: ('go', [(face, self.member)])})
            self.assertEqual(video_own.judge(db, {'another'}), {})

    def sure_video(self, *args, **more):
        video = self.waits(*args, **more)
        self.compare({self.ids(video)[0]: self.member})
        return video

    def test_the_permission_is_the_one_for_photos(self):
        video = self.sure_video()
        for state in (dict(planned=0), dict(enabled=0), dict(state='paused', enabled=0)):
            self.allow(self.member, **state)
            self.assertEqual(self.word(video), 'exam', state)
        self.allow(self.member)
        self.change('DELETE FROM settings WHERE key=?', own_adds.ANNOUNCED)
        self.assertEqual(self.word(video), 'seen')

    def test_a_stranger_does_not_hold_it_and_a_name_without_permission_neither(self):
        video = self.waits(faces=((1, 0, 9000), (2, 0, 9000), (3, 0, 9000)))
        one, two, _ = self.ids(video)
        self.compare({one: self.member, two: self.other})
        self.assertEqual(self.word(video), 'go')

    def test_what_a_person_has_to_decide(self):
        for number, (change, why) in enumerate((
                ("json_set(details,'$.privacy','hold')", 'private'), ("json_set(details,'$.privacy','unavailable')", 'small'),
                ("json_remove(details,'$.privacy')", 'small'),
                ("json_set(details,'$.likeHidden',json('true'))", 'hidden'), ("json_set(details,'$.sentBack',json('true'))", 'back'),
                ("json_set(json_remove(details,'$.date'),'$.guess','2026-07-04')", 'date'))):
            video = self.sure_video(f'v-{number}')
            self.assertEqual(self.word(video), 'go')
            self.change(f'UPDATE video_files SET details={change} WHERE id=?', video)
            self.assertEqual(self.word(video), why)
        self.change("UPDATE video_files SET status='document' WHERE id=?", video)
        self.assertEqual(self.word(video), 'document')

    def test_the_faces_have_to_be_read_and_compared(self):
        video = self.sure_video()
        self.change('UPDATE video_match SET revision=revision+1')
        self.assertEqual(self.word(video), 'comparing', 'the answer is from before the last change')
        self.change('UPDATE video_read SET version=0')
        self.assertEqual(self.word(video), 'reading')
        self.change('DELETE FROM video_read')
        self.assertEqual(self.word(video), 'reading')
        self.change('INSERT INTO video_read_failure VALUES(?,3,0)', video)
        self.assertEqual(self.word(video), 'failed')
        self.assertEqual(self.word(self.waits('v-2', faces=())), 'empty')

    def test_a_forgotten_person_leaves_no_sure_face(self):
        video = self.sure_video()
        with closing(self.store.connect()) as db, db:
            vp.clear(db, self.member)
            self.assertEqual(db.execute('SELECT count(*) FROM video_sure').fetchone()[0], 0)
        self.assertEqual(self.word(video), 'forgotten')

    def test_a_name_by_hand_alone_is_one_click(self):
        video = self.waits()
        self.ask_faces(action='teach', face=self.ids(video)[0], member=self.member)
        self.assertEqual(self.word(video), 'named')

    def test_nobody_is_there_before_the_birth(self):
        video = self.sure_video()
        self.change('INSERT INTO person_birthday VALUES(?,?)', self.member, '2026-07-05')
        self.assertEqual(self.word(video), 'birth')

    def test_one_person_in_two_places_at_once(self):
        video = self.waits(faces=((1, 0, 5500), (1, 6000, 5500), (1, 4000, 1500)))
        first, later, beside = self.ids(video)
        self.compare({first: self.member, later: self.member})
        self.assertEqual(self.word(video), 'go')
        self.change('UPDATE video_match SET revision=revision+1')
        self.compare({first: self.member, later: self.member, beside: self.member})
        self.assertEqual(self.word(video), 'twice')

    def test_two_family_members_when_the_import_asked_for_them(self):
        video = self.waits(faces=((1, 0, 9000), (2, 0, 9000)), sent=dict(minimumMembers=2, keepOut=[]))
        one, two = self.ids(video)
        self.compare({one: self.member, two: self.other})
        self.assertEqual(self.word(video), 'two', 'the second name may not be given')
        self.allow(self.other)
        self.assertEqual(self.word(video), 'go')

    def test_without_a_list_the_administrator_is_asked(self):
        video = self.sure_video(sent={})
        self.assertEqual(self.word(video), 'ask')
        for answer, why in (('nobody', 'go'), ('somebody', 'left')):
            self.change("UPDATE upload_batches SET payload=json_set(payload,'$.import.keepOutAnswer',?)", answer)
            self.assertEqual(self.word(video), why)

    def test_somebody_to_keep_out(self):
        video = self.waits(faces=((1, 0, 9000), (2, 0, 9000)), sent=dict(keepOut=[self.other]))
        one, two = self.ids(video)
        self.compare({one: self.member}, [(two, self.other)])
        self.assertEqual(self.given[-1]['away'], [(self.other,)])
        self.assertEqual(self.word(video), 'kept')
        self.change('UPDATE video_match SET revision=revision+1')
        self.compare({one: self.member})
        self.assertEqual(self.word(video), 'go')
        self.change('DELETE FROM video_doubt')
        self.assertEqual(self.word(video), 'comparing', 'the matching has not looked for this person')
        self.change('UPDATE video_match SET revision=revision+1')
        self.compare({one: self.member, two: self.other})
        self.assertEqual(self.word(video), 'kept', 'surely there')

    def test_somebody_to_keep_out_whom_the_album_does_not_know(self):
        video = self.waits(faces=((1, 0, 9000), (2, 0, 9000)), sent=dict(keepOut=[], keepOutOthers=True))
        one, two = self.ids(video)
        self.compare({one: self.member})
        self.assertEqual(self.word(video), 'kept')
        self.change('UPDATE video_match SET revision=revision+1')
        self.compare({one: self.member, two: self.other})
        self.assertEqual(self.word(video), 'go', 'every face is somebody the album knows')


class Again(Sure):
    """The faces of videos that were read before the album kept how clear a face is."""

    def old(self, client='v-1', *faces):
        video = self.waits(client, faces=faces or ((1, 0, 9000), (2, 0, 9000)))
        self.change('UPDATE video_read SET version=0 WHERE video=?', video)
        self.change('UPDATE video_face SET strong=0,start=NULL WHERE video=?', video)
        return video

    def next(self):
        with closing(self.store.connect()) as db:
            return vp.again(db, set())

    def saved(self, video):
        with closing(self.store.connect()) as db:
            return [tuple(row) for row in db.execute('SELECT id,track,member,aside,start,strong FROM video_face WHERE video=? ORDER BY id', (video,))]

    def test_one_at_a_time_in_their_order_and_never_during_an_import(self):
        first, second = self.old('v-1'), self.old('v-2')
        self.assertEqual(self.next(), first)
        self.assertEqual(self.word(first), 'reading')
        self.read(first, (1, 0, 9000), (2, 0, 9000))
        self.assertEqual(self.next(), second, 'after a restart it goes on here')
        for status in ('received', 'queued', 'processing'):
            self.change('UPDATE video_files SET status=? WHERE id=?', status, first)
            self.assertIsNone(self.next(), status)
        self.change("UPDATE video_files SET status='similar' WHERE id=?", first)
        self.assertEqual(self.next(), second)
        self.change('INSERT INTO video_read_failure VALUES(?,3,0)', second)
        with closing(self.store.connect()) as db:
            self.assertIsNone(vp.again(db, {second}))

    def test_the_same_faces_keep_their_answers(self):
        video = self.old()
        one, two = self.ids(video)
        self.ask_faces(action='teach', face=one, member=self.member)
        self.ask_faces(action='aside', face=two)
        self.read(video, (1, 0, 9000), (2, 0, 9000))
        self.assertEqual(self.saved(video), [(one, 1, self.member, 0, 0, 1), (two, 2, None, 1, 0, 1)])
        self.assertIsNone(self.next())

    def test_other_faces_replace_the_old_ones_only_without_an_answer(self):
        video = self.old()
        one, two = self.ids(video)
        self.read(video, (1, 0, 9000), (3, 700, 9000))
        self.assertEqual([row[1:] for row in self.saved(video)], [(1, None, 0, 0, 1), (2, None, 0, 700, 1)])
        self.assertFalse({one, two} & {row[0] for row in self.saved(video)})
        other = self.old('v-2')
        one, two = self.ids(other)
        self.ask_faces(action='teach', face=one, member=self.member)
        self.read(other, (1, 0, 9000), (3, 700, 9000))
        self.assertEqual(self.saved(other), [(one, 1, self.member, 0, None, 0), (two, 2, None, 0, None, 0)])
        self.assertIsNone(self.next(), 'it is not read for ever')

    def test_faces_that_were_forgotten_do_not_come_back(self):
        video = self.old()
        with closing(self.store.connect()) as db, db:
            vp.clear(db, self.member)
        self.assertIsNone(self.next())
        self.read(video, (1, 0, 9000))
        self.assertEqual(self.saved(video), [])
        self.assertEqual(self.word(video), 'forgotten')

    def test_the_worker_reads_an_old_video_again(self):
        video = self.old()
        self.store.videos.target(video, 'play').write_bytes(b'film')
        asked, compare = [], self.reader.child

        def child(module, *args, stopped, **options):
            if module != 'video_tracks':
                return compare(module, *args, stopped=stopped, **options)
            asked.append(args[1])
            with closing(sqlite3.connect(args[5])) as db, db:
                db.execute('CREATE TABLE video_tracks(video,track,start_ms,end_ms,play_ms,vector,crop,question,strong)')
                db.executemany('INSERT INTO video_tracks VALUES(?,?,?,?,?,?,?,?,1)', [
                    (video, n, 0, 8500, 0, vector(n), b'crop', n) for n in (1, 2)])

        self.reader.child = child
        self.store.videos.match_after = [float('inf')] * 2
        self.assertTrue(vp.read_next(self.store, self.reader, self.server.admin))
        self.assertEqual(asked, [self.store.videos.target(video, 'play')])
        self.assertEqual([row[4:] for row in self.saved(video)], [(0, 1), (0, 1)])
        self.assertFalse(vp.read_next(self.store, self.reader, self.server.admin))


class Adding(Sure):
    """The step of the worker, the names it gives, and the way back."""

    def look(self):
        return video_own.step(self.store, self.server.admin)

    def added(self, client='v-1', *people, faces=None, **more):
        """A video that the album has added because it is sure of these people."""
        people = people or (self.member,)
        video = self.waits(client, faces=faces or tuple((n, 0, 9000) for n in range(1, len(people) + 1)), **more)
        self.change('UPDATE video_match SET revision=revision+1')
        self.compare(dict(zip(self.ids(video), people)))
        self.assertTrue(self.look())
        self.settled(video, 'published')
        return video

    def people(self, video):
        """Whom the family sees in it."""
        status, raw, _ = self.fetch('/api/library/year/2026')
        self.assertEqual(status, 200, raw)
        return next(item for shown in json.loads(raw)['events'] for item in shown['photos'] if item['id'] == 'upload-' + video)['people']

    def own(self, query=''):
        status, answer = self.admin('/api/admin/people/auto-name/added' + query)
        self.assertEqual(status, 200, answer)
        return answer

    def back(self, video):
        return self.admin('/api/admin/people/auto-name/back', {'photo': 'upload-' + video})

    def assertBack(self, video):
        status, details = self.state(video)
        self.assertEqual((status, details['sentBack'], details['awaitPeople'], details['asked']['recognize'], details['asked']['members']),
                         ('similar', True, True, True, []))
        self.assertFalse(details.keys() & {'ownStep', 'held', 'named'})
        self.assertEqual((self.where(video), self.word(video)), ([], 'back'))
        self.change('UPDATE video_match SET revision=revision+1')
        self.compare(dict.fromkeys(self.ids(video), self.member))
        self.assertFalse(self.look(), 'it was added again')

    def test_a_sure_video_goes_into_its_event_with_the_name_over_it(self):
        video = self.added()
        event, = self.where(video)
        self.assertEqual(event['photos'][0]['people'], [], 'the name is not written into the event')
        self.assertEqual(self.people(video), [self.store.family_rules.members[self.member]])
        with closing(self.store.connect()) as db:
            self.assertEqual(vp.origins(db), {('upload-' + video, self.member): False})
            self.assertEqual(db.execute('SELECT count(member) FROM video_face').fetchone()[0], 0, 'it teaches nothing')
        self.allow(self.member, state='off', enabled=0)
        self.assertEqual(self.people(video), [])
        self.assertTrue(self.where(video), 'the video stays')

    def test_it_looks_again_only_after_a_change(self):
        video = self.waits(sent={})
        self.compare({self.ids(video)[0]: self.member})
        self.assertFalse(self.look())
        with patch.object(video_own, 'judge', side_effect=AssertionError('nothing has changed')):
            self.assertFalse(self.look())
        status, _ = self.admin('/api/admin/videos/keep-out', {'imports': self.waiting()['own']['asks'][0]['batches'], 'answer': 'nobody'})
        self.assertEqual(status, 200)
        self.assertTrue(self.look())

    def on_its_way(self):
        """A video that the album has decided to add, and that no event shows yet. The album's own thread leaves it alone:
        it would place the video before the test has changed something."""
        place, here = video_places.place_next, threading.get_ident()
        self.enterContext(patch.object(video_places, 'place_next', lambda store: threading.get_ident() == here and place(store)))
        video = self.waits()
        self.compare({self.ids(video)[0]: self.member})
        self.assertTrue(video_own.step(self.store, self.server.admin))
        self.assertEqual((self.state(video)[0], bool(self.where(video))), ('ready', False))
        return video

    def test_changed_rule_and_unverified_photo_input_block_video(self):
        video = self.waits()
        self.compare({self.ids(video)[0]: self.member})
        with patch.object(video_own.matching, 'RULE', 'next'):
            self.assertEqual(self.word(video), 'comparing')
            self.assertFalse(self.look())
            self.compare({self.ids(video)[0]: self.member})
            self.live.seen = None
            self.assertFalse(self.look())
            self.verified()
            self.assertTrue(self.look())
        # The rule changed again after the first decision.
        video_places.place_next(self.store)
        self.assertEqual((self.state(video)[0], self.where(video)), ('similar', []))

    def test_face_jobs_block_new_videos_but_leave_given_names(self):
        earlier = self.added()
        names = self.people(earlier)
        video = self.waits('v-2')
        self.compare({self.ids(video)[0]: self.member})
        self.change("INSERT INTO processing_job(kind,module,retry,version,digest,total) VALUES('rescore-all','faces','wait','v','x',1)")
        for state in ('queued', 'working', 'failed'):
            self.change("UPDATE processing_job SET state=? WHERE retry='wait'", state)
            self.assertFalse(self.look())
            self.assertEqual(self.people(earlier), names)
            self.assertFalse(self.where(video))

    def test_changed_photo_input_blocks_the_last_step(self):
        video = self.on_its_way()
        self.change('UPDATE people_generation SET revision=revision+1')
        video_places.place_next(self.store)
        self.assertEqual((self.state(video)[0], self.where(video)), ('similar', []))

    def test_matching_failure_shown_until_success(self):
        video = self.waits()
        self.broken = RuntimeError('unavailable')
        for attempt in range(3):
            with self.assertRaises(RuntimeError):
                self.step()
            self.assertEqual(self.waiting()['own']['comparisonFailed'], attempt == 2)
            self.assertFalse(self.look())
        self.broken = None
        self.compare({self.ids(video)[0]: self.member})
        self.assertFalse(self.waiting()['own']['comparisonFailed'])
        self.assertTrue(self.look())

    def test_switch_off_returns_video_before_placement_or_restart(self):
        video = self.on_its_way()
        with closing(self.store.connect()) as db, db:
            db.execute('BEGIN IMMEDIATE')
            library_names.stop(db, self.member, 'off')
            status, raw = db.execute('SELECT status,details FROM video_files WHERE id=?', (video,)).fetchone()
            self.assertEqual(status, 'similar')
            self.assertTrue(json.loads(raw)['asked']['recognize'])
            self.assertNotIn('ownStep', json.loads(raw))
            self.assertFalse(db.execute('SELECT 1 FROM video_system WHERE video=?', (video,)).fetchone())
            db.rollback()
        self.assertEqual(self.state(video)[0], 'ready')

    def test_hide_returns_video_before_placement_or_restart(self):
        sibling = self.ready('v-2', where=HOME)
        self.finish('v-2')
        self.assertTrue(self.where(sibling))
        video = self.on_its_way()
        self.change('UPDATE video_files SET batch=? WHERE id=?', self.batch, video)
        path = '/api/admin/imports/'
        preview = self.admin(path+'preview', dict(batch=self.batch))[1]
        status, result = self.admin(path+'hide', dict(batch=self.batch, ticket=preview['ticket']))
        self.assertEqual(status, 200, result)
        self.assertEqual(self.state(video)[0], 'similar')
        self.assertTrue(self.state(video)[1]['awaitPeople'])
        self.assertFalse(self.where(video))
        self.assertEqual(self.change_and_read('SELECT count(*) FROM video_system')[0], 0)

    def test_hidden_import_stops_a_video_on_its_way(self):
        video = self.on_its_way()
        batch, = self.change_and_read('SELECT batch FROM video_files WHERE id=?', video)
        self.change('INSERT INTO import_hidden VALUES(?,?,?)', batch, 'upload-other', 'receipt')
        video_places.place_next(self.store)
        self.assertEqual((self.state(video)[0], self.where(video)), ('similar', []))
        self.assertEqual(self.word(video), 'hidden')
        self.change('DELETE FROM import_hidden WHERE batch=?', batch)
        self.verified()
        self.look()
        video_places.place_next(self.store)
        self.assertTrue(self.where(video))

    def test_a_permission_taken_away_on_the_way_holds_the_video(self):
        video = self.on_its_way()
        self.allow(self.member, state='off', enabled=0)
        video_places.place_next(self.store)
        self.assertEqual((self.state(video)[0], bool(self.where(video))), ('similar', False))
        self.assertEqual(self.word(video), 'exam')
        self.assertEqual(self.change_and_read('SELECT count(*) FROM video_system')[0], 0)
        self.allow(self.member)
        self.compare({self.ids(video)[0]: self.member})
        self.look()
        video_places.place_next(self.store)
        self.assertTrue(self.where(video), 'it goes in when the permission is back')

    def test_a_permission_taken_away_at_the_last_moment_holds_the_video(self):
        video, groups = self.on_its_way(), self.store.auto_groups

        def late(*args, **more):
            self.allow(self.member, state='off', enabled=0)
            return groups(*args, **more)
        with patch.object(self.store, 'auto_groups', late):
            video_places.place_next(self.store)
        self.assertFalse(self.where(video))
        video_places.place_next(self.store)
        self.assertEqual((self.state(video)[0], bool(self.where(video))), ('similar', False))

    def test_the_second_look_keeps_a_good_video_and_its_step(self):
        video = self.on_its_way()
        before = json.loads(self.change_and_read('SELECT details FROM video_files WHERE id=?', video)[0])['ownStep']
        video_places.place_next(self.store)
        self.assertTrue(self.where(video))
        self.assertEqual(json.loads(self.change_and_read('SELECT details FROM video_files WHERE id=?', video)[0])['ownStep'], before)

    def test_a_few_at_a_time_and_nothing_before_got_it(self):
        videos = [self.waits(f'v-{n}') for n in range(3)]
        self.compare({self.ids(video)[0]: self.member for video in videos})
        self.change('DELETE FROM settings WHERE key=?', own_adds.ANNOUNCED)
        self.assertFalse(self.look())
        self.read_news()
        with patch.object(video_own, 'ONCE', 2):
            self.assertTrue(self.look())
        self.settled(videos[0], 'published')
        # The first event changes the photo input. Run the next photo poll before continuing.
        self.until(lambda: self.state(videos[1])[0] != 'ready')
        self.verified()
        if self.state(videos[1])[0] == 'similar':
            with patch.object(video_own, 'ONCE', 1):
                self.assertTrue(self.look())
        self.settled(videos[1], 'published')
        self.verified()
        self.assertEqual(self.state(videos[2])[0], 'similar')
        self.change("INSERT INTO admin_log(at,action,photo,event,kind,admin) VALUES('','x','','','','')")
        self.assertTrue(self.look())

    def test_the_next_import_goes_on_after_the_first_one_is_in(self):
        """The first video in the album changes the photo input, and the last check lets the videos of other imports wait again.
        The comparison itself stays the same, so nothing but the revision of the input tells that they can go on."""
        place, here = video_places.place_next, threading.get_ident()
        self.enterContext(patch.object(video_places, 'place_next', lambda store: threading.get_ident() == here and place(store)))
        videos = [self.waits(f'v-{n}') for n in range(3)]
        self.compare({self.ids(video)[0]: self.member for video in videos})
        compared = self.change_and_read('SELECT done FROM video_match')
        for left in (2, 1, 0):
            self.assertTrue(self.look(), f'{left + 1} videos are sure and wait')
            self.assertFalse(self.look(), 'all of them are on their way')
            for _ in range(12):
                video_places.place_next(self.store)
            states = sorted(self.state(video)[0] for video in videos)
            self.assertEqual(states, ['published'] * (3 - left) + ['similar'] * left)
            self.verified()
        self.assertEqual(self.change_and_read('SELECT done FROM video_match'), compared)
        self.assertFalse(self.look())

    def test_what_changed_during_the_look_counts(self):
        video = self.waits()
        self.compare({self.ids(video)[0]: self.member})
        judge, calls = video_own.judge, []

        def later(db, videos=None, people=None):
            calls.append(videos)
            if len(calls) == 2:
                db.execute("UPDATE video_files SET details=json_set(details,'$.privacy','hold') WHERE id=?", (video,))
            return judge(db, videos, people)
        with patch.object(video_own, 'judge', later):
            self.assertFalse(self.look())
        self.assertEqual(self.state(video)[0], 'similar')

    def test_somebody_who_is_not_shown_in_the_album_is_not_named(self):
        video = self.waits()
        self.compare({self.ids(video)[0]: self.member})
        with patch.object(video_own, 'family', return_value={self.other}):
            self.assertFalse(self.look())
        self.assertEqual(self.state(video)[0], 'similar')

    def test_the_list_and_the_way_back(self):
        video = self.added()
        answer = self.own()
        self.assertEqual((answer['total'], answer['photos'][0]['photo'], answer['photos'][0]['names'], answer['photos'][0]['media'], answer['photos'][0]['canReturn']),
                         (1, 'upload-' + video, [self.member], 'video', True))
        self.assertEqual(self.own('?member=' + self.member)['total'], 1)
        self.assertEqual(self.own('?member=' + self.other)['total'], 0)
        self.assertEqual(self.back(video), (200, {'ok': True, 'sentBack': 1, 'stayed': 0}))
        self.assertBack(video)
        self.assertEqual(self.own()['total'], 0)
        self.assertEqual(self.back(video)[0], 404)
        self.assertEqual(self.decide('allow', video)[0], 200, 'a person can still add it')
        self.settled(video, 'published')
        self.assertEqual(self.own()['total'], 0)

    def test_a_video_somebody_has_worked_on_stays(self):
        video = self.added()
        status, answer = self.admin('/api/admin/videos/names', {'video': video, 'members': [self.other]})
        self.assertEqual(status, 200, answer)
        self.assertFalse(self.own()['photos'][0]['canReturn'])
        self.assertEqual(self.back(video), (200, {'ok': True, 'sentBack': 0, 'stayed': 1}))
        self.assertEqual(len(self.where(video)), 1)

    def test_a_stranger_sends_it_back_and_pauses_the_names(self):
        video, kept = self.added('v-1'), self.added('v-2')
        face, = self.ids(video)
        named = {item['id']: item['automatic'] for item in self.faces('named')}
        self.assertEqual(named[face], self.member)
        answer = self.ask_faces(action='aside', face=face)
        self.assertEqual((answer['ownPaused'], answer['sentBack']), ([self.member], 1))
        self.assertEqual(self.where(video), [])
        self.assertEqual(self.state(video)[0], 'similar')
        with closing(self.store.connect()) as db:
            self.assertEqual(library_names.row(db, self.member)['state'], 'paused')
        self.assertTrue(self.where(kept))
        self.assertEqual(self.people(kept), [], 'the other names wait until somebody turns them on again')

    def test_another_name_corrects_it_and_the_video_stays(self):
        video = self.added()
        face, = self.ids(video)
        answer = self.ask_faces(action='teach', face=face, member=self.other)
        self.assertEqual((answer['ownPaused'], answer['sentBack']), ([self.member], 0))
        self.assertEqual((len(self.where(video)), self.people(video)), (1, [self.store.family_rules.members[self.other]]))
        with closing(self.store.connect()) as db:
            self.assertEqual(library_names.row(db, self.member)['state'], 'paused')

    def test_the_same_name_confirms_it(self):
        video = self.added()
        answer = self.ask_faces(action='teach', face=self.ids(video)[0], member=self.member)
        self.assertNotIn('ownPaused', answer)
        self.assertEqual(self.people(video), [self.store.family_rules.members[self.member]])
        self.assertFalse(self.own()['photos'][0]['canReturn'], 'somebody has worked on it')

    def test_forgetting_a_person_stops_a_video_on_its_way(self):
        """In the same step: an older version of the album does not ask once more before it adds the video."""
        path = '/api/admin/people/auto-name/forget'
        video = self.on_its_way()
        status, info = self.admin(path + '?member=' + self.member)
        self.assertEqual(status, 200, info)
        status, said = self.admin(path, dict(member=self.member, revision=info['revision'], confirm=True, retry='forget-1'))
        self.assertEqual(status, 200, said)
        self.assertEqual((self.state(video)[0], 'ownStep' in self.state(video)[1], self.where(video)), ('similar', False, []))

    def test_forgetting_everybody_stops_it_too(self):
        video = self.on_its_way()
        with closing(self.store.connect()) as db, db:
            vp.clear(db)
        self.assertEqual((self.state(video)[0], 'ownStep' in self.state(video)[1]), ('similar', False))

    def test_forgetting_a_person_takes_only_this_name(self):
        self.allow(self.other)
        video = self.added('v-1', self.member, self.other)
        with closing(self.store.connect()) as db, db:
            vp.clear(db, self.member)
            self.assertEqual({member for _, member in video_own.named(db).values()}, {self.other})
            vp.clear(db)
            self.assertEqual(video_own.named(db), {})
        self.assertTrue(self.where(video))

    def test_a_copy_of_a_hidden_video_waits_as_before(self):
        video = self.waits()
        self.compare({self.ids(video)[0]: self.member})
        with patch.object(video_places.video_twins, 'earlier', lambda uploads, rows: {row['id']: ('x', '', True) for row in rows}):
            self.assertTrue(self.look())
            self.settled(video, 'similar')
        details = self.state(video)[1]
        self.assertEqual((details['likeHidden'], details['awaitPeople'], details['asked']['recognize'], 'ownStep' in details), (True, True, True, False))
        with closing(self.store.connect()) as db:
            self.assertFalse(db.execute('SELECT 1 FROM video_system').fetchone())

    def test_a_deleted_video_leaves_no_name(self):
        video = self.added()
        self.change("UPDATE video_files SET status='removed' WHERE id=?", video)
        with closing(self.store.connect()) as db:
            self.assertFalse(db.execute('SELECT 1 FROM video_system').fetchone())


class Asking(Sure):
    """Whom somebody keeps out: what an app sends, and the question for imports without it."""

    def open(self, **more):
        return self.ask('/api/import/batches', {'source': 'folder', 'library': 'one', 'media': 'video', **more})

    def test_what_an_app_sends(self):
        self.assertIs(self.ask('/api/import/info')[1]['video']['keepOut'], True)
        for sent, kept in (({}, {}), (dict(keepOut=[]), dict(keepOut=[])), (dict(keepOut=[self.member], keepOutOthers=False), dict(keepOut=[self.member])),
                           (dict(keepOut=[], keepOutOthers=True), dict(keepOut=[], keepOutOthers=True)),
                           (dict(keepOut=['somebody-gone', self.member]), dict(keepOut=[self.member], keepOutOthers=True))):
            status, answer = self.open(**sent)
            self.assertEqual(status, 201, answer)
            with closing(self.store.connect()) as db:
                raw, = db.execute('SELECT payload FROM upload_batches WHERE id=?', (answer['id'],)).fetchone()
            said = json.loads(raw)['import']
            self.assertEqual({key: said[key] for key in said if key.startswith('keepOut')}, kept)
            self.assertNotIn('keepOut', json.dumps(self.store.sender_view(answer['id'])))
        for wrong in (dict(keepOut='x'), dict(keepOut=[1]), dict(keepOut=None), dict(keepOutOthers=True), dict(keepOut=[], keepOutOthers=1)):
            self.assertEqual(self.open(**wrong)[0], 400, wrong)

    def sent_by(self, client, library, sure=True):
        """Each video has a batch of its own, as the apps send them."""
        video = self.waits(client, sent=dict(library=library))
        if sure:
            self.known[self.ids(video)[0]] = self.member
        return video

    def test_the_question_is_asked_once_for_each_import(self):
        self.known = {}
        one, two = self.sent_by('v-1', 'one'), self.sent_by('v-2', 'one')
        other, unsure = self.sent_by('v-3', 'two'), self.sent_by('v-4', 'three', sure=False)
        self.compare(self.known)
        own = self.waiting()['own']
        self.assertEqual(own['waits'], {'ask': 3, 'nobody': 1})
        self.assertEqual([(ask['videos'], ask['answered']) for ask in own['asks']], [(2, False), (1, False)])
        first, second = own['asks']
        keep_out = '/api/admin/videos/keep-out'
        later = self.sent_by('v-5', 'one')                   # after the page was read
        self.assertEqual(self.admin(keep_out, {'imports': second['batches'], 'answer': 'somebody'})[0], 200)
        self.assertEqual(self.admin(keep_out, {'imports': first['batches'], 'answer': 'nobody'})[0], 200)
        self.compare(self.known)
        self.assertEqual({video: self.word(video) for video in (one, two, other, unsure, later)},
                         {one: 'go', two: 'go', other: 'left', unsure: 'nobody', later: 'ask'})
        self.assertEqual(sorted((ask['videos'], ask['answered']) for ask in self.waiting()['own']['asks']), [(1, False), (1, True)])
        self.assertEqual(self.admin(keep_out, {'imports': second['batches'], 'answer': 'nobody'})[0], 200, 'the answer can be changed')
        self.assertEqual(self.word(other), 'go')

    def test_an_answer_does_not_touch_an_import_with_another_answer(self):
        self.known = {}
        path = '/api/admin/videos/keep-out'
        old = self.sent_by('v-1', 'one')
        self.compare(self.known)
        self.assertEqual(self.admin(path, {'imports': self.waiting()['own']['asks'][0]['batches'], 'answer': 'somebody'})[0], 200)
        new = self.sent_by('v-2', 'one')
        self.compare(self.known)
        pending, = [ask for ask in self.waiting()['own']['asks'] if not ask['answered']]
        self.assertEqual((pending['videos'], len(pending['batches'])), (1, 1))
        self.assertEqual(self.admin(path, {'imports': pending['batches'], 'answer': 'nobody'})[0], 200)
        self.assertEqual((self.word(old), self.word(new)), ('left', 'go'))
        video_own.step(self.store, self.server.admin)
        video_places.place_next(self.store)
        self.assertEqual((bool(self.where(old)), bool(self.where(new))), (False, True))

    def test_an_import_that_was_still_arriving_is_a_new_question(self):
        self.known = {}
        batch = self.new_batch(library='one')                 # begun first, finished last
        first = self.sent_by('v-1', 'one')
        self.compare(self.known)
        question, = self.waiting()['own']['asks']
        later = self.ready('v-2', where=HOME, batch=batch)
        self.finish('v-2', batch=batch, members=[], recognize=True)
        self.read(later, (1, 0, 9000))
        self.known[self.ids(later)[0]] = self.member
        self.compare(self.known)
        self.assertEqual(self.admin('/api/admin/videos/keep-out', {'imports': question['batches'], 'answer': 'nobody'})[0], 200)
        self.assertEqual((self.word(first), self.word(later)), ('go', 'ask'))

    def test_wrong_answers(self):
        video = self.waits(sent=dict(keepOut=[]))
        batch, = self.change_and_read('SELECT batch FROM video_files WHERE id=?', video)
        for payload, status in (({'imports': [batch], 'answer': 'nobody'}, 404), ({'imports': ['x' * 32], 'answer': 'nobody'}, 404), ({'imports': [], 'answer': 'nobody'}, 404),
                                ({'imports': [batch], 'answer': 'perhaps'}, 400), ({'imports': [3], 'answer': 'nobody'}, 400), ({'imports': batch, 'answer': 'nobody'}, 400)):
            self.assertEqual(self.admin('/api/admin/videos/keep-out', payload)[0], status, payload)


class DryRun(Sure):
    def run_it(self, *more):
        command = [sys.executable, '-B', '-m', 'hosting.video_own', str(self.root / 'album.sqlite3'), *more]
        return subprocess.run(command, cwd=Path(__file__).parent, capture_output=True, text=True, encoding='utf-8')

    def test_it_counts_and_writes_the_ids_and_changes_nothing(self):
        sure, asked, other = self.waits('v-1'), self.waits('v-2', sent={}), self.waits('v-3', faces=())
        self.compare({self.ids(video)[0]: self.member for video in (sure, asked)})
        with closing(self.store.connect()) as db:
            before = list(db.iterdump())
        out = self.root / 'ids.tsv'
        done = self.run_it('--ids', str(out))
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual([line.split()[0] + line.split()[-1] for line in done.stdout.splitlines()], ['3wait', '1(go)', '1(ask)', '1(empty)'])
        for private in (sure, self.member):
            self.assertNotIn(private, done.stdout + done.stderr)
        self.assertEqual(out.read_text(encoding='utf-8'), f'{sure}\tgo\t{self.member}\n{asked}\task\t{self.member}\n{other}\tempty\t\n')
        if os.name == 'posix':
            self.assertEqual(out.stat().st_mode & 0o777, 0o600)
        self.assertNotEqual(self.run_it('--ids', str(out)).returncode, 0, 'it writes over no file')
        with closing(self.store.connect()) as db:
            self.assertEqual(list(db.iterdump()), before)

    def test_an_album_that_this_version_has_not_seen(self):
        old = self.root / 'old.sqlite3'
        sqlite3.connect(old).close()
        done = subprocess.run([sys.executable, '-B', '-m', 'hosting.video_own', str(old)], cwd=Path(__file__).parent, capture_output=True, text=True, encoding='utf-8')
        self.assertEqual((done.returncode, done.stdout), (2, ''))
        self.assertIn('Has this version of the album run on it?', done.stderr)


if __name__ == '__main__':
    unittest.main()
