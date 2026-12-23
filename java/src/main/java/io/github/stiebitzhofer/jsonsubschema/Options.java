package io.github.stiebitzhofer.jsonsubschema;

/**
 * Options of the comparison.
 *
 * @param ignoreFormat whether to treat format as an annotation that does not restrict strings
 */
public record Options(boolean ignoreFormat) {
  /** Formats restrict strings. */
  public static final Options DEFAULT = new Options(false);
}
