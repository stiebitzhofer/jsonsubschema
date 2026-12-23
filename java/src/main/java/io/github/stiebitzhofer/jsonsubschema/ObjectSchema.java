package io.github.stiebitzhofer.jsonsubschema;

import java.util.ArrayList;
import java.util.Collection;
import java.util.HashMap;
import java.util.LinkedHashMap;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.TreeSet;
import java.util.function.Consumer;
import java.util.stream.Stream;

import com.fasterxml.jackson.databind.JsonNode;

final class ObjectSchema extends CompositeSchema {
  /** Assume that objects do not comply if there are more dependencies than that, and if they are relevant. */
  private static final int MAX_DEPENDENCIES = 6;

  /** What restricts objects. */
  static final class Spec {
    Map<String, Schema> properties = Map.of();
    Map<StringPattern, Schema> patternProperties = Map.of();
    Schema additionalProperties = TOP;
    Collection<String> required = List.of();
    long minProperties;
    long maxProperties = INFINITY;
    /** What applies to the whole object if there is the given property. */
    Map<String, Schema> dependencies = Map.of();

    static ObjectSchema of(Consumer<Spec> restrict) {
      Spec spec = new Spec();
      restrict.accept(spec);
      return spec.get();
    }

    ObjectSchema get() {
      Set<String> all = new TreeSet<>(required);
      return intern(ObjectSchema.class, () -> new ObjectSchema(this, all),
          properties, patternProperties, additionalProperties, all, minProperties, maxProperties, dependencies);
    }
  }

  static final Spec ALL = new Spec();

  final Map<String, Schema> properties;
  private final Map<StringPattern, Schema> patternProperties;
  private final List<StringPattern> patterns;
  private final Schema additionalProperties;
  private final Set<String> required;
  private final long minProperties;
  /** Without the limit that results from required properties. */
  private final long declaredMinProperties;
  private final long maxProperties;
  /** Without the limit that results from the schemas of the properties. */
  private final long declaredMaxProperties;
  private final Map<String, Schema> dependencies;
  private final Map<String, Schema> schemas = new HashMap<>();
  private final boolean isBot;

  private ObjectSchema(Spec spec, Set<String> required) {
    super(Type.OBJECT);
    this.properties = spec.properties;
    this.patternProperties = spec.patternProperties;
    this.patterns = List.copyOf(patternProperties.keySet());
    this.additionalProperties = spec.additionalProperties;
    this.required = required;
    this.dependencies = spec.dependencies;
    this.declaredMinProperties = spec.minProperties;
    this.minProperties = Math.max(spec.minProperties, required.size());
    this.declaredMaxProperties = spec.maxProperties;
    long max = spec.maxProperties;
    if (additionalProperties.isBot() && patternProperties.values().stream().allMatch(Schema::isBot)) {
      // Only the explicitly listed properties can occur.
      max = Math.min(max, properties.keySet().stream().filter(i -> !schemaFor(i).isBot()).count());
    }
    this.maxProperties = max;
    this.isBot = minProperties > maxProperties || required.stream().anyMatch(i -> schemaFor(i).isBot());
  }

  @Override
  boolean isBot() {
    return isBot;
  }

  private ObjectSchema with(Consumer<Spec> change) {
    return Spec.of(spec -> {
      spec.properties = properties;
      spec.patternProperties = patternProperties;
      spec.additionalProperties = additionalProperties;
      spec.required = required;
      spec.minProperties = declaredMinProperties;
      spec.maxProperties = declaredMaxProperties;
      spec.dependencies = dependencies;
      change.accept(spec);
    });
  }

  private static ObjectSchema without(String key) {
    return Spec.of(i -> i.properties = Map.of(key, BOT));
  }

  private static ObjectSchema requiring(String key) {
    return Spec.of(i -> i.required = List.of(key));
  }

  /** All the schemas that the value of a property has to adhere to. */
  private List<Schema> schemasFor(String key) {
    List<Schema> result = new ArrayList<>();
    for (StringPattern i : patterns) if (i.matches(key)) result.add(patternProperties.get(i));
    Schema property = properties.get(key);
    if (property != null) result.add(property);
    return result.isEmpty() ? List.of(additionalProperties) : result;
  }

  Schema schemaFor(String key) {
    Schema schema = schemas.get(key);
    if (schema == null) {
      schema = allOf(schemasFor(key));
      schemas.put(key, schema);
    }
    return schema;
  }

  /** The schema of properties that are not listed explicitly, and whose key matches exactly the given patterns. */
  private Schema schemaForPatterns(List<StringPattern> matching) {
    return matching.isEmpty() ? additionalProperties : allOf(matching.stream().map(patternProperties::get).toList());
  }

  /** Whether there are patterns that the other side does not know, except for the given ones. */
  private boolean hasOtherKeysThan(ObjectSchema other, Set<StringPattern> except) {
    return patterns.stream().anyMatch(i -> !other.patternProperties.containsKey(i) && !except.contains(i));
  }

  private static <K> Map<K, Schema> join(Map<K, Schema> a, Map<K, Schema> b) {
    Map<K, Schema> result = new LinkedHashMap<>(a);
    b.forEach((key, schema) -> result.merge(key, schema, Schema::meet));
    return result;
  }

  private static <T> Set<T> union(Collection<T> a, Collection<T> b) {
    Set<T> result = new LinkedHashSet<>(a);
    result.addAll(b);
    return result;
  }

  @Override
  Schema meetWith(Schema other) {
    if (!(other instanceof ObjectSchema object)) return BOT;

    // The schemas of all matching patterns apply in addition to those of properties, so they can simply be merged. But
    // a property that is only known to one side can be an additional one to the other.
    Map<String, Schema> allProperties = new LinkedHashMap<>();
    for (String key : union(properties.keySet(), object.properties.keySet())) {
      allProperties.put(key, schemaFor(key).meet(object.schemaFor(key)));
    }
    Map<StringPattern, Schema> joined = join(patternProperties, object.patternProperties);
    // What is forbidden on one side remains forbidden.
    Map<StringPattern, Schema> forbidden = new LinkedHashMap<>(joined);
    forbidden.values().removeIf(i -> !i.isBot());
    boolean areIndependent = (additionalProperties.isTop() || !object.hasOtherKeysThan(this, forbidden.keySet()))
        && (object.additionalProperties.isTop() || !hasOtherKeysThan(object, forbidden.keySet()));
    ObjectSchema result = Spec.of(spec -> {
      spec.properties = allProperties;
      spec.patternProperties = areIndependent ? joined : splitPatterns(object, allProperties.keySet(), forbidden);
      spec.additionalProperties = additionalProperties.meet(object.additionalProperties);
      spec.required = union(required, object.required);
      spec.minProperties = Math.max(minProperties, object.minProperties);
      spec.maxProperties = Math.min(declaredMaxProperties, object.declaredMaxProperties);
      spec.dependencies = join(dependencies, object.dependencies);
    });
    // Usually, the names still imply the same limit.
    long max = Math.min(maxProperties, object.maxProperties);
    return result.maxProperties <= max ? result : result.with(i -> i.maxProperties = max);
  }

  /** A key matching a pattern of only one side is an additional property of the other one, which restricts it. So find
   *  the schemas for each combination of patterns. */
  private Map<StringPattern, Schema> splitPatterns(
      ObjectSchema other, Set<String> names, Map<StringPattern, Schema> forbidden) {
    Map<StringPattern, Schema> result = new LinkedHashMap<>(forbidden);
    for (KeyGroup group : partitionKeys(this, other, false)) {
      if (group.patterns.isEmpty() && group.otherPatterns.isEmpty()) continue;
      Automaton rest = StringPattern.combine(() -> group.keys.difference(
          Automaton.literals(names.stream().filter(group.keys::accepts).toList())));
      if (rest.isEmpty()) continue;
      result.putIfAbsent(StringPattern.of(rest),
          schemaForPatterns(group.patterns).meet(other.schemaForPatterns(group.otherPatterns)));
    }
    return result;
  }

  private boolean isKeySubtype(ObjectSchema other, String key) {
    Schema schema = schemaFor(key);
    return other.schemasFor(key).stream().allMatch(schema::isSubtype);
  }

  /** Each key that can occur must have a schema that is a subtype of all the schemas for this key on the other side. */
  @Override
  boolean isSubtypeOfSingle(CompositeSchema other) {
    if (!(other instanceof ObjectSchema object)) return false;
    if (!dependencies.isEmpty() || !object.dependencies.isEmpty()) return isSubtypeWithDependencies(object);
    if (!required.containsAll(object.required)) return false;
    // The names and required properties imply the other limits.
    if (minProperties < object.declaredMinProperties || maxProperties > object.declaredMaxProperties) return false;
    if (!required.stream().allMatch(i -> isKeySubtype(object, i))) return false;
    // There may be no room for any optional property.
    if (maxProperties <= required.size()) return true;
    Set<String> names = union(properties.keySet(), object.properties.keySet());
    return names.stream().allMatch(i -> isKeySubtype(object, i)) && isSubtypeForOtherKeys(object, names);
  }

  /** Whether the schemas for all but the given keys are subtypes. */
  private boolean isSubtypeForOtherKeys(ObjectSchema other, Set<String> names) {
    // Avoid comparing patterns if possible.
    if (otherSchemas().allMatch(i -> other.otherSchemas().allMatch(i::isSubtype))) return true;
    return partitionKeys(this, other, true).stream().allMatch(group ->
        schemaForPatterns(group.patterns).isSubtype(other.schemaForPatterns(group.otherPatterns))
            || StringPattern.combine(() -> group.keys.acceptsOnly(names)));
  }

  private Stream<Schema> otherSchemas() {
    return Stream.concat(Stream.of(additionalProperties), patternProperties.values().stream());
  }

  private boolean isSubtypeWithDependencies(ObjectSchema other) {
    Schema resolved = resolveDependencies();
    if (resolved != this) return resolved.isSubtype(other);

    // Whenever the other side has a dependency, this one has to comply with it.
    for (Map.Entry<String, Schema> i : other.dependencies.entrySet()) {
      Schema own = dependencies.get(i.getKey());
      if (own != null && own.isSubtype(i.getValue())) continue;
      if (!meet(requiring(i.getKey())).alternatives().stream().allMatch(j -> j.isSubtype(i.getValue()))) return false;
    }

    // All dependencies of this side are about optional properties. Usually, they do not matter. Otherwise, distinguish
    // whether there is one.
    ObjectSchema rest = other.with(i -> i.dependencies = Map.of());
    if (with(i -> i.dependencies = Map.of()).isSubtype(rest)) return true;
    if (dependencies.isEmpty() || dependencies.size() > MAX_DEPENDENCIES) return false;
    String key = dependencies.keySet().iterator().next();
    Map<String, Schema> remaining = new LinkedHashMap<>(dependencies);
    remaining.remove(key);
    return with(i -> i.dependencies = remaining).meet(without(key)).isSubtype(rest)
        && meet(requiring(key)).isSubtype(rest);
  }

  /** Apply the dependencies of all required properties. The remaining ones are only about optional properties. */
  private Schema resolveDependencies() {
    if (dependencies.keySet().stream().noneMatch(required::contains)) return this;
    Map<String, Schema> remaining = new LinkedHashMap<>(dependencies);
    remaining.keySet().removeAll(required);
    Schema result = with(i -> i.dependencies = remaining);
    for (Map.Entry<String, Schema> i : dependencies.entrySet()) {
      if (required.contains(i.getKey())) result = result.meet(i.getValue());
    }
    // There may be more required properties now.
    return anyOf(result.alternatives().stream().filter(ObjectSchema.class::isInstance)
        .map(i -> ((ObjectSchema) i).resolveDependencies()).toList());
  }

  @Override
  Schema relax(Schema other) {
    if (!(other instanceof ObjectSchema object)) return this;
    Map<String, Schema> relaxed = new LinkedHashMap<>(properties);
    relaxed.replaceAll((key, schema) -> schema.relax(object.schemaFor(key)));
    return with(i -> i.properties = relaxed).relaxOtherKeys(object);
  }

  private Schema relaxOtherKeys(ObjectSchema other) {
    if (patternProperties.isEmpty() && additionalProperties.isTop()) return this;
    Set<String> names = union(properties.keySet(), other.properties.keySet());
    if (!other.isSubtypeForOtherKeys(this, names)) return this;
    // All the other keys that the other side allows comply with this schema.
    Map<String, Schema> all = new LinkedHashMap<>();
    for (String i : names) all.put(i, schemaFor(i));
    return with(i -> {
      i.properties = all;
      i.patternProperties = Map.of();
      i.additionalProperties = TOP;
    });
  }

  @Override
  Boolean accepts(JsonNode value) {
    if (!value.isObject() || value.size() < minProperties || value.size() > maxProperties) return false;
    if (!required.stream().allMatch(value::has)) return false;
    List<Boolean> results = new ArrayList<>();
    value.properties().forEach(i -> results.add(schemaFor(i.getKey()).accepts(i.getValue())));
    dependencies.forEach((key, schema) -> {
      if (value.has(key)) results.add(schema.accepts(value));
    });
    return all(results);
  }

  @Override
  Schema computeComplement() {
    if (!patternProperties.isEmpty() || !additionalProperties.isTop()) {
      throw UnsupportedSchemaException.negation("object");
    }
    List<Schema> negated = new ArrayList<>(allTypesExcept(Type.OBJECT));
    // Otherwise, a required property is missing.
    if (minProperties > required.size()) negated.add(Spec.of(i -> i.maxProperties = minProperties - 1));
    if (declaredMaxProperties != INFINITY) negated.add(Spec.of(i -> i.minProperties = declaredMaxProperties + 1));
    for (String key : required) negated.add(without(key));
    properties.forEach((key, schema) -> {
      if (schema.isTop()) return;
      negated.add(Spec.of(i -> {
        i.properties = Map.of(key, schema.negate());
        i.required = List.of(key);
      }));
    });
    dependencies.forEach((key, schema) -> negated.add(requiring(key).meet(schema.negate())));
    return anyOf(negated);
  }

  /** Keys that match exactly the given patterns. */
  private record KeyGroup(Automaton keys, List<StringPattern> patterns, List<StringPattern> otherPatterns) {}

  /**
   * Partition all possible keys by the patterns they match. This includes the keys in properties, as excluding many of
   * them in advance would be expensive.
   *
   * <p>Keys that the first schema forbids are left out. Alternatively, all patterns that only forbid keys are ignored.
   */
  private static List<KeyGroup> partitionKeys(ObjectSchema a, ObjectSchema b, boolean includeForbidden) {
    Set<StringPattern> own = new LinkedHashSet<>(a.patterns);
    Set<StringPattern> others = new LinkedHashSet<>(b.patterns);
    if (!includeForbidden) {
      own.removeIf(i -> a.patternProperties.get(i).isBot());
      others.removeIf(i -> b.patternProperties.get(i).isBot());
    }
    List<KeyGroup> parts = List.of(new KeyGroup(Automaton.EVERYTHING, List.of(), List.of()));
    for (StringPattern pattern : union(own, others)) {
      boolean isForbidden = own.contains(pattern) && a.patternProperties.get(pattern).isBot();
      List<KeyGroup> refined = new ArrayList<>();
      for (KeyGroup part : parts) {
        StringPattern.combine(() -> {
          Automaton without = part.keys.difference(pattern.automaton());
          if (!without.isEmpty()) refined.add(new KeyGroup(without, part.patterns, part.otherPatterns));
          if (isForbidden) return null;
          Automaton matching = part.keys.intersect(pattern.automaton());
          if (!matching.isEmpty()) {
            refined.add(new KeyGroup(matching,
                own.contains(pattern) ? append(part.patterns, pattern) : part.patterns,
                others.contains(pattern) ? append(part.otherPatterns, pattern) : part.otherPatterns));
          }
          return null;
        });
      }
      parts = refined;
    }
    return parts;
  }

  private static <T> List<T> append(List<T> list, T value) {
    return Stream.concat(list.stream(), Stream.of(value)).toList();
  }

  /** The schema of objects all of whose keys comply with a schema. */
  static ObjectSchema restrictNames(Schema names) {
    if (names.isTop()) return ALL.get();
    List<StringSchema> strings = names.alternatives().stream()
        .filter(StringSchema.class::isInstance).map(StringSchema.class::cast).toList();
    if (strings.stream().anyMatch(StringSchema::hasFormats)) {
      throw UnsupportedSchemaException.keyword("propertyNames");
    }
    if (strings.stream().allMatch(i -> i.values != null)) {
      Map<String, Schema> allowed = new LinkedHashMap<>();
      for (StringSchema i : strings) for (String name : i.values) allowed.put(name, TOP);
      return Spec.of(i -> {
        i.properties = allowed;
        i.additionalProperties = BOT;
      });
    }
    if (strings.contains(StringSchema.ALL.get())) return ALL.get();
    Automaton forbidden = StringPattern.combine(() -> {
      Automaton rest = Automaton.EVERYTHING;
      for (StringSchema i : strings) {
        Automaton allowed = i.pattern == null ? Automaton.EVERYTHING : i.pattern.automaton();
        if (i.minLength > 0 || i.maxLength != INFINITY) {
          allowed = allowed.intersect(Automaton.lengths(i.minLength, i.maxLength));
        }
        rest = rest.difference(allowed);
      }
      return rest;
    });
    return Spec.of(i -> i.patternProperties = Map.of(StringPattern.of(forbidden), BOT));
  }
}
