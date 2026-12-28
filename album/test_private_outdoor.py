"""Tests for outdoor + private_scene privacy rule, learning, protocol, and bounded refresh."""
from contextlib import closing
import base64
import json
from pathlib import Path
import secrets
import sqlite3
import sys
import tempfile
from types import SimpleNamespace
import unittest

ALBUM = Path(__file__).resolve().parent
sys.path.insert(0, str(ALBUM))
sys.path.insert(0, str(ALBUM / 'hosting'))

import privacy_worker
from hosting import document_scores as ds, privacy_limits, privacy_rounds, screening, uploads
from PIL import Image
from test_private_answers import PrivateAnswers


def calm_scores(**extra):
    out = dict.fromkeys(screening.FIELDS, 0.0)
    out.update(extra)
    return out


def scene_scores(**extra):
    return calm_scores(**{'outdoor': 0.05, 'scene_v3': 0.05, **extra})


def bare_scores(**extra):
    return scene_scores(**{'bare': 0.0, 'bare_small': 0.0, **extra})


class PrivateOutdoorRuleTests(unittest.TestCase):
    def test_single_block_constants_and_prompt_tables(self):
        self.assertEqual(screening.BREAST_HOLD, .25)
        self.assertEqual(screening.ANUS_HOLD, .25)
        self.assertEqual(screening.BUTTOCKS_HOLD, .25)
        self.assertEqual(screening.OUTDOOR_CLEAR, .20)
        self.assertEqual(screening.SCENE_V3_HOLD, .50)
        self.assertEqual(screening.BARE_SMALL_HOLD, .70)
        self.assertEqual(screening.BARE_SCENE_MIN, .15)
        self.assertEqual(len(privacy_worker.OUTDOOR_OUT), 9)
        self.assertEqual(len(privacy_worker.OUTDOOR_IN), 10)
        self.assertEqual(len(privacy_worker.OUTDOOR_PROMPTS), 19)
        self.assertEqual(len(privacy_worker.SCENE_V3_LABELS), 7)
        self.assertEqual(len(privacy_worker.SCENE_V3_OTHER), 38)
        self.assertEqual(len(privacy_worker.SCENE_V3_PROMPTS), 45)
        self.assertEqual(len(privacy_worker.BARE), 9)
        self.assertEqual(privacy_worker.BARE_SMALL, privacy_worker.BARE[:4])
        self.assertEqual(len(privacy_worker.BARE_OTHER), len(set(privacy_worker.BARE_OTHER)))
        self.assertEqual(len(privacy_worker.BARE_OTHER), 49)
        self.assertEqual(set(privacy_worker.BARE) & set(privacy_worker.BARE_OTHER), set())
        self.assertEqual(privacy_worker.BARE_PROMPTS, privacy_worker.BARE + privacy_worker.BARE_OTHER)
        self.assertEqual(privacy_worker.BARE_SMALL_PROMPTS, privacy_worker.BARE_SMALL + privacy_worker.BARE_OTHER)
        # BARE_SMALL must not compete against the rest of BARE.
        self.assertEqual(set(privacy_worker.BARE[4:]) & set(privacy_worker.BARE_SMALL_PROMPTS), set())
        self.assertIn(('bare.f32', privacy_worker.BARE_PROMPTS), privacy_worker.OPTIONAL_TABLES)
        self.assertIn(('bare_small.f32', privacy_worker.BARE_SMALL_PROMPTS), privacy_worker.OPTIONAL_TABLES)
        # Prompts table header and size for prompts.f32 stay untouched.
        self.assertEqual(privacy_worker._prompt_header(), privacy_worker.PROMPT_HEADER)
        self.assertEqual(privacy_worker._prompts_size(), privacy_worker.PROMPTS_SIZE)

    def test_bare_and_bare_small_boundaries_and_fallback(self):
        # 1) bare_small >= .70 holds by itself, even outdoors with low regions/context/bare.
        self.assertEqual(screening.classify(bare_scores(outdoor=.99, scene_v3=.0, context=.0, bare=.0, bare_small=.699)), 'clear')
        self.assertEqual(screening.classify(bare_scores(outdoor=.99, scene_v3=.0, context=.0, bare=.0, bare_small=.70)), 'hold')
        # 2) Scene-only hold (context + scene_confirmed) ALSO needs bare >= .15 when bare scores are present.
        self.assertEqual(screening.classify(bare_scores(context=.40, outdoor=.199, scene_v3=.0, bare=.149, bare_small=.0)), 'clear')
        self.assertEqual(screening.classify(bare_scores(context=.40, outdoor=.199, scene_v3=.0, bare=.15, bare_small=.0)), 'hold')
        self.assertEqual(screening.classify(bare_scores(context=.40, outdoor=.95, scene_v3=.50, bare=.149, bare_small=.0)), 'clear')
        self.assertEqual(screening.classify(bare_scores(context=.40, outdoor=.95, scene_v3=.50, bare=.15, bare_small=.0)), 'hold')
        # High bare alone does not hold without context + scene_confirmed.
        self.assertEqual(screening.classify(bare_scores(context=.399, outdoor=.05, scene_v3=.90, bare=.95, bare_small=.699)), 'clear')
        self.assertEqual(screening.classify(bare_scores(context=.60, outdoor=.20, scene_v3=.499, bare=.95, bare_small=.699)), 'clear')
        # 3) A strong region holds by itself, a weak one only together with bare skin.
        for zone, alone, bare in (('FEMALE_GENITALIA_EXPOSED', .45, .30), ('MALE_GENITALIA_EXPOSED', .45, .30),
                                  ('BUTTOCKS_EXPOSED', .55, .20), ('FEMALE_BREAST_EXPOSED', .35, .30), ('ANUS_EXPOSED', .25, 0.)):
            for score, skin, said in ((alone, .0, 'hold'), (alone-.001, max(0., bare-.001), 'clear' if bare else 'hold'),
                                      (.25, bare, 'hold'), (.249, .99, 'clear')):
                if zone == 'ANUS_EXPOSED' and score < .25:
                    said = 'clear'
                values = bare_scores(outdoor=.99, scene_v3=.0, bare=skin, bare_small=.0, **{zone: score})
                self.assertEqual(screening.classify(values), said, (zone, score, skin))
        # 4) Without bare and bare_small, today's #783 rule applies unchanged.
        self.assertEqual(screening.classify(scene_scores(context=.40, outdoor=.199, scene_v3=.0)), 'hold')
        self.assertEqual(screening.classify(scene_scores(context=.40, outdoor=.95, scene_v3=.50)), 'hold')

    def test_bare_and_bare_small_are_separate_softmax_competitions(self):
        """Invented orthogonal unit vectors verify softmax(100 * dot) and that BARE_SMALL does not compete with BARE[4:]."""
        import math
        try:
            import numpy as np
        except ImportError:
            from test_readers import _FakeNumpy as np

        def basis(idx):
            vec = [0.0] * privacy_worker.PROMPT_EMBEDDING_DIM
            vec[idx] = 1.0
            return vec

        det = object.__new__(privacy_worker.Detector)
        det.np = np
        det.vectors = np.asarray([basis(0) for _ in (privacy_worker.SENSITIVE + privacy_worker.BACKGROUND)], np.float32)
        det.specific = np.asarray([basis(0) for _ in (privacy_worker.SCENES + privacy_worker.ORDINARY)], np.float32)
        det.documents = np.asarray([basis(0) for _ in (privacy_worker.PAPER + privacy_worker.SCREEN + privacy_worker.PHOTOS)], np.float32)
        det.id_card_vectors = None
        det.outdoor_vectors = np.asarray([basis(1 if i < len(privacy_worker.OUTDOOR_OUT) else 2)
                                          for i in range(len(privacy_worker.OUTDOOR_PROMPTS))], np.float32)
        det.scene_v3_vectors = np.asarray([basis(3 if i < len(privacy_worker.SCENE_V3_LABELS) else 4)
                                           for i in range(len(privacy_worker.SCENE_V3_PROMPTS))], np.float32)
        # Assign distinct orthogonal axes: 10 for BARE_SMALL (0..3), 11 for BARE[4:] (4..8), 12 for BARE_OTHER.
        det.bare_vectors = np.asarray(
            [basis(10) for _ in privacy_worker.BARE_SMALL]
            + [basis(11) for _ in privacy_worker.BARE[4:]]
            + [basis(12) for _ in privacy_worker.BARE_OTHER], np.float32)
        det.bare_small_vectors = np.asarray(
            [basis(10) for _ in privacy_worker.BARE_SMALL]
            + [basis(12) for _ in privacy_worker.BARE_OTHER], np.float32)

        # Case A: picture vector aligns with BARE[4:] (axis 11) -> bare is ~1.0, bare_small is only 4/(4+49) (no axis 11 in bare_small).
        det.features = lambda _img: np.asarray(basis(11), np.float32)
        scene_a = {}
        det.image_scores(None, scene=scene_a)
        self.assertGreater(scene_a['bare'], 0.99)
        self.assertAlmostEqual(scene_a['bareSmall'], len(privacy_worker.BARE_SMALL) / len(privacy_worker.BARE_SMALL_PROMPTS), places=5)

        # Case B: picture vector mixes axis 10 (0.10) and axis 11 (0.10) -> in bare_small, axis 11 has zero weight!
        v_mix = [0.0] * privacy_worker.PROMPT_EMBEDDING_DIM
        v_mix[10] = 0.06
        v_mix[11] = 0.50
        v_mix[12] = 0.0
        norm = math.sqrt(sum(x * x for x in v_mix))
        v_mix = [x / norm for x in v_mix]
        det.features = lambda _img: np.asarray(v_mix, np.float32)
        scene_b = {}
        det.image_scores(None, scene=scene_b)
        e10 = math.exp(100.0 * v_mix[10])
        expected_small = (len(privacy_worker.BARE_SMALL) * e10) / (len(privacy_worker.BARE_SMALL) * e10 + len(privacy_worker.BARE_OTHER))
        self.assertAlmostEqual(scene_b['bareSmall'], expected_small, places=4)
        self.assertGreater(scene_b['bare'], 0.99)

    def test_new_rule_three_hold_conditions_and_boundaries(self):
        # 1) Genitals, anus, and buttocks hold at >= .25 even outdoors with low scene_v3.
        for zone in ('FEMALE_GENITALIA_EXPOSED', 'MALE_GENITALIA_EXPOSED', 'ANUS_EXPOSED', 'BUTTOCKS_EXPOSED'):
            self.assertEqual(screening.classify(scene_scores(outdoor=.99, scene_v3=.0, **{zone: .249})), 'clear', zone)
            self.assertEqual(screening.classify(scene_scores(outdoor=.99, scene_v3=.0, **{zone: .25})), 'hold', zone)
        # 2) Breast holds at >= .25 by default when outdoor + scene_v3 are present (same as today).
        self.assertEqual(screening.classify(scene_scores(outdoor=.95, scene_v3=.0, FEMALE_BREAST_EXPOSED=.249)), 'clear')
        self.assertEqual(screening.classify(scene_scores(outdoor=.95, scene_v3=.0, FEMALE_BREAST_EXPOSED=.25)), 'hold')
        # Guard against silently raising the starting breast limit: breast .30 with everything else low must hold.
        self.assertEqual(screening.classify(scene_scores(outdoor=.95, scene_v3=.0, context=.0, FEMALE_BREAST_EXPOSED=.30)), 'hold')
        # 3) Scene: context >= .40 AND (outdoor < .20 OR scene_v3 >= .50).
        self.assertEqual(screening.classify(scene_scores(context=.40, outdoor=.199, scene_v3=.0)), 'hold')
        self.assertEqual(screening.classify(scene_scores(context=.40, outdoor=.20, scene_v3=.499)), 'clear')
        self.assertEqual(screening.classify(scene_scores(context=.40, outdoor=.95, scene_v3=.50)), 'hold')
        self.assertEqual(screening.classify(scene_scores(context=.399, outdoor=.01, scene_v3=.95)), 'clear')
        # Learned context limit in [.35, .55] composes with the second sign.
        tight = screening.limits({'ruleVersion': screening.RULE_VERSION, 'context': .35})
        loose = screening.limits({'ruleVersion': screening.RULE_VERSION, 'context': .50})
        self.assertEqual(screening.classify(scene_scores(context=.36, outdoor=.10, scene_v3=.0), tight), 'hold')
        self.assertEqual(screening.classify(scene_scores(context=.36, outdoor=.80, scene_v3=.10), tight), 'clear')
        self.assertEqual(screening.classify(scene_scores(context=.46, outdoor=.10, scene_v3=.90), loose), 'clear')
        self.assertEqual(screening.classify(scene_scores(context=.50, outdoor=.10, scene_v3=.0), loose), 'hold')

    def test_legacy_scores_without_new_tables_keep_previous_rule(self):
        # Without outdoor/scene_v3, breast holds at .25, context holds at .40, buttocks/anus alone clear.
        self.assertEqual(screening.classify(calm_scores(FEMALE_BREAST_EXPOSED=.25)), 'hold')
        self.assertEqual(screening.classify(calm_scores(FEMALE_BREAST_EXPOSED=.249)), 'clear')
        self.assertEqual(screening.classify(calm_scores(context=.40)), 'hold')
        self.assertEqual(screening.classify(calm_scores(BUTTOCKS_EXPOSED=.80, ANUS_EXPOSED=.80)), 'clear')
        # A row with scene_checked=1 (reader lacked the new tables) still uses the legacy rule.
        self.assertEqual(screening.classify(calm_scores(FEMALE_BREAST_EXPOSED=.30, scene_checked=1)), 'hold')
        self.assertEqual(screening.classify(calm_scores(context=.45, scene_checked=1)), 'hold')

    def test_genitals_anus_buttocks_never_weakened_and_breast_ceilings_work(self):
        # Safe answers on genitals, anus, and buttocks cannot raise their limits.
        safe_examples = [
            privacy_limits.Example(scene_scores(FEMALE_GENITALIA_EXPOSED=.60, MALE_GENITALIA_EXPOSED=.60,
                                                ANUS_EXPOSED=.60, BUTTOCKS_EXPOSED=.60), 'keep', None, i)
            for i in range(20)
        ]
        rule = privacy_limits.fit(safe_examples)
        lims = screening.limits(rule)
        self.assertEqual(lims['FEMALE_GENITALIA_EXPOSED'], .25)
        self.assertEqual(lims['MALE_GENITALIA_EXPOSED'], .25)
        for zone in ('FEMALE_GENITALIA_EXPOSED', 'MALE_GENITALIA_EXPOSED', 'ANUS_EXPOSED', 'BUTTOCKS_EXPOSED'):
            self.assertEqual(screening.classify(scene_scores(outdoor=.95, scene_v3=.0, **{zone: .25}), lims), 'hold')

        # 5 Safe answers on breast at .60 raise breast_limit to .65.
        breast_safe = [privacy_limits.Example(scene_scores(FEMALE_BREAST_EXPOSED=.60), 'keep', None, i) for i in range(5)]
        lims_raised = screening.limits(privacy_limits.fit(breast_safe))
        self.assertEqual(screening.breast_limit(lims_raised), .65)
        self.assertEqual(screening.classify(scene_scores(FEMALE_BREAST_EXPOSED=.60), lims_raised), 'clear')
        self.assertEqual(screening.classify(scene_scores(FEMALE_BREAST_EXPOSED=.65), lims_raised), 'hold')

        # An explicit Hide on breast at .22 pulls breast_limit down to .20 below the .25 start.
        breast_hide = [privacy_limits.Example(scene_scores(FEMALE_BREAST_EXPOSED=.22), 'hide', 'breast', 1)]
        lims_tight = screening.limits(privacy_limits.fit(breast_hide))
        self.assertEqual(screening.breast_limit(lims_tight), .20)
        self.assertEqual(screening.classify(scene_scores(FEMALE_BREAST_EXPOSED=.22), lims_tight), 'hold')
        self.assertEqual(screening.classify(scene_scores(FEMALE_BREAST_EXPOSED=.19), lims_tight), 'clear')

    def test_scene_learning_ignores_already_cleared_outdoor_safe_answers(self):
        # 5 indoor hides at context=.62 + 12 Safe answers on outdoor beach photos (already cleared by outdoor>=.20).
        hides = [privacy_limits.Example(scene_scores(context=.62, outdoor=.05, scene_v3=.70), 'hide', None, i)
                 for i in range(5)]
        outdoor_safe = [privacy_limits.Example(scene_scores(context=.52, outdoor=.90, scene_v3=.05), 'keep', None, 10 + i)
                        for i in range(12)]
        rule_outdoor = privacy_limits.fit(hides + outdoor_safe)
        self.assertIsNone(rule_outdoor['context'])
        self.assertEqual(screening.limits(rule_outdoor)['context'], .40)

        # Safe answers on photos held by buttocks/anus also do not loosen context.
        buttocks_safe = [privacy_limits.Example(scene_scores(context=.52, outdoor=.05, scene_v3=.10, BUTTOCKS_EXPOSED=.40),
                                                'keep', None, 10 + i) for i in range(12)]
        rule_buttocks = privacy_limits.fit(hides + buttocks_safe)
        self.assertIsNone(rule_buttocks['context'])

        # 10 Safe answers on confirmed indoor photos at context=.46 DO raise the scene limit to .50.
        indoor_safe = [privacy_limits.Example(scene_scores(context=.46, outdoor=.05, scene_v3=.10), 'keep', None, 10 + i)
                       for i in range(10)]
        rule_indoor = privacy_limits.fit(hides + indoor_safe)
        self.assertEqual(rule_indoor['context'], .50)
        self.assertEqual(screening.limits(rule_indoor)['context'], .50)

        # Safe answers on photos held by bare_small >= .70 cannot weaken bare_small, breast, context, or genitals.
        bare_small_safe = [
            privacy_limits.Example(bare_scores(context=.52, outdoor=.05, bare=.90, bare_small=.80,
                                               FEMALE_BREAST_EXPOSED=.60, FEMALE_GENITALIA_EXPOSED=.60), 'keep', None, 10 + i)
            for i in range(15)
        ]
        rule_bare = privacy_limits.fit(hides + bare_small_safe)
        lims_bare = screening.limits(rule_bare)
        self.assertEqual(lims_bare['FEMALE_GENITALIA_EXPOSED'], .25)
        self.assertEqual(screening.breast_limit(lims_bare), .25)
        self.assertEqual(lims_bare['context'], .40)
        self.assertEqual(screening.classify(bare_scores(outdoor=.95, scene_v3=.0, bare_small=.70), lims_bare), 'hold')
        # Even after raising breast via separate calm photos, a photo held by breast + bare_small still holds.
        breast_only_safe = [privacy_limits.Example(bare_scores(FEMALE_BREAST_EXPOSED=.60, bare=.0, bare_small=.0), 'keep', None, i)
                            for i in range(5)]
        lims_breast_raised = screening.limits(privacy_limits.fit(breast_only_safe))
        self.assertEqual(screening.breast_limit(lims_breast_raised), .65)
        self.assertEqual(screening.classify(bare_scores(FEMALE_BREAST_EXPOSED=.40, bare_small=.70), lims_breast_raised), 'hold')
        # Safe answers on photos already cleared by bare < .05 do not loosen context.
        low_bare_safe = [privacy_limits.Example(bare_scores(context=.52, outdoor=.05, bare=.04, bare_small=.0), 'keep', None, 10 + i)
                         for i in range(12)]
        self.assertIsNone(privacy_limits.fit(hides + low_bare_safe)['context'])

    def test_one_answer_never_loosens_two_limits_across_all_pairs(self):
        """Every pair of limits: one batch of Safe answers loosens at most one limit (even on refit),
        and non-scene Hides guard/tighten without unlocking a looser scene."""
        signals = (
            ('FEMALE_GENITALIA_EXPOSED', {'FEMALE_GENITALIA_EXPOSED': .30}),
            ('MALE_GENITALIA_EXPOSED', {'MALE_GENITALIA_EXPOSED': .30}),
            ('ANUS_EXPOSED', {'ANUS_EXPOSED': .30}),
            ('BUTTOCKS_EXPOSED', {'BUTTOCKS_EXPOSED': .30}),
            ('bare_small', {'bare': .80, 'bare_small': .75}),
            ('FEMALE_BREAST_EXPOSED', {'FEMALE_BREAST_EXPOSED': .60}),
            ('context', {'context': .46}),
        )
        indoor_hides = [privacy_limits.Example(scene_scores(context=.62), 'hide', None, i) for i in range(5)]

        def loosened(rule):
            lims = screening.limits(rule)
            out = set()
            for zone in screening.GENITALS:
                if lims[zone] > screening.START[zone]:
                    out.add(zone)
            if screening.breast_limit(lims) > screening.BREAST_HOLD:
                out.add('FEMALE_BREAST_EXPOSED')
            if lims['context'] > screening.START['context']:
                out.add('context')
            return out

        for i, (name_a, patch_a) in enumerate(signals):
            for name_b, patch_b in signals[i + 1:]:
                pair_scores = scene_scores(**patch_a, **patch_b)
                safes = [privacy_limits.Example(pair_scores, 'keep', None, 10 + k) for k in range(10)]
                r1 = privacy_limits.fit(indoor_hides + safes)
                # Refit with r1 as prior (same historical answers): must still loosen at most one limit.
                r2 = privacy_limits.fit(indoor_hides + safes, r1)
                for stage, rule in (('first', r1), ('refit', r2)):
                    got = loosened(rule)
                    self.assertLessEqual(len(got), 1, f'{stage} pair ({name_a}, {name_b}) loosened {got}')
                    if {name_a, name_b} & {'FEMALE_GENITALIA_EXPOSED', 'MALE_GENITALIA_EXPOSED',
                                            'ANUS_EXPOSED', 'BUTTOCKS_EXPOSED', 'bare_small'}:
                        self.assertEqual(got, set(), f'{stage} direct-hold pair ({name_a}, {name_b}) loosened {got}')
                    elif {name_a, name_b} == {'FEMALE_BREAST_EXPOSED', 'context'}:
                        self.assertEqual(got, {'FEMALE_BREAST_EXPOSED'})

        # Legacy scores (without outdoor/scene_v3) also cannot double-loosen breast + context.
        legacy_hides = [privacy_limits.Example(calm_scores(context=.62), 'hide', None, i) for i in range(5)]
        legacy_safes = [privacy_limits.Example(calm_scores(context=.46, FEMALE_BREAST_EXPOSED=.30), 'keep', None, 10 + k)
                        for k in range(10)]
        r_leg1 = privacy_limits.fit(legacy_hides + legacy_safes)
        r_leg2 = privacy_limits.fit(legacy_hides + legacy_safes, r_leg1)
        self.assertEqual(screening.limits(r_leg1)['FEMALE_BREAST_EXPOSED'], .35)
        self.assertEqual(screening.limits(r_leg1)['context'], .40)
        self.assertEqual(screening.limits(r_leg2)['context'], .40)

        # Non-scene Hides never unlock a looser scene, but they still pull an existing looser scene down.
        indoor_safes = [privacy_limits.Example(scene_scores(context=.46), 'keep', None, 10 + k) for k in range(10)]
        non_scene_hide_cases = (
            scene_scores(context=.62, outdoor=.95, scene_v3=.05),
            bare_scores(context=.62, outdoor=.05, scene_v3=.70, bare=.04, bare_small=.0),
            bare_scores(context=.62, outdoor=.05, bare=.80, bare_small=.75),
            scene_scores(context=.62, outdoor=.05, BUTTOCKS_EXPOSED=.30),
            scene_scores(context=.62, outdoor=.05, ANUS_EXPOSED=.30),
            scene_scores(context=.62, outdoor=.05, FEMALE_BREAST_EXPOSED=.60),
            scene_scores(context=.62, outdoor=.05, FEMALE_GENITALIA_EXPOSED=.30),
        )
        for bad_hide in non_scene_hide_cases:
            hides_only = [privacy_limits.Example(bad_hide, 'hide', None, i) for i in range(5)]
            self.assertEqual(screening.limits(privacy_limits.fit(hides_only + indoor_safes))['context'], .40, bad_hide)
        # Pulling down: non-scene Hides at context=.42 pull a loosened .50 scene back down to .40,
        # and at context=.37 tighten context down to .35.
        pull_down = [privacy_limits.Example(scene_scores(context=.42, outdoor=.95, BUTTOCKS_EXPOSED=.30), 'hide', None, 30 + i)
                     for i in range(5)]
        self.assertEqual(screening.limits(privacy_limits.fit(indoor_hides + indoor_safes + pull_down))['context'], .40)
        tighten = [privacy_limits.Example(scene_scores(context=.37, outdoor=.95, BUTTOCKS_EXPOSED=.30), 'hide', None, 30 + i)
                   for i in range(5)]
        self.assertEqual(screening.limits(privacy_limits.fit(indoor_safes + tighten))['context'], .35)

    def test_protocol_decode_and_decode_for_with_optional_scene(self):
        req = secrets.token_bytes(16)
        vals = calm_scores(context=.55, paper=.20)
        packed = bytes([128] * 500 + [255] * 1 + [128] * 11)
        pet = {'candidate': False, 'vector': base64.b64encode(packed).decode('ascii')}
        raw_full = (privacy_worker.response(req, vals, pet=pet, id_card=0.12,
                                            scene={'outdoor': 0.87, 'sceneV3': 0.04}) + '\n').encode('ascii')
        self.assertLessEqual(len(raw_full), screening.LIMIT)
        gate = SimpleNamespace(id_head=None, scene_head=None, bare_head=None)
        decoded, decoded_pet, decoded_id = screening.decode_for(gate, raw_full, req, include_pet=True, include_id=True)
        self.assertTrue(gate.scene_head)
        self.assertFalse(gate.bare_head)
        self.assertTrue(gate.id_head)
        self.assertEqual(decoded['outdoor'], 0.87)
        self.assertEqual(decoded['scene_v3'], 0.04)
        self.assertEqual(decoded_id, 0.12)
        self.assertEqual(decoded_pet[0], False)

        # With bare + bareSmall included inside scene, decode_for records bare_head=True and maps bareSmall -> bare_small.
        raw_bare = (privacy_worker.response(
            req, vals, pet=pet, id_card=0.12,
            scene={'outdoor': 0.87, 'sceneV3': 0.04, 'bare': 0.12, 'bareSmall': 0.71},
        ) + '\n').encode('ascii')
        self.assertLessEqual(len(raw_bare), screening.LIMIT)
        gate_b = SimpleNamespace(id_head=None, scene_head=None, bare_head=None)
        dec_b, _, _ = screening.decode_for(gate_b, raw_bare, req, include_pet=True, include_id=True)
        self.assertTrue(gate_b.scene_head)
        self.assertTrue(gate_b.bare_head)
        self.assertEqual(dec_b['bare'], 0.12)
        self.assertEqual(dec_b['bare_small'], 0.71)

        # Without scene field, decode_for records scene_head=False, bare_head=False and keeps the 9-key dict.
        raw_legacy = (privacy_worker.response(req, vals) + '\n').encode('ascii')
        gate2 = SimpleNamespace(id_head=None, scene_head=None, bare_head=None)
        decoded2 = screening.decode_for(gate2, raw_legacy, req)
        self.assertFalse(gate2.scene_head)
        self.assertFalse(gate2.bare_head)
        self.assertIsNone(gate2.id_head)
        self.assertEqual(decoded2, vals)

        # Malformed scene payloads (including partial or out-of-range bare fields) are rejected.
        for bad_scene in (
            {'outdoor': 0.5}, {'outdoor': 1.2, 'sceneV3': 0.1}, {'outdoor': 0.2, 'sceneV3': -0.1},
            {'outdoor': 0.2, 'sceneV3': 0.1, 'bare': 0.3},
            {'outdoor': 0.2, 'sceneV3': 0.1, 'bare': 1.2, 'bareSmall': 0.1},
            {'outdoor': 0.2, 'sceneV3': 0.1, 'bare': 0.1, 'bareSmall': -0.01},
            {'outdoor': 0.2, 'sceneV3': 0.1, 'bare': True, 'bareSmall': 0.1},
        ):
            raw_bad = (privacy_worker.response(req, vals, scene=bad_scene) + '\n').encode('ascii')
            with self.assertRaises(ValueError):
                screening.decode(raw_bad, req)

    def test_cache_and_privacy_rounds_bounded_refresh_waiting_only(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            db_path = root / 'album.sqlite3'
            wait_img = root / 'u1.jpg'
            pub_img = root / 'p1.jpg'
            Image.new('RGB', (60, 40), (160, 170, 180)).save(wait_img, 'JPEG')
            Image.new('RGB', (60, 40), (120, 130, 140)).save(pub_img, 'JPEG')
            with closing(sqlite3.connect(db_path)) as con, con:
                con.execute('CREATE TABLE admin_purged(photo TEXT PRIMARY KEY)')
                con.execute('CREATE TABLE photo_hold(photo TEXT, reason TEXT, released TEXT)')
                con.execute('CREATE TABLE upload_files(id TEXT PRIMARY KEY, batch TEXT, status TEXT, payload TEXT)')
                con.execute("INSERT INTO upload_files VALUES('u1', 'b1', 'document', '{\"privacy\":\"hold\"}')")

            # 1) Cache accepts outdoor, scene_v3, scene_checked and rejects unknown keys or out-of-range values.
            cache = ds.Cache(db_path)
            cache.write('upload-test', 'nudity', 'm1', 'fp', scene_scores(context=.5, outdoor=.8, scene_v3=.1, scene_checked=1))
            got = cache.read('upload-test', 'nudity', 'm1', 'fp')
            self.assertEqual(got['outdoor'], .8)
            self.assertEqual(got['scene_v3'], .1)
            self.assertEqual(got['scene_checked'], 1)
            with self.assertRaises(ValueError):
                cache.write('upload-bad', 'nudity', 'm1', 'fp', scene_scores(outdoor=1.5))
            with self.assertRaises(ValueError):
                cache.write('upload-bad2', 'nudity', 'm1', 'fp', calm_scores(unknown_key=0.1))

            # 2) has_scene_head is False for a slim PrivacyGate missing outdoor.f32 / private_scene.f32, True with both.
            slim_root = root / 'slim'
            (slim_root / 'clip').mkdir(parents=True)
            (slim_root / 'clip/prompts.f32').write_bytes(b'x')
            self.assertFalse(screening.has_scene_head(uploads.PrivacyGate(slim_root)))
            (slim_root / 'clip/outdoor.f32').write_bytes(b'x')
            self.assertFalse(screening.has_scene_head(uploads.PrivacyGate(slim_root)))
            (slim_root / 'clip/private_scene.f32').write_bytes(b'x')
            self.assertTrue(screening.has_scene_head(uploads.PrivacyGate(slim_root)))
            self.assertFalse(screening.has_bare_head(uploads.PrivacyGate(slim_root)))
            (slim_root / 'clip/bare.f32').write_bytes(b'x')
            self.assertFalse(screening.has_bare_head(uploads.PrivacyGate(slim_root)))
            (slim_root / 'clip/bare_small.f32').write_bytes(b'x')
            self.assertTrue(screening.has_bare_head(uploads.PrivacyGate(slim_root)))

            # 3) Reader claiming scene_head=True that omits outdoor/scene_v3 is queried at most once per waiting photo
            #    and never for published album photos, even across restarts.
            class NoSceneReader:
                scene_head = True
                def __init__(self):
                    self.calls = []
                def exchange(self, path):
                    self.calls.append(path)
                    return calm_scores(context=.60)

            reader = NoSceneReader()
            fake_uploads = SimpleNamespace(
                document_reader=False, screening=reader, languages='eng', reader_version='5',
                media=lambda ident, size: pub_img, upload_media=lambda ident, size, **kw: wait_img,
                scoring_original=lambda ident: None,
            )
            fake_store = SimpleNamespace(db=db_path, uploads=fake_uploads)
            fake_admin = SimpleNamespace(
                store=fake_store, live_stills=set(),
                file_of=lambda entry, size: pub_img,
                hidden_ids=lambda: None, review_index=lambda events=None: {'p1': {'id': 'p1'}},
            )
            worker = privacy_rounds.Privacy(fake_admin)
            w_mark = ds.stamp(wait_img, None)
            p_mark = ds.stamp(pub_img, None)
            worker.cache.write('upload-u1', 'nudity', worker.model, w_mark, calm_scores(context=.60))
            worker.cache.write('p1', 'nudity', worker.model, p_mark, calm_scores(context=.60))

            with closing(sqlite3.connect(db_path)) as con, con:
                # Only waiting upload-u1 is requested for refresh; published p1 is NOT refreshed.
                self.assertEqual(worker.request(con).photos, ('upload-u1',))
                worker.score('upload-u1', None)
                worker.score('p1', {'id': 'p1'})
                self.assertEqual(reader.calls, [wait_img])
                cached = worker.cache.read('upload-u1', 'nudity', worker.model, w_mark)
                self.assertEqual(cached['scene_checked'], 1)
                self.assertNotIn('outdoor', cached)
                # Second pass and fresh worker restart do NOT re-read upload-u1.
                worker.score('upload-u1', None)
                worker2 = privacy_rounds.Privacy(fake_admin)
                self.assertFalse(worker2._needs_refresh('upload-u1', cached, worker2.model))
                worker2.score('upload-u1', None)
                self.assertEqual(len(reader.calls), 1)

            # 4) Reader that returns outdoor + scene_v3 refreshes waiting photo once and updates rating().
            class WithSceneReader:
                scene_head = True
                def __init__(self):
                    self.calls = 0
                def exchange(self, path):
                    self.calls += 1
                    return scene_scores(context=.60, outdoor=.92, scene_v3=.03)

            good_reader = WithSceneReader()
            fake_uploads.screening = good_reader
            worker3 = privacy_rounds.Privacy(fake_admin)
            # Clear scene_checked to simulate an older pre-update cache row.
            worker3.cache.write('upload-u1', 'nudity', worker3.model, w_mark, calm_scores(context=.60))
            with closing(sqlite3.connect(db_path)) as con, con:
                self.assertEqual(worker3.request(con).photos, ('upload-u1',))
                worker3.score('upload-u1', None)
                self.assertEqual(good_reader.calls, 1)
                updated = worker3.cache.read('upload-u1', 'nudity', worker3.model, w_mark)
                self.assertEqual(updated['outdoor'], .92)
                self.assertEqual(updated['scene_v3'], .03)
                # Next score does NOT re-read.
                worker3.score('upload-u1', None)
                self.assertEqual(good_reader.calls, 1)
                # rating() matches classify(): outdoor beach photo is sure-no (0), not hold (1).
                self.assertEqual(worker3.rating(updated, {}), ('sure-no', 0))
                self.assertEqual(worker3.rating(scene_scores(context=.60, outdoor=.05, scene_v3=.03), {}), ('sure-yes', 1))
                self.assertEqual(worker3.rating(bare_scores(context=.60, outdoor=.05, bare=.04, bare_small=.0), {}), ('sure-no', 0))
                self.assertEqual(worker3.rating(bare_scores(context=.0, outdoor=.95, bare=.85, bare_small=.85), {}), ('sure-yes', 1))

            # 5) Upgrading to a reader with bare_head refreshes a waiting photo that already had outdoor+scene_v3 once.
            class WithBareReader:
                scene_head = True
                bare_head = True
                def __init__(self):
                    self.calls = 0
                def exchange(self, path):
                    self.calls += 1
                    return bare_scores(context=.60, outdoor=.05, scene_v3=.03, bare=.02, bare_small=.01)

            bare_reader = WithBareReader()
            fake_uploads.screening = bare_reader
            worker4 = privacy_rounds.Privacy(fake_admin)
            worker4.cache.write('upload-u1', 'nudity', worker4.model, w_mark, scene_scores(context=.60, outdoor=.05, scene_v3=.03))
            with closing(sqlite3.connect(db_path)) as con, con:
                self.assertEqual(worker4.request(con).photos, ('upload-u1',))
                worker4.score('upload-u1', None)
                self.assertEqual(bare_reader.calls, 1)
                got_bare = worker4.cache.read('upload-u1', 'nudity', worker4.model, w_mark)
                self.assertEqual(got_bare['bare'], .02)
                self.assertEqual(got_bare['bare_small'], .01)
                worker4.score('upload-u1', None)
                self.assertEqual(bare_reader.calls, 1)

            # 6) Reader claiming bare_head=True that omits bare/bare_small marks bare_checked=1 and never loops.
            class BrokenBareReader:
                scene_head = True
                bare_head = True
                def __init__(self):
                    self.calls = 0
                def exchange(self, path):
                    self.calls += 1
                    return scene_scores(context=.60, outdoor=.05, scene_v3=.03)

            broken_bare = BrokenBareReader()
            fake_uploads.screening = broken_bare
            worker5 = privacy_rounds.Privacy(fake_admin)
            worker5.cache.write('upload-u1', 'nudity', worker5.model, w_mark, scene_scores(context=.60, outdoor=.05, scene_v3=.03))
            with closing(sqlite3.connect(db_path)) as con, con:
                self.assertEqual(worker5.request(con).photos, ('upload-u1',))
                worker5.score('upload-u1', None)
                self.assertEqual(broken_bare.calls, 1)
                cached_b = worker5.cache.read('upload-u1', 'nudity', worker5.model, w_mark)
                self.assertEqual(cached_b['bare_checked'], 1)
                self.assertNotIn('bare', cached_b)
                worker5.score('upload-u1', None)
                worker6 = privacy_rounds.Privacy(fake_admin)
                self.assertFalse(worker6._needs_refresh('upload-u1', cached_b, worker6.model))
                worker6.score('upload-u1', None)
                self.assertEqual(broken_bare.calls, 1)


class Intake(PrivateAnswers):
    """Regression tests from od-astra: one answer may not loosen two limits, and non-scene Hides unlock nothing."""

    def check_intake(self, hidden, safe):
        rows = [privacy_limits.Example(hidden, 'hide', None, i) for i in range(5)]
        rows += [privacy_limits.Example(safe, 'keep', None, 10 + i) for i in range(10)]
        rule = dict(privacy_rounds.fit(rows), model=self.worker.model)
        raw = json.dumps(rule)
        self.assertIsNotNone(self.worker.read_rule(raw))
        with self.store.connect() as db:
            db.execute("UPDATE training_rule SET rule=? WHERE module='nudity'", (raw,))
        photo, = self.waiting(1, **scene_scores(context=.46))
        status, data = self.payload(photo)
        visible = any(item['id'] == 'upload-' + photo for e in self.store.events() for item in e['photos'])
        self.assertEqual((status, data['privacy'], visible), ('similar', 'hold', False))

    def test_keeps(self):
        self.check_intake(scene_scores(context=.62), scene_scores(context=.46, FEMALE_BREAST_EXPOSED=.60))

    def test_hides(self):
        self.check_intake(scene_scores(context=.62, outdoor=.95, BUTTOCKS_EXPOSED=.30), scene_scores(context=.46))


if __name__ == '__main__':
    unittest.main()
