'''
Remembers results during a single call of the API.

Combining schemas yields many equal parts. While a memo is active, equal schemas
are represented by the same object, and operations on the same objects are only
evaluated once. Nothing outlives the call, so callers may modify the results.
'''

import functools
import threading

_active = threading.local()


class _Memo:

    def __init__(self):
        self.objects = {}
        self.results = {}


def _get_memo():
    return getattr(_active, "memo", None)


def with_memo(function):
    ''' Activate a memo during the outermost call of such functions. '''

    @functools.wraps(function)
    def wrapper(*args, **kwargs):
        if _get_memo() is not None:
            return function(*args, **kwargs)
        _active.memo = _Memo()
        try:
            return function(*args, **kwargs)
        finally:
            _active.memo = None
    return wrapper


def memoized(function):
    ''' Remember the results for schemas. Exceptions are not remembered. '''

    @functools.wraps(function)
    def wrapper(*args):
        memo = _get_memo()
        if memo is None:
            return function(*args)
        key = (function, *map(id, args))
        known = memo.results.get(key)
        if known is None:
            # Keep the arguments alive, as their ids could be reused otherwise.
            known = memo.results[key] = (function(*args), args)
        return known[0]
    return wrapper


def unique(cls, schema_class, create, args):
    ''' The object of a class for the given arguments. '''
    memo = _get_memo()
    if memo is None:
        return create()
    kept = []
    key = (cls, _get_key(args, schema_class, kept))
    known = memo.objects.get(key)
    if known is None:
        known = memo.objects[key] = (create(), kept)
    return known[0]


def _get_key(value, schema_class, kept):
    if isinstance(value, schema_class):
        # Equal schemas have the same id, too.
        kept.append(value)
        return id(value)
    if isinstance(value, dict):
        return dict, frozenset(
            (k, _get_key(v, schema_class, kept)) for k, v in value.items())
    if isinstance(value, (list, tuple)):
        return list, tuple(_get_key(i, schema_class, kept) for i in value)
    # Distinguish 1, 1.0, and True. All NaNs are the same.
    return type(value), value if value == value else repr(value)
