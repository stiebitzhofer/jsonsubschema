package io.github.stiebitzhofer.jsonsubschema;

/** Thrown if we cannot decide whether there is a subschema relation. */
public class UnsupportedSchemaException extends RuntimeException {
  /** What is not supported. */
  public enum Kind { RECURSIVE_REFERENCE, REFERENCE, DRAFT, KEYWORD, NUMBER, PATTERN, NEGATION }

  private final Kind kind;

  private UnsupportedSchemaException(Kind kind, String message) {
    super(message);
    this.kind = kind;
  }

  public Kind getKind() {
    return kind;
  }

  static UnsupportedSchemaException recursiveReference(String ref) {
    return new UnsupportedSchemaException(Kind.RECURSIVE_REFERENCE, "Recursive schemas are not supported: " + ref);
  }

  static UnsupportedSchemaException reference(String ref) {
    return new UnsupportedSchemaException(
        Kind.REFERENCE, "The reference " + ref + " does not point to a schema within the document.");
  }

  static UnsupportedSchemaException draft(String uri) {
    return new UnsupportedSchemaException(Kind.DRAFT, uri + " is not supported, only drafts up to 2019-09.");
  }

  static UnsupportedSchemaException keyword(String keyword) {
    return new UnsupportedSchemaException(Kind.KEYWORD, "The keyword " + keyword + " is not supported.");
  }

  static UnsupportedSchemaException number(String value) {
    return new UnsupportedSchemaException(Kind.NUMBER, "The number " + value + " is not supported.");
  }

  static UnsupportedSchemaException pattern(String pattern) {
    return new UnsupportedSchemaException(
        Kind.PATTERN, "Reasoning about the regex \"" + pattern + "\" is not supported.");
  }

  static UnsupportedSchemaException negation(String type) {
    return new UnsupportedSchemaException(Kind.NEGATION, "Negating this " + type + " schema is not supported.");
  }
}
