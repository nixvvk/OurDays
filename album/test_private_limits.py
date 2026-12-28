"""What answers about private photos may change, and what they may never change. Invented scores only."""
import itertools
import json
import random
import unittest

from hosting import privacy_limits as learned, privacy_rounds as rounds, screening as s

FEMALE, MALE, BREAST = s.ZONES
GENITALS = (FEMALE, MALE)


def scores(**values):
    names = dict(female=FEMALE, male=MALE, breast=BREAST)
    return {**dict.fromkeys(s.FIELDS, 0.), **{names.get(k, k): v for k, v in values.items()}}


def rule(examples, prior=None):
    return dict(rounds.fit(examples, prior), model=rounds.Privacy.model)


def safe(values, count, **more):
    return [learned.Example(values, 'keep', **more) for _ in range(count)]


def hide(values, count=1, **more):
    return [learned.Example(values, 'hide', **more) for _ in range(count)]


def held(values, saved):
    return s.classify(values, s.limits(saved)) == 'hold'


class SafeSide(unittest.TestCase):
    """The limits for exposed genitals. Nothing about swimwear and nothing about the scene may loosen them."""

    def test_no_answer_loosens_them(self):
        for zone, reason in ((FEMALE, 'female'), (MALE, 'male')):
            for score in (.26, .30, .45, .60, .69, .95):
                values = scores(**{zone: score}, context=.5)
                for why in (None, reason):
                    saved = rule(safe(values, 300, reason=why))
                    self.assertEqual(s.limits(saved)[zone], s.START[zone])
                    self.assertTrue(held(values, saved))

    def test_swimwear_answers_loosen_other_limits_only(self):
        beach = [scores(breast=.45, context=.52), scores(breast=.62, context=.54), scores(context=.50),
                 scores(breast=.45, female=.24, male=.24, context=.5), scores(breast=.45, female=.33, context=.5)]
        saved = rule([e for values in beach for e in safe(values, 40)] + hide(scores(context=.7), 9))
        limits = s.limits(saved)
        self.assertGreater(limits[BREAST], s.START[BREAST])
        self.assertGreater(limits['context'], s.START['context'])
        for zone in GENITALS:
            self.assertEqual(limits[zone], s.START[zone])
            self.assertTrue(held(scores(**{zone: s.START[zone]}), saved))

    def test_the_scene_limit_never_cancels_a_zone(self):
        saved = rule(safe(scores(context=.54), 50) + hide(scores(context=.9), 20))
        self.assertGreater(s.limits(saved)['context'], s.START['context'])
        for zone in s.ZONES:
            for context in (0., .30, .54):
                self.assertTrue(held(scores(**{zone: .26}, context=context), saved))

    def test_the_starting_value_holds_under_every_rule_that_can_be_saved(self):
        many = safe(scores(female=.99), 500) + safe(scores(male=.99), 500) + safe(scores(context=.99), 500)
        rules = [rule(many), rule(many, rule(many)), {}]
        # Rules of an earlier version could go up to .70. They go back to the starting value when they are read.
        for level, cap in itertools.product((.25, .5, .7), (.25, .5, .7)):
            if level <= cap:
                rules.append(dict(thresholds=dict.fromkeys(s.ZONES, level), ceilings=dict.fromkeys(s.ZONES, cap),
                                  ruleVersion=s.RULE_VERSION, misses=0, model=rounds.Privacy.model))
        for saved in rules:
            self.assertIsNotNone(rounds.Privacy.read_rule(json.dumps(saved)))
            for zone in GENITALS:
                self.assertLessEqual(s.limits(saved)[zone], s.START[zone])
                self.assertTrue(held(scores(**{zone: s.START[zone]}), saved))

    def test_answers_make_them_stricter_for_good(self):
        values = scores(female=.22)
        self.assertFalse(held(values, rule(safe(values, 9))))
        strict = rule(hide(values) + safe(values, 200))
        self.assertTrue(held(values, strict))
        self.assertTrue(held(values, rounds.fit(safe(values, 200), strict, lost=0)))

    def test_any_mix_of_answers_gives_a_valid_rule_inside_the_bounds(self):
        chance = random.Random(7)
        for _ in range(300):
            prior = {}
            for _ in range(3):
                examples = [learned.Example({k: round(chance.random(), 3) for k in s.FIELDS}, chance.choice(['keep', 'hide', 'keep']),
                                            chance.choice([None, None, *learned.LABELS]), order=n)
                            for n in range(chance.choice([0, 5, 80]))]
                prior = dict(rounds.fit(examples, prior, lost=chance.choice([None, 3]), gone=chance.random() < .5),
                             model=rounds.Privacy.model)
                limits = s.limits(prior)
                self.assertIsNotNone(rounds.Privacy.read_rule(json.dumps(prior)), prior)
                for zone in GENITALS:
                    self.assertLessEqual(limits[zone], s.START[zone])
                self.assertLessEqual(limits[BREAST], s.TOP[BREAST])
                self.assertTrue(s.SCENE_RANGE[0] <= limits['context'] <= s.SCENE_RANGE[1])


class SecondSign(unittest.TestCase):
    """With all tables a weak sign needs bare skin as a second one. Answers move this only where they should."""

    def photo(self, **values):
        return dict(scores(**values), outdoor=.9, scene_v3=0., bare=values.get('bare', 0.), bare_small=0.)

    def test_safe_answers_free_swimwear_and_never_a_photo_with_both_signs(self):
        saved = rule(safe(self.photo(breast=.60), 40))
        self.assertEqual(s.limits(saved)[BREAST], .65)
        self.assertFalse(held(self.photo(breast=.60), saved))
        for breast in (.25, .40, .60):
            self.assertTrue(held(self.photo(breast=breast, bare=.30), saved))

    def test_safe_answers_about_both_signs_say_nothing_about_the_limit(self):
        saved = rule(safe(self.photo(breast=.60, bare=.40), 40))
        self.assertEqual(s.limits(saved)[BREAST], s.START[BREAST])

    def test_a_hide_holds_similar_photos_without_the_second_sign(self):
        for zone in ('female', 'male', 'breast'):
            mine, weaker = self.photo(**{zone: .32}), self.photo(**{zone: .27})
            self.assertFalse(held(mine, rule([])))
            saved = rule(hide(mine))
            self.assertTrue(held(mine, saved), zone)
            self.assertFalse(held(weaker, saved), zone)

    def test_videos_and_albums_without_the_table_keep_the_plain_limits(self):
        for zone in ('female', 'male', 'breast'):
            values = {k: v for k, v in self.photo(**{zone: .25}).items() if k not in ('bare', 'bare_small')}
            self.assertTrue(held(values, rule([])), zone)


class Learning(unittest.TestCase):
    def test_one_click_opens_nothing(self):
        for values in (scores(breast=.45), scores(context=.45)):
            self.assertTrue(held(values, rule(safe(values, 1))))
            # One click on many photos is one decision, however many photos it had.
            self.assertTrue(held(values, rule(hide(scores(context=.8), 9) + safe(values, 300, click='one'))))
        odd = safe(scores(breast=.27), 60) + safe(scores(breast=.66), s.SAFE_ANSWERS-1)
        self.assertEqual(s.limits(rule(odd))[BREAST], .30)

    def test_safe_answers_loosen_the_breast_limit(self):
        values = scores(breast=.42)
        saved = rule(safe(values, s.SAFE_ANSWERS))
        self.assertEqual(s.limits(saved)[BREAST], .45)
        self.assertFalse(held(values, saved))
        self.assertTrue(held(scores(breast=.45), saved))

    def test_a_hide_works_at_once_and_many_newer_answers_correct_it(self):
        values = scores(breast=.42)
        before = safe(values, 50)
        self.assertTrue(held(values, rule(before + hide(values))))
        self.assertTrue(held(values, rule(before + hide(values) + safe(values, s.OUTWEIGH-1))))
        self.assertFalse(held(values, rule(before + hide(values) + safe(values, s.OUTWEIGH))))
        # Answers about weaker photos say nothing about this one.
        self.assertTrue(held(values, rule(before + hide(values) + safe(scores(breast=.36), 80))))

    def test_the_guard_of_a_lost_photo_stays_until_it_is_outweighed(self):
        values = scores(breast=.42)
        first = rule(safe(values, 9) + hide(values))
        self.assertEqual(first['ceilings'][BREAST], .40)
        lost = rounds.fit(safe(values, 9), first, lost=20)
        self.assertTrue(held(values, lost))
        newer = [learned.Example(values, 'keep', order=30+n) for n in range(s.OUTWEIGH)]
        self.assertFalse(held(values, rounds.fit(newer, first, lost=20)))

    def test_the_scene_needs_both_sides_and_stays_in_its_range(self):
        beach, private = scores(context=.46), scores(context=.80)
        self.assertEqual(s.limits(rule(safe(beach, 500)))['context'], s.START['context'])
        self.assertEqual(s.limits(rule(hide(private, 500)))['context'], s.START['context'])
        for ok, no, result in ((s.SCENE_SAFE-1, 50, .40), (50, s.SCENE_HIDE-1, .40), (s.SCENE_SAFE, s.SCENE_HIDE, .50)):
            self.assertEqual(s.limits(rule(safe(beach, ok) + hide(private, no)))['context'], result)
        self.assertEqual(s.limits(rule(safe(scores(context=.93), 500) + hide(private, 9)))['context'], s.SCENE_RANGE[1])
        # A private photo below the start makes it stricter.
        strict = rule(safe(beach, 50) + hide(scores(context=.37), s.SCENE_HIDE))
        self.assertEqual(s.limits(strict)['context'], .35)
        self.assertEqual(s.limits(rule(safe(beach, 50) + hide(scores(context=.05), 50)))['context'], .40)

    def test_a_hidden_scene_stops_the_rise_below_it(self):
        beach = safe(scores(context=.53), 30)
        sides = hide(scores(context=.8), 9)
        self.assertEqual(s.limits(rule(sides + beach))['context'], .55)
        self.assertEqual(s.limits(rule(sides + beach + hide(scores(context=.47))))['context'], .45)
        self.assertEqual(s.limits(rule(sides + beach + hide(scores(context=.47)) + beach))['context'], .55)

    def test_a_photo_held_for_a_zone_says_nothing_about_the_scene(self):
        examples = safe(scores(female=.3, context=.5), 50) + hide(scores(context=.8), 9)
        self.assertEqual(s.limits(rule(examples))['context'], .40)

    def test_rules_of_the_last_version_keep_what_they_learned(self):
        old = dict(thresholds={FEMALE: .60, MALE: .25, BREAST: .60}, ceilings=dict.fromkeys(s.ZONES, .70),
                   ruleVersion=s.RULE_VERSION, misses=0, model=rounds.Privacy.model)
        once = rule([], old)
        twice = rule(safe(scores(breast=.3), 9), once)
        for saved in (old, once, twice):
            self.assertEqual(s.limits(saved)[BREAST], .60)
            self.assertEqual(s.limits(saved)[FEMALE], s.START[FEMALE])
        self.assertTrue(held(scores(breast=.55), rule(hide(scores(breast=.52)), twice)))

    def test_the_saved_rule_holds_steps_and_no_scores(self):
        saved = rule(safe(scores(breast=.4231, context=.4567), 40) + hide(scores(context=.8123), 9))
        self.assertIsNotNone(rounds.Privacy.read_rule(json.dumps(saved)))
        for score in ('4231', '4567', '8123'):
            self.assertNotIn(score, json.dumps(saved))
        for bad in (dict(context=.8), dict(context=.41), dict(context='x'), dict(contextCeiling=2), dict(inherited={})):
            self.assertIsNone(rounds.Privacy.read_rule(json.dumps(dict(saved, **bad))))


if __name__ == '__main__':
    unittest.main()
