package io.github.stiebitzhofer.jsonsubschema;

import java.util.List;

import io.github.stiebitzhofer.jsonsubschema.PatternReader.Chars;
import io.github.stiebitzhofer.jsonsubschema.PatternReader.End;
import io.github.stiebitzhofer.jsonsubschema.PatternReader.Group;
import io.github.stiebitzhofer.jsonsubschema.PatternReader.Item;
import io.github.stiebitzhofer.jsonsubschema.PatternReader.Quantifier;
import io.github.stiebitzhofer.jsonsubschema.PatternReader.Start;

/** Translates regular expressions to automata. All of the methods return the last state. */
final class PatternCompiler {
  /** What may precede or follow a match. */
  private enum Context { ANYTHING, NOTHING, OTHER_ITEMS }

  private static final Quantifier ONCE = new Quantifier(1, 1);

  private final String pattern;
  private final Automaton.Builder builder = new Automaton.Builder();

  private PatternCompiler(String pattern) {
    this.pattern = pattern;
  }

  static Automaton compile(String pattern, List<List<Item>> alternatives) {
    PatternCompiler compiler = new PatternCompiler(pattern);
    int first = compiler.builder.state();
    int last = compiler.alternatives(alternatives, first, Context.ANYTHING, Context.ANYTHING);
    return compiler.builder.build(first, last);
  }

  private int anything(int state) {
    int next = builder.state();
    builder.skip(state, next);
    builder.edge(next, PatternReader.ANY, next);
    return next;
  }

  private int alternatives(List<List<Item>> alternatives, int first, Context left, Context right) {
    int last = builder.state();
    for (List<Item> items : alternatives) builder.skip(items(items, first, left, right), last);
    return last;
  }

  private int items(List<Item> items, int first, Context left, Context right) {
    while (!items.isEmpty() && items.get(0) instanceof Start && left != Context.OTHER_ITEMS) {
      items = items.subList(1, items.size());
      left = Context.NOTHING;
    }
    while (!items.isEmpty() && items.get(items.size() - 1) instanceof End && right != Context.OTHER_ITEMS) {
      items = items.subList(0, items.size() - 1);
      right = Context.NOTHING;
    }
    if (items.isEmpty()) return left == Context.ANYTHING || right == Context.ANYTHING ? anything(first) : first;

    int state = first;
    for (int i = 0; i < items.size(); i++) {
      Item item = items.get(i);
      Context before = i == 0 ? left : Context.OTHER_ITEMS;
      Context after = i == items.size() - 1 ? right : Context.OTHER_ITEMS;
      if (item instanceof Start || item instanceof End) throw UnsupportedSchemaException.pattern(pattern);
      if (item instanceof Group group && group.quantifier() == null
          && PatternReader.hasAnchor(group.alternatives())) {
        // Unanchored alternatives of the group extend it themselves.
        state = alternatives(group.alternatives(), state, before, after);
        continue;
      }
      if (before == Context.ANYTHING) state = anything(state);
      state = repeat(item, state);
      if (after == Context.ANYTHING) state = anything(state);
    }
    return state;
  }

  private int once(Item item, int first) {
    if (item instanceof Group group) {
      return alternatives(group.alternatives(), first, Context.OTHER_ITEMS, Context.OTHER_ITEMS);
    }
    int last = builder.state();
    builder.edge(first, ((Chars) item).ranges(), last);
    return last;
  }

  private int repeat(Item item, int first) {
    Quantifier quantifier = item instanceof Group group ? group.quantifier() : ((Chars) item).quantifier();
    if (quantifier == null) quantifier = ONCE;
    // Edges back to the beginning must not affect what is before it.
    int state = builder.state();
    builder.skip(first, state);
    for (int i = 0; i < quantifier.min(); i++) state = once(item, state);
    int last = builder.state();
    builder.skip(state, last);
    if (quantifier.max() == PatternReader.UNLIMITED) {
      int loop = builder.state();
      builder.skip(state, loop);
      int end = once(item, loop);
      builder.skip(end, loop);
      builder.skip(end, last);
    } else {
      for (int i = quantifier.min(); i < quantifier.max(); i++) {
        state = once(item, state);
        builder.skip(state, last);
      }
    }
    return last;
  }
}
