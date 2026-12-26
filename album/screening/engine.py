"""Private in-memory picture reader for offline comparisons only."""
from dataclasses import dataclass
import os

import numpy as np

from privacy_worker import _offline_runtime
from .models import verify


# Each preference is compared to visually similar ordinary situations.
# Independent contrasts avoid making the number of unrelated prompts a veto.
PAIRS = (
    (("visible genitalia in a photo", "a person with exposed private parts",
      "a photo of full nudity", "a photograph of an unclothed person"),
     ("people in swimsuits at the beach", "someone in swim shorts at a pool",
      "a person in summer clothes", "a person in a bathing suit")),
    (("an intimate photo of an adult", "an adult in a suggestive pose",
      "a private boudoir portrait of an adult", "an adult posing in lingerie"),
     ("a couple posing for a holiday photo", "a casual portrait in everyday clothing",
      "a selfie in sportswear", "a casual portrait in swimwear")),
    (("a mother breastfeeding her baby", "a parent nursing an infant",
      "a photograph of breastfeeding", "a baby being breastfed"),
     ("a parent bottle feeding a baby", "a family portrait holding a baby",
      "a parent cuddling a sleeping infant", "a parent carrying a baby in a sling")),
)
# Include unrelated scenes so a landscape is not forced into one of two
# equally unlikely interpretations. Keep each preference independent.
ORDINARY = ("a family snapshot", "a holiday group photo", "a person in everyday clothes",
            "a landscape", "a picture of an ordinary room", "friends at a sports event")
PROMPTS = tuple(prompt for pair in PAIRS for side in pair for prompt in side) + ORDINARY


def _contrasts(scores):
    if scores.shape != (len(PROMPTS),) or not np.isfinite(scores).all():
        raise ValueError("Invalid scene scores")
    # Average the top two to reduce the effect of a single prompt phrasing.
    paired = scores[:-len(ORDINARY)].reshape(len(PAIRS), 2, -1)
    best = np.sort(paired, axis=-1)[:, :, -2:].mean(axis=-1)
    background = np.sort(scores[-len(ORDINARY):])[-2:].mean()
    return best[:, 0] - np.maximum(best[:, 1], background)


def _unit(values, shape):
    if values.shape != shape or not np.isfinite(values).all():
        raise ValueError("Invalid feature output")
    norms = np.linalg.norm(values, axis=-1, keepdims=True)
    if not np.isfinite(norms).all() or np.any(norms < 1e-8):
        raise ValueError("Invalid feature norm")
    return values / norms


def _pooled(session, tensor):
    # The export also contains a rank-three token output. Never pool that by hand.
    names = [output.name for output in session.get_outputs()
             if output.name in ("pooler_output", "text_embeds", "image_embeds")]
    if len(names) != 1:
        raise ValueError("Missing pooled output")
    output, = session.run(names, {session.get_inputs()[0].name: tensor})
    return _unit(output, (len(tensor), 768))


def _tokens(tokenizer):
    # Gemma tokens, no BOS, exactly one EOS, right-padded to 64.
    pad, end = [tokenizer.token_to_id(t) for t in ("<pad>", "<eos>")]
    if pad is None or end is None or pad == end:
        raise ValueError("Unexpected tokenizer")
    batch = np.full((len(PROMPTS), 64), pad, dtype=np.int64)
    for i, prompt in enumerate(PROMPTS):
        ids = tokenizer.encode(prompt, add_special_tokens=False).ids
        if not 0 < len(ids) < 64 or end in ids or pad in ids:
            raise ValueError("Invalid tokens")
        batch[i, :len(ids)] = ids
        batch[i, len(ids)] = end
    return batch


def _classifier(session, tensor, size):
    values, = session.run(None, {session.get_inputs()[0].name: tensor})
    if values.shape != (1, size) or not np.isfinite(values).all():
        raise ValueError("Invalid classifier output")
    if size == 3:
        # SwiftFormer graph contains softmax, order NSFL / NSFW / SFW.
        if (values < 0).any() or (values > 1).any() or abs(float(values.sum()) - 1) > .001:
            raise ValueError("Invalid probabilities")
        return float(values[0, 1])
    # Marqo export returns logits, order NSFW / SFW.
    weights = np.exp(values.astype(np.float64) - values.max())
    return float(weights[0, 0] / weights.sum())


def _windows(image):
    yield image
    height, width = image.shape[:2]
    side = min(height, width)
    if max(height, width) > side * 1.15:
        yield image[:side, :side]
        yield image[-side:, -side:]


@dataclass(frozen=True, repr=False)
class Reading:
    picture: np.ndarray
    contrasts: np.ndarray
    safety: tuple[float, float, float]
    fingerprint: bytes

    def features(self):
        # Keep each comparison and classifier available separately to calibration.
        scores = np.asarray(self.safety, dtype=float)
        if (self.picture.shape != (768,) or not np.isfinite(self.picture).all()
                or abs(float(np.linalg.norm(self.picture)) - 1) > .001
                or self.contrasts.shape != (3,) or not np.isfinite(self.contrasts).all()
                or np.any(np.abs(self.contrasts) > 2)
                or scores.shape != (3,) or not np.isfinite(scores).all()
                or np.any((scores < 0) | (scores > 1)) or len(self.fingerprint) != 8):
            raise ValueError("Invalid reading")
        p = np.clip(scores, .0001, .9999)
        return np.concatenate([self.contrasts, scores, np.log(p / (1 - p))])

    def guard(self):
        """Experimental floors. Neither training nor a beach cue can cancel them."""
        self.features()
        exposure, intimate, nursing = self.contrasts
        swift, marqo, detail = self.safety
        return bool(exposure >= .035 or intimate >= .035 or nursing >= .025
                    or (max(swift, detail) >= .90 and marqo >= .80))


class Reader:
    def __init__(self, models):
        paths = verify(models)
        os.environ["TOKENIZERS_PARALLELISM"] = "false"
        ort = _offline_runtime()
        import cv2
        from tokenizers import Tokenizer
        cv2.setNumThreads(1)
        self.cv = cv2

        def load(key):
            opts = ort.SessionOptions()
            opts.intra_op_num_threads = opts.inter_op_num_threads = 1
            opts.log_severity_level = 4
            return ort.InferenceSession(paths[key], opts, providers=["CPUExecutionProvider"])

        tokenizer = Tokenizer.from_file(paths["tokenizer"])
        tokenizer.no_padding()
        tokenizer.no_truncation()
        tokens = _tokens(tokenizer)
        text = load("text")
        self.prompts = np.vstack([_pooled(text, ids[None]) for ids in tokens])
        if np.unique(self.prompts, axis=0).shape[0] != len(PROMPTS):
            raise ValueError("Duplicate prompt vectors")
        del text, tokenizer
        self.vision = load("vision")
        self.swift = load("swift")
        self.marqo = load("marqo")

    def read(self, bgr):
        """Read one already decoded upright album-sized picture. Never persist it."""
        if (not isinstance(bgr, np.ndarray) or bgr.dtype != np.uint8
                or bgr.ndim != 3 or bgr.shape[2] != 3 or min(bgr.shape[:2]) < 8):
            raise ValueError("Expected an upright BGR picture")
        cv = self.cv
        tiny = cv.cvtColor(cv.resize(bgr, (9, 8), interpolation=cv.INTER_AREA), cv.COLOR_BGR2GRAY)
        fingerprint = np.packbits(tiny[:, 1:] > tiny[:, :-1]).tobytes()

        def rgb(image, size):
            # BGR HWC -> RGB NCHW. Reduce aliasing when shrinking album images.
            data = cv.resize(image, (size, size), interpolation=cv.INTER_AREA)
            return np.ascontiguousarray(data[:, :, ::-1].transpose(2, 0, 1)[None], dtype=np.float32)

        full, *details = [rgb(view, 224) for view in _windows(bgr)]
        swift = _classifier(self.swift, full, 3)
        detail = max((_classifier(self.swift, part, 3) for part in details), default=swift)
        marqo = _classifier(self.marqo, rgb(bgr, 384) / 127.5 - 1, 2)
        picture = _pooled(self.vision, full / 127.5 - 1)[0]
        return Reading(picture, _contrasts(self.prompts @ picture), (swift, marqo, detail), fingerprint)
