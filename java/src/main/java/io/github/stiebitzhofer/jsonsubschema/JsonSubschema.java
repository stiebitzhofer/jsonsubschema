package io.github.stiebitzhofer.jsonsubschema;

import java.util.List;

import com.fasterxml.jackson.databind.JsonNode;

/**
 * Checks whether one JSON schema is a subschema of another one.
 *
 * <p>Schemas can be of any draft up to 2019-09. All methods throw an {@link InvalidSchemaException} if a schema is not
 * valid according to its draft, and an {@link UnsupportedSchemaException} if it contains something that we cannot
 * reason about. They can be used by several threads at the same time.
 */
public final class JsonSubschema {
  private JsonSubschema() {}

  private static SchemaCompiler prepare(JsonNode schema, Options options) {
    return new SchemaCompiler(new SchemaDocument(schema), options);
  }

  private static Schema canonical(JsonNode schema, Options options) {
    SchemaCompiler compiler = prepare(schema, options);
    return compiler.compile(compiler.document.root);
  }

  /** Like {@link #isSubschema(JsonNode, JsonNode, Options)} with the default options. */
  public static boolean isSubschema(JsonNode lhs, JsonNode rhs) {
    return isSubschema(lhs, rhs, Options.DEFAULT);
  }

  /**
   * Whether each document that complies with the first schema also complies with the second one. If we cannot decide
   * this, the result is false, or there is an {@link UnsupportedSchemaException}.
   */
  public static boolean isSubschema(JsonNode lhs, JsonNode rhs, Options options) {
    return Schema.withMemo(() -> canonical(lhs, options).isSubtype(canonical(rhs, options)));
  }

  /** Like {@link #isEquivalent(JsonNode, JsonNode, Options)} with the default options. */
  public static boolean isEquivalent(JsonNode lhs, JsonNode rhs) {
    return isEquivalent(lhs, rhs, Options.DEFAULT);
  }

  /** Whether both schemas accept the same documents. */
  public static boolean isEquivalent(JsonNode lhs, JsonNode rhs, Options options) {
    return Schema.withMemo(() -> {
      Schema a = canonical(lhs, options);
      Schema b = canonical(rhs, options);
      return a.isSubtype(b) && b.isSubtype(a);
    });
  }

  /** Like {@link #explainSubschema(JsonNode, JsonNode, Options)} with the default options. */
  public static List<Reason> explainSubschema(JsonNode lhs, JsonNode rhs) {
    return explainSubschema(lhs, rhs, Options.DEFAULT);
  }

  /** The reasons why the first schema is not a subschema of the second one, or an empty list if it is one. */
  public static List<Reason> explainSubschema(JsonNode lhs, JsonNode rhs, Options options) {
    return Schema.withMemo(() -> new Explainer(prepare(lhs, options), prepare(rhs, options)).explain());
  }
}
