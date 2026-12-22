'''
Relations between the formats of strings, and checks of single values.

Unknown formats are supported, but only known to be equivalent to themselves.
'''

import datetime
import ipaddress
import itertools
import re

# All formats that include the given one. They are transitive.
_INCLUDED_BY = {
    "email": {"idn-email"},
    "hostname": {"idn-hostname"},
    "uri": {"uri-reference", "iri", "iri-reference"},
    "uri-reference": {"iri-reference"},
    "iri": {"iri-reference"},
}

# No string has more than one of these formats.
_DISJOINT = {"date", "time", "date-time", "duration", "email", "idn-email",
             "ipv4", "ipv6", "uuid"}

_DATE = r"([0-9]{4})-([0-9]{2})-([0-9]{2})"
_TIME = r"([01][0-9]|2[0-3]):[0-5][0-9]:[0-5][0-9](\.[0-9]+)?"
_OFFSET = r"(Z|[+-]([01][0-9]|2[0-3]):[0-5][0-9])"
# Including leap seconds, and variants whose support differs.
_LENIENT_TIME = r"[0-9]{2}:[0-9]{2}(:[0-9]{2}([.,][0-9]+)?)?" \
                r"([Zz]|[+-][0-9]{2}(:?[0-9]{2})?)?"
_LABEL = r"[A-Za-z0-9]([A-Za-z0-9-]{0,61}[A-Za-z0-9])?"
_HOST = rf"{_LABEL}(\.{_LABEL})*"
_ATOM = r"[A-Za-z0-9_+-]+"
_CHARS = r"([A-Za-z0-9._~!$&'()*+,;=@/-]|%[0-9A-Fa-f]{2})*"
_TAIL = rf"(\?{_CHARS})?(#{_CHARS})?"
_SCHEME = r"[A-Za-z][A-Za-z0-9+.-]*:"
_NOT_IN_IRI = r'[\s<>"{}|\\^`]'


def includes(wide, narrow):
    ''' Whether all strings of the narrow format have the wide one, too. '''
    return wide == narrow or wide in _INCLUDED_BY.get(narrow, ())


def are_disjoint(f1, f2):
    return {f1, f2} <= _DISJOINT \
        and not includes(f1, f2) and not includes(f2, f1)


def is_consistent(required, excluded):
    ''' Whether there may be strings that have all of the required formats, but
        none of the excluded ones. '''
    return not any(includes(i, j) for i in excluded for j in required) \
        and not any(are_disjoint(i, j)
                    for i, j in itertools.combinations(required, 2))


def simplify(required, excluded):
    ''' Drop formats that are implied by other ones. '''
    required = frozenset(i for i in required if not any(
        i != j and includes(i, j) for j in required))
    excluded = frozenset(i for i in excluded if not any(
        i != j and includes(j, i) for j in excluded)
        and not any(are_disjoint(i, j) for j in required))
    return required, excluded


def has_format(value, name):
    ''' Whether a string has a format, or None if we do not know, or if
        validators are likely to disagree. '''
    check = _CHECKS.get(name)
    return check(value) if check else None


def _is_date(value):
    match = re.fullmatch(_DATE, value)
    if not match:
        return False
    year, month, day = map(int, match.groups())
    if year == 0:
        return None
    try:
        datetime.date(year, month, day)
    except ValueError:
        return False
    return True


def _is_time(value):
    if re.fullmatch(_TIME + _OFFSET, value):
        return True
    return None if re.fullmatch(_LENIENT_TIME, value) else False


def _is_date_time(value):
    date, separator, time = value[:10], value[10:11], value[11:]
    results = [_is_date(date), _is_time(time)]
    if False in results or separator not in ("T", "t", " "):
        return False
    return True if results == [True, True] and separator == "T" else None


def _is_duration(value):
    if re.fullmatch(r"P(?=.)([0-9]+Y)?([0-9]+M)?([0-9]+D)?"
                    r"(T(?=.)([0-9]+H)?([0-9]+M)?([0-9]+S)?)?", value):
        # Units must not be skipped, but not all validators care.
        skips = re.search(r"Y[0-9]+D|H[0-9]+S", value)
        return None if skips else True
    if re.fullmatch(r"P[0-9]+W", value):
        return True
    return None if re.fullmatch(r"[+-]?P[0-9A-Z.,]+", value) else False


def _is_email(value):
    if re.fullmatch(rf"{_ATOM}(\.{_ATOM})*@{_HOST}", value):
        return True if len(value) <= 64 else None
    return None if "@" in value else False


def _is_hostname(value):
    if re.fullmatch(_HOST, value) and len(value) <= 253 \
            and "--" not in value and re.search(r"[A-Za-z]", value):
        return True
    return False if not value or re.search(r"\s", value) else None


def _is_ipv4(value):
    if re.fullmatch(r"[0-9]{1,3}(\.[0-9]{1,3}){3}", value):
        if any(int(i) > 255 for i in value.split(".")):
            return False
        return None if re.search(r"(^|\.)0[0-9]", value) else True
    return False


def _is_ipv6(value):
    if "%" in value or re.search(r"(:|\.)0[0-9]+\.|\.0[0-9]", value):
        return None
    try:
        ipaddress.IPv6Address(value)
    except ValueError:
        return False
    return True


def _is_uuid(value):
    return bool(re.fullmatch(
        r"[0-9A-Fa-f]{8}(-[0-9A-Fa-f]{4}){3}-[0-9A-Fa-f]{12}", value))


def _is_json_pointer(value):
    return bool(re.fullmatch(r"(/([^~/]|~[01])*)*", value))


def _is_uri(value):
    if re.fullmatch(rf"{_SCHEME}//{_HOST}(:[0-9]{{1,4}})?(/{_CHARS})?{_TAIL}",
                    value):
        return True
    return None if value.isascii() and _is_iri(value) is None else False


def _is_uri_reference(value):
    if _is_uri(value) or re.fullmatch(
            rf"(/(?!/)|[A-Za-z0-9._~-]+(?![^/?#])){_CHARS}{_TAIL}|{_TAIL}", value):
        return True
    return None if value.isascii() \
        and _is_iri_reference(value) is None else False


def _is_iri(value):
    if not re.match(_SCHEME, value) or re.search(_NOT_IN_IRI, value):
        return False
    return None


def _is_iri_reference(value):
    return False if re.search(_NOT_IN_IRI, value) else None


def _or_included(check, narrower):
    return lambda value: narrower(value) or check(value)


_CHECKS = {
    "date": _is_date,
    "time": _is_time,
    "date-time": _is_date_time,
    "duration": _is_duration,
    "email": _is_email,
    "idn-email": _is_email,
    "hostname": _is_hostname,
    "idn-hostname": _is_hostname,
    "ipv4": _is_ipv4,
    "ipv6": _is_ipv6,
    "uuid": _is_uuid,
    "json-pointer": _is_json_pointer,
    "uri": _is_uri,
    "uri-reference": _is_uri_reference,
    "iri": _or_included(_is_iri, _is_uri),
    "iri-reference": _or_included(_is_iri_reference, _is_uri_reference),
}
