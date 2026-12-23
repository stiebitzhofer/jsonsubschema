package io.github.stiebitzhofer.jsonsubschema;

import java.util.ArrayList;
import java.util.List;

import com.fasterxml.jackson.databind.JsonNode;

final class BooleanSchema extends Schema {
  private final boolean allowsTrue;
  private final boolean allowsFalse;

  private BooleanSchema(boolean allowsTrue, boolean allowsFalse) {
    super(Type.BOOLEAN);
    this.allowsTrue = allowsTrue;
    this.allowsFalse = allowsFalse;
  }

  static Schema of(boolean allowsTrue, boolean allowsFalse) {
    if (!allowsTrue && !allowsFalse) return BOT;
    return intern(BooleanSchema.class, () -> new BooleanSchema(allowsTrue, allowsFalse), allowsTrue, allowsFalse);
  }

  @Override
  Schema meetWith(Schema other) {
    return other instanceof BooleanSchema i ? of(allowsTrue && i.allowsTrue, allowsFalse && i.allowsFalse) : BOT;
  }

  @Override
  Schema merge(Schema other) {
    return other instanceof BooleanSchema i ? of(allowsTrue || i.allowsTrue, allowsFalse || i.allowsFalse) : null;
  }

  @Override
  Boolean accepts(JsonNode value) {
    return value.isBoolean() && (value.booleanValue() ? allowsTrue : allowsFalse);
  }

  @Override
  boolean isSubtypeOf(Schema other) {
    // There is at most one alternative, as they are merged.
    return other.alternatives().stream().anyMatch(i -> i instanceof BooleanSchema j
        && (!allowsTrue || j.allowsTrue) && (!allowsFalse || j.allowsFalse));
  }

  @Override
  Schema computeComplement() {
    List<Schema> negated = new ArrayList<>(allTypesExcept(Type.BOOLEAN));
    negated.add(of(!allowsTrue, !allowsFalse));
    return anyOf(negated);
  }
}
