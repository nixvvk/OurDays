"""The backup of an album with videos: what is copied, what is left out, and that it comes back."""
from contextlib import closing
import json
import os
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest import mock

from hosting import backup, video_backup, video_copies, videos
import restore
import restore_check
from test_admin_base import admin_cookie
from test_videos_base import VIDEO, VideoAlbum

PARTS = ('uploads/images', 'uploads/originals', 'uploads/video')
COPY = b'0123456789'
MAKE_NEXT = videos.Videos.make_next       # before the shared album replaces it


class BackupAlbum(VideoAlbum):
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

    def small_disk(self, free):
        """A backup disk with this many free bytes. Nothing is kept back for later, unless a test says so."""
        self.enterContext(mock.patch.object(video_backup, 'reserve', lambda total, database: 0))
        disk = mock.Mock(total=10 ** 12, free=free)
        self.enterContext(mock.patch.object(backup.shutil, 'disk_usage', lambda path: disk))
        return disk

    def room_for(self, videos):
        """Free bytes for the database, the pictures and this many bytes of videos."""
        database = (self.root / 'album.sqlite3').stat().st_size
        pictures = sum(path.stat().st_size for part in ('uploads/images', 'web/assets') for path in (self.root / part).rglob('*') if path.is_file())
        return video_backup.SPARE + database + pictures + videos

    def two_sizes(self):
        """A small and a large video. Returns their ids and the bytes of each."""
        small, large = self.video('one'), self.video('two')
        self.store.videos.target(large, 'play').write_bytes(b'x' * 500_000)
        return small, large, len(VIDEO) + len(COPY), len(VIDEO) + 500_000


class VideoBackupTests(BackupAlbum):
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

    def test_a_small_disk_gets_the_photos_and_the_videos_that_fit(self):
        small, large, first, second = self.two_sizes()
        disk = self.small_disk(self.room_for(second))       # room for each of them, not for both
        result = self.back_up()
        self.assertTrue(result['ok'], result)
        missing = result['videosMissing']
        self.assertEqual((result['videos'], missing['count'], missing['bytes'], missing['lost']), (1, 1, second, 0))
        self.assertAlmostEqual(missing['space'], first, delta=8192)      # the pages of the database copy
        self.assertEqual(self.saved(), {'uploads/images': {small, large}, 'uploads/originals': {small}, 'uploads/video': {small}})
        root = self.folder / 'album-backup'
        mark = json.loads((root / 'ALBUM-BACKUP.json').read_text(encoding='utf-8'))
        self.assertEqual(mark['missingVideos'], 1)
        self.assertNotIn(large, json.dumps(mark))
        with backup.opened(root / 'database' / mark['database']) as db:
            self.assertEqual(video_backup.missing_ids(db), {large})
        with mock.patch.object(self.keeper, 'shared_disk', return_value=False):
            point = next(p for p in json.loads(self.as_admin('/api/admin/ready')[1])['points'] if p['id'] == 'backupDisk')
        self.assertEqual((point['state'], point['missingVideos'], point['missingSpace']), ('needs', 1, missing['space']))
        self.assertNotIn('firstVideos', self.keeper.status())
        # The next day the disk is still too small. What is there stays.
        disk.free = self.room_for(0)
        result = self.back_up()
        self.assertEqual((result.get('videosMissing') or {}).get('count'), 1, result)
        self.assertEqual(self.saved()['uploads/video'], {small})
        disk.free = 10 ** 12
        result = self.back_up()
        self.assertEqual((result['ok'], result['copied'], result['videos']), (True, 2, 2), result)
        self.assertNotIn('videosMissing', result)
        self.assertEqual(self.saved(), {part: {small, large} for part in PARTS})
        with backup.opened(max((root / 'database').glob('*.sqlite3'))) as db:
            self.assertEqual(video_backup.missing_ids(db), set())

    def test_without_room_for_a_video_the_photos_are_saved_and_without_room_for_them_nothing_is(self):
        small, large, first, second = self.two_sizes()
        self.store.videos.target(small, 'full').write_bytes(b'x' * 3_000_000)
        disk = self.small_disk(self.room_for(0) - 2_500_000)
        self.assertIn('Not enough free space', self.back_up()['error'])
        disk.free = self.room_for(0)
        result = self.back_up()
        self.assertEqual((result['ok'], result['videos'], result['videosMissing']['count']), (True, 0, 2), result)
        self.assertEqual(self.saved()['uploads/images'], {small, large})
        self.assertNotIn('firstVideos', self.keeper.status(), 'the page says already what is missing')

    def test_room_is_left_for_the_photos_of_the_next_months(self):
        self.assertEqual(video_backup.reserve(10 ** 12, 10 ** 6), 5e9 + 8e6)
        self.assertEqual(video_backup.reserve(10 ** 10, 0), 5e8, 'a twentieth of a small disk')
        self.video('one')
        with mock.patch.object(backup.shutil, 'disk_usage', lambda path: mock.Mock(total=10 ** 12, free=5 * 10 ** 9)):
            self.assertEqual(self.back_up()['videosMissing']['count'], 1)

    def test_a_restore_names_the_videos_that_are_missing_and_its_own_backup_goes_on(self):
        small, large, first, second = self.two_sizes()
        details = json.loads(self.row(large)['details'])
        self.change('UPDATE video_files SET name=?,details=? WHERE id=?', 'sea.mov', json.dumps({**details, 'date': '2026-07-04T20:30:00'}), large)
        self.as_admin('/api/admin/backup')
        self.small_disk(self.room_for(second))
        self.assertTrue(self.back_up()['ok'])
        restore_check.rehearse(self.folder / 'album-backup', self.base)
        new = self.base / 'new'
        with mock.patch('builtins.print') as said:
            self.assertEqual(restore.main(self.folder, new, 'START'), 0)
        said = '\n'.join(str(call.args[0]) for call in said.call_args_list)
        self.assertIn('Videos that were not in this backup: 1.', said)
        self.assertIn('Відео, яких не було в цій копії: 1.', said)
        self.assertIn('2026-07-04 sea.mov', said)
        self.stop()
        self.root, self.web = new, new / 'web'
        self.open_album()
        self.assertEqual(self.fetch(f'/api/upload-media/{small}/play')[0], 200)
        self.assertEqual(self.fetch(f'/api/upload-media/{large}/play')[0], 404)
        self.assertEqual(self.fetch(f'/api/upload-media/{large}/thumb')[0], 200)
        with mock.patch.object(backup.shutil, 'disk_usage', lambda path: mock.Mock(total=10 ** 12, free=10 ** 12)):
            result = self.back_up()
            self.assertEqual((result['ok'], result['videos'], result['videosMissing']), (True, 1, {'count': 0, 'bytes': 0, 'space': 0, 'lost': 1}), result)
            point = next(p for p in json.loads(self.as_admin('/api/admin/ready')[1])['points'] if p['id'] == 'backupDisk')
            self.assertNotIn('missingVideos', point, 'no larger disk helps here')
            # Only the files that the restore could not bring may be missing.
            self.store.videos.target(small, 'play').unlink()
            self.assertIn('Missing source files · 1', self.back_up()['error'])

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

    def test_the_second_files_of_a_mac_on_an_exfat_disk_are_no_album_files(self):
        """There a Mac keeps the attributes of `name` in `._name`, which appears and goes with it. Made up here."""
        def beside(path):
            path.with_name('._' + path.name).write_bytes(b'attributes')

        def copyfile(source, target):
            shutil_copyfile(source, target)
            beside(Path(target))
        shutil_copyfile = shutil.copyfile
        self.video('one')
        gone = self.video('two')
        self.as_admin('/api/admin/backup')
        self.assertTrue(self.back_up()['ok'])
        root = self.folder / 'album-backup'
        for path in [path for path in root.rglob('*') if path.is_file()]:
            beside(path)
        self.change('DELETE FROM upload_events WHERE id=?', 'day-two')
        self.change("UPDATE video_files SET status='deleted' WHERE id=?", gone)
        self.store.unlink_deleted_files([gone])
        result = self.back_up()
        self.assertEqual((result['ok'], result['copied'], result['removed'], result['heldRemovals']), (True, 0, 5, 0), result)
        files = result['files']
        self.assertEqual(files, json.loads((root / 'ALBUM-BACKUP.json').read_text(encoding='utf-8'))['files'])
        restore_check.rehearse(root, self.base)
        # The new album can be on such a disk too.
        new = self.base / 'new'
        (new / restore.STAGE).mkdir(parents=True)
        beside(new / restore.STAGE)
        with mock.patch('builtins.print'), mock.patch.object(shutil, 'copyfile', copyfile):
            self.assertEqual(restore.main(self.folder, new, 'START'), 0)
        self.assertEqual(len([path for part in PARTS for path in (new / part).rglob('[!.]*') if path.is_file()]), 5)
        other = self.base / 'other'
        other.mkdir()
        (other / '._notes.txt').write_bytes(b'')        # without its file it is something of the person
        with self.assertRaises(restore.Refused):
            restore.must_be_empty(other)

    def test_a_file_that_goes_together_with_another_does_not_stop_the_cleaning(self):
        folder = self.base / 'stage'
        folder.mkdir()
        for number in range(20):
            for name in (f'{number}.jpg', f'._{number}.jpg'):
                (folder / name).write_bytes(b'x')
        real = os.unlink

        def unlink(path, **more):
            real(path, **more)
            head, name = os.path.split(path)
            try:
                real(os.path.join(head, '._' + name), **more)
            except FileNotFoundError:
                pass
        with mock.patch.object(os, 'unlink', unlink):
            restore.remove(folder)
        self.assertFalse(folder.exists())
        folder.mkdir()
        with mock.patch.object(os, 'rmdir', side_effect=PermissionError('busy')), self.assertRaises(PermissionError):
            restore.remove(folder)

    def test_videos_set_aside_long_ago_leave_the_backup_without_a_question(self):
        kept = self.video('kept')
        aside = [self.video(f'n{number}', 'similar') for number in range(8)]        # 24 pictures: more than go without a question
        self.assertTrue(self.back_up()['ok'])
        fresh = self.video('fresh')
        for video in aside:
            self.change("UPDATE video_files SET status='dismissed',details=json_set(details,'$.held',json('{\"batch\":\"held-1\",\"as\":\"similar\",\"at\":1}')) WHERE id=?", video)
        copy = shutil.copyfileobj

        def expiring(source, target, length):
            self.store.videos.expire()
            copy(source, target, length)
        with mock.patch.object(backup.shutil, 'copyfileobj', expiring):         # the snapshot still has them
            result = self.back_up()
        self.assertEqual((result['ok'], result['removed']), (True, 0), result)
        self.assertEqual([self.row(video)['status'] for video in aside], ['removed'] * 8)
        self.assertFalse(any(self.store.videos.target(video, 'play').exists() for video in aside), 'they go when the backup is done')
        result = self.back_up()
        self.assertEqual((result['ok'], result['removed'], result['heldRemovals'], result['videos']), (True, 40, 0, 2), result)
        self.assertEqual(self.saved(), {part: {kept, fresh} for part in PARTS})


class ReturnTests(BackupAlbum):
    """A video that a restore could not bring, and the app that sends it again. No ffmpeg: `make` is replaced."""

    def setUp(self):
        super().setUp()
        self.during = lambda: None              # something that happens while the copy is made
        self.made, self.colour = 0, {'pale': True}

        def make(tools, source, target, work, details, hint, stop):
            self.made += 1
            self.during()
            for label in ('full', 'preview', 'thumb', 'play'):
                Path(target(label)).write_bytes(b'made again')
            return {'kind': 'mp4', 'seconds': 9, 'date': '1999-01-01T00:00:00', 'playBytes': 77, **self.colour}
        self.enterContext(mock.patch.object(video_copies, 'make', make))
        self.report = self.enterContext(mock.patch('hosting.error_log.report'))

    def restored(self):
        """An album from a backup without one of its two videos. That one is hidden. Returns its id."""
        small, large, _, second = self.two_sizes()
        details = json.loads(self.row(large)['details'])
        self.change('UPDATE video_files SET details=? WHERE id=?', json.dumps({**details, 'date': '2026-07-04T20:30:00'}), large)
        self.assertEqual(self.as_admin('/api/admin/events/day-two', {'hiddenPhotos': ['upload-' + large], 'revision': 0})[0], 200)
        disk = self.small_disk(self.room_for(second))
        self.assertEqual(self.back_up()['videosMissing']['count'], 1)
        disk.free = 10 ** 12
        with mock.patch('builtins.print'):
            self.assertEqual(restore.main(self.folder, self.base / 'new', 'START'), 0)
        self.stop()
        self.root = self.base / 'new'
        self.web = self.root / 'web'
        self.enterContext(mock.patch.object(videos.Videos, 'make_next', MAKE_NEXT))
        self.open_album()
        self.batch = self.new_batch(library='LIB-2')
        self.assertFalse(self.store.videos.target(large, 'play').exists() or self.store.videos.original(large))
        return large

    def again(self, content=VIDEO + b'two', client='v-9', status='duplicate'):
        """Send the video once more, up to its last state. Returns the id of the transfer."""
        answer = self.start(content, client=client)[1]
        self.assertEqual((answer['state'], answer['offset']), ('receiving', 0))
        self.send(answer['video'], content)
        self.until(lambda: self.row(answer['video'])['status'] == status)
        self.until(lambda: self.files(answer['video']) == [])       # they go a moment after the new status is saved
        return answer['video']

    def files(self, video):
        return sorted(path.relative_to(self.root / 'uploads').as_posix() for path in (self.root / 'uploads').rglob(f'*{video}*'))

    def listed_missing(self):
        with closing(self.store.connect()) as db:
            return video_backup.missing_ids(db)

    def assert_back(self, video):
        self.assertEqual(self.store.videos.original(video).read_bytes(), VIDEO + b'two')
        self.assertEqual(self.as_admin(f'/api/admin/upload-media/{video}/play')[:2], (200, b'made again'))
        self.assertEqual(self.listed_missing(), set())

    def test_it_returns_to_its_old_place(self):
        video = self.restored()
        before, events = dict(self.row(video)), self.events()
        self.assertEqual(self.as_admin(f'/api/admin/upload-media/{video}/play')[0], 404)
        sent = self.again()
        self.assert_back(video)
        after = dict(self.row(video))
        old, new = (json.loads(row.pop('details')) for row in (before, after))
        self.assertEqual((after, new, self.events()), (before, {**old, 'playBytes': 77, 'pale': True}, events))
        self.assertEqual(self.fetch(f'/api/upload-media/{video}/play')[0], 404, 'it is still hidden')
        self.assertEqual(self.fetch(f'/api/admin/upload-media/{video}/thumb', {'Cookie': admin_cookie(self.server)})[1], b'thumb', 'the poster is the old one')
        self.assertEqual((json.loads(self.row(sent)['details'])['duplicateOf'], self.files(sent)), (video, []))
        self.assertEqual(list((self.root / 'uploads/video').glob('.work-*')), [])
        self.assertEqual(self.start(VIDEO + b'two', client='v-10')[1]['state'], 'received', 'once is enough')
        self.assertEqual(self.as_admin('/api/admin/restore', {'photo': 'upload-' + video})[0], 200)
        self.assertEqual(self.fetch(f'/api/upload-media/{video}/play')[:2], (200, b'made again'))
        # From now on it is a video like any other: the backup has it, and stops when it is lost.
        (self.base / 'other-disk').mkdir()
        self.keeper.set_folder(str(self.base / 'other-disk'))
        result = self.back_up()
        self.assertEqual((result['ok'], result['videos'], result.get('videosMissing')), (True, 2, None), result)
        self.store.videos.target(video, 'play').unlink()
        self.assertIn('Missing source files · 1', self.back_up()['error'])

    def events(self):
        with closing(self.store.connect()) as db:
            return [tuple(row) for row in db.execute('SELECT * FROM upload_events ORDER BY id')]

    def test_a_held_video_stays_held(self):
        video = self.restored()
        for status in ('similar', 'dismissed'):
            with self.subTest(status):
                self.change('UPDATE video_files SET status=? WHERE id=?', status, video)
                self.change("INSERT OR REPLACE INTO settings VALUES('restore.missingVideos',?,'')", json.dumps([video]))
                for path in (self.store.videos.target(video, 'play'), self.store.videos.original(video)):
                    if path:
                        path.unlink(missing_ok=True)
                self.again(client='v-' + status)
                self.assertEqual(self.row(video)['status'], status)
                self.assert_back(video)

    def test_deleted_for_good_stays_out_also_while_it_returns(self):
        video = self.restored()
        photo = 'upload-' + video
        self.during = lambda: self.assertEqual(self.as_admin('/api/admin/delete', {'photo': photo, 'confirm': photo})[0], 200)
        sent = self.again(status='removed')
        self.assertEqual((self.files(video), self.files(sent), self.row(video)['status']), ([], [], 'deleted'))
        self.assertEqual(list((self.root / 'uploads/video').glob('.work-*')), [])
        self.assertEqual(self.start(VIDEO + b'two', client='v-10')[1]['state'], 'received')
        self.assertEqual(self.made, 1)

    def test_a_missing_video_that_was_deleted_is_not_missing_any_more(self):
        video = self.restored()
        for status, wanted in (('similar', {video}), ('deleted', set()), ('removed', set())):
            self.change('UPDATE video_files SET status=? WHERE id=?', status, video)
            with closing(self.store.connect()) as db:
                self.assertEqual(video_backup.lost(self.store.videos, db), wanted, status)

    def test_wrong_bytes_do_not_take_its_place(self):
        video = self.restored()
        answer = self.start(VIDEO + b'two', client='v-9')[1]
        self.send(answer['video'], VIDEO + b'2wo')
        self.until(lambda: self.row(answer['video'])['status'] == 'error')
        self.assertEqual((self.listed_missing(), self.made), ({video}, 0))
        self.again()                            # the app begins again with the same client id
        self.assert_back(video)

    def test_two_apps_send_it_and_one_is_enough(self):
        video = self.restored()
        self.change("UPDATE video_files SET details=json_set(details,'$.pale',1) WHERE id=?", video)
        self.colour = {}
        first, second = (self.start(VIDEO + b'two', client=client)[1]['video'] for client in ('v-1', 'v-2'))
        self.send(first, VIDEO + b'two')
        self.send(second, VIDEO + b'two')
        self.until(lambda: {self.row(first)['status'], self.row(second)['status']} == {'duplicate'})
        self.until(lambda: self.files(first) + self.files(second) == [])
        self.assertEqual(self.made, 1)
        self.assert_back(video)
        self.assertNotIn('pale', json.loads(self.row(video)['details']), 'this ffmpeg has the filters')

    def test_a_stop_or_a_fault_in_the_middle_loses_nothing(self):
        video = self.restored()
        real, moves = os.replace, []

        def replace(source, target):
            moves.append(Path(target).name)
            if len(moves) == 2:                 # the copy is in its place, the original is not
                raise PermissionError('busy')
            real(source, target)
        with mock.patch.object(video_backup.os, 'replace', replace):
            sent = self.start(VIDEO + b'two', client='v-9')[1]['video']
            self.send(sent, VIDEO + b'two')
            self.until(lambda: self.store.videos.postponed.get(sent))
            self.until(lambda: self.row(sent)['status'] == 'queued')
        self.assertEqual((moves, self.listed_missing()), ([video + '.mp4'] * 2, {video}))
        self.restart()
        self.until(lambda: self.row(sent)['status'] == 'duplicate')
        self.assert_back(video)

    def test_a_stop_after_the_files_are_in_place(self):
        video = self.restored()
        self.store.videos.target(video, 'play').write_bytes(b'made again')
        (self.root / f'uploads/originals/{video}.mp4').write_bytes(VIDEO + b'two')
        self.restart()                          # the list of the restore still names it
        self.assert_back(video)


if __name__ == '__main__':
    unittest.main()
