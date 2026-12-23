package io.github.stiebitzhofer.jsonsubschema;

import java.util.ArrayList;
import java.util.Collection;
import java.util.List;
import java.util.Objects;
import java.util.TreeSet;
import java.util.function.Consumer;
import java.util.stream.Stream;

import com.fasterxml.jackson.databind.JsonNode;

final class StringSchema extends Schema {
  /** Alternatives of a union are disregarded if there are more formats. */
  private static final int MAX_FORMATS = 8;

  /** What restricts strings. */
  static final class Spec {
    long minLength;
    long maxLength = INFINITY;
    /** May be null. */
    StringPattern pattern;
    /** Formats that all of the strings have. */
    Collection<String> required = List.of();
    /** Formats that none of the strings has. */
    Collection<String> excluded = List.of();
    /** All possible values, or null if they are not known. */
    Collection<String> values;

    StringSchema get() {
      List<String> required = Formats.simplifyRequired(this.required);
      List<String> excluded = Formats.simplifyExcluded(this.excluded, this.required);
      List<String> values = this.values == null ? null : List.copyOf(new TreeSet<>(this.values));
      StringPattern pattern = values == null ? this.pattern : StringPattern.literals(values);
      return intern(StringSchema.class,
          () -> new StringSchema(minLength, maxLength, pattern, required, excluded, values),
          minLength, maxLength, pattern, required, excluded, values);
    }

    static StringSchema of(Consumer<Spec> restrict) {
      Spec spec = new Spec();
      restrict.accept(spec);
      return spec.get();
    }
  }

  static final Spec ALL = new Spec();

  final long minLength;
  final long maxLength;
  final StringPattern pattern;
  final List<String> required;
  final List<String> excluded;
  final List<String> values;

  private StringSchema(long minLength, long maxLength, StringPattern pattern, List<String> required,
      List<String> excluded, List<String> values) {
    super(Type.STRING);
    this.minLength = minLength;
    this.maxLength = maxLength;
    this.pattern = pattern;
    this.required = required;
    this.excluded = excluded;
    this.values = values;
  }

  static StringSchema ofValues(Collection<String> values) {
    return Spec.of(i -> i.values = values);
  }

  /** Strings can also be uninhabited because of their pattern. But this is deferred to the actual subtype check for
   *  performance. */
  @Override
  boolean isBot() {
    return minLength > maxLength;
  }

  boolean hasFormats() {
    return !required.isEmpty() || !excluded.isEmpty();
  }

  @Override
  Schema meetWith(Schema other) {
    if (!(other instanceof StringSchema schema)) return BOT;
    List<String> allRequired = Stream.concat(required.stream(), schema.required.stream()).toList();
    List<String> allExcluded = Stream.concat(excluded.stream(), schema.excluded.stream()).toList();
    if (!Formats.isConsistent(allRequired, allExcluded)) return BOT;
    // Testing the values is cheaper than automata.
    if (values != null) return restrict(schema, allRequired, allExcluded);
    if (schema.values != null) return schema.restrict(this, allRequired, allExcluded);
    StringPattern both = StringPattern.meet(pattern, schema.pattern);
    if (pattern != null && schema.pattern != null && !pattern.equals(schema.pattern)
        && both.automaton().isEmpty()) return BOT;
    return Spec.of(i -> {
      i.minLength = Math.max(minLength, schema.minLength);
      i.maxLength = Math.min(maxLength, schema.maxLength);
      i.pattern = both;
      i.required = allRequired;
      i.excluded = allExcluded;
    });
  }

  /** The values that comply with another schema. The given formats are those of both. */
  private Schema restrict(StringSchema other, List<String> allRequired, List<String> allExcluded) {
    boolean isUnknown = hasFormats();
    List<String> remaining = new ArrayList<>();
    for (String value : values) {
      Boolean result = other.test(value, required, excluded);
      isUnknown |= result == null;
      if (!Boolean.FALSE.equals(result)) remaining.add(value);
    }
    if (remaining.isEmpty()) return BOT;
    boolean hasFormats = isUnknown;
    return Spec.of(i -> {
      i.values = remaining;
      if (hasFormats) {
        i.required = allRequired;
        i.excluded = allExcluded;
      }
    });
  }

  private boolean isSimple() {
    return minLength == 0 && maxLength == INFINITY && (pattern == null || !pattern.isOpaque());
  }

  @Override
  Schema merge(Schema other) {
    if (!(other instanceof StringSchema schema) || hasFormats() || schema.hasFormats()) return null;
    if (pattern == null && schema.pattern == null) {
      if (minLength - 1 > schema.maxLength || schema.minLength - 1 > maxLength) return null;
      return Spec.of(i -> {
        i.minLength = Math.min(minLength, schema.minLength);
        i.maxLength = Math.max(maxLength, schema.maxLength);
      });
    }
    if (!isSimple() || !schema.isSimple()) return null;
    if (values != null && schema.values != null) {
      return ofValues(Stream.concat(values.stream(), schema.values.stream()).toList());
    }
    return Spec.of(i -> i.pattern = StringPattern.join(pattern, schema.pattern));
  }

  @Override
  Boolean accepts(JsonNode value) {
    return value.isTextual() ? test(value.textValue(), List.of(), List.of()) : Boolean.FALSE;
  }

  /** Whether a string complies, which is known to have the required formats, but not the excluded ones. */
  private Boolean test(String value, List<String> hasFormats, List<String> hasNotFormats) {
    int length = value.codePointCount(0, value.length());
    if (length < minLength || length > maxLength || (pattern != null && !pattern.test(value))) return false;
    List<Boolean> results = new ArrayList<>();
    for (String name : required) results.add(testFormat(value, name, hasFormats, hasNotFormats));
    for (String name : excluded) {
      Boolean result = testFormat(value, name, hasFormats, hasNotFormats);
      results.add(result == null ? null : Boolean.valueOf(!result));
    }
    return all(results);
  }

  private static Boolean testFormat(String value, String name, List<String> required, List<String> excluded) {
    if (required.stream().anyMatch(i -> Formats.includes(name, i))) return true;
    if (excluded.stream().anyMatch(i -> Formats.includes(i, name))
        || required.stream().anyMatch(i -> Formats.areDisjoint(i, name))) return false;
    return Formats.hasFormat(value, name);
  }

  @Override
  boolean isSubtypeOf(Schema other) {
    List<StringSchema> others = other.alternatives().stream()
        .filter(StringSchema.class::isInstance).map(StringSchema.class::cast).toList();
    if (values != null) {
      return values.stream().allMatch(value -> others.stream().anyMatch(
          i -> Boolean.TRUE.equals(i.test(value, required, excluded))));
    }

    // Several alternatives can cover the strings together.
    UnsupportedSchemaException unsupported = null;
    for (List<StringSchema> active : casesByFormat(others)) {
      if (active.stream().anyMatch(i -> i.minLength <= minLength && i.maxLength >= maxLength
          && (i.pattern == null || i.pattern.equals(pattern)))) continue;
      if (active.isEmpty()) return false;
      List<StringSchema> supported = active.stream().filter(i -> i.pattern == null || !i.pattern.isOpaque()).toList();
      if (isCoveredBy(supported)) continue;
      if (supported.size() == active.size()) return false;
      unsupported = UnsupportedSchemaException.pattern(active.stream().map(i -> i.pattern)
          .filter(i -> i != null && i.isOpaque()).findFirst().orElseThrow().toString().substring(1));
    }
    if (unsupported != null) throw unsupported;
    return true;
  }

  /** The alternatives whose formats comply, for each combination of formats that strings of this schema can have. */
  private List<List<StringSchema>> casesByFormat(List<StringSchema> others) {
    TreeSet<String> names = new TreeSet<>();
    List<StringSchema> considered = new ArrayList<>();
    for (StringSchema i : others) {
      TreeSet<String> more = new TreeSet<>(names);
      more.addAll(i.required);
      more.addAll(i.excluded);
      if (more.size() <= MAX_FORMATS) {
        names = more;
        considered.add(i);
      }
    }
    List<String> all = List.copyOf(names);
    List<List<StringSchema>> result = new ArrayList<>();
    for (int bits = 0; bits < 1 << all.size(); bits++) {
      List<String> present = new ArrayList<>();
      List<String> absent = new ArrayList<>();
      for (int i = 0; i < all.size(); i++) ((bits & 1 << i) == 0 ? present : absent).add(all.get(i));
      if (Formats.isConsistent(Stream.concat(present.stream(), required.stream()).toList(),
          Stream.concat(absent.stream(), excluded.stream()).toList())) {
        result.add(considered.stream()
            .filter(i -> present.containsAll(i.required) && absent.containsAll(i.excluded)).toList());
      }
    }
    return result;
  }

  private boolean isPossible(String value) {
    return value.length() >= minLength && value.length() <= maxLength && (pattern == null || pattern.test(value));
  }

  /** Try some strings, as automata of long patterns are expensive. */
  private boolean hasSimpleCounterexample(List<StringSchema> others) {
    return Stream.of("", "a", "0", " ", "-", "A b").anyMatch(start -> {
      String fill = start.isEmpty() ? "a" : start.substring(start.length() - 1);
      String value = start + fill.repeat((int) Math.max(0, Math.min(minLength, 1000) - start.length()));
      return isPossible(value) && others.stream().noneMatch(i -> i.isPossible(value));
    });
  }

  private boolean isCoveredBy(List<StringSchema> others) {
    if (hasSimpleCounterexample(others)) return false;
    // Between any two adjacent bounds, only the patterns matter.
    TreeSet<Long> bounds = new TreeSet<>(List.of(minLength));
    for (StringSchema i : others) bounds.addAll(List.of(i.minLength, i.maxLength + 1));
    List<Long> starts = bounds.stream().filter(i -> i >= minLength && i <= maxLength && i < INFINITY).toList();
    for (int index = 0; index < starts.size(); index++) {
      long start = starts.get(index);
      long end = index + 1 < starts.size() ? starts.get(index + 1) - 1 : maxLength;
      List<StringPattern> patterns = new ArrayList<>();
      others.stream().filter(i -> i.minLength <= start && i.maxLength >= start).forEach(i -> patterns.add(i.pattern));
      if (patterns.stream().anyMatch(Objects::isNull)) continue;
      boolean isCovered = StringPattern.combine(() -> {
        Automaton uncovered = pattern == null ? Automaton.EVERYTHING : pattern.automaton();
        for (StringPattern i : patterns) uncovered = uncovered.difference(i.automaton());
        return !uncovered.acceptsLength(start, end);
      });
      if (!isCovered) return false;
    }
    return true;
  }

  @Override
  Schema computeComplement() {
    List<Schema> negated = new ArrayList<>(allTypesExcept(Type.STRING));
    if (minLength > 0) negated.add(Spec.of(i -> i.maxLength = minLength - 1));
    if (maxLength != INFINITY) negated.add(Spec.of(i -> i.minLength = maxLength + 1));
    if (pattern != null) {
      StringPattern complement = pattern.complement();
      if (!complement.automaton().isEmpty()) negated.add(Spec.of(i -> i.pattern = complement));
    }
    for (String name : required) negated.add(Spec.of(i -> i.excluded = List.of(name)));
    for (String name : excluded) negated.add(Spec.of(i -> i.required = List.of(name)));
    return anyOf(negated);
  }
}
