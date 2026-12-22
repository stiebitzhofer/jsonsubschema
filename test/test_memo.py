'''
Tests of remembering results during a call.
'''

import threading
import unittest

from jsonsubschema import isSubschema, meetSchemas
from jsonsubschema._checkers import JSONTypeInteger, JSONTypeNumber
from jsonsubschema._memo import with_memo


class TestMemo(unittest.TestCase):

    def test_equal_schemas_are_identical(self):
        @with_memo
        def create():
            return [JSONTypeNumber({"minimum": i}) for i in (1, 1, 1.0, 2)] \
                + [JSONTypeInteger({"minimum": 1})]
        first, same, *others = create()
        self.assertIs(first, same)
        for i in others:
            self.assertIsNot(first, i)
        self.assertIsNot(first, create()[0])

    def test_results_may_be_modified(self):
        s1, s2 = {"properties": {"a": {"type": "string"}}}, {"required": ["a"]}
        first = meetSchemas({"type": "object", **s1}, s2)
        first["properties"]["a"]["type"] = "null"
        second = meetSchemas({"type": "object", **s1}, s2)
        self.assertEqual(second["properties"]["a"], {"type": "string"})

    def test_similar_values(self):
        self.assertFalse(isSubschema({"enum": [1]}, {"enum": [True]}))
        self.assertFalse(isSubschema({"enum": [0, False]}, {"enum": [0]}))
        self.assertTrue(isSubschema({"enum": [1.0]}, {"enum": [1]}))

    def test_threads(self):
        results = []

        def check(limit):
            for i in range(20):
                results.append(isSubschema(
                    {"type": "integer", "minimum": i},
                    {"type": "integer", "minimum": limit}) is (i >= limit))
        threads = [threading.Thread(target=check, args=(i,)) for i in range(8)]
        for i in threads:
            i.start()
        for i in threads:
            i.join()
        self.assertEqual(results, [True] * 160)

    def test_many_conditions(self):
        def at(name, **limits):
            return {"required": [name], "properties": {name: limits}}
        rows = {"type": "array", "items": [
            {"type": "object", "additionalProperties": False,
             "properties": {"name": {"enum": [f"row {i}"]},
                            "value": {"type": "number"}}} for i in range(12)]}
        s = {"$schema": "https://json-schema.org/draft/2019-09/schema",
             "type": "object", "required": ["size"],
             "properties": {"size": {"type": "number"}, "rows": rows},
             "allOf": [{"if": at("size", minimum=i, exclusiveMaximum=i + 1),
                        "then": {"properties": {"price": {"minimum": i}}}}
                       for i in range(10)]}
        self.assertTrue(isSubschema(s, {"type": "object", "properties": {
            "rows": {"type": "array"}}}))
        self.assertFalse(isSubschema(s, {"properties": {"rows": {"maxItems": 9}}}))
