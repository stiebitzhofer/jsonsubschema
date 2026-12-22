'''
Tests of unevaluatedProperties and unevaluatedItems.
'''

import unittest

from jsonsubschema import isEquivalent, isSubschema
from jsonsubschema.exceptions import UnsupportedKeyword

DRAFT_2019 = "https://json-schema.org/draft/2019-09/schema"


def has(*names, **more):
    return {"properties": {i: {} for i in names}, **more}


def closed(*names, value=False, **more):
    return {"$schema": DRAFT_2019, "type": "object", **has(*names),
            "unevaluatedProperties": value, **more}


def only(*names, **more):
    return {"type": "object", **has(*names), "additionalProperties": False,
            **more}


class TestUnevaluatedProperties(unittest.TestCase):

    def check(self, s1, s2):
        with self.subTest(s1=s1, s2=s2):
            self.assertTrue(isEquivalent(s1, s2))

    def test_alone(self):
        self.check(closed("a"), only("a"))
        self.check(closed("a", value={"type": "null"}),
                   {**only("a"), "additionalProperties": {"type": "null"}})
        self.check(closed("a", patternProperties={"^x": {}}),
                   only("a", patternProperties={"^x": {}}))

    def test_unrestricted(self):
        for value in (True, {}):
            self.check(closed(value=value), {"type": "object"})
        self.check(closed(additionalProperties={}), {"type": "object"})

    def test_all_of(self):
        self.check(closed("a", allOf=[has("b"), has("c")]),
                   only("a", "b", "c"))
        # A nested one evaluates everything.
        self.check(closed(allOf=[{"unevaluatedProperties": {"type": "null"}}]),
                   {"type": "object", "additionalProperties": {"type": "null"}})

    def test_reference(self):
        definitions = {"x": has("b")}
        self.check(closed("a", **{"$defs": definitions, "$ref": "#/$defs/x"}),
                   only("a", "b"))
        self.check(
            {"properties": {"p": closed("a", **{"$ref": "#/$defs/x"})},
             "$schema": DRAFT_2019, "$defs": definitions},
            {"properties": {"p": only("a", "b")}})

    def test_any_of(self):
        # b is only evaluated if it is an integer.
        s = closed("a", anyOf=[
            {"properties": {"b": {"type": "integer"}}, "required": ["b"]},
            has("c", required=["c"])])
        self.assertTrue(isSubschema(s, only("a", "b", "c")))
        self.assertTrue(isSubschema(only("c", "a", required=["c"]), s))
        self.assertFalse(isSubschema(only("c", "b", required=["c"]), s))
        self.assertTrue(isSubschema(
            {**only("c", required=["b", "c"]),
             "properties": {"b": {"type": "integer"}, "c": {}}}, s))

    def test_not(self):
        # What a negated schema evaluates does not matter.
        s = closed("a", **{"not": has("b", required=["b", "a"])})
        self.check(s, only("a"))

    def test_if(self):
        s = closed("kind", **{
            "if": {"properties": {"kind": {"const": 1}}, "required": ["kind"]},
            "then": has("a"), "else": has("b")})
        self.assertTrue(isSubschema(s, only("kind", "a", "b")))
        self.assertTrue(isSubschema(
            {**only(required=["kind"]),
             "properties": {"kind": {"const": 1}, "a": {}}}, s))
        self.assertFalse(isSubschema(
            {**only(required=["kind"]),
             "properties": {"kind": {"const": 1}, "b": {}}}, s))

    def test_dependent(self):
        s = closed("a", dependentSchemas={"a": has("b")})
        self.assertTrue(isSubschema(only("a", "b", required=["a"]), s))
        self.assertFalse(isSubschema(only("a", "b"), s))

    def test_too_many_combinations(self):
        s = closed(allOf=[
            {"anyOf": [has(f"a{i}", required=[f"b{i}"]), {}]}
            for i in range(8)])
        with self.assertRaises(UnsupportedKeyword):
            isSubschema({}, s)


class TestUnevaluatedItems(unittest.TestCase):

    def check(self, s1, s2):
        with self.subTest(s1=s1, s2=s2):
            self.assertTrue(isEquivalent(
                {"$schema": DRAFT_2019, "type": "array", **s1},
                {"type": "array", **s2}))

    def test_items(self):
        string = {"type": "string"}
        self.check({"unevaluatedItems": string}, {"items": string})
        self.check({"items": string, "unevaluatedItems": False},
                   {"items": string})
        self.check({"items": [{}, {}], "unevaluatedItems": string},
                   {"items": [{}, {}], "additionalItems": string})
        self.check({"items": [{}], "additionalItems": string,
                    "unevaluatedItems": False},
                   {"items": [{}], "additionalItems": string})

    def test_combinations(self):
        self.check({"allOf": [{"items": [{}, {}]}, {"items": [{}]}],
                    "unevaluatedItems": False}, {"maxItems": 2})
        self.check({"anyOf": [{"items": [{"type": "string"}]}, {}],
                    "unevaluatedItems": False},
                   {"items": {"type": "string"}, "maxItems": 1})


if __name__ == "__main__":
    unittest.main()
