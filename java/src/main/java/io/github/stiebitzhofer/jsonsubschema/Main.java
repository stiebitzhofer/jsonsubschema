package io.github.stiebitzhofer.jsonsubschema;

import java.io.File;
import java.io.IOException;
import java.util.ArrayList;
import java.util.List;

import com.fasterxml.jackson.databind.DeserializationFeature;
import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.json.JsonMapper;

/** The command line. */
public final class Main {
  private static final String USAGE = """
      Usage: jsonsubschema [--explain] [--ignore-format] LHS RHS

      Checks whether the JSON schema in the file LHS is a subschema of the one in RHS.

        --explain        Print the reasons if it is not
        --ignore-format  Treat format as an annotation that does not restrict strings
        --help           Show this message""";

  private static final ObjectMapper MAPPER = JsonMapper.builder()
      // Otherwise, decimals would be rounded.
      .enable(DeserializationFeature.USE_BIG_DECIMAL_FOR_FLOATS)
      .enable(DeserializationFeature.FAIL_ON_TRAILING_TOKENS)
      .build();

  private Main() {}

  public static void main(String[] args) {
    // Do not tell users that there is no logger for the validator.
    if (System.getProperty("slf4j.internal.verbosity") == null) System.setProperty("slf4j.internal.verbosity", "ERROR");
    try {
      System.out.println(run(List.of(args)));
    } catch (IOException | IllegalArgumentException | UnsupportedSchemaException e) {
      System.err.println(e.getMessage());
      System.exit(1);
    }
  }

  static String run(List<String> args) throws IOException {
    List<String> files = new ArrayList<>(args);
    if (files.contains("--help")) return USAGE;
    boolean isExplained = files.remove("--explain");
    Options options = new Options(files.remove("--ignore-format"));
    if (files.size() != 2 || files.stream().anyMatch(i -> i.startsWith("--"))) {
      throw new IllegalArgumentException(USAGE);
    }
    JsonNode lhs = MAPPER.readTree(new File(files.get(0)));
    JsonNode rhs = MAPPER.readTree(new File(files.get(1)));
    if (!isExplained) return "LHS <: RHS " + JsonSubschema.isSubschema(lhs, rhs, options);
    List<Reason> reasons = JsonSubschema.explainSubschema(lhs, rhs, options);
    return reasons.isEmpty() ? "LHS <: RHS true" : "LHS <: RHS false\n"
        + MAPPER.writerWithDefaultPrettyPrinter().writeValueAsString(reasons);
  }
}
