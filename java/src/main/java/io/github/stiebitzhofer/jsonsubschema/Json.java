package io.github.stiebitzhofer.jsonsubschema;

import java.util.ArrayList;
import java.util.Collection;
import java.util.List;
import java.util.stream.Collectors;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.node.JsonNodeFactory;
import com.fasterxml.jackson.databind.node.ObjectNode;
import com.fasterxml.jackson.databind.node.TextNode;

/** Helpers for JSON values. */
final class Json {
  private static final int MAX_LENGTH = 200;

  private Json() {}

  /** Whether two values are equal. Unlike for Jackson, this includes 1 and 1.0. */
  static boolean isEqual(JsonNode a, JsonNode b) {
    if (a.isNumber() && b.isNumber()) return Fraction.from(a).equals(Fraction.from(b));
    if (a.isArray() && b.isArray()) {
      if (a.size() != b.size()) return false;
      for (int i = 0; i < a.size(); i++) if (!isEqual(a.get(i), b.get(i))) return false;
      return true;
    }
    if (a.isObject() && b.isObject()) {
      return a.size() == b.size()
          && a.properties().stream().allMatch(i -> b.has(i.getKey()) && isEqual(i.getValue(), b.get(i.getKey())));
    }
    return a.equals(b);
  }

  static boolean isEmptyObject(JsonNode value) {
    return value.isObject() && value.isEmpty();
  }

  /** The items of an array, or nothing if it is missing. */
  static List<JsonNode> items(JsonNode array) {
    List<JsonNode> result = new ArrayList<>();
    if (array != null) array.forEach(result::add);
    return result;
  }

  /** The strings of an array, or nothing if it is missing. */
  static List<String> strings(JsonNode array) {
    return items(array).stream().map(JsonNode::textValue).toList();
  }

  /** A copy of an object, except for one of the keys. */
  static ObjectNode without(JsonNode object, String key) {
    ObjectNode result = JsonNodeFactory.instance.objectNode();
    result.setAll((ObjectNode) object);
    result.remove(key);
    return result;
  }

  /** Extend a JSON pointer. */
  static String join(String pointer, Object... keys) {
    StringBuilder result = new StringBuilder(pointer);
    for (Object key : keys) result.append('/').append(key.toString().replace("~", "~0").replace("/", "~1"));
    return result.toString();
  }

  private static String format(JsonNode value) {
    if (value.isArray()) return items(value).stream().map(Json::format).collect(Collectors.joining(", ", "[", "]"));
    if (value.isObject()) {
      return value.properties().stream().map(i -> show(i.getKey(), Integer.MAX_VALUE) + ": " + format(i.getValue()))
          .collect(Collectors.joining(", ", "{", "}"));
    }
    return value.toString();
  }

  private static String show(String text, int length) {
    String result = TextNode.valueOf(text).toString();
    return result.length() <= length ? result : result.substring(0, length - 3) + "...";
  }

  /** A short text for a value. */
  static String show(JsonNode value) {
    String text = format(value);
    return text.length() <= MAX_LENGTH ? text : text.substring(0, MAX_LENGTH - 3) + "...";
  }

  static String show(String text) {
    return show(text, MAX_LENGTH);
  }

  static String showAll(Collection<JsonNode> values) {
    return values.stream().map(Json::show).collect(Collectors.joining(", "));
  }
}
