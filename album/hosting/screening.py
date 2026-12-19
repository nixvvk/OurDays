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


def decode(raw, request, *, include_pet=False):
    if len(raw) > LIMIT or not raw.endswith(b'\n'):
        raise ValueError('Invalid length')
    data = json.loads(raw.decode('ascii'), object_pairs_hook=unique)
    pet = None
    if isinstance(data, dict) and 'pet' in data:
        entry = data.pop('pet')
        if (type(entry) is not dict or set(entry) != {'candidate', 'vector'} or
                type(entry['candidate']) is not bool or not isinstance(entry['vector'], str)):
            raise ValueError('Invalid pet hint')
        vector = base64.b64decode(entry['vector'], validate=True)
        if len(vector) != 512 or not 115**2 <= sum((c - 128)**2 for c in vector) <= 139**2:
            raise ValueError('Invalid pet vector')
        pet = (entry['candidate'], vector)
    if (type(data) is not dict or set(data) != {'request', 'version', 'models', 'scores'}
            or type(data['version']) is not int or data['version'] != 1
            or data['request'] != request.hex() or data['models'] != MODELS):
        raise ValueError('Invalid reply')
    scores = data['scores']
    if (type(scores) is not dict or set(scores) != set(FIELDS) or
            not all(type(v) in (float, int) and 0 <= v <= 1 and math.isfinite(v) for v in scores.values())):
        raise ValueError('Invalid scores')
    return (scores, pet) if include_pet else scores


# Retain the old hint fields for reading and round-tripping saved rules.
# Hint offsets never change a hold. The scene check uses DEFAULT_CONTEXT.
QUESTIONS = {'context': 44, 'BUTTOCKS_EXPOSED': 45, 'ANUS_EXPOSED': 30}


def questions(scores, offsets=None):
    return [k for k, start in QUESTIONS.items()
            if scores[k] >= (start + (offsets or {}).get(k, 0)) / 100]


def limits(rule):
    """Zone thresholds learned under this rule. Keep every learned Hide ceiling."""
    old = rule.get('thresholds', {}) if rule.get('ruleVersion') == RULE_VERSION else {}
    ceilings = rule.get('ceilings', {})
    return {k: min(ceilings.get(k, .70), max(DEFAULT_EXPOSURE, old.get(k, 0))) for k in ZONES}


def classify(scores, thresholds=None, context=DEFAULT_CONTEXT):
    # Independent reasons to hold. Neither can cancel the other.
    levels = thresholds or {}
    if any(scores[k] >= levels.get(k, DEFAULT_EXPOSURE) for k in ZONES):
        return 'hold'
    return 'hold' if scores['context'] >= context else 'clear'


class Admission(tuple):
    """Only the pair is a verdict. The numeric evidence is for the private cache."""
    def __new__(cls, privacy, document, scores):
        value = super().__new__(cls, (privacy, document))
        value.scores = scores
        return value


def admission(scores, thresholds=None):
    privacy = classify(scores, thresholds)
    document = 'clear'
    if scores['screen'] >= max(.80, scores['paper']):
        document = 'screenshot'
    elif scores['paper'] >= .50:
        document = 'document'
    return Admission(privacy, document, scores)
