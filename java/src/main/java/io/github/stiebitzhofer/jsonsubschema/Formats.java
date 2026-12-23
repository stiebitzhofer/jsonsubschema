package io.github.stiebitzhofer.jsonsubschema;

import java.util.ArrayList;
import java.util.Arrays;
import java.util.Collection;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.function.Function;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/**
 * Relations between the formats of strings, and checks of single values.
 *
 * <p>Unknown formats are supported, but only known to be equivalent to themselves.
 */
final class Formats {
  /** All formats that include the given one. They are transitive. */
  private static final Map<String, Set<String>> INCLUDED_BY = Map.of(
      "email", Set.of("idn-email"),
      "hostname", Set.of("idn-hostname"),
      "uri", Set.of("uri-reference", "iri", "iri-reference"),
      "uri-reference", Set.of("iri-reference"),
      "iri", Set.of("iri-reference"));

  /** No string has more than one of these formats. */
  private static final Set<String> DISJOINT =
      Set.of("date", "time", "date-time", "duration", "email", "idn-email", "ipv4", "ipv6", "uuid");

  private static final String HOST_LABEL = "[A-Za-z0-9]([A-Za-z0-9-]{0,61}[A-Za-z0-9])?";
  private static final String HOST = HOST_LABEL + "(\\." + HOST_LABEL + ")*";
  private static final String ATOM = "[A-Za-z0-9_+-]+";
  private static final String CHARS = "([A-Za-z0-9._~!$&'()*+,;=@/-]|%[0-9A-Fa-f]{2})*+";
  private static final String TAIL = "(\\?" + CHARS + ")?(#" + CHARS + ")?";
  private static final String SCHEME = "[A-Za-z][A-Za-z0-9+.-]*:";

  private static final Pattern DATE = Pattern.compile("([0-9]{4})-([0-9]{2})-([0-9]{2})");
  private static final Pattern TIME = Pattern.compile(
      "([01][0-9]|2[0-3]):[0-5][0-9]:[0-5][0-9](\\.[0-9]+)?(Z|[+-]([01][0-9]|2[0-3]):[0-5][0-9])");
  /** Including leap seconds, and variants whose support differs. */
  private static final Pattern LENIENT_TIME = Pattern.compile(
      "[0-9]{2}:[0-9]{2}(:[0-9]{2}([.,][0-9]+)?)?([Zz]|[+-][0-9]{2}(:?[0-9]{2})?)?");
  private static final Pattern DURATION = Pattern.compile(
      "P(?=.)([0-9]+Y)?([0-9]+M)?([0-9]+D)?(T(?=.)([0-9]+H)?([0-9]+M)?([0-9]+S)?)?");
  private static final Pattern WEEKS = Pattern.compile("P[0-9]+W");
  private static final Pattern LENIENT_DURATION = Pattern.compile("[+-]?P[0-9A-Z.,]+");
  private static final Pattern SKIPPED_UNIT = Pattern.compile("Y[0-9]+D|H[0-9]+S");
  private static final Pattern EMAIL = Pattern.compile(ATOM + "(\\." + ATOM + ")*@" + HOST);
  private static final Pattern HOSTNAME = Pattern.compile(HOST);
  private static final Pattern LETTER = Pattern.compile("[A-Za-z]");
  private static final Pattern WHITESPACE = Pattern.compile("[\\s\\u000b\\u00a0\\u1680\\u2000-\\u200a\\u2028\\u2029"
      + "\\u202f\\u205f\\u3000\\ufeff]");
  private static final Pattern IPV4 = Pattern.compile("[0-9]{1,3}(\\.[0-9]{1,3}){3}");
  private static final Pattern LEADING_ZERO = Pattern.compile("(^|\\.)0[0-9]");
  private static final Pattern IPV6_LEADING_ZERO = Pattern.compile("(:|\\.)0[0-9]+\\.|\\.0[0-9]");
  private static final Pattern EMBEDDED_IPV4 = Pattern.compile("(.*:)([0-9.]*\\.[0-9.]*)");
  private static final Pattern IPV6_GROUP = Pattern.compile("[0-9A-Fa-f]{1,4}");
  private static final Pattern UUID = Pattern.compile("[0-9A-Fa-f]{8}(-[0-9A-Fa-f]{4}){3}-[0-9A-Fa-f]{12}");
  private static final Pattern JSON_POINTER = Pattern.compile("(/([^~/]|~[01])*+)*+");
  private static final Pattern URI = Pattern.compile(
      SCHEME + "//" + HOST + "(:[0-9]{1,4})?(/" + CHARS + ")?" + TAIL);
  private static final Pattern URI_REFERENCE = Pattern.compile(
      "(/(?!/)|[A-Za-z0-9._~-]+(?![^/?#]))" + CHARS + TAIL + "|" + TAIL);
  private static final Pattern ABSOLUTE = Pattern.compile(SCHEME);
  private static final Pattern NOT_IN_IRI = Pattern.compile("[<>\"{}|\\\\^`]");

  private static final Map<String, Function<String, Boolean>> CHECKS = Map.ofEntries(
      Map.entry("date", Formats::isDate),
      Map.entry("time", Formats::isTime),
      Map.entry("date-time", Formats::isDateTime),
      Map.entry("duration", Formats::isDuration),
      Map.entry("email", Formats::isEmail),
      Map.entry("idn-email", Formats::isEmail),
      Map.entry("hostname", Formats::isHostname),
      Map.entry("idn-hostname", Formats::isHostname),
      Map.entry("ipv4", Formats::isIpv4),
      Map.entry("ipv6", Formats::isIpv6),
      Map.entry("uuid", value -> isFull(UUID, value)),
      Map.entry("json-pointer", value -> isFull(JSON_POINTER, value)),
      Map.entry("uri", Formats::isUri),
      Map.entry("uri-reference", Formats::isUriReference),
      Map.entry("iri", value -> isTrue(isUri(value)) ? Boolean.TRUE : isIri(value)),
      Map.entry("iri-reference", value -> isTrue(isUriReference(value)) ? Boolean.TRUE : isIriReference(value)));

  private Formats() {}

  /** Whether all strings of the narrow format have the wide one, too. */
  static boolean includes(String wide, String narrow) {
    return wide.equals(narrow) || INCLUDED_BY.getOrDefault(narrow, Set.of()).contains(wide);
  }

  static boolean areDisjoint(String a, String b) {
    return DISJOINT.contains(a) && DISJOINT.contains(b) && !includes(a, b) && !includes(b, a);
  }

  /** Whether there may be strings that have all of the required formats, but none of the excluded ones. */
  static boolean isConsistent(Collection<String> required, Collection<String> excluded) {
    return excluded.stream().noneMatch(i -> required.stream().anyMatch(j -> includes(i, j)))
        && required.stream().noneMatch(i -> required.stream().anyMatch(j -> areDisjoint(i, j)));
  }

  /** Drop required formats that are implied by other ones. */
  static List<String> simplifyRequired(Collection<String> required) {
    return required.stream().distinct().sorted()
        .filter(i -> required.stream().noneMatch(j -> !i.equals(j) && includes(i, j))).toList();
  }

  /** Drop excluded formats that are implied by other ones. */
  static List<String> simplifyExcluded(Collection<String> excluded, Collection<String> required) {
    return excluded.stream().distinct().sorted()
        .filter(i -> excluded.stream().noneMatch(j -> !i.equals(j) && includes(j, i))
            && required.stream().noneMatch(j -> areDisjoint(i, j))).toList();
  }

  /** Whether a string has a format, or null if we do not know, or if validators are likely to disagree. */
  static Boolean hasFormat(String value, String name) {
    Function<String, Boolean> check = CHECKS.get(name);
    if (check == null) return null;
    try {
      return check.apply(value);
    } catch (StackOverflowError e) {
      // Java's regular expressions are recursive, so they cannot handle very long strings.
      return null;
    }
  }

  private static boolean isTrue(Boolean value) {
    return Boolean.TRUE.equals(value);
  }

  private static Boolean falseIf(boolean condition) {
    return condition ? Boolean.FALSE : null;
  }

  private static Boolean trueIf(boolean condition) {
    return condition ? Boolean.TRUE : null;
  }

  private static boolean isFull(Pattern pattern, String value) {
    return pattern.matcher(value).matches();
  }

  private static boolean has(Pattern pattern, String value) {
    return pattern.matcher(value).find();
  }

  private static Boolean isDate(String value) {
    Matcher match = DATE.matcher(value);
    if (!match.matches()) return false;
    int year = Integer.parseInt(match.group(1));
    int month = Integer.parseInt(match.group(2));
    int day = Integer.parseInt(match.group(3));
    if (year == 0) return null;
    return month >= 1 && month <= 12 && day >= 1 && day <= java.time.YearMonth.of(year, month).lengthOfMonth();
  }

  private static Boolean isTime(String value) {
    return isFull(TIME, value) ? Boolean.TRUE : falseIf(!isFull(LENIENT_TIME, value));
  }

  private static Boolean isDateTime(String value) {
    if (value.length() < 11 || "Tt ".indexOf(value.charAt(10)) < 0) return false;
    Boolean date = isDate(value.substring(0, 10));
    Boolean time = isTime(value.substring(11));
    if (Boolean.FALSE.equals(date) || Boolean.FALSE.equals(time)) return false;
    return trueIf(isTrue(date) && isTrue(time) && value.charAt(10) == 'T');
  }

  private static Boolean isDuration(String value) {
    // Units must not be skipped, but not all validators care.
    if (isFull(DURATION, value)) return trueIf(!has(SKIPPED_UNIT, value));
    return isFull(WEEKS, value) ? Boolean.TRUE : falseIf(!isFull(LENIENT_DURATION, value));
  }

  private static Boolean isEmail(String value) {
    if (value.length() <= 64 && isFull(EMAIL, value)) return true;
    return falseIf(!value.contains("@"));
  }

  private static Boolean isHostname(String value) {
    if (value.length() <= 253 && isFull(HOSTNAME, value) && !value.contains("--") && has(LETTER, value)) return true;
    return falseIf(value.isEmpty() || has(WHITESPACE, value));
  }

  private static Boolean isIpv4(String value) {
    if (!isFull(IPV4, value)) return false;
    if (Arrays.stream(value.split("\\.")).anyMatch(i -> Integer.parseInt(i) > 255)) return false;
    return trueIf(!has(LEADING_ZERO, value));
  }

  private static Boolean isIpv6(String value) {
    if (value.contains("%") || has(IPV6_LEADING_ZERO, value)) return null;
    // An embedded IPv4 address replaces the last two groups.
    Matcher embedded = EMBEDDED_IPV4.matcher(value);
    String text = value;
    if (embedded.matches()) {
      if (!isTrue(isIpv4(embedded.group(2)))) return false;
      text = embedded.group(1) + "0:0";
    }
    String[] parts = text.split("::", -1);
    if (parts.length > 2) return false;
    List<String> groups = new ArrayList<>();
    for (String part : parts) if (!part.isEmpty()) groups.addAll(List.of(part.split(":", -1)));
    return groups.stream().allMatch(i -> isFull(IPV6_GROUP, i))
        && (parts.length == 2 ? groups.size() <= 7 : groups.size() == 8);
  }

  private static boolean isAscii(String value) {
    return value.chars().allMatch(i -> i < 128);
  }

  private static Boolean isUri(String value) {
    return isFull(URI, value) ? Boolean.TRUE : falseIf(!isAscii(value) || isIri(value) != null);
  }

  private static Boolean isUriReference(String value) {
    return isTrue(isUri(value)) || isFull(URI_REFERENCE, value)
        ? Boolean.TRUE : falseIf(!isAscii(value) || isIriReference(value) != null);
  }

  private static Boolean isIri(String value) {
    return falseIf(!ABSOLUTE.matcher(value).lookingAt() || isIriReference(value) != null);
  }

  private static Boolean isIriReference(String value) {
    return falseIf(has(NOT_IN_IRI, value) || has(WHITESPACE, value));
  }
}
