'''
Created on May 30, 2019
@author: Andrew Habib
'''

import unittest

from jsonsubschema import isSubschema


class TestArraySubtype(unittest.TestCase):

    def test_identity(self):
        s1 = {"type": "array",
              "minItems": 5, "maxItems:": 10}
        s2 = s1
        self.assertTrue(isSubschema(s1, s2))

    def test_min_max(self):
        s1 = {"type": "array",
              "minItems": 5, "maxItems:": 10}
        s2 = {"type": "array",
              "minItems": 1, "maxItems:": 20}
        with self.subTest():
            self.assertTrue(isSubschema(s1, s2))
        with self.subTest():
            self.assertFalse(isSubschema(s2, s1))

    def test_unique(self):
        s1 = {"type": "array", "uniqueItems": True}
        s2 = {"type": "array", "uniqueItems": False}
        with self.subTest():
            self.assertTrue(isSubschema(s1, s2))
        with self.subTest():
            self.assertFalse(isSubschema(s2, s1))

    def test_empty_items1(self):
        s1 = {"type": "array"}
        s2 = {"type": "array", "items": {}}
        with self.subTest():
            self.assertTrue(isSubschema(s1, s2))
        with self.subTest():
            self.assertTrue(isSubschema(s2, s1))

    def test_empty_items2(self):
        s1 = {"type": "array", "additionalItems": False}
        s2 = {"type": "array", "items": {}}
        with self.subTest():
            self.assertTrue(isSubschema(s1, s2))
        with self.subTest():
            self.assertTrue(isSubschema(s2, s1))

    def test_empty_items3(self):
        s1 = {"type": "array", "items": [{}, {}], "additionalItems": False}
        s2 = {"type": "array", "items": {}}
        with self.subTest():
            self.assertTrue(isSubschema(s1, s2))
        with self.subTest():
            self.assertFalse(isSubschema(s2, s1))

    def test_empty_items4(self):
        s1 = {"type": "array", "items": [{}, {}], "additionalItems": True}
        s2 = {"type": "array", "items": {}}
        with self.subTest():
            self.assertTrue(isSubschema(s1, s2))
        with self.subTest():
            self.assertTrue(isSubschema(s2, s1))

    def test_empty_items5(self):
        s1 = {"type": "array", "items": [{}, {}], "additionalItems": False}
        s2 = {"type": "array", "items": [{}], "additionalItems": False}
        with self.subTest():
            self.assertFalse(isSubschema(s1, s2))
        with self.subTest():
            self.assertTrue(isSubschema(s2, s1))

    def test_dictItems_listItems1(self):
        s1 = {"type": "array", "items": {"type": "string"}}
        s2 = {"type": "array", "items": [{"type": "string"}]}
        with self.subTest():
            self.assertTrue(isSubschema(s1, s2))
        with self.subTest():
            self.assertFalse(isSubschema(s2, s1))

    def test_dictItems_listItems2(self):
        s1 = {"type": "array", "items": {"type": "string"}}
        s2 = {"type": "array", "items": [
            {"type": "string"}, {"type": "string"}]}
        with self.subTest():
            self.assertTrue(isSubschema(s1, s2))
        with self.subTest():
            self.assertFalse(isSubschema(s2, s1))

    def test_dictItems_listItems3(self):
        s1 = {"type": "array", "items": [{"type": "string"}]}
        s2 = {"type": "array", "items": [
            {"type": "string"}, {"type": "number"}]}
        with self.subTest():
            self.assertFalse(isSubschema(s1, s2))
        with self.subTest():
            self.assertTrue(isSubschema(s2, s1))

    def test_dictItems_listItems4(self):
        s1 = {"type": "array", "items": [
            {"type": "string"}], "additionalItems": False}
        s2 = {"type": "array", "items": [
            {"type": "string"}, {"type": "number"}]}
        with self.subTest():
            self.assertTrue(isSubschema(s1, s2))
        with self.subTest():
            self.assertFalse(isSubschema(s2, s1))

    def test_dictItems_listItems5(self):
        s1 = {"type": "array", "items": [
            {"type": "string"}], "additionalItems": True}
        s2 = {"type": "array", "items": [
            {"type": "string"}, {"type": "number"}]}
        with self.subTest():
            self.assertFalse(isSubschema(s1, s2))
        with self.subTest():
            self.assertTrue(isSubschema(s2, s1))

    def test_dictItems_listItems6(self):
        s1 = {"type": "array", "items": [
            {"type": "string"}], "additionalItems": {}}
        s2 = {"type": "array", "items": [
            {"type": "string"}, {"type": "number"}]}
        with self.subTest():
            self.assertFalse(isSubschema(s1, s2))
        with self.subTest():
            self.assertTrue(isSubschema(s2, s1))


class TestNestedArray(unittest.TestCase):

    def test_1(self):
        s1 = {
            '$schema': 'http://json-schema.org/draft-04/schema#',
            'type': 'array',
            'minItems': 150,
            'maxItems': 150,
            'items': {
                    'type': 'array',
                    'minItems': 4,
                    'maxItems': 4,
                    'items': {
                        'type': 'number'}}}

        s2 = {
            'description': 'Features; the outer array is over samples.',
            'anyOf': [{
                'type': 'array',
                'items': {
                        'type': 'string'}}, {
                'type': 'array',
                'items': {
                        'type': 'array',
                        'minItems': 1,
                        'maxItems': 1,
                        'items': {
                            'type': 'string'}}}]}

        self.assertFalse(isSubschema(s1, s2))


class TestArrayItems(unittest.TestCase):

    def check(self, s1, s2, expected):
        with self.subTest(lhs=s1, rhs=s2):
            self.assertIs(isSubschema(s1, s2), expected)

    def test_all_of(self):
        array = {"type": "array"}
        for restriction in [{"items": {"type": "null"}}, {"maxItems": 3},
                            {"uniqueItems": True}, {"minItems": 1}]:
            s = {"type": "array", **restriction}
            self.check(array, {"allOf": [s, array]}, False)
            self.check(s, {"allOf": [s, array]}, True)

    def test_all_of_disjoint_items(self):
        # Only the empty array remains.
        s = {"allOf": [{"type": "array", "items": {"type": "null"}},
                       {"type": "array", "items": {"type": "string"}}]}
        self.check(s, {"type": "array", "maxItems": 0}, True)
        self.check({"type": "array", "maxItems": 0}, s, True)

    def test_additional_items(self):
        s1 = {"type": "array", "items": [{"type": "null"}]}
        s2 = {"type": "array", "items": [{"type": "null"}],
              "additionalItems": {"type": "null"}}
        self.check(s1, s2, False)
        self.check(s2, s1, True)

    def test_all_longer_items_are_checked(self):
        s1 = {"type": "array", "items": [{"type": "null"}, {"type": "null"}]}
        s2 = {"type": "array", "items": [{"type": "null"}],
              "additionalItems": {"type": "null"}}
        self.check(s1, s2, False)

    def test_items_beyond_max_items(self):
        self.check({"type": "array", "maxItems": 1},
                   {"type": "array", "items": [{}, {"type": "null"}]}, True)
        self.check({"type": "array", "maxItems": 1},
                   {"type": "array", "uniqueItems": True}, True)
        # So it does not prevent the negation either.
        self.check({"type": "array", "minItems": 2},
                   {"not": {"type": "array", "maxItems": 1,
                            "uniqueItems": True}}, True)
        self.check({"oneOf": [
            {"type": "array", "maxItems": 0},
            {"type": "array", "items": [{"type": "null"}],
             "additionalItems": False, "uniqueItems": True}]},
            {"type": "array", "items": {"type": "null"}}, True)

    def test_not_length(self):
        s = {"not": {"type": "array", "minItems": 2, "maxItems": 4}}
        self.check({"type": "array", "maxItems": 1}, s, True)
        self.check({"type": "array", "minItems": 5}, s, True)
        self.check({"type": "array", "minItems": 4}, s, False)
