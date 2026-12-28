"""Local score protocol. No paths, model text or scores in public responses."""
import base64
import hashlib
import json
import math

LIMIT = 2048
MODELS = ['c15d8273adad2d0a92f014cc69ab2d6c311a06777a55545f2c4eb46f51911f0f',
          '6b7c523703ae26e39be4b03774966f8571c7f523']
# Every number that decides how strict the check starts and how far a family's answers can move it.
# privacy_limits.py says how the answers are read. A limit is one of the steps .20, .25, .30 and so on.
DEFAULT_EXPOSURE = .25
DEFAULT_CONTEXT = .40
# The numbers when outdoor.f32 and private_scene.f32 are present. Without those tables, an album keeps the previous rule.
BREAST_HOLD = .25          # Starting breast zone hold (same as today; Safe answers may raise it up to .70).
ANUS_HOLD = .25            # Direct anus zone hold (never weakened by Safe answers).
BUTTOCKS_HOLD = .25        # Direct buttocks zone hold (never weakened by Safe answers).
OUTDOOR_CLEAR = .20        # Outdoor score below which a scene hold is confirmed (indoor/home).
SCENE_V3_HOLD = .50        # Separate v3_no_bath_no_undressing score that also confirms a scene hold outdoors.
BARE_SMALL_HOLD = .70      # Separate bare_small score that holds by itself (never weakened by Safe answers).
BARE_SCENE_MIN = .15       # Minimum bare score required to keep a scene-only hold.
# Learned thresholds saved under an earlier start (.60) are not reused.
RULE_VERSION = 2
ZONES = ('FEMALE_GENITALIA_EXPOSED', 'MALE_GENITALIA_EXPOSED', 'FEMALE_BREAST_EXPOSED')
FIELDS = (*ZONES, 'BUTTOCKS_EXPOSED', 'ANUS_EXPOSED', 'context', 'erotic', 'paper', 'screen')
EXTRA_FIELDS = ('outdoor', 'scene_v3', 'bare', 'bare_small', 'scene_checked', 'bare_checked')
STORED_FIELDS = FIELDS + EXTRA_FIELDS
GENITALS = ZONES[:2]
DIRECT_EXTRA = (('ANUS_EXPOSED', ANUS_HOLD), ('BUTTOCKS_EXPOSED', BUTTOCKS_HOLD))
# A weak sign of a zone holds a photo only together with a second one, the separate `bare` score. For each zone:
# (score from which it holds alone, bare score that a weaker one needs). Only with bare.f32; videos do not use it.
SECOND = {**dict.fromkeys(GENITALS, (.45, .30)), 'BUTTOCKS_EXPOSED': (.55, .20), ZONES[2]: (.35, .30)}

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
    scene = None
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
    if isinstance(data, dict) and 'scene' in data:
        entry = data.pop('scene')
        keys = set(entry) if type(entry) is dict else None
        if (keys not in ({'outdoor', 'sceneV3'}, {'outdoor', 'sceneV3', 'bare', 'bareSmall'}) or
                not all(type(v) in (float, int) and 0 <= v <= 1 and math.isfinite(v) for v in entry.values())):
            raise ValueError('Invalid scene score')
        scene = {'outdoor': float(entry['outdoor']), 'scene_v3': float(entry['sceneV3'])}
        if 'bare' in entry:
            scene['bare'] = float(entry['bare'])
            scene['bare_small'] = float(entry['bareSmall'])
    if (type(data) is not dict or set(data) != {'request', 'version', 'models', 'scores'}
            or type(data['version']) is not int or data['version'] != 1
            or data['request'] != request.hex() or data['models'] != MODELS):
        raise ValueError('Invalid reply')
    scores = data['scores']
    if (type(scores) is not dict or set(scores) != set(FIELDS) or
            not all(type(v) in (float, int) and 0 <= v <= 1 and math.isfinite(v) for v in scores.values())):
        raise ValueError('Invalid scores')
    if scene:
        scores = {**scores, **scene}
    if include_pet and include_id:
        return scores, pet, id_card
    if include_id:
        return scores, id_card
    return (scores, pet) if include_pet else scores


def reset_heads(gate, value=None):
    """Reset cached optional CLIP head flags on a screening gate."""
    gate.id_head = gate.scene_head = gate.bare_head = value


def decode_for(gate, raw, request, *, include_pet=False, include_id=False):
    """Decode one worker reply and remember which optional CLIP heads it emitted."""
    out = (decode(raw, request, include_pet=include_pet, include_id=True)
           if include_id else decode(raw, request, include_pet=include_pet))
    vals = out[0] if isinstance(out, tuple) else out
    gate.scene_head = has_scene_scores(vals)
    gate.bare_head = has_bare_scores(vals)
    if include_id:
        gate.id_head = out[-1] is not None
    return out


# Retain the old hint fields for reading and round-tripping saved rules.
# Hint offsets never change a hold. The scene check uses the limit in limits().
QUESTIONS = {'context': 44, 'BUTTOCKS_EXPOSED': 45, 'ANUS_EXPOSED': 30}


def questions(scores, offsets=None):
    return [k for k, start in QUESTIONS.items()
            if scores[k] >= (start + (offsets or {}).get(k, 0)) / 100]


class Limits(dict):
    """Thresholds returned by limits(), with the ceilings that Hide answers have set. .70 is none."""
    def __init__(self, values, ceilings=None):
        super().__init__(values)
        self.ceilings = dict(ceilings or {})


def limits(rule):
    """The limits that hold under this rule: one for each zone, and 'context' for the scene."""
    current = rule.get('ruleVersion') == RULE_VERSION
    old = rule.get('thresholds', {}) if current else {}
    ceilings = rule.get('ceilings', {})
    result = {k: min(ceilings.get(k, TOP[k]), TOP[k], max(START[k], old.get(k, 0))) for k in ZONES}
    scene = rule.get('context') if current else None
    result['context'] = START['context'] if scene is None else max(SCENE_RANGE[0], min(scene, SCENE_RANGE[1]))
    caps = {k: ceilings[k] for k in ZONES if ceilings.get(k, .70) < .70}
    return Limits(result, caps)


def has_scene_scores(scores):
    return 'outdoor' in scores and 'scene_v3' in scores


def has_bare_scores(scores):
    return 'bare' in scores and 'bare_small' in scores


def scene_confirmed(scores):
    """Second sign confirming a scene hold when outdoor.f32 and private_scene.f32 (and optionally bare.f32) are present."""
    if not (scores['outdoor'] < OUTDOOR_CLEAR or scores['scene_v3'] >= SCENE_V3_HOLD):
        return False
    return not has_bare_scores(scores) or scores['bare'] >= BARE_SCENE_MIN


def breast_limit(thresholds=None):
    """Active breast hold cutoff when the new scene tables are present."""
    breast = ZONES[2]
    levels = {**START, **(thresholds or {})}
    cut = max(BREAST_HOLD, levels[breast])
    caps = getattr(thresholds, 'ceilings', None)
    if caps and breast in caps:
        cut = min(cut, caps[breast])
    return cut


def cut(scores, zone, thresholds=None):
    """The score from which this zone holds this photo."""
    if zone == ZONES[2]:
        limit = breast_limit(thresholds)
    else:
        limit = dict(DIRECT_EXTRA).get(zone) or {**START, **(thresholds or {})}[zone]
    if zone not in SECOND or not has_bare_scores(scores):
        return limit
    alone, bare = SECOND[zone]
    if scores['bare'] >= bare:              # two signs: no Safe answer weakens them
        return min(limit, START.get(zone, limit))
    # A Hide answer counts without a second sign, from the score that it was about.
    return max(limit, min(alone, getattr(thresholds, 'ceilings', {}).get(zone, alone)))


def reasons(scores, thresholds=None):
    """Everything that holds this photo: zones, 'bare_small' and 'context'. Independent, none can cancel another."""
    levels = {**START, **(thresholds or {})}
    if not has_scene_scores(scores):
        # Legacy rule when outdoor.f32 / private_scene.f32 are absent.
        return [k for k in (*ZONES, 'context') if scores[k] >= levels[k]]
    found = [k for k in (*ZONES, *dict(DIRECT_EXTRA)) if scores[k] >= cut(scores, k, thresholds)]
    if has_bare_scores(scores) and scores['bare_small'] >= BARE_SMALL_HOLD:
        found.append('bare_small')
    if scores['context'] >= levels['context'] and scene_confirmed(scores):
        found.append('context')
    return found


def classify(scores, thresholds=None):
    return 'hold' if reasons(scores, thresholds) else 'clear'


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


def has_scene_head(gate):
    """True when the screening gate has both outdoor and private_scene tables or has not yet ruled them out."""
    if gate is None:
        return False
    known = getattr(gate, 'scene_head', None)
    if known is not None:
        return bool(known)
    root = getattr(gate, 'root', None)
    if root is None:
        return False
    clip = root / 'clip'
    tables = (clip / 'outdoor.f32', clip / 'private_scene.f32')
    return all(not p.is_symlink() and p.is_file() for p in tables) or (
        not (clip / 'prompts.f32').exists() and (clip / 'text_model.onnx').is_file())


def has_bare_head(gate):
    """True when the screening gate has the scene + bare/bare_small tables or has not yet ruled them out."""
    if gate is None:
        return False
    known = getattr(gate, 'bare_head', None)
    if known is not None:
        return bool(known)
    root = getattr(gate, 'root', None)
    if root is None:
        return False
    clip = root / 'clip'
    tables = (clip / 'outdoor.f32', clip / 'private_scene.f32', clip / 'bare.f32', clip / 'bare_small.f32')
    return all(not p.is_symlink() and p.is_file() for p in tables) or (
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
