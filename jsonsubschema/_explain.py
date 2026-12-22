'''
Explains why a schema is not a subschema of another one.

A schema is a conjunction of its keywords. Hence, we find the reasons by
checking each keyword of the right-hand side on its own, and by descending into
properties, items, etc. of those that are not satisfied. Every reason thus
relies on the actual subtype check.
'''

import json
import re
from urllib.parse import unquote

import jsonref

from jsonsubschema._canonicalization import (
    canonicalize_dict, simplify_schema_and_embed_checkers)
from jsonsubschema._checkers import (
    JSONanyOfFactory, JSONbot, JSONTypeArray, JSONTypeObject, JSONTypeString,
    alternatives_of, get_default_types_except, is_bot, is_top, subtract)
from jsonsubschema._dialects import DRAFT_2019, TARGET, get_siblings, load
from jsonsubschema._regex import literals
from jsonsubschema.exceptions import _UnsupportedCase

_LOWER = ("minimum", "exclusiveMinimum")
_UPPER = ("maximum", "exclusiveMaximum")
# Keywords that only have a meaning together with others.
_GROUPS = {
    "minimum": ("minimum", "exclusiveMinimum"),
    "maximum": ("maximum", "exclusiveMaximum"),
    "items": ("items", "additionalItems"),
    "additionalProperties": (
        "properties", "patternProperties", "additionalProperties"),
    "if": ("if", "then", "else"),
    "contains": ("contains", "minContains", "maxContains"),
}
_DEPENDENT = {"additionalItems": "items", "then": "if", "else": "if",
              "minContains": "contains", "maxContains": "contains"}
_UNEVALUATED = ("unevaluatedProperties", "unevaluatedItems")
# What the schema false is equivalent to. It has no keyword to refer to.
_FALSE = {"not": {}}
_IGNORED = {"$schema", "$id", "$defs", "definitions", "$comment", "title",
            "description", "examples", "default", TARGET}


def _join(pointer, *keys):
    return pointer + "".join(
        "/" + str(i).replace("~", "~0").replace("/", "~1") for i in keys)


def _show(value):
    text = json.dumps(value, ensure_ascii=False)
    return text if len(text) <= 200 else text[:197] + "..."


class _Location:
    ''' The schemas in the left-hand side that contribute to a value. '''

    def __init__(self, nodes, pointer):
        self.nodes = nodes
        # That of the closest schema.
        self.pointer = nodes[0][1] if nodes else pointer

    def find(self, *keywords):
        ''' The pointer, keyword, and value of the first one present. '''
        for keyword in keywords:
            for node, pointer in self.nodes:
                if keyword in node:
                    return pointer, keyword, node[keyword]
        return None


class Explainer:

    def __init__(self, s1, s2, lhs):
        self.lhs = lhs
        self.lhs_rewriter, self.lhs_parts = load(s1)
        self.rewriter, self.rhs_parts = load(s2)
        self.prepared = {}
        # Their ids serve as keys, so they must not be reused.
        self.nodes = []
        self.unsupported = None

    def explain(self):
        location = _Location([j for i in self.lhs_parts
                              for j in self.contributions(i, "")], "")
        ret = []
        for part in self.rhs_parts:
            ret += self.compare(self.lhs, location, part, "", "")
        if not ret and self.unsupported is not None:
            # Nothing is certainly wrong, but we do not know.
            raise self.unsupported
        unique = {json.dumps(i, sort_keys=True): i for i in ret}
        return list(unique.values())

    # Schemas and their locations

    @staticmethod
    def conjuncts(schema, pointer, rewriter):
        ''' Resolve references, and split allOf. '''
        if isinstance(schema, jsonref.JsonRef):
            reference = schema.__reference__
            uri = reference["$ref"]
            target = unquote(uri[1:]) if uri.startswith("#") else uri
            yield from Explainer.conjuncts(
                schema.__subject__, target, rewriter)
            if rewriter.respects_siblings and len(reference) > 1:
                yield from Explainer.conjuncts(
                    get_siblings(schema), pointer, rewriter)
        elif isinstance(schema, bool):
            if not schema:
                yield _FALSE, pointer
        else:
            yield schema, pointer
            for i, member in enumerate(schema.get("allOf", [])):
                yield from Explainer.conjuncts(
                    member, _join(pointer, "allOf", i), rewriter)

    def contributions(self, schema, pointer):
        for node, pointer in self.conjuncts(
                schema, pointer, self.lhs_rewriter):
            yield node, pointer
            for k in ("anyOf", "oneOf"):
                for i, member in enumerate(node.get(k, [])):
                    yield from self.contributions(member, _join(pointer, k, i))
            for k in ("then", "else"):
                if k in node and "if" in node:
                    yield from self.contributions(node[k], _join(pointer, k))

    def at_property(self, location, name):
        nodes = []
        for node, pointer in location.nodes:
            if name in node.get("properties", {}):
                nodes += self.contributions(
                    node["properties"][name],
                    _join(pointer, "properties", name))
        return _Location(nodes, location.pointer)

    def at_item(self, location, index):
        nodes = []
        for node, pointer in location.nodes:
            keys, items = ("items",), node.get("items")
            if isinstance(items, list):
                if index < len(items):
                    keys, items = ("items", index), items[index]
                else:
                    keys = ("additionalItems",)
                    items = node.get("additionalItems")
            if items is not None:
                nodes += self.contributions(items, _join(pointer, *keys))
        return _Location(nodes, location.pointer)

    # Checks

    def prepare(self, schema, key=None, unevaluated=None):
        ''' The canonical form of a schema, or only of the restriction by the
            given keyword for unevaluated properties or items. '''
        if key not in self.prepared or key is None:
            schema = self.rewriter.rewrite_unevaluated(schema, unevaluated) \
                if unevaluated else self.rewriter.rewrite(schema)
            self.prepared[key] = simplify_schema_and_embed_checkers(
                canonicalize_dict(schema))
        return self.prepared[key]

    def is_satisfied(self, lhs, schema, key=None, unevaluated=None):
        ''' Whether lhs is a subtype, or None if we do not know. '''
        try:
            return lhs.isSubtype(self.prepare(schema, key, unevaluated))
        except _UnsupportedCase as e:
            self.unsupported = e
            return None

    def compare(self, lhs, location, schema, pointer, field):
        if is_bot(lhs) or self.is_satisfied(lhs, schema, id(schema)):
            return []
        ret = []
        for node, node_pointer in self.conjuncts(
                schema, pointer, self.rewriter):
            self.nodes.append(node)
            for keyword in node:
                if keyword in _IGNORED or keyword == "allOf" \
                        or _DEPENDENT.get(keyword) in node:
                    continue
                group = {k: node[k] for k in _GROUPS.get(keyword, (keyword,))
                         if k in node}
                if keyword == "additionalProperties":
                    # Only the names matter here, not the values.
                    for k in ("properties", "patternProperties"):
                        group[k] = dict.fromkeys(group.get(k, {}), {})
                is_unevaluated = keyword in _UNEVALUATED
                if is_unevaluated and not self.rewriter.supports(DRAFT_2019):
                    continue
                if self.is_satisfied(
                        lhs, node if is_unevaluated else group,
                        (id(node), keyword),
                        keyword if is_unevaluated else None) is not False:
                    continue
                context = _Context(self, lhs, location, node, node_pointer,
                                   field, keyword)
                ret += context.explain()
        return ret


class _Context:
    ''' A keyword of the right-hand side that is not satisfied. '''

    def __init__(self, explainer, lhs, location, node, pointer, field, rule):
        self.explainer = explainer
        self.lhs = lhs
        self.location = location
        self.node = node
        self.value = node[rule]
        self.pointer = pointer
        self.field = field
        self.rule = rule

    def explain(self):
        handler = getattr(self, "explain_" + self.rule, None)
        ret = []
        if handler:
            try:
                ret = handler()
            except _UnsupportedCase:
                pass
        return ret or [self.reason(self.describe())]

    def reason(self, message, *keys, field=None, path=None, **more):
        is_false = self.node is _FALSE
        return {
            "field": self.field if field is None else field,
            "path": self.location.pointer if path is None else path,
            "basePath": self.pointer if is_false
            else _join(self.pointer, self.rule, *keys),
            "rule": "false" if is_false else self.rule,
            "message": message, **more}

    def compare(self, lhs, location, schema, *keys, field=None, rule=None):
        return self.explainer.compare(
            lhs, location, schema,
            _join(self.pointer, rule or self.rule, *keys),
            self.field if field is None else field)

    def of_type(self, name, default):
        if is_top(self.lhs):
            return [default({})]
        return [i for i in alternatives_of(self.lhs) if i.type == name]

    # Simple keywords

    def describe(self):
        rule, value = self.rule, self.value
        if rule in _LOWER + _UPPER:
            is_lower = rule in _LOWER
            found = self.location.find(*(_LOWER if is_lower else _UPPER))
            name = "lower" if is_lower else "upper"
            actual = f"{found[1]} is {_show(found[2])}" if found \
                else f"there is no {name} limit"
            if self.node.get("exclusive" + rule[0].upper() + rule[1:]) is True:
                value = f"{value} (exclusive)"
            return f"The {name} limit must be at least as strict as " \
                   f"{rule} {value}, but {actual}."
        if rule in ("enum", "const"):
            allowed = value if rule == "enum" else [value]
            found = self.location.find("const", "enum")
            if found:
                actual = found[2] if found[1] == "enum" else [found[2]]
                wrong = [i for i in actual if not any(
                    json.dumps(i) == json.dumps(j) for j in allowed)]
                if wrong:
                    return f"Not allowed: {', '.join(map(_show, wrong))}. " \
                           f"Allowed: {', '.join(map(_show, allowed))}."
            return "Other values than these must not be allowed: " \
                   f"{', '.join(map(_show, allowed))}."
        found = self.location.find(rule)
        if rule == "type":
            types = " or ".join(value) if isinstance(value, list) else value
            if found:
                return f"The type must be {types}, but is {_show(found[2])}."
            return f"The type must be {types}, but other types are allowed."
        if rule == "not" and value in ({}, True):
            return "No value is allowed here."
        if found and found[2] == value:
            return f"{rule} {_show(value)} is not guaranteed in all cases."
        if found:
            return f"{rule} must be at least as strict as {_show(value)}, " \
                   f"but is {_show(found[2])}."
        return f"{rule} {_show(value)} is not guaranteed."

    # Objects

    def explain_required(self):
        return [self.reason(f"The field {_show(name)} must be required.",
                            field=_join(self.field, name))
                for name in self.value if self.explainer.is_satisfied(
                    self.lhs, {"required": [name]}) is False]

    def value_of(self, name):
        return JSONanyOfFactory({"anyOf": [
            i.schema_for_key(name)
            for i in self.of_type("object", JSONTypeObject)]})

    def compare_property(self, name, schema, *keys):
        return self.compare(
            self.value_of(name),
            self.explainer.at_property(self.location, name), schema, *keys,
            field=_join(self.field, name))

    def known_names(self):
        ''' The properties that the left-hand side mentions. '''
        names = {}
        for node, _ in self.location.nodes:
            names.update(dict.fromkeys(node.get("properties", {})))
        for i in self.of_type("object", JSONTypeObject):
            names.update(dict.fromkeys(i.properties))
        return [i for i in names if not is_bot(self.value_of(i))]

    def explain_properties(self):
        ret, unrestricted = [], []
        mentioned = self.known_names()
        for name, schema in self.value.items():
            if self.explainer.is_satisfied(
                    self.lhs, {"properties": {name: schema}}) is not False:
                continue
            if name in mentioned:
                ret += self.compare_property(name, schema, name)
            else:
                unrestricted.append(name)
        # If this is about closing the object, it is reported there.
        if unrestricted and self.node.get("additionalProperties") is not False:
            ret.append(self.reason(
                "These fields have to be restricted or forbidden: "
                f"{', '.join(map(_show, unrestricted))}."))
        elif unrestricted and not ret:
            ret = _Context(self.explainer, self.lhs, self.location, self.node,
                           self.pointer, self.field,
                           "additionalProperties").explain()
        return ret

    def explain_other_properties(self, names, group, message,
                                 unevaluated=None):
        ''' Names are those that the keyword applies to. '''
        ret = []
        for name, schema, keys in names:
            if schema is False or schema == {"not": {}}:
                location = self.explainer.at_property(self.location, name)
                ret.append(self.reason(
                    f"The field {_show(name)} is not allowed.", *keys,
                    field=_join(self.field, name), path=location.pointer))
            else:
                ret += self.compare_property(name, schema, *keys)
        rest = JSONanyOfFactory({"anyOf": [i.meet(JSONTypeObject(
            {"properties": {name: JSONbot() for name, _, _ in names}}))
            for i in self.of_type("object", JSONTypeObject)]})
        if self.explainer.is_satisfied(
                rest, group, unevaluated=unevaluated) is False:
            ret.append(self.reason(message))
        return ret

    def explain_additionalProperties(self):
        properties = self.node.get("properties", {})
        patterns = self.node.get("patternProperties", {})
        names = [(name, self.value, ()) for name in self.known_names()
                 if name not in properties
                 and not any(re.search(i, name) for i in patterns)]
        group = {"properties": dict.fromkeys(properties, {}),
                 "patternProperties": dict.fromkeys(patterns, {}),
                 "additionalProperties": self.value}
        return self.explain_other_properties(
            names, group, self.describe_others("fields"))

    def describe_others(self, name):
        if self.value is False:
            return f"Other {name} must not be allowed."
        return f"Other {name} have to be restricted or forbidden."

    def explain_unevaluatedProperties(self):
        evaluated = [i for _, i in self.explainer.rewriter.get_cases(
            {k: v for k, v in self.node.items() if k != self.rule}, self.rule)]
        # If only some of the cases evaluate a field, we cannot tell more.
        names = [] if None in evaluated else [
            (name, self.value, ()) for name in self.known_names()
            if not any(name in i or any(re.search(k, name) for k in j)
                       for i, j in evaluated)]
        return self.explain_other_properties(
            names, self.node, self.describe_others("fields"), self.rule)

    def explain_unevaluatedItems(self):
        return [self.reason(self.describe_others("items"))]

    def explain_propertyNames(self):
        names = self.explainer.prepare(self.value)
        return self.explain_other_properties(
            [(name, False, ()) for name in self.known_names()
             if not JSONTypeString({
                 "enum": [name], "pattern": literals([name])
                 }).isSubtype(names)],
            {"propertyNames": self.value},
            "Fields whose names do not comply must not be allowed: "
            f"{_show(self.value)}.")

    def explain_patternProperties(self):
        ret = []
        for pattern, schema in self.value.items():
            names = [(name, schema, (pattern,)) for name in self.known_names()
                     if re.search(pattern, name)]
            ret += self.explain_other_properties(
                names, {"patternProperties": {pattern: schema}},
                "Fields whose names match these patterns have to be "
                f"restricted or forbidden: {_show(pattern)}.")
        return ret

    def explain_dependentRequired(self):
        ret = []
        for name, dependency in self.value.items():
            lhs = self.lhs.meet(self.explainer.prepare({"required": [name]}))
            if isinstance(dependency, list):
                dependency = {"required": dependency}
                for i in dependency["required"]:
                    if self.explainer.is_satisfied(
                            lhs, {"required": [i]}) is False:
                        ret.append(self.reason(
                            f"The field {_show(i)} must be required if there "
                            f"is {_show(name)}.", name,
                            field=_join(self.field, i)))
            else:
                ret += self.compare(lhs, self.location, dependency, name)
        return ret

    explain_dependentSchemas = explain_dependentRequired
    explain_dependencies = explain_dependentRequired

    # Arrays

    def explain_items(self):
        arrays = self.of_type("array", JSONTypeArray)
        items = self.value if isinstance(self.value, list) else []
        count = max([len(items), *(len(i.first_items) for i in arrays)])
        ret = []
        for index in range(count + 1):
            lhs = JSONanyOfFactory({"anyOf": [
                i.item_at(index) for i in arrays if i.maxItems > index]})
            rule, keys = "items", ()
            if index < len(items):
                schema, keys = items[index], (index,)
            elif isinstance(self.value, list):
                rule = "additionalItems"
                schema = self.node.get(rule, {})
            else:
                schema = self.value
            location = self.explainer.at_item(self.location, index)
            field = _join(self.field, "*" if index == count else index)
            if schema is False and not is_bot(lhs):
                ret.append({**self.reason("Further items are not allowed.",
                                          field=field), "rule": rule,
                            "basePath": _join(self.pointer, rule, *keys)})
            elif location.nodes:
                ret += self.compare(lhs, location, schema, *keys,
                                    field=field, rule=rule)
            elif self.explainer.is_satisfied(lhs, schema) is False:
                ret.append({**self.reason(
                    "Further items have to be restricted or forbidden."
                    if index == count else "The item has to be restricted.",
                    field=field), "rule": rule,
                    "basePath": _join(self.pointer, rule, *keys)})
        return ret

    def explain_contains(self):
        limits = {"minContains": 1}
        if self.explainer.rewriter.supports(DRAFT_2019):
            limits.update((k, self.node[k]) for k in (
                "minContains", "maxContains") if k in self.node)
        ret = []
        for rule, limit in limits.items():
            if self.explainer.is_satisfied(self.lhs, {
                    "contains": self.value, "minContains": 0,
                    rule: limit}) is not False:
                continue
            message = "At least" if rule == "minContains" else "At most"
            message += f" {limit} of the items must comply with " \
                       f"{_show(self.value)}."
            rule = rule if rule in self.node else self.rule
            ret.append({**self.reason(message), "rule": rule,
                        "basePath": _join(self.pointer, rule)})
        return ret

    # Combinations

    def explain_anyOf(self):
        # Only consider the cases that are not covered.
        cases = get_default_types_except() if is_top(self.lhs) \
            else alternatives_of(self.lhs)
        lhs = JSONanyOfFactory({"anyOf": [
            i for i in cases if self.explainer.is_satisfied(
                i, {"anyOf": self.value}, (id(self.node), "alternatives"))
            is False]})
        if is_bot(lhs):
            return []
        causes = [self.compare(lhs, self.location, schema, i)
                  for i, schema in enumerate(self.value)]
        causes = min(filter(None, causes), key=len, default=[])
        return [self.reason("Not all values comply with one of the "
                            "alternatives.", causes=causes)]

    def explain_oneOf(self):
        return self.explain_anyOf() or [self.reason(
            "Some values may comply with more than one of the alternatives.")]

    def explain_if(self):
        condition = self.explainer.prepare(self.value)
        ret = []
        for keyword, lhs in (("then", self.lhs.meet(condition)),
                             ("else", subtract(self.lhs, condition))):
            if keyword in self.node:
                ret += self.compare(
                    lhs, self.location, self.node[keyword], rule=keyword)
        return ret
