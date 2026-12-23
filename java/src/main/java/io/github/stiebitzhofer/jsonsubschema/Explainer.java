package io.github.stiebitzhofer.jsonsubschema;

import java.util.ArrayList;
import java.util.HashMap;
import java.util.IdentityHashMap;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.function.Supplier;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.node.JsonNodeFactory;
import com.fasterxml.jackson.databind.node.ObjectNode;

import io.github.stiebitzhofer.jsonsubschema.SchemaDocument.Located;

/**
 * Explains why a schema is not a subschema of another one.
 *
 * <p>A schema is a conjunction of its keywords. Hence, we find the reasons by checking each keyword of the right-hand
 * side on its own, and by descending into properties, items, etc. of those that are not satisfied. Every reason thus
 * relies on the actual subtype check.
 */
final class Explainer {
  static final List<String> LOWER = List.of("minimum", "exclusiveMinimum");
  static final List<String> UPPER = List.of("maximum", "exclusiveMaximum");
  /** Keywords that only have a meaning together with others. */
  private static final Map<String, List<String>> GROUPS = Map.of(
      "minimum", LOWER,
      "maximum", UPPER,
      "items", List.of("items", "additionalItems"),
      "additionalProperties", List.of("properties", "patternProperties", "additionalProperties"),
      "if", List.of("if", "then", "else"),
      "contains", List.of("contains", "minContains", "maxContains"));
  private static final Map<String, String> DEPENDENT = Map.of(
      "additionalItems", "items", "then", "if", "else", "if", "minContains", "contains", "maxContains", "contains");
  private static final Set<String> IGNORED = Set.of("$schema", "$id", "$defs", "definitions", "$comment", "title",
      "description", "examples", "default", "allOf");
  /** What the schema false is equivalent to. It has no keyword to refer to. */
  static final JsonNode FALSE = object("not", JsonNodeFactory.instance.objectNode());

  /** The schemas on the left-hand side that contribute to a value, and the pointer to the closest one. */
  record Location(List<Located> nodes, String pointer) {
    static Location of(List<Located> nodes, String pointer) {
      return new Location(nodes, nodes.isEmpty() ? pointer : nodes.get(0).pointer());
    }

    /** The first one of the keywords that is present, or null. */
    Map.Entry<String, JsonNode> find(List<String> keywords) {
      for (String keyword : keywords) {
        for (Located node : nodes) {
          if (node.schema().has(keyword)) return Map.entry(keyword, node.schema().get(keyword));
        }
      }
      return null;
    }
  }

  private final SchemaCompiler lhs;
  final SchemaCompiler rhs;
  private final Map<JsonNode, Map<String, Schema>> prepared = new IdentityHashMap<>();
  private UnsupportedSchemaException unsupported;

  Explainer(SchemaCompiler lhs, SchemaCompiler rhs) {
    this.lhs = lhs;
    this.rhs = rhs;
  }

  static ObjectNode object(String key, JsonNode value) {
    ObjectNode result = JsonNodeFactory.instance.objectNode();
    result.set(key, value);
    return result;
  }

  List<Reason> explain() {
    Schema schema = lhs.compile(lhs.document.root);
    List<Located> nodes = new ArrayList<>();
    for (Located part : partsOf(lhs.document)) addContributions(part, nodes);
    Location location = Location.of(nodes, "");
    Set<Reason> reasons = new LinkedHashSet<>();
    for (Located part : partsOf(rhs.document)) reasons.addAll(compare(schema, location, part, ""));
    // Nothing may be certainly wrong, although we do not know.
    if (reasons.isEmpty() && unsupported != null) throw unsupported;
    return List.copyOf(reasons);
  }

  // Schemas and their locations

  /** The parts of a document's root. Keywords next to a reference come first. */
  private static List<Located> partsOf(SchemaDocument document) {
    Located root = document.root;
    if (root.ref() == null) return List.of(root);
    Located reference = new Located(object("$ref", root.schema().get("$ref")), root.pointer(), root.base());
    return document.respectsSiblings() ? List.of(root.siblings(), reference) : List.of(reference);
  }

  /** Resolve references, and split allOf. */
  private static List<Located> conjuncts(SchemaDocument document, Located located) {
    List<Located> result = new ArrayList<>();
    addConjuncts(document, located, new ArrayList<>(), result);
    return result;
  }

  private static void addConjuncts(
      SchemaDocument document, Located located, List<JsonNode> active, List<Located> result) {
    JsonNode schema = located.schema();
    if (!schema.isObject()) {
      if (!schema.booleanValue()) result.add(new Located(FALSE, located.pointer(), located.base()));
    } else if (located.ref() != null) {
      Located target = document.dereference(located.ref(), located.base());
      if (active.stream().anyMatch(i -> i == target.schema())) {
        throw UnsupportedSchemaException.recursiveReference(located.ref());
      }
      active.add(target.schema());
      addConjuncts(document, target, active, result);
      active.remove(active.size() - 1);
      if (document.respectsSiblings() && schema.size() > 1) {
        addConjuncts(document, located.siblings(), active, result);
      }
    } else {
      result.add(located);
      for (int i = 0; i < schema.path("allOf").size(); i++) {
        addConjuncts(document, document.child(located, "allOf", i), active, result);
      }
    }
  }

  private void addContributions(Located located, List<Located> result) {
    SchemaDocument document = lhs.document;
    for (Located node : conjuncts(document, located)) {
      result.add(node);
      for (String key : List.of("anyOf", "oneOf")) {
        for (int i = 0; i < node.schema().path(key).size(); i++) {
          addContributions(document.child(node, key, i), result);
        }
      }
      for (String key : List.of("then", "else")) {
        if (node.schema().has(key) && node.schema().has("if")) addContributions(document.child(node, key), result);
      }
    }
  }

  Location atProperty(Location location, String name) {
    List<Located> nodes = new ArrayList<>();
    for (Located node : location.nodes) {
      if (node.schema().path("properties").has(name)) {
        addContributions(lhs.document.child(node, "properties", name), nodes);
      }
    }
    return Location.of(nodes, location.pointer);
  }

  Location atItem(Location location, int index) {
    List<Located> nodes = new ArrayList<>();
    for (Located node : location.nodes) {
      JsonNode items = node.schema().path("items");
      if (items.has(index)) addContributions(lhs.document.child(node, "items", index), nodes);
      else {
        String keyword = items.isArray() ? "additionalItems" : "items";
        if (node.schema().has(keyword)) addContributions(lhs.document.child(node, keyword), nodes);
      }
    }
    return Location.of(nodes, location.pointer);
  }

  // Checks

  /** Whether the left-hand side is a subtype, or null if we do not know. */
  Boolean check(Schema schema, Supplier<Schema> other) {
    try {
      return schema.isSubtype(other.get());
    } catch (UnsupportedSchemaException e) {
      if (e.getKind() == UnsupportedSchemaException.Kind.RECURSIVE_REFERENCE) throw e;
      unsupported = e;
      return null;
    }
  }

  /** Likewise for keywords of a node. They are only prepared once for each key. */
  Boolean checkGroup(Schema schema, Located node, String key, JsonNode group) {
    return check(schema, () -> {
      Map<String, Schema> known = prepared.computeIfAbsent(node.schema(), i -> new HashMap<>());
      Schema result = known.get(key);
      if (result == null) {
        result = rhs.compile(new Located(group, "", node.base()));
        known.put(key, result);
      }
      return result;
    });
  }

  List<Reason> compare(Schema schema, Location location, Located located, String field) {
    List<Reason> reasons = new ArrayList<>();
    if (schema.isBot() || Boolean.TRUE.equals(check(schema, () -> rhs.compile(located)))) return reasons;
    for (Located node : conjuncts(rhs.document, located)) {
      node.schema().fieldNames().forEachRemaining(keyword -> {
        String main = DEPENDENT.get(keyword);
        if (IGNORED.contains(keyword) || (main != null && node.schema().has(main))) return;
        if (Boolean.FALSE.equals(checkKeyword(schema, node, keyword))) {
          reasons.addAll(new KeywordExplainer(this, schema, location, node, field, keyword).explain());
        }
      });
    }
    return reasons;
  }

  private Boolean checkKeyword(Schema schema, Located node, String keyword) {
    if (SchemaCompiler.UNEVALUATED.contains(keyword)) {
      return rhs.document.supports(SchemaDocument.DRAFT_2019)
          ? check(schema, () -> rhs.compileUnevaluated(node, keyword)) : Boolean.TRUE;
    }
    ObjectNode group = JsonNodeFactory.instance.objectNode();
    for (String i : GROUPS.getOrDefault(keyword, List.of(keyword))) {
      // For additionalProperties, only the names matter, not the values.
      if (keyword.equals("additionalProperties") && !i.equals(keyword)) group.set(i, withoutValues(node, i));
      else if (node.schema().has(i)) group.set(i, node.schema().get(i));
    }
    return checkGroup(schema, node, keyword, group);
  }

  static ObjectNode withoutValues(Located node, String keyword) {
    ObjectNode result = JsonNodeFactory.instance.objectNode();
    node.schema().path(keyword).fieldNames().forEachRemaining(result::putObject);
    return result;
  }
}
