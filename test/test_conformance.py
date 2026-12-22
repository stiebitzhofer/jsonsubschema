'''
Runs the language-independent test data in the directory conformance.
'''

import itertools
import json
import unittest
from pathlib import Path

import jsonschema

from jsonsubschema import explainSubschema, isEquivalent, isSubschema
from jsonsubschema.api import prepare_operand
from jsonsubschema.exceptions import _UnsupportedCase

CONFORMANCE = Path(__file__).parent.parent / "conformance"
COFFEE = CONFORMANCE / "coffee"


def load(*path):
    return json.loads(COFFEE.joinpath(*path).read_text(encoding="utf-8"))


class TestCoffee(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.chain = load("chain.json")
        cls.schemas = {p.name: load("schemas", p.name)
                       for p in sorted((COFFEE / "schemas").iterdir())}
        cls.documents = {p.name: load("documents", p.name)
                         for p in sorted((COFFEE / "documents").iterdir())}

    def is_valid(self, document, schema):
        return jsonschema.Draft201909Validator(
            self.schemas[schema]).is_valid(self.documents[document])

    def test_schemas(self):
        for name, schema in self.schemas.items():
            with self.subTest(name):
                jsonschema.Draft201909Validator.check_schema(schema)

    def test_documents(self):
        self.assertEqual({i["document"] for i in self.chain["documents"]},
                         set(self.documents))
        for i in self.chain["documents"]:
            with self.subTest(i["document"]):
                self.assertEqual(
                    self.is_valid(i["document"], i["schema"]), i["valid"])

    def test_assertions(self):
        for i in self.chain["assertions"]:
            with self.subTest(lhs=i["lhs"], rhs=i["rhs"]):
                self.assertIs(
                    isSubschema(self.schemas[i["lhs"]],
                                self.schemas[i["rhs"]]),
                    i["isSubschema"], i["reason"])

    def test_reasons(self):
        for i in self.chain["assertions"]:
            if "reasons" in i:
                with self.subTest(lhs=i["lhs"], rhs=i["rhs"]):
                    reasons = explainSubschema(self.schemas[i["lhs"]],
                                               self.schemas[i["rhs"]])
                    self.assertEqual(
                        [{k: j[k] for k in ("field", "path", "basePath", "rule")}
                         for j in reasons], i["reasons"])

    def test_reflexive(self):
        for name, schema in self.schemas.items():
            with self.subTest(name):
                self.assertTrue(isEquivalent(schema, schema))

    def test_documents_agree_with_all_pairs(self):
        # Prepare each schema only once, as this takes most of the time.
        prepared = {k: prepare_operand(v, k) for k, v in self.schemas.items()}
        covered = {(i["lhs"], i["rhs"]) for i in self.chain["assertions"]}
        for lhs, rhs in itertools.permutations(self.schemas, 2):
            if (lhs, rhs) in covered:
                continue
            counterexamples = [d for d in self.documents if self.is_valid(d, lhs)
                               and not self.is_valid(d, rhs)]
            if counterexamples:
                with self.subTest(lhs=lhs, rhs=rhs):
                    self.assertFalse(prepared[lhs].isSubtype(prepared[rhs]),
                                     counterexamples)


class TestPairs(unittest.TestCase):

    def test_pairs(self):
        pairs = json.loads(
            (CONFORMANCE / "pairs.json").read_text(encoding="utf-8"))
        for i in pairs:
            with self.subTest(lhs=i["lhs"], rhs=i["rhs"]):
                try:
                    result = isSubschema(i["lhs"], i["rhs"])
                except _UnsupportedCase:
                    result = "unsupported"
                self.assertEqual(result, i["isSubschema"])
