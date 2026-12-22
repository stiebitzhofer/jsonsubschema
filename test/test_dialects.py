'''
Tests of keywords that have been introduced after Draft 4.
'''

import unittest

import jsonschema

from jsonsubschema import isEquivalent, isSubschema
from jsonsubschema.exceptions import (UnsupportedDraft, UnsupportedKeyword,
                                      UnsupportedRecursiveRef)

DRAFT_4 = "http://json-schema.org/draft-04/schema#"
DRAFT_6 = "http://json-schema.org/draft-06/schema#"
DRAFT_7 = "http://json-schema.org/draft-07/schema#"
DRAFT_2019 = "https://json-schema.org/draft/2019-09/schema"
DRAFT_2020 = "https://json-schema.org/draft/2020-12/schema"


def declare(draft, **schema):
    return {"$schema": draft, **schema}


class TestReferences(unittest.TestCase):

    def with_sibling(self, draft):
        return declare(draft, definitions={"a": {"type": "integer"}},
                       properties={"x": {"$ref": "#/definitions/a", "minimum": 5}})

    def test_siblings(self):
        expected = {"properties": {"x": {"type": "integer", "minimum": 5}}}
        self.assertTrue(isEquivalent(self.with_sibling(DRAFT_2019), expected))

    def test_ignored_siblings(self):
        expected = {"properties": {"x": {"type": "integer"}}}
        self.assertTrue(isEquivalent(self.with_sibling(DRAFT_4), expected))
        self.assertTrue(isEquivalent(self.with_sibling(DRAFT_7), expected))

    def test_defs(self):
        s = declare(DRAFT_2019, **{"$ref": "#/$defs/a"},
                    **{"$defs": {"a": {"type": "string"}, "unused": {"contains": {}}}})
        self.assertTrue(isEquivalent(s, {"type": "string"}))

    def test_root(self):
        s = {"$ref": "#/definitions/a", "minProperties": 1, "definitions": {
            "a": {"type": "object", "properties": {"x": {"$ref": "#/definitions/b"}}},
            "b": {"type": "string"}}}
        expected = {"type": "object", "properties": {"x": {"type": "string"}}}
        self.assertTrue(isEquivalent(declare(DRAFT_7, **s), expected))
        self.assertTrue(isEquivalent(s, expected))
        self.assertTrue(isEquivalent(
            declare(DRAFT_2019, **s), {**expected, "minProperties": 1}))

    def test_within_embedded_document(self):
        for draft, key, name in ((DRAFT_4, "id", "definitions"),
                                 (DRAFT_7, "$id", "definitions"),
                                 (DRAFT_2019, "$id", "$defs")):
            ref = {"$ref": f"#/{name}/a~1b%20c"}
            s = declare(draft, **{
                key: "https://example.com/root.json", "type": "object",
                "properties": {
                    # The ids are not keywords here.
                    "$id": ref, "id": ref,
                    "x": {key: "x.json", "type": "array", "items": ref,
                          name: {"a/b c": {"type": "number"}}},
                    # This is only another name.
                    "y": {key: "root.json", "allOf": [ref]}},
                name: {"a/b c": {"type": "string"}}})
            string = {"type": "string"}
            with self.subTest(draft):
                self.assertTrue(isEquivalent(s, {
                    "type": "object", "properties": {
                        "$id": string, "id": string, "y": string,
                        "x": {"type": "array", "items": {"type": "number"}},
                    }}))

    def test_recursive(self):
        s = declare(DRAFT_2019, properties={"x": {"$ref": "#"}})
        with self.assertRaises(UnsupportedRecursiveRef):
            isSubschema(s, {})


class TestConditions(unittest.TestCase):

    s = declare(DRAFT_2019, **{"type": "integer", "if": {"minimum": 10},
                               "then": {"multipleOf": 5}, "else": {"maximum": 3}})

    def test_equivalent(self):
        self.assertTrue(isEquivalent(self.s, {"type": "integer", "anyOf": [
            {"minimum": 10, "multipleOf": 5}, {"maximum": 3}]}))

    def test_only_one_branch(self):
        self.assertTrue(isSubschema({"enum": [10, 15]}, self.s))
        self.assertFalse(isSubschema({"enum": [10, 16]}, self.s))
        self.assertTrue(isSubschema({"enum": [-4, 3]}, self.s))
        self.assertFalse(isSubschema({"enum": [3, 4]}, self.s))

    def test_only_if(self):
        s = declare(DRAFT_7, **{"if": {"type": "string"}})
        self.assertTrue(isEquivalent(s, {}))

    def test_without_if(self):
        s = declare(DRAFT_7, **{"then": False, "else": False})
        self.assertTrue(isEquivalent(s, {}))

    def test_unknown_to_draft_6(self):
        s = declare(DRAFT_6, **{"if": {}, "then": False})
        self.assertTrue(isEquivalent(s, {}))

    def test_dependent_key(self):
        s = declare(DRAFT_2019, **{
            "type": "object", "required": ["kind"], "additionalProperties": False,
            "properties": {"kind": {"enum": ["a", "b", "other"]},
                           "custom": {"type": "string"}},
            "if": {"properties": {"custom": True}, "required": ["custom"]},
            "then": {"properties": {"kind": {"const": "other"}}}})

        def narrowed(kind, **custom):
            return {"type": "object", "required": ["kind"],
                    "properties": {"kind": {"enum": [kind]}, **custom},
                    "additionalProperties": False}
        custom = {"custom": {"type": "string"}}
        self.assertTrue(isEquivalent(s, s))
        self.assertTrue(isSubschema(narrowed("a"), s))
        self.assertTrue(isSubschema(narrowed("other", **custom), s))
        self.assertFalse(isSubschema(narrowed("a", **custom), s))

    def test_dependent_value(self):
        def at_least(value):
            return {"properties": {"size": {"minimum": value}},
                    "required": ["size"]}
        s = declare(DRAFT_2019, **{
            "type": "object",
            "properties": {"size": {"type": "number"},
                           "price": {"type": "number"}},
            "if": at_least(10), "then": {"properties": {"price": {"minimum": 7}}}})
        large = {"type": "object", "required": ["size"], "properties": {
            "size": {"type": "number", "minimum": 12},
            "price": {"type": "number", "minimum": 7}}}
        self.assertTrue(isSubschema(large, s))
        large["properties"]["price"]["minimum"] = 6
        self.assertFalse(isSubschema(large, s))


class TestKeywords(unittest.TestCase):

    def test_boolean_schemas(self):
        s = declare(DRAFT_6, type="object",
                    properties={"a": True, "b": False})
        self.assertTrue(isEquivalent(
            s, {"type": "object", "properties": {"b": {"not": {}}}}))
        self.assertFalse(isSubschema({"type": "object"}, s))

    def test_exclusive_bounds(self):
        s = declare(DRAFT_6, type="number",
                    exclusiveMinimum=1, exclusiveMaximum=2)
        self.assertTrue(isEquivalent(s, {
            "type": "number", "minimum": 1, "exclusiveMinimum": True,
            "maximum": 2, "exclusiveMaximum": True}))

    def test_inclusive_and_exclusive_bounds(self):
        s = declare(DRAFT_6, type="integer", minimum=5, exclusiveMinimum=2)
        self.assertTrue(isEquivalent(s, {"type": "integer", "minimum": 5}))
        s = declare(DRAFT_6, type="integer", minimum=5, exclusiveMinimum=5)
        self.assertTrue(isEquivalent(s, {"type": "integer", "minimum": 6}))

    def test_open_ended_bounds(self):
        for kind in ("number", "integer"):
            positive = declare(DRAFT_2019, type=kind, exclusiveMinimum=0)
            for limit, expected in ((10, True), (0, False)):
                with self.subTest(type=kind, limit=limit):
                    self.assertIs(isSubschema(
                        {"type": kind, "minimum": limit}, positive), expected)

    def test_validated_by_declared_draft(self):
        with self.assertRaises(jsonschema.SchemaError):
            isSubschema(declare(DRAFT_4, exclusiveMinimum=1), {})
        with self.assertRaises(jsonschema.SchemaError):
            isSubschema(declare(DRAFT_6, minimum=1, exclusiveMinimum=True), {})

    def test_empty_enum_and_required(self):
        self.assertTrue(isSubschema(
            declare(DRAFT_2019, enum=[]), {"type": "string"}))
        self.assertTrue(isEquivalent(declare(DRAFT_6, required=[]), {}))

    def test_dependent(self):
        s = declare(DRAFT_2019, dependentRequired={"a": ["b"]},
                    dependentSchemas={"a": {"required": ["c"]}})
        self.assertTrue(isEquivalent(
            s, {"dependencies": {"a": ["b", "c"]}}))

    def test_replaced_dependencies(self):
        s = {"dependencies": {"a": ["b"]}}
        self.assertTrue(isSubschema(declare(DRAFT_7, **s), s))
        self.assertFalse(isSubschema(declare(DRAFT_2019, **s), s))

    def test_unsupported_draft(self):
        with self.assertRaises(UnsupportedDraft):
            isSubschema({}, declare(DRAFT_2020))

    def test_later_keywords(self):
        # Unknown keywords are ignored.
        s = declare(DRAFT_2019, prefixItems=[{"type": "string"}])
        self.assertTrue(isEquivalent(s, {}))

    def test_unsupported(self):
        for schema in (declare(DRAFT_6, propertyNames={"format": "date"}),
                       declare(DRAFT_2019, contains={"type": "string"},
                               unevaluatedItems=False),
                       declare(DRAFT_2019, **{"$recursiveRef": "#"}),
                       {"prefixItems": [{"type": "string"}]}):
            with self.subTest(schema):
                with self.assertRaises(UnsupportedKeyword):
                    isSubschema({}, schema)

    def test_unknown_to_declared_draft(self):
        for draft, schema in (
                (DRAFT_4, {"contains": {"type": "string"}}),
                (DRAFT_4, {"propertyNames": {"maxLength": 3}}),
                (DRAFT_7, {"unevaluatedProperties": False}),
                (DRAFT_7, {"unevaluatedItems": False})):
            with self.subTest(schema):
                self.assertTrue(isEquivalent(declare(draft, **schema), {}))
        s = declare(DRAFT_7, contains={"type": "null"}, minContains=2,
                    maxContains=3)
        self.assertTrue(isEquivalent(s, {"contains": {"type": "null"}}))

    def test_annotations(self):
        s = declare(DRAFT_2019, type="string",
                    examples=["2031-01-01"], **{"$comment": "a"})
        self.assertTrue(isEquivalent(s, {"type": "string"}))
