"""Downloads (hosting/downloads.py): archives with photos and videos, sent in pieces, also larger than 4 GB."""
import io
from contextlib import closing
import tracemalloc
import unittest
from pathlib import Path
import tempfile
from unittest.mock import patch
import zipfile

from hosting import downloads
import test_stills
from test_stills import KEY, PHOTOS, VIDEO

MOMENT = (2026, 7, 4, 18, 30, 6)


class ZipTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))

    def file(self, name, content):
        (self.root / name).write_bytes(content)
        return self.root / name

    def written(self, files):
        out = io.BytesIO()
        downloads.zip_stream(out.write, files)
        return out.getvalue()

    def test_bytes_and_files_with_their_time(self):
        body = self.written([('a.jpg', b'photo', MOMENT), ('відео.mp4', self.file('v', b'film' * 1000), MOMENT), ('empty.mp4', self.file('e', b''), MOMENT)])
        with zipfile.ZipFile(io.BytesIO(body)) as archive:
            self.assertIsNone(archive.testzip())
            self.assertEqual(archive.namelist(), ['a.jpg', 'відео.mp4', 'empty.mp4'])
            self.assertEqual(archive.read('відео.mp4'), b'film' * 1000)
            self.assertEqual({(entry.date_time, entry.compress_type, entry.flag_bits & 8, entry.extract_version) for entry in archive.infolist()}, {(MOMENT, 0, 0, 20)})
        self.assertNotIn(b'PK\x06\x06', body)       # small archives stay plain, for old programs

    def test_a_large_archive_uses_the_large_form_only_where_it_must(self):
        # The limit is lowered here. A real archive of more than 4 GB is too slow for every run.
        files = [('small.jpg', b'x' * 10, MOMENT), ('large.mp4', self.file('v', b'y' * 5000), MOMENT), ('after.jpg', b'z' * 10, MOMENT)]
        with patch.object(downloads, 'LARGE', 4000):
            body = self.written(files)
        # The marks in the headers are the limit itself. A real reader looks for 0xFFFFFFFF.
        body = body.replace((4000).to_bytes(4, 'little'), b'\xff' * 4)
        with zipfile.ZipFile(io.BytesIO(body)) as archive:
            self.assertIsNone(archive.testzip())
            self.assertEqual([(entry.filename, entry.file_size, entry.extract_version) for entry in archive.infolist()],
                             [('small.jpg', 10, 20), ('large.mp4', 5000, 45), ('after.jpg', 10, 45)])
        self.assertEqual((body.count(b'PK\x06\x06'), body.count(b'PK\x06\x07')), (1, 1))

    def test_many_files_use_the_large_form(self):
        with patch.object(downloads, 'FULL', 3):
            body = self.written([(f'{n}.jpg', b'x', MOMENT) for n in range(3)])
        self.assertIn(b'PK\x06\x06', body)

    def test_a_file_goes_through_memory_in_pieces(self):
        large = self.root / 'large'
        with large.open('wb') as file:
            file.truncate(64 * 1024 ** 2)
        seen = []
        tracemalloc.start()
        try:
            downloads.zip_stream(lambda piece: seen.append(len(piece)), [('v.mp4', large, MOMENT)])
            peak = tracemalloc.get_traced_memory()[1]
        finally:
            tracemalloc.stop()
        self.assertLessEqual(max(seen), downloads.PIECE)
        self.assertLess(peak, 5 * downloads.PIECE)

    def test_a_missing_file_is_left_out_and_a_changed_one_breaks_the_download(self):
        body = self.written([('gone.mp4', self.root / 'gone', MOMENT), ('a.jpg', b'photo', MOMENT)])
        self.assertEqual(zipfile.ZipFile(io.BytesIO(body)).namelist(), ['a.jpg'])
        with patch.object(downloads, 'measure', lambda file: (0, 7)), self.assertRaises(OSError):
            self.written([('v.mp4', self.file('v', b'film'), MOMENT)])


class VideoTests(test_stills.VideoAlbum):
    """The album of test_stills.py: three photos and a video."""

    def names(self, answer):
        with zipfile.ZipFile(io.BytesIO(self.request(answer['url'], raw=True)[1])) as archive:
            self.assertIsNone(archive.testzip())
            return {name: archive.read(name) for name in archive.namelist()}

    def ask(self, photos, **more):
        status, answer = self.request('/api/download', {'photos': photos, 'title': 'Summer', **more})
        self.assertEqual(status, 200, answer)
        return answer

    def test_videos_only_when_the_person_asks(self):
        answer = self.ask([KEY, *PHOTOS])
        self.assertEqual((answer['photos'], answer['videos'], answer['videoBytes']), (3, 1, 4))
        self.assertNotIn('2020-05-01_08-00-00.mp4', self.names(answer))
        asked = self.ask([KEY, *PHOTOS], videos=True)
        self.assertEqual({k: asked[k] for k in ('photos', 'bytes', 'videos', 'videoBytes')}, {k: answer[k] for k in ('photos', 'bytes', 'videos', 'videoBytes')})
        files = self.names(asked)
        self.assertEqual((len(files), files['2020-05-01_08-00-00.mp4']), (4, b'copy'))      # the copy for watching, never the original
        self.assertEqual(self.request('/api/download', {'photos': [KEY], 'title': 'Summer'})[0], 404)
        self.assertEqual(list(self.names(self.ask([KEY], videos=True))), ['2020-05-01_08-00-00.mp4'])
        for wrong in (1, 'yes', None):
            self.assertEqual(self.request('/api/download', {'photos': [KEY], 'videos': wrong})[0], 400)

    def test_a_video_hidden_or_lost_since_then_is_left_out(self):
        answer = self.ask([KEY, *PHOTOS], videos=True)
        self.store.videos.target(VIDEO, 'play').rename(self.root / 'away')
        self.assertEqual(len(self.names(answer)), 3)
        self.assertEqual(self.ask([KEY, *PHOTOS], videos=True)['videos'], 0)
        (self.root / 'away').rename(self.store.videos.target(VIDEO, 'play'))
        self.assertEqual(len(self.names(answer)), 4)
        self.hide([KEY])
        self.assertEqual(len(self.names(answer)), 3)
        self.assertEqual(self.ask([KEY, *PHOTOS], videos=True)['videos'], 0)

    def test_large_videos_do_not_count_as_photos(self):
        with patch.object(downloads, 'PHOTO_BYTES', 3):
            self.assertEqual(self.request('/api/download', {'photos': PHOTOS, 'videos': True})[0], 400)
            self.assertEqual(self.ask([KEY], videos=True)['videoBytes'], 4)

    def test_a_video_that_is_not_in_the_album_yet(self):
        with closing(self.store.connect()) as db, db:
            db.execute("UPDATE video_files SET status='ready' WHERE id=?", (VIDEO,))
        self.assertEqual(self.ask([KEY, *PHOTOS], videos=True)['videos'], 0)


if __name__ == '__main__':
    unittest.main()
