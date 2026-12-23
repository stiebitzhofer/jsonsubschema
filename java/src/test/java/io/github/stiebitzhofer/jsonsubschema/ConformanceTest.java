package io.github.stiebitzhofer.jsonsubschema;

import static org.junit.jupiter.api.Assertions.assertAll;
import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.junit.jupiter.api.Assertions.assertTrue;

import java.nio.file.Path;
import java.util.List;
import java.util.Map;
import java.util.stream.Collectors;
import java.util.stream.StreamSupport;

import com.fasterxml.jackson.databind.JsonNode;
import com.networknt.schema.SchemaRegistry;
import com.networknt.schema.SpecificationVersion;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.function.Executable;

/** Runs the test data that is shared by all implementations. */
class ConformanceTest {
  private static final Path COFFEE = TestData.CONFORMANCE.resolve("coffee");
  private static final Map<String, JsonNode> SCHEMAS = TestData.loadAll(COFFEE.resolve("schemas"));
  private static final JsonNode ASSERTIONS = TestData.load(COFFEE.resolve("chain.json")).get("assertions");

  private static JsonNode schema(JsonNode assertion, String side) {
    return SCHEMAS.get(assertion.get(side).textValue());
  }

  @Test
  void coffeeAssertions() {
    assertTrue(ASSERTIONS.size() > 0);
    for (JsonNode i : ASSERTIONS) {
      assertEquals(i.get("isSubschema").booleanValue(),
          JsonSubschema.isSubschema(schema(i, "lhs"), schema(i, "rhs")), i::toString);
    }
  }

  @Test
  void coffeeReasons() {
    for (JsonNode i : ASSERTIONS) {
      List<Reason> actual = JsonSubschema.explainSubschema(schema(i, "lhs"), schema(i, "rhs"));
      assertEquals(i.get("isSubschema").booleanValue(), actual.isEmpty(), i::toString);
      if (!i.has("reasons")) continue;
      List<List<String>> expected = StreamSupport.stream(i.get("reasons").spliterator(), false)
          .map(j -> List.of(j.get("field").textValue(), j.get("path").textValue(), j.get("basePath").textValue(),
              j.get("rule").textValue())).toList();
      assertEquals(expected,
          actual.stream().map(j -> List.of(j.field(), j.path(), j.basePath(), j.rule())).toList(), i::toString);
    }
  }

  @Test
  void coffeeSchemasAreEquivalentToThemselves() {
    SCHEMAS.forEach((name, schema) -> assertTrue(JsonSubschema.isEquivalent(schema, schema.deepCopy()), name));
  }

  @Test
  void coffeeDocumentsAgreeWithAllPairs() {
    SchemaRegistry registry = SchemaRegistry.withDefaultDialect(SpecificationVersion.DRAFT_2019_09);
    Map<String, JsonNode> documents = TestData.loadAll(COFFEE.resolve("documents"));
    Map<String, List<String>> valid = SCHEMAS.keySet().stream().collect(Collectors.toMap(i -> i, i ->
        documents.keySet().stream().filter(j -> registry.getSchema(SCHEMAS.get(i)).validate(documents.get(j),
            context -> context.executionConfig(config -> config.formatAssertionsEnabled(true))).isEmpty()).toList()));
    int count = 0;
    for (String lhs : SCHEMAS.keySet()) {
      for (String rhs : SCHEMAS.keySet()) {
        if (valid.get(rhs).containsAll(valid.get(lhs))) continue;
        count++;
        assertEquals(false, JsonSubschema.isSubschema(SCHEMAS.get(lhs), SCHEMAS.get(rhs)), lhs + " <: " + rhs);
      }
    }
    assertTrue(count > 0);
  }

  @Test
  void pairs() {
    List<Executable> checks = StreamSupport.stream(
        TestData.load(TestData.CONFORMANCE.resolve("pairs.json")).spliterator(), true).map(i -> (Executable) () -> {
          JsonNode expected = i.get("isSubschema");
          Executable check = () -> JsonSubschema.isSubschema(i.get("lhs"), i.get("rhs"));
          if (expected.isTextual()) assertThrows(UnsupportedSchemaException.class, check, i::toString);
          else {
            assertEquals(expected.booleanValue(),
                JsonSubschema.isSubschema(i.get("lhs"), i.get("rhs")), i::toString);
          }
        }).toList();
    assertTrue(checks.size() > 1000);
    assertAll(checks);
  }
}
