package io.github.stiebitzhofer.jsonsubschema;

import com.fasterxml.jackson.databind.JsonNode;

final class NullSchema extends Schema {
  private NullSchema() {
    super(Type.NULL);
  }

  static NullSchema of() {
    return intern(NullSchema.class, NullSchema::new);
  }

  @Override
  Schema meetWith(Schema other) {
    return other instanceof NullSchema ? this : BOT;
  }

  @Override
  Boolean accepts(JsonNode value) {
    return value.isNull();
  }

  @Override
  boolean isSubtypeOf(Schema other) {
    return other.alternatives().contains(this);
  }

  @Override
  Schema computeComplement() {
    return anyOf(allTypesExcept(Type.NULL));
  }
}
