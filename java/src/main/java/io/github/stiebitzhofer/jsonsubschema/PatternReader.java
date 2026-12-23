package io.github.stiebitzhofer.jsonsubschema;

import java.util.ArrayList;
import java.util.Comparator;
import java.util.List;
import java.util.Map;
import java.util.regex.MatchResult;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

import io.github.stiebitzhofer.jsonsubschema.Automaton.Range;

/** Splits a regular expression into alternatives, i.e., lists of items. */
final class PatternReader {
  static final int UNLIMITED = Integer.MAX_VALUE;

  sealed interface Item permits Start, End, Chars, Group {}

  record Start() implements Item {}

  record End() implements Item {}

  /** One of the characters. The quantifier may be null. */
  record Chars(List<Range> ranges, Quantifier quantifier) implements Item {}

  record Group(List<List<Item>> alternatives, Quantifier quantifier) implements Item {}

  record Quantifier(int min, int max) {}

  static final List<Range> ANY = List.of(new Range(0, Character.MAX_CODE_POINT));
  private static final List<Range> DIGIT = List.of(new Range('0', '9'));
  private static final List<Range> WORD =
      List.of(new Range('0', '9'), new Range('A', 'Z'), new Range('_', '_'), new Range('a', 'z'));
  private static final List<Range> SPACE = List.of(new Range('\t', '\r'), new Range(' ', ' '));
  private static final Map<Integer, List<Range>> ESCAPES = Map.ofEntries(
      Map.entry((int) 'd', DIGIT), Map.entry((int) 'D', invert(DIGIT)),
      Map.entry((int) 'w', WORD), Map.entry((int) 'W', invert(WORD)),
      Map.entry((int) 's', SPACE), Map.entry((int) 'S', invert(SPACE)),
      Map.entry((int) 't', single('\t')), Map.entry((int) 'n', single('\n')), Map.entry((int) 'r', single('\r')),
      Map.entry((int) 'f', single('\f')), Map.entry((int) 'v', single(0x0b)));

  // Neither lookaround nor flags
  private static final Pattern GROUP = Pattern.compile("\\?(?::|P?<\\w+>)");
  private static final Pattern QUANTIFIER = Pattern.compile("[*+?]|\\{(\\d+)(,?)(\\d*)\\}");
  private static final Pattern ANOTHER_QUANTIFIER = Pattern.compile("[*+?]|\\{\\d+(?:,\\d*)?\\}");
  private static final Pattern LAZY = Pattern.compile("\\?");
  private static final Pattern TWO_DIGITS = Pattern.compile("[0-9a-fA-F]{2}");
  private static final Pattern FOUR_DIGITS = Pattern.compile("[0-9a-fA-F]{4}");
  private static final Pattern LOW_SURROGATE = Pattern.compile("\\\\u([dD][c-fC-F][0-9a-fA-F]{2})");

  private final String pattern;
  private int position;

  private PatternReader(String pattern) {
    this.pattern = pattern;
  }

  static List<List<Item>> read(String pattern) {
    PatternReader reader = new PatternReader(pattern);
    List<List<Item>> result = reader.alternatives();
    if (reader.position < pattern.length()) throw reader.unsupported();
    return result;
  }

  static boolean hasAnchor(List<List<Item>> alternatives) {
    return alternatives.stream().flatMap(List::stream).anyMatch(i -> i instanceof Start || i instanceof End
        || (i instanceof Group group && hasAnchor(group.alternatives)));
  }

  private static List<Range> single(int code) {
    return List.of(new Range(code, code));
  }

  private static List<Range> invert(List<Range> ranges) {
    List<Range> result = new ArrayList<>();
    int next = 0;
    for (Range range : ranges.stream().sorted(Comparator.comparingInt(Range::first)).toList()) {
      if (range.first() > next) result.add(new Range(next, range.first() - 1));
      next = Math.max(next, range.last() + 1);
    }
    if (next <= Character.MAX_CODE_POINT) result.add(new Range(next, Character.MAX_CODE_POINT));
    return result;
  }

  private UnsupportedSchemaException unsupported() {
    return UnsupportedSchemaException.pattern(pattern);
  }

  /** Whether the given character comes next. */
  private boolean isNext(char expected) {
    return position < pattern.length() && pattern.charAt(position) == expected;
  }

  private int take() {
    if (position >= pattern.length()) throw unsupported();
    int code = pattern.codePointAt(position);
    position += Character.charCount(code);
    return code;
  }

  /** Skip what matches at the current position, or return null. */
  private MatchResult match(Pattern regex) {
    Matcher matcher = regex.matcher(pattern).region(position, pattern.length());
    if (!matcher.lookingAt()) return null;
    position = matcher.end();
    return matcher.toMatchResult();
  }

  private List<List<Item>> alternatives() {
    List<List<Item>> result = new ArrayList<>();
    result.add(new ArrayList<>());
    while (position < pattern.length() && !isNext(')')) {
      if (isNext('|')) {
        take();
        result.add(new ArrayList<>());
      } else {
        result.get(result.size() - 1).add(item());
      }
    }
    return result;
  }

  private Item item() {
    int code = take();
    switch (code) {
      case '^':
        return new Start();
      case '$':
        return new End();
      case '(':
        if (isNext('?') && match(GROUP) == null) throw unsupported();
        List<List<Item>> alternatives = alternatives();
        if (take() != ')') throw unsupported();
        return new Group(alternatives, quantifier());
      case '*', '+', '?':
        throw unsupported();
      default:
        List<Range> ranges = switch (code) {
          case '[' -> charClass();
          case '\\' -> escape();
          case '.' -> ANY;
          default -> single(code);
        };
        return new Chars(ranges, quantifier());
    }
  }

  private Quantifier quantifier() {
    MatchResult match = match(QUANTIFIER);
    if (match == null) return null;
    match(LAZY); // Laziness does not affect what is matched
    Quantifier result = switch (match.group()) {
      case "*" -> new Quantifier(0, UNLIMITED);
      case "+" -> new Quantifier(1, UNLIMITED);
      case "?" -> new Quantifier(0, 1);
      default -> {
        int min = count(match.group(1));
        int max = !match.group(3).isEmpty() ? count(match.group(3)) : match.group(2).isEmpty() ? min : UNLIMITED;
        if (min > max || match(ANOTHER_QUANTIFIER) != null) throw unsupported();
        yield new Quantifier(min, max);
      }
    };
    return result;
  }

  private int count(String digits) {
    try {
      return Integer.parseInt(digits);
    } catch (NumberFormatException e) {
      throw unsupported();
    }
  }

  private List<Range> escape() {
    int code = take();
    if (ESCAPES.containsKey(code)) return ESCAPES.get(code);
    if (code == 'x' || code == 'u') {
      MatchResult digits = match(code == 'x' ? TWO_DIGITS : FOUR_DIGITS);
      if (digits == null) throw unsupported();
      int value = Integer.parseInt(digits.group(), 16);
      if (value >= 0xd800 && value < 0xdc00) {
        MatchResult low = match(LOW_SURROGATE);
        if (low != null) value = Character.toCodePoint((char) value, (char) Integer.parseInt(low.group(1), 16));
      }
      return single(value);
    }
    // Word boundaries, back references, properties, ...
    if (Character.isLetterOrDigit(code)) throw unsupported();
    return single(code);
  }

  private List<Range> charClass() {
    boolean isNegated = isNext('^');
    if (isNegated) take();
    // Python and JavaScript disagree on what this means.
    if (isNext(']')) throw unsupported();
    List<Range> result = new ArrayList<>();
    while (!isNext(']')) {
      List<Range> first = classMember();
      if (isNext('-') && !pattern.startsWith("]", position + 1)) {
        take();
        List<Range> last = classMember();
        if (!isSingle(first) || !isSingle(last) || first.get(0).first() > last.get(0).first()) throw unsupported();
        result.add(new Range(first.get(0).first(), last.get(0).first()));
      } else {
        result.addAll(first);
      }
    }
    take();
    return isNegated ? invert(result) : result;
  }

  private static boolean isSingle(List<Range> ranges) {
    return ranges.size() == 1 && ranges.get(0).first() == ranges.get(0).last();
  }

  private List<Range> classMember() {
    int code = take();
    return code == '\\' ? escape() : single(code);
  }
}
