'''
Support for schemas of newer drafts.

The type checking is based on Draft 4. This module resolves references and
rewrites everything that has been introduced since then to equivalent Draft 4
constructs, except for const, which is supported natively. Keywords that cannot
be rewritten are rejected, as ignoring them would lead to wrong results.
'''

import re

import jsonref
import jsonschema

import jsonsubschema.config as config
from jsonsubschema.exceptions import UnsupportedKeyword

DRAFT_4, DRAFT_6, DRAFT_7, DRAFT_2019, DRAFT_2020 = 4, 6, 7, 2019, 2020

_VALIDATORS = {
    DRAFT_6: jsonschema.Draft6Validator,
    DRAFT_7: jsonschema.Draft7Validator,
    DRAFT_2019: jsonschema.Draft201909Validator,
    DRAFT_2020: jsonschema.Draft202012Validator,
}

# The drafts that introduced keywords we do not support.
_UNSUPPORTED = {
    "contains": DRAFT_6,
    "propertyNames": DRAFT_6,
    "unevaluatedItems": DRAFT_2019,
    "unevaluatedProperties": DRAFT_2019,
    "$recursiveRef": DRAFT_2019,
    "$dynamicRef": DRAFT_2020,
}

_TOP = {}
_BOT = {"not": {}}


def get_declared_draft(schema):
    ''' The draft according to $schema, or None if there is none. '''
    uri = schema.get("$schema") if isinstance(schema, dict) else None
    match = re.match(
        r"https?://json-schema\.org/draft(?:-0|/)(\d+)", str(uri))
    return int(match[1]) if match else None


def to_draft4(schema):
    ''' Validate a schema according to its draft, and rewrite it to an
        equivalent one without references that is suitable for Draft 4. '''

    draft = get_declared_draft(schema)
    _VALIDATORS.get(draft, config.VALIDATOR).check_schema(schema)
    return _Rewriter(draft).rewrite(jsonref.JsonRef.replace_refs(schema))


class _Rewriter:

    def __init__(self, draft):
        self.draft = draft

    def supports(self, draft):
        ''' Whether keywords of the given draft are in effect. Without a
            declared draft, this is assumed, since they are used on purpose. '''
        return self.draft is None or self.draft >= draft

    def rewrite(self, schema):
        if isinstance(schema, jsonref.JsonRef):
            target = self.rewrite(schema.__subject__)
            siblings = {k: v for k, v in schema.__reference__.items()
                        if k != "$ref"}
            # Earlier drafts ignore everything next to a reference.
            if self.draft is None or self.draft < DRAFT_2019:
                return target
            siblings = self.rewrite(siblings)
            return {"allOf": [target, siblings]} if siblings else target

        if schema is True:
            return _TOP
        if schema is False:
            return _BOT

        ret, conjuncts = {}, []
        for k, v in schema.items():
            if k in ("definitions", "$defs"):
                # All references to them are resolved.
                continue
            if k in _UNSUPPORTED and self.supports(_UNSUPPORTED[k]):
                if k != "contains" and (v is True or v == {}):
                    # contains requires an item, even if anything matches.
                    continue
                raise UnsupportedKeyword(k)

            if k in ("allOf", "anyOf", "oneOf"):
                ret[k] = [self.rewrite(i) for i in v]
            elif k in ("properties", "patternProperties"):
                ret[k] = {i: self.rewrite(j) for i, j in v.items()}
            elif k in ("not", "additionalProperties"):
                ret[k] = self.rewrite(v)
            elif k == "dependencies":
                # Draft 2019-09 split it into the two keywords below.
                if self.draft is None or self.draft < DRAFT_2019:
                    self.add_dependencies(ret, v)
            elif k in ("dependentRequired", "dependentSchemas"):
                if self.supports(DRAFT_2019):
                    self.add_dependencies(ret, v)
            elif k in ("exclusiveMinimum", "exclusiveMaximum"):
                if isinstance(v, bool):
                    ret[k] = v
                else:
                    conjuncts.append(
                        {k: True, k.replace("exclusiveM", "m"): v})
            elif k == "enum":
                if v:
                    ret[k] = v
                else:
                    conjuncts.append(_BOT)
            elif k == "required":
                if v:
                    ret[k] = v
            elif k not in ("items", "additionalItems", "prefixItems",
                           "if", "then", "else"):
                ret[k] = v

        self.add_items(ret, schema)
        if "if" in schema and self.supports(DRAFT_7):
            condition = self.rewrite(schema["if"])
            if "then" in schema:
                conjuncts.append({"anyOf": [
                    {"not": condition}, self.rewrite(schema["then"])]})
            if "else" in schema:
                conjuncts.append({"anyOf": [
                    condition, self.rewrite(schema["else"])]})

        if conjuncts:
            ret["allOf"] = ret.get("allOf", []) + conjuncts
        return ret

    def add_dependencies(self, ret, dependencies):
        # A key may occur in both dependentRequired and dependentSchemas.
        all_dependencies = ret.setdefault("dependencies", {})
        for k, v in dependencies.items():
            if isinstance(v, list):
                if not v:
                    continue
                v = {"required": v}
            else:
                v = self.rewrite(v)
            all_dependencies[k] = {"allOf": [all_dependencies[k], v]} \
                if k in all_dependencies else v

    def add_items(self, ret, schema):
        first, others = schema.get("items"), schema.get("additionalItems")
        if self.draft == DRAFT_2020:
            first, others = schema.get("prefixItems"), schema.get("items")
            if first is None:
                first = others
        elif "prefixItems" in schema and self.draft is None:
            raise UnsupportedKeyword("prefixItems")

        if isinstance(first, list):
            if first:
                ret["items"] = [self.rewrite(i) for i in first]
                if others is not None:
                    ret["additionalItems"] = self.rewrite(others)
            elif others is not None:
                ret["items"] = self.rewrite(others)
        elif first is not None:
            ret["items"] = self.rewrite(first)
