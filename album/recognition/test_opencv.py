import unittest
from unittest.mock import Mock

try:
    import numpy as np
except ModuleNotFoundError:
    raise unittest.SkipTest("Optional NumPy is absent")

from .opencv import Extractor


class ExtractorTest(unittest.TestCase):
    def setUp(self):
        self.tool = Extractor.__new__(Extractor)
        self.tool.finder = Mock()
        self.tool.encoder = Mock()
        self.tool.cv = Mock()
        self.tool.cv.cvtColor.side_effect = lambda image, mode: image[:, :, 0]
        self.tool.cv.resize.side_effect = lambda img, size, **kw: np.zeros(
            (size[1], size[0], 3), dtype=np.uint8)
        self.tool.cv.Laplacian.return_value = np.array([0, 20], dtype=np.float32)
        self.tool.encoder.alignCrop.return_value = np.zeros((112, 112, 3), dtype=np.uint8)
        self.tool.encoder.feature.return_value = np.ones(128, dtype=np.float32)
        self.row = np.array([1, 2, 30, 40, 4, 17, 14, 17, 0, 0, 0, 0, 0, 0, .9],
                            dtype=np.float32)
        self.tool.finder.detect.return_value = (1, [self.row])

    def test_digest_required_before_use(self):
        with self.assertRaises(ValueError):
            Extractor(__file__, __file__)

    def test_rescale_geometry_without_touching_confidence_or_source(self):
        image = np.zeros((640, 2560, 3), dtype=np.uint8)
        digest, (face,) = self.tool.extract(image)
        self.tool.finder.setInputSize.assert_called_once_with((1280, 320))
        self.assertEqual(digest, bytes(8))
        self.assertEqual(face.box, (2, 4, 60, 80))
        self.assertEqual(face.eye_distance, 20)
        self.assertAlmostEqual(face.confidence, .9)
        self.assertTrue(face.usable(reference=True))
        self.assertAlmostEqual(np.linalg.norm(face.vector), 1, places=5)
        self.assertNotIn("vector", repr(face))
        self.assertEqual(self.row[2], 30)

    def test_missing_and_small_faces(self):
        image = np.zeros((100, 100, 3), dtype=np.uint8)
        self.row[2] = 18
        self.assertEqual(self.tool.extract(image)[1], [])
        self.tool.finder.detect.return_value = (1, None)
        self.assertEqual(self.tool.extract(image)[1], [])
        self.tool.encoder.alignCrop.assert_not_called()

    def test_reject_invalid_images_and_embeddings(self):
        for img in (None, np.zeros((80, 80)), np.zeros((0, 100, 3), dtype=np.uint8)):
            with self.assertRaises(ValueError):
                self.tool.extract(img)
        for vector in (np.ones(127), np.zeros(128), np.full(128, np.nan)):
            self.tool.encoder.feature.return_value = vector
            with self.assertRaises(ValueError):
                self.tool.extract(np.zeros((100, 100, 3), dtype=np.uint8))
