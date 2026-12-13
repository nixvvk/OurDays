"""Offline YuNet / SFace adapter. No file discovery, downloads or persistence."""

from dataclasses import dataclass, field
from hashlib import sha256
from pathlib import Path

import numpy as np


YUNET = "8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4"
SFACE = "0ba9fbfa01b5270c96627c4ef784da859931e02f04419c829e83484087c34e79"


def _checked(path, expected):
    path = Path(path)
    if sha256(path.read_bytes()).hexdigest() != expected:
        raise ValueError("Unexpected model file")
    return str(path)


@dataclass(frozen=True)
class Face:
    # Coordinates are in the original upright image, before detection rescaling.
    box: tuple[float, float, float, float] = field(repr=False)
    confidence: float
    eye_distance: float
    sharpness: float
    vector: np.ndarray = field(repr=False, compare=False)

    def usable(self, *, reference=False):
        """Provisional quality gates, subject to independent validation."""
        minimum = (.86, 54, 16, 24) if reference else (.80, 42, 12, 16)
        metrics = (self.confidence, self.box[2], self.eye_distance, self.sharpness)
        return all(value >= lower for value, lower in zip(metrics, minimum))


class Extractor:
    """One instance per worker. Supply explicit paths to trusted local models."""
    def __init__(self, detector, recognizer):
        finder = _checked(detector, YUNET)
        encoder = _checked(recognizer, SFACE)
        import cv2
        self.cv = cv2
        self.finder = cv2.FaceDetectorYN.create(finder, "", (320, 320), .60, .30, 100)
        self.encoder = cv2.FaceRecognizerSF.create(encoder, "")

    def extract(self, image):
        """Return the whole-picture dHash and faces from an upright uint8 BGR image."""
        if (not isinstance(image, np.ndarray) or image.dtype != np.uint8
                or image.ndim != 3 or image.shape[2] != 3 or not image.size):
            raise ValueError("Expected a non-empty BGR image")
        cv = self.cv
        h, w = image.shape[:2]
        scale = min(1., 1280 / max(h, w))
        size = (max(1, round(w * scale)), max(1, round(h * scale)))
        small = cv.resize(image, size, interpolation=cv.INTER_AREA) if scale < 1 else image
        thumb = cv.cvtColor(cv.resize(small, (9, 8), interpolation=cv.INTER_AREA), cv.COLOR_BGR2GRAY)
        digest = np.packbits(thumb[:, 1:] > thumb[:, :-1]).tobytes()
        self.finder.setInputSize(size)
        _, detections = self.finder.detect(small)
        faces = []
        if detections is not None:
            for row in detections:
                if row.shape != (15,) or not np.isfinite(row).all():
                    raise ValueError("Unexpected detection")
                if row[2] < 20:
                    continue
                scaled = row.copy()
                scaled[:14] /= scale
                crop = self.encoder.alignCrop(image, scaled)
                feature = self.encoder.feature(crop).reshape(-1).copy()
                norm = np.linalg.norm(feature)
                if feature.size != 128 or not np.isfinite(norm) or norm <= 0:
                    raise ValueError("Invalid feature vector")
                eyes = np.linalg.norm(scaled[4:6] - scaled[6:8])
                sharp = cv.Laplacian(cv.cvtColor(crop, cv.COLOR_BGR2GRAY), cv.CV_32F).var()
                faces.append(Face(tuple(map(float, scaled[:4])), float(row[-1]),
                                  float(eyes), float(sharp), feature / norm))
        return digest, faces
