'''
Sets of numbers, as described by numeric schemas.

JSON Schema's integers are the numbers that are multiples of 1. So both
numeric types are handled uniformly as an interval of multiples of a factor.
All computations use fractions, since floats cannot represent, e.g., 0.1.
'''

import fractions
import functools
import math

import portion as I

# Give up on deciding a subset relation that needs more candidates than that.
MAX_CANDIDATES = 100000


def to_fraction(x):
    if x is None or x in (I.inf, -I.inf):
        return x
    if isinstance(x, float) and math.isinf(x):  # e.g., 1e400 in JSON
        return I.inf if x > 0 else -I.inf
    # str, since the float 0.1 is slightly off but its representation is not.
    return fractions.Fraction(str(x))


def from_fraction(x):
    return x.numerator if x.denominator == 1 else float(x)


def lcm(x, y):
    ''' Least common multiple of fractions; None if there is no factor. '''
    if x is None or y is None:
        return y if x is None else x
    numerator = x.numerator * y.numerator // math.gcd(x.numerator, y.numerator)
    return fractions.Fraction(numerator, math.gcd(x.denominator, y.denominator))


class NumberSet:
    ''' The numbers in the interval that are multiples of factor, unless it is
        None, but not multiples of any number in excluded. '''

    def __init__(self, interval, factor=None, excluded=()):
        self.interval = interval
        self.factor = factor
        self.excluded = frozenset(excluded)

    def __contains__(self, x):
        return x in self.interval \
            and (self.factor is None or x % self.factor == 0) \
            and all(x % e != 0 for e in self.excluded)

    def meet(self, other):
        return NumberSet(self.interval & other.interval,
                         lcm(self.factor, other.factor),
                         self.excluded | other.excluded)

    def complement(self):
        ''' The complement as a list of sets. '''
        result = [NumberSet(i) for i in ~self.interval if not i.empty]
        if self.factor is not None:
            result.append(NumberSet(self.interval, None, [self.factor]))
        result.extend(NumberSet(self.interval, e) for e in self.excluded)
        return result

    def is_empty(self):
        return self.interval.empty or self.is_subset([])

    def is_subset(self, others):
        ''' Whether each number in this set is in at least one of the others. '''
        # Between any two adjacent bounds, only the factors matter.
        bounds = sorted({b for s in [self, *others]
                         for b in (s.interval.lower, s.interval.upper)
                         if not s.interval.empty and b not in (I.inf, -I.inf)})
        for x in bounds:
            if x in self and not any(x in s for s in others):
                return False
        ends = [-I.inf, *bounds, I.inf]
        for lower, upper in zip(ends, ends[1:]):
            section = I.open(lower, upper)
            if section in self.interval:
                active = [s for s in others if section in s.interval]
                if not self._is_subset_within(section, active):
                    return False
        return True

    def _is_subset_within(self, section, others):
        if any(not s.excluded and (s.factor is None or (
                self.factor is not None and self.factor % s.factor == 0))
               for s in others):
            return True
        if self.factor is None:
            # Almost all numbers are not a multiple of any of the factors.
            if all(s.factor is not None for s in others):
                return False
            factors = {f for s in [self, *others]
                       for f in [s.factor, *s.excluded] if f is not None}
        else:
            factors = {self.factor}

        # All sets are periodic, so checking a single period is enough.
        period = functools.reduce(
            lcm, [f for s in [self, *others]
                  for f in [s.factor, *s.excluded] if f is not None])
        lower, upper = section.lower, section.upper
        if lower == -I.inf:
            lower = -period if upper == I.inf else upper - period
        if upper == I.inf or upper - lower > period:
            upper = lower + period
        for factor in factors:
            first = math.floor(lower / factor)
            last = math.ceil(upper / factor)
            for i in range(first, min(last, first + MAX_CANDIDATES) + 1):
                x = i * factor
                if x in section and x in self \
                        and not any(x in s for s in others):
                    return False
            if last - first > MAX_CANDIDATES:
                return False
        return True
