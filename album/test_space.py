"""How much room the album takes, and the warning before its disk is full."""
import tempfile
import threading
import unittest
from collections import namedtuple
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from hosting import space

Disk = namedtuple('Disk', 'total used free')
GB = 10 ** 9


class SpaceTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.uploads = SimpleNamespace(root=self.root / 'uploads', upload_room=GB // 2)
        self.space = space.Space(SimpleNamespace(db=str(self.root / 'album.sqlite3'), webroot=self.root / 'site', uploads=self.uploads))

    def file(self, name, size):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b'x' * size)

    def state(self, total, free):
        with patch('shutil.disk_usage', return_value=Disk(total, total - free, free)):
            return self.space.point()

    def test_photos_videos_and_music_are_added_up_apart(self):
        for name, size in (('site/media/2024/one.jpg', 1), ('uploads/images/a-full.jpg', 10), ('uploads/originals/a.heic', 100),
                           ('uploads/raw/b', 1000), ('uploads/originals/c.MOV', 2), ('uploads/video/c.mp4', 20),
                           ('uploads/raw/d.video.part', 200), ('uploads/music/song.mp3', 7)):
            self.file(name, size)
        self.space.measure()
        self.assertEqual(self.space.kinds, {'photos': 1111, 'videos': 222, 'music': 7})

    def test_missing_folders_and_an_album_without_uploads_count_as_nothing(self):
        self.space.measure()
        self.assertEqual(self.space.kinds, {'photos': 0, 'videos': 0, 'music': 0})
        self.space.store.uploads = None
        self.file('site/media/one.jpg', 5)
        self.space.measure()
        self.assertEqual(self.space.kinds, {'photos': 5, 'videos': 0, 'music': 0})

    def test_the_warning_comes_before_the_disk_is_full(self):
        self.space.measure()
        for total, free, state in ((1000 * GB, 21 * GB, 'done'), (1000 * GB, 19 * GB, 'needs'),
                                   (100 * GB, 11 * GB, 'done'), (100 * GB, 9 * GB, 'needs'),
                                   (4 * GB, GB // 2 - 1, 'needs')):
            with self.subTest(total=total, free=free):
                self.assertEqual(self.state(total, free), (state, {'free': free, 'photos': 0, 'videos': 0, 'music': 0}))

    def test_the_fuller_of_two_disks_decides(self):
        self.space.measure()
        with patch('shutil.disk_usage', side_effect=lambda p: Disk(1000 * GB, 0, (3 if p == self.uploads.root else 300) * GB)):
            state, facts = self.space.point()
        self.assertEqual((state, facts['free']), ('needs', 3 * GB))

    def test_a_disk_that_cannot_be_read_is_unknown(self):
        with patch('shutil.disk_usage', side_effect=OSError):
            self.assertEqual(self.space.point(), ('unknown', {}))

    def test_a_page_never_waits_for_the_adding_up_and_it_runs_once_an_hour(self):
        go, runs = threading.Event(), []

        def slow(folder, wanted=None):
            go.wait(10)
            runs.append(folder)
            return 1
        with patch.object(space, 'tree_bytes', slow):
            self.assertEqual(self.state(1000 * GB, 500 * GB), ('done', {'free': 500 * GB}))
            first = self.space.thread
            self.state(1000 * GB, 500 * GB)
            self.assertIs(self.space.thread, first)
            go.set()
            first.join(10)
            done = len(runs)
            self.assertEqual(self.state(1000 * GB, 500 * GB)[1]['music'], 1)
            self.assertIs(self.space.thread, first)
            self.space.measured -= space.EVERY + 1
            self.state(1000 * GB, 500 * GB)
            self.space.thread.join(10)
            self.assertEqual(len(runs), 2 * done)


if __name__ == '__main__':
    unittest.main()
