package io.github.stiebitzhofer.jsonsubschema;

import java.util.List;

import com.fasterxml.jackson.annotation.JsonInclude;

/**
 * A reason why a schema is not a subschema of another one.
 *
 * @param field JSON pointer to the affected part of a document; an asterisk stands for all items without a schema of
 *     their own
 * @param path JSON pointer to the closest schema on the left-hand side
 * @param basePath JSON pointer to the keyword on the right-hand side that is not satisfied
 * @param rule that keyword
 * @param message a description
 * @param causes for anyOf and oneOf, the reasons for the alternative with the fewest ones; otherwise empty
 */
public record Reason(
    String field, String path, String basePath, String rule, String message,
    @JsonInclude(JsonInclude.Include.NON_EMPTY) List<Reason> causes) {}
