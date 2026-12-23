package io.github.stiebitzhofer.jsonsubschema;

import java.io.IOException;
import java.io.UncheckedIOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.Map;
import java.util.TreeMap;
import java.util.stream.Stream;

import com.fasterxml.jackson.core.JsonProcessingException;
import com.fasterxml.jackson.databind.DeserializationFeature;
import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.json.JsonMapper;

final class TestData {
  static final ObjectMapper MAPPER = JsonMapper.builder().enable(DeserializationFeature.USE_BIG_DECIMAL_FOR_FLOATS)
      .build();
  static final Path CONFORMANCE = Path.of("..", "conformance");

  private TestData() {}

  /** Parse JSON. For readability, it can have single quotes. */
  static JsonNode json(String text) {
    try {
      return MAPPER.readTree(text.replace('\'', '"'));
    } catch (JsonProcessingException e) {
      throw new IllegalArgumentException(text, e);
    }
  }

  static JsonNode load(Path path) {
    try {
      return MAPPER.readTree(path.toFile());
    } catch (IOException e) {
      throw new UncheckedIOException(e);
    }
  }

  /** All JSON files of a directory by their names. */
  static Map<String, JsonNode> loadAll(Path directory) {
    Map<String, JsonNode> result = new TreeMap<>();
    try (Stream<Path> files = Files.list(directory)) {
      files.forEach(i -> result.put(i.getFileName().toString(), load(i)));
    } catch (IOException e) {
      throw new UncheckedIOException(e);
    }
    return result;
  }
}
