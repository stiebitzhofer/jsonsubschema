# jsonsubschema for Java

Checks whether every JSON document that complies with one schema also complies with another one. This is a port of the
Python implementation in this repository, and both have to give the same answers for the [shared test data](../conformance).

## Usage

It requires Java 17 or higher, and Maven to build it. The package is not published yet, so install it locally first:
```bash
mvn install
```

```xml
<dependency>
  <groupId>io.github.stiebitzhofer</groupId>
  <artifactId>jsonsubschema</artifactId>
  <version>0.1.0</version>
</dependency>
```

Schemas are Jackson's `JsonNode`:
```java
import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import io.github.stiebitzhofer.jsonsubschema.JsonSubschema;
import io.github.stiebitzhofer.jsonsubschema.Options;
import io.github.stiebitzhofer.jsonsubschema.Reason;

ObjectMapper mapper = new ObjectMapper();
JsonNode lhs = mapper.readTree("""
    {"type": "object", "properties": {"size": {"type": "number", "minimum": 0}}}""");
JsonNode rhs = mapper.readTree("""
    {"type": "object", "properties": {"size": {"type": "number", "minimum": 5}}}""");

JsonSubschema.isSubschema(lhs, rhs); // false
JsonSubschema.isSubschema(rhs, lhs); // true
JsonSubschema.isEquivalent(lhs, rhs); // false

for (Reason reason : JsonSubschema.explainSubschema(lhs, rhs)) {
  // /properties/size/minimum: The lower limit must be at least as strict as minimum 5, but minimum is 0.
  System.out.println(reason.basePath() + ": " + reason.message());
}
```

All methods accept `new Options(true)` as last argument, which treats `format` as an annotation. They can be used by
several threads at the same time. See the [main README](../README.md) for the meaning of the reasons and the supported
schemas.

On the command line:
```bash
mvn --quiet compile dependency:build-classpath -Dmdep.outputFile=target/classpath
java -cp "target/classes:$(cat target/classpath)" io.github.stiebitzhofer.jsonsubschema.Main \
  [--explain] [--ignore-format] lhs.json rhs.json
```

## Results

* `true` means that there is a proof. `false` usually means that there is a counterexample, but may also mean that no proof
  was found.
* An `UnsupportedSchemaException` is thrown if a schema contains something that we cannot reason about. `getKind()` tells
  what.
* An `InvalidSchemaException` is thrown if a schema is not valid according to its draft.

## Differences from the Python version

* There is neither `meetSchemas` nor `joinSchemas`.
* References are only resolved within the document, taking `$id` and `$anchor` into account. Nothing is ever loaded from
  elsewhere.
* Numbers are exact, but by default, Jackson rounds decimals to `double` when it parses them. If a schema has decimals with
  more than 15 digits, enable `DeserializationFeature.USE_BIG_DECIMAL_FOR_FLOATS`.
* As in Python, `.` in a pattern matches line breaks when patterns are compared, and `\s` only refers to ASCII characters.

## Development

`mvn test` compiles everything and runs the tests, including the shared test data.
