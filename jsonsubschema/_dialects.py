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
from jsonsubschema.exceptions import UnsupportedDraft, UnsupportedKeyword

DRAFT_4, DRAFT_6, DRAFT_7, DRAFT_2019 = 4, 6, 7, 2019

_VALIDATORS = {
    DRAFT_6: jsonschema.Draft6Validator,
    DRAFT_7: jsonschema.Draft7Validator,
    DRAFT_2019: jsonschema.Draft201909Validator,
}

# The drafts that introduced keywords we do not support.
_UNSUPPORTED = {
    "contains": DRAFT_6,
    "propertyNames": DRAFT_6,
    "unevaluatedItems": DRAFT_2019,
    "unevaluatedProperties": DRAFT_2019,
    "$recursiveRef": DRAFT_2019,
}
# Keywords of later drafts. They are unknown to the supported ones, but if there
# is no declared draft, they are probably used on purpose.
_LATER = {"prefixItems", "$dynamicRef"}

_TOP = {}
_BOT = {"not": {}}


def get_declared_draft(schema):
    ''' The draft according to $schema, or None if there is none. '''
    uri = schema.get("$schema") if isinstance(schema, dict) else None
    match = re.match(
        r"https?://json-schema\.org/draft(?:-0|/)(\d+)", str(uri))
    return int(match[1]) if match else None


def load(schema):
    ''' Validate a schema according to its draft, and resolve its references.
        Returns a rewriter for its draft, and the parts of the schema, all of
        which apply. '''

    draft = get_declared_draft(schema)
    if draft is not None and draft > DRAFT_2019:
        raise UnsupportedDraft(schema["$schema"])
    _VALIDATORS.get(draft, config.VALIDATOR).check_schema(schema)
    rewriter = Rewriter(draft)
    if not isinstance(schema.get("$ref"), str):
        return rewriter, [jsonref.JsonRef.replace_refs(schema)]

    # Move a reference at the root one level down. Otherwise, jsonref resolves
    # all others relative to its target instead of the document.
    schema = dict(schema)
    reference = {"$ref": schema.pop("$ref")}
    schema["allOf"] = [*schema.get("allOf", []), reference]
    schema = jsonref.JsonRef.replace_refs(schema)
    *others, reference = schema["allOf"]
    if not rewriter.respects_siblings:
        return rewriter, [reference]
    siblings = {**schema, "allOf": others}
    if not others:
        del siblings["allOf"]
    return rewriter, [siblings, reference]


def to_draft4(schema):
    ''' Rewrite a schema to an equivalent one without references that is
        suitable for Draft 4. '''
    rewriter, parts = load(schema)
    parts = [i for i in map(rewriter.rewrite, parts) if i] or [_TOP]
    return parts[0] if len(parts) == 1 else {"allOf": parts}


class Rewriter:

    def __init__(self, draft):
        self.draft = draft

    @property
    def respects_siblings(self):
        ''' Whether keywords next to a reference are in effect. '''
        return self.draft is not None and self.draft >= DRAFT_2019

    def supports(self, draft):
        ''' Whether keywords of the given draft are in effect. Without a
            declared draft, this is assumed, since they are used on purpose. '''
        return self.draft is None or self.draft >= draft

    def rewrite(self, schema):
        if isinstance(schema, jsonref.JsonRef):
            target = self.rewrite(schema.__subject__)
            siblings = {k: v for k, v in schema.__reference__.items()
                        if k != "$ref"}
            if not self.respects_siblings:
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
            if k in _LATER:
                if self.draft is None:
                    raise UnsupportedKeyword(k)
                continue
            if k == "format" and config.IGNORE_FORMAT:
                continue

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
            elif k not in ("items", "additionalItems",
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
        if isinstance(first, list):
            if first:
                ret["items"] = [self.rewrite(i) for i in first]
                if others is not None:
                    ret["additionalItems"] = self.rewrite(others)
            elif others is not None:
                ret["items"] = self.rewrite(others)
        elif first is not None:
            ret["items"] = self.rewrite(first)
