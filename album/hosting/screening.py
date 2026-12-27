"""Local score protocol. No paths, model text or scores in public responses."""
import base64
import hashlib
import json
import math

LIMIT = 2048
MODELS = ['c15d8273adad2d0a92f014cc69ab2d6c311a06777a55545f2c4eb46f51911f0f',
          '6b7c523703ae26e39be4b03774966f8571c7f523']
# Default rule: a direct region from .25 or a private scene from .40 holds a
# photo for review. The model supplies peak label scores, not calibrated
# probabilities of exposure. Direct regions alone at .60 missed most private
# photos in local checks.
DEFAULT_EXPOSURE = .25
DEFAULT_CONTEXT = .40
# Learned thresholds saved under an earlier start (.60) are not reused.
RULE_VERSION = 2
ZONES = ('FEMALE_GENITALIA_EXPOSED', 'MALE_GENITALIA_EXPOSED', 'FEMALE_BREAST_EXPOSED')
FIELDS = (*ZONES, 'BUTTOCKS_EXPOSED', 'ANUS_EXPOSED', 'context', 'erotic', 'paper', 'screen')
GENITALS = ZONES[:2]

# Every number that decides how strict the check starts and how far a family's answers can move it.
# privacy_limits.py says how the answers are read. A limit is one of the steps .20, .25, .30 and so on.
START = {**dict.fromkeys(GENITALS, DEFAULT_EXPOSURE), ZONES[2]: DEFAULT_EXPOSURE, 'context': DEFAULT_CONTEXT}
# How high a limit can get. No answer raises the ones for exposed genitals: they can only become stricter.
TOP = {**{k: START[k] for k in GENITALS}, ZONES[2]: .70}
SCENE_RANGE = (.35, .55)   # The scene limit stays between these two.
SAFE_ANSWERS = 5           # Safe answers that the limit for breasts needs before it rises.
SCENE_SAFE = 10            # The scene limit needs so many Safe answers
SCENE_HIDE = 5             # and so many Hide answers before it moves at all.
OUTWEIGH = 10              # Newer Safe answers that correct one Hide.
ONE_CLICK = 3              # Safe answers that one click on many photos is worth at most.


def legacy(path):
    # Only the previous shipped script can negotiate a word reply. Never retry
    # a failed JSON exchange with a less strict parser.
    with path.open('rb') as f:
        digest = hashlib.sha256(f.read(256 * 1024).replace(b'\r\n', b'\n')).hexdigest()
    return digest == '8ed0c9745c8ecbd9e07adf000612c77cf4cfac47ba40022c4a0ed7f922e4603d'


def unique(fields):
    result = dict(fields)
    if len(result) != len(fields):
        raise ValueError('Invalid reply')
    return result


def decode(raw, request, *, include_pet=False, include_id=False):
    if len(raw) > LIMIT or not raw.endswith(b'\n'):
        raise ValueError('Invalid length')
    data = json.loads(raw.decode('ascii'), object_pairs_hook=unique)
    pet = None
    id_card = None
    if isinstance(data, dict) and 'pet' in data:
        entry = data.pop('pet')
        if (type(entry) is not dict or set(entry) != {'candidate', 'vector'} or
                type(entry['candidate']) is not bool or not isinstance(entry['vector'], str)):
            raise ValueError('Invalid pet hint')
        vector = base64.b64decode(entry['vector'], validate=True)
        if len(vector) != 512 or not 115**2 <= sum((c - 128)**2 for c in vector) <= 139**2:
            raise ValueError('Invalid pet vector')
        pet = (entry['candidate'], vector)
    if isinstance(data, dict) and 'idCard' in data:
        entry = data.pop('idCard')
        if type(entry) not in (float, int) or not (0 <= entry <= 1) or not math.isfinite(entry):
            raise ValueError('Invalid idCard score')
        id_card = float(entry)
    if (type(data) is not dict or set(data) != {'request', 'version', 'models', 'scores'}
            or type(data['version']) is not int or data['version'] != 1
            or data['request'] != request.hex() or data['models'] != MODELS):
        raise ValueError('Invalid reply')
    scores = data['scores']
    if (type(scores) is not dict or set(scores) != set(FIELDS) or
            not all(type(v) in (float, int) and 0 <= v <= 1 and math.isfinite(v) for v in scores.values())):
        raise ValueError('Invalid scores')
    if include_pet and include_id:
        return scores, pet, id_card
    if include_id:
        return scores, id_card
    return (scores, pet) if include_pet else scores


# Retain the old hint fields for reading and round-tripping saved rules.
# Hint offsets never change a hold. The scene check uses the limit in limits().
QUESTIONS = {'context': 44, 'BUTTOCKS_EXPOSED': 45, 'ANUS_EXPOSED': 30}


def questions(scores, offsets=None):
    return [k for k, start in QUESTIONS.items()
            if scores[k] >= (start + (offsets or {}).get(k, 0)) / 100]


def limits(rule):
    """The limits that hold under this rule: one for each zone, and 'context' for the scene."""
    current = rule.get('ruleVersion') == RULE_VERSION
    old = rule.get('thresholds', {}) if current else {}
    ceilings = rule.get('ceilings', {})
    result = {k: min(ceilings.get(k, TOP[k]), TOP[k], max(START[k], old.get(k, 0))) for k in ZONES}
    scene = rule.get('context') if current else None
    result['context'] = START['context'] if scene is None else max(SCENE_RANGE[0], min(scene, SCENE_RANGE[1]))
    return result


def classify(scores, thresholds=None):
    # Independent reasons to hold. Neither can cancel the other.
    levels = {**START, **(thresholds or {})}
    return 'hold' if any(scores[k] >= levels[k] for k in (*ZONES, 'context')) else 'clear'


def has_id_head(gate):
    """True when the screening gate has the ID head or has not yet ruled it out."""
    if gate is None:
        return False
    known = getattr(gate, 'id_head', None)
    if known is not None:
        return bool(known)
    root = getattr(gate, 'root', None)
    if root is None:
        return False
    clip = root / 'clip'
    id_file = clip / 'id_card.f32'
    return (not id_file.is_symlink() and id_file.is_file()) or (
        not (clip / 'prompts.f32').exists() and (clip / 'text_model.onnx').is_file())


class Admission(tuple):
    """Only the pair is a verdict. The numeric evidence is for the private cache."""
    def __new__(cls, privacy, document, scores, id_card=None):
        value = super().__new__(cls, (privacy, document))
        value.scores = scores
        value.id_card = id_card
        return value


def admission(scores, thresholds=None, *, id_card=None):
    privacy = classify(scores, thresholds)
    # Document and screenshot limits live in document_scores.py only.
    try:
        from . import document_scores
    except ImportError:
        import document_scores
    document = document_scores.visual_verdict(scores, id_card=id_card)
    return Admission(privacy, document, scores, id_card=id_card)
