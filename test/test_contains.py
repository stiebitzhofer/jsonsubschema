'''
Tests of contains, minContains, and maxContains.
'''

import unittest

from jsonsubschema import isEquivalent, isSubschema

DRAFT_2019 = "https://json-schema.org/draft/2019-09/schema"
INTEGER, STRING = {"type": "integer"}, {"type": "string"}


def array(schema=None, mn=None, mx=None, **more):
    limits = {"contains": schema, "minContains": mn, "maxContains": mx}
    return {"$schema": DRAFT_2019, "type": "array", **more,
            **{k: v for k, v in limits.items() if v is not None}}


class TestContains(unittest.TestCase):

    def check(self, s1, s2, expected=True):
        with self.subTest(s1=s1, s2=s2):
            self.assertEqual(isSubschema(s1, s2), expected)

    def test_schema(self):
        self.check(array(INTEGER), array({"type": "number"}))
        self.check(array({"type": "number"}), array(INTEGER), False)
        self.check(array(INTEGER), array(STRING), False)
        self.check(array(), array(INTEGER), False)

    def test_limits(self):
        self.check(array(INTEGER, 2, 3), array(INTEGER, 1, 4))
        self.check(array(INTEGER, 1, 3), array(INTEGER, 2, 3), False)
        self.check(array(INTEGER, 2, 4), array(INTEGER, 2, 3), False)
        # At most applies to supersets, unlike at least.
        self.check(array({"type": "number"}, 0, 2), array(INTEGER, 0, 2))
        self.check(array(INTEGER, 0, 2), array({"type": "number"}, 0, 2), False)

    def test_other_types(self):
        self.check(STRING, {"contains": INTEGER})
        self.check({}, {"contains": INTEGER}, False)

    def test_implied_by_items(self):
        self.check(array(items=INTEGER, minItems=1), array(INTEGER))
        self.check(array(items=INTEGER), array(INTEGER), False)
        self.check(array(items=[STRING, INTEGER], minItems=2), array(INTEGER))
        self.check(array(items=[STRING, INTEGER], minItems=1), array(INTEGER),
                   False)
        self.check(array(items=STRING), array(INTEGER, 0, 0))
        self.check(array(maxItems=2), array(INTEGER, 0, 2))
        # The item that has to exist is an integer, too.
        self.check(array({"minimum": 5}, items=INTEGER),
                   array({"type": "integer", "minimum": 5}))

    def test_implied_size(self):
        self.check(array(INTEGER, 3), array(minItems=3))
        self.check(array(INTEGER, 3), array(minItems=4), False)

    def test_equivalent(self):
        for s1, s2 in [
                (array(True, 2, 3), array(minItems=2, maxItems=3)),
                (array(INTEGER, 0), array()),
                (array(INTEGER, 0, 0), array(items={"not": INTEGER})),
                (array(False), {"not": {}}),
                (array(allOf=[array(INTEGER, 1, 5), array(INTEGER, 2, 7)]),
                 array(INTEGER, 2, 5))]:
            with self.subTest(s1=s1, s2=s2):
                self.assertTrue(isEquivalent(s1, s2))

    def test_uninhabited(self):
        for s in [array(INTEGER, 3, 2), array(INTEGER, 2, maxItems=1),
                  array(INTEGER, items=STRING),
                  array(INTEGER, 0, 1, items=INTEGER, minItems=2),
                  array(allOf=[array(INTEGER, 2),
                               array({"type": "number"}, 0, 1)])]:
            self.check(s, {"not": {}})

    def test_several(self):
        both = array(allOf=[array(INTEGER), array(STRING)])
        self.check(both, array(STRING))
        self.check(array(STRING), both, False)

    def test_negation(self):
        none = {"$schema": DRAFT_2019, "type": "array",
                "not": {"contains": INTEGER}}
        self.assertTrue(isEquivalent(none, array(items={"not": INTEGER})))
        self.assertTrue(isEquivalent(
            {"$schema": DRAFT_2019, "type": "array",
             "not": array(INTEGER, 2, 3)},
            {"$schema": DRAFT_2019,
             "anyOf": [array(INTEGER, 0, 1), array(INTEGER, 4)]}))

    def test_union(self):
        s = {"$schema": DRAFT_2019,
             "anyOf": [array(INTEGER, 0, 2), array(INTEGER, 3)]}
        self.check(array(), s)
        s["anyOf"][1] = array(INTEGER, 4)
        self.check(array(), s, False)

    def test_values(self):
        s = {"$schema": DRAFT_2019, "enum": [[1], ["a"], [1, 2]],
             "contains": INTEGER, "maxContains": 1}
        self.assertTrue(isEquivalent(s, {"enum": [[1]]}))


if __name__ == "__main__":
    unittest.main()
