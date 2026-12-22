import unittest

from jsonsubschema import isSubschema
from jsonsubschema.exceptions import UnsupportedEnumCanonicalization


class TestConst(unittest.TestCase):
    def test_const_equal_num(self) -> None:
        s1 = {"const": 1}
        s2 = {"const": 1}

        with self.subTest("LHS < RHS"):
            assert isSubschema(s1, s2)
        with self.subTest("LHS > RHS"):
            assert isSubschema(s2, s1)

    def test_const_equal_str(self) -> None:
        s1 = {"const": "a"}
        s2 = {"const": "a"}

        with self.subTest("LHS < RHS"):
            assert isSubschema(s1, s2)
        with self.subTest("LHS > RHS"):
            assert isSubschema(s2, s1)

    def test_const_vs_enum(self) -> None:
        s1 = {"const": 1}
        s2 = {"enum": [1, 2]}

        with self.subTest("LHS < RHS"):
            assert isSubschema(s1, s2)
        with self.subTest("LHS > RHS"):
            assert not isSubschema(s2, s1)

    def test_const_vs_wrong_enum(self) -> None:
        s1 = {"const": 1}
        s2 = {"enum": [2, 3]}

        with self.subTest("LHS < RHS"):
            assert not isSubschema(s1, s2)
        with self.subTest("LHS > RHS"):
            assert not isSubschema(s2, s1)

    def test_const_vs_type(self) -> None:
        s1 = {"const": 1}
        s2 = {"type": "integer"}

        with self.subTest("LHS < RHS"):
            assert isSubschema(s1, s2)
        with self.subTest("LHS > RHS"):
            assert not isSubschema(s2, s1)

    def test_const_vs_wrong_type(self) -> None:
        s1 = {"const": 1}
        s2 = {"type": "string"}

        with self.subTest("LHS < RHS"):
            assert not isSubschema(s1, s2)
        with self.subTest("LHS > RHS"):
            assert not isSubschema(s2, s1)

    def test_const_type_mix(self) -> None:
        s1 = {"const": "1"}
        s2 = {"const": 1}

        with self.subTest("LHS < RHS"):
            assert not isSubschema(s1, s2)
        with self.subTest("LHS > RHS"):
            assert not isSubschema(s2, s1)

    def test_enum_uninhabited1(self) -> None:
        s1 = {"type": "string", "const": 1}
        s2 = {"type": "string"}

        with self.subTest("LHS < RHS"):
            assert isSubschema(s1, s2)
        with self.subTest("LHS > RHS"):
            assert not isSubschema(s2, s1)

    def test_enum_uninhabited2(self) -> None:
        s1 = {"type": "string", "const": 1}
        s2 = {"type": "boolean", "const": 1}

        with self.subTest("LHS < RHS"):
            assert isSubschema(s1, s2)
        with self.subTest("LHS > RHS"):
            assert isSubschema(s2, s1)


class TestEnumNotSupported(unittest.TestCase):
    def test_array(self) -> None:
        s1 = {"const": []}
        s2 = {"type": "array"}

        with self.subTest():
            self.assertRaises(UnsupportedEnumCanonicalization, isSubschema, s1, s2)

        with self.subTest():
            self.assertRaises(UnsupportedEnumCanonicalization, isSubschema, s2, s1)

    def test_object(self) -> None:
        s1 = {"const": {}}
        s2 = {"type": "object"}

        with self.subTest():
            self.assertRaises(UnsupportedEnumCanonicalization, isSubschema, s1, s2)

        with self.subTest():
            self.assertRaises(UnsupportedEnumCanonicalization, isSubschema, s2, s1)


class TestConstNumbers(unittest.TestCase):

    def test_integer_valued_number(self) -> None:
        for s in [{"type": "number", "const": 2},
                  {"type": "number", "enum": [2, 4]}]:
            with self.subTest(schema=s):
                self.assertTrue(isSubschema(s, s))
                self.assertTrue(isSubschema(s, {"type": "integer"}))
                self.assertFalse(isSubschema({"type": "number"}, s))
        self.assertFalse(isSubschema({"type": "number", "enum": [2, 3.5]},
                                     {"type": "integer"}))

    def test_zero_is_not_false(self) -> None:
        self.assertTrue(isSubschema({"type": "integer", "enum": [0, False]},
                                    {"const": 0}))

    def test_const_and_enum(self) -> None:
        self.assertTrue(isSubschema({"const": 1, "enum": [1, 2]},
                                    {"const": 1}))
