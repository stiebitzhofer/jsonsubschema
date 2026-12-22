'''
Regular expressions as sets of strings.

JSON Schema patterns are unanchored searches in which ^ and $ are anchors.
The greenery library, in contrast, matches whole strings, treats ^ and $ as
literals, and only knows a subset of the usual escapes. This module
translates between the two and provides set operations on the results.

Throughout, None stands for "no constraint", i.e. every string. It is
distinct from "", which is the regex that matches only the empty string.
'''

import functools
import re

from greenery import parse as greenery_parse
from greenery.rxelems import from_fsm

from jsonsubschema.exceptions import UnsupportedRegex

_SPECIAL = set("\\[]|().?*+{}")
_SPECIAL_IN_CLASS = set("\\[]^-")
_KEPT_ESCAPES = set("dDwWsStnrfv")
_QUANTIFIER = re.compile(r"(?:[*+?]|\{\d+(?:,\d*)?\})")


class OpaqueRegex(str):
    ''' A pattern we cannot translate, kept in its JSON Schema form. It can
        be compared for equality, but not combined with other patterns. '''


def from_json_pattern(pattern):
    ''' Translate a JSON Schema pattern to a greenery regex. '''

    try:
        return _translate(pattern)
    except UnsupportedRegex:
        return OpaqueRegex(pattern)


def to_json_pattern(regex):
    ''' Translate a greenery regex to an equivalent JSON Schema pattern. '''

    if isinstance(regex, OpaqueRegex):
        return str(regex)
    # Copy escapes and character classes verbatim; elsewhere, ^ and $ are
    # literals for greenery and hence need escaping.
    escaped = re.sub(r"\\.|\[(?:\\.|[^\]\\])*\]|[$^]",
                     lambda m: "\\" + m[0] if m[0] in "^$" else m[0], regex,
                     flags=re.DOTALL)
    return "^(?:" + escaped + ")$"


@functools.lru_cache(maxsize=1024)
def _to_automaton(regex):
    try:
        return greenery_parse(regex).to_fsm()
    except Exception as e:  # greenery raises various undocumented types
        raise UnsupportedRegex(regex) from e


def to_automaton(regex):
    ''' Automata support &, |, difference(), and empty(). They are a lot
        cheaper to combine than regexes. '''

    # Check here since the cache does not distinguish equal strings.
    if isinstance(regex, OpaqueRegex):
        raise UnsupportedRegex(str(regex))
    return _to_automaton(".*" if regex is None else regex)


def from_automaton(automaton):
    return str(from_fsm(automaton).reduce())


def matches(regex, string):
    return regex is None or to_automaton(regex).accepts(string)


def is_empty(regex):
    return regex is not None and to_automaton(regex).empty()


def meet(r1, r2):
    if r1 is None or r1 == r2:
        return r2
    if r2 is None:
        return r1
    return from_automaton(to_automaton(r1) & to_automaton(r2))


def join(r1, r2):
    if r1 is None or r2 is None:
        return None
    if r1 == r2:
        return r1
    return from_automaton(to_automaton(r1) | to_automaton(r2))


def complement(regex):
    return from_automaton(to_automaton(regex).everythingbut())


def is_subset(r1, r2):
    if r2 is None or r1 == r2:
        return True
    return to_automaton(r1).difference(to_automaton(r2)).empty()


def length_range(shortest, longest):
    ''' The regex for strings within the given lengths; longest may be None. '''
    if longest is None:
        return ".{%d,}" % shortest if shortest else None
    return ".{%d,%d}" % (shortest, longest)


def literal(string):
    ''' The regex that matches exactly the given string. '''
    return "".join(map(_quote, string))


def _quote(char):
    return "\\" + char if char in _SPECIAL else char


def _quote_in_class(char):
    return "\\" + char if char in _SPECIAL_IN_CLASS else char


@functools.lru_cache(maxsize=1024)
def _translate(pattern):
    reader = _Reader(pattern)
    regex = _render(reader.alternatives(), True, True, pattern)
    if reader.pos != len(pattern):
        raise UnsupportedRegex(pattern)
    return regex


class _Reader:
    ''' Splits a pattern into alternatives, i.e. lists of items. An item is
        "^" or "$" for an anchor, (group, quantifier) for a group, where group
        is again a list of alternatives, or [regex] for anything else. '''

    def __init__(self, pattern):
        self.pattern = pattern
        self.pos = 0

    def unsupported(self):
        return UnsupportedRegex(self.pattern)

    def peek(self, length=1):
        return self.pattern[self.pos:self.pos + length]

    def take(self, length=1):
        taken = self.peek(length)
        if len(taken) < length:
            raise self.unsupported()
        self.pos += length
        return taken

    def alternatives(self):
        result = [[]]
        while self.peek() and self.peek() != ")":
            if self.peek() == "|":
                self.take()
                result.append([])
            else:
                result[-1].append(self.item())
        return result

    def item(self):
        char = self.take()
        if char in "^$":
            return char
        if char == "(":
            if self.peek() == "?":
                name = re.compile(r"\?(?::|P?<\w+>)").match(
                    self.pattern, self.pos)
                if not name:  # lookaround, flags, ...
                    raise self.unsupported()
                self.pos = name.end()
            group = self.alternatives()
            if self.take() != ")":
                raise self.unsupported()
            return (group, self.quantifier())
        if char == "[":
            atom = self.char_class()
        elif char == "\\":
            atom, literal_char = self.escape()
            if literal_char is not None:
                atom = _quote(literal_char)
        elif char == ".":
            atom = char
        elif char in "*+?":
            raise self.unsupported()
        else:
            atom = _quote(char)
        return [atom + self.quantifier()]

    def quantifier(self):
        match = _QUANTIFIER.match(self.pattern, self.pos)
        if not match:
            return ""
        self.pos = match.end()
        if self.peek() == "?":  # laziness does not affect what is matched
            self.take()
        return match[0]

    def escape(self):
        ''' Returns either a greenery escape or a single literal char. '''
        char = self.take()
        if char in _KEPT_ESCAPES:
            return "\\" + char, None
        if char in "xu":
            digits = self.take(2 if char == "x" else 4)
            if not re.fullmatch("[0-9a-fA-F]+", digits):
                raise self.unsupported()
            return None, chr(int(digits, 16))
        if char.isalnum():  # \b, back references, \p{...}, ...
            raise self.unsupported()
        return None, char

    def char_class(self):
        result = "["
        if self.peek() == "^":
            result += self.take()
        first = True
        while first or self.peek() != "]":
            first = False
            escape, char = self.class_member()
            if escape:
                result += escape
                continue
            result += _quote_in_class(char)
            if self.peek() == "-" and self.peek(2) != "-]":
                self.take()
                escape, char = self.class_member()
                if escape:
                    raise self.unsupported()
                result += "-" + _quote_in_class(char)
        self.take()
        return result + "]"

    def class_member(self):
        char = self.take()
        return self.escape() if char == "\\" else (None, char)


def _render(alternatives, left, right, pattern):
    ''' Render alternatives as greenery regex. If left is True, anything may
        precede a match unless there is a ^. If it is False, we already are at
        the beginning, so ^ is redundant. If it is None, we are in the middle,
        where ^ is not supported. Accordingly for right and $. '''

    return "|".join(_render_items(items, left, right, pattern)
                    for items in alternatives)


def _render_items(items, left, right, pattern):
    items = list(items)
    while items and items[0] == "^" and left is not None:
        items.pop(0)
        left = False
    while items and items[-1] == "$" and right is not None:
        items.pop()
        right = False
    if not items:
        return ".*" if left or right else ""

    result = ""
    for i, item in enumerate(items):
        before = left if i == 0 else None
        after = right if i == len(items) - 1 else None
        if isinstance(item, str):  # an anchor in the middle
            raise UnsupportedRegex(pattern)
        if isinstance(item, tuple):
            group, quantifier = item
            if not quantifier and _has_anchor(group):
                # Unanchored alternatives of the group extend it themselves.
                result += "(" + _render(group, before, after, pattern) + ")"
                continue
            regex = "(" + _render(group, None, None, pattern) + ")" + quantifier
        else:
            regex = item[0]
        if before and regex != ".*":
            result += ".*"
        result += regex
        if after and regex != ".*":
            result += ".*"
    return result


def _has_anchor(alternatives):
    return any(isinstance(item, str)
               or isinstance(item, tuple) and _has_anchor(item[0])
               for items in alternatives for item in items)
