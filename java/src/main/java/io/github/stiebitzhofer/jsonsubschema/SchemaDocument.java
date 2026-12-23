package io.github.stiebitzhofer.jsonsubschema;

import java.net.URI;
import java.net.URISyntaxException;
import java.net.URLDecoder;
import java.nio.charset.StandardCharsets;
import java.util.HashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Set;
import java.util.concurrent.ConcurrentHashMap;
import java.util.regex.Matcher;
import java.util.regex.Pattern;
import java.util.stream.Collectors;

import com.fasterxml.jackson.databind.JsonNode;
import com.networknt.schema.Error;
import com.networknt.schema.SchemaLocation;
import com.networknt.schema.SchemaRegistry;
import com.networknt.schema.SpecificationVersion;

/** A schema document: its draft, and the references within it. */
final class SchemaDocument {
  static final int DRAFT_4 = 4;
  static final int DRAFT_6 = 6;
  static final int DRAFT_7 = 7;
  static final int DRAFT_2019 = 2019;

  /**
   * A schema within a document.
   *
   * @param pointer the JSON pointer to it
   * @param base the URI that references are relative to
   * @param reference what has been $ref if the schema only has the keywords next to it, or null
   */
  record Located(JsonNode schema, String pointer, String base, String reference) {
    Located(JsonNode schema, String pointer, String base) {
      this(schema, pointer, base, null);
    }

    /** The reference, if this is one. */
    String ref() {
      return refOf(schema);
    }

    /** The keywords next to the reference. */
    Located siblings() {
      return new Located(Json.without(schema, "$ref"), pointer, base, ref());
    }
  }

  private static final String ROOT = "https://root.invalid/";
  /** Their values are not schemas, so they do not contain references. */
  private static final Set<String> NOT_SCHEMAS = Set.of("enum", "const", "default", "examples");
  /** Within these, all keys are names instead of keywords. */
  private static final Pattern HAS_NAMES = Pattern.compile(
      "/(properties|patternProperties|definitions|\\$defs|dependencies|dependentSchemas)$");
  private static final Pattern DRAFT_URI = Pattern.compile("^https?://json-schema\\.org/draft(?:-0|/)(\\d{1,9})");
  private static final Pattern NOT_IN_URI = Pattern.compile("[\\s\"<>\\\\^`{|}]|%(?![0-9A-Fa-f]{2})");

  private static final Map<SpecificationVersion, com.networknt.schema.Schema> VALIDATORS = new ConcurrentHashMap<>();

  /** The declared draft, or null if there is none. */
  final Integer draft;
  final Located root;
  private final Map<String, Located> targets = new HashMap<>();

  SchemaDocument(JsonNode schema) {
    draft = declaredDraft(schema);
    if (draft != null && draft > DRAFT_2019) {
      throw UnsupportedSchemaException.draft(schema.get("$schema").textValue());
    }
    validate(schema);
    root = new Located(schema, "", baseOf(schema, ROOT));
    targets.put(ROOT, root);
    index(schema, "", ROOT);
  }

  private static Integer declaredDraft(JsonNode schema) {
    Matcher match = DRAFT_URI.matcher(schema.path("$schema").asText());
    return match.find() ? Integer.valueOf(match.group(1)) : null;
  }

  private void validate(JsonNode schema) {
    // Without a declared draft, newer keywords are respected, but the schema has to be valid for Draft 4. This is also
    // the case for older drafts.
    SpecificationVersion version = draft == null || draft < DRAFT_6 ? SpecificationVersion.DRAFT_4
        : draft == DRAFT_6 ? SpecificationVersion.DRAFT_6
        : draft == DRAFT_7 ? SpecificationVersion.DRAFT_7 : SpecificationVersion.DRAFT_2019_09;
    List<Error> errors = VALIDATORS.computeIfAbsent(version, i -> SchemaRegistry.withDefaultDialect(i)
            .getSchema(SchemaLocation.of(i.getDialectId())))
        .validate(schema, context -> context.executionConfig(
            // Like all other messages, those of the validator have to be English.
            config -> config.formatAssertionsEnabled(false).locale(Locale.ENGLISH)));
    if (!errors.isEmpty()) {
      throw new InvalidSchemaException(errors.stream()
          .map(i -> (i.getInstanceLocation().getNameCount() == 0 ? "The schema" : i.getInstanceLocation().toString())
              + ": " + i.getMessage()).distinct().collect(Collectors.joining(", ")));
    }
  }

  /** Whether keywords next to a reference are in effect. */
  boolean respectsSiblings() {
    return draft != null && draft >= DRAFT_2019;
  }

  /** Whether keywords of the given draft are in effect. Without a declared draft, this is assumed, since they are used
   *  on purpose. */
  boolean supports(int other) {
    return draft == null || draft >= other;
  }

  static String refOf(JsonNode schema) {
    return schema.path("$ref").textValue();
  }

  Located child(Located parent, Object... keys) {
    JsonNode schema = parent.schema;
    for (Object key : keys) schema = key instanceof Integer index ? schema.get(index) : schema.get((String) key);
    return new Located(schema, Json.join(parent.pointer, keys), baseOf(schema, parent.base));
  }

  private String idOf(JsonNode schema) {
    // A reference makes its siblings ineffective.
    if (!schema.isObject() || (refOf(schema) != null && !respectsSiblings())) return null;
    String id = supports(DRAFT_6) ? schema.path("$id").textValue() : null;
    return id == null && (draft == null || draft < DRAFT_6) ? schema.path("id").textValue() : id;
  }

  /** The URI that references within a schema are relative to. */
  String baseOf(JsonNode schema, String base) {
    String id = idOf(schema);
    if (id == null || id.startsWith("#")) return base;
    String resolved = resolve(id, base);
    return resolved == null ? base : resolved.replaceFirst("#[\\s\\S]*$", "");
  }

  /** The absolute URI, or null if there is none. */
  private static String resolve(String uri, String base) {
    // An empty one means the same document, but Java disagrees.
    if (uri.isEmpty()) return base;
    try {
      String encoded = NOT_IN_URI.matcher(uri).replaceAll(i -> String.format("%%%02X", (int) i.group().charAt(0)));
      URI result = new URI(base).resolve(new URI(encoded)).normalize();
      return result.isAbsolute() ? result.toString() : null;
    } catch (URISyntaxException e) {
      return null;
    }
  }

  /** Find everything that references can refer to by a name. */
  private void index(JsonNode schema, String pointer, String base) {
    if (schema.isArray()) {
      for (int i = 0; i < schema.size(); i++) index(schema.get(i), Json.join(pointer, i), base);
    } else if (schema.isObject()) {
      String id = idOf(schema);
      String own = baseOf(schema, base);
      Located located = new Located(schema, pointer, own);
      if (!own.equals(base)) targets.put(own, located);
      if (id != null && id.startsWith("#") && id.length() > 1) targets.put(own + id, located);
      String anchor = respectsSiblings() ? schema.path("$anchor").textValue() : null;
      if (anchor != null) targets.put(own + "#" + anchor, located);
      boolean hasNames = HAS_NAMES.matcher(pointer).find();
      schema.properties().forEach(i -> {
        if (hasNames || !NOT_SCHEMAS.contains(i.getKey())) {
          index(i.getValue(), Json.join(pointer, i.getKey()), own);
        }
      });
    }
  }

  /** The target of a reference. Nothing is loaded from elsewhere. */
  Located dereference(String ref, String base) {
    int position = ref.indexOf('#');
    String uri = position < 0 ? ref : ref.substring(0, position);
    String name = position < 0 ? "" : decode(ref.substring(position + 1));
    String document = resolve(uri, base);
    boolean isPointer = name.isEmpty() || name.startsWith("/");
    Located target = targets.get(isPointer ? document : document + "#" + name);
    if (target == null) throw UnsupportedSchemaException.reference(ref);
    if (isPointer && !name.isEmpty()) {
      for (String part : name.substring(1).split("/", -1)) {
        String key = part.replace("~1", "/").replace("~0", "~");
        boolean isIndex = target.schema.isArray() && key.matches("0|[1-9][0-9]{0,8}");
        if (!(isIndex ? target.schema.has(Integer.parseInt(key)) : target.schema.has(key))) {
          throw UnsupportedSchemaException.reference(ref);
        }
        target = isIndex ? child(target, Integer.parseInt(key)) : child(target, key);
      }
    }
    if (!target.schema.isObject() && !target.schema.isBoolean()) throw UnsupportedSchemaException.reference(ref);
    return target;
  }

  private static String decode(String fragment) {
    try {
      return URLDecoder.decode(fragment.replace("+", "%2B"), StandardCharsets.UTF_8);
    } catch (IllegalArgumentException e) {
      return fragment;
    }
  }
}
