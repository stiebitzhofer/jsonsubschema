package io.github.stiebitzhofer.jsonsubschema;

import java.util.List;
import java.util.ArrayList;

/** An interval of numbers; null stands for an infinite bound, which is always open. */
record Interval(Fraction lower, Fraction upper, boolean lowerOpen, boolean upperOpen) {
  static final Interval ALL = new Interval(null, null, true, true);

  Interval {
    lowerOpen |= lower == null;
    upperOpen |= upper == null;
  }

  boolean isEmpty() {
    if (lower == null || upper == null) return false;
    int order = lower.compareTo(upper);
    return order > 0 || (order == 0 && (lowerOpen || upperOpen));
  }

  boolean contains(Fraction x) {
    int low = lower == null ? 1 : x.compareTo(lower);
    int high = upper == null ? -1 : x.compareTo(upper);
    return (low > 0 || (low == 0 && !lowerOpen)) && (high < 0 || (high == 0 && !upperOpen));
  }

  boolean includes(Interval other) {
    return other.isEmpty() || (compareLower(this, other) <= 0 && compareUpper(this, other) >= 0);
  }

  Interval intersect(Interval other) {
    Interval low = compareLower(this, other) >= 0 ? this : other;
    Interval high = compareUpper(this, other) <= 0 ? this : other;
    return new Interval(low.lower, high.upper, low.lowerOpen, high.upperOpen);
  }

  /** The smallest interval that includes both. */
  Interval join(Interval other) {
    Interval low = compareLower(this, other) <= 0 ? this : other;
    Interval high = compareUpper(this, other) >= 0 ? this : other;
    return new Interval(low.lower, high.upper, low.lowerOpen, high.upperOpen);
  }

  /** What is between both, or null if there is nothing. */
  Interval gap(Interval other) {
    Interval low = compareLower(this, other) <= 0 ? this : other;
    Interval next = low == this ? other : this;
    if (low.upper == null || next.lower == null) return null;
    Interval gap = new Interval(low.upper, next.lower, !low.upperOpen, !next.lowerOpen);
    return gap.isEmpty() ? null : gap;
  }

  List<Interval> complement() {
    if (isEmpty()) return List.of(ALL);
    List<Interval> result = new ArrayList<>();
    if (lower != null) result.add(new Interval(null, lower, true, !lowerOpen));
    if (upper != null) result.add(new Interval(upper, null, !upperOpen, true));
    return result;
  }

  private static int compareLower(Interval a, Interval b) {
    if (a.lower == null || b.lower == null) return Boolean.compare(a.lower != null, b.lower != null);
    int order = a.lower.compareTo(b.lower);
    return order != 0 ? order : Boolean.compare(a.lowerOpen, b.lowerOpen);
  }

  private static int compareUpper(Interval a, Interval b) {
    if (a.upper == null || b.upper == null) return Boolean.compare(b.upper != null, a.upper != null);
    int order = a.upper.compareTo(b.upper);
    return order != 0 ? order : Boolean.compare(b.upperOpen, a.upperOpen);
  }
}
