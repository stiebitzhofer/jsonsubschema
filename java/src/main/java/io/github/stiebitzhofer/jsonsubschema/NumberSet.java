package io.github.stiebitzhofer.jsonsubschema;

import java.math.BigInteger;
import java.util.ArrayList;
import java.util.List;
import java.util.TreeSet;
import java.util.stream.Stream;

/**
 * The numbers in the interval that are multiples of factor, unless it is null, but not multiples of any number in
 * excluded.
 *
 * <p>JSON Schema's integers are the numbers that are multiples of 1. So both numeric types are handled uniformly.
 */
record NumberSet(Interval interval, Fraction factor, List<Fraction> excluded) {
  static final NumberSet ALL = new NumberSet(Interval.ALL, null);
  static final NumberSet INTEGERS = new NumberSet(Interval.ALL, Fraction.ONE);
  /** Give up on deciding a subset relation that needs more candidates. */
  private static final BigInteger MAX_CANDIDATES = BigInteger.valueOf(100_000);

  NumberSet {
    excluded = List.copyOf(new TreeSet<>(excluded));
  }

  NumberSet(Interval interval, Fraction factor) {
    this(interval, factor, List.of());
  }

  private List<Fraction> factors() {
    return factor == null ? excluded : Stream.concat(Stream.of(factor), excluded.stream()).toList();
  }

  boolean contains(Fraction x) {
    return interval.contains(x) && (factor == null || x.isMultipleOf(factor))
        && excluded.stream().noneMatch(x::isMultipleOf);
  }

  NumberSet meet(NumberSet other) {
    return new NumberSet(
        interval.intersect(other.interval), Fraction.lcm(factor, other.factor),
        Stream.concat(excluded.stream(), other.excluded.stream()).toList());
  }

  /** The complement as a list of sets. */
  List<NumberSet> complement() {
    List<NumberSet> result = new ArrayList<>();
    for (Interval i : interval.complement()) result.add(new NumberSet(i, null));
    if (factor != null) result.add(new NumberSet(interval, null, List.of(factor)));
    for (Fraction i : excluded) result.add(new NumberSet(interval, i));
    return result;
  }

  boolean isEmpty() {
    return interval.isEmpty() || isSubset(List.of());
  }

  /** Whether each number in this set is in at least one of the others. */
  boolean isSubset(List<NumberSet> others) {
    // Between any two adjacent bounds, only the factors matter.
    TreeSet<Fraction> bounds = new TreeSet<>();
    Stream.concat(Stream.of(this), others.stream()).map(NumberSet::interval).filter(i -> !i.isEmpty()).forEach(i -> {
      if (i.lower() != null) bounds.add(i.lower());
      if (i.upper() != null) bounds.add(i.upper());
    });
    if (bounds.stream().anyMatch(x -> contains(x) && others.stream().noneMatch(i -> i.contains(x)))) return false;
    List<Fraction> ends = new ArrayList<>(bounds);
    ends.add(0, null);
    ends.add(null);
    for (int i = 0; i + 1 < ends.size(); i++) {
      Interval section = new Interval(ends.get(i), ends.get(i + 1), true, true);
      if (interval.includes(section) && !isSubsetWithin(
          section, others.stream().filter(j -> j.interval.includes(section)).toList())) return false;
    }
    return true;
  }

  private boolean isSubsetWithin(Interval section, List<NumberSet> others) {
    if (others.stream().anyMatch(i -> i.excluded.isEmpty()
        && (i.factor == null || (factor != null && factor.isMultipleOf(i.factor))))) return true;
    // Almost all numbers are not a multiple of any of the factors.
    if (factor == null && others.stream().allMatch(i -> i.factor != null)) return false;

    // All sets are periodic, so checking a single period is enough.
    List<Fraction> all = Stream.concat(Stream.of(this), others.stream()).flatMap(i -> i.factors().stream()).toList();
    Fraction period = all.stream().reduce(Fraction::lcm).orElseThrow();
    Fraction lower = section.lower() != null ? section.lower()
        : section.upper() != null ? section.upper().subtract(period) : period.negate();
    Fraction upper = section.upper() == null || section.upper().subtract(lower).compareTo(period) > 0
        ? lower.add(period) : section.upper();
    for (Fraction step : factor != null ? List.of(factor) : all) {
      BigInteger first = lower.floorDiv(step);
      BigInteger last = upper.floorDiv(step).add(BigInteger.ONE);
      for (BigInteger i = first; i.compareTo(last) <= 0; i = i.add(BigInteger.ONE)) {
        if (i.subtract(first).compareTo(MAX_CANDIDATES) > 0) return false;
        Fraction x = step.times(i);
        if (section.contains(x) && contains(x) && others.stream().noneMatch(j -> j.contains(x))) return false;
      }
    }
    return true;
  }
}
