'''
Tests of comparing the formats of strings.
'''

import unittest

from jsonsubschema import (isEquivalent, isSubschema, joinSchemas,
                           meetSchemas, set_ignore_format)
from jsonsubschema._formats import has_format


def fmt(name, **keywords):
    return {"type": "string", "format": name, **keywords}


STRING = {"type": "string"}


class TestFormat(unittest.TestCase):

    def test_restricts_strings(self):
        self.assertTrue(isSubschema(fmt("date"), STRING))
        self.assertFalse(isSubschema(STRING, fmt("date")))

    def test_different(self):
        self.assertTrue(isSubschema(fmt("date"), fmt("date")))
        self.assertFalse(isSubschema(fmt("date"), fmt("time")))
        self.assertFalse(isSubschema(fmt("date"), fmt("uri")))

    def test_unknown(self):
        self.assertTrue(isSubschema(fmt("batch-id"), fmt("batch-id")))
        self.assertFalse(isSubschema(fmt("batch-id"), fmt("Batch-id")))

    def test_included(self):
        self.assertTrue(isSubschema(fmt("uri"), fmt("uri-reference")))
        self.assertFalse(isSubschema(fmt("uri-reference"), fmt("uri")))
        self.assertTrue(isSubschema(fmt("uri"), fmt("iri-reference")))
        self.assertTrue(isSubschema(fmt("email"), fmt("idn-email")))

    def test_other_types(self):
        self.assertTrue(isSubschema({"type": "integer"}, {"format": "date"}))
        self.assertFalse(isSubschema({}, {"format": "date"}))
        self.assertTrue(isEquivalent(
            {"type": "integer", "format": "int32"}, {"type": "integer"}))

    def test_with_length_and_pattern(self):
        self.assertTrue(isSubschema(
            fmt("uri", minLength=5), fmt("uri", minLength=3)))
        self.assertFalse(isSubschema(
            fmt("uri", minLength=3), fmt("uri", minLength=5)))
        self.assertTrue(isSubschema(
            fmt("uri", pattern="^https:"), fmt("uri", pattern="^http")))
        self.assertFalse(isSubschema(
            fmt("uri", pattern="^http"), {"type": "string", "pattern": "^https"}))

    def test_values(self):
        self.assertTrue(isSubschema(
            {"enum": ["2031-01-31", "2031-02-01"]}, fmt("date")))
        self.assertFalse(isSubschema(
            {"enum": ["2031-01-31", "2031-02-31"]}, fmt("date")))
        self.assertTrue(isEquivalent(
            fmt("date", enum=["2031-01-31", "2031-02-31"]),
            {"enum": ["2031-01-31"]}))
        self.assertTrue(isEquivalent(
            {"allOf": [fmt("date"), {"enum": ["2031-01-31", "soon"]}]},
            {"enum": ["2031-01-31"]}))
        self.assertTrue(isSubschema(
            {"allOf": [fmt("date"), {"const": "soon"}]}, {"not": {}}))

    def test_values_of_unknown_format(self):
        s = {"const": "a", "format": "batch-id"}
        self.assertTrue(isSubschema(s, {"const": "a"}))
        self.assertTrue(isSubschema(s, fmt("batch-id")))
        self.assertTrue(isSubschema(s, s))
        self.assertFalse(isSubschema({"const": "a"}, s))

    def test_union(self):
        both = {"anyOf": [fmt("date"), fmt("uri")]}
        self.assertTrue(isSubschema(fmt("date"), both))
        self.assertFalse(isSubschema(STRING, both))
        self.assertFalse(isSubschema(both, fmt("date")))
        lengths = {"anyOf": [fmt("uri", maxLength=9), fmt("uri", minLength=10)]}
        self.assertTrue(isSubschema(fmt("uri"), lengths))
        self.assertFalse(isSubschema(STRING, lengths))

    def test_one_of(self):
        self.assertTrue(isSubschema(
            fmt("date"), {"oneOf": [fmt("date"), fmt("date-time")]}))
        # A string might have both formats.
        self.assertFalse(isSubschema(
            fmt("uuid"), {"oneOf": [fmt("uuid"), fmt("hostname")]}))
        self.assertFalse(isSubschema(
            fmt("uri"), {"oneOf": [fmt("uri"), fmt("uri-reference")]}))

    def test_negation(self):
        no_date = {"not": fmt("date")}
        self.assertTrue(isSubschema({}, {"anyOf": [no_date, fmt("date")]}))
        self.assertTrue(isSubschema(fmt("time"), no_date))
        self.assertFalse(isSubschema(STRING, no_date))
        self.assertTrue(isSubschema({"const": "soon"}, no_date))
        self.assertTrue(isEquivalent({"not": no_date}, fmt("date")))

    def test_intersection(self):
        self.assertTrue(isSubschema(
            {"allOf": [fmt("date"), fmt("ipv4")]}, {"not": {}}))
        both = {"allOf": [fmt("uuid"), fmt("hostname")]}
        self.assertTrue(isSubschema(both, fmt("uuid")))
        self.assertTrue(isSubschema(both, fmt("hostname")))
        self.assertFalse(isSubschema(fmt("uuid"), both))

    def test_results_are_schemas(self):
        self.assertEqual(meetSchemas(fmt("date"), STRING), fmt("date"))
        both = meetSchemas(fmt("uuid"), fmt("hostname"))
        self.assertTrue(isEquivalent(
            both, {"allOf": [fmt("uuid"), fmt("hostname")]}))
        self.assertTrue(isEquivalent(
            joinSchemas(fmt("date"), fmt("uri")),
            {"anyOf": [fmt("date"), fmt("uri")]}))

    def test_ignored(self):
        self.addCleanup(set_ignore_format, False)
        set_ignore_format(True)
        self.assertTrue(isEquivalent(STRING, fmt("date")))
        self.assertTrue(isSubschema({"const": "soon"}, fmt("date")))


class TestValues(unittest.TestCase):

    def check(self, name, valid=(), invalid=(), unknown=()):
        for values, expected in ((valid, True), (invalid, False), (unknown, None)):
            for value in values:
                with self.subTest(format=name, value=value):
                    self.assertIs(has_format(value, name), expected)

    def test_date_and_time(self):
        self.check("date", ["2032-02-29"], ["2031-02-29", "2031-2-1", "2031-01-01\n", ""])
        self.check("time", ["10:20:30Z", "10:20:30.5+01:00"], ["10h", "a"],
                   ["10:20:30", "10:20:60Z"])
        self.check("date-time", ["2031-01-01T10:20:30Z"],
                   ["2031-01-01", "2031-02-30T10:20:30Z"], ["2031-01-01t10:20:30z"])
        self.check("duration", ["P1Y2M", "PT5M", "P2W"], ["P", "1D", "a"],
                   ["P1Y2D", "PT"])

    def test_addresses(self):
        self.check("email", ["a.b@example.org"], ["a", ""], ["\"a b\"@example.org"])
        self.check("ipv4", ["127.0.0.1"], ["127.0.0.256", "1.2.3"], ["127.0.0.01"])
        self.check("ipv6", ["::1", "1:2:3:4:5:6:7:8"], ["1::2::3", "a"], ["::1%a"])
        self.check("hostname", ["example.org"], ["", "a b"], ["a_b", "1.2"])
        self.check("uri", ["https://example.org/a?b#c"], ["/a", "a b:c", "https://ä.org"],
                   ["urn:a"])
        self.check("uri-reference", ["/a", "a/b", "#c", ""], ["a b", "<a>"])

    def test_others(self):
        self.check("uuid", ["123e4567-e89b-12d3-a456-426614174000"], ["123"])
        self.check("json-pointer", ["", "/a~0b"], ["a", "/a~2"])
        self.check("regex", unknown=["a"])
