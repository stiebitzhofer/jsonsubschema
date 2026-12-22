'''
Tests of the reasons why a schema is not a subschema.
'''

import unittest

from jsonsubschema import explainSubschema
from jsonsubschema.exceptions import UnsupportedKeyword

DRAFT_2019 = "https://json-schema.org/draft/2019-09/schema"

BASE = {
    "$schema": DRAFT_2019,
    "$ref": "#/$defs/parcel",
    "$defs": {
        "parcel": {
            "type": "object",
            "required": ["id", "weight"],
            "properties": {
                "id": {"type": "string", "pattern": "^[A-Z]"},
                "weight": {"type": "number", "exclusiveMinimum": 0},
                "size": {"enum": ["small", "large"]},
                "sent": {"type": "string", "format": "date"},
                "labels": {"type": "array", "maxItems": 3,
                           "items": {"$ref": "#/$defs/label"}},
            },
            "additionalProperties": False,
        },
        "label": {"type": "string", "maxLength": 9},
    },
}


def parcel(remove=(), required=("id", "weight"), closed=True, **properties):
    ret = {"id": {"type": "string", "pattern": "^[A-Z]"},
           "weight": {"type": "number", "minimum": 10}, **properties}
    for i in remove:
        del ret[i]
    return {"$schema": DRAFT_2019, "type": "object",
            "required": list(required), "properties": ret,
            **({"additionalProperties": False} if closed else {})}


class TestExplain(unittest.TestCase):

    def check(self, s1, s2, *expected):
        reasons = explainSubschema(s1, s2)
        self.assertEqual(
            [(i["field"], i["path"], i["basePath"], i["rule"])
             for i in reasons], list(expected))
        return reasons

    def check_parcel(self, s, field, path, base_path, message):
        rule = base_path.split("/")[-1]
        reasons = self.check(
            s, BASE, (field, path, "/$defs/" + base_path, rule))
        self.assertEqual(reasons[0]["message"], message)

    def test_subschema(self):
        self.assertEqual(explainSubschema(parcel(), BASE), [])
        self.assertEqual(explainSubschema(BASE, BASE), [])

    def test_unknown_field(self):
        self.check_parcel(
            parcel(colour={"type": "string"}), "/colour", "/properties/colour",
            "parcel/additionalProperties", 'The field "colour" is not allowed.')

    def test_type(self):
        self.check_parcel(
            parcel(weight={"type": "string"}), "/weight", "/properties/weight",
            "parcel/properties/weight/type",
            'The type must be number, but is "string".')

    def test_enum(self):
        self.check_parcel(
            parcel(size={"enum": ["small", "Large"]}),
            "/size", "/properties/size", "parcel/properties/size/enum",
            'Not allowed: "Large". Allowed: "small", "large".')

    def test_limit(self):
        for limit, actual in (({"minimum": 0}, "minimum is 0"),
                              ({"maximum": 9}, "there is no lower limit")):
            with self.subTest(limit):
                self.check_parcel(
                    parcel(weight={"type": "number", **limit}),
                    "/weight", "/properties/weight",
                    "parcel/properties/weight/exclusiveMinimum",
                    "The lower limit must be at least as strict as "
                    f"exclusiveMinimum 0, but {actual}.")

    def test_pattern(self):
        self.check_parcel(
            parcel(id={"type": "string"}), "/id", "/properties/id",
            "parcel/properties/id/pattern",
            'pattern "^[A-Z]" is not guaranteed.')

    def test_format(self):
        self.check_parcel(
            parcel(sent={"type": "string"}), "/sent", "/properties/sent",
            "parcel/properties/sent/format",
            'format "date" is not guaranteed.')

    def test_required(self):
        self.check_parcel(
            parcel(required=["id"]), "/weight", "", "parcel/required",
            'The field "weight" must be required.')

    def test_open(self):
        self.check_parcel(
            parcel(closed=False), "", "", "parcel/additionalProperties",
            "Other fields must not be allowed.")

    def test_items(self):
        labels = {"type": "array", "maxItems": 4, "items": [
            {"type": "string", "maxLength": 9}, {"type": "string"}]}
        self.check(
            parcel(labels=labels), BASE,
            ("/labels", "/properties/labels",
             "/$defs/parcel/properties/labels/maxItems", "maxItems"),
            ("/labels/1", "/properties/labels/items/1",
             "/$defs/label/maxLength", "maxLength"),
            ("/labels/*", "/properties/labels",
             "/$defs/parcel/properties/labels/items", "items"))

    def test_local_reference(self):
        s = parcel(size={"$ref": "#/$defs/any~1size"})
        s["$defs"] = {"any/size": {"type": "string"}}
        self.check(s, BASE, ("/size", "/$defs/any~1size",
                             "/$defs/parcel/properties/size/enum", "enum"))

    def test_several(self):
        self.check(
            parcel(id={}, size={"const": 1}), BASE,
            ("/id", "/properties/id",
             "/$defs/parcel/properties/id/type", "type"),
            ("/id", "/properties/id",
             "/$defs/parcel/properties/id/pattern", "pattern"),
            ("/size", "/properties/size",
             "/$defs/parcel/properties/size/enum", "enum"))

    def test_restricted_elsewhere(self):
        s = parcel(weight={"type": "number"})
        s["allOf"] = [{"properties": {"weight": {"minimum": 1}}}]
        self.assertEqual(explainSubschema(s, BASE), [])
        s["allOf"] = [{"properties": {"weight": {"minimum": -1}}}]
        self.check(s, BASE, (
            "/weight", "/properties/weight",
            "/$defs/parcel/properties/weight/exclusiveMinimum",
            "exclusiveMinimum"))

    def test_alternatives(self):
        def result(kind, value):
            return {"type": "object", "required": ["kind", "value"],
                    "properties": {"kind": {"enum": [kind]},
                                   "value": {"type": value}},
                    "additionalProperties": False}
        s = {"oneOf": [result("number", "number"), result("flag", "boolean")]}
        self.assertEqual(explainSubschema(result("flag", "boolean"), s), [])
        reason, = self.check(result("number", "boolean"), s,
                             ("", "", "/oneOf", "oneOf"))
        cause, = reason["causes"]
        self.assertEqual(cause["field"], "/value")

    def test_overlapping_alternatives(self):
        s = {"oneOf": [{"type": "integer", "minimum": 0},
                       {"type": "integer", "maximum": 0}]}
        reason, = self.check({"type": "integer"}, s,
                             ("", "", "/oneOf", "oneOf"))
        self.assertIn("more than one", reason["message"])

    def test_condition(self):
        s = {"$schema": DRAFT_2019, "type": "object",
             "required": ["size", "price"],
             "properties": {"size": {"type": "number"},
                            "price": {"type": "number"}}}
        base = {**s, "if": {"properties": {"size": {"minimum": 10}}},
                "then": {"properties": {"price": {"minimum": 7}}},
                "else": {"properties": {"price": {"maximum": 9}}}}
        self.assertEqual(explainSubschema(base, base), [])
        self.check(s, base,
                   ("/price", "/properties/price",
                    "/then/properties/price/minimum", "minimum"),
                   ("/price", "/properties/price",
                    "/else/properties/price/maximum", "maximum"))

    def test_false(self):
        self.check({"$schema": DRAFT_2019, "properties": {"a": {"type": "null"}}},
                   {"$schema": DRAFT_2019, "properties": {"a": False}},
                   ("/a", "/properties/a", "/properties/a", "false"))

    def test_dependent(self):
        self.check({"type": "object"},
                   {"$schema": DRAFT_2019, "dependentRequired": {"a": ["b"]}},
                   ("/b", "", "/dependentRequired/a", "dependentRequired"))

    def test_partly_unsupported(self):
        unsupported = {
            "$schema": DRAFT_2019, "propertyNames": {"format": "date"}}
        with self.assertRaises(UnsupportedKeyword):
            explainSubschema({"type": "object"}, unsupported)
        # Another keyword is certainly not satisfied.
        self.check({"type": "object"}, {**unsupported, "required": ["a"]},
                   ("/a", "", "/required", "required"))

    def test_property_names(self):
        s = {"type": "object", "propertyNames": {"maxLength": 3}}
        self.check({"type": "object", "properties": {"size": {}, "id": {}}}, s,
                   ("/size", "/properties/size", "/propertyNames",
                    "propertyNames"),
                   ("", "", "/propertyNames", "propertyNames"))

    def test_unevaluated_properties(self):
        s = {"$schema": DRAFT_2019, "$ref": "#/$defs/base",
             "properties": {"b": {}}, "unevaluatedProperties": False,
             "$defs": {"base": {"type": "object", "properties": {"a": {}}}}}
        reasons = self.check(
            {"type": "object", "additionalProperties": False,
             "properties": {"a": {}, "b": {}, "c": {}}}, s,
            ("/c", "/properties/c", "/unevaluatedProperties",
             "unevaluatedProperties"))
        self.assertEqual(
            reasons[0]["message"], 'The field "c" is not allowed.')

    def test_unevaluated_items(self):
        s = {"$schema": DRAFT_2019, "type": "array",
             "allOf": [{"items": [{}]}], "unevaluatedItems": False}
        reasons = self.check({"type": "array"}, s, (
            "", "", "/unevaluatedItems", "unevaluatedItems"))
        self.assertEqual(
            reasons[0]["message"], "Other items must not be allowed.")

    def test_contains(self):
        s = {"$schema": DRAFT_2019, "contains": {"type": "integer"},
             "minContains": 2, "maxContains": 3}
        reasons = self.check(
            {"type": "array"}, s, ("", "", "/minContains", "minContains"),
            ("", "", "/maxContains", "maxContains"))
        self.assertEqual(reasons[0]["message"], "At least 2 of the items must "
                         'comply with {"type": "integer"}.')
        self.check({"type": "array", "maxItems": 3}, s,
                   ("", "", "/minContains", "minContains"))
        self.check({"type": "array"}, {"contains": {"type": "integer"}},
                   ("", "", "/contains", "contains"))

    def test_long_pattern(self):
        label = "[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
        s = {"type": "string",
             "pattern": rf"^[a-z0-9.!#$%&'*+/=?^_`{{|}}~-]+@{label}(?:\.{label})*$"}
        self.check({"type": "string"}, s, ("", "", "/pattern", "pattern"))
