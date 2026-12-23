package io.github.stiebitzhofer.jsonsubschema;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.junit.jupiter.api.Assertions.assertTrue;

import java.util.List;
import java.util.regex.Pattern;

import org.junit.jupiter.api.Test;

class StringPatternTest {
  private static final List<String> PATTERNS = List.of(
      "", "^$", "a", "^a", "a$", "^a$", "^a|b$", "^(a|b)$", "^(?:a|^b)c", "(a$|b)", "^a*$", "^a+b?$", "^a{2}$",
      "^a{2,}$", "^a{1,3}$", "^(ab){2}$", "^[a-c]+$", "^[^a-c]+$", "^[-a]$", "^[\\w-]+$", "^\\d+$", "^\\D\\S\\W$",
      "^\\u0061\\x62$", "^\\ud83d\\ude00$", "^😀{2}$", "^.$", "^(?<name>a)b*?$", "a.b", "^\\.\\$$", "^(a|)b$",
      "(a+|b)+c", "^a{0}b$");
  private static final List<String> STRINGS = List.of(
      "", "a", "b", "c", "ab", "ba", "aa", "aaa", "aaaa", "abab", "abc", "xay", "b*", "-", "a-1", "12", "1 2", "x_.",
      "😀", "😀😀", ".$", "aXb", "cba", "aabbc", "a\n", "a\nb", "\n");

  private static Automaton automaton(String source) {
    return StringPattern.from(source).automaton();
  }

  @Test
  void automataAgreeWithTheBuiltInRegularExpressions() {
    for (String source : PATTERNS) {
      Automaton automaton = automaton(source);
      Automaton complement = automaton.complement();
      Pattern regex = Pattern.compile(source.replaceAll("(?<!\\\\)\\$", "\\\\z"), Pattern.DOTALL);
      for (String string : STRINGS) {
        boolean expected = regex.matcher(string).find();
        assertEquals(expected, automaton.accepts(string), () -> source + " on " + string);
        assertEquals(expected, StringPattern.from(source).test(string), () -> source + " on " + string);
        assertEquals(!expected, complement.accepts(string));
        int length = string.codePointCount(0, string.length());
        if (expected) assertTrue(automaton.acceptsLength(length, length));
      }
    }
  }

  @Test
  void combinationsOfAutomata() {
    for (String i : PATTERNS) {
      for (String j : PATTERNS) {
        Automaton a = automaton(i);
        Automaton b = automaton(j);
        Automaton both = a.intersect(b);
        Automaton either = a.union(b);
        Automaton difference = a.difference(b);
        for (String string : STRINGS) {
          boolean x = a.accepts(string);
          boolean y = b.accepts(string);
          assertEquals(x && y, both.accepts(string));
          assertEquals(x || y, either.accepts(string));
          assertEquals(x && !y, difference.accepts(string));
        }
      }
    }
  }

  @Test
  void automataOfEqualLanguagesHaveTheSameKey() {
    for (List<String> i : List.of(List.of("^(a|b)$", "^[ab]$"), List.of("^aa*$", "^a+$"), List.of("", "^.*$"),
        List.of("^(a|ab)(c|bcd)$", "^a(c|bcd|bc|bbcd)$"))) {
      assertEquals(automaton(i.get(0)).key(), automaton(i.get(1)).key());
    }
    assertEquals(automaton("^(a|ab|b)$").key(), Automaton.literals(List.of("b", "a", "ab")).key());
    assertTrue(Automaton.literals(List.of()).isEmpty());
  }

  @Test
  void lengthsOfAcceptedStrings() {
    Automaton automaton = automaton("^(aaa)+$");
    assertTrue(automaton.acceptsLength(4, 6));
    assertFalse(automaton.acceptsLength(4, 5));
    assertTrue(automaton.acceptsLength(1_000_000_000, 1_000_000_002));
    assertFalse(automaton.acceptsLength(1_000_000_003, 1_000_000_004)); // 1,000,000,002 is a multiple of 3
    assertTrue(automaton.acceptsLength(7, Schema.INFINITY));
  }

  @Test
  void onlyTheGivenStringsAreAccepted() {
    assertTrue(automaton("^[ab]c?$").acceptsOnly(List.of("a", "b", "ac", "bc", "d")));
    assertFalse(automaton("^[ab]c?$").acceptsOnly(List.of("a", "b", "ac")));
    assertFalse(automaton("^a*$").acceptsOnly(List.of("", "a")));
  }

  @Test
  void unsupportedPatterns() {
    for (String source : List.of("(?=a)", "\\bfoo", "(a)\\1", "\\p{L}", "[]a]", "a**", "(", "[b-a]", "a{2,1}",
        "^(a$)+b", "^(a{1,1000}){1,1000}$", "[a&&b]c++", "\\Qa\\E")) {
      StringPattern pattern = StringPattern.from(source);
      assertEquals(UnsupportedSchemaException.Kind.PATTERN,
          assertThrows(UnsupportedSchemaException.class, pattern::automaton, source).getKind());
    }
    // Values can still be tested.
    assertTrue(StringPattern.from("^(?=a)").matches("ab"));
    assertFalse(StringPattern.from("^(?=a)a$").matches("a\n"));
  }

  @Test
  void syntaxThatOnlyJavaTreatsSpecially() {
    StringPattern pattern = StringPattern.from("^[a&&b]$");
    assertTrue(pattern.matches("&") && pattern.matches("a") && pattern.test("b"));
    assertTrue(StringPattern.from("^[[a]$").matches("["));
    assertTrue(StringPattern.from("(?=[a&&b])a").matches("a"));
  }

  @Test
  void longStrings() {
    String string = "ab".repeat(100_000);
    assertTrue(StringPattern.from("^(a|b)*$").test(string));
    assertFalse(StringPattern.from("^(a|b)*$").test(string + "c"));
  }
}
