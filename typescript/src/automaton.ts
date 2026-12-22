/**
 * Deterministic finite automata over Unicode code points.
 *
 * The transitions of a state are given by the first code points of consecutive
 * ranges that cover all of them, and by a target for each range.
 */

export const MAX_CODE_POINT = 0x10ffff;
/** Larger automata are not worth the time and memory. */
const MAX_STATES = 50000;

interface State {
  readonly starts: number[];
  readonly targets: number[];
  readonly accepting: boolean;
}

export type Ranges = readonly (readonly [number, number])[];

export class AutomatonTooLargeError extends Error {}

/** A non-deterministic automaton, to construct one from a regex. */
export class Builder {
  private readonly edges: { ranges: Ranges; target: number }[][] = [];
  private readonly skips: number[][] = [];

  state(): number {
    if (this.edges.length > MAX_STATES) throw new AutomatonTooLargeError();
    this.edges.push([]);
    return this.skips.push([]) - 1;
  }

  edge(source: number, ranges: Ranges, target: number): void {
    this.edges[source].push({ ranges, target });
  }

  /** Allow to get to another state without consuming anything. */
  skip(source: number, target: number): void {
    this.skips[source].push(target);
  }

  private closure(states: Iterable<number>): number[] {
    const seen = new Set(states);
    for (const i of seen) for (const j of this.skips[i]) seen.add(j);
    // States without edges are irrelevant, except for the final one.
    return [...seen].filter((i) => this.edges[i].length || !this.skips[i].length).sort((a, b) => a - b);
  }

  build(initial: number, final: number): Automaton {
    const known = new Map<string, number>();
    const sets: number[][] = [];
    const find = (states: Iterable<number>): number => {
      const set = this.closure(states);
      const key = set.join();
      let index = known.get(key);
      if (index === undefined) {
        index = sets.push(set) - 1;
        if (index > MAX_STATES) throw new AutomatonTooLargeError();
        known.set(key, index);
      }
      return index;
    };
    find([initial]);
    const result: State[] = [];
    for (let i = 0; i < sets.length; i++) {
      const edges = sets[i].flatMap((j) => this.edges[j]);
      const bounds = new Set([0]);
      for (const { ranges } of edges) {
        for (const [first, last] of ranges) {
          bounds.add(first);
          if (last < MAX_CODE_POINT) bounds.add(last + 1);
        }
      }
      const starts = [...bounds].sort((a, b) => a - b);
      const position = new Map(starts.map((start, j) => [start, j]));
      const reached: Set<number>[] = starts.map(() => new Set());
      for (const { ranges, target } of edges) {
        for (const [first, last] of ranges) {
          for (let j = position.get(first)!; j < starts.length && starts[j] <= last; j++) reached[j].add(target);
        }
      }
      result.push({ starts, targets: reached.map(find), accepting: sets[i].includes(final) });
    }
    return Automaton.minimize(result);
  }
}

export class Automaton {
  private identity?: string;

  /** The states are minimal, in order of appearance, and start with the first. */
  private constructor(private readonly states: readonly State[]) {}

  static readonly EVERYTHING = Automaton.minimize([{ starts: [0], targets: [0], accepting: true }]);

  /** The automaton that accepts exactly the given strings. */
  static literals(strings: Iterable<string>): Automaton {
    const tree: { next: Map<number, number>; accepting: boolean }[] = [
      { next: new Map(), accepting: false }, { next: new Map(), accepting: false }];
    for (const string of strings) {
      let index = 1;
      for (const char of string) {
        const code = char.codePointAt(0)!;
        let target = tree[index].next.get(code);
        if (target === undefined) {
          target = tree.push({ next: new Map(), accepting: false }) - 1;
          if (target > MAX_STATES) throw new AutomatonTooLargeError();
          tree[index].next.set(code, target);
        }
        index = target;
      }
      tree[index].accepting = true;
    }
    // The state 0 rejects everything.
    return Automaton.minimize(tree.map(({ next, accepting }) => {
      const starts = [0];
      const targets = [0];
      for (const [code, target] of [...next].sort(([a], [b]) => a - b)) {
        if (starts[starts.length - 1] === code) {
          targets[targets.length - 1] = target;
        } else {
          starts.push(code);
          targets.push(target);
        }
        if (code < MAX_CODE_POINT) {
          starts.push(code + 1);
          targets.push(0);
        }
      }
      return { starts, targets, accepting };
    }), 1);
  }

  /** The automaton that accepts all strings with a length within the limits. */
  static lengths(shortest: number, longest: number): Automaton {
    // Each state counts the characters. The last one stands for any further
    // number of them.
    const last = longest === Infinity ? shortest : longest + 1;
    if (last > MAX_STATES) throw new AutomatonTooLargeError();
    return Automaton.minimize(Array.from({ length: last + 1 }, (_, i) => (
      { starts: [0], targets: [Math.min(i + 1, last)], accepting: i >= shortest && i <= longest })));
  }

  /** Merge states that accept the same, and drop unreachable ones. */
  static minimize(states: readonly State[], initial = 0): Automaton {
    // Start with the distances to the closest accepting and rejecting states.
    // This already tells most of the states apart.
    const sources: Set<number>[] = states.map(() => new Set());
    states.forEach(({ targets }, i) => targets.forEach((j) => sources[j].add(i)));
    const distances = [true, false].map((accepting) => {
      const distance: number[] = states.map((i) => (i.accepting === accepting ? 0 : -1));
      const queue = states.map((_, i) => i).filter((i) => !distance[i]);
      for (const i of queue) {
        for (const j of sources[i]) {
          if (distance[j] < 0) {
            distance[j] = distance[i] + 1;
            queue.push(j);
          }
        }
      }
      return distance;
    });
    let count = 0;
    let classes: number[] = [];
    const refine = (signature: (index: number) => string): boolean => {
      const known = new Map<string, number>();
      classes = states.map((_, i) => {
        const key = signature(i);
        let index = known.get(key);
        if (index === undefined) known.set(key, index = known.size);
        return index;
      });
      const changed = known.size > count;
      count = known.size;
      return changed;
    };
    refine((i) => `${distances[0][i]},${distances[1][i]}`);
    let changed = true;
    while (changed) {
      const previous = classes;
      changed = refine((i) => {
        const { starts, targets } = states[i];
        let key = `${previous[i]}`;
        let last = -1;
        for (let j = 0; j < starts.length; j++) {
          const target = previous[targets[j]];
          if (target !== last) key += `;${starts[j]},${target}`;
          last = target;
        }
        return key;
      });
    }

    const representative = new Map<number, number>();
    classes.forEach((c, i) => { if (!representative.has(c)) representative.set(c, i); });
    const order = new Map([[classes[initial], 0]]);
    const result: State[] = [];
    for (const [c] of order) {
      const { starts, targets, accepting } = states[representative.get(c)!];
      const merged: State = { starts: [], targets: [], accepting };
      targets.forEach((j, k) => {
        const target = classes[j];
        if (!order.has(target)) order.set(target, order.size);
        const index = order.get(target)!;
        if (merged.targets[merged.targets.length - 1] !== index) {
          merged.starts.push(starts[k]);
          merged.targets.push(index);
        }
      });
      result.push(merged);
    }
    return new Automaton(result);
  }

  /** Equal for automata that accept the same strings. */
  get key(): string {
    return this.identity ??= this.states.map((i) =>
      `${i.accepting ? '+' : '-'}${i.starts.map((start, j) => `${start}>${i.targets[j]}`).join()}`).join(';');
  }

  get isEmpty(): boolean {
    return this.states.length === 1 && !this.states[0].accepting;
  }

  accepts(string: string): boolean {
    let state = this.states[0];
    for (const char of string) {
      const code = char.codePointAt(0)!;
      const { starts, targets } = state;
      let low = 0;
      let high = starts.length - 1;
      while (low < high) {
        const middle = (low + high + 1) >> 1;
        if (starts[middle] <= code) low = middle;
        else high = middle - 1;
      }
      state = this.states[targets[low]];
    }
    return state.accepting;
  }

  complement(): Automaton {
    return new Automaton(this.states.map((i) => ({ ...i, accepting: !i.accepting })));
  }

  intersect(other: Automaton): Automaton {
    return this.combine(other, (a, b) => a && b);
  }

  union(other: Automaton): Automaton {
    return this.combine(other, (a, b) => a || b);
  }

  difference(other: Automaton): Automaton {
    return this.combine(other, (a, b) => a && !b);
  }

  private combine(other: Automaton, accepting: (a: boolean, b: boolean) => boolean): Automaton {
    const known = new Map([[0, 0]]);
    const pairs: [number, number][] = [[0, 0]];
    const result: State[] = [];
    for (let i = 0; i < pairs.length; i++) {
      const a = this.states[pairs[i][0]];
      const b = other.states[pairs[i][1]];
      const starts: number[] = [];
      const targets: number[] = [];
      let j = 0;
      let k = 0;
      while (j < a.starts.length && k < b.starts.length) {
        const pair: [number, number] = [a.targets[j], b.targets[k]];
        const key = pair[0] * other.states.length + pair[1];
        let target = known.get(key);
        if (target === undefined) {
          target = pairs.push(pair) - 1;
          if (target > MAX_STATES) throw new AutomatonTooLargeError();
          known.set(key, target);
        }
        starts.push(Math.max(a.starts[j], b.starts[k]));
        targets.push(target);
        const nextA = a.starts[j + 1] ?? Infinity;
        const nextB = b.starts[k + 1] ?? Infinity;
        if (nextA <= nextB) j++;
        if (nextB <= nextA) k++;
      }
      result.push({ starts, targets, accepting: accepting(a.accepting, b.accepting) });
    }
    return Automaton.minimize(result);
  }

  /** Whether none but the given strings are accepted. */
  acceptsOnly(strings: Iterable<string>): boolean {
    if (this.states.some((state, i) => state.accepting && state.targets.includes(i))) return false;
    return this.difference(Automaton.literals([...strings].filter((i) => this.accepts(i)))).isEmpty;
  }

  /** Whether any string within the given lengths is accepted. */
  acceptsLength(shortest: number, longest: number): boolean {
    // The sets of states after each number of characters repeat eventually.
    const known = new Map<string, number>();
    const accepting: boolean[] = [];
    let states = [0];
    let repeated: number | undefined;
    for (let length = 0; ; length++) {
      const key = states.join();
      repeated = known.get(key);
      if (repeated !== undefined) break;
      known.set(key, length);
      accepting.push(states.some((i) => this.states[i].accepting));
      if (length >= shortest && accepting[length]) return length <= longest;
      if (length >= longest) return false;
      states = [...new Set(states.flatMap((i) => this.states[i].targets))].sort((a, b) => a - b);
    }
    const period = accepting.length - repeated;
    const from = Math.max(shortest, accepting.length);
    for (let length = from; length < from + period && length <= longest; length++) {
      if (accepting[repeated + ((length - repeated) % period)]) return true;
    }
    return false;
  }
}
