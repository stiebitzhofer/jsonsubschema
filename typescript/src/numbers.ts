/**
 * Sets of numbers, as described by numeric schemas.
 *
 * JSON Schema's integers are the numbers that are multiples of 1. So both
 * numeric types are handled uniformly as an interval of multiples of a factor.
 * All computations use fractions, since floats cannot represent, e.g., 0.1.
 */

import { UnsupportedNumberError } from './errors';

/** Give up on deciding a subset relation that needs more candidates. */
const MAX_CANDIDATES = 100000;

function gcd(a: bigint, b: bigint): bigint {
  while (b) [a, b] = [b, a % b];
  return a < 0n ? -a : a;
}

function floorDiv(a: bigint, b: bigint): bigint {
  const quotient = a / b;
  return a % b !== 0n && a < 0n !== b < 0n ? quotient - 1n : quotient;
}

export class Fraction {
  private constructor(readonly numerator: bigint, readonly denominator: bigint) {}

  static of(numerator: bigint, denominator = 1n): Fraction {
    const divisor = gcd(numerator, denominator) * (denominator < 0n ? -1n : 1n);
    return new Fraction(numerator / divisor, denominator / divisor);
  }

  /** The number that is written in the JSON text, not the nearest double. */
  static from(value: number): Fraction {
    const match = /^(-?\d+)(?:\.(\d+))?(?:e([+-]\d+))?$/.exec(String(value));
    if (!match) throw new UnsupportedNumberError(value);
    const decimals = match[2] ?? '';
    const digits = BigInt(match[1] + decimals);
    const exponent = Number(match[3] ?? 0) - decimals.length;
    return exponent >= 0
      ? Fraction.of(digits * 10n ** BigInt(exponent))
      : Fraction.of(digits, 10n ** BigInt(-exponent));
  }

  get isInteger(): boolean {
    return this.denominator === 1n;
  }

  compare(other: Fraction): number {
    const difference = this.numerator * other.denominator - other.numerator * this.denominator;
    return difference < 0n ? -1 : difference > 0n ? 1 : 0;
  }

  add(other: Fraction): Fraction {
    return Fraction.of(
      this.numerator * other.denominator + other.numerator * this.denominator,
      this.denominator * other.denominator);
  }

  subtract(other: Fraction): Fraction {
    return this.add(other.times(-1n));
  }

  times(factor: bigint): Fraction {
    return Fraction.of(this.numerator * factor, this.denominator);
  }

  /** The greatest integer that is not above this / other. */
  floorDiv(other: Fraction): bigint {
    return floorDiv(this.numerator * other.denominator, this.denominator * other.numerator);
  }

  isMultipleOf(other: Fraction): boolean {
    return (this.numerator * other.denominator) % (this.denominator * other.numerator) === 0n;
  }

  toString(): string {
    return this.isInteger ? `${this.numerator}` : `${this.numerator}/${this.denominator}`;
  }
}

export const ONE = Fraction.of(1n);

/** Least common multiple; null if there is no factor. */
function lcm(x: Fraction | null, y: Fraction | null): Fraction | null {
  if (!x || !y) return x ?? y;
  return Fraction.of(
    (x.numerator * y.numerator) / gcd(x.numerator, y.numerator),
    gcd(x.denominator, y.denominator));
}

/** An interval; null stands for an infinite bound. */
export class Interval {
  constructor(
    readonly lower: Fraction | null,
    readonly upper: Fraction | null,
    readonly lowerOpen = lower === null,
    readonly upperOpen = upper === null,
  ) {}

  get isEmpty(): boolean {
    if (!this.lower || !this.upper) return false;
    const order = this.lower.compare(this.upper);
    return order > 0 || (order === 0 && (this.lowerOpen || this.upperOpen));
  }

  contains(x: Fraction): boolean {
    const low = this.lower ? x.compare(this.lower) : 1;
    const high = this.upper ? x.compare(this.upper) : -1;
    return (low > 0 || (low === 0 && !this.lowerOpen)) && (high < 0 || (high === 0 && !this.upperOpen));
  }

  includes(other: Interval): boolean {
    return other.isEmpty
      || (Interval.compareLower(this, other) <= 0 && Interval.compareUpper(this, other) >= 0);
  }

  intersect(other: Interval): Interval {
    const low = Interval.compareLower(this, other) >= 0 ? this : other;
    const high = Interval.compareUpper(this, other) <= 0 ? this : other;
    return new Interval(low.lower, high.upper, low.lowerOpen, high.upperOpen);
  }

  /** The smallest interval that includes both, and the gap between them. */
  join(other: Interval): { joined: Interval; gap: Interval | null } {
    const low = Interval.compareLower(this, other) <= 0 ? this : other;
    const high = Interval.compareUpper(this, other) >= 0 ? this : other;
    const joined = new Interval(low.lower, high.upper, low.lowerOpen, high.upperOpen);
    const next = low === this ? other : this;
    if (!low.upper || !next.lower) return { joined, gap: null };
    const gap = new Interval(low.upper, next.lower, !low.upperOpen, !next.lowerOpen);
    return { joined, gap: gap.isEmpty ? null : gap };
  }

  complement(): Interval[] {
    if (this.isEmpty) return [new Interval(null, null)];
    const result = [];
    if (this.lower) result.push(new Interval(null, this.lower, true, !this.lowerOpen));
    if (this.upper) result.push(new Interval(this.upper, null, !this.upperOpen, true));
    return result;
  }

  private static compareLower(a: Interval, b: Interval): number {
    if (!a.lower || !b.lower) return Number(!!a.lower) - Number(!!b.lower);
    return a.lower.compare(b.lower) || Number(a.lowerOpen) - Number(b.lowerOpen);
  }

  private static compareUpper(a: Interval, b: Interval): number {
    if (!a.upper || !b.upper) return Number(!!b.upper) - Number(!!a.upper);
    return a.upper.compare(b.upper) || Number(b.upperOpen) - Number(a.upperOpen);
  }

  toString(): string {
    return `${this.lowerOpen ? '(' : '['}${this.lower ?? ''},${this.upper ?? ''}${this.upperOpen ? ')' : ']'}`;
  }
}

/**
 * The numbers in the interval that are multiples of factor, unless it is null,
 * but not multiples of any number in excluded.
 */
export class NumberSet {
  readonly excluded: readonly Fraction[];

  constructor(
    readonly interval: Interval,
    readonly factor: Fraction | null = null,
    excluded: readonly Fraction[] = [],
  ) {
    const unique = new Map(excluded.map((i) => [i.toString(), i]));
    this.excluded = [...unique.values()].sort((a, b) => a.compare(b));
  }

  private get factors(): Fraction[] {
    return this.factor ? [this.factor, ...this.excluded] : [...this.excluded];
  }

  contains(x: Fraction): boolean {
    return this.interval.contains(x)
      && (!this.factor || x.isMultipleOf(this.factor))
      && !this.excluded.some((i) => x.isMultipleOf(i));
  }

  meet(other: NumberSet): NumberSet {
    return new NumberSet(
      this.interval.intersect(other.interval),
      lcm(this.factor, other.factor),
      [...this.excluded, ...other.excluded]);
  }

  /** The complement as a list of sets. */
  complement(): NumberSet[] {
    const result = this.interval.complement().map((i) => new NumberSet(i));
    if (this.factor) result.push(new NumberSet(this.interval, null, [this.factor]));
    result.push(...this.excluded.map((i) => new NumberSet(this.interval, i)));
    return result;
  }

  get isEmpty(): boolean {
    return this.interval.isEmpty || this.isSubset([]);
  }

  /** Whether each number in this set is in at least one of the others. */
  isSubset(others: readonly NumberSet[]): boolean {
    // Between any two adjacent bounds, only the factors matter.
    const bounds = new Map<string, Fraction>();
    for (const { interval } of [this, ...others]) {
      if (interval.isEmpty) continue;
      for (const i of [interval.lower, interval.upper]) if (i) bounds.set(i.toString(), i);
    }
    const sorted = [...bounds.values()].sort((a, b) => a.compare(b));
    if (sorted.some((x) => this.contains(x) && !others.some((i) => i.contains(x)))) return false;
    const ends = [null, ...sorted, null];
    for (let i = 0; i + 1 < ends.length; i++) {
      const section = new Interval(ends[i], ends[i + 1], true, true);
      if (this.interval.includes(section)
        && !this.isSubsetWithin(section, others.filter((j) => j.interval.includes(section)))) return false;
    }
    return true;
  }

  private isSubsetWithin(section: Interval, others: readonly NumberSet[]): boolean {
    if (others.some((i) => !i.excluded.length
      && (!i.factor || (this.factor && this.factor.isMultipleOf(i.factor))))) return true;
    const all = [this, ...others].flatMap((i) => i.factors);
    // Almost all numbers are not a multiple of any of the factors.
    if (!this.factor && others.every((i) => i.factor)) return false;

    // All sets are periodic, so checking a single period is enough.
    const period = all.reduce((a, b) => lcm(a, b)!);
    const lower = section.lower ?? (section.upper ? section.upper.subtract(period) : period.times(-1n));
    const upper = !section.upper || section.upper.subtract(lower).compare(period) > 0
      ? lower.add(period) : section.upper;
    for (const factor of this.factor ? [this.factor] : all) {
      const first = lower.floorDiv(factor);
      const last = upper.floorDiv(factor) + 1n;
      for (let i = first; i <= last; i++) {
        if (i - first > MAX_CANDIDATES) return false;
        const x = factor.times(i);
        if (section.contains(x) && this.contains(x) && !others.some((j) => j.contains(x))) return false;
      }
    }
    return true;
  }

  toString(): string {
    return `${this.interval}%${this.factor ?? ''}!${this.excluded.join(',')}`;
  }
}
