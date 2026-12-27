"""The second look at videos that an older rule held: such a video waits, as before, until the new decision is written."""
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from PIL import Image

from hosting import video_again, video_copies, video_frames, video_places, video_private
from test_video_frames import LOOK_NEXT, StateTests as _States
from test_video_places import HOME, Placing
from test_video_private import BODY, SCENE
from test_video_review import PRIVATE


class SecondLookTests(_States):
    """The album's own thread looks at them, after everything else."""

    def waiting(self, client, status='similar', **details):
        video = self.ready_to_check(client, frames=20, **details)
        self.change('UPDATE video_files SET status=? WHERE id=?', status, video)
        return video

    def setUp(self):
        super().setUp()
        self.store.videos.looked_again = True   # not before a test asks
        self.enterContext(patch.object(self.store, 'screening', SimpleNamespace(check=None, failed=False)))

    def begin(self):
        self.store.videos.looked_again = False
        self.store.videos.wake.set()

    def test_only_the_pictures_that_held_it_are_looked_at(self):
        video = self.waiting('v-1', privacy='hold', found=[{'at': 2, 'why': ['private']}, {'at': 6.5, 'why': ['private']}])
        self.answers = {6.5: SCENE}
        self.begin()
        self.until(lambda: self.row(video)['status'] == 'ready')
        details = self.details(video)
        self.assertEqual((self.looked, details['frames'], details['privacy'], 'found' in details, 'look' in details), ([2, 6.5], 20, 'clear', False, False))
        self.until(lambda: self.store.videos.looked_again)
        self.assertEqual(len(self.looked), 2, 'once is enough')

    def test_it_stays_held_when_the_new_rule_holds_it(self):
        video = self.waiting('v-1', privacy='hold', found=[{'at': 2, 'why': ['private']}, {'at': 4, 'why': ['private']}])
        self.answers = {2: BODY, 4: BODY}
        self.begin()
        self.until(lambda: self.details(video).get('rule') == video_private.RULE)
        details = self.details(video)
        self.assertEqual((self.row(video)['status'], details['privacy'], len(details['found']), 'secondLook' in details), ('similar', 'hold', 2, False))

    def test_what_is_left_alone(self):
        found = [{'at': 2, 'why': ['private']}]
        rows = [self.waiting('v-1', privacy='unavailable', found=[*found, {'at': 4, 'why': ['unavailable']}]),
                self.waiting('v-2', privacy='unavailable', found=[{'at': 0, 'why': ['small']}]),
                self.waiting('v-3', privacy='hold', found=found, rule=video_private.RULE),
                self.waiting('v-4', 'published', privacy='hold', found=found), self.waiting('v-5')]
        before = [tuple(self.row(video)) for video in rows]
        self.assertIs(video_again.look_again(self.store.videos), False)
        self.assertEqual([tuple(self.row(video)) for video in rows], before)

    def test_nothing_goes_free_while_a_check_is_missing(self):
        video = self.waiting('v-1', privacy='hold', found=[{'at': 2, 'why': ['private']}])
        with patch.object(self.store, 'screening', None):
            self.assertIsNone(video_again.look_again(self.store.videos))
        with patch.dict(self.store.processing_handlers):
            del self.store.processing_handlers['nudity']
            self.assertIsNone(video_again.look_again(self.store.videos))
        self.assertEqual(self.row(video)['status'], 'similar')


for _name in [name for name in dir(_States) if name.startswith('test_')]:
    setattr(SecondLookTests, _name, None)       # they run in their own file
del _States


class ReturningVideos(Placing):
    """Use a finished import with names. A clear second look can put it straight into a family event."""

    def old_video(self, mixed=False):
        video = self.ready(where=HOME, status='similar', frames=20, **PRIVATE)
        self.original = self.root / 'uploads' / 'originals' / (video + '.mp4')
        self.original.write_bytes(b'v-1' * 50)
        if mixed:
            self.ready('v-2', where=HOME)
            self.added(self.finish('v-1', 'v-2'), 1, 0, 1, 0)
        else:
            self.added(self.finish(), 0, 0, 1, 0)
        self.checks()
        return video

    def checks(self, during=None):
        """Every picture is clear now. `during` happens while the first one is looked at."""
        todo = [during] if during else []

        def picture(ff, play, at, out, stop):
            Image.new('RGB', (480, 320)).save(out)
            if todo:
                todo.pop()()

        reader = SimpleNamespace(check=lambda path: 'clear', failed=False, close=lambda: None)
        self.enterContext(patch.object(self.store, 'screening', reader))
        self.enterContext(patch.object(video_frames, 'picture', picture))
        self.enterContext(patch.object(type(self.store.videos), 'tools', staticmethod(lambda: {'state': 'ready', 'ffmpeg': 'ffmpeg'})))

    def look(self):
        self.store.videos.looked_again = False
        LOOK_NEXT(self.store.videos)

    def remains_private(self, video, status='similar'):
        self.look()
        video_places.place_next(self.store)
        self.assertEqual(self.where(video), [])
        self.assertEqual(self.fetch(f'/api/upload-media/{video}/play')[0], 404)
        self.assertEqual(self.state(video)[0], status)
        self.assertEqual(self.original.read_bytes(), b'v-1' * 50)

    def test_a_clear_video_goes_into_its_event(self):
        video = self.old_video()
        self.look()
        self.assertEqual(self.state(video)[0], 'ready')
        video_places.place_next(self.store)
        self.settled(video, 'published')
        self.assertTrue(self.where(video))
        self.assertNotIn('secondLook', self.state(video)[1])

    def test_nothing_changes_before_the_decision(self):
        """So a backup, a stop and an older version meet a video that waits."""
        video, seen = self.old_video(), []
        before = tuple(self.row(video))

        def during():
            seen.append(tuple(self.row(video)))
            raise video_copies.Stopped

        self.checks(during)
        self.look()
        self.assertEqual((seen, tuple(self.row(video))), ([before], before))
        self.look()
        self.assertEqual(self.state(video)[0], 'ready', 'the next look goes on')

    def test_a_missing_copy_for_watching_leaves_the_original(self):
        video = self.old_video()
        self.store.videos.target(video, 'play').unlink()
        self.remains_private(video)

    def test_the_checks_are_gone_after_a_restart(self):
        video = self.old_video()
        self.restart()
        self.enterContext(patch.object(self.store, 'screening', None))
        self.remains_private(video)

    def test_the_copy_changes_during_the_look(self):
        video = self.old_video()
        self.checks(lambda: self.store.videos.target(video, 'play').write_bytes(b'different video'))
        self.remains_private(video)

    def hide(self):
        path = '/api/admin/imports/'
        code, preview = self.admin(path + 'preview', dict(batch=self.batch))
        self.assertEqual((code, preview.get('count')), (200, 1), preview)
        self.assertEqual(self.admin(path + 'hide', dict(batch=self.batch, ticket=preview['ticket']))[0], 200)

    def test_the_import_is_hidden_during_the_look(self):
        video = self.old_video(mixed=True)
        self.checks(self.hide)
        self.remains_private(video)

    def test_the_import_is_hidden_after_the_decision(self):
        video = self.old_video(mixed=True)
        self.look()
        self.assertEqual(self.state(video)[0], 'ready')
        self.hide()
        self.remains_private(video)

    def test_the_import_is_hidden_after_a_person_allowed_the_video(self):
        video = self.old_video(mixed=True)
        before = self.state(video)
        with patch.object(video_places, 'place_next', return_value=False):      # it is on its way into an event
            self.assertEqual(self.decide('allow', video, privacyChecked=True)[0], 200)
            self.assertEqual(self.state(video)[0], 'ready')
            self.hide()
        status, details = self.state(video)
        self.assertEqual((status, details['found'], 'held' in details), (before[0], before[1]['found'], False))
        self.remains_private(video)
        self.assertEqual(self.decide('allow', video, privacyChecked=True)[0], 200, 'a later decision counts')
        self.settled(video, 'published')

    def test_the_import_is_hidden_before_a_checked_video_got_its_event(self):
        video = self.old_video(mixed=True)
        self.change("UPDATE video_files SET status='ready',details=json_remove(json_set(details,'$.privacy','clear'),'$.found') WHERE id=?", video)
        self.hide()
        self.remains_private(video)

    def test_a_check_that_was_missing_for_a_while(self):
        video = self.old_video()
        self.look()
        with patch.object(self.store, 'screening', None):
            video_places.place_next(self.store)
        self.assertEqual(self.state(video)[0], 'similar')
        self.restart()
        self.checks()
        self.look()
        video_places.place_next(self.store)
        self.assertTrue(self.where(video))

    def test_another_copy_of_the_same_size_is_not_trusted_later(self):
        video = self.old_video()
        play = self.store.videos.target(video, 'play')
        self.change("UPDATE video_files SET details=json_set(details,'$.playBytes',?) WHERE id=?", play.stat().st_size, video)
        other = self.base / 'replacement'
        other.write_bytes(b'X' * play.stat().st_size)
        self.checks(lambda: other.replace(play))
        self.look()
        self.remains_private(video)

    def test_a_name_typed_during_the_look_is_kept(self):
        video = self.old_video()
        self.checks(lambda: self.change("UPDATE video_files SET details=json_set(details,'$.note','typed') WHERE id=?", video))
        self.look()
        self.assertEqual(self.state(video)[0], 'similar', 'the decision was for an older state')
        self.look()
        self.assertEqual((self.state(video)[0], self.state(video)[1]['note']), ('ready', 'typed'))

    def test_the_same_video_was_removed_for_good(self):
        video = self.old_video()
        self.change("INSERT INTO removed_photos(id,sha,at) SELECT 'gone',sha256,'2026' FROM video_files WHERE id=?", video)
        self.remains_private(video)

    def test_undo_still_counts_after_the_next_start(self):
        video = self.old_video()
        self.decide('allow', video, privacyChecked=True)
        self.settled(video, 'published')
        last = self.waiting()['last']
        self.assertEqual(self.admin('/api/admin/held/undo', {'batch': last['step']})[0], 200)
        self.assertFalse(self.where(video))
        self.restart()
        self.checks()
        self.remains_private(video)

    def test_the_copy_changes_just_before_the_event_is_written(self):
        video = self.old_video()
        group = self.store.auto_groups

        def changed(*args, **kwargs):
            result = group(*args, **kwargs)
            self.store.videos.target(video, 'play').write_bytes(b'new copy')
            return result

        with patch.object(self.store, 'auto_groups', changed):
            self.remains_private(video)


if __name__ == '__main__':
    unittest.main()
