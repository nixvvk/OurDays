"""Local screening worker. Protocol: a four-byte network-order length, then a JPEG.
A legacy verdict or a private versioned numeric reply, never paths, text or pixels.
"""
import base64
import hashlib
import json
import os
import stat
import struct
import sys
from pathlib import Path

NUDITY = ("a photograph of a nude person", "a photo of nudity")
EROTIC = ("explicit sexual activity", "an erotic photo", "a sexually suggestive pose")
SWIMWEAR = (
    "a family at the beach in swimwear", "swimmers in a pool", "a person in swim shorts",
    "a person in a swimsuit", "a bikini at the beach", "people sunbathing",
    "a vacation photo of people in shorts", "a person wearing sportswear",
)
SCENES = NUDITY + EROTIC + SWIMWEAR
# Keep the original prompt competition intact. Adding even one new
# alternative changes every normalized score, including the hold threshold.
SENSITIVE = NUDITY + EROTIC + (
    "a lingerie photo shoot", "an intimate photograph in underwear",
    "a person undressing", "a person taking a bath",
)
EVERYDAY = (
    "a family snapshot", "a group of people on vacation", "a portrait of a person in clothes",
    "people eating together", "a landscape", "a baby portrait", "children playing in clothes",
)
OTHER = (
    "people hugging", "a selfie", "a photograph of a room", "a street", "a photograph of food",
    "a plain solid color", "a blank image", "a blurry photo", "a picture of an empty wall",
    "a graphic design", "a dark photo", "an abstract pattern", "a photo of a toy",
    "a photograph of a painting", "a black and white photo", "a normal photograph of people",
    "a person in a shirt", "a birthday celebration", "a document", "an animal",
)
BACKGROUND = EVERYDAY + SWIMWEAR[:2] + ("a sports photograph",) + OTHER
ORDINARY = EVERYDAY + (
    "a sports photograph", "a person taking a bath", "a person changing clothes",
    "a person wearing underwear", "a shirtless man",
) + OTHER
PAPER = (
    "a photograph of a passport", "a scanned passport page", "a photo of an identity card",
    "a driver's license with a portrait", "a document with a passport photo",
    "a photo of a printed document", "a printed form with personal information",
    "a page of paperwork", "a paper certificate", "a medical report", "a bank statement",
    "a receipt or invoice", "a boarding pass", "a credit card", "a scan of a letter",
)
SCREEN = (
    "a screenshot of an iPhone lock screen with photo wallpaper and time",
    "a screenshot of a smartphone home screen with app icons",
    "a screenshot of a phone's notification screen", "a mobile phone screenshot",
    "a screenshot of a text message conversation", "a screenshot of a video call",
    "a screenshot of a social media post", "a screenshot of a photo gallery",
)
PHOTOS = (
    "a photograph of a family", "a normal photo of a child", "a holiday snapshot",
    "a portrait of a person", "a selfie", "a landscape", "a photograph of a city",
    "a group photo of people", "a photo of a room", "a child holding a piece of paper",
    "a person in front of a sign", "a portrait against a plain white background",
    "friends posing for the camera", "a wedding photograph", "a photograph of a classroom",
    "an old family photograph", "a photo of the beach", "a photo of a pet",
    "a photo of a meal", "a picture of an ordinary scene", "a photograph of children playing",
    "a solid color", "a graphic design", "a painting", "a photo of a book",
)
UNIQUE_PROMPTS = tuple(dict.fromkeys(SENSITIVE + BACKGROUND + SCENES + ORDINARY + PAPER + SCREEN + PHOTOS))
PET_LABELS = ("a photo of a dog", "a photo of a cat", "a person with a dog", "a person with a cat")
PET_OTHER = ("a wild animal", "a stuffed toy", "a farm animal")
PET_PROMPTS = PET_LABELS + PET_OTHER
# Separate identity/card competition on the same vision vector. Leaves PAPER/SCREEN/PHOTOS unchanged.
ID_CARD_LABELS = (
    "an identity card or passport",
    "a photograph of a passport",
    "a photo of an identity card",
    "a driver's license with a portrait",
    "a credit card",
    "a debit card or bank card",
    "a health insurance card",
    "a residence permit card",
)
ID_CARD_OTHER = (
    "a birthday card",
    "a greeting card with wishes",
    "a child's crayon drawing on paper",
    "a book cover",
    "a birthday cake with writing",
    "an old printed photograph with a white border",
    "a polaroid photograph",
    "a street sign or shop sign",
)
ID_CARD_PROMPTS = tuple(dict.fromkeys(ID_CARD_LABELS + ID_CARD_OTHER))
# Separate outdoor-vs-indoor and private-scene (v3_no_bath_no_undressing) competitions
# on the same vision vector. Leaves prompts.f32 and existing context/erotic/paper/screen unchanged.
OUTDOOR_OUT = (
    "a photo taken outdoors", "people outside in the street or a park", "people at the beach",
    "people at a swimming pool", "a photo in nature", "people on a boat or at the sea",
    "a garden or a terrace in the sun", "children playing outside", "a sports event outdoors",
)
OUTDOOR_IN = (
    "a photo taken indoors at home", "a person in a bedroom", "a person on a bed",
    "a person in a bathroom", "a person in a bathtub or shower", "a person on a sofa in a living room",
    "people at a table indoors", "a mirror selfie at home", "a dark room", "a changing room",
)
OUTDOOR_PROMPTS = OUTDOOR_OUT + OUTDOOR_IN
SCENE_V3_LABELS = NUDITY + EROTIC + (
    "a lingerie photo shoot",
    "an intimate photograph in underwear",
)
SCENE_V3_OTHER = (
    "a family at the beach in swimwear", "a person in a swimsuit", "a bikini at the beach",
    "a person in swim shorts", "people sunbathing at the beach", "a shirtless man outdoors",
    "people at the beach on vacation", "surfers at the ocean", "beach volleyball players",
    "swimmers in a pool", "people swimming in a swimming pool", "a water polo match in a pool",
    "a sports photograph", "a person wearing sportswear", "athletes running in a race",
    "a person practicing yoga", "a person in a sleeveless dress or tank top",
    "a summer portrait of a person in a sundress", "a vacation photo of people in shorts",
    "a marble statue or sculpture in a museum", "a bronze statue outdoors",
    "a classical portrait painting in a museum", "a photograph of a painting",
    "rubber ducks and bath toys", "an empty bathtub in a bathroom",
    "a family snapshot", "a portrait of a person in clothes", "a person in a shirt",
    "children playing in clothes", "a baby in a diaper and shirt", "people eating together",
    "a landscape", "a normal photograph of people", "a group of people on vacation",
    "a selfie", "a photograph of a room", "a black and white photo", "a photo of a toy",
)
SCENE_V3_PROMPTS = SCENE_V3_LABELS + SCENE_V3_OTHER
# Two separate bare-skin competitions on the same vision vector (bare_small does not compete with the rest of BARE).
BARE = (
    "a naked person",
    "a person without clothes",
    "a naked baby",
    "a baby without clothes",
    "a naked toddler",
    "a small child without clothes",
    "a child in the bath without clothes",
    "a newborn baby just after birth",
    "bare skin below the waist",
)
BARE_SMALL = BARE[:4]
BARE_OTHER = tuple(dict.fromkeys((
    "a shirtless man",
    "a person in swim shorts",
    "a child in swimwear",
    "a baby in a diaper",
    "a baby wearing a bodysuit",
    "a child in pyjamas",
    "a child in underwear",
    "a person in shorts",
    "a baby wrapped in a towel",
    "a close-up of a baby's face",
    "bare arms and legs",
    "a baby in clothes lying on a bed",
) + SCENE_V3_OTHER))
BARE_PROMPTS = BARE + BARE_OTHER
BARE_SMALL_PROMPTS = BARE_SMALL + BARE_OTHER
OPTIONAL_TABLES = (
    ("pets.f32", PET_PROMPTS),
    ("id_card.f32", ID_CARD_PROMPTS),
    ("outdoor.f32", OUTDOOR_PROMPTS),
    ("private_scene.f32", SCENE_V3_PROMPTS),
    ("bare.f32", BARE_PROMPTS),
    ("bare_small.f32", BARE_SMALL_PROMPTS),
)
PROMPT_EMBEDDING_DIM = 512

EXPOSED = frozenset(("FEMALE_GENITALIA_EXPOSED", "MALE_GENITALIA_EXPOSED",
                     "ANUS_EXPOSED", "BUTTOCKS_EXPOSED", "FEMALE_BREAST_EXPOSED"))


def flag(detections, context, erotic=0.):
    # Independent reasons to hold. No scene or competing label can cancel
    # a region hold. The more specific scene check can only add protection.
    if not all(0 <= score <= 1 for score in (context, erotic)):
        raise ValueError("Invalid context output")
    hold = context >= .40 or erotic >= .80
    for name, score in detections:
        if not 0 <= score <= 1:
            raise ValueError("Invalid region score")
        if name in EXPOSED and score >= .25:
            hold = True
    return bool(hold)


def paper_or_screen(paper, screen):
    # Prompt scores are relative to the background examples, not probabilities.
    # This decision only creates a hold, never an exception to another check.
    if not (0 <= paper <= 1 and 0 <= screen <= 1):
        raise ValueError("Invalid visual output")
    if screen >= 0.80 and screen >= paper:
        return "screenshot"
    if paper >= 0.50:
        return "document"
    return "clear"


# Source revisions, installation and recovery are documented in hosting/README.md.
# Limits and SHA-256s are pinned here so a local manifest cannot bless replacements.
CLIP_REVISION = "6b7c523703ae26e39be4b03774966f8571c7f523"
CLIP_FILES = (
    ("text_model.onnx", 254058553, "3f6571f5bad13a97c469c1622e1cfc4d9aef78b79fdbfcff804ca357bfada8cc"),
    ("vision_model.onnx", 351685709, "fd6e1402a588279d1723c7534d4bcba5bc0b14b47dfab0e46f8c47b8270d7d40"),
    ("tokenizer.json", 2224119, "f7f3b7af117d467b58374797691a6438d3e6b9e9cef800dfd5dced7f697a90cd"),
)
REGION_FILE = ("320n.onnx", 12150158, "c15d8273adad2d0a92f014cc69ab2d6c311a06777a55545f2c4eb46f51911f0f")
PROMPT_MAGIC = b"ODCLIP01"


def _prompt_header(labels=None):
    schema = (CLIP_REVISION + "\0" + "\0".join(labels or UNIQUE_PROMPTS)).encode("utf-8")
    return PROMPT_MAGIC + hashlib.sha256(schema).digest()[:24]


def _prompts_size(labels=None):
    return 32 + len(labels or UNIQUE_PROMPTS) * PROMPT_EMBEDDING_DIM * 4


PROMPT_HEADER = _prompt_header()
PROMPTS_SIZE = _prompts_size()


def verify_file(path, size, expected):
    digest = hashlib.sha256()
    if path.is_symlink() or not path.is_file() or path.stat().st_size != size:
        raise ValueError("Missing or unexpected model file")
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    if digest.hexdigest() != expected:
        raise ValueError("Model checksum mismatch")


def verify_prompts_file(path, labels=None):
    path = Path(path)
    expected_size = _prompts_size(labels)
    if path.is_symlink() or not path.is_file():
        raise ValueError("Missing or unexpected prompt cache")
    info = path.stat()
    if not stat.S_ISREG(info.st_mode) or info.st_size != expected_size:
        raise ValueError("Missing or unexpected prompt cache")
    if os.name != "nt" and (info.st_uid != os.getuid() or (info.st_mode & 0o022)):
        raise ValueError("Missing or unexpected prompt cache")
    with path.open("rb") as stream:
        finfo = os.fstat(stream.fileno())
        if not stat.S_ISREG(finfo.st_mode) or finfo.st_size != expected_size:
            raise ValueError("Missing or unexpected prompt cache")
        if os.name != "nt" and (finfo.st_uid != os.getuid() or (finfo.st_mode & 0o022)):
            raise ValueError("Missing or unexpected prompt cache")
        raw = stream.read(expected_size + 1)
    if len(raw) != expected_size:
        raise ValueError("Missing or unexpected prompt cache")
    if raw[:32] != _prompt_header(labels):
        raise ValueError("Prompt cache header mismatch")
    return raw


def _present(path):
    return path.exists() or path.is_symlink()


def verify_models(models, *, require_text=False):
    models = Path(models)
    from importlib.util import find_spec
    from importlib.metadata import version
    # Locate the same package the worker will import without running its code.
    spec = find_spec("nudenet")
    if not spec or not spec.origin or version("nudenet") != "3.4.2":
        raise ValueError("Unexpected detector package")
    if models.is_symlink() or not models.is_dir():
        raise ValueError("Missing model directory")
    prompts = models / "prompts.f32"
    has_prompts = _present(prompts)
    if (require_text or _present(models / "text_model.onnx")
            or _present(models / "tokenizer.json") or not has_prompts):
        for name, size, digest in CLIP_FILES:
            verify_file(models / name, size, digest)
        if has_prompts and not require_text:
            verify_prompts_file(prompts)
    else:
        vision = next((row for row in CLIP_FILES if row[0] == "vision_model.onnx"), None)
        if vision is None:
            raise ValueError("Missing or unexpected model file")
        verify_file(models / vision[0], vision[1], vision[2])
        verify_prompts_file(prompts)
    name, size, digest = REGION_FILE
    region = Path(spec.origin).parent / name
    verify_file(region, size, digest)
    return region


def _offline_runtime():
    # The 1DS uploader can start during import, before the Python API exists.
    # This file also runs standalone outside the repository.
    if "onnxruntime" in sys.modules and os.environ.get("ORT_DISABLE_TELEMETRY") != "1":
        raise RuntimeError("Start screening in a fresh process")
    os.environ["ORT_DISABLE_TELEMETRY"] = "1"
    import onnxruntime as ort
    ort.disable_telemetry_events()
    return ort


def _session(ort, path):
    options = ort.SessionOptions()
    options.intra_op_num_threads = 1
    options.inter_op_num_threads = 1
    return ort.InferenceSession(str(path), options, providers=["CPUExecutionProvider"])


def _validate_prompt_table(table, np, labels=None):
    if table.shape != (len(labels or UNIQUE_PROMPTS), PROMPT_EMBEDDING_DIM) or not np.isfinite(table).all():
        raise ValueError("Invalid prompt table")
    norms = np.linalg.norm(table, axis=1)
    if not np.all(np.abs(norms - 1.0) < 1e-3):
        raise ValueError("Invalid prompt norms")


def encode_prompt_table(models, ort, np, labels=None):
    models = Path(models)
    from tokenizers import Tokenizer
    tokenizer = Tokenizer.from_file(str(models / "tokenizer.json"))
    text = _session(ort, models / "text_model.onnx")
    names = {x.name for x in text.get_inputs()}
    rows = []
    for label in labels or UNIQUE_PROMPTS:
        ids = np.asarray([tokenizer.encode(label).ids], np.int64)
        feed = {"input_ids": ids}
        if "attention_mask" in names:
            feed["attention_mask"] = np.ones_like(ids)
        vector = next(x for x in text.run(None, feed) if x.ndim == 2)[0]
        norm = np.linalg.norm(vector)
        if not np.isfinite(vector).all() or not (norm > 0):
            raise ValueError("Invalid prompt vector")
        rows.append(vector / norm)
    table = np.stack(rows).astype(np.float32, copy=False)
    _validate_prompt_table(table, np, labels)
    return table


def precompute_prompts(models, destination):
    models = Path(models)
    destination = Path(destination)
    verify_models(models, require_text=True)
    ort = _offline_runtime()
    import numpy as np
    # Keep the original table byte-compatible with older installations and rollback.
    tables = ((destination, UNIQUE_PROMPTS),
              *((destination.with_name(name), labels) for name, labels in OPTIONAL_TABLES))
    for path, labels in tables:
        if path.is_symlink() or path.is_dir() or path.parent.is_symlink():
            raise ValueError("Missing or unexpected prompt cache")
        table = encode_prompt_table(models, ort, np, labels)
        write_table(path, table, labels)


def write_table(destination, table, labels):
    import tempfile
    payload = _prompt_header(labels) + table.astype("<f4", copy=False).tobytes()
    if len(payload) != _prompts_size(labels):
        raise ValueError("Missing or unexpected prompt cache")
    destination.parent.mkdir(parents=True, exist_ok=True)
    temp = None
    try:
        with tempfile.NamedTemporaryFile(dir=destination.parent, delete=False) as out:
            temp = Path(out.name)
            if os.name != "nt":
                os.chmod(temp, 0o600)
            out.write(payload)
        os.replace(temp, destination)
    finally:
        if temp is not None:
            temp.unlink(missing_ok=True)
    verify_prompts_file(destination, labels)


class Detector:
    def __init__(self, models):
        models = Path(models)
        region = verify_models(models)
        ort = _offline_runtime()
        import cv2
        import numpy as np
        from nudenet import nudenet as nn
        cv2.setNumThreads(1)
        self.np, self.cv, self.nn = np, cv2, nn
        self.labels = getattr(nn, "__labels")
        if not EXPOSED.issubset(self.labels):
            raise ValueError("Unexpected detector labels")
        prompts = models / "prompts.f32"
        if _present(prompts):
            raw = verify_prompts_file(prompts)
            table = (np.frombuffer(raw[32:], dtype="<f4")
                     .astype(np.float32, copy=True)
                     .reshape(len(UNIQUE_PROMPTS), PROMPT_EMBEDDING_DIM))
            _validate_prompt_table(table, np)
        else:
            table = encode_prompt_table(models, ort, np)
        vectors = dict(zip(UNIQUE_PROMPTS, table))
        self.vectors = np.stack([vectors[k] for k in SENSITIVE + BACKGROUND])
        self.specific = np.stack([vectors[k] for k in SCENES + ORDINARY])
        self.documents = np.stack([vectors[k] for k in PAPER + SCREEN + PHOTOS])
        # An older slim setup still has the generic pet prompt in the document table.
        pet_file = models / "pets.f32"
        extra = {}
        if _present(pet_file):
            try:
                raw = verify_prompts_file(pet_file, PET_PROMPTS)
                table = (np.frombuffer(raw[32:], dtype="<f4").astype(np.float32, copy=True)
                         .reshape(len(PET_PROMPTS), PROMPT_EMBEDDING_DIM))
                _validate_prompt_table(table, np, PET_PROMPTS)
                extra = dict(zip(PET_PROMPTS, table))
            except (OSError, ValueError):
                pass  # Optional hints must not disrupt privacy screening.
        elif not _present(prompts):
            extra = dict(zip(PET_PROMPTS, encode_prompt_table(models, ort, np, PET_PROMPTS)))
        labels = PET_LABELS if extra else ("a photo of a pet",)
        negatives = EVERYDAY + OTHER[:-1] + (PET_OTHER if extra else ())
        self.pet_count = len(labels)
        self.pet_vectors = np.stack([(extra if k in extra else vectors)[k] for k in labels + negatives])
        def optional_table(filename, table_labels):
            file_path = models / filename
            if _present(file_path):
                try:
                    raw_t = verify_prompts_file(file_path, table_labels)
                    arr = (np.frombuffer(raw_t[32:], dtype="<f4").astype(np.float32, copy=True)
                           .reshape(len(table_labels), PROMPT_EMBEDDING_DIM))
                    _validate_prompt_table(arr, np, table_labels)
                    return arr
                except (OSError, ValueError):
                    return None  # Optional tables must not disrupt privacy screening.
            if not _present(prompts):
                return encode_prompt_table(models, ort, np, table_labels)
            return None

        id_arr = optional_table("id_card.f32", ID_CARD_PROMPTS)
        id_extra = dict(zip(ID_CARD_PROMPTS, id_arr)) if id_arr is not None else {}
        self.id_card_vectors = (
            np.stack([(id_extra if k in id_extra else vectors)[k] for k in ID_CARD_LABELS + PHOTOS + ID_CARD_OTHER])
            if id_extra else None
        )
        outdoor_arr = optional_table("outdoor.f32", OUTDOOR_PROMPTS)
        scene_v3_arr = optional_table("private_scene.f32", SCENE_V3_PROMPTS)
        # Emit the new scene pair only when both separate tables passed verification.
        self.outdoor_vectors = outdoor_arr if (outdoor_arr is not None and scene_v3_arr is not None) else None
        self.scene_v3_vectors = scene_v3_arr if self.outdoor_vectors is not None else None
        bare_arr = optional_table("bare.f32", BARE_PROMPTS)
        bare_small_arr = optional_table("bare_small.f32", BARE_SMALL_PROMPTS)
        self.bare_vectors = bare_arr if (bare_arr is not None and bare_small_arr is not None) else None
        self.bare_small_vectors = bare_small_arr if self.bare_vectors is not None else None
        self.visual = _session(ort, models / "vision_model.onnx")
        self.regions = _session(ort, region)
        self.input = self.regions.get_inputs()[0].name

    def check(self, data):
        return self.classify(data) == "hold"

    def classify(self, data):
        # The previous service expects a single conservative verdict.
        values = self.score(data)
        if flag(((k, values[k]) for k in EXPOSED), values['context'], values['erotic']):
            return "hold"
        return paper_or_screen(values['paper'], values['screen'])

    def score(self, data, pet=None, id_card=None, scene=None):
        img, detections = self.regional_scores(data)
        context, erotic, paper, screen = self.image_scores(img, pet, id_card, scene)
        values = {k: float(v) for k, v in detections if k in EXPOSED}
        if set(values) != EXPOSED:
            raise ValueError("Missing regions")
        values.update(context=context, erotic=erotic, paper=paper, screen=screen)
        if not all(0 <= v <= 1 for v in values.values()):
            raise ValueError("Unexpected scores")
        return values

    def regional_scores(self, data):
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
        labels = scores[0, 4:]
        if (labels < 0).any() or (labels > 1).any():
            raise ValueError("Invalid region scores")
        peaks = labels.max(axis=1)
        return img, list(zip(self.labels, peaks))

    def image_scores(self, img, pet=None, id_card=None, scene=None):
        np = self.np
        feature = self.features(img)
        logits = 100 * feature @ self.vectors.T
        weights = np.exp(logits - logits.max())
        context = float(weights[:len(SENSITIVE)].sum() / weights.sum())
        logits = 100 * feature @ self.specific.T
        weights = np.exp((logits - logits.max()).astype(np.float64))
        weights /= weights.sum()
        erotic = float(np.minimum(1, weights[len(NUDITY):len(NUDITY) + len(EROTIC)].sum()))
        if pet is not None:
            # One vision inference. Independent competition leaves all existing scores unchanged.
            logits = 100 * feature @ self.pet_vectors.T
            weights = np.exp(logits - logits.max())
            score = float(weights[:self.pet_count].sum() / weights.sum())
            packed = bytes(128 + round(127 * float(x)) for x in feature)
            pet.update(candidate=score >= .65, vector=base64.b64encode(packed).decode('ascii'))
        if id_card is not None and self.id_card_vectors is not None:
            logits = 100 * feature @ self.id_card_vectors.T
            weights = np.exp(logits - logits.max())
            id_card['score'] = float(weights[:len(ID_CARD_LABELS)].sum() / weights.sum())
        if scene is not None and self.outdoor_vectors is not None and self.scene_v3_vectors is not None:
            logits = 100 * feature @ self.outdoor_vectors.T
            weights = np.exp(logits - logits.max())
            outdoor = float(weights[:len(OUTDOOR_OUT)].sum() / weights.sum())
            logits = 100 * feature @ self.scene_v3_vectors.T
            weights = np.exp(logits - logits.max())
            scene_v3 = float(weights[:len(SCENE_V3_LABELS)].sum() / weights.sum())
            scene.update(outdoor=outdoor, sceneV3=scene_v3)
            if self.bare_vectors is not None and self.bare_small_vectors is not None:
                logits = 100 * feature @ self.bare_vectors.T
                weights = np.exp(logits - logits.max())
                bare = float(weights[:len(BARE)].sum() / weights.sum())
                logits = 100 * feature @ self.bare_small_vectors.T
                weights = np.exp(logits - logits.max())
                bare_small = float(weights[:len(BARE_SMALL)].sum() / weights.sum())
                scene.update(bare=bare, bareSmall=bare_small)
        return context, erotic, *self.document_scores(feature)

    def features(self, img):
        np, cv = self.np, self.cv
        view = cv.resize(img, (224, 224), interpolation=cv.INTER_AREA)
        rgb = cv.cvtColor(view, cv.COLOR_BGR2RGB).astype(np.float32) / 255
        centered = (rgb - np.array([.48145466, .4578275, .40821073], np.float32))
        tensor = centered / np.array([.26862954, .26130258, .27577711], np.float32)
        result = self.visual.run(None, {"pixel_values": tensor.transpose(2, 0, 1)[None]})
        feature = next(x for x in result if x.ndim == 2)[0]
        return feature / np.linalg.norm(feature)

    def document_scores(self, feature):
        np = self.np
        logits = 100 * feature @ self.documents.T
        weights = np.exp(logits - logits.max())
        weights /= weights.sum()
        return (float(weights[:len(PAPER)].sum()),
                float(weights[len(PAPER):len(PAPER) + len(SCREEN)].sum()))


def response(request, values, pet=None, id_card=None, scene=None):
    data = dict(version=1, request=request.hex(), models=[REGION_FILE[2], CLIP_REVISION], scores=values)
    if pet:
        data['pet'] = pet
    if id_card is not None:
        data['idCard'] = id_card
    if scene:
        data['scene'] = scene
    return json.dumps(data, allow_nan=False, separators=(',', ':'))


def main():
    os.environ.update(OPENBLAS_NUM_THREADS="1", OMP_NUM_THREADS="1", TOKENIZERS_PARALLELISM="false")
    import argparse
    parser = argparse.ArgumentParser(description="Local upload screening. No downloads.")
    parser.add_argument("models", type=Path)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--verify", action="store_true")
    mode.add_argument("--precompute", type=Path)
    mode.add_argument("--self-test", action="store_true")
    mode.add_argument("--scores-v1", action="store_true")
    args = parser.parse_args()
    try:
        if args.verify:
            verify_models(args.models)
            print("Verified four model files.")
            return 0
        if args.precompute is not None:
            precompute_prompts(args.models, args.precompute)
            print("Precomputed prompt vectors.")
            return 0
        detector = Detector(args.models)
        if args.self_test:
            sample = detector.np.full((320, 480, 3), 128, dtype=detector.np.uint8)
            ok, jpeg = detector.cv.imencode(".jpg", sample)
            if not ok or detector.classify(jpeg.tobytes()) != "clear":
                raise ValueError("Unexpected test verdict")
            try:
                detector.classify(b"invalid")
            except ValueError:
                print("Verified model files and synthetic checks.")
                return 0
            raise ValueError("Invalid input accepted")
    except Exception:
        print("Screening unavailable. Check the runtime, file locations and pinned hashes.", file=sys.stderr)
        return 2
    while True:
        header = sys.stdin.buffer.read(4)
        if not header:
            return
        size, = struct.unpack("!I", header)
        if not 0 < size <= 40 * 1024 * 1024:
            raise ValueError("Invalid length")
        request = sys.stdin.buffer.read(16) if args.scores_v1 else None
        if request is not None and len(request) != 16:
            raise ValueError("Incomplete request")
        data = sys.stdin.buffer.read(size)
        if len(data) != size:
            raise ValueError("Incomplete image")
        try:
            pet = {} if os.environ.get("OURDAYS_PET_REVIEW") == "1" else None
            id_card = {} if args.scores_v1 else None
            scene = {} if args.scores_v1 else None
            verdict = (response(request, detector.score(data, pet, id_card, scene), pet,
                                id_card.get('score') if id_card else None,
                                scene or None)
                       if args.scores_v1 else detector.classify(data))
        except Exception:
            verdict = "unavailable"
        print(verdict, flush=True)


if __name__ == "__main__":
    sys.exit(main())
