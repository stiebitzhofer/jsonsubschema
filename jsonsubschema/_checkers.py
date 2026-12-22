'''
Created on June 24, 2019
@author: Andrew Habib
'''

import itertools

import portion as I

import jsonsubschema.config as config

import jsonsubschema._constants as definitions
import jsonsubschema._regex as regex
import jsonsubschema._utils as utils
from jsonsubschema._numeric import NumberSet, from_fraction, to_fraction
from jsonsubschema._utils import print_db
from jsonsubschema.exceptions import (
    UnsupportedNegatedArray,
    UnsupportedNegatedNumber,
    UnsupportedNegatedObject
)


class UninhabitedMeta(type):

    def __call__(cls, *args, **kwargs):
        obj = type.__call__(cls, *args, **kwargs)
        obj.updateInternalState()
        obj.isUninhabited()
        utils.validate_schema(obj)
        return obj


class JSONschema(dict, metaclass=UninhabitedMeta):

    def __init__(self, *args, **kwargs):

        super().__init__(*args, **kwargs)

        # Since one might call the below constructor directly
        # with a jsonschema as the constructor parameter,
        # we also validate that the actual parameter after
        # being build into a normal dict, is a valid schema.
        utils.validate_schema(self)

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

    def _join(self, s):
        ''' Place holder in case a subclass does not implement its own join.
            Should be removed once we are done fully implementing join '''
        ret = {"anyOf": [self, s]}
        # print("Eww! Using abstract _join :: running into corner case!")
        return JSONanyOf(ret)

    def join(self, s):
        #
        # if self == s or is_bot(s):
        if is_bot(s):
            return self
        #
        if is_bot(self):
            return s
        #
        if is_top(self) or is_top(s):
            return JSONtop()
        #
        ret = self._join(s)
        #
        if self.hasEnum() and s.hasEnum():
            enum = JSONschema.join_enum(self, s)
            if enum:
                ret.enum = ret["enum"] = list(enum)
        # instead of returning uninhabited types, return bot
        if is_bot(ret):
            return JSONbot()
        else:
            return ret

    @staticmethod
    def join_enum(s1, s2):
        if s1.type == s2.type:
            try:
                return sorted(set(s1.enum) | set(s2.enum))
            except:
                return s1.enum + s2.enum

    def isSubtype(self, s):
        #
        # if self == s or is_bot(self) or is_top(s):
        if is_bot(self) or is_top(s):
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

    def _join(self, s):
        return self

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

    def _join(self, s):
        return s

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

    def _isUninhabited(self):
        return self.minLength > self.maxLength
        # Strings can also be uninhabited because of their pattern. But this
        # is deferred to the actual subtype check for performance.

    def updateInternalState(self):
        self.interval = I.closed(self.minLength, self.maxLength)

    def pattern_with_length(self):
        ''' A regex for both the pattern and the length restrictions. '''
        longest = None if self.maxLength == I.inf else self.maxLength
        if self.minLength == 0 and longest is None:
            return self.pattern
        return regex.meet(
            regex.length_range(self.minLength, longest), self.pattern)

    def _meet(self, s):

        def _meetString(s1, s2):
            if s2.type == "string":
                ret = {}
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

    def _join(self, s):

        def _joinString(s1, s2):
            if s2.type == "string":
                if s1.pattern is None and s2.pattern is None \
                        and s1.minLength - 1 <= s2.maxLength \
                        and s2.minLength - 1 <= s1.maxLength:
                    ret = {}
                    mn = min(s1.minLength, s2.minLength)
                    if mn > 0:
                        ret["minLength"] = mn
                    mx = max(s1.maxLength, s2.maxLength)
                    if utils.is_num(mx):
                        ret["maxLength"] = mx
                    return JSONTypeString(ret)

                pattern = regex.join(s1.pattern_with_length(),
                                     s2.pattern_with_length())
                if pattern is None:
                    return JSONTypeString({})
                if regex.is_empty(pattern):
                    return JSONbot()
                return JSONTypeString(
                    {"pattern": regex.to_json_pattern(pattern)})
            else:
                return JSONanyOf({"anyOf": [s1, s2]})

        return _joinString(self, s)

    def _isSubtype(self, s):

        def _isStringSubtype(s1, s2):
            if s2.type != "string":
                return False
            if s1.hasEnum():
                return s1.subtype_enum(s2)
            if s1.interval in s2.interval \
                    and (s2.pattern is None or s1.pattern == s2.pattern):
                return True
            if s1.pattern is None and s2.pattern is None:
                return False
            return regex.is_subset(s1.pattern_with_length(),
                                   s2.pattern_with_length())

        return super().isSubtype_handle_rhs(s, _isStringSubtype)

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

        self.numbers = NumberSet(
            interval, to_fraction(self.get("multipleOf")), excluded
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
            # Only NaN is still represented by an enum.
            for i, j in [(s1, s2), (s2, s1)]:
                if i.hasEnum():
                    return i if i.subtype_enum(j) else JSONbot()
            return JSONTypeNumeric.from_numbers(s1.numbers.meet(s2.numbers))

        return super().meet_handle_rhs(s, _meetNumeric)

    def _join(self, s):
        if s.type in definitions.Jnumeric \
                and not self.hasEnum() and not s.hasEnum():
            n1, n2 = self.numbers, s.numbers
            if n1.is_subset([n2]):
                return s
            if n2.is_subset([n1]):
                return self
            if n1.factor == n2.factor and n1.excluded == n2.excluded:
                joined = n1.interval | n2.interval
                merged = NumberSet(joined.enclosure, n1.factor, n1.excluded)
                if joined.atomic or merged.is_subset([n1, n2]):
                    return JSONTypeNumeric.from_numbers(merged)
        return JSONanyOf({"anyOf": [self, s]})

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

    def updateInternalState(self):
        # Arrays must end before the first impossible item.
        for i in range(len(self.first_items) + 1):
            if is_bot(self.item_at(i)):
                self.maxItems = min(self.maxItems, i)
                break
        self.interval = I.closed(self.minItems, self.maxItems)

    def item_at(self, i):
        return self.first_items[i] if i < len(self.first_items) \
            else self.other_items

    def _isUninhabited(self):
        return self.minItems > self.maxItems

    def _meet(self, s):

        def _meetArray(s1, s2):
            if s2.type != "array":
                return JSONbot()

            ret = {}
            mn = max(s1.minItems, s2.minItems)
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
            if s2.type != "array":
                return False
            if s1.interval not in s2.interval:
                print_db("array__length")
                return False
            if s2.uniqueItems and not s1.uniqueItems and s1.maxItems > 1:
                print_db("array__unique")
                return False
            # One more, to also compare the schemas of all other items.
            positions = max(len(s1.first_items), len(s2.first_items)) + 1
            return all(s1.item_at(i).isSubtype(s2.item_at(i))
                       for i in range(positions) if i < s1.maxItems)

        return super().isSubtype_handle_rhs(s, _isArraySubtype)

    @staticmethod
    def neg(s):
        s = JSONTypeArray(s)
        if s.uniqueItems or not all(map(is_top, s.first_items)) \
                or not (is_top(s.other_items) or is_bot(s.other_items)):
            raise UnsupportedNegatedArray(schema=s)

        negated = get_default_types_except("array")
        if s.minItems > 0:
            negated.append(JSONTypeArray({"maxItems": s.minItems - 1}))
        if s.maxItems != I.inf:
            negated.append(JSONTypeArray({"minItems": s.maxItems + 1}))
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
            mx = min(s1.maxProperties, s2.maxProperties)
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
            if set(s1.get("patternProperties", {})) \
                    != set(s2.get("patternProperties", {})):
                # A key matching a pattern of only one side is an additional
                # property of the other one.
                if not is_top(s1.additionalProperties) \
                        or not is_top(s2.additionalProperties):
                    patterns = {}
                    for keys, keys1, keys2 in _partition_keys(s1, s2):
                        if keys1 or keys2:
                            pattern = regex.to_json_pattern(
                                regex.from_automaton(keys))
                            patterns[pattern] = \
                                s1.schema_for_patterns(keys1).meet(
                                    s2.schema_for_patterns(keys2))

            if properties:
                ret["properties"] = properties
            if patterns:
                ret["patternProperties"] = patterns
            if is_bot(additional):
                ret["additionalProperties"] = False
            elif not is_top(additional):
                ret["additionalProperties"] = additional
            return JSONTypeObject(ret)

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
            if s2.type != "object":
                return False
            if not s1.required.issuperset(s2.required):
                print_db("object__required")
                return False
            if s1.interval not in s2.interval:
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
            for _, keys1, keys2 in _partition_keys(s1, s2):
                if not s1.schema_for_patterns(keys1).isSubtype(
                        s2.schema_for_patterns(keys2)):
                    print_db("object__other_properties")
                    return False
            return True

        return super().isSubtype_handle_rhs(s, _isObjectSubtype)

    @staticmethod
    def neg(s):
        s = JSONTypeObject(s)
        if s.patternProperties or not is_top(s.additionalProperties):
            raise UnsupportedNegatedObject(schema=s)

        negated = get_default_types_except("object")
        if s.get("minProperties", 0) > 0:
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
        return JSONanyOfFactory({"anyOf": negated})


def _partition_keys(s1, s2):
    ''' Partition the keys that are not in properties of s1 or s2 by the
        patterns they match. Yields an automaton for the keys together with
        the indices of the matching patternProperties of s1 and s2. '''

    if not s1.patternProperties and not s2.patternProperties:
        return [(None, (), ())]

    keys = regex.to_automaton(None)
    names = {*s1.properties, *s2.properties}
    if names:
        keys = keys.difference(regex.to_automaton(
            "|".join(map(regex.literal, sorted(names)))))
    parts = [(keys, (), ())]
    for side, s in enumerate((s1, s2)):
        for i, (pattern, _) in enumerate(s.patternProperties):
            pattern = regex.to_automaton(pattern)
            refined = []
            for keys, *indices in parts:
                without = keys.difference(pattern)
                if not without.empty():
                    refined.append((without, *indices))
                matching = keys & pattern
                if not matching.empty():
                    indices[side] += (i,)
                    refined.append((matching, *indices))
            parts = refined
    return parts


def JSONanyOfFactory(s):
    ret = JSONbot()
    for i in s.get("anyOf"):
        ret = ret.join(i)

    return ret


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
        anyofs = []
        for i in s1.anyOf:
            tmp = i.meet(s2)
            if not is_bot(tmp):
                anyofs.append(tmp)

        if len(anyofs) > 1:
            return JSONanyOf({"anyOf": anyofs})
        elif len(anyofs) == 1:
            return anyofs.pop()
        else:
            return JSONbot()

    def _join(self, s):
        if s.type == "anyOf":
            return JSONanyOfFactory({"anyOf": self.anyOf + s.anyOf})

        # Operands may be shared, so do not modify them.
        for index, i in enumerate(self.anyOf):
            t = i.join(s)
            if t.type != "anyOf":
                # Successful join. The result may be joinable with others.
                others = self.anyOf[:index] + self.anyOf[index + 1:]
                return JSONanyOf({"anyOf": others}).join(t) if others else t
        return JSONanyOf({"anyOf": self.anyOf + [s]})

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


def negate(s):
    ''' The complement of a schema with embedded checkers. '''
    if is_top(s):
        return JSONbot()
    if is_bot(s):
        return JSONtop()
    if s.type == "anyOf":
        return JSONallOfFactory({"allOf": [negate(i) for i in s.anyOf]})
    return typeToConstructor[s.type].neg(s)


def get_default_types_except(*args):
    ret = []
    for t in sorted(set(typeToConstructor.keys()).difference(args)):
        ret.append(typeToConstructor[t]({}))
    return ret
