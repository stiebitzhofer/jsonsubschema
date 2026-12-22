'''
Created on May 24, 2019
@author: Andrew Habib
'''


import fractions
import json
import math
import numbers
import sys

import jsonschema

import jsonsubschema.config as config
import jsonsubschema._constants as definitions
from jsonsubschema._numeric import to_fraction


def is_str(i):
    return isinstance(i, str)


def is_int(i):
    if isinstance(i, bool):
        return False
    return isinstance(i, int)


def is_int_equiv(i):
    if isinstance(i, bool):
        return False
    return isinstance(i, int) or (isinstance(i, float) and float(i).is_integer())


# def is_float(i):
#     return isinstance(i, float)


def is_num(i):
    if isinstance(i, bool):
        return False
    return isinstance(i, numbers.Number)


def is_bool(i):
    return isinstance(i, bool)


# def is_null(i):
#     isinstance(i, type(None))


def is_list(i):
    return isinstance(i, list)


def is_dict(i):
    return isinstance(i, dict)


# def is_empty_dict_or_none(i):
#     return i == {} or i == None


# def is_dict_or_true(i):
#     return isinstance(i, dict) or i == True


def validate_schema(s):
    return config.VALIDATOR.check_schema(s)


def _multiple_of(validator, factor, instance, schema):
    # Unlike the original, do not suffer from float rounding.
    if is_num(instance) and math.isfinite(instance) \
            and to_fraction(instance) % to_fraction(factor) != 0:
        yield jsonschema.ValidationError(
            f"{instance!r} is not a multiple of {factor!r}")


# Integers are a matter of value in our type system, i.e., 1.0 is an integer.
_EnumValidator = jsonschema.validators.extend(
    jsonschema.Draft4Validator,
    validators={
        "multipleOf": _multiple_of,
        **{k: jsonschema.Draft201909Validator.VALIDATORS[k]
           for k in ("contains", "propertyNames")}},
    type_checker=jsonschema.Draft4Validator.TYPE_CHECKER.redefine(
        "integer", lambda _, instance: is_int_equiv(instance)))


def get_valid_enum_vals(enum, s):
    validator = _EnumValidator(s)
    return [i for i in enum if validator.is_valid(i)]


def get_json_type(value):
    if is_int_equiv(value):
        return "integer"
    return definitions.PyTypesToJtypes[type(value)]


def get_typed_enum_vals(enum, t):
    return [i for i in enum if get_json_type(i) == t]


def print_db(*args):
    if config.PRINT_DB:
        if args:
            print("".join(str(arg) + " " for arg in args))
        else:
            print()


# def one(iterable):
#     for i in range(len(iterable)):
#         if iterable[i]:
#             return not (any(iterable[:i]) or any(iterable[i+1:]))
#     return False

def float_gcd(a, b):
    # fractions.gcd used to kind-of-work but was removed in Python 3.9.
    # math.gcd still exists but only for integers.
    # This reuses the fractions.gcd logic but refines it by re-interpreting
    # the floats as fractions.
    # This is far from perfect but gives the expected result in more cases.
    fa = fractions.Fraction(str(a))
    fb = fractions.Fraction(str(b))
    while fb:
        fa, fb = fb, fa % fb
    return float(fa)


# def decrementFloat(f):
#     if f == 0.0:
#         return sys.float_info.min
#     m, e = math.frexp(f)
#     return math.ldexp(m - sys.float_info.epsilon / 2, e)


# def incrementFloat(f):
#     if f == 0.0:
#         return sys.float_info.min
#     m, e = math.frexp(f)
#     return math.ldexp(m + sys.float_info.epsilon / 2, e)


def load_json_file(path, msg=None):
    with open(path, "r") as fh:
        try:
            return json.load(fh)
        except Exception as e:
            exit_with_msg(msg, e)


def exit_with_msg(msg, e=None):
    print("Message:", msg, ";", "Exception:", e)
    sys.exit(1)
