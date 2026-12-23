package io.github.stiebitzhofer.jsonsubschema;

import java.math.BigDecimal;
import java.util.ArrayList;
import java.util.Collections;
import java.util.HashMap;
import java.util.HashSet;
import java.util.IdentityHashMap;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.function.Function;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.node.JsonNodeFactory;
import com.fasterxml.jackson.databind.node.ObjectNode;

import io.github.stiebitzhofer.jsonsubschema.SchemaDocument.Located;
import io.github.stiebitzhofer.jsonsubschema.UnevaluatedCase.Evaluated;

/**
 * Translates the keywords of all supported drafts to canonical schemas. Keywords that cannot be translated are
 * rejected, as ignoring them would lead to wrong results.
 */
final class SchemaCompiler {
  static final String UNEVALUATED_ITEMS = "unevaluatedItems";
  static final String UNEVALUATED_PROPERTIES = "unevaluatedProperties";
  static final List<String> UNEVALUATED = List.of(UNEVALUATED_ITEMS, UNEVALUATED_PROPERTIES);
  /** Keywords of later drafts. They are unknown to the supported ones, but if there is no declared draft, they are
   *  probably used on purpose. */
  private static final Set<String> LATER = Set.of("prefixItems", "$dynamicRef");
  private static final List<String> TYPES = List.of("array", "boolean", "null", "number", "object", "string");
  /** Keywords that only apply to values of a certain type. */
  private static final Set<String> TYPE_KEYWORDS = Set.of(
      "minLength", "maxLength", "pattern", "format",
      "minimum", "maximum", "exclusiveMinimum", "exclusiveMaximum", "multipleOf",
      "minItems", "maxItems", "uniqueItems", "items", "additionalItems",
      "minProperties", "maxProperties", "required", "properties", "patternProperties", "additionalProperties",
      "dependencies", "dependentRequired", "dependentSchemas", "contains", "propertyNames");
  /** Larger lengths and sizes could not be told apart from infinity. */
  private static final BigDecimal MAX_SIZE = BigDecimal.valueOf(1L << 53);

  final SchemaDocument document;
  private final Options options;
  private final Map<JsonNode, Map<String, Schema>> known = new IdentityHashMap<>();
  private final Set<JsonNode> active = Collections.newSetFromMap(new IdentityHashMap<>());

  SchemaCompiler(SchemaDocument document, Options options) {
    this.document = document;
    this.options = options;
  }

  /** The canonical form of a schema. */
  Schema compile(Located located) {
    if (located.schema().isBoolean()) return located.schema().booleanValue() ? Schema.TOP : Schema.BOT;
    Map<String, Schema> results = known.computeIfAbsent(located.schema(), i -> new HashMap<>());
    Schema result = results.get(located.base());
    if (result == null) {
      result = compileKeywords(located);
      results.put(located.base(), result);
    }
    return result;
  }

  /** Likewise, but for a schema within another one that has the given base. */
  private Schema compile(JsonNode schema, String base) {
    return compile(new Located(schema, "", document.baseOf(schema, base)));
  }

  private List<Schema> compileAll(JsonNode schemas, String base) {
    return Json.items(schemas).stream().map(i -> compile(i, base)).toList();
  }

  private Schema compileKeywords(Located located) {
    if (located.ref() != null) {
      Schema target = follow(located.ref(), located.base(), this::compile);
      return document.respectsSiblings() ? target.meet(compileKeywords(located.siblings())) : target;
    }
    JsonNode schema = located.schema();
    String base = located.base();
    schema.fieldNames().forEachRemaining(this::checkSupport);

    Schema result = compileValues(schema, compileTypes(schema, base));
    if (schema.has("allOf")) result = result.meet(Schema.allOf(compileAll(schema.get("allOf"), base)));
    if (schema.has("anyOf")) result = result.meet(Schema.anyOf(compileAll(schema.get("anyOf"), base)));
    if (schema.has("oneOf")) result = result.meet(compileOneOf(compileAll(schema.get("oneOf"), base)));
    if (schema.has("not")) result = result.meet(compileNegation(schema.get("not"), base));
    if (schema.has("if") && document.supports(SchemaDocument.DRAFT_7)) {
      if (schema.has("then")) {
        result = result.meet(Schema.anyOf(
            List.of(compileNegation(schema.get("if"), base), compile(schema.get("then"), base))));
      }
      if (schema.has("else")) {
        result = result.meet(Schema.anyOf(
            List.of(compile(schema.get("if"), base), compile(schema.get("else"), base))));
      }
    }
    for (String keyword : UNEVALUATED) {
      if (schema.has(keyword) && document.supports(SchemaDocument.DRAFT_2019)) {
        result = result.meet(compileUnevaluated(located, keyword));
      }
    }
    return result;
  }

  private void checkSupport(String keyword) {
    if ((keyword.equals("$recursiveRef") && document.supports(SchemaDocument.DRAFT_2019))
        || (LATER.contains(keyword) && document.draft == null)) throw UnsupportedSchemaException.keyword(keyword);
  }

  private <T> T follow(String ref, String base, Function<Located, T> operation) {
    Located target = document.dereference(ref, base);
    if (!active.add(target.schema())) throw UnsupportedSchemaException.recursiveReference(ref);
    try {
      return operation.apply(target);
    } finally {
      active.remove(target.schema());
    }
  }

  private static Schema compileOneOf(List<Schema> alternatives) {
    List<Schema> result = new ArrayList<>();
    for (int i = 0; i < alternatives.size(); i++) {
      Schema rest = alternatives.get(i);
      for (int j = 0; j < alternatives.size(); j++) {
        if (i != j) rest = Schema.subtract(rest, alternatives.get(j));
      }
      result.add(rest);
    }
    return Schema.anyOf(result);
  }

  private Schema compileNegation(JsonNode schema, String base) {
    // Not everything can be negated, so avoid doing it twice.
    if (schema.isObject() && schema.size() == 1 && schema.has("not")) return compile(schema.get("not"), base);
    return compile(schema, base).negate();
  }

  // Unevaluated properties and items

  /** The restriction of what no applicable subschema evaluates. It is only correct in conjunction with the rest of the
   *  schema. */
  Schema compileUnevaluated(Located located, String keyword) {
    Schema value = compile(located.schema().get(keyword), located.base());
    if (value.isTop()) return Schema.TOP;
    List<Schema> cases = new ArrayList<>();
    for (UnevaluatedCase i : casesNextTo(located, keyword)) {
      List<Schema> all = new ArrayList<>(i.conditions().values().stream().map(j -> j.get()).toList());
      if (i.evaluated() != null) all.add(close(i.evaluated(), value, keyword));
      cases.add(Schema.allOf(all));
    }
    return Schema.anyOf(cases);
  }

  private static Schema close(Evaluated evaluated, Schema value, String keyword) {
    List<Schema> result;
    if (keyword.equals(UNEVALUATED_ITEMS)) {
      result = new ArrayList<>(Schema.allTypesExcept(Schema.Type.ARRAY));
      result.add(ArraySchema.Spec.of(i -> {
        i.firstItems = Collections.nCopies(evaluated.items(), Schema.TOP);
        i.otherItems = value;
      }));
    } else {
      result = new ArrayList<>(Schema.allTypesExcept(Schema.Type.OBJECT));
      Map<String, Schema> properties = new HashMap<>();
      evaluated.names().forEach(i -> properties.put(i, Schema.TOP));
      Map<StringPattern, Schema> patternProperties = new HashMap<>();
      evaluated.patterns().forEach(i -> patternProperties.put(StringPattern.from(i), Schema.TOP));
      result.add(ObjectSchema.Spec.of(i -> {
        i.properties = properties;
        i.patternProperties = patternProperties;
        i.additionalProperties = value;
      }));
    }
    return Schema.anyOf(result);
  }

  /** What the keywords and subschemas next to an unevaluated keyword evaluate. */
  List<UnevaluatedCase> casesNextTo(Located located, String keyword) {
    JsonNode others = Json.without(located.schema(), keyword);
    return findCases(new Located(others, located.pointer(), located.base(), located.reference()), keyword);
  }

  /**
   * What the subschemas that may apply evaluate.
   *
   * <p>Whatever is valid if only some of the applicable subschemas are considered is also valid if all of them are. So
   * there is no need for a condition that further ones do not apply.
   */
  private List<UnevaluatedCase> findCases(Located located, String keyword) {
    JsonNode schema = located.schema();
    String base = located.base();
    if (!schema.isObject()) return List.of(UnevaluatedCase.NOTHING);
    if (located.ref() != null) {
      return document.respectsSiblings() ? findCases(located.siblings(), keyword)
          : follow(located.ref(), base, i -> findCases(i, keyword));
    }

    List<UnevaluatedCase> result = List.of(UnevaluatedCase.of(evaluatedBy(schema, keyword)));
    for (JsonNode i : Json.items(schema.get("allOf"))) {
      result = UnevaluatedCase.combine(result, findCases(i, base, keyword), keyword);
    }
    if (located.reference() != null) {
      result = UnevaluatedCase.combine(
          result, follow(located.reference(), base, i -> findCases(i, keyword)), keyword);
    }
    for (String key : List.of("anyOf", "oneOf")) {
      if (!schema.has(key)) continue;
      List<UnevaluatedCase> alternatives = List.of(UnevaluatedCase.NOTHING);
      for (JsonNode i : schema.get(key)) {
        List<UnevaluatedCase> branch = under(i, false, base, findCases(i, base, keyword));
        List<UnevaluatedCase> all = new ArrayList<>(alternatives);
        // Several alternatives of anyOf may apply.
        all.addAll(key.equals("anyOf") ? UnevaluatedCase.combine(alternatives, branch, keyword) : branch);
        alternatives = UnevaluatedCase.simplify(all, keyword);
      }
      result = UnevaluatedCase.combine(result, alternatives, keyword);
    }
    if (schema.has("if") && document.supports(SchemaDocument.DRAFT_7)) {
      JsonNode condition = schema.get("if");
      List<UnevaluatedCase> all = new ArrayList<>(List.of(UnevaluatedCase.NOTHING));
      all.addAll(under(condition, false, base, UnevaluatedCase.combine(
          findCases(condition, base, keyword), findCases(schema.path("then"), base, keyword), keyword)));
      all.addAll(under(condition, true, base, findCases(schema.path("else"), base, keyword)));
      result = UnevaluatedCase.combine(result, UnevaluatedCase.simplify(all, keyword), keyword);
    }
    // Usually, dependencies are only known to older drafts.
    for (String key : document.draft == null
        ? List.of("dependentSchemas", "dependencies") : List.of("dependentSchemas")) {
      for (Map.Entry<String, JsonNode> i : schema.path(key).properties()) {
        if (i.getValue().isArray()) continue;
        ObjectNode condition = JsonNodeFactory.instance.objectNode().put("type", "object");
        condition.putArray("required").add(i.getKey());
        List<UnevaluatedCase> all = new ArrayList<>(List.of(UnevaluatedCase.NOTHING));
        all.addAll(under(condition, false, base, findCases(i.getValue(), base, keyword)));
        result = UnevaluatedCase.combine(result, UnevaluatedCase.simplify(all, keyword), keyword);
      }
    }
    return result;
  }

  private List<UnevaluatedCase> findCases(JsonNode schema, String base, String keyword) {
    return findCases(new Located(schema, "", document.baseOf(schema, base)), keyword);
  }

  private List<UnevaluatedCase> under(
      JsonNode condition, boolean isNegated, String base, List<UnevaluatedCase> cases) {
    return cases.stream().map(i -> i.under(List.of(condition, isNegated, base),
        () -> isNegated ? compileNegation(condition, base) : compile(condition, base))).toList();
  }

  /** What the keywords themselves evaluate, regardless of subschemas. */
  private static Evaluated evaluatedBy(JsonNode schema, String keyword) {
    if (schema.has(keyword)) return null;
    if (keyword.equals(UNEVALUATED_PROPERTIES)) {
      return schema.has("additionalProperties") ? null
          : new Evaluated(0, namesOf(schema.path("properties")), namesOf(schema.path("patternProperties")));
    }
    // According to the specification, contains does not evaluate items. But it does according to common validators.
    if (schema.has("contains")) throw UnsupportedSchemaException.keyword(keyword + " together with contains");
    JsonNode items = schema.path("items");
    if (items.isArray()) {
      return schema.has("additionalItems") ? null : new Evaluated(items.size(), Set.of(), Set.of());
    }
    return items.isMissingNode() ? Evaluated.NOTHING : null;
  }

  private static Set<String> namesOf(JsonNode object) {
    Set<String> result = new HashSet<>();
    object.fieldNames().forEachRemaining(result::add);
    return result;
  }

  // Values and types

  /** The values of enum and const that comply with the given schema. */
  private static Schema compileValues(JsonNode schema, Schema rest) {
    List<JsonNode> values = Json.items(schema.get("enum"));
    if (schema.has("const")) {
      JsonNode constant = schema.get("const");
      boolean isAllowed = !schema.has("enum") || values.stream().anyMatch(i -> Json.isEqual(i, constant));
      values = isAllowed ? List.of(constant) : List.of();
    } else if (!schema.has("enum")) {
      return rest;
    }
    List<Schema> literals = new ArrayList<>();
    List<String> strings = new ArrayList<>();
    for (JsonNode value : values) {
      if (Boolean.FALSE.equals(rest.accepts(value))) continue;
      if (value.isTextual()) strings.add(value.textValue());
      else literals.add(literal(value));
    }
    if (!strings.isEmpty()) literals.add(StringSchema.ofValues(strings));
    return Schema.anyOf(literals).meet(rest);
  }

  /** A schema that only accepts the given value. */
  private static Schema literal(JsonNode value) {
    if (value.isTextual()) return StringSchema.ofValues(List.of(value.textValue()));
    if (value.isBoolean()) return BooleanSchema.of(value.booleanValue(), !value.booleanValue());
    if (value.isNumber()) {
      Fraction number = Fraction.from(value);
      return NumericSchema.of(new NumberSet(
          new Interval(number, number, false, false), number.isInteger() ? Fraction.ONE : null));
    }
    if (value.isArray()) {
      return ArraySchema.Spec.of(i -> {
        i.minItems = value.size();
        i.maxItems = value.size();
        i.firstItems = Json.items(value).stream().map(SchemaCompiler::literal).toList();
      });
    }
    if (value.isObject()) {
      Map<String, Schema> properties = new LinkedHashMap<>();
      value.properties().forEach(i -> properties.put(i.getKey(), literal(i.getValue())));
      return ObjectSchema.Spec.of(i -> {
        i.properties = properties;
        i.additionalProperties = Schema.BOT;
        i.required = properties.keySet();
      });
    }
    return NullSchema.of();
  }

  /** All keywords that only apply to values of a certain type. */
  private Schema compileTypes(JsonNode schema, String base) {
    JsonNode type = schema.path("type");
    List<String> types = type.isArray() ? Json.strings(type) : type.isTextual() ? List.of(type.textValue()) : TYPES;
    boolean isRestricted = !Collections.disjoint(namesOf(schema), TYPE_KEYWORDS);
    if (!isRestricted && types.containsAll(TYPES)) return Schema.TOP;
    return Schema.anyOf(types.stream().map(i -> compileType(i, schema, base)).toList());
  }

  private Schema compileType(String type, JsonNode schema, String base) {
    return switch (type) {
      case "array" -> compileArray(schema, base);
      case "boolean" -> BooleanSchema.of(true, true);
      case "integer" -> compileNumeric(schema, NumberSet.INTEGERS);
      case "null" -> NullSchema.of();
      case "number" -> compileNumeric(schema, NumberSet.ALL);
      case "object" -> compileObject(schema, base);
      default -> compileString(schema);
    };
  }

  private static long size(JsonNode schema, String keyword, long otherwise) {
    JsonNode value = schema.path(keyword);
    if (!value.isNumber()) return otherwise;
    BigDecimal size = value.decimalValue();
    if (size.compareTo(MAX_SIZE) > 0) throw UnsupportedSchemaException.number(value.asText());
    return size.longValueExact();
  }

  private static Schema compileNumeric(JsonNode schema, NumberSet numbers) {
    Interval interval = numbers.interval();
    Fraction minimum = number(schema, "minimum");
    Fraction maximum = number(schema, "maximum");
    // Until Draft 4, the exclusive ones are flags.
    interval = interval.intersect(new Interval(minimum, maximum,
        schema.path("exclusiveMinimum").booleanValue(), schema.path("exclusiveMaximum").booleanValue()));
    interval = interval.intersect(new Interval(
        number(schema, "exclusiveMinimum"), number(schema, "exclusiveMaximum"), true, true));
    return NumericSchema.of(numbers.meet(new NumberSet(interval, number(schema, "multipleOf"))));
  }

  /** The value of a keyword, or null if it is not a number. */
  private static Fraction number(JsonNode schema, String keyword) {
    JsonNode value = schema.path(keyword);
    return value.isNumber() ? Fraction.from(value) : null;
  }

  private Schema compileString(JsonNode schema) {
    JsonNode pattern = schema.path("pattern");
    JsonNode format = schema.path("format");
    return StringSchema.Spec.of(i -> {
      i.minLength = size(schema, "minLength", 0);
      i.maxLength = size(schema, "maxLength", Schema.INFINITY);
      if (pattern.isTextual()) i.pattern = StringPattern.from(pattern.textValue());
      if (format.isTextual() && !options.ignoreFormat()) i.required = List.of(format.textValue());
    });
  }

  private Schema compileArray(JsonNode schema, String base) {
    JsonNode items = schema.path("items");
    JsonNode others = items.isArray() ? schema.path("additionalItems") : items;
    return ArraySchema.Spec.of(i -> {
      i.minItems = size(schema, "minItems", 0);
      i.maxItems = size(schema, "maxItems", Schema.INFINITY);
      i.uniqueItems = schema.path("uniqueItems").booleanValue();
      if (items.isArray()) i.firstItems = compileAll(items, base);
      if (!others.isMissingNode()) i.otherItems = compile(others, base);
      if (schema.has("contains") && document.supports(SchemaDocument.DRAFT_6)) {
        boolean hasLimits = document.supports(SchemaDocument.DRAFT_2019);
        i.contains = List.of(new ArraySchema.Contained(compile(schema.get("contains"), base),
            hasLimits ? size(schema, "minContains", 1) : 1,
            hasLimits ? size(schema, "maxContains", Schema.INFINITY) : Schema.INFINITY));
      }
    });
  }

  private Schema compileObject(JsonNode schema, String base) {
    Map<String, Schema> properties = new LinkedHashMap<>();
    schema.path("properties").properties().forEach(i -> properties.put(i.getKey(), compile(i.getValue(), base)));
    Map<StringPattern, Schema> patternProperties = new LinkedHashMap<>();
    schema.path("patternProperties").properties().forEach(
        i -> patternProperties.put(StringPattern.from(i.getKey()), compile(i.getValue(), base)));
    ObjectSchema result = ObjectSchema.Spec.of(i -> {
      i.properties = properties;
      i.patternProperties = patternProperties;
      if (schema.has("additionalProperties")) i.additionalProperties = compile(schema.get("additionalProperties"), base);
      i.required = Json.strings(schema.get("required"));
      i.minProperties = size(schema, "minProperties", 0);
      i.maxProperties = size(schema, "maxProperties", Schema.INFINITY);
      i.dependencies = compileDependencies(schema, base);
    });
    if (!schema.has("propertyNames") || !document.supports(SchemaDocument.DRAFT_6)) return result;
    return result.meet(ObjectSchema.restrictNames(compile(schema.get("propertyNames"), base)));
  }

  private Map<String, Schema> compileDependencies(JsonNode schema, String base) {
    // Draft 2019-09 split dependencies into the other two.
    List<String> keywords = new ArrayList<>();
    if (!document.respectsSiblings()) keywords.add("dependencies");
    if (document.supports(SchemaDocument.DRAFT_2019)) keywords.addAll(List.of("dependentRequired", "dependentSchemas"));
    Map<String, Schema> result = new LinkedHashMap<>();
    for (String keyword : keywords) {
      for (Map.Entry<String, JsonNode> i : schema.path(keyword).properties()) {
        JsonNode dependency = i.getValue();
        if (dependency.isArray()) dependency = JsonNodeFactory.instance.objectNode().set("required", dependency);
        result.merge(i.getKey(), compile(dependency, base), Schema::meet);
      }
    }
    result.values().removeIf(Schema::isTop);
    return result;
  }
}
