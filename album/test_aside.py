"""What was set aside in Sort imports (hosting/aside.py): the list with its size, back to waiting, and deleted for good.
Made-up pictures and bytes."""
from contextlib import closing
import io
import json
import time
import unittest
from unittest.mock import patch

from PIL import Image

from hosting import aside, video_review
from test_admin_base import BackupBase
from test_admin_inbox import HeldInboxTests
from test_uploads import photo
from test_video_backup import BackupAlbum
from test_video_review import Reviewing, PRIVATE


def saved_again(content):
    """The same picture in another file, as a messenger makes it."""
    out = io.BytesIO()
    with Image.open(io.BytesIO(content)) as picture:
        picture.save(out, 'JPEG', quality=60, exif=picture.getexif())
    return out.getvalue()


class Photos:
    """Shared by the two photo suites below."""
    def aside(self, asked=''):
        status, answer = self.request('/api/admin/aside' + asked)
        self.assertEqual(status, 200, answer)
        return answer

    def files(self, ident):
        root = self.server.uploads.root
        return sorted(path.name for part in ('images', 'originals') for path in (root / part).glob(ident + '*'))

    def put_aside(self, *contents):
        """Photos that waited and were set aside, one step each."""
        ids = []
        for content in contents:
            _, ident = self.send(content)
            with closing(self.server.uploads.connect()) as db, db:
                db.execute("UPDATE upload_files SET status='similar' WHERE id=?", (ident,))
            self.assertEqual(self.server.uploads.held_dismiss([ident], video_review.new_step()), 1)
            ids.append(ident)
        return ids


class PhotoTests(Photos, HeldInboxTests):
    def test_the_list_counts_the_photos_and_their_files(self):
        first, second = self.put_aside(photo(3), photo(4))
        self.assertEqual(self.request('/api/admin/aside')[0], 401)
        self.login()
        answer = self.aside()
        self.assertEqual((answer['kind'], [item['id'] for item in answer['items']]), ('photo', [second, first]), 'the last one first')
        root = self.server.uploads.root
        wanted = sum(path.stat().st_size for ident in (first, second) for part in ('images', 'originals') for path in (root / part).glob(ident + '*'))
        self.assertEqual(answer['totals'], {'video': {'count': 0, 'bytes': 0}, 'photo': {'count': 2, 'bytes': wanted}})
        self.assertEqual(self.request(answer['items'][0]['thumb'], raw=True)[0], 200)
        self.assertEqual(self.request(answer['items'][0]['full'], raw=True)[0], 200)

    def test_deleted_photos_lose_their_files_and_stay_out(self):
        content = photo(3)
        first, second = self.put_aside(content, photo(4))
        self.login()
        for body in ({}, {'kind': 'photo', 'items': [first]}, {'kind': 'photo', 'items': [first], 'confirm': 2}, {'kind': 'photo', 'items': [first, first], 'confirm': 2},
                     {'kind': 'photo', 'items': ['../x'], 'confirm': 1}, {'kind': 'other', 'items': [first], 'confirm': 1}):
            self.assertEqual(self.request('/api/admin/aside/delete', body)[0], 400, body)
        self.assertEqual(len(self.files(first)), 4)
        status, done = self.request('/api/admin/aside/delete', {'kind': 'photo', 'items': [first], 'confirm': 1})
        self.assertEqual((status, done['deleted']), (200, 1), done)
        self.assertGreater(done['bytes'], 0)
        self.assertEqual((self.files(first), len(self.files(second))), ([], 4))
        self.assertEqual(self.state(first), ('deleted', {'reason': aside.REASON, 'aside': 1}))
        self.assertEqual([item['id'] for item in self.aside()['items']], [second])
        self.assertEqual(self.request('/api/admin/aside/delete', {'kind': 'photo', 'items': [first], 'confirm': 1})[0], 404)
        _, again = self.send(content)
        self.assertEqual(self.state(again)[0], 'removed', 'the same file is not taken again')

    def test_a_deleted_copy_does_not_shut_out_the_photo_of_the_album(self):
        event, shown = self.publish(photo(3))
        copy, = self.put_aside(saved_again(photo(3)))
        self.login()
        self.assertEqual(self.request('/api/admin/aside/delete', {'kind': 'photo', 'items': [copy], 'confirm': 1})[0], 200)
        with closing(self.server.uploads.connect()) as db:
            kept = json.loads(db.execute('SELECT payload FROM upload_timeline WHERE id=?', (event,)).fetchone()[0])
        self.assertEqual([p['id'] for p in kept['photos']], [shown])
        self.assertEqual(self.request('/api/upload-media/' + shown[7:] + '/full', raw=True)[0], 200)
        self.assertEqual(len(self.files(shown[7:])), 4)
        with closing(self.server.uploads.connect()) as db:
            fingerprint, = db.execute('SELECT fingerprint FROM removed_photos WHERE id=?', ('upload-' + copy,)).fetchone()
        self.assertIsNone(fingerprint)
        self.assertIsNone(self.server.uploads.removed_match(self.state(shown[7:])[1]['fingerprint']))

    def test_only_what_is_set_aside_can_be_deleted_here(self):
        event, shown = self.publish(photo(3))
        _, waiting = self.send(photo(4))
        with closing(self.server.uploads.connect()) as db, db:
            db.execute("UPDATE upload_files SET status='similar' WHERE id=?", (waiting,))
        self.login()
        for ident in (shown[7:], waiting):
            for action in ('delete', 'return'):
                self.assertEqual(self.request('/api/admin/aside/' + action, {'kind': 'photo', 'items': [ident], 'confirm': 1})[0], 404)
            self.assertEqual(len(self.files(ident)), 4)

    def test_all_photos_go_only_with_the_ticket_of_the_list_that_was_shown(self):
        ids = self.put_aside(photo(3), photo(4), photo(5))
        self.login()
        shown = self.aside()
        body = {'kind': 'photo', 'all': True, 'confirm': 3, 'ticket': shown['ticket']}
        later, = self.put_aside(photo(6))
        self.assertEqual(self.request('/api/admin/aside/delete', body)[0], 404, 'the administrator has not seen the fourth one')
        self.assertEqual(self.aside()['totals']['photo']['count'], 4)
        with patch.object(aside, 'PART', 2):
            status, done = self.request('/api/admin/aside/delete', {**body, 'confirm': 4, 'ticket': self.aside()['ticket']})
        self.assertEqual((status, done['deleted']), (200, 4), done)
        self.assertEqual([self.files(ident) for ident in (*ids, later)], [[]] * 4)
        self.assertEqual(self.aside()['totals']['photo'], {'count': 0, 'bytes': 0})

    def test_returned_photos_wait_again_and_the_rest_of_the_step_can_still_be_undone(self):
        ids = [self.send(photo(n))[1] for n in (3, 4)]
        with closing(self.server.uploads.connect()) as db, db:
            db.execute("UPDATE upload_files SET status='similar' WHERE id=?", (ids[0],))
            db.execute("UPDATE upload_files SET status='document' WHERE id=?", (ids[1],))
        step = video_review.new_step()
        self.server.uploads.held_dismiss(ids, step)
        self.login()
        self.assertEqual(self.request('/api/admin/aside/return', {'kind': 'photo', 'items': [ids[1]]})[1], {'ok': True, 'returned': 1})
        status, said = self.state(ids[1])
        self.assertEqual((status, 'held' in said), ('document', False))
        self.assertEqual([card['id'] for card in self.request('/api/admin/held')[1]['unsure']], [ids[1]])
        self.assertEqual(self.request('/api/admin/held/undo', {'batch': step})[1]['returned'], 1)
        self.assertEqual(self.state(ids[0])[0], 'similar')

    def test_undo_never_brings_a_deleted_photo_back(self):
        first, second = [self.send(photo(n))[1] for n in (3, 4)]
        with closing(self.server.uploads.connect()) as db, db:
            db.execute("UPDATE upload_files SET status='similar' WHERE id IN (?,?)", (first, second))
        step = video_review.new_step()
        self.server.uploads.held_dismiss([first, second], step)
        self.login()
        self.request('/api/admin/aside/delete', {'kind': 'photo', 'items': [first], 'confirm': 1})
        self.assertEqual(self.request('/api/admin/held/undo', {'batch': step})[1]['returned'], 1)
        self.assertEqual((self.state(first)[0], self.state(second)[0]), ('deleted', 'similar'))


class PhotoBackupTests(Photos, BackupBase):
    uploads = True
    send = HeldInboxTests.send

    def test_the_backup_lets_many_deleted_photos_go_without_a_question(self):
        self.new_event(3)
        self.put_aside(*[photo(n) for n in range(10, 18)])
        self.keeper.set_folder(str(self.folder))
        self.assertTrue(self.keeper.run()['ok'])
        self.login()
        shown = self.aside()
        status, done = self.request('/api/admin/aside/delete', {'kind': 'photo', 'all': True, 'confirm': 8, 'ticket': shown['ticket']})
        self.assertEqual((status, done['deleted']), (200, 8), done)
        after = self.keeper.run()
        self.assertEqual((after['ok'], after['error'], after['heldRemovals'], after['removed']), (True, '', 0, 32))


class VideoTests(Reviewing):
    def aside(self, asked=''):
        status, answer = self.admin('/api/admin/aside' + asked)
        self.assertEqual(status, 200, answer)
        return answer

    def files(self, video):
        return [size for size in ('full', 'preview', 'thumb', 'play') if self.store.videos.target(video, size).exists()]

    def test_the_largest_video_comes_first_with_the_day_it_goes_by_itself(self):
        small, large = self.held(playBytes=10), self.held('v-2', playBytes=9_000_000, **PRIVATE)
        self.held('v-3')
        for video in (small, large):
            self.assertEqual(self.decide('dismiss', video)[0], 200)
        answer = self.aside()
        self.assertEqual((answer['kind'], [item['id'] for item in answer['items']]), ('video', [large, small]))
        self.assertEqual(answer['totals']['video']['bytes'], sum(item['bytes'] for item in answer['items']))
        self.assertEqual([item['private'] for item in answer['items']], [True, False])
        self.assertAlmostEqual(answer['items'][0]['until'], time.time() + 30 * 86400, delta=60)
        self.assertEqual(self.as_admin(answer['items'][1]['full'])[:2], (200, b'copy'))
        self.assertEqual(self.as_admin(answer['items'][1]['thumb'])[:2], (200, b'thumb'))

    def test_a_deleted_video_loses_its_files_at_once_and_stays_out(self):
        gone, kept = self.held(), self.held('v-2')
        for video in (gone, kept):
            self.decide('dismiss', video)
        status, done = self.admin('/api/admin/aside/delete', {'kind': 'video', 'items': [gone], 'confirm': 1})
        self.assertEqual((status, done['deleted']), (200, 1), done)
        self.assertEqual((self.files(gone), len(self.files(kept))), ([], 4))
        self.assertEqual(self.state(gone), ('removed', {}))
        answer = self.aside()
        status, done = self.admin('/api/admin/aside/delete', {'kind': 'video', 'all': True, 'confirm': 1, 'ticket': answer['ticket']})
        self.assertEqual((status, self.files(kept), self.aside()['totals']['video']['count']), (200, [], 0), done)
        with closing(self.store.connect()) as db:
            row = db.execute('SELECT * FROM video_files WHERE id=?', (gone,)).fetchone()
            self.assertEqual(self.store.videos.known_copy(db, row)[0], 'removed', 'the same file is not taken again')

    def test_a_returned_video_waits_as_before(self):
        video = self.held(**PRIVATE)
        self.decide('dismiss', video)
        self.assertEqual(self.admin('/api/admin/aside/return', {'kind': 'video', 'items': [video]})[1], {'ok': True, 'returned': 1})
        self.assertEqual([card['id'] for card in self.waiting()['videos']], [video])
        self.assertEqual((self.state(video)[0], len(self.files(video))), ('similar', 4))

    def test_only_an_administrator_gets_anything(self):
        video = self.held()
        self.decide('dismiss', video)
        for path, payload in (('/api/admin/aside', None), ('/api/admin/aside/delete', {'kind': 'video', 'items': [video], 'confirm': 1}),
                              ('/api/admin/aside/return', {'kind': 'video', 'items': [video]})):
            self.assertEqual(self.ask(path, payload)[0], 401, path)
        self.assertEqual(len(self.files(video)), 4)


class VideoBackupTests(BackupAlbum):
    def test_the_backup_lets_a_deleted_video_go(self):
        video = self.video('one', 'dismissed')
        self.assertTrue(self.back_up()['ok'])
        self.assertIn(video, self.saved()['uploads/video'])
        status, body, _ = self.as_admin('/api/admin/aside/delete', {'kind': 'video', 'items': [video], 'confirm': 1})
        self.assertEqual(status, 200, body)
        done = self.back_up()
        self.assertEqual((done['ok'], done['heldRemovals']), (True, 0), done)
        self.assertNotIn(video, self.saved()['uploads/video'])


def load_tests(loader, tests, pattern):
    """Only the tests written here, not the ones of the suites that lend their helpers."""
    suite = unittest.TestSuite()
    for case in (PhotoTests, PhotoBackupTests, VideoTests, VideoBackupTests):
        suite.addTests(case(name) for name in vars(case) if name.startswith('test_'))
    return suite


if __name__ == '__main__':
    unittest.main()
