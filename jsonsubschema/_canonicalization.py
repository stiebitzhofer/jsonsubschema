'''
Created on June 24, 2019
@author: Andrew Habib
'''

import copy
import math

import jsonsubschema._constants as definitions
import jsonsubschema._formats as formats
import jsonsubschema._regex as regex
import jsonsubschema._utils as utils
from jsonsubschema._checkers import (
    typeToConstructor,
    boolToConstructor,
    JSONschema,
    JSONtop,
    JSONbot,
    negate,
    restrict_names,
    subtract
)

_nan = float("nan")
TOP = {}
BOT = {"not": {}}


def canonicalize_schema(obj):
    # First, make sure the given json is a valid json schema.
    # should throw jsonschema.SchemaError on unknown types
    utils.validate_schema(obj)

    # Second, canonicalize the schema.
    if utils.is_dict(obj):
        canonical_schema = canonicalize_dict(obj)

    # Finally, ensure that canonicalized schema is till a valid json schema.
    utils.validate_schema(canonical_schema)

    return canonical_schema


def canonicalize_dict(d, outer_key=None):
    # not actually needed, but for testing
    # canonicalization to work properly;
    if d == {} or d == {"not": {}}:
        return d
    if isinstance(d, JSONschema):
        # Already finished
        return d

    # Ignore (drop) any other validatoin keyword when there is a $ref
    # Currently, jsonref handles this case properly,
    # We might need to handle it again on out own when
    # we handle recursive $ref independently from jsonref.
    # if d.get("$ref"):
    #     for k in list(d.keys()):
    #         if k != "$ref" and k not in definitions.JNonValidation:
    #             del d[k]

    # Skip normal dict canonicalization
    # for object.properties;
    #   patternProperties;
    #   dependencies
    # because these should be usual dict containers.
    if outer_key in ["properties", "patternProperties"]:
        for k, v in d.items():
            d[k] = canonicalize_dict(v)
        return d
    if outer_key == "dependencies":
        for k, v in d.items():
            if utils.is_dict(v):
                d[k] = canonicalize_dict(v)
        return d

    # here, start dict canonicalization
    if not definitions.Jkeywords.intersection(d.keys()):
        return d

    t = d.get("type")
    has_connectors = definitions.Jconnectors.intersection(d.keys())

    # Start canonicalization. Don't modify original dict.
    d = copy.deepcopy(d)

    if has_connectors:
        return canonicalize_connectors(d)
    elif "const" in d.keys():
        return canonicalize_const(d)
    elif "enum" in d.keys():
        return canonicalize_enum(d)
    elif utils.is_str(t):
        return canonicalize_single_type(d)
    elif utils.is_list(t):
        return canonicalize_list_of_types(d)
    else:
        d["type"] = sorted(definitions.Jtypes)
        return canonicalize_list_of_types(d)


def canonicalize_single_type(d):
    t = d.get("type")
    if t in definitions.Jtypes:
        # Remove irrelevant keywords
        for k, v in list(d.items()):
            if k not in definitions.Jcommonkw and k not in definitions.JtypesToKeywords.get(t) and k not in definitions.JNonValidation:
                d.pop(k)
            elif k in definitions.JNonValidation:
                # In particular, unused definitions need not be supported.
                continue
            elif utils.is_dict(v):
                d[k] = canonicalize_dict(v, k)
            elif utils.is_list(v):
                if k == "enum":
                    v = utils.get_typed_enum_vals(v, t)
                    # if not v:
                    #     return BOT
                    # else:
                    d[k] = v
                elif k == "required":
                    d[k] = sorted(set(v))
                else:
                    # "list" must be operand of boolean connectors
                    d[k] = [canonicalize_dict(i) for i in v]
        if "enum" in d:
            return rewrite_enum(d)
        else:
            return d

    # jsonschema validation in the begining prevents
    # reaching this case. So we don't need this.
    # else:
    #     print("Unknown schema type {} at:".format(t))
    #     print(d)
    #     print("Exiting...")
    #     sys.exit(1)


def canonicalize_list_of_types(d):
    t = set(d.get("type"))
    if t == definitions.JallTypes and \
        not set(d.keys()).intersection(definitions.JtypesRestrictionKeywords):
        return JSONtop()
    
    anyofs = []
    for t_i in t:
        if t_i in definitions.Jtypes:
            s_i = copy.deepcopy(d)
            s_i["type"] = t_i
            s_i = canonicalize_single_type(s_i)
            anyofs.append(s_i)

        # jsonschema validation in the begining prevents
        # reaching this case. So we don't need this.
        # else:
            # print("Unknown schema type {} at: {}".format(t_i, t))
            # print(d)
            # print("Exiting...")
            # sys.exit(1)

    # if len(anyofs) == 1:
    #     return anyofs[0]
    # elif len(anyofs) > 1:
    return {"anyOf": anyofs}


def canonicalize_enum(d):
    valid_vals = utils.get_valid_enum_vals(d["enum"], d)
    if not valid_vals:
        return BOT

    composites = [i for i in valid_vals if isinstance(i, (dict, list))]
    if composites:
        others = [i for i in valid_vals if not isinstance(i, (dict, list))]
        anyofs = [literal(i) for i in composites]
        # The validator does not check formats within the values.
        rest = {k: v for k, v in d.items() if k not in ("enum", "type")
                and k in definitions.Jkeywords}
        if rest:
            anyofs = [{"allOf": [i, rest]} for i in anyofs]
        if others:
            anyofs.append({**d, "enum": others})
        return canonicalize_dict({"anyOf": anyofs})

    ret = {}
    if "format" in d:
        results = [formats.has_format(i, d["format"])
                   if utils.is_str(i) else True for i in valid_vals]
        valid_vals = [i for i, j in zip(valid_vals, results) if j is not False]
        if not valid_vals:
            return BOT
        if None in results:
            ret["format"] = d["format"]

    # All other keywords have been taken into account by now.
    types = sorted(set(map(utils.get_json_type, valid_vals)))
    return canonicalize_list_of_types(
        {"type": types, "enum": valid_vals, **ret})


def literal(value):
    ''' A schema that only accepts the given value. '''
    if isinstance(value, list):
        ret = {"type": "array", "minItems": len(value), "maxItems": len(value)}
        if value:
            ret["items"] = [literal(i) for i in value]
        return ret
    if isinstance(value, dict):
        ret = {"type": "object", "additionalProperties": False,
               "properties": {k: literal(v) for k, v in value.items()}}
        if value:
            ret["required"] = sorted(value)
        return ret
    return {"enum": [value]}


def canonicalize_const(d):
    const = [d.pop("const")]
    if "enum" in d:
        const = utils.get_valid_enum_vals(const, {"enum": d["enum"]})
        if not const:
            return BOT
    d["enum"] = const
    return canonicalize_enum(d)


def canonicalize_connectors(d):
    connectors = definitions.Jconnectors.intersection(d.keys())
    lhs_kw = definitions.Jkeywords.intersection(d.keys())
    lhs_kw_without_connectors = lhs_kw.difference(connectors)

    # Single connector.
    if len(connectors) == 1 and not lhs_kw_without_connectors:
        c = connectors.pop()

        if c == "not":
            d["not"] = canonicalize_dict(d["not"])
            return canonicalize_not(d)

        elif c == "oneOf":
            if len(d[c]) == 1:
                return canonicalize_dict(d[c].pop())
            alternatives = [simplify_schema_and_embed_checkers(
                canonicalize_dict(i)) for i in d[c]]
            anyofs = []
            for i, one in enumerate(alternatives):
                for j, other in enumerate(alternatives):
                    if i != j:
                        one = subtract(one, other)
                anyofs.append(one)
            return boolToConstructor["anyOf"]({"anyOf": anyofs})

        # Here, the connector is either allOf or oneOf
        # So we better simplify them before proceeding more.
        else:
            d[c] = [canonicalize_dict(i) for i in d[c]]
            # return d
            simplified = simplify_schema_and_embed_checkers(d)
            return simplified

    # Connector + other keywords. Combine them first.
    else:
        allofs = []
        for c in connectors:
            allofs.append(canonicalize_dict({c: d[c]}))
            del d[c]
        if lhs_kw_without_connectors:
            allofs.append(canonicalize_dict(
                {k: d[k] for k in lhs_kw_without_connectors}))
        return {"allOf": allofs}
        # return simplify_schema_and_embed_checkers({"allOf": allofs})


def canonicalize_not(d):
    # d: {} has a 'not' schema
    negated_schema = d["not"]

    t = negated_schema.get("type")

    # if "enum" in negated_schema:
    #     return canonicalize_negated_enum(negated_schema)

    if negated_schema == {} or t in definitions.Jtypes:
        return d

    connectors = definitions.Jconnectors.intersection(negated_schema.keys())
    if connectors and len(connectors) == 1:
        c = connectors.pop()
        # Case "not: {"not": {...}}
        # Return positive schema (2 nots cancel each other)
        if c == "not":
            return negated_schema["not"]

        elif c == "anyOf":
            allofs = []
            for i in negated_schema["anyOf"]:
                allofs.append(canonicalize_not({"not": i}))
            return {"allOf": allofs}

        # Should not reach here. Should be canonicalized and
        # simplified by now.
        elif c == "allOf":
            # anyofs = []
            # for i in negated_schema["allOf"]:
            #     anyofs.append(canonicalize_not({"not": i}))
            # return {"anyOf": anyofs}
            return canonicalize_not({'not': canonicalize_connectors(negated_schema)})

                #     anyofs.append(canonicalize_not({"not": i}))
        # Should not reach here. Should be canonicalized by now.
        # elif c == "oneOf":
        #     return canonicalize_not({"not": canonicalize_connectors(negated_schema)})
    else:
        raise ValueError(f"Not a canonicalized schema: {negated_schema}")


def rewrite_enum(d):
    t = d.get("type")
    enum = d.get("enum")
    ret = None

    if t == "string":
        ret = {"type": "string", "pattern": regex.literals(enum)}
        if "format" in d:
            ret["format"] = d["format"]

    if t == "integer":
        ret = {"anyOf": []}
        for i in enum:
            ret["anyOf"].append(
                # {"type": "number", "minimum": i, "maximum": i, "multipleOf": 1}) # check test_numeric/test_join_mulof10
                {"type": "integer", "minimum": i, "maximum": i})

    if t == "number":
        ret = {"anyOf": []}
        for i in enum:
            if utils.is_int_equiv(i):
                ret["anyOf"].append(
                    {"type": "integer", "minimum": i, "maximum": i})
            elif math.isnan(i):
                ret["anyOf"].append({"type": "number", "enum": [_nan]})
            elif math.isinf(i):
                ret["anyOf"].append({"type": "number", "enum": [i]})
            else:
                ret["anyOf"].append(
                    {"type": "number", "minimum": i, "maximum": i})

    if t == "boolean":
        # booleans are allowed to keep enums,
        # since there are only two values.
        return d

    if t == "null":
        # null schema should be rewritten without enum
        # it is a single value anyways.
        return {"type": "null"}

    if ret:
        ret["enum"] = enum
        return ret
        # return canonicalize_dict(ret)


def simplify_schema_and_embed_checkers(s):
    ''' This function assumes the schema s is already canonicalized. 
        So it must be a dict '''
    #
    if isinstance(s, JSONschema):
        return s
    if s == {} or not definitions.Jkeywords.intersection(s.keys()):
        top = JSONtop()
        # top.update(s)
        return top
    if "not" in s.keys() and s["not"] == {}:
        bot = JSONbot()
        # del s["not"]
        # bot.update(s)
        return bot

    # json.array specific
    if "items" in s:
        if utils.is_dict(s["items"]):
            s["items"] = simplify_schema_and_embed_checkers(s["items"])
        elif utils.is_list(s["items"]):
            s["items"] = [simplify_schema_and_embed_checkers(
                i) for i in s["items"]]

    if "contains" in s:
        s["contains"] = simplify_schema_and_embed_checkers(s["contains"])

    if "additionalItems" in s and utils.is_dict(s["additionalItems"]):
        s["additionalItems"] = simplify_schema_and_embed_checkers(
            s["additionalItems"])

    # json.object specific
    if "properties" in s:
        s["properties"] = dict([(k, simplify_schema_and_embed_checkers(v))
                                for k, v in s["properties"].items()])

    if "patternProperties" in s:
        s["patternProperties"] = dict([(k, simplify_schema_and_embed_checkers(
            v)) for k, v in s["patternProperties"].items()])

    if "dependencies" in s:
        s["dependencies"] = {
            k: simplify_schema_and_embed_checkers(v) if utils.is_dict(v) else v
            for k, v in s["dependencies"].items()}

    if "additionalProperties" in s and utils.is_dict(s["additionalProperties"]):
        s["additionalProperties"] = simplify_schema_and_embed_checkers(
            s["additionalProperties"])

    #
    if "type" in s:
        if s["type"] == "object" and "propertyNames" in s:
            names = simplify_schema_and_embed_checkers(s.pop("propertyNames"))
            return typeToConstructor["object"](s).meet(restrict_names(names))
        return typeToConstructor.get(s["type"])(s)

    if "not" in s:
        return negate(simplify_schema_and_embed_checkers(s["not"]))

    if "anyOf" in s:
        anyofs = [simplify_schema_and_embed_checkers(i) for i in s["anyOf"]]
        return boolToConstructor.get("anyOf")({"anyOf": anyofs})

    if "allOf" in s:
        allofs = [simplify_schema_and_embed_checkers(i) for i in s["allOf"]]
        return boolToConstructor.get("allOf")({"allOf": allofs})
