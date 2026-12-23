package io.github.stiebitzhofer.jsonsubschema;

import java.util.ArrayList;
import java.util.Collections;
import java.util.Comparator;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.function.Consumer;
import java.util.function.Predicate;
import java.util.stream.Stream;

import com.fasterxml.jackson.databind.JsonNode;

final class ArraySchema extends CompositeSchema {
  /** Negating the schema of each item is limited to that many. */
  private static final int MAX_NEGATED_ITEMS = 16;

  /** How many items at least and at most comply with a schema. */
  record Contained(Schema schema, long min, long max) {}

  /** What restricts arrays. */
  static final class Spec {
    long minItems;
    long maxItems = INFINITY;
    boolean uniqueItems;
    /** The first items may have individual schemas. */
    List<Schema> firstItems = List.of();
    Schema otherItems = TOP;
    List<Contained> contains = List.of();

    static ArraySchema of(Consumer<Spec> restrict) {
      Spec spec = new Spec();
      restrict.accept(spec);
      return spec.get();
    }

    ArraySchema get() {
      if (!contains.isEmpty()) return withSimpleContains().intern();
      return intern();
    }

    /** Express what an array contains by other keywords if possible, and merge the constraints for the same schema. */
    private Spec withSimpleContains() {
      Spec result = new Spec();
      result.minItems = minItems;
      result.maxItems = maxItems;
      result.uniqueItems = uniqueItems;
      result.firstItems = firstItems;
      result.otherItems = otherItems;
      Map<Schema, Contained> merged = new LinkedHashMap<>();
      for (Contained i : contains) {
        if (i.schema.isTop()) {
          result.minItems = Math.max(result.minItems, i.min);
          result.maxItems = Math.min(result.maxItems, i.max);
          continue;
        }
        if (i.max == 0 && i.min == 0) {
          Schema others = tryTo(i.schema::negate);
          if (others != null) {
            result.firstItems = result.firstItems.stream().map(others::meet).toList();
            result.otherItems = result.otherItems.meet(others);
            continue;
          }
        }
        merged.merge(i.schema, i, (a, b) -> new Contained(a.schema, Math.max(a.min, b.min), Math.min(a.max, b.max)));
      }
      result.contains = merged.values().stream().filter(i -> i.min > 0 || i.max != INFINITY)
          .sorted(Comparator.comparingLong(i -> i.schema.id)).toList();
      return result;
    }

    private ArraySchema intern() {
      // Arrays must end before the first impossible item.
      long end = Stream.concat(firstItems.stream(), Stream.of(otherItems)).takeWhile(i -> !i.isBot()).count();
      long actualMax = end > firstItems.size() ? maxItems : Math.min(maxItems, end);
      // A single item is always unique.
      boolean isUnique = uniqueItems && actualMax > 1;
      List<Schema> first = List.copyOf(firstItems);
      return Schema.intern(ArraySchema.class, () -> new ArraySchema(this, first, isUnique, actualMax),
          minItems, maxItems, isUnique, first, otherItems, contains);
    }
  }

  static final Spec ALL = new Spec();

  private final long minItems;
  /** Without the limit that results from what it contains. */
  private final long declaredMinItems;
  final long maxItems;
  /** Without the limit that results from the schemas of the items. */
  private final long declaredMaxItems;
  private final boolean uniqueItems;
  final List<Schema> firstItems;
  private final Schema otherItems;
  private final List<Contained> contains;
  private final boolean isBot;

  private ArraySchema(Spec spec, List<Schema> firstItems, boolean uniqueItems, long maxItems) {
    super(Type.ARRAY);
    this.firstItems = firstItems;
    this.otherItems = spec.otherItems;
    this.uniqueItems = uniqueItems;
    this.contains = spec.contains;
    this.declaredMinItems = spec.minItems;
    this.minItems = Math.max(spec.minItems, contains.stream().mapToLong(Contained::min).max().orElse(0));
    this.declaredMaxItems = spec.maxItems;
    this.maxItems = maxItems;
    this.isBot = minItems > maxItems
        || contains.stream().anyMatch(i -> Boolean.TRUE.equals(tryTo(() -> isContradictory(i))));
  }

  @Override
  boolean isBot() {
    return isBot;
  }

  Schema itemAt(int index) {
    return index < firstItems.size() ? firstItems.get(index) : otherItems;
  }

  /** How many of the items before the given end satisfy a predicate on their schemas. */
  private long countItems(long end, Predicate<Schema> predicate) {
    long count = firstItems.stream().limit(end).filter(predicate).count();
    if (end <= firstItems.size() || !predicate.test(otherItems)) return count;
    return end == INFINITY ? INFINITY : count + end - firstItems.size();
  }

  private static boolean overlap(Schema a, Schema b) {
    return !a.meet(b).isBot();
  }

  /** Whether arrays cannot contain that many items. */
  private boolean isContradictory(Contained required) {
    Schema schema = required.schema;
    return required.min > required.max
        || countItems(maxItems, i -> overlap(i, schema)) < required.min
        || (required.max != INFINITY && countItems(minItems, i -> i.isSubtype(schema)) > required.max)
        || contains.stream().anyMatch(i -> required.min > i.max && schema.isSubtype(i.schema));
  }

  /** Whether the number of items that comply with the schema is known to be within the limits. */
  private boolean isContaining(Contained required) {
    Schema schema = required.schema;
    // An item that has to exist also complies with one of these.
    Schema possible = anyOf(Stream.concat(firstItems.stream(), Stream.of(otherItems)).toList());
    return (contains.stream().anyMatch(i -> i.min >= required.min && i.schema.meet(possible).isSubtype(schema))
            || countItems(minItems, i -> i.isSubtype(schema)) >= required.min)
        && (required.max == INFINITY
            || contains.stream().anyMatch(i -> i.max <= required.max && schema.meet(possible).isSubtype(i.schema))
            || countItems(maxItems, i -> overlap(i, schema)) <= required.max);
  }

  @Override
  Schema meetWith(Schema other) {
    if (!(other instanceof ArraySchema array)) return BOT;
    return Spec.of(spec -> {
      spec.minItems = Math.max(declaredMinItems, array.declaredMinItems);
      spec.maxItems = Math.min(maxItems, array.maxItems);
      spec.uniqueItems = uniqueItems || array.uniqueItems;
      spec.contains = Stream.concat(contains.stream(), array.contains.stream()).toList();
      spec.firstItems = new ArrayList<>();
      int count = Math.max(firstItems.size(), array.firstItems.size());
      for (int i = 0; i < count && i < spec.maxItems; i++) {
        Schema item = itemAt(i).meet(array.itemAt(i));
        if (item.isBot()) spec.maxItems = i;
        else spec.firstItems.add(item);
      }
      if (spec.maxItems > spec.firstItems.size()) {
        Schema others = otherItems.meet(array.otherItems);
        if (others.isBot()) spec.maxItems = spec.firstItems.size();
        else spec.otherItems = others;
      }
    });
  }

  @Override
  boolean isSubtypeOfSingle(CompositeSchema other) {
    if (!(other instanceof ArraySchema array)) return false;
    if (minItems < array.minItems || maxItems > array.maxItems) return false;
    if (array.uniqueItems && !uniqueItems && maxItems > 1) return false;
    if (!array.contains.stream().allMatch(this::isContaining)) return false;
    // One more, to also compare the schemas of all other items.
    int count = Math.max(firstItems.size(), array.firstItems.size()) + 1;
    for (int i = 0; i < count && i < maxItems; i++) {
      if (!itemAt(i).isSubtype(array.itemAt(i))) return false;
    }
    return true;
  }

  @Override
  Schema relax(Schema other) {
    if (!(other instanceof ArraySchema array)) return this;
    return Spec.of(spec -> {
      spec.minItems = declaredMinItems;
      spec.maxItems = declaredMaxItems;
      spec.uniqueItems = uniqueItems;
      spec.contains = contains;
      spec.firstItems = new ArrayList<>();
      for (int i = 0; i < firstItems.size(); i++) spec.firstItems.add(firstItems.get(i).relax(array.itemAt(i)));
      boolean isImplied = array.otherItems.isSubtype(otherItems)
          && array.firstItems.stream().skip(firstItems.size()).allMatch(i -> i.isSubtype(otherItems));
      if (!isImplied) spec.otherItems = otherItems;
    });
  }

  @Override
  Boolean accepts(JsonNode value) {
    if (!value.isArray() || value.size() < minItems || value.size() > maxItems) return false;
    if (uniqueItems) {
      for (int i = 0; i < value.size(); i++) {
        for (int j = 0; j < i; j++) if (Json.isEqual(value.get(i), value.get(j))) return false;
      }
    }
    List<Boolean> results = new ArrayList<>();
    for (int i = 0; i < value.size(); i++) results.add(itemAt(i).accepts(value.get(i)));
    for (Contained i : contains) results.add(containsAccepted(value, i));
    return all(results);
  }

  private static Boolean containsAccepted(JsonNode value, Contained required) {
    int certain = 0;
    int possible = 0;
    for (JsonNode item : value) {
      Boolean result = required.schema.accepts(item);
      if (Boolean.TRUE.equals(result)) certain++;
      if (!Boolean.FALSE.equals(result)) possible++;
    }
    if (certain > required.max || possible < required.min) return false;
    return certain >= required.min && possible <= required.max ? Boolean.TRUE : null;
  }

  @Override
  Schema computeComplement() {
    // Beyond maxItems, the schemas of items do not matter.
    long count = otherItems.isTop() ? firstItems.size() : maxItems;
    if (uniqueItems || count > MAX_NEGATED_ITEMS) throw UnsupportedSchemaException.negation("array");
    List<Schema> negated = new ArrayList<>(allTypesExcept(Type.ARRAY));
    if (declaredMinItems > 0) negated.add(Spec.of(i -> i.maxItems = declaredMinItems - 1));
    if (maxItems != INFINITY) negated.add(Spec.of(i -> i.minItems = maxItems + 1));
    for (int index = 0; index < Math.min(count, maxItems); index++) {
      Schema item = itemAt(index);
      if (item.isTop()) continue;
      List<Schema> first = new ArrayList<>(Collections.nCopies(index, TOP));
      first.add(item.negate());
      negated.add(Spec.of(i -> {
        i.firstItems = first;
        i.minItems = first.size();
      }));
    }
    for (Contained i : contains) {
      if (i.min > 0) negated.add(Spec.of(j -> j.contains = List.of(new Contained(i.schema, 0, i.min - 1))));
      if (i.max != INFINITY) {
        negated.add(Spec.of(j -> j.contains = List.of(new Contained(i.schema, i.max + 1, INFINITY))));
      }
    }
    return anyOf(negated);
  }
}
