package io.github.stiebitzhofer.jsonsubschema;

import java.util.ArrayList;
import java.util.List;
import java.util.Objects;

import com.fasterxml.jackson.databind.JsonNode;

/** Integers and numbers. */
final class NumericSchema extends Schema {
  private final NumberSet numbers;

  private NumericSchema(NumberSet numbers) {
    super(Type.NUMBER);
    this.numbers = numbers;
  }

  static Schema of(NumberSet numbers) {
    if (numbers.isEmpty()) return BOT;
    return intern(NumericSchema.class, () -> new NumericSchema(numbers), numbers);
  }

  @Override
  Schema meetWith(Schema other) {
    return other instanceof NumericSchema i ? of(numbers.meet(i.numbers)) : BOT;
  }

  @Override
  Schema merge(Schema other) {
    if (!(other instanceof NumericSchema schema)) return null;
    NumberSet a = numbers;
    NumberSet b = schema.numbers;
    if (b.interval().includes(a.interval()) && a.isSubset(List.of(b))) return other;
    if (a.interval().includes(b.interval()) && b.isSubset(List.of(a))) return this;
    if (!Objects.equals(a.factor(), b.factor()) || !a.excluded().equals(b.excluded())) return null;
    Interval gap = a.interval().gap(b.interval());
    // There may be a gap without any multiple of the factor.
    if (gap != null && (a.factor() == null || gap.upper().subtract(gap.lower()).compareTo(a.factor()) > 0
        || !new NumberSet(gap, a.factor()).isEmpty())) return null;
    return of(new NumberSet(a.interval().join(b.interval()), a.factor(), a.excluded()));
  }

  @Override
  Boolean accepts(JsonNode value) {
    return value.isNumber() && numbers.contains(Fraction.from(value));
  }

  @Override
  boolean isSubtypeOf(Schema other) {
    // A set of numbers can be covered by several alternatives together.
    return numbers.isSubset(other.alternatives().stream().filter(NumericSchema.class::isInstance)
        .map(i -> ((NumericSchema) i).numbers).toList());
  }

  @Override
  Schema computeComplement() {
    List<Schema> negated = new ArrayList<>(allTypesExcept(Type.NUMBER));
    for (NumberSet i : numbers.complement()) negated.add(of(i));
    return anyOf(negated);
  }
}
