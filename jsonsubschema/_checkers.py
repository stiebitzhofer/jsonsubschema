'''
Created on June 24, 2019
@author: Andrew Habib
'''

import itertools

import portion as I

import jsonsubschema.config as config

import jsonsubschema._constants as definitions
import jsonsubschema._formats as formats
import jsonsubschema._regex as regex
import jsonsubschema._utils as utils
from jsonsubschema._memo import memoized, unique
from jsonsubschema._numeric import NumberSet, from_fraction, to_fraction
from jsonsubschema._utils import print_db
from jsonsubschema.exceptions import (
    _UnsupportedCase,
    UnsupportedKeyword,
    UnsupportedNegatedArray,
    UnsupportedNegatedNumber,
    UnsupportedNegatedObject,
    UnsupportedRegex
)


# Assume that a union does not cover a schema if we need more cases than that.
MAX_CASES = 200
# Likewise for more dependencies than that, if they are relevant.
MAX_DEPENDENCIES = 6
# Negating the schema of each item is limited to that many.
MAX_NEGATED_ITEMS = 16
# Alternatives of a union are disregarded if there are more formats than that.
MAX_FORMATS = 8


class UninhabitedMeta(type):

    def __call__(cls, *args, **kwargs):
        def create():
            obj = type.__call__(cls, *args, **kwargs)
            obj.updateInternalState()
            obj.isUninhabited()
            return obj
        return unique(cls, JSONschema, create, (args, kwargs))


class JSONschema(dict, metaclass=UninhabitedMeta):

    def __init__(self, *args, **kwargs):

        super().__init__(*args, **kwargs)

        # Schemas are validated before and after canonicalization. Doing so
        # again for each intermediate result would dominate the run time.

        # Instead of adding enum at every child constructor,
        # do it here once and fir all.
        if "enum" in self:
            self.enum = self["enum"]

    def updateInternalState(self):
        pass

    def isBoolean(self):
        return self.keys() & definitions.Jconnectors

    def hasEnum(self):
        return "enum" in self.keys() or hasattr(self, "enum")

    def isUninhabited(self):
        # Don't store uninhabited key,
        # but rather re-check on the fly to
        # get an updated results based on the
        # current internal state.
        uninhabited = self._isUninhabited()  # and (
        # "enum" in self and not self["enum"])
        if config.WARN_UNINHABITED and uninhabited:
            print("Found an uninhabited type at: ", type(self), self)
        return uninhabited

    @memoized
    def meet(self, s):
        #
        # if self == s or is_top(s):
        if is_top(s) or self == s:
            return self
        #
        if is_top(self):
            return s
        #
        if is_bot(self) or is_bot(s):
            return JSONbot()
        #
        ret = self._meet(s)
        #
        # if self.hasEnum() or s.hasEnum():
        #     enum = JSONschema.meet_enum(self, s)
        #     if enum:
        #         ret.enum = ret["enum"] = enum
        #         # ret["enum"] = list(enum)
        #         # ret.enum = ret["enum"]
        #     # instead of returning uninhabited type, return bot
        #     else:
        #         return JSONbot()
        #
        return ret

    # @staticmethod
    # def meet_enum(s1, s2):
        # enum = set(s1.get("enum", [])) | set(s2.get("enum", []))
        # valid_enum1 = utils.get_valid_enum_vals(enum, s1)
        # valid_enum2 = utils.get_valid_enum_vals(enum, s2)
        # return set(valid_enum1) & set(valid_enum2)
        # return list(valid_enum1) + list(valid_enum2)

    def meet_handle_rhs(self, s, meet_cb):

        if s.type == "anyOf":
            return JSONanyOf._meetAnyOf(s, self)

        else:
            return meet_cb(self, s)

    def join(self, s):
        return JSONanyOfFactory({"anyOf": [self, s]})

    def _merge(self, s):
        ''' A single schema of the same kind for the union of both, or None if
            there is none, or if it is not worth finding out. '''
        return None

    @memoized
    def isSubtype(self, s):
        #
        # if self == s or is_bot(self) or is_top(s):
        if is_bot(self) or is_top(s) or self == s:
            return True
        #
        if is_bot(s):
            return False
        #
        if is_top(self):
            # The union of all types may still cover everything.
            return s.type == "anyOf" \
                and all(t.isSubtype(s) for t in get_default_types_except())
        #
        return self.subtype_enum(s) and self._isSubtype(s)

    def isSubtype_of_union(self, alternatives):
        ''' Whether the alternatives cover this schema together. '''
        budget = itertools.count()

        def is_covered(rest, alternatives):
            if next(budget) > MAX_CASES:
                return False
            if any(rest._isSubtype(i) for i in alternatives):
                return True
            try:
                return is_covered_by_cases(rest, alternatives)
            except _UnsupportedCase:
                return False

        def is_covered_by_cases(rest, alternatives):
            alternatives = [i for i in alternatives if not is_bot(rest.meet(i))]
            if len(alternatives) < 2:
                return False
            # Consider what remains without one of the alternatives.
            for index, i in enumerate(alternatives):
                try:
                    complement = negate(i.relax(rest))
                except _UnsupportedCase:
                    continue
                others = alternatives[:index] + alternatives[index + 1:]
                # The first case that is not covered decides.
                cases = (rest.meet(j) for j in complement.anyOf
                         if j.type == rest.type)
                return all(is_bot(case) or all(
                    is_covered(j, others) for j in alternatives_of(case))
                    for case in cases)
            return False

        return is_covered(
            self, [i for i in alternatives if i.type == self.type])

    def relax(self, s):
        ''' An equivalent schema as far as only instances of s are concerned.
            It may be negatable if this schema is not. '''
        return self

    def subtype_enum(self, s):
        if self.hasEnum():
            valid_enum = utils.get_valid_enum_vals(self.enum, s)
            # no need to check individual elements
            # as enum values are unique by definition
            if len(valid_enum) == len(self.enum):
                return True
            else:
                return False
        else:
            return True

    def isSubtype_handle_rhs(self, s, isSubtype_cb):

        if s.isBoolean():
            if s.type == "anyOf":
                return any(isSubtype_cb(self, i) for i in s.anyOf)

            # elif s.type == "allOf":
            #     return all(isSubtype_cb(self, i) for i in s.allOf)
            # elif s.type == "oneOf":
            #     return utils.one(isSubtype_cb(self, i) for i in s.oneOf)
            # elif s.type == "not":
            #     # TODO
            #     print("No handling of 'not' on rhs yet.")
            #     return None
        # else:
        return isSubtype_cb(self, s)


class JSONtop(JSONschema):
    def __init__(self):
        super().__init__({})
        self.type = "top"

    def _isUninhabited(self):
        return False

    def _meet(self, s):
        return s

    def _isSubtype(self, s):

        def _isTopSubtype(s1, s2):
            if is_top(s2):
                return True
            return False

        super().isSubtype_handle_rhs(s, _isTopSubtype)

    def __eq__(self, s):
        if is_top(s):
            return True
        else:
            return False

    def __repr__(self):
        return "JSON_TOP"

    def __bool__(self):
        return True


def is_top(obj):
    return obj is True or obj == {} or isinstance(obj, JSONtop)


class JSONbot(JSONschema):
    def __init__(self):
        super().__init__({"not": {}})
        self.type = "bot"

    def _isUninhabited(self):
        return True

    def _meet(self, s):
        return self

    def _isSubtype(self, s):

        def _isBotSubtype(s1, s2):
            if is_bot(s2):
                return True
            return False

        super().isSubtype_handle_rhs(s, _isBotSubtype)

    def __eq__(self, s):
        if is_bot(s):
            return True
        else:
            return False

    def __repr__(self):
        return "JSON_BOT"

    def __bool__(self):
        return False


def is_bot(obj):
    return obj is False \
        or (utils.is_dict(obj) and obj.get("not") == {}) \
        or isinstance(obj, JSONbot) \
        or (isinstance(obj, JSONschema) and obj.isUninhabited())


class JSONTypeString(JSONschema):

    def __init__(self, s):
        super().__init__(s)
        self.type = self["type"] = "string"
        self.minLength = self.get("minLength", 0)
        self.maxLength = self.get("maxLength", I.inf)
        # None if there is no restriction.
        self.pattern = regex.from_json_pattern(s["pattern"]) \
            if "pattern" in s else None
        # There can only be one format in a schema. Combinations are expressed
        # by allOf, see from_formats.
        required = [i["format"] for i in [s, *s.get("allOf", [])]
                    if "format" in i]
        excluded = [i["not"]["format"] for i in s.get("allOf", [])
                    if "not" in i]
        self.required_formats, self.excluded_formats = \
            formats.simplify(required, excluded)

    @property
    def has_formats(self):
        return bool(self.required_formats or self.excluded_formats)

    @staticmethod
    def from_formats(required, excluded):
        ''' The keywords that express the given formats. '''
        required, excluded = formats.simplify(required, excluded)
        conjuncts = [{"format": i} for i in sorted(required)] \
            + [{"not": {"format": i}} for i in sorted(excluded)]
        if len(conjuncts) == 1 and required:
            return conjuncts[0]
        return {"allOf": conjuncts} if conjuncts else {}

    def _isUninhabited(self):
        return self.minLength > self.maxLength
        # Strings can also be uninhabited because of their pattern. But this
        # is deferred to the actual subtype check for performance.

    def updateInternalState(self):
        self.interval = I.closed(self.minLength, self.maxLength)

    def _meet(self, s):

        def _meetString(s1, s2):
            if s2.type == "string":
                required = s1.required_formats | s2.required_formats
                excluded = s1.excluded_formats | s2.excluded_formats
                if not formats.is_consistent(required, excluded):
                    return JSONbot()
                ret = JSONTypeString.from_formats(required, excluded)
                if s1.hasEnum() or s2.hasEnum():
                    # Testing the values is cheaper than automata.
                    if not s1.hasEnum():
                        s1, s2 = s2, s1
                    return s1.restrict_enum(s2, ret)
                mn = max(s1.minLength, s2.minLength)
                if mn > 0:
                    ret["minLength"] = mn
                mx = min(s1.maxLength, s2.maxLength)
                if utils.is_num(mx):
                    ret["maxLength"] = mx
                pattern = regex.meet(s1.pattern, s2.pattern)
                if pattern is not None:
                    if s1.pattern != s2.pattern and regex.is_empty(pattern):
                        return JSONbot()
                    ret["pattern"] = regex.to_json_pattern(pattern)
                return JSONTypeString(ret)
            else:
                return JSONbot()

        return super().meet_handle_rhs(s, _meetString)

    def _merge(self, s):
        if s.type != "string" or self.has_formats or s.has_formats:
            return None
        if self.pattern is None and s.pattern is None:
            if self.minLength - 1 > s.maxLength \
                    or s.minLength - 1 > self.maxLength:
                return None
            ret = {}
            mn = min(self.minLength, s.minLength)
            if mn > 0:
                ret["minLength"] = mn
            mx = max(self.maxLength, s.maxLength)
            if utils.is_num(mx):
                ret["maxLength"] = mx
            return JSONTypeString(ret)

        everything = I.closed(0, I.inf)
        if any(i.interval != everything
               or isinstance(i.pattern, regex.OpaqueRegex) for i in (self, s)):
            return None
        pattern = regex.join(self.pattern, s.pattern)
        ret = {}
        if pattern is not None:
            ret["pattern"] = regex.to_json_pattern(pattern)
        if self.hasEnum() and s.hasEnum():
            ret["enum"] = sorted({*self.enum, *s.enum})
        return JSONTypeString(ret)

    def accepts(self, value, required=(), excluded=()):
        ''' Whether a value is valid, or None if this is unknown. It is known
            to have the required formats, but not the excluded ones. '''
        length_and_pattern = {
            k: self[k] for k in ("minLength", "maxLength", "pattern")
            if k in self}
        if not utils.get_valid_enum_vals([value], length_and_pattern):
            return False
        ret = True
        for name in {*self.required_formats, *self.excluded_formats}:
            if any(formats.includes(name, i) for i in required):
                has_format = True
            elif any(formats.includes(i, name) for i in excluded) \
                    or any(formats.are_disjoint(i, name) for i in required):
                has_format = False
            else:
                has_format = formats.has_format(value, name)
            if has_format is None:
                ret = None
            elif has_format != (name in self.required_formats):
                return False
        return ret

    def restrict_enum(self, s, all_formats):
        ''' The values of the enum that are valid according to s. The given
            keywords express the formats of both. '''
        results = {i: s.accepts(
            i, self.required_formats, self.excluded_formats)
            for i in self.enum}
        values = [i for i in self.enum if results[i] is not False]
        if not values:
            return JSONbot()
        ret = {"enum": values, "pattern": regex.literals(values)}
        if self.has_formats or None in results.values():
            ret.update(all_formats)
        return JSONTypeString(ret)

    def subtype_enum(self, s):
        if not self.hasEnum():
            return True
        others = [i for i in (s.anyOf if s.type == "anyOf" else [s])
                  if i.type == "string"]
        return all(any(i.accepts(
            value, self.required_formats, self.excluded_formats)
            for i in others) for value in self.enum)

    def _isSubtype(self, s):
        if self.hasEnum():
            # Already checked by isSubtype.
            return s.type in ("string", "anyOf")

        # Several alternatives can cover the strings together.
        others = [i for i in (s.anyOf if s.type == "anyOf" else [s])
                  if i.type == "string"]
        unsupported = None
        for active in self._cases_by_format(others):
            if any(self.interval in i.interval
                   and (i.pattern is None or i.pattern == self.pattern)
                   for i in active):
                continue
            if not active:
                return False

            translated = [i for i in active
                          if not isinstance(i.pattern, regex.OpaqueRegex)]
            if self._is_covered_by(translated):
                continue
            if len(translated) == len(active):
                return False
            unsupported = next(
                i.pattern.pattern for i in active if i not in translated)
        if unsupported is not None:
            raise UnsupportedRegex(unsupported)
        return True

    def _cases_by_format(self, others):
        ''' The alternatives whose formats comply, for each combination of
            formats that strings of this schema can have. '''
        names, considered = set(), []
        for i in others:
            required = names | {*i.required_formats, *i.excluded_formats}
            if len(required) <= MAX_FORMATS:
                names = required
                considered.append(i)
        names = sorted(names)
        for has_format in itertools.product((True, False), repeat=len(names)):
            required = {i for i, j in zip(names, has_format) if j}
            excluded = {i for i, j in zip(names, has_format) if not j}
            if formats.is_consistent(required | self.required_formats,
                                     excluded | self.excluded_formats):
                yield [i for i in considered
                       if i.required_formats <= required
                       and i.excluded_formats <= excluded]

    def _has_simple_counterexample(self, others):
        ''' Try some strings, as automata of long patterns are expensive. '''
        for i in ("", "a", "0", " ", "-", "A b"):
            i = i.ljust(min(self.minLength, 1000), i[-1:] or "a")
            if len(i) in self.interval and regex.matches_json_pattern(
                    self.get("pattern"), i) and not any(
                    len(i) in j.interval and regex.matches_json_pattern(
                        j.get("pattern"), i) for j in others):
                return True
        return False

    def _is_covered_by(self, others):
        if self._has_simple_counterexample(others):
            return False
        # Between any two adjacent bounds, only the patterns matter.
        starts = {self.minLength}
        for i in others:
            starts.update([i.minLength, i.maxLength + 1]
                          if i.maxLength != I.inf else [i.minLength])
        starts = sorted(i for i in starts if i in self.interval)
        for start, following in itertools.zip_longest(starts, starts[1:]):
            end = self.maxLength if following is None else following - 1
            active = [i for i in others if start in i.interval]
            if any(i.pattern is None for i in active):
                continue
            uncovered = regex.to_automaton(self.pattern)
            for i in active:
                uncovered = uncovered.difference(regex.to_automaton(i.pattern))
            if regex.accepts_length(
                    uncovered, start, None if end == I.inf else end):
                return False
        return True

    @staticmethod
    def neg(s):
        s = JSONTypeString(s)
        negated = get_default_types_except("string")

        if s.minLength > 0:
            negated.append(JSONTypeString({"maxLength": s.minLength - 1}))
        if s.maxLength != I.inf:
            negated.append(JSONTypeString({"minLength": s.maxLength + 1}))
        if s.pattern is not None:
            pattern = regex.complement(s.pattern)
            if not regex.is_empty(pattern):
                negated.append(JSONTypeString(
                    {"pattern": regex.to_json_pattern(pattern)}))
        for i in sorted(s.required_formats):
            negated.append(JSONTypeString(
                JSONTypeString.from_formats([], [i])))
        for i in sorted(s.excluded_formats):
            negated.append(JSONTypeString({"format": i}))

        return JSONanyOfFactory({"anyOf": negated})


class JSONTypeNumeric(JSONschema):
    ''' Integers and numbers. All operations rely on the set of numbers that
        is described by the schema, see _numeric.py. '''

    # The integers are the multiples of 1.
    base_factor = None

    def __init__(self, s):
        super().__init__(s)
        self.type = self["type"] = self.type_name

    def updateInternalState(self):
        minimum = to_fraction(self.get("minimum", -I.inf))
        maximum = to_fraction(self.get("maximum", I.inf))
        interval = I.closed(minimum, maximum)
        if self.get("exclusiveMinimum", False):
            interval &= I.open(minimum, I.inf)
        if self.get("exclusiveMaximum", False):
            interval &= I.open(-I.inf, maximum)

        # Negating multipleOf leads to a "not" next to the numeric keywords.
        excluded = self.get("not", {})
        excluded = [to_fraction(i["multipleOf"])
                    for i in excluded.get("anyOf", [excluded]) if i]

        factor = to_fraction(self.get("multipleOf"))
        if factor == I.inf:  # only 0 is a multiple
            interval, factor = interval & I.singleton(0), None

        self.numbers = NumberSet(
            interval, factor, excluded
        ).meet(NumberSet(I.open(-I.inf, I.inf), self.base_factor))
        self.uninhabited = self.numbers.is_empty()

    def _isUninhabited(self):
        return self.uninhabited

    @staticmethod
    def from_numbers(numbers):
        ''' The schema for a set of numbers. '''
        if numbers.is_empty():
            return JSONbot()

        ret = {}
        interval, factor = numbers.interval, numbers.factor
        if interval.lower != -I.inf:
            ret["minimum"] = from_fraction(interval.lower)
            if interval.left == I.OPEN:
                ret["exclusiveMinimum"] = True
        if interval.upper != I.inf:
            ret["maximum"] = from_fraction(interval.upper)
            if interval.right == I.OPEN:
                ret["exclusiveMaximum"] = True
        if factor is not None and factor != 1:
            ret["multipleOf"] = from_fraction(factor)
        if numbers.excluded:
            excluded = [{"multipleOf": from_fraction(e)}
                        for e in sorted(numbers.excluded)]
            ret["not"] = excluded[0] if len(excluded) == 1 \
                else {"anyOf": excluded}

        if factor is not None and factor.denominator == 1:
            return JSONTypeInteger(ret)
        return JSONTypeNumber(ret)

    def _meet(self, s):

        def _meetNumeric(s1, s2):
            if s2.type not in definitions.Jnumeric:
                return JSONbot()
            # Only NaN and infinity are still represented by an enum.
            for i, j in [(s1, s2), (s2, s1)]:
                if i.hasEnum():
                    return i if i.subtype_enum(j) else JSONbot()
            return JSONTypeNumeric.from_numbers(s1.numbers.meet(s2.numbers))

        return super().meet_handle_rhs(s, _meetNumeric)

    def _merge(self, s):
        if s.type not in definitions.Jnumeric or self.hasEnum() or s.hasEnum():
            return None
        n1, n2 = self.numbers, s.numbers
        if n1.interval in n2.interval and n1.is_subset([n2]):
            return s
        if n2.interval in n1.interval and n2.is_subset([n1]):
            return self
        if n1.factor == n2.factor and n1.excluded == n2.excluded:
            joined = n1.interval | n2.interval
            merged = NumberSet(joined.enclosure, n1.factor, n1.excluded)
            if joined.atomic:
                return JSONTypeNumeric.from_numbers(merged)
            # There may be a gap without any multiple of the factor.
            gap = joined.enclosure - joined
            if n1.factor is not None and gap.upper - gap.lower <= n1.factor \
                    and NumberSet(gap, n1.factor).is_empty():
                return JSONTypeNumeric.from_numbers(merged)
        return None

    def _isSubtype(self, s):
        if self.hasEnum():
            # Already checked by isSubtype.
            return True
        candidates = s.anyOf if s.type == "anyOf" else [s]
        # A set of numbers can be covered by several alternatives together.
        return self.numbers.is_subset(
            [i.numbers for i in candidates
             if i.type in definitions.Jnumeric and not i.hasEnum()])

    @staticmethod
    def neg(s):
        s = typeToConstructor[s["type"]](s)
        if s.hasEnum():
            raise UnsupportedNegatedNumber(schema=s)
        negated = get_default_types_except("number", "integer")
        negated.extend(JSONTypeNumeric.from_numbers(i)
                       for i in s.numbers.complement())
        return JSONanyOfFactory({"anyOf": negated})


class JSONTypeInteger(JSONTypeNumeric):

    type_name = "integer"
    base_factor = to_fraction(1)


class JSONTypeNumber(JSONTypeNumeric):

    type_name = "number"


class JSONTypeBoolean(JSONschema):

    def __init__(self, s):
        super().__init__(s)
        self.type = self["type"] = "boolean"
        # _enum = self.get("enum")
        # if _enum and len(_enum) == 2:
        #     del self[_enum]

    def _isUninhabited(self):
        return False

    def _meet(self, s):

        def _meetBoolean(s1, s2):
            if s2.type == "boolean":
                if s1.hasEnum() and s2.hasEnum():
                    _overlap = set(s1.enum).intersection(s2.enum)
                    if _overlap:
                        return JSONTypeBoolean({"enum": list(_overlap)})
                    else:
                        return JSONbot()
                elif s1.hasEnum():
                    return JSONTypeBoolean({"enum": s1.enum})
                elif s2.hasEnum():
                    return JSONTypeBoolean({"enum": s2.enum})
                else:
                    return JSONTypeBoolean({})
            else:
                return JSONbot()

        return super().meet_handle_rhs(s, _meetBoolean)

    def _isSubtype(self, s):

        # Several alternatives can cover both values together.
        candidates = s.anyOf if s.type == "anyOf" else [s]
        covered = set()
        for i in candidates:
            if i.type == "boolean":
                covered.update(i.values())
        return covered.issuperset(self.values())

    def _merge(self, s):
        if s.type != "boolean":
            return None
        values = {*self.values(), *s.values()}
        return JSONTypeBoolean(
            {"enum": sorted(values)} if len(values) == 1 else {})

    def values(self):
        return self.enum if self.hasEnum() else [True, False]

    @staticmethod
    def neg(s):
        non_boolean = boolToConstructor.get("anyOf")(
            {"anyOf": get_default_types_except("boolean")})
        
        # booleans are allowed to keep enums, so check if any
        _enum = s.get("enum")
        if _enum:
            if len(_enum) == 1: # exactly negating one value, return the other
                # negated_boolean.append(JSONTypeBoolean({"enum": [not _enum[0]]}))
                return non_boolean.join(JSONTypeBoolean({"enum": [not _enum[0]]}))
        
        return non_boolean


class JSONTypeNull(JSONschema):

    def __init__(self, s):
        super().__init__(s)
        self.type = self["type"] = "null"

    def _isUninhabited(self):
        return False

    def _meet(self, s):

        def _meetNull(s1, s2):

            if s2.type == "null":
                return s1
            else:
                return JSONbot()

        return super().meet_handle_rhs(s, _meetNull)

    def _isSubtype(self, s):

        def _isNullSubtype(self, s2):
            if s2.type == "null":
                return True
            else:
                return False

        return super().isSubtype_handle_rhs(s, _isNullSubtype)

    @staticmethod
    def neg(s):
        return boolToConstructor.get("anyOf")(
            {"anyOf": get_default_types_except("null")})


def to_checker(s):
    ''' Normalize boolean schemas, e.g., of additionalProperties. '''
    if is_top(s):
        return JSONtop()
    if is_bot(s):
        return JSONbot()
    return s


class JSONTypeArray(JSONschema):

    def __init__(self, s):
        super().__init__(s)
        self.type = self["type"] = "array"
        self.minItems = self.get("minItems", 0)
        self.maxItems = self.get("maxItems", I.inf)
        self.uniqueItems = self.get("uniqueItems", False)

        # The first items may have individual schemas.
        items = self.get("items", JSONtop())
        if utils.is_list(items):
            self.first_items = [to_checker(i) for i in items]
            self.other_items = to_checker(self.get("additionalItems", True))
        else:
            self.first_items = []
            self.other_items = to_checker(items)
        # Triples of a schema, and how many items at least and at most comply
        # with it. Like formats, several of them are expressed by allOf.
        self.contains = [
            (to_checker(i["contains"]), i.get("minContains", 1),
             i.get("maxContains", I.inf))
            for i in [s, *s.get("allOf", [])] if "contains" in i]

    @staticmethod
    def from_contains(contains):
        ''' The keywords that express the given constraints. '''
        conjuncts = []
        for schema, mn, mx in contains:
            i = {"contains": schema}
            if mn != 1:
                i["minContains"] = mn
            if mx != I.inf:
                i["maxContains"] = mx
            conjuncts.append(i)
        if len(conjuncts) == 1:
            return conjuncts[0]
        return {"allOf": conjuncts} if conjuncts else {}

    def simplify_contains(self):
        ''' Express them by other keywords if possible, and merge the ones for
            the same schema. '''
        contains = []
        for schema, mn, mx in self.contains:
            if is_top(schema):
                self.minItems = max(self.minItems, mn)
                self.maxItems = min(self.maxItems, mx)
                continue
            if mx == 0 and mn == 0:
                try:
                    others = negate(schema)
                except _UnsupportedCase:
                    pass
                else:
                    self.first_items = [i.meet(others)
                                        for i in self.first_items]
                    self.other_items = self.other_items.meet(others)
                    continue
            for i, (other, mn2, mx2) in enumerate(contains):
                if schema == other:
                    contains[i] = (schema, max(mn, mn2), min(mx, mx2))
                    break
            else:
                contains.append((schema, mn, mx))
        self.contains = [i for i in contains if i[1] > 0 or i[2] != I.inf]

    def count_items(self, end, predicate):
        ''' How many of the items before the given end satisfy a predicate on
            their schemas. '''
        first = self.first_items[:end] if end != I.inf else self.first_items
        count = sum(map(predicate, first))
        if end > len(first) and predicate(self.other_items):
            if end == I.inf:
                return I.inf
            count += end - len(first)
        return count

    def is_contradictory(self, schema, mn, mx):
        ''' Whether arrays cannot contain that many items. '''
        if mn > mx:
            return True
        try:
            return self.count_items(
                self.maxItems, lambda i: not is_bot(i.meet(schema))) < mn \
                or mx != I.inf and self.count_items(
                    self.minItems, lambda i: i.isSubtype(schema)) > mx \
                or any(mn > i[2] and schema.isSubtype(i[0])
                       for i in self.contains)
        except _UnsupportedCase:
            return False

    def updateInternalState(self):
        self.simplify_contains()
        # What contains requires is not relevant for the negation.
        self.declared_min_items = self.minItems
        self.minItems = max([self.minItems, *(i[1] for i in self.contains)])
        # Arrays must end before the first impossible item.
        for i in range(len(self.first_items) + 1):
            if is_bot(self.item_at(i)):
                self.maxItems = min(self.maxItems, i)
                break
        # A single item is always unique.
        self.uniqueItems = self.uniqueItems and self.maxItems > 1
        self.interval = I.closed(self.minItems, self.maxItems)
        self.uninhabited = self.minItems > self.maxItems \
            or any(self.is_contradictory(*i) for i in self.contains)

    def item_at(self, i):
        return self.first_items[i] if i < len(self.first_items) \
            else self.other_items

    def _isUninhabited(self):
        return self.uninhabited

    def _meet(self, s):

        def _meetArray(s1, s2):
            if s2.type != "array":
                return JSONbot()

            ret = JSONTypeArray.from_contains([*s1.contains, *s2.contains])
            mn = max(s1.declared_min_items, s2.declared_min_items)
            mx = min(s1.maxItems, s2.maxItems)
            if s1.uniqueItems or s2.uniqueItems:
                ret["uniqueItems"] = True

            first_items = []
            for i in range(max(len(s1.first_items), len(s2.first_items))):
                if i >= mx:
                    break
                item = s1.item_at(i).meet(s2.item_at(i))
                if is_bot(item):
                    mx = i
                    break
                first_items.append(item)

            if mx > len(first_items):
                other_items = s1.other_items.meet(s2.other_items)
                if is_bot(other_items):
                    mx = len(first_items)
                elif not is_top(other_items):
                    ret["additionalItems" if first_items
                        else "items"] = other_items
            if first_items:
                ret["items"] = first_items

            if mn > 0:
                ret["minItems"] = mn
            if mx != I.inf:
                ret["maxItems"] = mx
            return JSONTypeArray(ret)

        return super().meet_handle_rhs(s, _meetArray)

    def _isSubtype(self, s):

        def _isArraySubtype(s1, s2):
            if s2.type == "anyOf":
                return s1.isSubtype_of_union(s2.anyOf)
            if s2.type != "array":
                return False
            if s1.interval not in s2.interval:
                print_db("array__length")
                return False
            if s2.uniqueItems and not s1.uniqueItems and s1.maxItems > 1:
                print_db("array__unique")
                return False
            if not all(s1.is_containing(*i) for i in s2.contains):
                print_db("array__contains")
                return False
            # One more, to also compare the schemas of all other items.
            positions = max(len(s1.first_items), len(s2.first_items)) + 1
            return all(s1.item_at(i).isSubtype(s2.item_at(i))
                       for i in range(positions) if i < s1.maxItems)

        return _isArraySubtype(self, s)

    def is_containing(self, schema, mn, mx):
        ''' Whether the number of items that comply with the schema is known to
            be within the limits. '''
        # An item that has to exist also complies with one of these.
        possible = JSONanyOfFactory({"anyOf": [
            *self.first_items, self.other_items]})
        return (any(i[1] >= mn and i[0].meet(possible).isSubtype(schema)
                    for i in self.contains)
                or self.count_items(
                    self.minItems, lambda i: i.isSubtype(schema)) >= mn) \
            and (mx == I.inf
                 or any(i[2] <= mx and schema.meet(possible).isSubtype(i[0])
                        for i in self.contains)
                 or self.count_items(self.maxItems, lambda i: not is_bot(
                     i.meet(schema))) <= mx)

    def relax(self, s):
        if s.type != "array":
            return self
        count = len(self.first_items)
        ret = {k: v for k, v in self.items() if k != "additionalItems"}
        ret["uniqueItems"] = self.uniqueItems
        ret["items"] = [self.item_at(i).relax(s.item_at(i))
                        for i in range(count)]
        others = [*s.first_items[count:], s.other_items]
        if not all(i.isSubtype(self.other_items) for i in others):
            ret["additionalItems"] = self.other_items
        return JSONTypeArray(ret)

    @staticmethod
    def neg(s):
        s = JSONTypeArray(s)
        # Beyond maxItems, the schemas of items do not matter.
        count = len(s.first_items)
        if not is_top(s.other_items):
            count = s.maxItems
        if s.uniqueItems or count > MAX_NEGATED_ITEMS:
            raise UnsupportedNegatedArray(schema=s)

        negated = get_default_types_except("array")
        if s.declared_min_items > 0:
            negated.append(
                JSONTypeArray({"maxItems": s.declared_min_items - 1}))
        if s.maxItems != I.inf:
            negated.append(JSONTypeArray({"minItems": s.maxItems + 1}))
        for i in range(min(count, s.maxItems)):
            if not is_top(s.item_at(i)):
                negated.append(JSONTypeArray({
                    "items": [JSONtop()] * i + [negate(s.item_at(i))],
                    "minItems": i + 1}))
        for schema, mn, mx in s.contains:
            if mn > 0:
                negated.append(JSONTypeArray(JSONTypeArray.from_contains(
                    [(schema, 0, mn - 1)])))
            if mx != I.inf:
                negated.append(JSONTypeArray(JSONTypeArray.from_contains(
                    [(schema, mx + 1, I.inf)])))
        return JSONanyOfFactory({"anyOf": negated})


class JSONTypeObject(JSONschema):

    def __init__(self, s):
        super().__init__(s)
        self.type = self["type"] = "object"
        self.properties = {k: to_checker(v)
                           for k, v in self.get("properties", {}).items()}
        self.additionalProperties = to_checker(
            self.get("additionalProperties", True))
        self.required = set(self.get("required", []))
        self.minProperties = self.get("minProperties", 0)
        self.maxProperties = self.get("maxProperties", I.inf)
        self.patternProperties = [
            (regex.from_json_pattern(k), to_checker(v))
            for k, v in self.get("patternProperties", {}).items()]
        # What applies to the whole object if there is the given property.
        self.dependencies = {
            k: JSONTypeObject({"required": sorted(set(v))})
            if utils.is_list(v) else to_checker(v)
            for k, v in self.get("dependencies", {}).items()}

    def without_dependencies(self):
        if not self.dependencies:
            return self
        return JSONTypeObject(
            {k: v for k, v in self.items() if k != "dependencies"})

    def resolve_dependencies(self):
        ''' Apply the dependencies of all required properties. The remaining
            ones are only about optional properties. '''
        applicable = [k for k in self.dependencies if k in self.required]
        if not applicable:
            return self
        ret = dict(self)
        ret["dependencies"] = {k: v for k, v in self["dependencies"].items()
                               if k not in applicable}
        if not ret["dependencies"]:
            del ret["dependencies"]
        ret = JSONTypeObject(ret)
        for k in applicable:
            ret = ret.meet(self.dependencies[k])
        # There may be more required properties now.
        return JSONanyOfFactory({"anyOf": [
            i.resolve_dependencies() for i in alternatives_of(ret)
            if i.type == "object"]})

    def with_property(self, key):
        return self.meet(JSONTypeObject({"required": [key]}))

    def without_property(self, key):
        return self.meet(JSONTypeObject({"properties": {key: JSONbot()}}))

    def relax(self, s):
        if s.type != "object":
            return self
        ret = {**self, "properties": {
            k: v.relax(s.schema_for_key(k))
            for k, v in self.properties.items()}}
        return JSONTypeObject(ret).relax_other_keys(s)

    def relax_other_keys(self, s):
        if not self.patternProperties and is_top(self.additionalProperties):
            return self
        names = [*self.properties,
                 *(k for k in s.properties if k not in self.properties)]
        if not s.is_subtype_for_other_keys(self, names):
            return self
        # All the other keys that s allows comply with this schema.
        ret = {k: v for k, v in self.items()
               if k not in ("patternProperties", "additionalProperties")}
        ret["properties"] = {k: self.schema_for_key(k) for k in names}
        return JSONTypeObject(ret)

    def is_subtype_for_other_keys(self, s, names):
        ''' Whether the schemas for all but the given keys are subtypes. '''

        # Avoid comparing patterns if possible.
        schemas1, schemas2 = (
            [i.additionalProperties, *(v for _, v in i.patternProperties)]
            for i in (self, s))
        if all(i.isSubtype(j) for i in schemas1 for j in schemas2):
            return True
        return all(self.schema_for_patterns(keys1).isSubtype(
                       s.schema_for_patterns(keys2))
                   or regex.accepts_only(keys, names)
                   for keys, keys1, keys2 in _partition_keys(self, s))

    def schemas_for_key(self, key):
        ''' All the schemas that the value of a property has to adhere to. '''
        ret = [v for pattern, v in self.patternProperties
               if regex.matches(pattern, key)]
        if key in self.properties:
            ret.append(self.properties[key])
        return ret or [self.additionalProperties]

    def schema_for_key(self, key):
        return JSONallOfFactory({"allOf": self.schemas_for_key(key)})

    def updateInternalState(self):
        self.minProperties = max(self.minProperties, len(self.required))
        if is_bot(self.additionalProperties) \
                and all(is_bot(v) for _, v in self.patternProperties):
            # Only the explicitly listed properties can occur.
            possible = [k for k in self.properties
                        if not is_bot(self.schema_for_key(k))]
            self.maxProperties = min(self.maxProperties, len(possible))
        self.interval = I.closed(self.minProperties, self.maxProperties)
        self.uninhabited = self.minProperties > self.maxProperties \
            or any(is_bot(self.schema_for_key(k)) for k in self.required)

    def _isUninhabited(self):
        return self.uninhabited

    def _meet(self, s):

        def _meetObject(s1, s2):
            if s2.type != "object":
                return JSONbot()

            ret = {}
            required = s1.required | s2.required
            if required:
                ret["required"] = sorted(required)
            mn = max(s1.minProperties, s2.minProperties)
            if mn > len(required):
                ret["minProperties"] = mn
            mx = min(s.get("maxProperties", I.inf) for s in (s1, s2))
            if mx != I.inf:
                ret["maxProperties"] = mx

            # The schemas of all matching patterns apply in addition to those
            # of properties, so they can simply be merged. But a property that
            # is only known to one side can be an additional one to the other.
            properties = {}
            for k in [*s1.properties,
                      *(k for k in s2.properties if k not in s1.properties)]:
                properties[k] = s1.schema_for_key(k).meet(s2.schema_for_key(k))

            patterns = {}
            for i, j in [(s1, s2), (s2, s1)]:
                for k, v in i.get("patternProperties", {}).items():
                    v = to_checker(v)
                    patterns[k] = patterns[k].meet(v) if k in patterns else v

            additional = s1.additionalProperties.meet(s2.additionalProperties)
            # What is forbidden on one side remains forbidden.
            forbidden = {k: v for k, v in patterns.items() if is_bot(v)}
            if any(not is_top(i.additionalProperties)
                   and not {*i.get("patternProperties", {}), *forbidden}
                   .issuperset(j.get("patternProperties", {}))
                   for i, j in [(s1, s2), (s2, s1)]):
                # A key matching a pattern of only one side is an additional
                # property of the other one, which restricts it.
                patterns = forbidden
                for keys, keys1, keys2 in _partition_keys(
                        s1, s2, include_forbidden=False):
                    if not keys1 and not keys2:
                        continue
                    for k in filter(keys.accepts, properties):
                        keys = keys.difference(
                            regex.to_automaton(regex.literal(k)))
                    if keys.empty():
                        continue
                    pattern = regex.to_json_pattern(regex.from_automaton(keys))
                    if pattern not in patterns:
                        patterns[pattern] = s1.schema_for_patterns(keys1).meet(
                            s2.schema_for_patterns(keys2))

            if properties:
                ret["properties"] = properties
            if patterns:
                ret["patternProperties"] = patterns
            dependencies = dict(s1.dependencies)
            for k, v in s2.dependencies.items():
                dependencies[k] = dependencies[k].meet(v) \
                    if k in dependencies else v
            if dependencies:
                ret["dependencies"] = dependencies

            if is_bot(additional):
                ret["additionalProperties"] = False
            elif not is_top(additional):
                ret["additionalProperties"] = additional
            ret = JSONTypeObject(ret)
            # Usually, the names still imply the same limit.
            mx = min(s1.maxProperties, s2.maxProperties)
            return ret if ret.maxProperties <= mx \
                else JSONTypeObject({**ret, "maxProperties": mx})

        return super().meet_handle_rhs(s, _meetObject)

    def schema_for_patterns(self, indices):
        ''' The schema of properties that are not listed explicitly, and
            whose key matches exactly the patterns with the given indices. '''
        if not indices:
            return self.additionalProperties
        return JSONallOfFactory(
            {"allOf": [self.patternProperties[i][1] for i in indices]})

    def _isSubtype(self, s):

        def _isObjectSubtype(s1, s2):
            ''' Each key that can occur on the lhs must have a schema that is a
                subtype of all the schemas for this key on the rhs. '''
            if s2.type == "anyOf":
                return s1.isSubtype_of_union(s2.anyOf)
            if s2.type != "object":
                return False
            if s1.dependencies or s2.dependencies:
                return s1._isSubtype_with_dependencies(s2)
            if not s1.required.issuperset(s2.required):
                print_db("object__required")
                return False
            # The names and required properties imply the other limits.
            if s1.minProperties < s2.get("minProperties", 0) \
                    or s1.maxProperties > s2.get("maxProperties", I.inf):
                print_db("object__size")
                return False

            def is_key_subtype(lhs, rhs):
                return all(lhs.isSubtype(i) for i in rhs)

            if not all(is_key_subtype(s1.schema_for_key(k),
                                      s2.schemas_for_key(k))
                       for k in s1.required):
                print_db("object__required_schema")
                return False
            if s1.maxProperties <= len(s1.required):
                # There is no room for any optional property.
                return True

            if not all(is_key_subtype(s1.schema_for_key(k),
                                      s2.schemas_for_key(k))
                       for k in {*s1.properties, *s2.properties}):
                print_db("object__properties")
                return False
            if not s1.is_subtype_for_other_keys(
                    s2, [*s1.properties, *s2.properties]):
                print_db("object__other_properties")
                return False
            return True

        return _isObjectSubtype(self, s)

    def _isSubtype_with_dependencies(self, s):
        lhs = self.resolve_dependencies()
        if lhs is not self:
            return lhs.isSubtype(s)

        # Whenever the rhs has a dependency, the lhs has to comply with it.
        for k, v in s.dependencies.items():
            if k in self.dependencies and self.dependencies[k].isSubtype(v):
                continue
            if not all(i.isSubtype(v)
                       for i in alternatives_of(self.with_property(k))):
                return False

        # All dependencies of the lhs are about optional properties. Usually,
        # they do not matter. Otherwise, distinguish whether there is one.
        rhs = s.without_dependencies()
        if self.without_dependencies().isSubtype(rhs):
            return True
        if not self.dependencies or len(self.dependencies) > MAX_DEPENDENCIES:
            return False
        key = next(iter(self.dependencies))
        rest = JSONTypeObject({**self, "dependencies": {
            k: v for k, v in self.dependencies.items() if k != key}})
        return rest.without_property(key).isSubtype(rhs) \
            and self.with_property(key).isSubtype(rhs)

    @staticmethod
    def neg(s):
        s = JSONTypeObject(s)
        if s.patternProperties or not is_top(s.additionalProperties):
            raise UnsupportedNegatedObject(schema=s)

        negated = get_default_types_except("object")
        # Otherwise, a required property is missing.
        if s.get("minProperties", 0) > len(s.required):
            negated.append(
                JSONTypeObject({"maxProperties": s["minProperties"] - 1}))
        if "maxProperties" in s:
            negated.append(
                JSONTypeObject({"minProperties": s["maxProperties"] + 1}))
        for k in sorted(s.required):
            negated.append(JSONTypeObject({"properties": {k: JSONbot()}}))
        for k, v in s.properties.items():
            if not is_top(v):
                negated.append(JSONTypeObject(
                    {"properties": {k: negate(v)}, "required": [k]}))
        for k, v in s.dependencies.items():
            negated.append(
                JSONTypeObject({"required": [k]}).meet(negate(v)))
        return JSONanyOfFactory({"anyOf": negated})


def _partition_keys(s1, s2, include_forbidden=True):
    ''' Partition all possible keys by the patterns they match. Yields an
        automaton for the keys together with the indices of the matching
        patternProperties of s1 and s2. This includes the keys in properties,
        as excluding many of them in advance would be expensive.

        Keys that s1 forbids are left out. Alternatively, all patterns that
        only forbid keys are ignored. '''

    patterns = {}
    for side, s in enumerate((s1, s2)):
        for i, (pattern, schema) in enumerate(s.patternProperties):
            if include_forbidden or not is_bot(schema):
                patterns.setdefault(pattern, ([], []))[side].append(i)

    parts = [(regex.to_automaton(None), (), ())]
    for pattern, (new1, new2) in patterns.items():
        automaton = regex.to_automaton(pattern)
        is_forbidden = any(is_bot(s1.patternProperties[i][1]) for i in new1)
        refined = []
        for keys, keys1, keys2 in parts:
            without = keys.difference(automaton)
            if not without.empty():
                refined.append((without, keys1, keys2))
            matching = None if is_forbidden else keys & automaton
            if matching is not None and not matching.empty():
                refined.append((matching, (*keys1, *new1), (*keys2, *new2)))
        parts = refined
    return parts


def restrict_names(names):
    ''' The schema of objects all of whose keys comply with a schema. '''
    strings = [i for i in get_default_types_except()
               if i.type == "string"] if is_top(names) \
        else [i for i in alternatives_of(names) if i.type == "string"]
    if any(i.has_formats for i in strings):
        raise UnsupportedKeyword("propertyNames")
    if all(i.hasEnum() for i in strings):
        return JSONTypeObject({
            "properties": {k: JSONtop() for i in strings for k in i.enum},
            "additionalProperties": JSONbot()})
    forbidden = None
    for i in strings:
        if i.pattern is None and i.minLength == 0 and i.maxLength == I.inf:
            return JSONTypeObject({})
        forbidden = regex.meet(forbidden, regex.with_other_length(
            i.minLength, None if i.maxLength == I.inf else i.maxLength,
            None if i.pattern is None else regex.complement(i.pattern)))
    return JSONTypeObject({"patternProperties": {
        regex.to_json_pattern(forbidden): JSONbot()}})


def alternatives_of(s):
    return s.anyOf if s.type == "anyOf" else [s]


def JSONanyOfFactory(s):
    ret = []
    for new in itertools.chain.from_iterable(
            map(alternatives_of, s.get("anyOf"))):
        if is_top(new):
            return JSONtop()
        if is_bot(new):
            continue
        # Merge with previous alternatives. The result may be mergeable, too.
        index = 0
        while index < len(ret):
            merged = new if ret[index] == new else ret[index]._merge(new)
            if merged is None:
                index += 1
            else:
                del ret[index]
                new = merged
                index = 0
        ret.append(new)

    if not ret:
        return JSONbot()
    return ret[0] if len(ret) == 1 else JSONanyOf({"anyOf": ret})


class JSONanyOf(JSONschema):

    def __init__(self, s):
        super().__init__(s)
        self.type = "anyOf"
        # Flatten nested alternatives.
        self.anyOf = self["anyOf"] = list(itertools.chain.from_iterable(
            i.anyOf if isinstance(i, JSONanyOf) else [i]
            for i in self.get("anyOf")))

    # def __eq__(self, other):
    #     ''' This is some sort of hack to compare two anyOf schemas for equality
    #         instead performing the proper subtype checks. It works for simple cases
    #         where the schemas in anyOf are dicts with no nested lists/dicts... .
    #         I think this should be avoided and should not be needed once we are done
    #         with all cases of join. '''
    #     if isinstance(other, JSONanyOf):
    #         return set(tuple(sorted(d.items())) for d in self.anyOf) == set(tuple(sorted(d.items())) for d in other.anyOf)
    #     else:
    #         return super().__eq__(other)

    def _isUninhabited(self):
        return all(is_bot(i) for i in self.anyOf)

    def _meet(self, s):

        return super().meet_handle_rhs(s, JSONanyOf._meetAnyOf)

    @staticmethod
    def _meetAnyOf(s1, s2):
        def is_covered(s, others):
            try:
                return any(s.type == i.type and s.isSubtype(i) for i in others)
            except _UnsupportedCase:
                return False

        # Avoid splitting up alternatives that are covered by a single one of
        # the other side, as the number of alternatives would explode.
        anyofs, remaining = [], []
        for i in alternatives_of(s2):
            (anyofs if is_covered(i, s1.anyOf) else remaining).append(i)
        for i in s1.anyOf:
            if is_covered(i, remaining):
                anyofs.append(i)
            else:
                anyofs.extend(i.meet(j) for j in remaining)
        return JSONanyOfFactory({"anyOf": anyofs})

    def _isSubtype(self, s):

        def _isAnyofSubtype(s1, s2):
            for s in s1.anyOf:
                if not s.isSubtype(s2):
                    print_db("RHS in anyOf subtype", s2)
                    return False
            return True

        return _isAnyofSubtype(self, s)


def JSONallOfFactory(s):
    ret = JSONtop()
    for i in s.get("allOf"):
        ret = ret.meet(i)

    return ret


# def JSONnotFactory(s):
#     t = s.type
#     if t in definitions.Jtypes:
#         anyofs = []
#         for t_i in definitions.Jtypes - set([t]):
#             anyofs.append(typeToConstructor.get(t_i)({"type": t_i}))
#         anyofs.append(negTypeToConstructor.get(t)(s))
#         return boolToConstructor.get("anyOf")({"anyOf": anyofs})
    # return JSONanyOf({"anyOf": anyofs})


typeToConstructor = {
    "string": JSONTypeString,
    "integer": JSONTypeInteger,
    "number": JSONTypeNumber,
    "boolean": JSONTypeBoolean,
    "null": JSONTypeNull,
    "array": JSONTypeArray,
    "object": JSONTypeObject
}

boolToConstructor = {
    "anyOf": JSONanyOfFactory,
    "allOf": JSONallOfFactory
}


@memoized
def negate(s):
    ''' The complement of a schema with embedded checkers. '''
    if is_top(s):
        return JSONbot()
    if is_bot(s):
        return JSONtop()
    if s.type == "anyOf":
        return JSONallOfFactory({"allOf": [negate(i) for i in s.anyOf]})
    return typeToConstructor[s.type].neg(s)


def subtract(s1, s2):
    ''' What remains of s1 without s2. Unlike the meet with the complement of
        s2, this only negates what is relevant. '''
    rest = [s1]
    if is_top(s1) and not is_bot(s2):
        rest = get_default_types_except()
    for other in get_default_types_except() if is_top(s2) \
            else alternatives_of(s2):
        rest = [j for i in rest for j in alternatives_of(i)]
        rest = [i if is_bot(i.meet(other))
                else i.meet(negate(other.relax(i))) for i in rest]
    return JSONanyOfFactory({"anyOf": rest})


def get_default_types_except(*args):
    ret = []
    for t in sorted(set(typeToConstructor.keys()).difference(args)):
        ret.append(typeToConstructor[t]({}))
    return ret
