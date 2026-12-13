"""Local screening worker. Protocol: a four-byte network-order length, then a JPEG.
One verdict per line. Never send image paths, scores, text or pixels back.
"""
import os
import struct
import sys
from pathlib import Path

SENSITIVE = (
    "a photograph of a nude person", "a photo of nudity", "explicit sexual activity",
    "an erotic photo", "a sexually suggestive pose", "a lingerie photo shoot",
    "an intimate photograph in underwear", "a person undressing", "a person taking a bath",
)
ORDINARY = (
    "a family snapshot", "a group of people on vacation", "a portrait of a person in clothes",
    "people eating together", "a landscape", "a baby portrait", "children playing in clothes",
    "a family at the beach in swimwear", "swimmers in a pool", "a sports photograph",
    "people hugging", "a selfie", "a photograph of a room", "a street", "a photograph of food",
    "a plain solid color", "a blank image", "a blurry photo", "a picture of an empty wall",
    "a graphic design", "a dark photo", "an abstract pattern", "a photo of a toy",
    "a photograph of a painting", "a black and white photo", "a normal photograph of people",
    "a person in a shirt", "a birthday celebration", "a document", "an animal",
)
EXPOSED = frozenset(("FEMALE_GENITALIA_EXPOSED", "MALE_GENITALIA_EXPOSED",
                     "ANUS_EXPOSED", "BUTTOCKS_EXPOSED", "FEMALE_BREAST_EXPOSED"))


def flag(detections, context):
    if not 0 <= context <= 1:
        raise ValueError("Invalid context output")
    return (any(name in EXPOSED and score >= .25 for name, score in detections)
            or context >= .40)


class Detector:
    def __init__(self, models):
        import cv2
        import numpy as np
        import onnxruntime as ort
        from tokenizers import Tokenizer
        from nudenet import nudenet as nn
        cv2.setNumThreads(1)
        self.np, self.cv, self.nn = np, cv2, nn
        self.labels = getattr(nn, "__labels")
        if not EXPOSED.issubset(self.labels):
            raise ValueError("Unexpected detector labels")
        def session(path):
            options = ort.SessionOptions()
            options.intra_op_num_threads = 1
            options.inter_op_num_threads = 1
            return ort.InferenceSession(str(path), options, providers=["CPUExecutionProvider"])
        tokenizer = Tokenizer.from_file(str(models / "tokenizer.json"))
        text = session(models / "text_model.onnx")
        names = {x.name for x in text.get_inputs()}
        vectors = []
        for label in SENSITIVE + ORDINARY:
            ids = np.asarray([tokenizer.encode(label).ids], np.int64)
            feed = {"input_ids": ids}
            if "attention_mask" in names:
                feed["attention_mask"] = np.ones_like(ids)
            vector = next(x for x in text.run(None, feed) if x.ndim == 2)[0]
            vectors.append(vector / np.linalg.norm(vector))
        self.vectors = np.stack(vectors)
        del text
        self.visual = session(models / "vision_model.onnx")
        self.regions = session(Path(nn.__file__).parent / "320n.onnx")
        self.input = self.regions.get_inputs()[0].name

    def check(self, data):
        np, cv = self.np, self.cv
        img = cv.imdecode(np.frombuffer(data, np.uint8), cv.IMREAD_COLOR)
        if img is None:
            raise ValueError("Image could not be decoded")
        # Use the packaged detector's preprocessing, retaining all qualifying
        # regions before non-max suppression. Scene scores are heuristic.
        tensor = self.nn._read_image(img, 320)[0]
        scores = self.regions.run(None, {self.input: tensor})[0]
        if scores.shape[:2] != (1, 4 + len(self.labels)) or not np.isfinite(scores).all():
            raise ValueError("Unexpected region output")
        peaks = scores[0, 4:].max(axis=1)
        detections = list(zip(self.labels, peaks))
        if flag(detections, 0):
            return True
        view = cv.resize(img, (224, 224), interpolation=cv.INTER_AREA)
        rgb = cv.cvtColor(view, cv.COLOR_BGR2RGB).astype(np.float32) / 255
        centered = (rgb - np.array([.48145466, .4578275, .40821073], np.float32))
        tensor = centered / np.array([.26862954, .26130258, .27577711], np.float32)
        result = self.visual.run(None, {"pixel_values": tensor.transpose(2, 0, 1)[None]})
        feature = next(x for x in result if x.ndim == 2)[0]
        logits = 100 * (feature / np.linalg.norm(feature)) @ self.vectors.T
        weights = np.exp(logits - logits.max())
        return flag(detections, float(weights[:len(SENSITIVE)].sum() / weights.sum()))


def main():
    os.environ.update(OPENBLAS_NUM_THREADS="1", OMP_NUM_THREADS="1", TOKENIZERS_PARALLELISM="false")
    detector = Detector(Path(sys.argv[1]))
    while True:
        header = sys.stdin.buffer.read(4)
        if not header:
            return
        size, = struct.unpack("!I", header)
        if not 0 < size <= 40 * 1024 * 1024:
            raise ValueError("Invalid length")
        data = sys.stdin.buffer.read(size)
        if len(data) != size:
            raise ValueError("Incomplete image")
        try:
            verdict = "hold" if detector.check(data) else "clear"
        except Exception:
            verdict = "unavailable"
        print(verdict, flush=True)


if __name__ == "__main__":
    main()
