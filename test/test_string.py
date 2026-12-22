'''
Created on July 11, 2019
@author: Andrew Habib
'''

import unittest
import warnings

from jsonschema.exceptions import SchemaError

from jsonsubschema import isSubschema, isEquivalent, set_debug
from jsonsubschema.exceptions import UnsupportedRegex


class TestStringSubtype(unittest.TestCase):

    def test_min_min(self):
        s1 = {"type": "string", "minLength": 5}
        s2 = {"type": "integer", "maxLength": 1}
        with self.subTest():
            self.assertFalse(isSubschema(s1, s2))
        with self.subTest():
            self.assertFalse(isSubschema(s2, s1))

    def test_empty_pattern(self):
        s1 = {"type": "string", "pattern": ""}
        s2 = {"type": "string"}
        with self.subTest():
            self.assertTrue(isSubschema(s1, s2))
        with self.subTest():
            self.assertTrue(isSubschema(s2, s1))

    def test_regx_range1(self):
        s1 = {"type": "string", "maxLength": 5, "pattern": "(ab)*"}
        s2 = {"type": "string", "pattern": "(ab){3}"}
        with self.subTest():
            self.assertFalse(isSubschema(s1, s2))
        with self.subTest():
            self.assertFalse(isSubschema(s2, s1))

    def test_regx_range2(self):
        s1 = {"type": "string", "maxLength": 5, "pattern": "^(ab)*$"}
        s2 = {"type": "string", "pattern": "^(ab){0,3}$"}
        with self.subTest():
            self.assertTrue(isSubschema(s1, s2))
        with self.subTest():
            self.assertFalse(isSubschema(s2, s1))


class TestNotStringSubtype(unittest.TestCase):

    def test_str_not_str(self):
        s1 = {"type": "string"}
        s2 = {"not": s1}
        with self.subTest():
            self.assertFalse(isSubschema(s1, s2))
        with self.subTest():
            self.assertFalse(isSubschema(s2, s1))

    def test_str_not_str_with_range(self):
        s1 = {"type": "string"}
        s2 = {"allOf": [{"type": "string"}, {
            "not": {"type": "string", "minLength": 2}}]}
        with self.subTest():
            self.assertFalse(isSubschema(s1, s2))
        with self.subTest():
            self.assertTrue(isSubschema(s2, s1))

    def test_str_not_str_with_range2(self):
        s1 = {"type": "string", "maxLength": 1}
        s2 = {"allOf": [{"type": "string"}, {
            "not": {"type": "string", "minLength": 2}}]}
        with self.subTest():
            self.assertTrue(isSubschema(s1, s2))
        with self.subTest():
            self.assertTrue(isSubschema(s2, s1))

    def test_str_not_str_with_range3(self):
        s1 = {"type": "string", "minLength": 1, "maxLength": 5}
        s2 = {"allOf": [{"type": "string"}, {
            "not": {"type": "string", "minLength": 2}}]}
        with self.subTest():
            self.assertFalse(isSubschema(s1, s2))
        with self.subTest():
            self.assertFalse(isSubschema(s2, s1))

    def test_str_not_str_with_range4(self):
        s1 = {"type": "string", "minLength": 1, "maxLength": 5}
        s2 = {"allOf": [{"type": "string"}, {
            "not": {"type": "string", "minLength": 2}}]}
        with self.subTest():
            self.assertFalse(isSubschema(s1, s2))
        with self.subTest():
            self.assertFalse(isSubschema(s2, s1))

    def test_not_str_not_str1(self):
        s1 = {"not": {"type": "string"}}
        s2 = {"not": {"not": {"not": {"type": "string"}}}}
        with self.subTest():
            self.assertTrue(isSubschema(s1, s2))
        with self.subTest():
            self.assertTrue(isSubschema(s2, s1))

    def test_not_str_not_str2(self):
        s1 = {"not": {"type": "string"}}
        s2 = {"not": {"not": {"type": "string"}}}
        with self.subTest():
            self.assertFalse(isSubschema(s1, s2))
        with self.subTest():
            self.assertFalse(isSubschema(s2, s1))

    def test_all_str_not_str1(self):
        s1 = {"allOf": [{"type": "string"}, {
            "not": {"type": "string", "minLength": 2}}]}
        s2 = {"type": "string"}
        with self.subTest():
            self.assertTrue(isSubschema(s1, s2))
        with self.subTest():
            self.assertFalse(isSubschema(s2, s1))

    def test_all_str_not_str2(self):
        s1 = {"allOf": [{"type": "string"}, {
            "not": {"type": "string", "minLength": 2}}]}
        s2 = {"type": "string", "maxLength": 1}
        with self.subTest():
            self.assertTrue(isSubschema(s1, s2))
        with self.subTest():
            self.assertTrue(isSubschema(s2, s1))

    def test_all_str_not_str3(self):
        s1 = {"allOf": [{"type": "string"}, {
            "not": {"type": "string", "minLength": 2, "pattern": "ab"}}]}
        s2 = {"type": "string", "maxLength": 1}
        with self.subTest():
            self.assertFalse(isSubschema(s1, s2))
        with self.subTest():
            self.assertTrue(isSubschema(s2, s1))

    def test_not_str_and_join_string(self):
        s1 = {"allOf": [{"type": "string"}, {
            "not": {"type": "string", "minLength": 5, "pattern": "a"}}]}
        s2 = {"anyOf": [{"type": "string", "maxLength": 4},
                        {"type": "string", "pattern": "[^a]"}]}
        set_debug(True)
        with self.subTest():
            self.assertTrue(isSubschema(s1, s2))
        with self.subTest():
            self.assertFalse(isSubschema(s2, s1))
        set_debug(False)

    def test_equiv_multiple_case(self):
        s1 = {"type": ["string", "null"], "minLength": 1}
        s2 = {"anyOf": [{"type": "string", "minLength": 1}, {"type": "null"}]}
        s3 = {"anyOf": [{"type": "string", "pattern": ".+"}, {"enum": [None]}]}
        s4 = {"type": ["string", "null"], "pattern": ".{1,}"}
        s5 = {"type": ["string", "null"], "not": {"enum": [""]}}

        with self.subTest():
            self.assertTrue(isEquivalent(s1, s2))
        with self.subTest():
            self.assertTrue(isEquivalent(s1, s3))
        with self.subTest():
            self.assertTrue(isEquivalent(s1, s4))
        with self.subTest():
            self.assertTrue(isEquivalent(s1, s5))
        with self.subTest():
            self.assertTrue(isEquivalent(s2, s3))
        with self.subTest():
            self.assertTrue(isEquivalent(s2, s4))
        with self.subTest():
            self.assertTrue(isEquivalent(s2, s5))
        with self.subTest():
            self.assertTrue(isEquivalent(s3, s4))
        with self.subTest():
            self.assertTrue(isEquivalent(s3, s5))
        with self.subTest():
            self.assertTrue(isEquivalent(s4, s5))

        s6 = {"type": ["string", "null"], "pattern": ".{2,}"}
        s7 = {"type": ["string", "null"], "minLength": 2}

        with self.subTest():
            self.assertTrue(isEquivalent(s6, s7))
        with self.subTest():
            self.assertTrue(isSubschema(s6, s1))
        with self.subTest():
            self.assertFalse(isSubschema(s1, s7))


class TestStringEnumSubtype(unittest.TestCase):

    def test_enum1(self):
        s1 = {"type": "string", "enum": ["a"]}
        s2 = {"enum": ["a"]}
        with self.subTest():
            self.assertTrue(isSubschema(s1, s2))
        with self.subTest():
            self.assertTrue(isSubschema(s2, s1))

    def test_enum2(self):
        s1 = {"type": "string", "enum": ["a"]}
        s2 = {"enum": ["a", "b"]}
        with self.subTest():
            self.assertTrue(isSubschema(s1, s2))
        with self.subTest():
            self.assertFalse(isSubschema(s2, s1))

    def test_enum3(self):
        s1 = {"type": "string", "enum": ["a", ""]}
        s2 = {"enum": ["a", "b"]}
        with self.subTest():
            self.assertFalse(isSubschema(s1, s2))
        with self.subTest():
            self.assertFalse(isSubschema(s2, s1))

    def test_enum4(self):
        s1 = {"anyOf": [{"enum": ["a", "b", "c"]}, {"type": "string"}]}
        s2 = {"type": "string"}
        self.assertTrue(isEquivalent(s1, s2))

    def test_not_enum1(self):
        s1 = {"type": "string", "not": {"enum": ["a"]}}
        s2 = {"type": "string"}
        with self.subTest():
            self.assertTrue(isSubschema(s1, s2))
        with self.subTest():
            self.assertFalse(isSubschema(s2, s1))

    def test_not_enum2(self):
        s1 = {"type": "string", "not": {"enum": ["a", "b"]}}
        s2 = {"type": "string", "enum": ["a", "b"]}
        with self.subTest():
            self.assertFalse(isSubschema(s1, s2))
        with self.subTest():
            self.assertFalse(isSubschema(s2, s1))


class TestStringSets(unittest.TestCase):

    def check(self, s1, s2, expected):
        with self.subTest(lhs=s1, rhs=s2):
            self.assertIs(isSubschema(s1, s2), expected)

    def test_same_pattern_but_different_length(self):
        self.check({"type": "string", "pattern": "^b"},
                   {"type": "string", "pattern": "^b", "minLength": 2}, False)

    def test_contradicting_restrictions(self):
        # The rhs does not allow any string at all.
        self.check({"type": "string", "minLength": 3},
                   {"type": "string", "pattern": "^b", "maxLength": 0}, False)

    def test_empty_string(self):
        self.check({"type": "string"}, {"enum": [""]}, False)
        self.check({"enum": [""]}, {"type": "string", "maxLength": 0}, True)
        self.check({"type": "string", "maxLength": 0}, {"enum": [""]}, True)

    def test_escaped_characters(self):
        # https://github.com/IBM/jsonsubschema/issues/6
        s = {"type": "string", "anyOf": [{"pattern": "^a\\-b$"},
                                         {"pattern": "^b\\-c$"}]}
        self.check(s, s, True)
        self.check({"enum": ["a-b"]}, s, True)
        self.check({"enum": ["a.b"]}, s, False)
        self.check({"enum": ["x-y", "b.c", "a/b"]}, {"type": "string"}, True)
        self.check({"type": "string"}, {"enum": ["x-y"]}, False)
        self.check({"type": "string", "pattern": "^[.\\-]\\/$"},
                   {"type": "string", "pattern": "^[^a]/$"}, True)

    def test_anchor_applies_to_single_alternative(self):
        s = {"type": "string", "pattern": "^a|b$"}
        self.check({"enum": ["ax", "xb"]}, s, True)
        self.check({"enum": ["xa"]}, s, False)
        self.check({"type": "string", "pattern": "(^a$)|(^b$)"},
                   {"enum": ["a", "b"]}, True)

    def test_literal_anchors(self):
        s = {"type": "string", "pattern": "^\\$[$^]$"}
        self.check({"enum": ["$^"]}, s, True)
        self.check({"allOf": [s, {"type": "string", "maxLength": 5}]},
                   {"enum": ["$^", "$$"]}, True)

    def test_unsupported_pattern(self):
        s = {"type": "string", "pattern": "^(?!a)"}
        self.check(s, s, True)
        self.check(s, {"type": "string"}, True)
        self.check(s, {"type": "integer"}, False)
        # The empty string is a counterexample.
        self.check(s, {"type": "string", "pattern": "b"}, False)
        with self.assertRaises(UnsupportedRegex):
            isSubschema({"type": "string", "pattern": "^b(?!a)"},
                        {"type": "string", "pattern": "^b"})

    def test_unsupported_pattern_in_union(self):
        s = {"anyOf": [{"type": "string", "pattern": "^(?!x-)"},
                       {"type": "string", "maxLength": 5}]}
        self.check(s, {"type": "string"}, True)
        self.check({"type": "string", "maxLength": 3}, s, True)

    def test_anchor_in_the_middle_is_not_a_literal(self):
        # The rhs cannot match anything.
        with self.assertRaises(UnsupportedRegex):
            isSubschema({"type": "string", "pattern": "^a\\^b$"},
                        {"type": "string", "pattern": "a^b"})

    def test_union_of_pattern_and_length(self):
        # Used to take forever.
        s = {"anyOf": [{"type": "string", "pattern": "^https://"},
                       {"type": "string", "maxLength": 255}]}
        self.check({"type": "string"}, s, False)
        self.check({"type": "string", "maxLength": 200}, s, True)
        self.check({"type": "string", "pattern": "^https://a"}, s, True)
        self.check({"type": "string", "pattern": "^http"}, s, False)

    def test_length_restricts_pattern(self):
        self.check({"type": "string", "pattern": "^(ab)*$", "minLength": 1,
                    "maxLength": 3}, {"enum": ["ab"]}, True)
        self.check({"type": "string", "pattern": "^(ab)*$", "minLength": 1},
                   {"enum": ["ab"]}, False)

    def test_all_of_enums(self):
        self.check({"enum": ["a", 1]}, {"allOf": [
            {"enum": ["a", 1]}, {"enum": ["b", 1]}]}, False)
        self.check({"allOf": [{"enum": ["a", 1]}, {"enum": ["b", 1]}]},
                   {"enum": [1]}, True)
