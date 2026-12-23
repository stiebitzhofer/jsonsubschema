package io.github.stiebitzhofer.jsonsubschema;

import java.util.ArrayList;
import java.util.HashSet;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.function.Supplier;

/**
 * A combination of subschemas that may apply.
 *
 * @param conditions the conditions for it; equal ones have the same key
 * @param evaluated what the subschemas evaluate, or null for everything
 */
record UnevaluatedCase(Map<Object, Supplier<Schema>> conditions, Evaluated evaluated) {
  /** Give up on unevaluated properties or items if there are more combinations. */
  private static final int MAX_COMBINATIONS = 64;

  /** The number of items, and the names and patterns of properties. */
  record Evaluated(int items, Set<String> names, Set<String> patterns) {
    static final Evaluated NOTHING = new Evaluated(0, Set.of(), Set.of());

    private static Evaluated join(Evaluated a, Evaluated b) {
      if (a == null || b == null) return null;
      return new Evaluated(Math.max(a.items, b.items), union(a.names, b.names), union(a.patterns, b.patterns));
    }

    private static boolean isIncluded(Evaluated a, Evaluated b) {
      if (a == null || b == null) return b == null;
      return a.items <= b.items && b.names.containsAll(a.names) && b.patterns.containsAll(a.patterns);
    }

    private static Set<String> union(Set<String> a, Set<String> b) {
      Set<String> result = new HashSet<>(a);
      result.addAll(b);
      return result;
    }
  }

  static final UnevaluatedCase NOTHING = of(Evaluated.NOTHING);

  static UnevaluatedCase of(Evaluated evaluated) {
    return new UnevaluatedCase(Map.of(), evaluated);
  }

  UnevaluatedCase under(Object key, Supplier<Schema> condition) {
    Map<Object, Supplier<Schema>> all = new LinkedHashMap<>(Map.of(key, condition));
    all.putAll(conditions);
    return new UnevaluatedCase(all, evaluated);
  }

  /** Drop cases that are covered by a more general one. */
  static List<UnevaluatedCase> simplify(List<UnevaluatedCase> cases, String keyword) {
    List<UnevaluatedCase> result = new ArrayList<>();
    for (int i = 0; i < cases.size(); i++) if (!isRedundant(cases, i)) result.add(cases.get(i));
    if (result.size() > MAX_COMBINATIONS) throw UnsupportedSchemaException.keyword(keyword);
    return result;
  }

  private static boolean isRedundant(List<UnevaluatedCase> cases, int index) {
    UnevaluatedCase a = cases.get(index);
    for (int j = 0; j < cases.size(); j++) {
      UnevaluatedCase b = cases.get(j);
      if (index == j || !a.conditions.keySet().containsAll(b.conditions.keySet())
          || !Evaluated.isIncluded(a.evaluated, b.evaluated)) continue;
      // Keep the first one of equal cases.
      if (b.conditions.size() < a.conditions.size() || j < index
          || !Evaluated.isIncluded(b.evaluated, a.evaluated)) return true;
    }
    return false;
  }

  static List<UnevaluatedCase> combine(List<UnevaluatedCase> first, List<UnevaluatedCase> second, String keyword) {
    List<UnevaluatedCase> result = new ArrayList<>();
    for (UnevaluatedCase a : first) {
      for (UnevaluatedCase b : second) {
        Map<Object, Supplier<Schema>> conditions = new LinkedHashMap<>(a.conditions);
        conditions.putAll(b.conditions);
        result.add(new UnevaluatedCase(conditions, Evaluated.join(a.evaluated, b.evaluated)));
      }
    }
    return simplify(result, keyword);
  }
}
