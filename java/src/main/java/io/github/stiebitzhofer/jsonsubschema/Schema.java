package io.github.stiebitzhofer.jsonsubschema;

import java.util.ArrayList;
import java.util.Arrays;
import java.util.Collection;
import java.util.HashMap;
import java.util.IdentityHashMap;
import java.util.List;
import java.util.Map;
import java.util.concurrent.atomic.AtomicLong;
import java.util.function.Supplier;

import com.fasterxml.jackson.databind.JsonNode;

/**
 * Canonical schemas, and the operations on them.
 *
 * <p>During a call of the API, equal schemas are the same object. So they can be compared by identity, and each of them
 * remembers the results of operations.
 */
abstract class Schema {
  enum Type { STRING, NUMBER, BOOLEAN, NULL, ARRAY, OBJECT, ANY_OF, TOP, BOT }

  /** Stands for a missing upper limit of a length or size. */
  static final long INFINITY = Long.MAX_VALUE / 4;

  private static final AtomicLong LAST_ID = new AtomicLong();
  /** The schemas of the outermost call of the API in this thread. */
  private static final ThreadLocal<Map<List<Object>, Schema>> INTERNED = new ThreadLocal<>();

  static final Schema TOP = new Top();
  static final Schema BOT = new Bot();

  final Type type;
  final long id = LAST_ID.incrementAndGet();
  private final List<Schema> alternatives;
  private final Map<Schema, Schema> meets = new IdentityHashMap<>();
  private final Map<Schema, Boolean> subtypes = new IdentityHashMap<>();
  private Schema negated;

  Schema(Type type) {
    this.type = type;
    this.alternatives = List.of(this);
  }

  Schema(Type type, List<Schema> alternatives) {
    this.type = type;
    this.alternatives = alternatives;
  }

  /** Share equal schemas during the outermost call. */
  static <T> T withMemo(Supplier<T> operation) {
    if (INTERNED.get() != null) return operation.get();
    INTERNED.set(new HashMap<>());
    try {
      return operation.get();
    } finally {
      INTERNED.remove();
    }
  }

  static <T extends Schema> T intern(Class<T> type, Supplier<T> create, Object... spec) {
    List<Object> key = new ArrayList<>(Arrays.asList(spec));
    key.add(type);
    Map<List<Object>, Schema> interned = INTERNED.get();
    Schema schema = interned.get(key);
    if (schema == null) {
      schema = create.get();
      interned.put(key, schema);
    }
    return type.cast(schema);
  }

  /** Whether no value is known to comply. */
  boolean isBot() {
    return false;
  }

  final boolean isTop() {
    return this == TOP;
  }

  /** The members of a union. Any other schema is its only alternative. */
  final List<Schema> alternatives() {
    return alternatives;
  }

  final Schema meet(Schema other) {
    if (other.isTop() || this == other) return this;
    if (isTop()) return other;
    if (isBot() || other.isBot()) return BOT;
    Schema result = meets.get(other);
    if (result == null) {
      result = other instanceof AnyOf ? other.meetWith(this) : meetWith(other);
      meets.put(other, result);
    }
    return result;
  }

  final boolean isSubtype(Schema other) {
    if (isBot() || other.isTop() || this == other) return true;
    if (other.isBot()) return false;
    // It is shared by all threads, so it must not remember anything. The union of all types may still cover everything.
    if (isTop()) return other instanceof AnyOf && allTypes().stream().allMatch(i -> i.isSubtype(other));
    Boolean result = subtypes.get(other);
    if (result == null) {
      result = isSubtypeOf(other);
      subtypes.put(other, result);
    }
    return result;
  }

  /** The complement. */
  final Schema negate() {
    if (isTop()) return BOT;
    if (this == BOT) return TOP;
    if (negated == null) negated = computeComplement();
    return negated;
  }

  /** Neither side is trivial, and the other one is not a union. */
  abstract Schema meetWith(Schema other);

  /** Neither side is trivial, but the other one can be a union. */
  abstract boolean isSubtypeOf(Schema other);

  abstract Schema computeComplement();

  /** Whether a value complies, or null if this is unknown. */
  abstract Boolean accepts(JsonNode value);

  /** A single schema of the same kind for the union of both, or null if there is none, or if it is not worth finding
   *  out. */
  Schema merge(Schema other) {
    return null;
  }

  /** An equivalent schema as far as only instances of the other one are concerned. It may be negatable if this schema
   *  is not. */
  Schema relax(Schema other) {
    return this;
  }

  static Schema anyOf(Collection<? extends Schema> schemas) {
    List<Schema> result = new ArrayList<>();
    for (Schema schema : schemas) {
      for (Schema alternative : schema.alternatives()) {
        if (alternative.isTop()) return TOP;
        if (alternative.isBot()) continue;
        // Merge with previous ones. The result may be mergeable, too.
        Schema current = alternative;
        for (int i = 0; i < result.size();) {
          Schema merged = result.get(i) == current ? current : result.get(i).merge(current);
          if (merged != null) {
            result.remove(i);
            current = merged;
            i = 0;
          } else {
            i++;
          }
        }
        result.add(current);
      }
    }
    if (result.isEmpty()) return BOT;
    return result.size() == 1 ? result.get(0) : AnyOf.of(result);
  }

  static Schema allOf(Collection<? extends Schema> schemas) {
    Schema result = TOP;
    for (Schema schema : schemas) result = result.meet(schema);
    return result;
  }

  /** What remains of a schema without another one. Unlike the meet with the complement, this only negates what is
   *  relevant. */
  static Schema subtract(Schema schema, Schema other) {
    List<Schema> rest = schema.isTop() && !other.isBot() ? allTypes() : List.of(schema);
    for (Schema i : other.isTop() ? allTypes() : other.alternatives()) {
      rest = rest.stream().flatMap(j -> j.alternatives().stream())
          .map(j -> j.meet(i).isBot() ? j : j.meet(i.relax(j).negate())).toList();
    }
    return anyOf(rest);
  }

  /** Unrestricted schemas for all types. The integers are part of the numbers. */
  static List<Schema> allTypes() {
    return allTypesExcept(null);
  }

  static List<Schema> allTypesExcept(Type except) {
    List<Schema> result = new ArrayList<>();
    if (except != Type.ARRAY) result.add(ArraySchema.ALL.get());
    if (except != Type.BOOLEAN) result.add(BooleanSchema.of(true, true));
    if (except != Type.NULL) result.add(NullSchema.of());
    if (except != Type.NUMBER) result.add(NumericSchema.of(NumberSet.ALL));
    if (except != Type.OBJECT) result.add(ObjectSchema.ALL.get());
    if (except != Type.STRING) result.add(StringSchema.ALL.get());
    return result;
  }

  /** The result of an operation, or null if it is not supported. */
  static <T> T tryTo(Supplier<T> operation) {
    try {
      return operation.get();
    } catch (UnsupportedSchemaException e) {
      return null;
    }
  }

  /** The conjunction of results that may be unknown. */
  static Boolean all(Collection<Boolean> results) {
    boolean isUnknown = false;
    for (Boolean result : results) {
      if (result == null) isUnknown = true;
      else if (!result) return false;
    }
    return isUnknown ? null : Boolean.TRUE;
  }

  private static final class Top extends Schema {
    Top() {
      super(Type.TOP);
    }

    @Override
    Schema meetWith(Schema other) {
      return other;
    }

    @Override
    boolean isSubtypeOf(Schema other) {
      throw new AssertionError();
    }

    @Override
    Schema computeComplement() {
      return BOT;
    }

    @Override
    Boolean accepts(JsonNode value) {
      return true;
    }
  }

  private static final class Bot extends Schema {
    Bot() {
      super(Type.BOT);
    }

    @Override
    boolean isBot() {
      return true;
    }

    @Override
    Schema meetWith(Schema other) {
      return this;
    }

    @Override
    boolean isSubtypeOf(Schema other) {
      return true;
    }

    @Override
    Schema computeComplement() {
      return TOP;
    }

    @Override
    Boolean accepts(JsonNode value) {
      return false;
    }
  }
}
