package io.github.stiebitzhofer.jsonsubschema;

import java.util.List;
import java.util.function.Supplier;

/** Arrays and objects. */
abstract class CompositeSchema extends Schema {
  /** Assume that a union does not cover a schema if we need more cases. */
  private static final int MAX_CASES = 200;

  CompositeSchema(Type type) {
    super(type);
  }

  /** Like isSubtype, but both are of the same type. */
  abstract boolean isSubtypeOfSingle(CompositeSchema other);

  @Override
  final boolean isSubtypeOf(Schema other) {
    if (other instanceof AnyOf) {
      return new Union().isCovered(this, other.alternatives().stream().filter(i -> i.type == type)
          .map(i -> (CompositeSchema) i).toList());
    }
    return other.type == type && isSubtypeOfSingle((CompositeSchema) other);
  }

  /** Checks whether several alternatives cover a schema together. */
  private static final class Union {
    private int count = 0;

    boolean isCovered(CompositeSchema rest, List<CompositeSchema> alternatives) {
      if (count++ > MAX_CASES) return false;
      if (alternatives.stream().anyMatch(rest::isSubtypeOfSingle)) return true;
      Supplier<Boolean> byCases = () -> isCoveredByCases(rest, alternatives);
      return Boolean.TRUE.equals(tryTo(byCases));
    }

    private boolean isCoveredByCases(CompositeSchema rest, List<CompositeSchema> alternatives) {
      List<CompositeSchema> relevant = alternatives.stream().filter(i -> !rest.meet(i).isBot()).toList();
      if (relevant.size() < 2) return false;
      // Consider what remains without one of the alternatives.
      for (CompositeSchema i : relevant) {
        Schema complement = tryTo(() -> i.relax(rest).negate());
        if (complement == null) continue;
        List<CompositeSchema> others = relevant.stream().filter(j -> j != i).toList();
        // The first case that is not covered decides.
        return complement.alternatives().stream().filter(j -> j.type == rest.type).allMatch(j -> {
          Schema remaining = rest.meet(j);
          return remaining.isBot()
              || remaining.alternatives().stream().allMatch(k -> isCovered((CompositeSchema) k, others));
        });
      }
      return false;
    }
  }
}
