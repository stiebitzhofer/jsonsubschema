/**
 * Regular expressions as sets of strings.
 *
 * JSON Schema patterns are unanchored searches in which ^ and $ are anchors.
 * As in the Python version, a dot matches any character, including line breaks,
 * and the escapes \d, \w, and \s only refer to ASCII characters.
 */

import { Automaton, AutomatonTooLargeError, Builder, MAX_CODE_POINT, Ranges } from './automaton';
import { UnsupportedRegexError } from './errors';

const DIGIT: Ranges = [[0x30, 0x39]];
const WORD: Ranges = [[0x30, 0x39], [0x41, 0x5a], [0x5f, 0x5f], [0x61, 0x7a]];
const SPACE: Ranges = [[0x09, 0x0d], [0x20, 0x20]];
const ANY: Ranges = [[0, MAX_CODE_POINT]];
const ESCAPES: Record<string, Ranges> = {
  d: DIGIT, D: invert(DIGIT), w: WORD, W: invert(WORD), s: SPACE, S: invert(SPACE),
  t: single('\t'), n: single('\n'), r: single('\r'), f: single('\f'), v: single('\v'),
};

function single(char: string): Ranges {
  const code = char.codePointAt(0)!;
  return [[code, code]];
}

function invert(ranges: Ranges): Ranges {
  const result: [number, number][] = [];
  let next = 0;
  for (const [first, last] of [...ranges].sort(([a], [b]) => a - b)) {
    if (first > next) result.push([next, first - 1]);
    next = Math.max(next, last + 1);
  }
  if (next <= MAX_CODE_POINT) result.push([next, MAX_CODE_POINT]);
  return result;
}

interface Quantifier { min: number; max: number }
type Atom =
  | { kind: 'chars'; ranges: Ranges; quantifier: Quantifier | null }
  | { kind: 'group'; alternatives: Item[][]; quantifier: Quantifier | null };
type Item = Atom | { kind: 'start' } | { kind: 'end' };

/** Splits a pattern into alternatives, i.e., lists of items. */
class Reader {
  private readonly chars: string[];
  private position = 0;

  constructor(private readonly pattern: string) {
    this.chars = [...pattern];
  }

  read(): Item[][] {
    const result = this.alternatives();
    if (this.position < this.chars.length) throw this.unsupported();
    return result;
  }

  private unsupported(): UnsupportedRegexError {
    return new UnsupportedRegexError(this.pattern);
  }

  private peek(offset = 0): string | undefined {
    return this.chars[this.position + offset];
  }

  private take(): string {
    const char = this.chars[this.position++];
    if (char === undefined) throw this.unsupported();
    return char;
  }

  /** Skip what matches at the current position, if anything. */
  private match(regex: RegExp): RegExpExecArray | null {
    const match = regex.exec(this.chars.slice(this.position, this.position + 100).join(''));
    if (match) this.position += [...match[0]].length;
    return match;
  }

  private alternatives(): Item[][] {
    const result: Item[][] = [[]];
    while (this.peek() !== undefined && this.peek() !== ')') {
      if (this.peek() === '|') {
        this.take();
        result.push([]);
      } else {
        result[result.length - 1].push(this.item());
      }
    }
    return result;
  }

  private item(): Item {
    const char = this.take();
    if (char === '^') return { kind: 'start' };
    if (char === '$') return { kind: 'end' };
    if (char === '(') {
      // Neither lookaround nor flags
      if (this.peek() === '?' && !this.match(/^\?(?::|P?<\w+>)/)) throw this.unsupported();
      const alternatives = this.alternatives();
      if (this.take() !== ')') throw this.unsupported();
      return { kind: 'group', alternatives, quantifier: this.quantifier() };
    }
    let ranges: Ranges;
    if (char === '[') ranges = this.charClass();
    else if (char === '\\') ranges = this.escape();
    else if (char === '.') ranges = ANY;
    else if ('*+?'.includes(char)) throw this.unsupported();
    else ranges = single(char);
    return { kind: 'chars', ranges, quantifier: this.quantifier() };
  }

  private quantifier(): Quantifier | null {
    const match = this.match(/^(?:[*+?]|\{(\d+)(,?)(\d*)\})/);
    if (!match) return null;
    this.match(/^\?/); // Laziness does not affect what is matched
    if (match[0] === '*') return { min: 0, max: Infinity };
    if (match[0] === '+') return { min: 1, max: Infinity };
    if (match[0] === '?') return { min: 0, max: 1 };
    const min = Number(match[1]);
    const max = match[3] ? Number(match[3]) : match[2] ? Infinity : min;
    if (min > max || this.match(/^(?:[*+?]|\{\d+(?:,\d*)?\})/)) throw this.unsupported();
    return { min, max };
  }

  private escape(): Ranges {
    const char = this.take();
    if (Object.hasOwn(ESCAPES, char)) return ESCAPES[char];
    if (char === 'x' || char === 'u') {
      const digits = this.match(char === 'x' ? /^[0-9a-fA-F]{2}/ : /^[0-9a-fA-F]{4}/);
      if (!digits) throw this.unsupported();
      let code = parseInt(digits[0], 16);
      if (code >= 0xd800 && code < 0xdc00) {
        const low = this.match(/^\\u([dD][c-fC-F][0-9a-fA-F]{2})/);
        if (low) code = 0x10000 + ((code - 0xd800) << 10) + (parseInt(low[1], 16) - 0xdc00);
      }
      return [[code, code]];
    }
    // Word boundaries, back references, properties, ...
    if (/[\p{L}\p{N}]/u.test(char)) throw this.unsupported();
    return single(char);
  }

  private charClass(): Ranges {
    const negated = this.peek() === '^';
    if (negated) this.take();
    // Python and JavaScript disagree on what this means.
    if (this.peek() === ']') throw this.unsupported();
    const result: [number, number][] = [];
    while (this.peek() !== ']') {
      const first = this.classMember();
      if (this.peek() === '-' && this.peek(1) !== ']') {
        this.take();
        const last = this.classMember();
        const [[from], [to]] = [first[0], last[0]];
        const isRange = [first, last].every((i) => i.length === 1 && i[0][0] === i[0][1]);
        if (!isRange || from > to) throw this.unsupported();
        result.push([from, to]);
      } else {
        for (const [from, to] of first) result.push([from, to]);
      }
    }
    this.take();
    return negated ? invert(result) : result;
  }

  private classMember(): Ranges {
    const char = this.take();
    return char === '\\' ? this.escape() : single(char);
  }
}

/** Whether a match may be preceded or followed by anything (true), nothing
 *  (false), or by other items of the regex (null). */
type Context = boolean | null;

class Compiler {
  private readonly builder = new Builder();

  constructor(private readonly pattern: string) {}

  compile(alternatives: Item[][]): Automaton {
    const first = this.builder.state();
    const last = this.alternatives(alternatives, first, true, true);
    return this.builder.build(first, last);
  }

  // All of these return the last state.

  private anything(state: number): number {
    const next = this.builder.state();
    this.builder.skip(state, next);
    this.builder.edge(next, ANY, next);
    return next;
  }

  private alternatives(alternatives: Item[][], first: number, left: Context, right: Context): number {
    const last = this.builder.state();
    for (const items of alternatives) this.builder.skip(this.items(items, first, left, right), last);
    return last;
  }

  private items(all: Item[], first: number, left: Context, right: Context): number {
    let items = all;
    while (items.length && items[0].kind === 'start' && left !== null) {
      items = items.slice(1);
      left = false;
    }
    while (items.length && items[items.length - 1].kind === 'end' && right !== null) {
      items = items.slice(0, -1);
      right = false;
    }
    if (!items.length) return left || right ? this.anything(first) : first;

    let state = first;
    items.forEach((item, i) => {
      const before = i === 0 ? left : null;
      const after = i === items.length - 1 ? right : null;
      if (item.kind === 'start' || item.kind === 'end') throw new UnsupportedRegexError(this.pattern);
      if (item.kind === 'group' && !item.quantifier && hasAnchor(item.alternatives)) {
        // Unanchored alternatives of the group extend it themselves.
        state = this.alternatives(item.alternatives, state, before, after);
        return;
      }
      if (before) state = this.anything(state);
      state = this.repeat(item, state);
      if (after) state = this.anything(state);
    });
    return state;
  }

  private once(item: Atom, first: number): number {
    if (item.kind === 'group') return this.alternatives(item.alternatives, first, null, null);
    const last = this.builder.state();
    this.builder.edge(first, item.ranges, last);
    return last;
  }

  private repeat(item: Atom, first: number): number {
    const { min, max } = item.quantifier ?? { min: 1, max: 1 };
    // Edges back to the beginning must not affect what is before it.
    let state = this.builder.state();
    this.builder.skip(first, state);
    for (let i = 0; i < min; i++) state = this.once(item, state);
    const last = this.builder.state();
    this.builder.skip(state, last);
    if (max === Infinity) {
      const loop = this.builder.state();
      this.builder.skip(state, loop);
      const end = this.once(item, loop);
      this.builder.skip(end, loop);
      this.builder.skip(end, last);
    } else {
      for (let i = min; i < max; i++) {
        state = this.once(item, state);
        this.builder.skip(state, last);
      }
    }
    return last;
  }
}

function hasAnchor(alternatives: Item[][]): boolean {
  return alternatives.some((items) => items.some((i) => i.kind === 'start' || i.kind === 'end'
    || (i.kind === 'group' && hasAnchor(i.alternatives))));
}

/** A set of strings. Equal ones are usually the same object. */
export class Pattern {
  private static readonly known = new Map<string, Pattern>();
  private built?: Automaton;

  private constructor(
    readonly key: string,
    /** The original text, if any. */
    private readonly source: string,
    private readonly build: () => Automaton,
    /** Whether a string matches, preferably without an automaton. */
    readonly test: (string: string) => boolean,
    /** Whether it can only be compared for equality. */
    readonly isOpaque = false,
  ) {}

  private static intern(key: string, create: () => Pattern): Pattern {
    let pattern = Pattern.known.get(key);
    if (!pattern) {
      // Forgetting them all is fine, as this only saves time.
      if (Pattern.known.size >= 4096) Pattern.known.clear();
      Pattern.known.set(key, pattern = create());
    }
    return pattern;
  }

  static from(source: string): Pattern {
    return Pattern.intern(`/${source}`, () => {
      let items: Item[][];
      try {
        items = new Reader(source).read();
      } catch (e) {
        if (!(e instanceof UnsupportedRegexError)) throw e;
        const regex = toRegExp(source, 'u') ?? toRegExp(source, '');
        return new Pattern(`/${source}`, source, () => { throw e; }, (string) => {
          if (!regex) throw e;
          return regex.test(string);
        }, true);
      }
      // Without the flag, characters beyond the first 65536 would be split.
      const regex = toRegExp(source, 'u');
      const pattern: Pattern = new Pattern(
        `/${source}`, source, () => new Compiler(source).compile(items),
        (string) => (regex ? regex.test(string) : pattern.automaton.accepts(string)));
      return pattern;
    });
  }

  static fromAutomaton(automaton: Automaton): Pattern {
    return Pattern.intern(`#${automaton.key}`, () => new Pattern(
      `#${automaton.key}`, '', () => automaton, (string) => automaton.accepts(string)));
  }

  /** The pattern that matches exactly the given strings. */
  static literals(strings: readonly string[]): Pattern {
    const key = `=${JSON.stringify(strings)}`;
    return Pattern.intern(key, () => {
      const all = new Set(strings);
      return new Pattern(key, '', () => Automaton.literals(all), (string) => all.has(string));
    });
  }

  get automaton(): Automaton {
    if (!this.built) {
      try {
        this.built = this.build();
      } catch (e) {
        if (e instanceof AutomatonTooLargeError) throw new UnsupportedRegexError(this.source);
        throw e;
      }
    }
    return this.built;
  }

  matches(string: string): boolean {
    return this.isOpaque ? this.test(string) : this.automaton.accepts(string);
  }

  /** The patterns are null if there is no constraint. */
  static meet(a: Pattern | null, b: Pattern | null): Pattern | null {
    if (!a || a === b) return b;
    if (!b) return a;
    return combine(() => Pattern.fromAutomaton(a.automaton.intersect(b.automaton)), a, b);
  }

  static join(a: Pattern | null, b: Pattern | null): Pattern | null {
    if (!a || !b) return null;
    if (a === b) return a;
    const key = `|${JSON.stringify([a.key, b.key])}`;
    return Pattern.intern(key, () => new Pattern(key, `${a.source}|${b.source}`,
      () => a.automaton.union(b.automaton), (string) => a.test(string) || b.test(string)));
  }

  complement(): Pattern {
    return Pattern.fromAutomaton(this.automaton.complement());
  }
}

/** Report operations that need too much memory like other unsupported cases. */
export function combine<T>(operation: () => T, ...patterns: Pattern[]): T {
  try {
    return operation();
  } catch (e) {
    if (e instanceof AutomatonTooLargeError) {
      throw new UnsupportedRegexError(patterns.map((i) => i.key).join(' & ').slice(0, 200));
    }
    throw e;
  }
}

function toRegExp(source: string, flags: string): RegExp | null {
  try {
    return new RegExp(source, flags);
  } catch {
    return null;
  }
}
