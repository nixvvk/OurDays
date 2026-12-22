"""The backup of an album with videos: what is copied, what is left out, and that it comes back."""
from contextlib import closing
import json
import os
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest import mock

from hosting import backup
import restore
import restore_check
from test_videos_base import VIDEO, VideoAlbum

PARTS = ('uploads/images', 'uploads/originals', 'uploads/video')
COPY = b'0123456789'


class VideoBackupTests(VideoAlbum):
    def setUp(self):
        super().setUp()
        place = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(place.cleanup)
        self.folder = Path(place.name).resolve()

    def open_album(self):
        super().open_album()
        self.keeper = self.server.backup
        self.keeper.family_path = Path(__file__).resolve().parent / 'fixtures/lantern-bay-family.json'

    def video(self, name, status='published'):
        """A finished video. Its bytes differ from the others, or the album would find a copy."""
        content = VIDEO + name.encode()
        video = self.start(content, client='v-' + name)[1]['video']
        self.send(video, content)
        self.until(lambda: self.row(video)['status'] == 'queued')
        self.in_album(video, COPY, 'day-' + name)
        self.file(video).unlink()           # moved to the originals when the copy was made
        if status != 'published':
            self.change('DELETE FROM upload_events WHERE id=?', 'day-' + name)
            self.change('UPDATE video_files SET status=? WHERE id=?', status, video)
        return video

    def back_up(self, **more):
        if not self.keeper.folder():
            self.keeper.set_folder(str(self.folder))
        return self.keeper.run(**more)

    def saved(self):
        """The ids that have a file in the backup, for each folder."""
        root = self.folder / 'album-backup'
        return {part: {path.name[:32] for path in (root / part).glob('*')} for part in PARTS}

    def test_a_finished_video_is_copied_and_an_unfinished_one_is_not(self):
        shown, held = self.video('one'), self.video('two', 'ready')
        half = self.start(VIDEO + b'half', client='v-half')[1]['video']
        self.piece(half, 0, VIDEO + b'half')
        # Made, but its pictures are not checked: the row waits, and all its files are there already.
        unchecked = self.video('three', 'queued')
        result = self.back_up()
        self.assertTrue(result['ok'], result)
        self.assertEqual(result['videos'], 2)
        self.assertEqual(self.saved(), {part: {shown, held} for part in PARTS})
        root = self.folder / 'album-backup'
        self.assertEqual((root / f'uploads/video/{shown}.mp4').read_bytes(), COPY)
        self.assertEqual((root / f'uploads/originals/{shown}.mp4').read_bytes(), VIDEO)
        with backup.opened(next((root / 'database').glob('*.sqlite3'))) as db:
            self.assertEqual({row[0] for row in db.execute('SELECT id FROM video_files')}, {shown, held})
        self.assertEqual(self.row(unchecked)['status'], 'queued', 'only the snapshot forgets it')
        restore_check.rehearse(root, self.folder)
        # Once it is checked, the next backup takes it.
        self.change("UPDATE video_files SET status='ready' WHERE id=?", unchecked)
        result = self.back_up()
        self.assertEqual((result['ok'], result['copied'], result['videos']), (True, 5, 3), result)

    def test_a_deleted_video_leaves_the_backup(self):
        kept, gone = self.video('one'), self.video('two')
        self.assertTrue(self.back_up()['ok'])
        with closing(self.store.connect()) as db, db:
            self.store.videos.forget(db, gone)
        self.change('DELETE FROM upload_events WHERE id=?', 'day-two')
        self.store.unlink_deleted_files([gone])
        result = self.back_up()
        self.assertEqual((result['ok'], result['removed']), (True, 5), result)
        self.assertEqual(self.saved(), {part: {kept} for part in PARTS})

    def test_a_lost_file_stops_the_backup_and_removes_nothing(self):
        video = self.video('one')
        self.assertTrue(self.back_up()['ok'])
        for size in ('play', 'thumb'):
            path = self.store.videos.target(video, size)
            away = path.with_name('away')
            path.rename(away)
            result = self.back_up(removals=True)
            self.assertFalse(result['ok'])
            self.assertIn('Missing source files · 1', result['error'])
            self.assertEqual(result['videos'], 1, 'the backup from before still holds it')
            away.rename(path)
        self.assertEqual(self.saved(), {part: {video} for part in PARTS})
        shutil.rmtree(self.root / 'uploads/video')
        self.assertEqual(self.back_up(removals=True)['error'], backup.MISSING_SOURCE)

    def test_a_video_that_is_being_made_does_not_disturb(self):
        self.video('one')
        work = self.root / 'uploads/video/.work-x'
        work.mkdir()
        (work / 'copy.mp4').write_bytes(b'half')
        listed = os.walk

        def vanishing(folder, **more):
            for base, folders, names in listed(folder, **more):
                yield base, folders, names
                if Path(base) == self.root / 'uploads/video':
                    shutil.rmtree(work, ignore_errors=True)      # finished between two looks

        with mock.patch.object(backup.os, 'walk', vanishing):
            result = self.back_up()
        self.assertTrue(result['ok'], result)
        self.assertFalse(work.exists())

    def test_the_size_is_known_before_the_first_backup_with_videos(self):
        self.assertTrue(self.back_up()['ok'])
        self.assertNotIn('firstVideos', self.keeper.status())
        self.video('one')
        expected = {'count': 1, 'bytes': len(VIDEO) + len(b'one') + len(COPY)}
        self.assertEqual(json.loads(self.as_admin('/api/admin/backup')[1])['firstVideos'], expected)
        with mock.patch.object(backup.shutil, 'disk_usage', return_value=mock.Mock(free=0)):
            self.assertFalse(self.back_up()['ok'])
        self.assertEqual(self.keeper.status()['firstVideos'], expected)
        self.assertTrue(self.back_up()['ok'])
        self.assertNotIn('firstVideos', self.keeper.status())
        self.video('two')
        self.assertNotIn('firstVideos', self.keeper.status(), 'later ones are a part of the daily copy')
        self.keeper.set_folder('')
        self.assertNotIn('firstVideos', self.keeper.status())
        with tempfile.TemporaryDirectory() as other:
            self.keeper.set_folder(other)
            self.assertEqual(self.keeper.status()['firstVideos']['count'], 2, 'a new disk starts from nothing')
            self.keeper.set_folder('')

    def test_every_block_is_a_sign_of_life_and_can_be_the_last(self):
        self.video('one')
        seen, copy = [], shutil.copyfileobj

        def small(source, target, length):
            def write(data):
                seen.append(dict(self.keeper.progress))
                return target.write(data)
            copy(source, mock.Mock(write=write), 50_000)

        with mock.patch.object(backup.shutil, 'copyfileobj', small):
            self.assertTrue(self.back_up()['ok'])
        sent = [step['bytes'] for step in seen]
        self.assertEqual(sent, sorted(sent))
        self.assertGreater(len({step['bytes'] for step in seen if step['done'] == seen[-1]['done']} | set(sent)), 5)
        self.assertEqual(sent[-1], seen[-1]['ofBytes'])
        self.video('two')

        def stopping(source, target, length):
            self.keeper.stop.set()
            copy(source, target, length)

        with mock.patch.object(backup.shutil, 'copyfileobj', stopping):
            self.assertEqual(self.back_up()['error'], 'The backup was stopped')
        self.keeper.stop.clear()
        self.assertEqual(list((self.folder / 'album-backup').rglob('*.part')), [])

    def test_the_restored_album_plays_the_video(self):
        video = self.video('one')
        self.as_admin('/api/admin/backup')      # signing in makes the administrator
        with mock.patch.dict(os.environ, {'OURDAYS_BACKUP_MEDIA_DIGESTS': '1'}):
            self.assertTrue(self.back_up()['ok'])
        new = self.base / 'new'
        with mock.patch('builtins.print'):
            self.assertEqual(restore.main(self.folder, new, 'START'), 0)
        self.assertEqual((new / f'uploads/video/{video}.mp4').read_bytes(), COPY)
        self.stop()
        self.root, self.web = new, new / 'web'
        self.open_album()
        self.assertEqual(self.fetch(f'/api/upload-media/{video}/play')[:2], (200, COPY))
        self.assertEqual(self.fetch(f'/api/upload-media/{video}/thumb')[0], 200)
        # A file that is lost in the backup is found before anything is restored.
        (self.folder / f'album-backup/uploads/video/{video}.mp4').unlink()
        with mock.patch('builtins.print'):
            self.assertNotEqual(restore.main(self.folder, self.base / 'other', 'START'), 0)
        self.assertFalse((self.base / 'other').exists())


if __name__ == '__main__':
    unittest.main()
