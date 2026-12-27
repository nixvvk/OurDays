import sqlite3
import tempfile
import unittest
import warnings
from contextlib import closing
from pathlib import Path

try:
    with warnings.catch_warnings():
        # OpenCV reads its wheel configuration without an encoding.
        warnings.filterwarnings('ignore', category=EncodingWarning, module=r'^cv2(?:\.|$)')
        import cv2
    import numpy as np
except ModuleNotFoundError:
    raise unittest.SkipTest("Optional recognition packages are absent")

from .opencv import Face
from .video_tracks import index_video, tracks


def face(person, x=10, quality=30):
    return Face((x, 20, 50, 50), .95, 20, quality, np.eye(128, dtype=np.float32)[person])


class Reader:
    def __init__(self, rows):
        self.rows = iter(rows)

    def extract(self, image):
        return b'', next(self.rows)


class VideoTracks(unittest.TestCase):
    def test_question_requires_a_clear_match_without_overlap_or_chaining(self):
        from .video_tracks import Questions
        draw = Questions()
        def add(key, start, angle):
            vector = np.zeros(128, np.float32)
            vector[:2] = np.cos(angle), np.sin(angle)
            return draw.add(key, start, start + 500, vector)
        self.assertEqual(add(1, 0, 0), 1)
        self.assertEqual(add(2, 1000, .6), 1)
        self.assertEqual(add(3, 2000, 1.2), 3)
        self.assertEqual(add(4, 2400, 1.2), 4)
        self.assertEqual(add(5, 4000, 1.2), 5)

    def test_crossing_best_face_gap_and_quality(self):
        frames = [(ms, np.full((120, 200, 3), level, np.uint8))
                  for ms, level in [(0, 20), (500, 90), (1000, 120), (3000, 200)]]
        reader = Reader([[face(0), face(1, 80), face(2, quality=1)],
                         [face(1, 55), face(0, 45, 80)],
                         [face(1, 20), face(0, 80)], [face(0, 82)]])
        found = list(tracks(frames, reader))
        self.assertEqual([(t.start, t.end, t.best) for t in found],
                         [(0, 1000, 500), (0, 1000, 0), (3000, 3000, 3000)])
        self.assertEqual([int(t.vector.argmax()) for t in found], [0, 1, 0])
        self.assertEqual([t.strong for t in found], [False] * 3, 'a face of 50 pixels is too small for an automatic name')
        crop = cv2.imdecode(np.frombuffer(found[0].crop, np.uint8), cv2.IMREAD_COLOR)
        self.assertLess(crop.shape[0], 120)
        self.assertAlmostEqual(float(crop.mean()), 90, delta=3)

    def test_a_kept_face_that_is_large_and_sharp_is_strong(self):
        image = np.zeros((120, 200, 3), np.uint8)
        large = Face((10, 20, 60, 60), .95, 20, 40, face(0).vector)
        self.assertEqual([t.strong for t in tracks([(0, image), (500, image)], Reader([[face(0)], [large]]))], [True])

    def test_simultaneous_and_distant_faces_do_not_join(self):
        image = np.zeros((100, 400, 3), np.uint8)
        reader = Reader([[face(0)], [face(0), face(0, 60)], [face(0, 310)]])
        found = list(tracks([(0, image), (500, image), (1000, image)], reader))
        self.assertEqual(len(found), 3)

    def test_generated_movie_atomic_replacement_and_removal(self):
        with tempfile.TemporaryDirectory() as folder, closing(sqlite3.connect(':memory:')) as db:
            path = Path(folder) / 'sample.avi'
            writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*'MJPG'), 10, (160, 120))
            try:
                self.assertTrue(writer.isOpened())
                for i in range(15):
                    writer.write(np.full((120, 160, 3), 10 * i, np.uint8))
            finally:
                writer.release()
            db.execute('CREATE TABLE photos(id TEXT)')
            db.execute("INSERT INTO photos VALUES('still')")
            db.commit()
            def rows():
                return db.execute('SELECT start_ms,end_ms,play_ms,length(vector),length(crop) FROM video_tracks').fetchall()
            self.assertEqual(index_video(db, 'clip', path, Reader([[face(0)], [face(0, quality=80)], [face(0)]])), 1)
            saved = rows()
            self.assertEqual(saved[0][:4], (0, 1000, 500, 512))
            self.assertGreater(saved[0][4], 0)
            with self.assertRaises(InterruptedError):
                index_video(db, 'clip', path, Reader([]), stopped=lambda: True)
            self.assertEqual(saved, rows())
            self.assertEqual(index_video(db, 'clip', path, Reader([[], [], []])), 0)
            self.assertEqual(rows(), [])
            self.assertEqual(db.execute('SELECT * FROM photos').fetchall(), [('still',)])

    def test_worker_private_result_and_failure_cleanup(self):
        from unittest.mock import patch
        from .video_tracks import run
        with tempfile.TemporaryDirectory() as folder, patch('recognition.video_tracks.Extractor') as make:
            source = Path(folder) / 'clip.mp4'
            target = Path(folder) / 'tracks.sqlite'
            make.return_value = Reader([[face(0)]])
            with self.assertRaises(ValueError):
                run(source, target, ('detector', 'encoder'))
            self.assertFalse(target.exists())
            with patch('recognition.video_tracks.samples', return_value=[(0, np.zeros((120, 160, 3), np.uint8))]):
                self.assertEqual(run(source, target, ('detector', 'encoder')), 1)
            with self.assertRaises(FileExistsError):
                run(source, target, ('detector', 'encoder'))
            with closing(sqlite3.connect(target)) as db:
                self.assertEqual(db.execute('SELECT video, play_ms FROM video_tracks').fetchall(), [('clip', 0)])
