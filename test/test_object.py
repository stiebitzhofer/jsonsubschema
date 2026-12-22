'''
Created on July 25, 2019
@author: Andrew Habib
'''

import copy
import unittest

from jsonsubschema import isEquivalent, isSubschema


class TestObjectSubtype(unittest.TestCase):

    def test_identity(self):
        s1 = {
            "type": "object",
            "properties": {
                "name": {"type": "string"},
                "age": {"type": "integer"},
                "gender": {"type": "string", "maxLength": 1, "enum": ["F", "M"]},
                "email": {"type": "string", "format": "email"}
            }
        }
        s2 = copy.deepcopy(s1)
        s2["properties"]["gender"] = {
            "type": "string", "maxLength": 1, "enum": ["M", "F"]}
        self.assertTrue(isSubschema(s1, s2))

    def test_min_property(self):
        s1 = {"type": "object", "minProperties": 1}
        s2 = {"type": "object"}
        with self.subTest():
            self.assertTrue(isSubschema(s1, s2))
        with self.subTest():
            self.assertFalse(isSubschema(s2, s1))

    def test_max_property(self):
        s1 = {"type": "object", "maxProperties": 3}
        s2 = {"type": "object"}

        with self.subTest():
            self.assertTrue(isSubschema(s1, s2))
        with self.subTest():
            self.assertFalse(isSubschema(s2, s1))

    def test_min_max_property1(self):
        s1 = {"type": "object", "minProperties": 1, "maxProperties": 3}
        s2 = {"type": "object"}

        with self.subTest():
            self.assertTrue(isSubschema(s1, s2))
        with self.subTest():
            self.assertFalse(isSubschema(s2, s1))

    def test_min_max_property2(self):
        s1 = {"type": "object", "minProperties": 1, "maxProperties": 3}
        s2 = {"type": "object", "maxProperties": 5}

        with self.subTest():
            self.assertTrue(isSubschema(s1, s2))
        with self.subTest():
            self.assertFalse(isSubschema(s2, s1))

    def test_min_max_property3(self):
        s1 = {"type": "object", "minProperties": 1, "maxProperties": 3}
        s2 = {"type": "object", "minProperties": 5, "maxProperties": 2}

        with self.subTest():
            self.assertFalse(isSubschema(s1, s2))
        with self.subTest():
            self.assertTrue(isSubschema(s2, s1))

    def test_min_max_property4(self):
        s1 = {"type": "object", "minProperties": 1, "maxProperties": 10}
        s2 = {"type": "object", "minProperties": 2, "maxProperties": 5}

        with self.subTest():
            self.assertFalse(isSubschema(s1, s2))
        with self.subTest():
            self.assertTrue(isSubschema(s2, s1))

    def test_required1(self):
        s1 = {"type": "object", "minProperties": 1}
        s2 = {"type": "object", "required": ["p1"]}
        with self.subTest():
            self.assertFalse(isSubschema(s1, s2))
        with self.subTest():
            self.assertTrue(isSubschema(s2, s1))

    def test_require2(self):
        s1 = {"type": "object", "minProperties": 1}
        s2 = {"type": "object", "required": ["p1", "p2"]}
        with self.subTest():
            self.assertFalse(isSubschema(s1, s2))
        with self.subTest():
            self.assertTrue(isSubschema(s2, s1))

    def test_require3(self):
        s1 = {"type": "object", "maxProperties": 1}
        s2 = {"type": "object", "required": ["p1", "p2"]}
        with self.subTest():
            self.assertFalse(isSubschema(s1, s2))
        with self.subTest():
            self.assertFalse(isSubschema(s2, s1))

    def test_require4(self):
        s1 = {"type": "object", "required": ["p2", "p1"]}
        s2 = {"type": "object", "required": ["p1", "p2"]}
        with self.subTest():
            self.assertTrue(isSubschema(s1, s2))
        with self.subTest():
            self.assertTrue(isSubschema(s2, s1))

    def test_require5(self):
        s1 = {"type": "object", "required": ["p1"]}
        s2 = {"type": "object", "required": ["p2"]}
        with self.subTest():
            self.assertFalse(isSubschema(s1, s2))
        with self.subTest():
            self.assertFalse(isSubschema(s2, s1))

    def test_require6(self):
        s1 = {"type": "object", "required": ["p1", "p2"]}
        s2 = {"type": "object", "required": ["p2"]}
        with self.subTest():
            self.assertTrue(isSubschema(s1, s2))
        with self.subTest():
            self.assertFalse(isSubschema(s2, s1))

    def test_require7(self):
        s1 = {"type": "object", "required": ["p1", "p2"]}
        s2 = {"type": "object", "required": [
            "p2"], "additionalProperties": {"type": "boolean"}}
        with self.subTest():
            self.assertFalse(isSubschema(s1, s2))
        with self.subTest():
            self.assertFalse(isSubschema(s2, s1))

    def test_simple_obj1(self):
        s1 = {
            "type": "object",
            "properties": {
                "name": {"type": "string"},
                "age": {"type": "integer"},
                "gender": {"type": "string", "maxLength": 1, "enum": ["F", "M"]},
                "email": {"type": "string", "format": "email"},
            }
        }
        s2 = copy.deepcopy(s1)
        del s2["properties"]["email"]
        with self.subTest():
            self.assertTrue(isSubschema(s1, s2))
        with self.subTest():
            self.assertFalse(isSubschema(s2, s1))

    def test_simple_obj2(self):
        s1 = {
            "type": "object",
            "properties": {
                "name": {"type": "string"},
                "age": {"type": "integer"},
                "gender": {"type": "string", "maxLength": 1, "enum": ["F", "M"]},
                "email": {"type": "string", "format": "email"},
            }
        }
        s2 = {
            "type": "object",
            "properties": {
                "name": {"type": "string"},
                "age": {"type": "integer"},
                "gender": {"type": "string", "maxLength": 1, "enum": ["F", "M"]},
                "email": {"type": "string", "format": "email"},
            },
            "patternProperties": {
                "^b.*b$": {"type": "boolean"}
            }
        }
        with self.subTest():
            self.assertFalse(isSubschema(s1, s2))
        with self.subTest():
            self.assertTrue(isSubschema(s2, s1))

    def test_simple_obj3(self):
        s1 = {
            "type": "object",
            "properties": {
                "name": {"type": "string"},
                "age": {"type": "integer"},
                "gender": {"type": "string", "maxLength": 1, "enum": ["F", "M"]},
                "email": {"type": "string", "format": "email"},
            },
            "patternProperties": {
                "b.*b": {"type": "boolean"}
            }
        }
        s2 = {
            "type": "object",
            "properties": {
                "name": {"type": "string"},
                "age": {"type": "integer"},
                "gender": {"type": "string", "maxLength": 1, "enum": ["F", "M"]},
                "email": {"type": "string", "format": "email"},
            },
            "patternProperties": {
                "^ba+b$": {"type": "boolean"}
            }
        }
        with self.subTest():
            self.assertTrue(isSubschema(s1, s2))
        with self.subTest():
            self.assertFalse(isSubschema(s2, s1))

    def test_simple_obj4(self):
        s1 = {
            "type": "object",
            "properties": {
                "name": {"type": "string"},
                "age": {"type": "integer"},
                "gender": {"type": "string", "maxLength": 1, "enum": ["F", "M"]},
                "email": {"type": "string", "format": "email"},
            },
            "patternProperties": {
                "b.*b": {"type": "integer"}
            }
        }
        s2 = {
            "type": "object",
            "properties": {
                "name": {"type": "string"},
                "age": {"type": "integer"},
                "gender": {"type": "string", "maxLength": 1, "enum": ["F", "M"]},
                "email": {"type": "string", "format": "email"},
            },
            "patternProperties": {
                "^ba+b$": {"type": "boolean"}
            }
        }
        with self.subTest():
            self.assertFalse(isSubschema(s1, s2))
        with self.subTest():
            self.assertFalse(isSubschema(s2, s1))

    def test_simple_obj5(self):
        s1 = {
            "type": "object",
            "properties": {
                "name": {"type": "string"},
                "age": {"type": "integer"},
                "gender": {"type": "string", "maxLength": 1, "enum": ["F", "M"]},
                "email": {"type": "string", "format": "email"},
            },
            "patternProperties": {
                "b.*b": {"type": "integer"}
            }
        }
        s2 = {
            "type": "object",
            "properties": {
                "name": {"type": "string"},
                "age": {"type": "integer"},
                "gender": {"type": "string", "maxLength": 1, "enum": ["F", "M"]},
                "email": {"type": "string", "format": "email"},
            },
            "patternProperties": {
                "^b(\w)+b$": {"type": "integer", "minimum": 10}
            }
        }
        with self.subTest():
            self.assertFalse(isSubschema(s1, s2))
        with self.subTest():
            self.assertFalse(isSubschema(s2, s1))

    def test_tricky1(self):
        s1 = {
            "type": "object",
            "properties": {
                "name": {"type": "string"},
                "age": {"type": "integer"},
                "gender": {"type": "string", "maxLength": 1, "enum": ["F", "M"]},
                "email": {"type": "string", "format": "email"},
                "emaik": {"type": "string", "format": "email"}
            }
        }
        s2 = {
            "type": "object",
            "properties": {
                "name": {"type": "string"},
                "age": {"type": "integer"},
                "gender": {"type": "string", "maxLength": 1, "enum": ["F", "M"]}
            },
            "patternProperties": {
                "^emai(l|k)$": {"type": "string", "format": "email"}
            },
            "required": ["name"]
        }
        with self.subTest():
            self.assertFalse(isSubschema(s1, s2))
        with self.subTest():
            self.assertTrue(isSubschema(s2, s1))

    def test_tricky2(self):
        s1 = {
            "type": "object",
            "properties": {
                "name": {"type": "string"},
                "age": {"type": "integer"},
                "gender": {"type": "string", "maxLength": 1, "enum": ["F", "M"]},
                "email": {"type": "string", "format": "email"},
                "emaik": {"type": "string", "format": "email"}
            }
        }
        s2 = {
            "type": "object",
            "properties": {
                "name": {"type": "string"},
                "age": {"type": "integer"},
                "gender": {"type": "string", "maxLength": 1, "enum": ["F", "M"]}
            },
            "patternProperties": {
                "^emai(l|k)$": {"type": "string", "format": "email"}
            }
        }
        with self.subTest():
            self.assertTrue(isSubschema(s1, s2))
        with self.subTest():
            self.assertTrue(isSubschema(s2, s1))

    def test_tricky3(self):
        s1 = {
            "type": "object",
            "properties": {
                "name": {"type": "string"},
                "age": {"type": "integer"},
                "gender": {"type": "string", "maxLength": 1, "enum": ["F", "M"]},
                "email": {"type": "string", "format": "email"},
                "emaik": {"type": "string", "format": "email"}
            }
        }
        s2 = {
            "type": "object",
            "properties": {
                "name": {"type": "string"},
                "age": {"type": "integer"},
                "gender": {"type": "string", "maxLength": 1, "enum": ["F", "M"]}
            },
            "patternProperties": {
                "emai": {"type": "string", "format": "email"}
            }
        }
        with self.subTest():
            self.assertFalse(isSubschema(s1, s2))
        with self.subTest():
            self.assertTrue(isSubschema(s2, s1))

    def test_tricky4(self):
        s1 = {
            "type": "object",
            "properties": {
                "name": {"type": "string"},
                "age": {"type": "integer"},
                "gender": {"type": "string", "maxLength": 1, "enum": ["F", "M"]},
                "email": {"type": "string", "format": "email"},
                "emaik": {"type": "string", "format": "email"}
            }
        }
        s2 = {
            "type": "object",
            "properties": {
                "name": {"type": "string"},
                "age": {"type": "integer"},
                "gender": {"type": "string", "maxLength": 1, "enum": ["F", "M"]}
            },
            "patternProperties": {
                "emai": {"type": "string", "format": "email", "minLength": 10}
            }
        }
        with self.subTest():
            self.assertFalse(isSubschema(s1, s2))
        with self.subTest():
            self.assertTrue(isSubschema(s2, s1))

    def test_tricky5(self):
        s1 = {
            "type": "object",
            "properties": {
                "name": {"type": "string"},
                "age": {"type": "integer"},
                "gender": {"type": "string", "maxLength": 1, "enum": ["F", "M"]},
                "email": {"type": "string", "format": "email"},
                "emaik": {"type": "string", "format": "email"}
            },
            "additionalProperties": {"type": "boolean"}
        }
        s2 = {
            "type": "object",
            "properties": {
                "name": {"type": "string"},
                "age": {"type": "integer"},
                "gender": {"type": "string", "maxLength": 1, "enum": ["F", "M"]}
            },
            "patternProperties": {
                "emai": {"type": "string", "minLength": 10}
            }
        }
        with self.subTest():
            self.assertFalse(isSubschema(s1, s2))
        with self.subTest():
            self.assertFalse(isSubschema(s2, s1))

    def test_tricky6(self):
        s1 = {
            "type": "object",
            "properties": {
                "name": {"type": "string"},
                "age": {"type": "integer"},
                "gender": {"type": "string", "maxLength": 1, "enum": ["F", "M"]},
                "email": {"type": "string", "format": "email"},
                "emaik": {"type": "string", "format": "email"}
            },
            "additionalProperties": {"type": "boolean"}
        }
        s2 = {
            "type": "object",
            "properties": {
                "name": {"type": "string"},
                "age": {"type": "integer"},
                "gender": {"type": "string", "maxLength": 1, "enum": ["F", "M"]}
            },
            "patternProperties": {
                "emai": {"type": "string", "minLength": 10}
            },
            "additionalProperties": {"type": "boolean"}
        }
        with self.subTest():
            self.assertFalse(isSubschema(s1, s2))
        with self.subTest():
            self.assertFalse(isSubschema(s2, s1))

    def test_tricky7(self):
        s1 = {
            "type": "object",
            "properties": {
                "name": {"type": "string"},
                "age": {"type": "integer"},
                "gender": {"type": "string", "maxLength": 1, "enum": ["F", "M"]},
                "email": {"type": "string", "format": "email"},
                "emaik": {"type": "string", "format": "email"}
            },
            "additionalProperties": {"type": "string"}
        }

        s2 = {
            "type": "object",
            "properties": {
                "name": {"type": "string"},
                "age": {"type": "integer"},
                "gender": {"type": "string", "maxLength": 1, "enum": ["F", "M"]}
            },
            "patternProperties": {
                "emai": {"type": "string"}
            }

        }
        with self.subTest():
            self.assertTrue(isSubschema(s1, s2))
        with self.subTest():
            self.assertFalse(isSubschema(s2, s1))

    def test_required_with_real_schema(self):
        s1 = {'additionalProperties': False,
              'properties': {'X': {'$schema': 'http://json-schema.org/draft-04/schema#',
                                   'items': {'items': {'type': 'number'},
                                             'maxItems': 4,
                                             'minItems': 4,
                                             'type': 'array'},
                                   'maxItems': 150,
                                   'minItems': 150,
                                   'type': 'array'},
                             'y': {'$schema': 'http://json-schema.org/draft-04/schema#',
                                   'items': {'type': 'integer'},
                                   'maxItems': 150,
                                   'minItems': 150,
                                   'type': 'array'}},
              'required': ['X', 'y'],
              'type': 'object'}

        s2 = {'$schema': 'http://json-schema.org/draft-04/schema#',
              'additionalProperties': False,
              'description': 'Input data schema for training.',
              'properties': {'X': {'description': 'Features; the outer array is '
                                   'over samples.',
                                   'items': {'items': {'type': 'number'},
                                             'type': 'array'},
                                   'type': 'array'},
                             'y': {'description': 'Target class labels; the array '
                                   'is over samples.',
                                   'items': {'type': 'number'},
                                   'type': 'array'}},
              'required': ['X', 'y'],
              'type': 'object'}

        with self.subTest():
            self.assertTrue(isSubschema(s1, s2))
        with self.subTest():
            self.assertFalse(isSubschema(s2, s1))

    def test_real_object_schema(self):
        s1 = {'additionalProperties': False,
              'properties': {'X': {'$schema': 'http://json-schema.org/draft-04/schema#',
                                   'items': {'items': [
                                                        {'description': 'sepal length (cm)',
                                                        'type': 'number'},
                                                       {'description': 'sepal width (cm)',
                                                        'type': 'number'},
                                                       {'description': 'petal length (cm)',
                                                        'type': 'number'},
                                                       {'description': 'petal width (cm)',
                                                        'type': 'number'}
                                                        ],
                                             'maxItems': 4,
                                             'minItems': 4,
                                             'type': 'array'},
                                   'maxItems': 120,
                                   'minItems': 120,
                                   'type': 'array'},
                             'y': {'$schema': 'http://json-schema.org/draft-04/schema#',
                                   'items': {'description': 'target',
                                             'type': 'integer'},
                                   'maxItems': 120,
                                   'minItems': 120,
                                   'type': 'array'}},
              'required': ['X', 'y'],
              'type': 'object'}

        s2 = {'$schema': 'http://json-schema.org/draft-04/schema#',
              'additionalProperties': False,
              'description': 'Input data schema for training.',
              'properties': {'X': {'description': 'Features; the outer array is over samples.',
                                   'items': {'items': {'type': 'number'},
                                             'type': 'array'},
                                   'type': 'array'},
                             'y': {'description': 'Target class labels; the array is over samples.',
                                   'items': {'type': 'number'},
                                   'type': 'array'}},
              'required': ['X', 'y'],
              'type': 'object'}

        with self.subTest():
            self.assertTrue(isSubschema(s1, s2))
        with self.subTest():
            self.assertFalse(isSubschema(s2, s1))

    def test_property_top1(self):
        s1 = {"type":"object",
              "properties": {"name":{},
                             "age": {"type": "integer"}}}
        s2 = {"type":"object",
              "properties": {"age": {"type": "integer"}}}
        
        with self.subTest():
            self.assertTrue(isSubschema(s1, s2))

        with self.subTest():
            self.assertTrue(isSubschema(s2, s1))

    def test_property_top2(self):
        s1 = {"type":"object",
              "properties": {"name":{"type": ["number","integer", "string", "boolean","object","array", "null"]},
                             "age": {"type": "integer"}}}
        s2 = {"type":"object",
              "properties": {"age": {"type": "integer"},
                             "name": {}}}
        
        with self.subTest():
            self.assertTrue(isSubschema(s1, s2))

        with self.subTest():
            self.assertTrue(isSubschema(s2, s1))

class TestDependency(unittest.TestCase):

    def test_1(self):
        s1 = {'type': 'object', 'dependencies': {'foo': {'type':'string'}}}
        s2 = {'type': 'object'}

        with self.subTest('LHS < RHS'):
            self.assertTrue(isSubschema(s1, s2))
        # with self.subTest('"dependencies" not yet supported.'):
        #     self.assertFalse(isSubschema(s2, s2))


class TestObjectKeys(unittest.TestCase):

    def check(self, s1, s2, expected):
        with self.subTest(lhs=s1, rhs=s2):
            self.assertIs(isSubschema(s1, s2), expected)

    def test_pattern_with_finitely_many_keys(self):
        self.check({"type": "object"},
                   {"type": "object",
                    "patternProperties": {"^c$": {"type": "null"}}}, False)

    def test_pattern_also_applies_to_properties(self):
        s = {"type": "object", "properties": {"a": {"type": "number"}},
             "patternProperties": {"^a": {"type": "integer"}}}
        self.check(s, {"type": "object",
                       "properties": {"a": {"type": "integer"}}}, True)
        self.check({"type": "object", "properties": {"a": {"type": "number"}}},
                   s, False)

    def test_all_of(self):
        closed = {"type": "object", "additionalProperties": False}
        self.check({"type": "object"},
                   {"allOf": [closed, {"type": "object"}]}, False)

        # b is an additional property of the first schema.
        s = {"allOf": [
            {"type": "object", "properties": {"a": {}},
             "additionalProperties": {"type": "string"}},
            {"type": "object", "patternProperties": {"^b": {"maxLength": 3}}}]}
        self.check(s, {"type": "object",
                       "properties": {"b": {"type": "string",
                                            "maxLength": 3}}}, True)

    def test_max_properties_allows_other_keys(self):
        self.check({"type": "object", "properties": {"a": {}},
                    "maxProperties": 1},
                   {"type": "object", "properties": {"a": {}},
                    "additionalProperties": False}, False)

    def test_impossible_required_property(self):
        s = {"type": "object", "required": ["a"],
             "properties": {"a": {"not": {}}}}
        self.check(s, {"type": "string"}, True)

    def test_one_of_required(self):
        s = {"oneOf": [
            {"type": "object", "properties": {"a": {"type": "string"}},
             "required": ["a"]},
            {"type": "object", "properties": {"b": {"type": "string"}},
             "required": ["b"]}]}
        self.check({"type": "object", "properties": {"a": {"type": "string"}},
                    "required": ["a"], "additionalProperties": False}, s, True)
        self.check({"type": "object", "required": ["a", "b"]}, s, False)

    def test_not_size(self):
        s = {"not": {"type": "object", "minProperties": 2}}
        self.check({"type": "object", "maxProperties": 1}, s, True)
        self.check({"type": "object", "maxProperties": 2}, s, False)

    def test_dependencies(self):
        s = {"type": "object", "dependencies": {"a": ["b"]}}
        self.check({"type": "object"}, s, False)
        self.check({"type": "object", "required": ["b"]}, s, True)
        self.check({"type": "object", "required": ["a"]}, s, False)
        self.check({"type": "object", "required": ["a"], "allOf": [s]},
                   {"type": "object", "required": ["a", "b"]}, True)

        s = {"dependencies": {"a": {"maxProperties": 2}}}
        self.check({"type": "string"}, s, True)
        self.check({"type": "object", "maxProperties": 2}, s, True)
        self.check({"type": "object", "maxProperties": 3}, s, False)

    def test_definition_named_like_a_keyword(self):
        s = {"definitions": {"type": {"type": "string"}},
             "type": "object", "properties": {"a": {"type": "string"}}}
        self.check(s, s, True)

    def test_many_dependencies(self):
        # Used to take exponential time.
        s = {"type": "object",
             "dependencies": {f"k{i}": [f"v{i}"] for i in range(30)}}
        self.check(s, {"type": "object"}, True)
        self.check({"type": "object"}, s, False)
        self.check(s, {"type": "object", "dependencies": {"k3": ["v3"]}}, True)
        self.check({**s, "required": ["k3"]},
                   {"type": "object", "required": ["v3"]}, True)

    def test_not_dependencies(self):
        s = {"not": {"type": "object", "dependencies": {"a": ["b"]}}}
        self.check(s, {"not": {"type": "object", "required": ["b"]}}, True)
        self.check({"type": "object", "required": ["a"],
                    "properties": {"b": {"not": {}}}}, s, True)

    def test_many_properties_with_pattern(self):
        # Used to take forever.
        names = ("operationId summary description parameters requestBody "
                 "responses callbacks deprecated security servers tags").split()
        s = {"type": "object", "patternProperties": {"^x-": {}},
             "properties": {k: {"type": "string"} for k in names},
             "additionalProperties": False}
        wider = {**s, "properties": {**s["properties"], "title": {}}}
        self.check(s, s, True)
        self.check(s, wider, True)
        self.check(wider, s, False)
        self.check({"allOf": [s, {"type": "object",
                                  "patternProperties": {"^y-": {}}}]}, s, True)

    def test_unsupported_pattern_that_does_not_matter(self):
        s = {"type": "object", "required": ["a"],
             "patternProperties": {"^(?!x-)": {"type": "string"}}}
        self.check(s, {"type": "object"}, True)
        self.check(s, {"type": "object",
                       "properties": {"a": {"type": "string"}}}, True)

    def test_unused_unsupported_definition(self):
        s = {"type": "object", "definitions": {"x": {"enum": [[1]]}}}
        self.check(s, {"type": "object"}, True)

    def test_union_covers_together(self):
        a = {"type": "object", "properties": {"a": {"type": "string"}},
             "required": ["a"]}
        self.check({"type": "object", "properties": {"a": {"type": "null"}}},
                   {"not": a}, True)
        self.check({"type": "object"}, {"anyOf": [a, {"not": a}]}, True)
        self.check({"type": "object"}, {"not": a}, False)

    def test_one_of_with_discriminator(self):
        # Used to take exponential time.
        variants = [{
            "type": "object",
            "properties": {"kind": {"enum": [f"k{i}"]},
                           f"a{i}": {"type": "string"},
                           f"b{i}": {"type": "number"},
                           f"c{i}": {"type": "string"}},
            "required": ["kind", f"a{i}", f"b{i}"]} for i in range(6)]
        for variant in variants:
            self.check(variant, {"oneOf": variants}, True)
        self.check({"type": "object"}, {"oneOf": variants}, False)


class TestPropertyNames(unittest.TestCase):

    def check(self, names, other, **more):
        s1 = {"type": "object", "propertyNames": names, **more}
        with self.subTest(s1=s1, s2=other):
            self.assertTrue(isEquivalent(s1, {"type": "object", **other}))

    def test_enum(self):
        self.check({"enum": ["a", "b", 1]}, {
            "properties": {"a": {}, "b": {}}, "additionalProperties": False})
        self.check({"const": "a"}, {
            "properties": {"a": {"type": "null"}},
            "additionalProperties": False},
            additionalProperties={"type": "null"})

    def test_pattern(self):
        self.check({"pattern": "^a"}, {
            "patternProperties": {"^a": {}}, "additionalProperties": False})
        self.check({"not": {"pattern": "^a"}},
                   {"patternProperties": {"^a": {"not": {}}}})

    def test_length(self):
        self.check({"minLength": 2, "maxLength": 3},
                   {"patternProperties": {"^(.{0,1}|.{4,})$": {"not": {}}}})

    def test_union(self):
        self.check({"anyOf": [{"maxLength": 1}, {"minLength": 3}]},
                   {"patternProperties": {"^..$": {"not": {}}}})

    def test_trivial(self):
        for names in (True, {}, {"type": "string"}, {"minimum": 3}):
            self.check(names, {})
        for names in (False, {"type": "integer"}):
            self.check(names, {"maxProperties": 0})

    def test_required(self):
        s = {"type": "object", "propertyNames": {"maxLength": 3},
             "required": ["size"]}
        self.assertTrue(isSubschema(s, {"not": {}}))

    def test_all_types(self):
        self.assertTrue(isSubschema(
            {"type": "string"}, {"propertyNames": {"maxLength": 3}}))

    def test_long(self):
        s1, s2 = ({"type": "object", "propertyNames": {"maxLength": i}}
                  for i in (63, 64))
        self.assertTrue(isSubschema(s1, s2))
        self.assertFalse(isSubschema(s2, s1))

    def test_forbidden_names_remain_forbidden(self):
        names = {"propertyNames": {"maxLength": 3}}
        parts = [names, {"additionalProperties": {"type": "integer"}},
                 {"patternProperties": {"^.{4}": {"type": "integer"},
                                        "^b": {}}}]
        for i in range(3):
            self.assertTrue(isSubschema(
                {"type": "object", "allOf": parts[i:] + parts[:i]},
                {"type": "object", **names}))
