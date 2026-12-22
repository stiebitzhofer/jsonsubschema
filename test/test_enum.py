'''
Created on June 3, 2019
@author: Andrew Habib
'''

import unittest

from jsonsubschema import isEquivalent, isSubschema


class TestEnum(unittest.TestCase):

    def test_enum_simple1(self):
        s1 = {'enum': [1]}
        s2 = {'enum': [1, 2]}

        with self.subTest('LHS < RHS'):
            self.assertTrue(isSubschema(s1, s2))
        with self.subTest('LHS > RHS'):
            self.assertFalse(isSubschema(s2, s1))

    def test_enum_simple2(self):
        s1 = {'enum': [True]}
        s2 = {'enum': [1, 2]}

        with self.subTest('LHS < RHS'):
            self.assertFalse(isSubschema(s1, s2))
        with self.subTest('LHS > RHS'):
            self.assertFalse(isSubschema(s2, s1))

    def test_enum_simple3(self):
        s1 = {'type': 'integer', 'enum': [1, 2]}
        s2 = {'type': 'boolean', 'enum': [True]}

        with self.subTest('LHS < RHS'):
            self.assertFalse(isSubschema(s1, s2))
        with self.subTest('LHS > RHS'):
            self.assertFalse(isSubschema(s2, s1))

    def test_enum_simple4(self):
        s1 = {'enum': ['1', 2]}
        s2 = {'enum': [1, '2']}

        with self.subTest('LHS < RHS'):
            self.assertFalse(isSubschema(s1, s2))
        with self.subTest('LHS > RHS'):
            self.assertFalse(isSubschema(s2, s1))

    def test_enum_uninhabited1(self):
        s1 = {'type': 'string', 'enum': [1, 2]}
        s2 = {'type': 'string'}

        with self.subTest('LHS < RHS'):
            self.assertTrue(isSubschema(s1, s2))
        with self.subTest('LHS > RHS'):
            self.assertFalse(isSubschema(s2, s1))

    def test_enum_uninhabited2(self):
        s1 = {'type': 'string', 'enum': [0, 1]}
        s2 = {'type': 'boolean', 'enum': [0]}

        with self.subTest('LHS < RHS'):
            self.assertTrue(isSubschema(s1, s2))
        with self.subTest('LHS > RHS'):
            self.assertTrue(isSubschema(s2, s1))

    @unittest.skip("jsonschema.exceptions.SchemaError: [] is too short (enum)")
    def test_enum_uninhabited3(self):
        s1 = {'enum': []}
        s2 = {'type': 'boolean'}

        with self.subTest('LHS < RHS'):
            self.assertTrue(isSubschema(s1, s2))
        with self.subTest('LHS > RHS'):
            self.assertFalse(isSubschema(s2, s1))

    @unittest.skip("jsonschema.exceptions.SchemaError: [] is too short (enum)")
    def test_enum_uninhabited4(self):
        s1 = {'enum': []}
        s2 = {'not': {}}

        with self.subTest('LHS < RHS'):
            self.assertTrue(isSubschema(s1, s2))
        with self.subTest('LHS > RHS'):
            self.assertTrue(isSubschema(s2, s1))

    def test_enum_regex_string(self):
        s1 = {'enum': ['^*']}
        s2 = {'enum': ['^^']}

        with self.subTest('LHS < RHS'):
            self.assertFalse(isSubschema(s1, s2))
        with self.subTest('LHS > RHS'):
            self.assertFalse(isSubschema(s2, s1))


class TestCompositeEnum(unittest.TestCase):

    def test_array(self):
        s1 = {'enum': [[]]}
        s2 = {'type': 'array'}
        self.assertTrue(isSubschema(s1, s2))
        self.assertFalse(isSubschema(s2, s1))
        self.assertTrue(isEquivalent(s1, {'type': 'array', 'maxItems': 0}))

    def test_object(self):
        s1 = {'enum': [{'foo': 1}]}
        s2 = {'type': 'object'}
        self.assertTrue(isSubschema(s1, s2))
        self.assertFalse(isSubschema(s2, s1))
        self.assertTrue(isSubschema(
            s1, {'properties': {'foo': {'type': 'integer'}}, 'required': ['foo']}))
        self.assertFalse(isSubschema(s1, {'enum': [{'foo': 2}]}))
        self.assertFalse(isSubschema(s1, {'enum': [{'foo': 1, 'bar': 1}]}))
        self.assertFalse(isSubschema(s1, {'enum': [{'foo': True}]}))

    def test_nested(self):
        s = {'enum': [{'languages': ['en', 'de']}]}
        self.assertTrue(isSubschema(s, {'properties': {
            'languages': {'type': 'array', 'items': {'type': 'string'}}}}))
        self.assertFalse(isSubschema(s, {'enum': [{'languages': ['de', 'en']}]}))

    def test_mixed(self):
        s = {'enum': [1, 'a', [1], {'a': 1}]}
        self.assertTrue(isEquivalent(s, {'enum': [{'a': 1}, [1], 'a', 1]}))
        self.assertTrue(isSubschema({'enum': [[1], 1]}, s))
        self.assertFalse(isSubschema({'enum': [[1], 2]}, s))

    def test_other_keywords(self):
        s = {'enum': [[], ['a'], ['2031-01-31'], 1], 'type': 'array',
             'minItems': 1, 'items': {'format': 'date'}}
        self.assertTrue(isEquivalent(s, {'enum': [['2031-01-31']]}))
