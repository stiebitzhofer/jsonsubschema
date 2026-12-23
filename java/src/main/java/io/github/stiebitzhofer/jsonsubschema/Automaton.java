package io.github.stiebitzhofer.jsonsubschema;

import java.util.ArrayDeque;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.Collection;
import java.util.Deque;
import java.util.HashMap;
import java.util.HashSet;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.TreeMap;
import java.util.TreeSet;
import java.util.stream.Collectors;

/**
 * Deterministic finite automata over Unicode code points.
 *
 * <p>They are always minimal, with the states in order of appearance. The first one is the initial state.
 */
final class Automaton {
  /** Larger automata are not worth the time and memory. */
  private static final int MAX_STATES = 50_000;

  /** The transitions are given by the first code points of consecutive ranges that cover all of them, and by a target
   *  for each range. */
  private record State(int[] starts, int[] targets, boolean accepting) {}

  /** A range of code points, including both ends. */
  record Range(int first, int last) {}

  /** There is no stack trace, as this is always converted to another exception. */
  static final class TooLargeException extends RuntimeException {
    private TooLargeException() {
      super("The automaton is too large.", null, false, false);
    }
  }

  @FunctionalInterface
  private interface Operator {
    boolean apply(boolean a, boolean b);
  }

  static final Automaton EVERYTHING = new Automaton(List.of(new State(new int[] {0}, new int[] {0}, true)));

  private final List<State> states;
  private String key;

  private Automaton(List<State> states) {
    this.states = states;
  }

  /** The automaton that accepts exactly the given strings. */
  static Automaton literals(Collection<String> strings) {
    List<TreeMap<Integer, Integer>> next = new ArrayList<>(List.of(new TreeMap<>(), new TreeMap<>()));
    Set<Integer> accepting = new HashSet<>();
    for (String string : strings) {
      int index = 1;
      for (int code : string.codePoints().toArray()) {
        Integer target = next.get(index).get(code);
        if (target == null) {
          target = next.size();
          if (target > MAX_STATES) throw new TooLargeException();
          next.add(new TreeMap<>());
          next.get(index).put(code, target);
        }
        index = target;
      }
      accepting.add(index);
    }
    // The state 0 rejects everything.
    List<State> states = new ArrayList<>();
    for (int i = 0; i < next.size(); i++) {
      TreeMap<Integer, Integer> transitions = new TreeMap<>(Map.of(0, 0));
      next.get(i).forEach((code, target) -> {
        transitions.put(code, target);
        if (code < Character.MAX_CODE_POINT) transitions.put(code + 1, 0);
      });
      states.add(new State(toArray(transitions.keySet()), toArray(transitions.values()), accepting.contains(i)));
    }
    return minimize(states, 1);
  }

  /** The automaton that accepts all strings with a length within the limits. */
  static Automaton lengths(long shortest, long longest) {
    // Each state counts the characters. The last one stands for any further number of them.
    long last = longest == Schema.INFINITY ? shortest : longest + 1;
    if (last > MAX_STATES) throw new TooLargeException();
    List<State> states = new ArrayList<>();
    for (int i = 0; i <= last; i++) {
      states.add(new State(new int[] {0}, new int[] {(int) Math.min(i + 1, last)}, i >= shortest && i <= longest));
    }
    return minimize(states, 0);
  }

  private static int[] toArray(Collection<Integer> values) {
    return values.stream().mapToInt(Integer::intValue).toArray();
  }

  /** Merge states that accept the same, and drop unreachable ones. */
  private static Automaton minimize(List<State> states, int initial) {
    // Start with the distances to the closest accepting and rejecting states. This already tells most of the states
    // apart.
    int size = states.size();
    List<Set<Integer>> sources = new ArrayList<>();
    for (int i = 0; i < size; i++) sources.add(new HashSet<>());
    for (int i = 0; i < size; i++) for (int j : states.get(i).targets) sources.get(j).add(i);
    int[] toAccepting = distances(states, sources, true);
    int[] toRejecting = distances(states, sources, false);
    Map<List<Integer>, Integer> known = new HashMap<>();
    int[] classes = new int[size];
    for (int i = 0; i < size; i++) classes[i] = indexOf(known, List.of(toAccepting[i], toRejecting[i]));

    int count = 0;
    while (known.size() > count) {
      count = known.size();
      known.clear();
      int[] previous = classes;
      classes = new int[size];
      for (int i = 0; i < size; i++) {
        State state = states.get(i);
        List<Integer> signature = new ArrayList<>(List.of(previous[i]));
        int last = -1;
        for (int j = 0; j < state.starts.length; j++) {
          int target = previous[state.targets[j]];
          if (target != last) {
            signature.add(state.starts[j]);
            signature.add(target);
          }
          last = target;
        }
        classes[i] = indexOf(known, signature);
      }
    }

    int[] representatives = new int[known.size()];
    for (int i = size - 1; i >= 0; i--) representatives[classes[i]] = i;
    Map<Integer, Integer> order = new HashMap<>(Map.of(classes[initial], 0));
    List<Integer> queue = new ArrayList<>(List.of(classes[initial]));
    List<State> result = new ArrayList<>();
    for (int i = 0; i < queue.size(); i++) {
      State state = states.get(representatives[queue.get(i)]);
      List<Integer> starts = new ArrayList<>();
      List<Integer> targets = new ArrayList<>();
      for (int j = 0; j < state.starts.length; j++) {
        int target = classes[state.targets[j]];
        if (!order.containsKey(target)) {
          order.put(target, order.size());
          queue.add(target);
        }
        int index = order.get(target);
        if (targets.isEmpty() || targets.get(targets.size() - 1) != index) {
          starts.add(state.starts[j]);
          targets.add(index);
        }
      }
      result.add(new State(toArray(starts), toArray(targets), state.accepting));
    }
    return new Automaton(result);
  }

  private static <K> int indexOf(Map<K, Integer> known, K key) {
    Integer index = known.putIfAbsent(key, known.size());
    return index == null ? known.size() - 1 : index;
  }

  private static int[] distances(List<State> states, List<Set<Integer>> sources, boolean accepting) {
    int[] result = new int[states.size()];
    Deque<Integer> queue = new ArrayDeque<>();
    for (int i = 0; i < result.length; i++) {
      if (states.get(i).accepting == accepting) queue.add(i);
      else result[i] = -1;
    }
    while (!queue.isEmpty()) {
      int i = queue.remove();
      for (int j : sources.get(i)) {
        if (result[j] < 0) {
          result[j] = result[i] + 1;
          queue.add(j);
        }
      }
    }
    return result;
  }

  /** Equal for automata that accept the same strings. */
  String key() {
    if (key == null) {
      key = states.stream().map(i -> (i.accepting ? "+" : "-") + Arrays.toString(i.starts) + Arrays.toString(i.targets))
          .collect(Collectors.joining(";"));
    }
    return key;
  }

  boolean isEmpty() {
    return states.size() == 1 && !states.get(0).accepting;
  }

  boolean accepts(String string) {
    State state = states.get(0);
    for (int i = 0; i < string.length();) {
      int code = string.codePointAt(i);
      i += Character.charCount(code);
      int index = Arrays.binarySearch(state.starts, code);
      state = states.get(state.targets[index >= 0 ? index : -index - 2]);
    }
    return state.accepting;
  }

  Automaton complement() {
    return new Automaton(states.stream().map(i -> new State(i.starts, i.targets, !i.accepting)).toList());
  }

  Automaton intersect(Automaton other) {
    return combine(other, (a, b) -> a && b);
  }

  Automaton union(Automaton other) {
    return combine(other, (a, b) -> a || b);
  }

  Automaton difference(Automaton other) {
    return combine(other, (a, b) -> a && !b);
  }

  private Automaton combine(Automaton other, Operator accepting) {
    Map<Long, Integer> known = new HashMap<>(Map.of(0L, 0));
    List<int[]> pairs = new ArrayList<>(List.of(new int[] {0, 0}));
    List<State> result = new ArrayList<>();
    for (int i = 0; i < pairs.size(); i++) {
      State a = states.get(pairs.get(i)[0]);
      State b = other.states.get(pairs.get(i)[1]);
      List<Integer> starts = new ArrayList<>();
      List<Integer> targets = new ArrayList<>();
      int j = 0;
      int k = 0;
      while (j < a.starts.length && k < b.starts.length) {
        int[] pair = {a.targets[j], b.targets[k]};
        long pairKey = (long) pair[0] * other.states.size() + pair[1];
        Integer target = known.get(pairKey);
        if (target == null) {
          target = pairs.size();
          if (target > MAX_STATES) throw new TooLargeException();
          pairs.add(pair);
          known.put(pairKey, target);
        }
        starts.add(Math.max(a.starts[j], b.starts[k]));
        targets.add(target);
        int nextA = j + 1 < a.starts.length ? a.starts[j + 1] : Integer.MAX_VALUE;
        int nextB = k + 1 < b.starts.length ? b.starts[k + 1] : Integer.MAX_VALUE;
        if (nextA <= nextB) j++;
        if (nextB <= nextA) k++;
      }
      result.add(new State(toArray(starts), toArray(targets), accepting.apply(a.accepting, b.accepting)));
    }
    return minimize(result, 0);
  }

  /** Whether none but the given strings are accepted. */
  boolean acceptsOnly(Collection<String> strings) {
    for (int i = 0; i < states.size(); i++) {
      int index = i;
      if (states.get(i).accepting && Arrays.stream(states.get(i).targets).anyMatch(j -> j == index)) return false;
    }
    return difference(literals(strings.stream().filter(this::accepts).toList())).isEmpty();
  }

  /** Whether any string within the given lengths is accepted. */
  boolean acceptsLength(long shortest, long longest) {
    // The sets of states after each number of characters repeat eventually.
    Map<Set<Integer>, Integer> known = new HashMap<>();
    List<Boolean> accepting = new ArrayList<>();
    Set<Integer> current = Set.of(0);
    Integer repeated;
    for (int length = 0; ; length++) {
      repeated = known.putIfAbsent(current, length);
      if (repeated != null) break;
      accepting.add(current.stream().anyMatch(i -> states.get(i).accepting));
      if (length >= shortest && accepting.get(length)) return length <= longest;
      if (length >= longest) return false;
      Set<Integer> next = new HashSet<>();
      for (int i : current) for (int j : states.get(i).targets) next.add(j);
      current = next;
    }
    int period = accepting.size() - repeated;
    long from = Math.max(shortest, accepting.size());
    for (long length = from; length < from + period && length <= longest; length++) {
      if (accepting.get((int) (repeated + (length - repeated) % period))) return true;
    }
    return false;
  }

  /** A non-deterministic automaton, to construct one from a regex. */
  static final class Builder {
    private record Edge(List<Range> ranges, int target) {}

    private final List<List<Edge>> edges = new ArrayList<>();
    private final List<List<Integer>> skips = new ArrayList<>();

    int state() {
      if (edges.size() > MAX_STATES) throw new TooLargeException();
      edges.add(new ArrayList<>());
      skips.add(new ArrayList<>());
      return edges.size() - 1;
    }

    void edge(int source, List<Range> ranges, int target) {
      edges.get(source).add(new Edge(ranges, target));
    }

    /** Allow to get to another state without consuming anything. */
    void skip(int source, int target) {
      skips.get(source).add(target);
    }

    private Set<Integer> closure(Collection<Integer> initial) {
      Set<Integer> seen = new HashSet<>(initial);
      Deque<Integer> queue = new ArrayDeque<>(seen);
      while (!queue.isEmpty()) {
        for (int i : skips.get(queue.remove())) if (seen.add(i)) queue.add(i);
      }
      // States without edges are irrelevant, except for the final one.
      seen.removeIf(i -> edges.get(i).isEmpty() && !skips.get(i).isEmpty());
      return seen;
    }

    private int find(Collection<Integer> reached, Map<Set<Integer>, Integer> known, List<Set<Integer>> sets) {
      Set<Integer> set = closure(reached);
      Integer index = known.get(set);
      if (index == null) {
        index = sets.size();
        if (index > MAX_STATES) throw new TooLargeException();
        sets.add(set);
        known.put(set, index);
      }
      return index;
    }

    Automaton build(int initial, int last) {
      Map<Set<Integer>, Integer> known = new HashMap<>();
      List<Set<Integer>> sets = new ArrayList<>();
      find(List.of(initial), known, sets);
      List<State> result = new ArrayList<>();
      for (int i = 0; i < sets.size(); i++) {
        List<Edge> all = sets.get(i).stream().flatMap(j -> edges.get(j).stream()).toList();
        TreeSet<Integer> bounds = new TreeSet<>(Set.of(0));
        for (Edge edge : all) {
          for (Range range : edge.ranges) {
            bounds.add(range.first);
            if (range.last < Character.MAX_CODE_POINT) bounds.add(range.last + 1);
          }
        }
        int[] starts = toArray(bounds);
        List<Set<Integer>> reached = new ArrayList<>();
        for (int j = 0; j < starts.length; j++) reached.add(new LinkedHashSet<>());
        for (Edge edge : all) {
          for (Range range : edge.ranges) {
            for (int j = Arrays.binarySearch(starts, range.first); j < starts.length && starts[j] <= range.last; j++) {
              reached.get(j).add(edge.target);
            }
          }
        }
        int[] targets = reached.stream().mapToInt(j -> find(j, known, sets)).toArray();
        result.add(new State(starts, targets, sets.get(i).contains(last)));
      }
      return minimize(result, 0);
    }
  }
}
