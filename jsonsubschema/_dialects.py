'''
Support for schemas of newer drafts.

The type checking is based on Draft 4. This module resolves references and
rewrites everything that has been introduced since then to equivalent Draft 4
constructs, except for const, which is supported natively. Keywords that cannot
be rewritten are rejected, as ignoring them would lead to wrong results.
'''

import json
import re
from urllib.parse import quote, urldefrag, urljoin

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

# The drafts that introduced the keywords which we take over as they are.
_INTRODUCED = {
    "contains": DRAFT_6,
    "propertyNames": DRAFT_6,
    "minContains": DRAFT_2019,
    "maxContains": DRAFT_2019,
}
# Give up on unevaluated properties or items if there are more combinations of
# subschemas that may apply.
MAX_COMBINATIONS = 64
# Keywords of later drafts. They are unknown to the supported ones, but if there
# is no declared draft, they are probably used on purpose.
_LATER = {"prefixItems", "$dynamicRef"}

# Keeps the target of a reference in the schema with its siblings, as these may
# refer to what the target evaluates. It is not a string, so it cannot be in
# conflict with other keywords.
TARGET = object()

_TOP = {}
_BOT = {"not": {}}


def get_declared_draft(schema):
    ''' The draft according to $schema, or None if there is none. '''
    uri = schema.get("$schema") if isinstance(schema, dict) else None
    match = re.match(
        r"https?://json-schema\.org/draft(?:-0|/)(\d+)", str(uri))
    return int(match[1]) if match else None


# Their values are not schemas, so they do not contain references.
_NOT_SCHEMAS = {"enum", "const", "default", "examples"}
# Within these, all keys are names instead of keywords.
_HAVE_NAMES = {"properties", "patternProperties", "definitions", "$defs",
               "dependencies", "dependentSchemas"}


def localize_references(schema, draft):
    ''' A subschema with an id is a document of its own, so pointers within it
        are relative to it. Make them relative to the root instead. '''

    def get_id(node):
        if "$ref" in node and (draft is None or draft < DRAFT_2019):
            # A reference makes its siblings ineffective.
            return None
        for key, is_known in (("$id", draft is None or draft >= DRAFT_6),
                              ("id", draft is None or draft < DRAFT_6)):
            if is_known and isinstance(node.get(key), str):
                return node[key]
        return None

    def visit(node, pointer, base, document, has_names=False):
        ''' The document is the pointer to the closest one. '''
        if isinstance(node, list):
            return [visit(v, f"{pointer}/{i}", base, document)
                    for i, v in enumerate(node)]
        if not isinstance(node, dict):
            return node
        if not has_names:
            own = urldefrag(urljoin(base, get_id(node) or ""))[0]
            if own != base:
                base, document = own, pointer
        ret = {}
        for k, v in node.items():
            if has_names:
                is_schema, names = True, False
            else:
                is_schema, names = k not in _NOT_SCHEMAS, k in _HAVE_NAMES
            if k == "$ref" and not has_names and isinstance(v, str) \
                    and (v == "#" or v.startswith("#/")):
                v = "#" + quote(document) + v[1:]
            elif is_schema:
                key = k.replace("~", "~0").replace("/", "~1")
                v = visit(v, f"{pointer}/{key}", base, document, names)
            ret[k] = v
        return ret

    return visit(schema, "", "https://root.invalid/", "")


def load(schema):
    ''' Validate a schema according to its draft, and resolve its references.
        Returns a rewriter for its draft, and the parts of the schema, all of
        which apply. '''

    draft = get_declared_draft(schema)
    if draft is not None and draft > DRAFT_2019:
        raise UnsupportedDraft(schema["$schema"])
    _VALIDATORS.get(draft, config.VALIDATOR).check_schema(schema)
    schema = localize_references(schema, draft)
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
    siblings = {**schema, "allOf": others, TARGET: reference}
    if not others:
        del siblings["allOf"]
    return rewriter, [siblings, reference]


def get_siblings(reference):
    ''' The keywords next to a reference. '''
    ret = {k: v for k, v in reference.__reference__.items() if k != "$ref"}
    if ret:
        ret[TARGET] = reference.__subject__
    return ret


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
            if not self.respects_siblings:
                return target
            siblings = self.rewrite(get_siblings(schema))
            return {"allOf": [target, siblings]} if siblings else target

        if schema is True:
            return _TOP
        if schema is False:
            return _BOT

        ret, conjuncts = {}, []
        for k, v in schema.items():
            if k in ("definitions", "$defs", TARGET):
                # All references to them are resolved.
                continue
            if k == "$recursiveRef" and self.supports(DRAFT_2019):
                raise UnsupportedKeyword(k)
            if k in _INTRODUCED and not self.supports(_INTRODUCED[k]):
                continue
            if k in ("unevaluatedItems", "unevaluatedProperties"):
                if self.supports(DRAFT_2019):
                    conjuncts.append(self.rewrite_unevaluated(schema, k))
                continue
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
            elif k in ("not", "additionalProperties", "contains",
                       "propertyNames"):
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

    def rewrite_unevaluated(self, schema, keyword):
        ''' The restriction of what no applicable subschema evaluates. It is an
            equivalent one only in conjunction with the rest of the schema. '''
        value = self.rewrite(schema[keyword])
        if not value:
            return _TOP
        others = {k: v for k, v in schema.items() if k != keyword}
        cases = []
        for conditions, evaluated in self.get_cases(others, keyword):
            conditions = list(conditions.values())
            if evaluated is None:
                closed = _TOP
            elif keyword == "unevaluatedItems":
                closed = {"items": [_TOP] * evaluated,
                          "additionalItems": value} if evaluated \
                    else {"items": value}
            else:
                closed = {"additionalProperties": value}
                for k, names in zip(("properties", "patternProperties"),
                                    evaluated):
                    closed[k] = {i: _TOP for i in sorted(names)}
            cases.append({"allOf": [*conditions, closed]}
                         if conditions else closed)
        return cases[0] if len(cases) == 1 else {"anyOf": cases}

    def get_cases(self, schema, keyword):
        ''' What the subschemas that may apply evaluate, as a list of pairs:
            the additional conditions, and either None for everything, the
            number of items, or the names and patterns of properties.

            Whatever is valid if only some of the applicable subschemas are
            considered is also valid if all of them are. So there is no need
            for a condition that further ones do not apply. '''

        is_items = keyword == "unevaluatedItems"
        nothing = 0 if is_items else (frozenset(), frozenset())

        def join(e1, e2):
            if e1 is None or e2 is None:
                return None
            return max(e1, e2) if is_items \
                else (e1[0] | e2[0], e1[1] | e2[1])

        def simplify(cases):
            ''' Drop cases that are covered by a more general one. '''
            ret = []
            for i, (c1, e1) in enumerate(cases):
                if not any((c2.keys() < c1.keys()
                            or c2.keys() == c1.keys() and (e1 != e2 or j < i))
                           and join(e1, e2) == e2
                           for j, (c2, e2) in enumerate(cases) if i != j):
                    ret.append((c1, e1))
            if len(ret) > MAX_COMBINATIONS:
                raise UnsupportedKeyword(keyword)
            return ret

        def combine(cases1, cases2):
            return simplify([({**c1, **c2}, join(e1, e2))
                             for c1, e1 in cases1 for c2, e2 in cases2])

        def under(condition, cases):
            key = json.dumps(condition, sort_keys=True)
            return [({key: condition, **c}, e) for c, e in cases]

        if isinstance(schema, jsonref.JsonRef):
            siblings = get_siblings(schema)
            return self.get_cases(siblings or schema.__subject__, keyword)
        if isinstance(schema, bool):
            return [({}, nothing)]

        if is_items and "contains" in schema:
            # According to the specification, contains does not evaluate items.
            # But it does according to common validators.
            raise UnsupportedKeyword(f"{keyword} together with contains")
        evaluated = nothing
        if keyword in schema:
            evaluated = None
        elif not is_items:
            if "additionalProperties" in schema:
                evaluated = None
            else:
                evaluated = tuple(frozenset(schema.get(k, ())) for k in (
                    "properties", "patternProperties"))
        elif isinstance(schema.get("items"), list):
            evaluated = None if "additionalItems" in schema \
                else len(schema["items"])
        elif "items" in schema:
            evaluated = None
        ret = [({}, evaluated)]

        for i in [*schema.get("allOf", ()),
                  *(schema[k] for k in (TARGET,) if k in schema)]:
            ret = combine(ret, self.get_cases(i, keyword))
        for k in ("anyOf", "oneOf"):
            if k not in schema:
                continue
            branches = [under(self.rewrite(i), self.get_cases(i, keyword))
                        for i in schema[k]]
            cases = [({}, nothing)]
            for i in branches:
                # Several alternatives of anyOf may apply.
                cases = simplify(cases + (
                    combine(cases, i) if k == "anyOf" else i))
            ret = combine(ret, cases)
        if "if" in schema and self.supports(DRAFT_7):
            condition = self.rewrite(schema["if"])
            positive = self.get_cases(schema["if"], keyword)
            if "then" in schema:
                positive = combine(
                    positive, self.get_cases(schema["then"], keyword))
            negative = self.get_cases(schema.get("else", True), keyword)
            ret = combine(ret, simplify([
                ({}, nothing), *under(condition, positive),
                *under({"not": condition}, negative)]))
        dependencies = [*schema.get("dependentSchemas", {}).items()]
        if self.draft is None:
            # Usually, they are only known to older drafts.
            dependencies += schema.get("dependencies", {}).items()
        for name, i in dependencies:
            if isinstance(i, list):
                continue
            required = {"type": "object", "required": [name]}
            ret = combine(ret, simplify([({}, nothing), *under(
                required, self.get_cases(i, keyword))]))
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
