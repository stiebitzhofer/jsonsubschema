package io.github.stiebitzhofer.jsonsubschema;

import java.util.ArrayList;
import java.util.List;

import com.fasterxml.jackson.databind.JsonNode;

/** A union of schemas. */
final class AnyOf extends Schema {
  private AnyOf(List<Schema> alternatives) {
    super(Type.ANY_OF, alternatives);
  }

  /** The alternatives must neither be trivial nor unions. */
  static AnyOf of(List<Schema> alternatives) {
    List<Schema> all = List.copyOf(alternatives);
    return intern(AnyOf.class, () -> new AnyOf(all), all);
  }

  private static boolean isCovered(Schema schema, List<Schema> others) {
    return Boolean.TRUE.equals(tryTo(
        () -> others.stream().anyMatch(i -> i.type == schema.type && schema.isSubtype(i))));
  }

  @Override
  Schema meetWith(Schema other) {
    // Avoid splitting up alternatives that are covered by a single one of the other side, as the number of
    // alternatives would explode.
    List<Schema> result = new ArrayList<>();
    List<Schema> remaining = new ArrayList<>();
    for (Schema i : other.alternatives()) (isCovered(i, alternatives()) ? result : remaining).add(i);
    for (Schema i : alternatives()) {
      if (isCovered(i, remaining)) result.add(i);
      else for (Schema j : remaining) result.add(i.meet(j));
    }
    return anyOf(result);
  }

  @Override
  boolean isSubtypeOf(Schema other) {
    return alternatives().stream().allMatch(i -> i.isSubtype(other));
  }

  @Override
  Schema computeComplement() {
    return allOf(alternatives().stream().map(Schema::negate).toList());
  }

  @Override
  Boolean accepts(JsonNode value) {
    boolean isUnknown = false;
    for (Schema i : alternatives()) {
      Boolean result = i.accepts(value);
      if (result == null) isUnknown = true;
      else if (result) return true;
    }
    return isUnknown ? null : Boolean.FALSE;
  }
}
