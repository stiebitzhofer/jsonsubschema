package io.github.stiebitzhofer.jsonsubschema;

import static io.github.stiebitzhofer.jsonsubschema.TestData.json;
import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.junit.jupiter.api.Assertions.assertTrue;

import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.List;
import java.util.Locale;
import java.util.Objects;
import java.util.stream.IntStream;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.node.ObjectNode;
import io.github.stiebitzhofer.jsonsubschema.UnsupportedSchemaException.Kind;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;

class JsonSubschemaTest {
  private static final String DRAFT_4 = "'$schema': 'http://json-schema.org/draft-04/schema#'";
  private static final String DRAFT_7 = "'$schema': 'http://json-schema.org/draft-07/schema#'";
  private static final String DRAFT_2019 = "'$schema': 'https://json-schema.org/draft/2019-09/schema'";

  private static boolean isSubschema(String lhs, String rhs) {
    return JsonSubschema.isSubschema(json(lhs), json(rhs));
  }

  private static void assertSubschema(String lhs, String rhs) {
    assertTrue(isSubschema(lhs, rhs), () -> lhs + " <: " + rhs);
  }

  private static void assertNotSubschema(String lhs, String rhs) {
    assertFalse(isSubschema(lhs, rhs), () -> lhs + " <: " + rhs);
  }

  private static void assertEquivalent(String a, String b) {
    assertTrue(JsonSubschema.isEquivalent(json(a), json(b)), () -> a + " = " + b);
  }

  private static void assertUnsupported(Kind kind, String lhs, String rhs) {
    assertEquals(kind, assertThrows(UnsupportedSchemaException.class, () -> isSubschema(lhs, rhs), lhs + rhs).getKind());
  }

  private static void assertInvalid(String schema) {
    assertThrows(InvalidSchemaException.class, () -> isSubschema(schema, "{}"), schema);
  }

  private static List<Reason> explain(String lhs, String rhs) {
    return JsonSubschema.explainSubschema(json(lhs), json(rhs));
  }

  @Test
  void numbersAreExact() throws IOException {
    assertSubschema("{'type': 'number', 'multipleOf': 0.3}", "{'type': 'number', 'multipleOf': 0.1}");
    assertSubschema("{'enum': [0.3, 1.1, 1e-7]}", "{'type': 'number', 'multipleOf': 1e-7}");
    assertNotSubschema("{'type': 'number', 'multipleOf': 0.1}", "{'type': 'number', 'multipleOf': 0.3}");
    assertSubschema("{'enum': [-0.5]}", "{'type': 'number', 'maximum': -0.5}");
    assertEquivalent("{'type': 'number', 'multipleOf': 1}", "{'type': 'integer'}");
    // These are equal as double.
    assertNotSubschema("{'const': 9007199254740993}", "{'const': 9007199254740992}");
    assertNotSubschema("{'type': 'number', 'maximum': 0.10000000000000000001}", "{'type': 'number', 'maximum': 0.1}");
    assertSubschema("{'const': 123456789012345678901234567890}", "{'type': 'integer', 'multipleOf': 10}");
    assertEquivalent("{'const': 1.0}", "{'const': 1}");
    // By default, Jackson represents decimals as double.
    ObjectMapper mapper = new ObjectMapper();
    assertTrue(JsonSubschema.isSubschema(
        mapper.readTree("{\"type\": \"number\", \"multipleOf\": 0.3}"),
        mapper.readTree("{\"type\": \"number\", \"multipleOf\": 0.1}")));
    ObjectNode infinite = mapper.createObjectNode().put("maximum", Double.POSITIVE_INFINITY);
    assertEquals(Kind.NUMBER, assertThrows(
        UnsupportedSchemaException.class, () -> JsonSubschema.isSubschema(infinite, json("{}"))).getKind());
  }

  @Test
  void schemasAreNotModifiedAndNoResultsAreKept() {
    ObjectNode lhs = (ObjectNode) json(
        "{'type': 'object', 'properties': {'a': {'enum': [1, 'x']}}, 'required': ['a']}");
    JsonNode rhs = json("{'oneOf': [{'required': ['a']}, {'required': ['b'], 'not': {'required': ['a']}}]}");
    List<JsonNode> copies = List.of(lhs.deepCopy(), rhs.deepCopy());
    assertTrue(JsonSubschema.isSubschema(lhs, rhs));
    assertEquals(copies, List.of(lhs, rhs));
    lhs.remove("required");
    assertFalse(JsonSubschema.isSubschema(lhs, rhs));
  }

  @Test
  void booleanSchemas() {
    assertSubschema("{" + DRAFT_7 + ", 'not': true}", "{" + DRAFT_7 + "}");
    assertNotSubschema("{" + DRAFT_7 + "}", "{" + DRAFT_7 + ", 'not': true}");
  }

  @Test
  void drafts() {
    assertUnsupported(Kind.DRAFT, "{'$schema': 'https://json-schema.org/draft/2020-12/schema'}", "{}");
    assertInvalid("{'type': 'text'}");
    assertInvalid("{" + DRAFT_4 + ", 'exclusiveMinimum': 1}");
    assertInvalid("[]");
    assertUnsupported(Kind.KEYWORD, "{" + DRAFT_2019 + ", '$recursiveRef': '#'}", "{}");
    assertUnsupported(Kind.KEYWORD, "{'propertyNames': {'format': 'date'}}", "{}");
    assertSubschema("{" + DRAFT_7 + ", 'exclusiveMinimum': 1}",
        "{" + DRAFT_4 + ", 'minimum': 1, 'exclusiveMinimum': true}");
    // Unknown keywords are ignored, but only if there is a declared draft.
    assertSubschema("{" + DRAFT_4 + "}", "{" + DRAFT_4 + ", 'contains': {'type': 'null'}}");
    assertNotSubschema("{}", "{'contains': {'type': 'null'}}");
    assertUnsupported(Kind.KEYWORD, "{}", "{'prefixItems': [{'type': 'null'}]}");
  }

  @Test
  void messagesDoNotDependOnTheLocale() {
    Locale locale = Locale.getDefault();
    try {
      Locale.setDefault(Locale.GERMAN);
      String message = assertThrows(InvalidSchemaException.class, () -> isSubschema("{'required': []}", "{}"))
          .getMessage();
      assertTrue(message.startsWith("/required: must have at least 1 item"), message);
    } finally {
      Locale.setDefault(locale);
    }
  }

  private static void assertInteger(String keywords) {
    assertSubschema("{" + DRAFT_7 + ", 'type': 'integer'}", "{" + DRAFT_7 + ", " + keywords + "}");
    assertNotSubschema("{" + DRAFT_7 + ", 'type': 'string'}", "{" + DRAFT_7 + ", " + keywords + "}");
  }

  @Test
  void references() {
    assertInteger("'$ref': '#/definitions/a~1b%20c', 'definitions': {'a/b c': {'type': 'number'}}");
    assertInteger("'$id': 'https://example.com/root.json', 'allOf': [{'$ref': 'root.json#/definitions/x'}],"
        + "'definitions': {'x': {'type': 'number'}}");
    assertInteger("'$id': 'https://example.com/root.json', 'allOf': [{'$ref': 'other.json'}], 'definitions': {"
        + "'z': {'$id': 'other.json', 'allOf': [{'$ref': '#/definitions/y'}],"
        + "'definitions': {'y': {'type': 'number'}}}}");
    assertInteger("'allOf': [{'$ref': '#x'}], 'definitions': {'x': {'$id': '#x', 'type': 'number'}}");
    assertInteger("'$id': 'urn:example:root', 'allOf': [{'$ref': '#/definitions/x'}],"
        + "'definitions': {'x': {'type': 'number'}}");
    // Since Draft 2019-09, keywords next to a reference are in effect.
    String anchor = "{" + DRAFT_2019 + ", '$ref': '#x', 'maximum': 5, '$defs': {'x': {'$anchor': 'x', 'type': 'number'}}}";
    assertSubschema("{" + DRAFT_2019 + ", 'type': 'integer', 'maximum': 5}", anchor);
    assertNotSubschema("{" + DRAFT_2019 + ", 'type': 'integer'}", anchor);
    // A constant is not a reference.
    assertEquivalent("{'const': {'$ref': '#/none'}}", "{'enum': [{'$ref': '#/none'}]}");
    for (String ref : List.of("#/definitions/none", "https://example.com/none.json", "#none", "#/type")) {
      assertUnsupported(Kind.REFERENCE, "{}", "{'type': 'array', 'items': {'$ref': '" + ref + "'}}");
    }
  }

  @Test
  void pointersAreRelativeToTheClosestSchemaWithAnId() {
    String embedded = "{" + DRAFT_7 + ", '$id': 'https://example.com/root.json', 'type': 'object', 'properties': {"
        + "'x': {'$id': 'x.json', 'type': 'array', 'items': {'$ref': '#/definitions/y'},"
        + "'definitions': {'y': {'type': 'number'}}}}, 'definitions': {'y': {'type': 'string'}}}";
    String items = "{'type': 'object', 'properties': {'x': {'type': 'array', 'items': {'type': '%s'}}}}";
    assertEquivalent(embedded, items.formatted("number"));
    assertEquals("/properties/x/definitions/y/type", explain(items.formatted("string"), embedded).get(0).basePath());
  }

  @Test
  void recursion() {
    for (String i : List.of(
        "{'properties': {'a': {'$ref': '#'}}}", "{'allOf': [{'$ref': '#'}]}", "{'$ref': '#'}")) {
      assertUnsupported(Kind.RECURSIVE_REFERENCE, i, "{}");
      assertUnsupported(Kind.RECURSIVE_REFERENCE, "{}", i);
      assertThrows(UnsupportedSchemaException.class, () -> explain("{}", i));
    }
  }

  private static String contains(int min, int max, String type) {
    return "{" + DRAFT_2019 + ", 'type': 'array', 'contains': {'type': '" + type + "'}, 'minContains': " + min
        + ", 'maxContains': " + max + "}";
  }

  @Test
  void contains() {
    assertSubschema(contains(2, 3, "integer"), contains(1, 4, "integer"));
    assertNotSubschema(contains(1, 4, "integer"), contains(2, 3, "integer"));
    assertSubschema(contains(0, 2, "number"), contains(0, 2, "integer"));
    assertSubschema("{'type': 'array', 'items': {'type': 'integer'}, 'minItems': 2, 'maxItems': 3}",
        contains(2, 3, "integer"));
    assertSubschema(contains(3, 2, "integer"), "{'not': {}}");
    assertEquivalent("{" + DRAFT_2019 + ", 'enum': [[1], ['a'], [1, 2]], 'contains': {'type': 'integer'},"
        + "'maxContains': 1}", "{'const': [1]}");
  }

  @Test
  void namesOfProperties() {
    String names = "{'type': 'object', 'propertyNames': %s}";
    assertSubschema(names.formatted("{'maxLength': 254}"), names.formatted("{'maxLength': 255}"));
    assertNotSubschema(names.formatted("{'maxLength': 255}"), names.formatted("{'maxLength': 254}"));
    assertEquivalent(names.formatted("{'enum': ['a', 1]}"),
        "{'type': 'object', 'properties': {'a': {}}, 'additionalProperties': false}");
    assertEquivalent(names.formatted("{'type': 'null'}"), "{'type': 'object', 'maxProperties': 0}");
    // They remain forbidden when combined with other patterns.
    List<String> parts = List.of(names.formatted("{'maxLength': 3}"), "{'additionalProperties': {'type': 'integer'}}",
        "{'patternProperties': {'^.{4}': {'type': 'integer'}, '^b': {}}}");
    for (int i = 0; i < 3; i++) {
      assertSubschema("{'allOf': [" + parts.get(i) + "," + parts.get((i + 1) % 3) + "," + parts.get((i + 2) % 3) + "]}",
          parts.get(0));
    }
  }

  @Test
  void unevaluatedPropertiesAndItems() {
    String schema = "{" + DRAFT_2019 + ", '$ref': '#base', 'properties': {'a': {}}, 'unevaluatedProperties': false,"
        + "'anyOf': [{'properties': {'b': {'type': 'integer'}}, 'required': ['b']}, {'properties': {'c': {}}}],"
        + "'$defs': {'base': {'$anchor': 'base', 'type': 'object', 'properties': {'d': {}}}}}";
    String closed = "{" + DRAFT_2019 + ", 'type': 'object', 'additionalProperties': false, 'properties': {%s}, 'required': [%s]}";
    assertSubschema(schema, closed.formatted("'a': {}, 'b': {}, 'c': {}, 'd': {}", ""));
    assertSubschema(closed.formatted("'a': {}, 'c': {}, 'd': {}", ""), schema);
    assertSubschema(closed.formatted("'b': {'type': 'integer'}, 'd': {}", "'b'"), schema);
    assertNotSubschema(closed.formatted("'b': {}", "'b'"), schema);
    List<Reason> reasons = explain(closed.formatted("'a': {}, 'e': {}", ""), schema);
    assertEquals(1, reasons.size());
    assertEquals("/e", reasons.get(0).field());
    assertEquals("/unevaluatedProperties", reasons.get(0).basePath());
    assertEquivalent("{" + DRAFT_2019 + ", 'type': 'array', 'allOf': [{'items': [{}, {}]}, {'items': [{}]}],"
        + "'unevaluatedItems': false}", "{'type': 'array', 'maxItems': 2}");
    assertUnsupported(Kind.KEYWORD, "{}",
        "{" + DRAFT_2019 + ", 'contains': {'type': 'null'}, 'unevaluatedItems': false}");
  }

  @Test
  void unsupportedPatternsAndNegations() {
    assertUnsupported(Kind.PATTERN, "{'type': 'string'}", "{'type': 'string', 'pattern': '(?=a)'}");
    assertUnsupported(Kind.NEGATION, "{}",
        "{'not': {'type': 'object', 'additionalProperties': {'type': 'string'}, 'properties': {'a': {}}}}");
  }

  @Test
  void ignoredFormats() {
    JsonNode string = json("{'type': 'string'}");
    JsonNode email = json("{'type': 'string', 'format': 'email'}");
    Options ignoreFormat = new Options(true);
    assertSubschema(email.toString(), "{'type': 'string', 'format': 'idn-email'}");
    assertFalse(JsonSubschema.isSubschema(string, email));
    assertFalse(JsonSubschema.isEquivalent(string, email));
    assertTrue(JsonSubschema.isSubschema(string, email, ignoreFormat));
    assertTrue(JsonSubschema.isEquivalent(string, email, ignoreFormat));
    assertEquals(List.of(), JsonSubschema.explainSubschema(string, email, ignoreFormat));
  }

  @Test
  void valuesOfFormats() {
    // The result is null if it is unknown, for example because validators disagree.
    JsonNode expected = json("""
        [['date', '2032-02-29', true], ['date', '2031-02-29', false], ['date', '2100-02-29', false],
         ['date', '2000-02-29', true], ['date', '0000-01-01', null], ['date', '2031-13-01', false],
         ['date', '2031-01-00', false], ['time', '12:00:00Z', true], ['time', '12:00:60Z', null],
         ['date-time', '2031-01-01T12:00:00+01:00', true], ['date-time', '2031-01-01 12:00:00Z', null],
         ['date-time', '2031-01-01', false], ['duration', 'P1D', true], ['duration', 'P1Y1D', null],
         ['duration', 'P', false], ['duration', '1D', false], ['email', 'a@b.co', true], ['email', 'a', false],
         ['email', 'a b@c', null], ['hostname', 'a.b', true], ['hostname', '', false], ['ipv4', '1.2.3.4', true],
         ['ipv4', '1.2.3.256', false], ['ipv4', '1.2.3.04', null], ['ipv6', '::', true], ['ipv6', '::1', true],
         ['ipv6', '1:2:3:4:5:6:7:8', true], ['ipv6', '1:2:3:4:5:6:1.2.3.4', true], ['ipv6', '::ffff:1.2.3.4', true],
         ['ipv6', '1::2::3', false], ['ipv6', '1:2:3', false], ['ipv6', ':1:2:3:4:5:6:7', false],
         ['ipv6', '1:2:3:4:5:6:7::8:9', false], ['ipv6', '12345::', false], ['ipv6', '1.2.3.4', false],
         ['ipv6', ':::', false], ['ipv6', '::1.2.3', false], ['ipv6', '::1%eth0', null],
         ['uuid', '123e4567-e89b-12d3-a456-426614174000', true], ['uri', 'https://example.com/a?b#c', true],
         ['uri', '/a', false], ['uri', 'mailto:a', null], ['uri-reference', '/a', true],
         ['iri', 'https://é.com', null], ['json-pointer', '/a~1b', true], ['json-pointer', 'a', false],
         ['regex', '(', null]]""");
    for (JsonNode i : expected) {
      Boolean result = i.get(2).isNull() ? null : (Boolean) i.get(2).booleanValue();
      assertEquals(result, Formats.hasFormat(i.get(1).textValue(), i.get(0).textValue()), i::toString);
    }
  }

  @Test
  void reasons() {
    assertEquals(List.of(new Reason("/size", "/properties/size", "/properties/size/minimum", "minimum",
        "The lower limit must be at least as strict as minimum 5, but minimum is 0.", List.of())),
        explain("{'type': 'object', 'properties': {'size': {'type': 'integer', 'minimum': 0}}}",
            "{'type': 'object', 'properties': {'size': {'minimum': 5}}}"));
    assertEquals("/anyOf/0/type", explain("{'enum': ['a', 1]}", "{'anyOf': [{'type': 'string'}, {'type': 'null'}]}")
        .get(0).causes().get(0).basePath());
    // What cannot be decided is only an error if there is nothing else to report.
    String unsupported = "'not': {'type': 'object', 'additionalProperties': {'type': 'string'}, 'properties': {'a': {}}}";
    assertEquals("type", explain("{}", "{" + unsupported + ", 'type': 'string'}").get(0).rule());
    assertThrows(UnsupportedSchemaException.class, () -> explain("{}", "{" + unsupported + "}"));
  }

  @Test
  void severalThreads() {
    JsonNode pairs = TestData.load(TestData.CONFORMANCE.resolve("pairs.json"));
    // Each thread compares the same pairs, so that they often need the same patterns at the same time.
    List<Integer> wrong = IntStream.range(0, 8 * 400).parallel().map(i -> i / 8 * 5).filter(i -> {
      JsonNode pair = pairs.get(i);
      Object result;
      try {
        result = JsonSubschema.isSubschema(pair.get("lhs"), pair.get("rhs"));
      } catch (UnsupportedSchemaException e) {
        result = "unsupported";
      }
      return !Objects.equals(result.toString(), pair.get("isSubschema").asText());
    }).boxed().toList();
    assertEquals(List.of(), wrong);
  }

  @Test
  void commandLine(@TempDir Path directory) throws IOException {
    for (String type : List.of("integer", "number", "broken")) {
      Files.writeString(directory.resolve(type), "{\"type\": \"" + type + "\"}");
    }
    String integer = directory.resolve("integer").toString();
    String number = directory.resolve("number").toString();
    assertEquals("LHS <: RHS true", Main.run(List.of(integer, number)));
    assertEquals("LHS <: RHS false", Main.run(List.of(number, integer)));
    assertEquals("LHS <: RHS true", Main.run(List.of("--explain", integer, number)));
    String explained = Main.run(List.of(number, integer, "--explain"));
    assertTrue(explained.startsWith("LHS <: RHS false\n["), explained);
    JsonNode reason = json(explained.substring(explained.indexOf('['))).get(0);
    assertEquals("type", reason.get("rule").textValue());
    assertFalse(reason.has("causes"));
    assertTrue(Main.run(List.of("--help")).startsWith("Usage"));
    assertThrows(IllegalArgumentException.class, () -> Main.run(List.of(integer)));
    assertThrows(IllegalArgumentException.class, () -> Main.run(List.of("--other", integer, number)));
    assertThrows(InvalidSchemaException.class,
        () -> Main.run(List.of(integer, directory.resolve("broken").toString())));
  }
}
