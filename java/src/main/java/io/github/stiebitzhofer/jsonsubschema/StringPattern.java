package io.github.stiebitzhofer.jsonsubschema;

import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.TreeSet;
import java.util.concurrent.ConcurrentHashMap;
import java.util.function.Predicate;
import java.util.function.Supplier;
import java.util.regex.Pattern;
import java.util.regex.PatternSyntaxException;
import java.util.stream.Collectors;

import io.github.stiebitzhofer.jsonsubschema.PatternReader.Chars;
import io.github.stiebitzhofer.jsonsubschema.PatternReader.End;
import io.github.stiebitzhofer.jsonsubschema.PatternReader.Group;
import io.github.stiebitzhofer.jsonsubschema.PatternReader.Item;
import io.github.stiebitzhofer.jsonsubschema.PatternReader.Quantifier;
import io.github.stiebitzhofer.jsonsubschema.PatternReader.Start;

/**
 * A set of strings, usually described by a regular expression.
 *
 * <p>JSON Schema patterns are unanchored searches in which ^ and $ are anchors. A dot matches any character, including
 * line breaks, and the escapes \d, \w, and \s only refer to ASCII characters.
 */
final class StringPattern {
  /** Shared by all calls and threads, as constructing automata is expensive. */
  private static final Map<String, StringPattern> KNOWN = new ConcurrentHashMap<>();
  private static final int MAX_KNOWN = 4096;

  private final String key;
  /** The original text, if any. */
  private final String source;
  private final Supplier<Automaton> build;
  private final Predicate<String> test;
  private final boolean isOpaque;
  private volatile Automaton automaton;

  private StringPattern(
      String key, String source, Supplier<Automaton> build, Predicate<String> test, boolean isOpaque) {
    this.key = key;
    this.source = source;
    this.build = build;
    this.test = test;
    this.isOpaque = isOpaque;
  }

  private static StringPattern intern(String key, Supplier<StringPattern> create) {
    StringPattern known = KNOWN.get(key);
    if (known != null) return known;
    // Forgetting them all is fine, as this only saves time.
    if (KNOWN.size() >= MAX_KNOWN) KNOWN.clear();
    StringPattern created = create.get();
    known = KNOWN.putIfAbsent(key, created);
    return known == null ? created : known;
  }

  static StringPattern from(String source) {
    String key = "/" + source;
    return intern(key, () -> {
      List<List<Item>> items;
      try {
        items = PatternReader.read(source);
      } catch (UnsupportedSchemaException e) {
        return opaque(key, source);
      }
      Pattern regex = Pattern.compile(render(items));
      return new StringPattern(key, source, () -> PatternCompiler.compile(source, items),
          string -> regex.matcher(string).find(), false);
    });
  }

  /** There is no automaton, but we can still test strings if Java knows the syntax. */
  private static StringPattern opaque(String key, String source) {
    Pattern regex = compile(source);
    return new StringPattern(key, source, () -> {
      throw UnsupportedSchemaException.pattern(source);
    }, string -> {
      if (regex == null) throw UnsupportedSchemaException.pattern(source);
      return regex.matcher(string).find();
    }, true);
  }

  /** Compile a regex, taking differences between Java and JSON Schema into account. Null if this is impossible. */
  private static Pattern compile(String source) {
    StringBuilder result = new StringBuilder();
    boolean isClass = false;
    for (int i = 0; i < source.length(); i++) {
      char c = source.charAt(i);
      if (c == '\\' && i + 1 < source.length()) {
        result.append(c).append(source.charAt(++i));
      } else if (isClass) {
        // Java supports nested classes and intersections.
        if (c == '[' || c == '&') result.append('\\');
        result.append(c);
        isClass = c != ']';
      } else if (c == '$') {
        result.append("\\z");
      } else {
        result.append(c);
        if (c == '[') {
          isClass = true;
          if (source.startsWith("^", i + 1)) result.append(source.charAt(++i));
          // Its meaning depends on the language.
          if (source.startsWith("]", i + 1)) return null;
        }
      }
    }
    try {
      return Pattern.compile(result.toString());
    } catch (PatternSyntaxException e) {
      return null;
    }
  }

  private static String render(List<List<Item>> alternatives) {
    return alternatives.stream().map(items -> items.stream().map(StringPattern::render).collect(Collectors.joining()))
        .collect(Collectors.joining("|"));
  }

  private static String render(Item item) {
    if (item instanceof Start) return "\\A";
    if (item instanceof End) return "\\z";
    if (item instanceof Group group) return "(?:" + render(group.alternatives()) + ")" + render(group.quantifier());
    Chars chars = (Chars) item;
    // Like an empty class, which is not allowed in Java.
    if (chars.ranges().isEmpty()) return "(?!)" + render(chars.quantifier());
    return chars.ranges().stream().map(i -> String.format("\\x{%x}-\\x{%x}", i.first(), i.last()))
        .collect(Collectors.joining("", "[", "]")) + render(chars.quantifier());
  }

  private static String render(Quantifier quantifier) {
    if (quantifier == null) return "";
    return "{" + quantifier.min() + ","
        + (quantifier.max() == PatternReader.UNLIMITED ? "" : quantifier.max()) + "}";
  }

  static StringPattern of(Automaton automaton) {
    String key = "#" + automaton.key();
    return intern(key, () -> new StringPattern(key, "", () -> automaton, automaton::accepts, false));
  }

  /** The pattern that matches exactly the given strings. */
  static StringPattern literals(List<String> strings) {
    Set<String> all = Set.copyOf(strings);
    String key = "=" + new TreeSet<>(all).stream().map(i -> i.length() + ":" + i).collect(Collectors.joining());
    return intern(key, () -> new StringPattern(key, "", () -> Automaton.literals(all), all::contains, false));
  }

  Automaton automaton() {
    Automaton result = automaton;
    if (result == null) {
      try {
        automaton = result = build.get();
      } catch (Automaton.TooLargeException e) {
        throw UnsupportedSchemaException.pattern(source);
      }
    }
    return result;
  }

  /** Whether it can only be compared for equality. */
  boolean isOpaque() {
    return isOpaque;
  }

  /** Whether a string matches, preferably without an automaton. */
  boolean test(String string) {
    try {
      return test.test(string);
    } catch (StackOverflowError e) {
      // Java's regular expressions are recursive.
      return automaton().accepts(string);
    }
  }

  boolean matches(String string) {
    return isOpaque ? test(string) : automaton().accepts(string);
  }

  /** The patterns are null if there is no constraint. */
  static StringPattern meet(StringPattern a, StringPattern b) {
    if (a == null || a.equals(b)) return b;
    if (b == null) return a;
    return combine(() -> of(a.automaton().intersect(b.automaton())));
  }

  static StringPattern join(StringPattern a, StringPattern b) {
    if (a == null || b == null) return null;
    if (a.equals(b)) return a;
    String key = "|" + a.key.length() + ":" + a.key + b.key;
    return intern(key, () -> new StringPattern(key, a.source + "|" + b.source,
        () -> a.automaton().union(b.automaton()), string -> a.test(string) || b.test(string), false));
  }

  StringPattern complement() {
    return of(automaton().complement());
  }

  /** Report operations that need too much memory like other unsupported cases. */
  static <T> T combine(Supplier<T> operation) {
    try {
      return operation.get();
    } catch (Automaton.TooLargeException e) {
      throw UnsupportedSchemaException.pattern("a combination of patterns");
    }
  }

  @Override
  public boolean equals(Object other) {
    return other instanceof StringPattern pattern && key.equals(pattern.key);
  }

  @Override
  public int hashCode() {
    return key.hashCode();
  }

  @Override
  public String toString() {
    return key;
  }
}
