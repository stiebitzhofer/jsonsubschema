package io.github.stiebitzhofer.jsonsubschema;

import java.util.ArrayList;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.stream.Collectors;
import java.util.stream.Stream;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.node.BooleanNode;
import com.fasterxml.jackson.databind.node.IntNode;
import com.fasterxml.jackson.databind.node.JsonNodeFactory;
import com.fasterxml.jackson.databind.node.ObjectNode;
import com.fasterxml.jackson.databind.node.TextNode;

import io.github.stiebitzhofer.jsonsubschema.Explainer.Location;
import io.github.stiebitzhofer.jsonsubschema.SchemaDocument.Located;

/** Explains why a keyword of the right-hand side is not satisfied. */
final class KeywordExplainer {
  private final Explainer explainer;
  private final Schema lhs;
  private final Location location;
  private final Located node;
  private final String field;
  private final String rule;
  private final JsonNode value;

  KeywordExplainer(Explainer explainer, Schema lhs, Location location, Located node, String field, String rule) {
    this.explainer = explainer;
    this.lhs = lhs;
    this.location = location;
    this.node = node;
    this.field = field;
    this.rule = rule;
    this.value = node.schema().path(rule);
  }

  List<Reason> explain() {
    List<Reason> reasons = Schema.tryTo(this::explainRule);
    return reasons == null || reasons.isEmpty() ? List.of(reason(describe())) : reasons;
  }

  private List<Reason> explainRule() {
    return switch (rule) {
      case "required" -> explainRequired();
      case "properties" -> explainProperties();
      case "additionalProperties" -> explainAdditionalProperties();
      case "unevaluatedProperties" -> explainUnevaluatedProperties();
      case "unevaluatedItems" -> List.of(reason(describeOthers("items")));
      case "propertyNames" -> explainPropertyNames();
      case "patternProperties" -> explainPatternProperties();
      case "dependencies", "dependentRequired", "dependentSchemas" -> explainDependencies();
      case "items" -> explainItems();
      case "contains" -> explainContains();
      case "anyOf" -> explainAnyOf();
      case "oneOf" -> explainOneOf();
      case "if" -> explainIf();
      default -> List.of();
    };
  }

  private Reason reason(String message, String... keys) {
    return reasonAt(field, location.pointer(), message, keys);
  }

  private Reason reasonAt(String affected, String path, String message, String... keys) {
    if (node.schema() == Explainer.FALSE) {
      return new Reason(affected, path, node.pointer(), "false", message, List.of());
    }
    String basePath = Json.join(Json.join(node.pointer(), rule), (Object[]) keys);
    return new Reason(affected, path, basePath, rule, message, List.of());
  }

  /** A reason for another keyword of the same schema. */
  private Reason reasonFor(String affected, String message, Object... keys) {
    return new Reason(affected, location.pointer(), Json.join(node.pointer(), keys), keys[0].toString(), message,
        List.of());
  }

  private Schema prepare(JsonNode schema) {
    return explainer.rhs.compile(new Located(schema, "", node.base()));
  }

  private boolean isUnsatisfied(Schema schema, ObjectNode keywords) {
    return Boolean.FALSE.equals(explainer.check(schema, () -> prepare(keywords)));
  }

  private Located child(Object... keys) {
    return explainer.rhs.document.child(node, keys);
  }

  private List<ObjectSchema> objects() {
    if (lhs.isTop()) return List.of(ObjectSchema.ALL.get());
    return lhs.alternatives().stream().filter(ObjectSchema.class::isInstance).map(ObjectSchema.class::cast).toList();
  }

  private List<ArraySchema> arrays() {
    if (lhs.isTop()) return List.of(ArraySchema.ALL.get());
    return lhs.alternatives().stream().filter(ArraySchema.class::isInstance).map(ArraySchema.class::cast).toList();
  }

  // Simple keywords

  private String describe() {
    if (Explainer.LOWER.contains(rule)) return describeLimit("lower", Explainer.LOWER);
    if (Explainer.UPPER.contains(rule)) return describeLimit("upper", Explainer.UPPER);
    if (rule.equals("enum") || rule.equals("const")) return describeValues();
    Map.Entry<String, JsonNode> found = location.find(List.of(rule));
    if (rule.equals("type")) {
      String types = value.isArray() ? String.join(" or ", Json.strings(value)) : value.textValue();
      return "The type must be " + types + (found == null ? ", but other types are allowed."
          : ", but is " + Json.show(found.getValue()) + ".");
    }
    if (rule.equals("not") && (Json.isEmptyObject(value) || value.booleanValue())) return "No value is allowed here.";
    if (found == null) return rule + " " + Json.show(value) + " is not guaranteed.";
    if (Json.isEqual(found.getValue(), value)) return rule + " " + Json.show(value) + " is not guaranteed in all cases.";
    return rule + " must be at least as strict as " + Json.show(value) + ", but is " + Json.show(found.getValue()) + ".";
  }

  private String describeLimit(String name, List<String> keywords) {
    Map.Entry<String, JsonNode> found = location.find(keywords);
    boolean isExclusive = node.schema().path(keywords.get(1)).booleanValue();
    return "The " + name + " limit must be at least as strict as " + rule + " " + Json.show(value)
        + (isExclusive ? " (exclusive)" : "") + ", but " + (found == null ? "there is no " + name + " limit"
            : found.getKey() + " is " + Json.show(found.getValue())) + ".";
  }

  private String describeValues() {
    List<JsonNode> allowed = rule.equals("enum") ? Json.items(value) : List.of(value);
    Map.Entry<String, JsonNode> found = location.find(List.of("const", "enum"));
    if (found != null) {
      List<JsonNode> actual = found.getKey().equals("enum") ? Json.items(found.getValue()) : List.of(found.getValue());
      List<JsonNode> wrong = actual.stream()
          .filter(i -> allowed.stream().noneMatch(j -> Json.isEqual(i, j))).toList();
      if (!wrong.isEmpty()) return "Not allowed: " + Json.showAll(wrong) + ". Allowed: " + Json.showAll(allowed) + ".";
    }
    return "Other values than these must not be allowed: " + Json.showAll(allowed) + ".";
  }

  private String describeOthers(String name) {
    return isFalse(value) ? "Other " + name + " must not be allowed."
        : "Other " + name + " have to be restricted or forbidden.";
  }

  private static boolean isFalse(JsonNode schema) {
    return schema.isBoolean() && !schema.booleanValue();
  }

  // Objects

  private static ObjectNode requiring(String name) {
    return Explainer.object("required", JsonNodeFactory.instance.arrayNode().add(name));
  }

  private List<Reason> explainRequired() {
    List<Reason> reasons = new ArrayList<>();
    for (String name : Json.strings(value)) {
      if (!isUnsatisfied(lhs, requiring(name))) continue;
      reasons.add(reasonAt(Json.join(field, name), location.pointer(),
          "The field " + Json.show(name) + " must be required."));
    }
    return reasons;
  }

  private Schema valueOf(String name) {
    return Schema.anyOf(objects().stream().map(i -> i.schemaFor(name)).toList());
  }

  private List<Reason> compareProperty(String name, String... keys) {
    Object[] path = Stream.concat(Stream.of(rule), Stream.of(keys)).toArray();
    return explainer.compare(
        valueOf(name), explainer.atProperty(location, name), child(path), Json.join(field, name));
  }

  /** The properties that the left-hand side mentions. */
  private List<String> knownNames() {
    Set<String> names = new LinkedHashSet<>();
    for (Located i : location.nodes()) i.schema().path("properties").fieldNames().forEachRemaining(names::add);
    for (ObjectSchema i : objects()) names.addAll(i.properties.keySet());
    return names.stream().filter(i -> !valueOf(i).isBot()).toList();
  }

  private List<Reason> explainProperties() {
    List<Reason> reasons = new ArrayList<>();
    List<String> unrestricted = new ArrayList<>();
    List<String> mentioned = knownNames();
    for (Map.Entry<String, JsonNode> i : value.properties()) {
      String name = i.getKey();
      if (!isUnsatisfied(lhs, Explainer.object("properties", Explainer.object(name, i.getValue())))) continue;
      if (mentioned.contains(name)) reasons.addAll(compareProperty(name, name));
      else unrestricted.add(name);
    }
    if (unrestricted.isEmpty()) return reasons;
    if (!isFalse(node.schema().path("additionalProperties"))) {
      reasons.add(reason("These fields have to be restricted or forbidden: "
          + unrestricted.stream().map(Json::show).collect(Collectors.joining(", ")) + "."));
    } else if (reasons.isEmpty()) {
      // This is about closing the object, so report it there.
      return new KeywordExplainer(explainer, lhs, location, node, field, "additionalProperties").explain();
    }
    return reasons;
  }

  /** Explain a keyword that applies to the given names, and possibly to other ones. The keys lead to the schema for
   *  them. */
  private List<Reason> explainNames(List<String> names, JsonNode schema, String... keys) {
    List<Reason> reasons = new ArrayList<>();
    for (String name : names) {
      if (isFalse(schema) || schema.equals(Explainer.FALSE)) {
        reasons.add(reasonAt(Json.join(field, name), explainer.atProperty(location, name).pointer(),
            "The field " + Json.show(name) + " is not allowed.", keys));
      } else {
        reasons.addAll(compareProperty(name, keys));
      }
    }
    return reasons;
  }

  /** The left-hand side without the given properties. */
  private Schema without(List<String> names) {
    Map<String, Schema> forbidden = names.stream().collect(Collectors.toMap(i -> i, i -> Schema.BOT));
    ObjectSchema others = ObjectSchema.Spec.of(i -> i.properties = forbidden);
    return Schema.anyOf(objects().stream().map(i -> i.meet(others)).toList());
  }

  private static boolean matches(String pattern, String name) {
    return StringPattern.from(pattern).test(name);
  }

  private List<Reason> explainAdditionalProperties() {
    ObjectNode group = JsonNodeFactory.instance.objectNode();
    ObjectNode properties = Explainer.withoutValues(node, "properties");
    ObjectNode patternProperties = Explainer.withoutValues(node, "patternProperties");
    group.set("properties", properties);
    group.set("patternProperties", patternProperties);
    group.set(rule, value);
    List<String> names = knownNames().stream().filter(i -> !properties.has(i)
        && patternProperties.properties().stream().noneMatch(j -> matches(j.getKey(), i))).toList();
    List<Reason> reasons = explainNames(names, value);
    if (isUnsatisfied(without(names), group)) reasons.add(reason(describeOthers("fields")));
    return reasons;
  }

  private List<Reason> explainUnevaluatedProperties() {
    // If only some of the cases evaluate a field, we cannot tell more.
    List<UnevaluatedCase> cases = explainer.rhs.casesNextTo(node, rule);
    List<String> names = knownNames().stream().filter(name -> cases.stream().map(UnevaluatedCase::evaluated).allMatch(
        i -> i != null && !i.names().contains(name) && i.patterns().stream().noneMatch(j -> matches(j, name))))
        .toList();
    List<Reason> reasons = explainNames(names, value);
    if (Boolean.FALSE.equals(explainer.check(without(names), () -> explainer.rhs.compileUnevaluated(node, rule)))) {
      reasons.add(reason(describeOthers("fields")));
    }
    return reasons;
  }

  private List<Reason> explainPropertyNames() {
    Schema allowed = explainer.rhs.compile(child(rule));
    List<String> names = knownNames().stream()
        .filter(i -> !Boolean.TRUE.equals(allowed.accepts(TextNode.valueOf(i)))).toList();
    List<Reason> reasons = explainNames(names, BooleanNode.FALSE);
    if (isUnsatisfied(without(names), Explainer.object(rule, value))) {
      reasons.add(reason("Fields whose names do not comply must not be allowed: " + Json.show(value) + "."));
    }
    return reasons;
  }

  private List<Reason> explainPatternProperties() {
    List<Reason> reasons = new ArrayList<>();
    for (Map.Entry<String, JsonNode> i : value.properties()) {
      String pattern = i.getKey();
      List<String> names = knownNames().stream().filter(j -> matches(pattern, j)).toList();
      reasons.addAll(explainNames(names, i.getValue(), pattern));
      if (isUnsatisfied(without(names), Explainer.object(rule, Explainer.object(pattern, i.getValue())))) {
        reasons.add(reason("Fields whose names match these patterns have to be restricted or forbidden: "
            + Json.show(pattern) + "."));
      }
    }
    return reasons;
  }

  private List<Reason> explainDependencies() {
    List<Reason> reasons = new ArrayList<>();
    for (Map.Entry<String, JsonNode> i : value.properties()) {
      String name = i.getKey();
      Schema relevant = lhs.meet(prepare(requiring(name)));
      if (!i.getValue().isArray()) {
        reasons.addAll(explainer.compare(relevant, location, child(rule, name), field));
        continue;
      }
      for (String required : Json.strings(i.getValue())) {
        if (!isUnsatisfied(relevant, requiring(required))) continue;
        reasons.add(reasonAt(Json.join(field, required), location.pointer(),
            "The field " + Json.show(required) + " must be required if there is " + Json.show(name) + ".", name));
      }
    }
    return reasons;
  }

  // Arrays

  private List<Reason> explainItems() {
    List<ArraySchema> arrays = arrays();
    int count = Math.max(value.isArray() ? value.size() : 0,
        arrays.stream().mapToInt(i -> i.firstItems.size()).max().orElse(0));
    List<Reason> reasons = new ArrayList<>();
    for (int i = 0; i <= count; i++) {
      int index = i;
      Schema items = Schema.anyOf(arrays.stream().filter(j -> j.maxItems > index).map(j -> j.itemAt(index)).toList());
      Object[] keys = value.has(index) ? new Object[] {rule, index}
          : new Object[] {value.isArray() ? "additionalItems" : rule};
      if (items.isBot() || !node.schema().has((String) keys[0])) continue;
      Located schema = child(keys);
      Location actual = explainer.atItem(location, index);
      String affected = Json.join(field, index == count ? "*" : index);
      if (isFalse(schema.schema())) {
        reasons.add(reasonFor(affected, "Further items are not allowed.", keys));
      } else if (!actual.nodes().isEmpty()) {
        reasons.addAll(explainer.compare(items, actual, schema, affected));
      } else if (Boolean.FALSE.equals(explainer.check(items, () -> explainer.rhs.compile(schema)))) {
        reasons.add(reasonFor(affected, index == count ? "Further items have to be restricted or forbidden."
            : "The item has to be restricted.", keys));
      }
    }
    return reasons;
  }

  private List<Reason> explainContains() {
    List<Reason> reasons = new ArrayList<>();
    for (String limit : List.of("minContains", "maxContains")) {
      boolean isMin = limit.equals("minContains");
      boolean isDeclared =
          explainer.rhs.document.supports(SchemaDocument.DRAFT_2019) && node.schema().has(limit);
      if (!isDeclared && !isMin) continue;
      JsonNode number = isDeclared ? node.schema().get(limit) : IntNode.valueOf(1);
      ObjectNode group = Explainer.object(rule, value).put("minContains", 0);
      group.set(limit, number);
      if (!isUnsatisfied(lhs, group)) continue;
      reasons.add(reasonFor(field, "At " + (isMin ? "least " : "most ") + Json.show(number)
          + " of the items must comply with " + Json.show(value) + ".", node.schema().has(limit) ? limit : rule));
    }
    return reasons;
  }

  // Combinations

  private List<Reason> explainAnyOf() {
    // Only consider the cases that are not covered.
    List<Schema> cases = lhs.isTop() ? Schema.allTypes() : lhs.alternatives();
    Schema uncovered = Schema.anyOf(cases.stream().filter(i -> Boolean.FALSE.equals(
        explainer.checkGroup(i, node, "alternatives", Explainer.object("anyOf", value)))).toList());
    if (uncovered.isBot()) return List.of();
    List<Reason> causes = List.of();
    for (int i = 0; i < value.size(); i++) {
      List<Reason> reasons = explainer.compare(uncovered, location, child(rule, i), field);
      if (!reasons.isEmpty() && (causes.isEmpty() || reasons.size() < causes.size())) causes = reasons;
    }
    Reason reason = reason("Not all values comply with one of the alternatives.");
    return List.of(new Reason(
        reason.field(), reason.path(), reason.basePath(), reason.rule(), reason.message(), List.copyOf(causes)));
  }

  private List<Reason> explainOneOf() {
    List<Reason> reasons = explainAnyOf();
    return !reasons.isEmpty() ? reasons
        : List.of(reason("Some values may comply with more than one of the alternatives."));
  }

  private List<Reason> explainIf() {
    Schema condition = explainer.rhs.compile(child(rule));
    List<Reason> reasons = new ArrayList<>();
    if (node.schema().has("then")) {
      reasons.addAll(explainer.compare(lhs.meet(condition), location, child("then"), field));
    }
    if (node.schema().has("else")) {
      reasons.addAll(explainer.compare(Schema.subtract(lhs, condition), location, child("else"), field));
    }
    return reasons;
  }
}
