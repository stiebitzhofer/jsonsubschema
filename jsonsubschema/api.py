'''
Created on June 24, 2019
@author: Andrew Habib
'''

from jsonsubschema._canonicalization import (
    canonicalize_schema,
    simplify_schema_and_embed_checkers
)
from jsonsubschema._dialects import to_draft4
from jsonsubschema.exceptions import UnsupportedRecursiveRef


def prepare_operand(s, which_side):
    # Resolve references and rewrite keywords of newer drafts. Then canonicalize
    # and embed checkers before starting the subtype checking.
    # This also validates input schemas and canonicalized schemas.

    # At the moment, recursive/circular refs are not supported and hence,
    # resolving them throws a RecursionError.
    try:
        return simplify_schema_and_embed_checkers(
            canonicalize_schema(to_draft4(s)))
    except RecursionError:
        # avoid cluttering output by unchaining the recursion error
        raise UnsupportedRecursiveRef(s, which_side) from None


def prepare_operands(s1, s2):
    return prepare_operand(s1, 'LHS'), prepare_operand(s2, 'RHS')


def isSubschema(s1, s2):
    ''' Entry point for schema subtype checking. '''
    s1, s2 = prepare_operands(s1, s2)
    return s1.isSubtype(s2)


def meet(s1, s2):
    ''' Entry point for schema meet operation. '''
    s1, s2 = prepare_operands(s1, s2)
    return s1.meet(s2)


def join(s1, s2):
    ''' Entry point for schema join operation. '''
    s1, s2 = prepare_operands(s1, s2)
    return s1.join(s2)


def isEquivalent(s1, s2):
    ''' Entry point for schema equivalence check operation. '''
    return isSubschema(s1, s2) and isSubschema(s2, s1)
