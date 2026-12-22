'''
Created on June 24, 2019
@author: Andrew Habib
'''

from jsonsubschema._canonicalization import (
    canonicalize_dict,
    simplify_schema_and_embed_checkers
)
from jsonsubschema._dialects import to_draft4
from jsonsubschema._explain import Explainer
from jsonsubschema._memo import with_memo
from jsonsubschema.exceptions import UnsupportedRecursiveRef


def prepare_operand(s, which_side):
    # Resolve references and rewrite keywords of newer drafts. Then canonicalize
    # and embed checkers before starting the subtype checking.
    # This also validates input schemas.

    # At the moment, recursive/circular refs are not supported and hence,
    # resolving them throws a RecursionError.
    try:
        return simplify_schema_and_embed_checkers(
            canonicalize_dict(to_draft4(s)))
    except RecursionError:
        # avoid cluttering output by unchaining the recursion error
        raise UnsupportedRecursiveRef(s, which_side) from None


def prepare_operands(s1, s2):
    return prepare_operand(s1, 'LHS'), prepare_operand(s2, 'RHS')


@with_memo
def isSubschema(s1, s2):
    ''' Entry point for schema subtype checking. '''
    s1, s2 = prepare_operands(s1, s2)
    return s1.isSubtype(s2)


@with_memo
def meet(s1, s2):
    ''' Entry point for schema meet operation. '''
    s1, s2 = prepare_operands(s1, s2)
    return s1.meet(s2)


@with_memo
def join(s1, s2):
    ''' Entry point for schema join operation. '''
    s1, s2 = prepare_operands(s1, s2)
    return s1.join(s2)


@with_memo
def isEquivalent(s1, s2):
    ''' Entry point for schema equivalence check operation. '''
    return isSubschema(s1, s2) and isSubschema(s2, s1)


@with_memo
def explainSubschema(s1, s2):
    ''' The reasons why s1 is not a subschema of s2, or an empty list if it is
        one. Each of them is a dict with the following entries:

        field: JSON pointer to the affected part of a document. An asterisk
            stands for all items without a schema of their own.
        path: JSON pointer to the closest schema in s1.
        basePath: JSON pointer to the keyword in s2 that is not satisfied.
        rule: that keyword.
        message: a description.
        causes: only for anyOf and oneOf, the reasons for the alternative with
            the fewest ones. '''
    return Explainer(s1, s2, prepare_operand(s1, 'LHS')).explain()
