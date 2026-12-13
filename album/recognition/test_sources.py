import unittest

try:
    from .sources import attribute, assign_inside, anchors
except ModuleNotFoundError as e:
    if e.name != 'numpy':
        raise
    raise unittest.SkipTest("optional recognition dependencies")


class SourceTests(unittest.TestCase):
    def setUp(self):
        self.f = dict(x=.4, y=.45, size=.2, usable=True, strong=True)
        self.h = dict(self.f, photo="p", person="a")
        self.answer = dict(self.h, person="b", at="2020", kind="is")

    def get(self, *, hints=(), answers=(), faces=None):
        return attribute({"p": {"names": ["a"]}}, {"p": faces or [self.f]},
                         {"a": "member", "b": "member", "c": "ignore"}, hints, answers)

    def test_priority_and_negative(self):
        self.assertEqual(self.get()[0]["p", 0], ("a", "single"))
        self.assertEqual(self.get(hints=[self.h])[0]["p", 0], ("a", "position"))
        a = self.answer
        self.assertEqual(self.get(hints=[self.h], answers=[a])[0]["p", 0], ("b", "parent"))
        for kind in ("is_not", "nobody"):
            event = dict(a, at="2021", kind=kind)
            self.assertEqual(self.get(hints=[self.h], answers=[event, a]), ({}, {("p", 0)}))
        self.assertFalse(self.get(answers=[dict(a, person="c")])[0])
        self.assertFalse(self.get(hints=[self.h], faces=[self.f, self.f])[0])
        self.assertFalse(self.get(hints=[dict(self.h, x=.9)])[0])

    def test_one_to_one_inside_and_outlier(self):
        scores = {0: {"a": .9, "b": .5}, 1: {"b": .88}, 2: {"a": .2}}
        self.assertEqual(assign_inside(["a", "b"], scores, .5, .1),
                         {0: ("a", "inside"), 1: ("b", "inside")})
        scores[2] = {"a": .88}
        self.assertNotIn(0, assign_inside(["a", "b"], scores, .5, .1))
        faces = {k: dict(self.f, vector=[1., 0.] if k < 4 else [0., 1.]) for k in range(5)}
        self.assertEqual(set(anchors({k: ("a", "single") for k in faces}, faces)), set(range(4)))
