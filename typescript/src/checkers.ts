/**
 * Canonical schemas, and the operations on them.
 *
 * During a call of the API, equal schemas are the same object. So they can be
 * compared by identity, and each of them remembers the results of operations.
 */

import { Automaton } from './automaton';
import {
  UnsupportedError, UnsupportedKeywordError, UnsupportedNegationError, UnsupportedRegexError,
} from './errors';
import { hasFormat, includes, areDisjoint, isConsistent, simplify } from './formats';
import { Fraction, Interval, NumberSet, ONE } from './numbers';
import { combine, Pattern } from './regex';

/** Assume that a union does not cover a schema if we need more cases. */
const MAX_CASES = 200;
/** Likewise for more dependencies than that, if they are relevant. */
const MAX_DEPENDENCIES = 6;
/** Negating the schema of each item is limited to that many. */
const MAX_NEGATED_ITEMS = 16;
/** Alternatives of a union are disregarded if there are more formats. */
const MAX_FORMATS = 8;

type Type = 'string' | 'integer' | 'number' | 'boolean' | 'null' | 'array' | 'object' | 'anyOf' | 'top' | 'bot';

let interned = new Map<string, Schema>();
let lastId = 0;
let depth = 0;

/** Share equal schemas during the outermost call. */
export function withMemo<T>(operation: () => T): T {
  if (depth === 0) interned = new Map();
  depth++;
  try {
    return operation();
  } finally {
    depth--;
    if (depth === 0) interned = new Map();
  }
}

function intern<T extends Schema>(type: Type, spec: unknown[], create: () => T): T {
  const key = JSON.stringify([type, ...spec]);
  let schema = interned.get(key);
  if (!schema) interned.set(key, schema = create());
  return schema as T;
}

/** JSON has no representation of infinity. */
function limit(value: number): number | null {
  return value === Infinity ? null : value;
}

function codePoints(value: string): number {
  let count = 0;
  for (const _ of value) count++;
  return count;
}

export abstract class Schema {
  readonly id = ++lastId;
  abstract readonly type: Type;
  /** Whether no value is known to comply. */
  readonly isBot: boolean = false;
  readonly isTop: boolean = false;
  private readonly meets = new Map<Schema, Schema>();
  private readonly subtypes = new Map<Schema, boolean>();
  private negated?: Schema;

  /** The members of a union. Any other schema is its only alternative. */
  readonly alternatives: readonly Schema[] = [this];

  meet(other: Schema): Schema {
    if (other.isTop || this === other) return this;
    if (this.isTop) return other;
    if (this.isBot || other.isBot) return BOT;
    let result = this.meets.get(other);
    if (!result) {
      result = other instanceof AnyOf ? other.meetWith(this) : this.meetWith(other);
      this.meets.set(other, result);
    }
    return result;
  }

  isSubtype(other: Schema): boolean {
    if (this.isBot || other.isTop || this === other) return true;
    if (other.isBot) return false;
    let result = this.subtypes.get(other);
    if (result === undefined) {
      result = this.isSubtypeOf(other);
      this.subtypes.set(other, result);
    }
    return result;
  }

  /** The complement. */
  negate(): Schema {
    return this.negated ??= this.computeComplement();
  }

  /** Neither side is trivial, and the other one is not a union. */
  protected abstract meetWith(other: Schema): Schema;
  /** Neither side is trivial, but the other one can be a union. */
  protected abstract isSubtypeOf(other: Schema): boolean;
  protected abstract computeComplement(): Schema;

  /** Whether a value complies, or null if this is unknown. */
  abstract accepts(value: unknown): boolean | null;

  /** A single schema of the same kind for the union of both, or null if there
   *  is none, or if it is not worth finding out. */
  merge(_other: Schema): Schema | null {
    return null;
  }

  /** An equivalent schema as far as only instances of the other one are
   *  concerned. It may be negatable if this schema is not. */
  relax(_other: Schema): Schema {
    return this;
  }
}

class Top extends Schema {
  readonly type = 'top';
  override readonly isTop = true;

  protected meetWith(other: Schema): Schema {
    return other;
  }

  override isSubtype(other: Schema): boolean {
    // The union of all types may still cover everything.
    return other.isTop || (other instanceof AnyOf && allTypes().every((i) => i.isSubtype(other)));
  }

  protected isSubtypeOf(other: Schema): boolean {
    return this.isSubtype(other);
  }

  protected computeComplement(): Schema {
    return BOT;
  }

  accepts(): boolean {
    return true;
  }
}

class Bot extends Schema {
  readonly type = 'bot';
  override readonly isBot = true;

  protected meetWith(): Schema {
    return this;
  }

  protected isSubtypeOf(): boolean {
    return true;
  }

  protected computeComplement(): Schema {
    return TOP;
  }

  accepts(): boolean {
    return false;
  }
}

export const TOP: Schema = new Top();
export const BOT: Schema = new Bot();

interface StringSpec {
  minLength?: number;
  maxLength?: number;
  pattern?: Pattern | null;
  /** Formats that all of the strings have. */
  required?: readonly string[];
  /** Formats that none of the strings has. */
  excluded?: readonly string[];
  /** All possible values, if they are known. */
  values?: readonly string[] | null;
}

export class StringSchema extends Schema {
  readonly type = 'string';
  override readonly isBot: boolean;

  private constructor(
    readonly minLength: number,
    readonly maxLength: number,
    readonly pattern: Pattern | null,
    readonly required: readonly string[],
    readonly excluded: readonly string[],
    readonly values: readonly string[] | null,
  ) {
    super();
    // Strings can also be uninhabited because of their pattern. But this is
    // deferred to the actual subtype check for performance.
    this.isBot = minLength > maxLength;
  }

  static of(spec: StringSpec = {}): StringSchema {
    const { minLength = 0, maxLength = Infinity, values = null } = spec;
    const pattern = values ? Pattern.literals(values) : spec.pattern ?? null;
    const { required, excluded } = simplify(spec.required ?? [], spec.excluded ?? []);
    return intern('string', [minLength, limit(maxLength), pattern?.key, required, excluded, values], () =>
      new StringSchema(minLength, maxLength, pattern, required, excluded, values));
  }

  get hasFormats(): boolean {
    return this.required.length > 0 || this.excluded.length > 0;
  }

  protected meetWith(other: Schema): Schema {
    if (!(other instanceof StringSchema)) return BOT;
    const required = [...this.required, ...other.required];
    const excluded = [...this.excluded, ...other.excluded];
    if (!isConsistent(required, excluded)) return BOT;
    // Testing the values is cheaper than automata.
    if (this.values) return this.restrict(other, required, excluded);
    if (other.values) return other.restrict(this, required, excluded);
    const pattern = Pattern.meet(this.pattern, other.pattern);
    if (pattern && this.pattern !== other.pattern && this.pattern && other.pattern
      && pattern.automaton.isEmpty) return BOT;
    return StringSchema.of({
      minLength: Math.max(this.minLength, other.minLength),
      maxLength: Math.min(this.maxLength, other.maxLength),
      pattern, required, excluded,
    });
  }

  /** The values that comply with another schema. The given formats are those of
   *  both. */
  private restrict(other: StringSchema, required: string[], excluded: string[]): Schema {
    let isUnknown = false;
    const values = this.values!.filter((i) => {
      const result = other.test(i, this.required, this.excluded);
      isUnknown ||= result === null;
      return result !== false;
    });
    if (!values.length) return BOT;
    return StringSchema.of(this.hasFormats || isUnknown ? { values, required, excluded } : { values });
  }

  override merge(other: Schema): Schema | null {
    if (!(other instanceof StringSchema) || this.hasFormats || other.hasFormats) return null;
    if (!this.pattern && !other.pattern) {
      if (this.minLength - 1 > other.maxLength || other.minLength - 1 > this.maxLength) return null;
      return StringSchema.of({
        minLength: Math.min(this.minLength, other.minLength),
        maxLength: Math.max(this.maxLength, other.maxLength),
      });
    }
    if ([this, other].some((i) => i.minLength > 0 || i.maxLength !== Infinity || i.pattern?.isOpaque)) return null;
    if (this.values && other.values) {
      return StringSchema.of({ values: [...new Set([...this.values, ...other.values])].sort() });
    }
    return StringSchema.of({ pattern: Pattern.join(this.pattern, other.pattern) });
  }

  accepts(value: unknown): boolean | null {
    return typeof value === 'string' && this.test(value);
  }

  /** Whether a string complies, which is known to have the required formats,
   *  but not the excluded ones. */
  private test(value: string, required: readonly string[] = [], excluded: readonly string[] = []): boolean | null {
    const length = codePoints(value);
    if (length < this.minLength || length > this.maxLength || !(this.pattern?.test(value) ?? true)) return false;
    let result: boolean | null = true;
    for (const [names, expected] of [[this.required, true], [this.excluded, false]] as const) {
      for (const name of names) {
        let actual: boolean | null;
        if (required.some((i) => includes(name, i))) actual = true;
        else if (excluded.some((i) => includes(i, name)) || required.some((i) => areDisjoint(i, name))) actual = false;
        else actual = hasFormat(value, name);
        if (actual === null) result = null;
        else if (actual !== expected) return false;
      }
    }
    return result;
  }

  protected isSubtypeOf(other: Schema): boolean {
    const others = other.alternatives.filter((i) => i instanceof StringSchema);
    if (this.values) {
      return this.values.every((value) => others.some((i) => i.test(value, this.required, this.excluded)));
    }

    // Several alternatives can cover the strings together.
    let unsupported: UnsupportedError | undefined;
    for (const active of this.casesByFormat(others)) {
      if (active.some((i) => i.minLength <= this.minLength && i.maxLength >= this.maxLength
        && (!i.pattern || i.pattern === this.pattern))) continue;
      if (!active.length) return false;
      const supported = active.filter((i) => !i.pattern?.isOpaque);
      if (this.isCoveredBy(supported)) continue;
      if (supported.length === active.length) return false;
      unsupported = new UnsupportedRegexError(active.find((i) => i.pattern?.isOpaque)!.pattern!.key.slice(1));
    }
    if (unsupported) throw unsupported;
    return true;
  }

  /** The alternatives whose formats comply, for each combination of formats
   *  that strings of this schema can have. */
  private* casesByFormat(others: readonly StringSchema[]): Generator<StringSchema[]> {
    let names = new Set<string>();
    const considered: StringSchema[] = [];
    for (const i of others) {
      const required = new Set([...names, ...i.required, ...i.excluded]);
      if (required.size <= MAX_FORMATS) {
        names = required;
        considered.push(i);
      }
    }
    const all = [...names];
    for (let bits = 0; bits < 2 ** all.length; bits++) {
      const required = all.filter((_, i) => !(bits & (1 << i)));
      const excluded = all.filter((_, i) => bits & (1 << i));
      if (isConsistent([...required, ...this.required], [...excluded, ...this.excluded])) {
        yield considered.filter((i) => i.required.every((j) => required.includes(j))
          && i.excluded.every((j) => excluded.includes(j)));
      }
    }
  }

  /** Try some strings, as automata of long patterns are expensive. */
  private hasSimpleCounterexample(others: readonly StringSchema[]): boolean {
    const isPossible = (value: string, length: number, schema: StringSchema): boolean =>
      length >= schema.minLength && length <= schema.maxLength && (schema.pattern?.test(value) ?? true);
    return ['', 'a', '0', ' ', '-', 'A b'].some((start) => {
      const value = start.padEnd(Math.min(this.minLength, 1000), start.slice(-1) || 'a');
      return isPossible(value, value.length, this) && !others.some((i) => isPossible(value, value.length, i));
    });
  }

  private isCoveredBy(others: readonly StringSchema[]): boolean {
    if (this.hasSimpleCounterexample(others)) return false;
    // Between any two adjacent bounds, only the patterns matter.
    const starts = [...new Set([this.minLength, ...others.flatMap((i) => [i.minLength, i.maxLength + 1])])]
      .filter((i) => i >= this.minLength && i <= this.maxLength && i !== Infinity).sort((a, b) => a - b);
    return starts.every((start, index) => {
      const end = index + 1 < starts.length ? starts[index + 1] - 1 : this.maxLength;
      const active = others.filter((i) => i.minLength <= start && i.maxLength >= start);
      if (active.some((i) => !i.pattern)) return true;
      const patterns = active.map((i) => i.pattern!);
      return combine(() => {
        const all = this.pattern?.automaton ?? Automaton.EVERYTHING;
        const uncovered = patterns.reduce((rest, i) => rest.difference(i.automaton), all);
        return !uncovered.acceptsLength(start, end);
      }, ...patterns);
    });
  }

  protected computeComplement(): Schema {
    const negated: Schema[] = allTypes('string');
    if (this.minLength > 0) negated.push(StringSchema.of({ maxLength: this.minLength - 1 }));
    if (this.maxLength !== Infinity) negated.push(StringSchema.of({ minLength: this.maxLength + 1 }));
    const pattern = this.pattern?.complement();
    if (pattern && !pattern.automaton.isEmpty) negated.push(StringSchema.of({ pattern }));
    negated.push(...this.required.map((i) => StringSchema.of({ excluded: [i] })));
    negated.push(...this.excluded.map((i) => StringSchema.of({ required: [i] })));
    return anyOf(negated);
  }
}

/** Integers and numbers. */
export class NumericSchema extends Schema {
  readonly type: 'integer' | 'number';

  private constructor(readonly numbers: NumberSet) {
    super();
    this.type = numbers.factor?.isInteger ? 'integer' : 'number';
  }

  static of(numbers: NumberSet): Schema {
    if (numbers.isEmpty) return BOT;
    return intern('number', [numbers.toString()], () => new NumericSchema(numbers));
  }

  protected meetWith(other: Schema): Schema {
    return other instanceof NumericSchema ? NumericSchema.of(this.numbers.meet(other.numbers)) : BOT;
  }

  override merge(other: Schema): Schema | null {
    if (!(other instanceof NumericSchema)) return null;
    const [a, b] = [this.numbers, other.numbers];
    if (b.interval.includes(a.interval) && a.isSubset([b])) return other;
    if (a.interval.includes(b.interval) && b.isSubset([a])) return this;
    if (`${a.factor}` !== `${b.factor}` || a.excluded.join() !== b.excluded.join()) return null;
    const { joined, gap } = a.interval.join(b.interval);
    if (gap) {
      // There may be a gap without any multiple of the factor.
      if (!a.factor || gap.upper!.subtract(gap.lower!).compare(a.factor) > 0
        || !new NumberSet(gap, a.factor).isEmpty) return null;
    }
    return NumericSchema.of(new NumberSet(joined, a.factor, a.excluded));
  }

  accepts(value: unknown): boolean {
    return typeof value === 'number' && this.numbers.contains(Fraction.from(value));
  }

  protected isSubtypeOf(other: Schema): boolean {
    // A set of numbers can be covered by several alternatives together.
    return this.numbers.isSubset(other.alternatives.flatMap((i) => (i instanceof NumericSchema ? [i.numbers] : [])));
  }

  protected computeComplement(): Schema {
    return anyOf([...allTypes('number'), ...this.numbers.complement().map((i) => NumericSchema.of(i))]);
  }
}

export class BooleanSchema extends Schema {
  readonly type = 'boolean';

  private constructor(readonly values: readonly boolean[]) {
    super();
  }

  static of(...values: boolean[]): Schema {
    const unique = [false, true].filter((i) => values.includes(i));
    return unique.length ? intern('boolean', unique, () => new BooleanSchema(unique)) : BOT;
  }

  protected meetWith(other: Schema): Schema {
    return other instanceof BooleanSchema ? BooleanSchema.of(...this.values.filter((i) => other.values.includes(i))) : BOT;
  }

  override merge(other: Schema): Schema | null {
    return other instanceof BooleanSchema ? BooleanSchema.of(...this.values, ...other.values) : null;
  }

  accepts(value: unknown): boolean {
    return this.values.includes(value as boolean);
  }

  protected isSubtypeOf(other: Schema): boolean {
    return this.values.every((i) => other.accepts(i));
  }

  protected computeComplement(): Schema {
    return anyOf([...allTypes('boolean'), BooleanSchema.of(...[true, false].filter((i) => !this.values.includes(i)))]);
  }
}

export class NullSchema extends Schema {
  readonly type = 'null';

  static of(): Schema {
    return intern('null', [], () => new NullSchema());
  }

  protected meetWith(other: Schema): Schema {
    return other instanceof NullSchema ? this : BOT;
  }

  accepts(value: unknown): boolean {
    return value === null;
  }

  protected isSubtypeOf(other: Schema): boolean {
    return other.alternatives.some((i) => i instanceof NullSchema);
  }

  protected computeComplement(): Schema {
    return anyOf(allTypes('null'));
  }
}

/** Whether the alternatives cover an array or object schema together. */
function isCoveredByUnion(schema: Composite, all: readonly Schema[]): boolean {
  let count = 0;

  function isCovered(rest: Composite, alternatives: readonly Composite[]): boolean {
    if (count++ > MAX_CASES) return false;
    if (alternatives.some((i) => rest.isSubtypeOfSingle(i))) return true;
    try {
      return isCoveredByCases(rest, alternatives);
    } catch (e) {
      if (e instanceof UnsupportedError) return false;
      throw e;
    }
  }

  function isCoveredByCases(rest: Composite, alternatives: readonly Composite[]): boolean {
    const relevant = alternatives.filter((i) => !rest.meet(i).isBot);
    if (relevant.length < 2) return false;
    // Consider what remains without one of the alternatives.
    for (const i of relevant) {
      let complement: Schema;
      try {
        complement = i.relax(rest).negate();
      } catch (e) {
        if (e instanceof UnsupportedError) continue;
        throw e;
      }
      const others = relevant.filter((j) => j !== i);
      // The first case that is not covered decides.
      return complement.alternatives.filter((j) => j.type === rest.type).every((j) => {
        const remaining = rest.meet(j);
        return remaining.isBot || remaining.alternatives.every((k) => isCovered(k as Composite, others));
      });
    }
    return false;
  }

  return isCovered(schema, all.filter((i): i is Composite => i.type === schema.type));
}

abstract class Composite extends Schema {
  /** Like isSubtype, but both are of the same type. */
  abstract isSubtypeOfSingle(other: Composite): boolean;

  protected isSubtypeOf(other: Schema): boolean {
    if (other instanceof AnyOf) return isCoveredByUnion(this, other.alternatives);
    return other.type === this.type && this.isSubtypeOfSingle(other as Composite);
  }
}

/** How many items at least and at most comply with a schema. */
type Contained = readonly [schema: Schema, min: number, max: number];

interface ArraySpec {
  minItems?: number;
  maxItems?: number;
  uniqueItems?: boolean;
  /** The first items may have individual schemas. */
  firstItems?: readonly Schema[];
  otherItems?: Schema;
  contains?: readonly Contained[];
}

/** Express what an array contains by other keywords if possible, and merge the
 *  constraints for the same schema. */
function simplifyContains(spec: ArraySpec): ArraySpec {
  let { minItems = 0, maxItems = Infinity, firstItems = [], otherItems = TOP } = spec;
  const contains = new Map<Schema, readonly [number, number]>();
  for (const [schema, min, max] of spec.contains ?? []) {
    if (schema.isTop) {
      minItems = Math.max(minItems, min);
      maxItems = Math.min(maxItems, max);
      continue;
    }
    if (max === 0 && min === 0) {
      const others = tryTo(() => schema.negate());
      if (others) {
        firstItems = firstItems.map((i) => i.meet(others));
        otherItems = otherItems.meet(others);
        continue;
      }
    }
    const [otherMin, otherMax] = contains.get(schema) ?? [0, Infinity];
    contains.set(schema, [Math.max(min, otherMin), Math.min(max, otherMax)]);
  }
  return {
    ...spec, minItems, maxItems, firstItems, otherItems,
    contains: [...contains].map(([schema, [min, max]]) => [schema, min, max] as const)
      .filter(([, min, max]) => min > 0 || max !== Infinity).sort(([a], [b]) => a.id - b.id),
  };
}

/** The result of an operation, or null if it is not supported. */
function tryTo<T>(operation: () => T): T | null {
  try {
    return operation();
  } catch (e) {
    if (e instanceof UnsupportedError) return null;
    throw e;
  }
}

export class ArraySchema extends Composite {
  readonly type = 'array';
  override readonly isBot: boolean;

  private constructor(
    readonly minItems: number,
    /** Without the limit that results from what it contains. */
    private readonly declaredMinItems: number,
    readonly maxItems: number,
    /** Without the limit that results from the schemas of the items. */
    private readonly declaredMaxItems: number,
    readonly uniqueItems: boolean,
    readonly firstItems: readonly Schema[],
    readonly otherItems: Schema,
    private readonly contains: readonly Contained[],
  ) {
    super();
    this.isBot = minItems > maxItems || contains.some((i) => tryTo(() => this.isContradictory(...i)));
  }

  static of(spec: ArraySpec = {}): ArraySchema {
    const { minItems: declaredMin = 0, maxItems: declared = Infinity, firstItems = [], otherItems = TOP, contains = [] } =
      spec.contains?.length ? simplifyContains(spec) : spec;
    const minItems = Math.max(declaredMin, ...contains.map(([, min]) => min));
    // Arrays must end before the first impossible item.
    const end = [...firstItems, otherItems].findIndex((i) => i.isBot);
    const maxItems = Math.min(declared, end < 0 ? Infinity : end);
    const uniqueItems = (spec.uniqueItems ?? false) && maxItems > 1;
    return intern('array', [
      declaredMin, limit(declared), uniqueItems, firstItems.map((i) => i.id), otherItems.id,
      contains.map(([schema, min, max]) => [schema.id, min, limit(max)]),
    ], () => new ArraySchema(
      minItems, declaredMin, maxItems, declared, uniqueItems, firstItems, otherItems, contains));
  }

  /** How many of the items before the given end satisfy a predicate on their
   *  schemas. */
  private countItems(end: number, predicate: (schema: Schema) => boolean): number {
    const first = this.firstItems.slice(0, end);
    const count = first.filter(predicate).length;
    return end > first.length && predicate(this.otherItems) ? count + end - first.length : count;
  }

  /** Whether arrays cannot contain that many items. */
  private isContradictory(schema: Schema, min: number, max: number): boolean {
    return min > max
      || this.countItems(this.maxItems, (i) => !i.meet(schema).isBot) < min
      || (max !== Infinity && this.countItems(this.minItems, (i) => i.isSubtype(schema)) > max)
      || this.contains.some(([other, , otherMax]) => min > otherMax && schema.isSubtype(other));
  }

  /** Whether the number of items that comply with the schema is known to be
   *  within the limits. */
  private isContaining(schema: Schema, min: number, max: number): boolean {
    // An item that has to exist also complies with one of these.
    const possible = anyOf([...this.firstItems, this.otherItems]);
    return (this.contains.some(([other, otherMin]) => otherMin >= min && other.meet(possible).isSubtype(schema))
        || this.countItems(this.minItems, (i) => i.isSubtype(schema)) >= min)
      && (max === Infinity
        || this.contains.some(([other, , otherMax]) => otherMax <= max && schema.meet(possible).isSubtype(other))
        || this.countItems(this.maxItems, (i) => !i.meet(schema).isBot) <= max);
  }

  itemAt(index: number): Schema {
    return this.firstItems[index] ?? this.otherItems;
  }

  protected meetWith(other: Schema): Schema {
    if (!(other instanceof ArraySchema)) return BOT;
    let maxItems = Math.min(this.maxItems, other.maxItems);
    const firstItems: Schema[] = [];
    const count = Math.max(this.firstItems.length, other.firstItems.length);
    for (let i = 0; i < count && i < maxItems; i++) {
      const item = this.itemAt(i).meet(other.itemAt(i));
      if (item.isBot) maxItems = i;
      else firstItems.push(item);
    }
    let otherItems = TOP;
    if (maxItems > firstItems.length) {
      otherItems = this.otherItems.meet(other.otherItems);
      if (otherItems.isBot) {
        maxItems = firstItems.length;
        otherItems = TOP;
      }
    }
    return ArraySchema.of({
      minItems: Math.max(this.declaredMinItems, other.declaredMinItems),
      maxItems, firstItems, otherItems,
      contains: [...this.contains, ...other.contains],
      uniqueItems: this.uniqueItems || other.uniqueItems,
    });
  }

  isSubtypeOfSingle(other: Composite): boolean {
    if (!(other instanceof ArraySchema)) return false;
    if (this.minItems < other.minItems || this.maxItems > other.maxItems) return false;
    if (other.uniqueItems && !this.uniqueItems && this.maxItems > 1) return false;
    if (!other.contains.every((i) => this.isContaining(...i))) return false;
    // One more, to also compare the schemas of all other items.
    const count = Math.max(this.firstItems.length, other.firstItems.length) + 1;
    for (let i = 0; i < count && i < this.maxItems; i++) {
      if (!this.itemAt(i).isSubtype(other.itemAt(i))) return false;
    }
    return true;
  }

  override relax(other: Schema): Schema {
    if (!(other instanceof ArraySchema)) return this;
    const count = this.firstItems.length;
    const others = [...other.firstItems.slice(count), other.otherItems];
    return ArraySchema.of({
      minItems: this.declaredMinItems,
      maxItems: this.declaredMaxItems,
      contains: this.contains,
      uniqueItems: this.uniqueItems,
      firstItems: this.firstItems.map((item, i) => item.relax(other.itemAt(i))),
      otherItems: others.every((i) => i.isSubtype(this.otherItems)) ? TOP : this.otherItems,
    });
  }

  accepts(value: unknown): boolean | null {
    if (!Array.isArray(value) || value.length < this.minItems || value.length > this.maxItems) return false;
    if (this.uniqueItems && value.some((i, index) => value.slice(0, index).some((j) => isEqual(i, j)))) return false;
    return all([
      ...value.map((item, i) => this.itemAt(i).accepts(item)),
      ...this.contains.map(([schema, min, max]) => {
        const results = value.map((i) => schema.accepts(i));
        const certain = results.filter((i) => i).length;
        const possible = results.filter((i) => i !== false).length;
        if (certain > max || possible < min) return false;
        return certain >= min && possible <= max ? true : null;
      })]);
  }

  protected computeComplement(): Schema {
    // Beyond maxItems, the schemas of items do not matter.
    const count = this.otherItems.isTop ? this.firstItems.length : this.maxItems;
    if (this.uniqueItems || count > MAX_NEGATED_ITEMS) throw new UnsupportedNegationError('array');
    const negated: Schema[] = allTypes('array');
    if (this.declaredMinItems > 0) negated.push(ArraySchema.of({ maxItems: this.declaredMinItems - 1 }));
    if (this.maxItems !== Infinity) negated.push(ArraySchema.of({ minItems: this.maxItems + 1 }));
    for (let i = 0; i < Math.min(count, this.maxItems); i++) {
      if (this.itemAt(i).isTop) continue;
      negated.push(ArraySchema.of({
        firstItems: [...Array<Schema>(i).fill(TOP), this.itemAt(i).negate()], minItems: i + 1,
      }));
    }
    for (const [schema, min, max] of this.contains) {
      if (min > 0) negated.push(ArraySchema.of({ contains: [[schema, 0, min - 1]] }));
      if (max !== Infinity) negated.push(ArraySchema.of({ contains: [[schema, max + 1, Infinity]] }));
    }
    return anyOf(negated);
  }
}

interface ObjectSpec {
  properties?: ReadonlyMap<string, Schema>;
  patternProperties?: ReadonlyMap<Pattern, Schema>;
  additionalProperties?: Schema;
  required?: Iterable<string>;
  minProperties?: number;
  maxProperties?: number;
  /** What applies to the whole object if there is the given property. */
  dependencies?: ReadonlyMap<string, Schema>;
}

export class ObjectSchema extends Composite {
  readonly type = 'object';
  override readonly isBot: boolean;
  readonly properties: ReadonlyMap<string, Schema>;
  readonly patternProperties: ReadonlyMap<Pattern, Schema>;
  readonly additionalProperties: Schema;
  readonly required: ReadonlySet<string>;
  readonly minProperties: number;
  readonly maxProperties: number;
  /** Without the limit that results from required properties. */
  private readonly declaredMinProperties: number;
  /** Without the limit that results from the schemas of the properties. */
  private readonly declaredMaxProperties: number;
  readonly dependencies: ReadonlyMap<string, Schema>;
  private readonly patterns: readonly Pattern[];
  private readonly schemas = new Map<string, Schema>();

  private constructor(spec: Required<ObjectSpec>) {
    super();
    this.properties = spec.properties;
    this.patternProperties = spec.patternProperties;
    this.patterns = [...spec.patternProperties.keys()];
    this.additionalProperties = spec.additionalProperties;
    this.required = new Set(spec.required);
    this.dependencies = spec.dependencies;
    this.declaredMinProperties = spec.minProperties;
    this.minProperties = Math.max(spec.minProperties, this.required.size);
    let maxProperties = this.declaredMaxProperties = spec.maxProperties;
    if (this.additionalProperties.isBot && [...this.patternProperties.values()].every((i) => i.isBot)) {
      // Only the explicitly listed properties can occur.
      const possible = [...this.properties.keys()].filter((i) => !this.schemaFor(i).isBot);
      maxProperties = Math.min(maxProperties, possible.length);
    }
    this.maxProperties = maxProperties;
    this.isBot = this.minProperties > this.maxProperties
      || [...this.required].some((i) => this.schemaFor(i).isBot);
  }

  static of(spec: ObjectSpec = {}): ObjectSchema {
    const all: Required<ObjectSpec> = {
      properties: spec.properties ?? new Map(),
      patternProperties: spec.patternProperties ?? new Map(),
      additionalProperties: spec.additionalProperties ?? TOP,
      required: [...new Set(spec.required)].sort(),
      minProperties: spec.minProperties ?? 0,
      maxProperties: spec.maxProperties ?? Infinity,
      dependencies: spec.dependencies ?? new Map(),
    };
    const entries = (map: ReadonlyMap<string, Schema>): unknown[] =>
      [...map].map(([key, { id }]) => [key, id] as const).sort(([a], [b]) => (a < b ? -1 : 1));
    return intern('object', [
      entries(all.properties), entries(new Map([...all.patternProperties].map(([k, v]) => [k.key, v]))),
      all.additionalProperties.id, all.required, all.minProperties, limit(all.maxProperties), entries(all.dependencies),
    ], () => new ObjectSchema(all));
  }

  private with(changes: ObjectSpec): ObjectSchema {
    return ObjectSchema.of({ ...this, maxProperties: this.declaredMaxProperties, ...changes });
  }

  /** All the schemas that the value of a property has to adhere to. */
  private schemasFor(key: string): Schema[] {
    const result = this.patterns.filter((i) => i.matches(key)).map((i) => this.patternProperties.get(i)!);
    const property = this.properties.get(key);
    if (property) result.push(property);
    return result.length ? result : [this.additionalProperties];
  }

  schemaFor(key: string): Schema {
    let schema = this.schemas.get(key);
    if (!schema) this.schemas.set(key, schema = allOf(this.schemasFor(key)));
    return schema;
  }

  /** The schema of properties that are not listed explicitly, and whose key
   *  matches exactly the patterns with the given indices. */
  private schemaForPatterns(indices: readonly number[]): Schema {
    if (!indices.length) return this.additionalProperties;
    return allOf(indices.map((i) => this.patternProperties.get(this.patterns[i])!));
  }

  /** Whether there are patterns that the other side does not know, except for
   *  the given ones. */
  private hasOtherKeysThan(other: ObjectSchema, except: ReadonlyMap<Pattern, Schema>): boolean {
    return this.patterns.some((i) => !other.patternProperties.has(i) && !except.has(i));
  }

  protected meetWith(other: Schema): Schema {
    if (!(other instanceof ObjectSchema)) return BOT;

    // The schemas of all matching patterns apply in addition to those of
    // properties, so they can simply be merged. But a property that is only
    // known to one side can be an additional one to the other.
    const properties = new Map<string, Schema>();
    for (const key of [...this.properties.keys(), ...other.properties.keys()]) {
      if (!properties.has(key)) properties.set(key, this.schemaFor(key).meet(other.schemaFor(key)));
    }
    let patternProperties = joinMaps(this.patternProperties, other.patternProperties);
    // What is forbidden on one side remains forbidden.
    const forbidden = new Map([...patternProperties].filter(([, i]) => i.isBot));
    if ([[this, other], [other, this]].some(([a, b]) =>
      !a.additionalProperties.isTop && b.hasOtherKeysThan(a, forbidden))) {
      // A key matching a pattern of only one side is an additional property of
      // the other one, which restricts it.
      patternProperties = forbidden;
      for (const { keys, indices, otherIndices } of partitionKeys(this, other, false)) {
        if (!indices.length && !otherIndices.length) continue;
        const rest = combine(() => keys.difference(
          Automaton.literals([...properties.keys()].filter((i) => keys.accepts(i)))));
        const pattern = Pattern.fromAutomaton(rest);
        if (rest.isEmpty || patternProperties.has(pattern)) continue;
        patternProperties.set(
          pattern, this.schemaForPatterns(indices).meet(other.schemaForPatterns(otherIndices)));
      }
    }
    const result = ObjectSchema.of({
      properties, patternProperties,
      additionalProperties: this.additionalProperties.meet(other.additionalProperties),
      required: [...this.required, ...other.required],
      minProperties: Math.max(this.minProperties, other.minProperties),
      maxProperties: Math.min(this.declaredMaxProperties, other.declaredMaxProperties),
      dependencies: joinMaps(this.dependencies, other.dependencies),
    });
    // Usually, the names still imply the same limit.
    const maxProperties = Math.min(this.maxProperties, other.maxProperties);
    return result.maxProperties <= maxProperties ? result : result.with({ maxProperties });
  }

  /** Each key that can occur must have a schema that is a subtype of all the
   *  schemas for this key on the other side. */
  isSubtypeOfSingle(other: Composite): boolean {
    if (!(other instanceof ObjectSchema)) return false;
    if (this.dependencies.size || other.dependencies.size) return this.isSubtypeWithDependencies(other);
    if ([...other.required].some((i) => !this.required.has(i))) return false;
    // The names and required properties imply the other limits.
    if (this.minProperties < other.declaredMinProperties
      || this.maxProperties > other.declaredMaxProperties) return false;
    const isKeySubtype = (key: string): boolean => {
      const schema = this.schemaFor(key);
      return other.schemasFor(key).every((i) => schema.isSubtype(i));
    };
    if (![...this.required].every(isKeySubtype)) return false;
    // There may be no room for any optional property.
    if (this.maxProperties <= this.required.size) return true;
    const names = new Set([...this.properties.keys(), ...other.properties.keys()]);
    return [...names].every(isKeySubtype) && this.isSubtypeForOtherKeys(other, names);
  }

  /** Whether the schemas for all but the given keys are subtypes. */
  private isSubtypeForOtherKeys(other: ObjectSchema, names: ReadonlySet<string>): boolean {
    // Avoid comparing patterns if possible.
    const [schemas, others] = [this, other].map((i) => [i.additionalProperties, ...i.patternProperties.values()]);
    if (schemas.every((i) => others.every((j) => i.isSubtype(j)))) return true;
    return partitionKeys(this, other).every(({ keys, indices, otherIndices }) =>
      this.schemaForPatterns(indices).isSubtype(other.schemaForPatterns(otherIndices))
      || combine(() => keys.acceptsOnly(names)));
  }

  private isSubtypeWithDependencies(other: ObjectSchema): boolean {
    const resolved = this.resolveDependencies();
    if (resolved !== this) return resolved.isSubtype(other);

    // Whenever the other side has a dependency, this one has to comply with it.
    for (const [key, schema] of other.dependencies) {
      if (this.dependencies.get(key)?.isSubtype(schema)) continue;
      if (!this.withProperty(key).alternatives.every((i) => i.isSubtype(schema))) return false;
    }

    // All dependencies of this side are about optional properties. Usually,
    // they do not matter. Otherwise, distinguish whether there is one.
    const rest = other.with({ dependencies: new Map() });
    if (this.with({ dependencies: new Map() }).isSubtype(rest)) return true;
    if (!this.dependencies.size || this.dependencies.size > MAX_DEPENDENCIES) return false;
    const [[key], ...remaining] = this.dependencies;
    return this.with({ dependencies: new Map(remaining) })
      .meet(ObjectSchema.of({ properties: new Map([[key, BOT]]) })).isSubtype(rest)
      && this.withProperty(key).isSubtype(rest);
  }

  /** Apply the dependencies of all required properties. The remaining ones are
   *  only about optional properties. */
  private resolveDependencies(): Schema {
    const applicable = [...this.dependencies].filter(([key]) => this.required.has(key));
    if (!applicable.length) return this;
    const remaining = [...this.dependencies].filter(([key]) => !this.required.has(key));
    const result = applicable.reduce<Schema>(
      (rest, [, schema]) => rest.meet(schema), this.with({ dependencies: new Map(remaining) }));
    // There may be more required properties now.
    return anyOf(result.alternatives.flatMap((i) => (i instanceof ObjectSchema ? [i.resolveDependencies()] : [])));
  }

  private withProperty(key: string): Schema {
    return this.meet(ObjectSchema.of({ required: [key] }));
  }

  override relax(other: Schema): Schema {
    if (!(other instanceof ObjectSchema)) return this;
    const properties = new Map([...this.properties].map(([k, v]) => [k, v.relax(other.schemaFor(k))]));
    return this.with({ properties }).relaxOtherKeys(other);
  }

  private relaxOtherKeys(other: ObjectSchema): Schema {
    if (!this.patternProperties.size && this.additionalProperties.isTop) return this;
    const names = new Set([...this.properties.keys(), ...other.properties.keys()]);
    if (!other.isSubtypeForOtherKeys(this, names)) return this;
    // All the other keys that the other side allows comply with this schema.
    return this.with({
      properties: new Map([...names].map((i) => [i, this.schemaFor(i)])),
      patternProperties: new Map(), additionalProperties: TOP,
    });
  }

  accepts(value: unknown): boolean | null {
    if (!isObject(value)) return false;
    const keys = Object.keys(value);
    if (keys.length < this.minProperties || keys.length > this.maxProperties) return false;
    if ([...this.required].some((i) => !Object.hasOwn(value, i))) return false;
    return all([
      ...keys.map((i) => this.schemaFor(i).accepts(value[i])),
      ...[...this.dependencies].filter(([i]) => Object.hasOwn(value, i)).map(([, i]) => i.accepts(value))]);
  }

  protected computeComplement(): Schema {
    if (this.patternProperties.size || !this.additionalProperties.isTop) throw new UnsupportedNegationError('object');
    const negated: Schema[] = allTypes('object');
    // Otherwise, a required property is missing.
    if (this.minProperties > this.required.size) {
      negated.push(ObjectSchema.of({ maxProperties: this.minProperties - 1 }));
    }
    if (this.declaredMaxProperties !== Infinity) {
      negated.push(ObjectSchema.of({ minProperties: this.declaredMaxProperties + 1 }));
    }
    for (const key of this.required) negated.push(ObjectSchema.of({ properties: new Map([[key, BOT]]) }));
    for (const [key, schema] of this.properties) {
      if (!schema.isTop) {
        negated.push(ObjectSchema.of({ properties: new Map([[key, schema.negate()]]), required: [key] }));
      }
    }
    for (const [key, schema] of this.dependencies) {
      negated.push(ObjectSchema.of({ required: [key] }).meet(schema.negate()));
    }
    return anyOf(negated);
  }
}

function joinMaps<K>(a: ReadonlyMap<K, Schema>, b: ReadonlyMap<K, Schema>): Map<K, Schema> {
  const result = new Map(a);
  for (const [key, schema] of b) result.set(key, result.get(key)?.meet(schema) ?? schema);
  return result;
}

interface KeyGroup { keys: Automaton; indices: readonly number[]; otherIndices: readonly number[] }

/**
 * Partition all possible keys by the patterns they match. This includes the
 * keys in properties, as excluding many of them in advance would be expensive.
 *
 * Keys that the first schema forbids are left out. Alternatively, all patterns
 * that only forbid keys are ignored.
 */
function partitionKeys(a: ObjectSchema, b: ObjectSchema, includeForbidden = true): KeyGroup[] {
  const patterns = new Map<Pattern, [number[], number[]]>();
  [a, b].forEach((schema, side) => {
    [...schema.patternProperties].forEach(([pattern, { isBot }], index) => {
      if (isBot && !includeForbidden) return;
      const indices = patterns.get(pattern) ?? [[], []];
      indices[side].push(index);
      patterns.set(pattern, indices);
    });
  });
  let parts: KeyGroup[] = [{ keys: Automaton.EVERYTHING, indices: [], otherIndices: [] }];
  for (const [pattern, [indices, otherIndices]] of patterns) {
    const isForbidden = indices.length > 0 && a.patternProperties.get(pattern)!.isBot;
    parts = combine(() => parts.flatMap((part) => [
      { ...part, keys: part.keys.difference(pattern.automaton) },
      ...(isForbidden ? [] : [{
        keys: part.keys.intersect(pattern.automaton),
        indices: [...part.indices, ...indices],
        otherIndices: [...part.otherIndices, ...otherIndices],
      }]),
    ]).filter(({ keys }) => !keys.isEmpty), pattern);
  }
  return parts;
}

/** The schema of objects all of whose keys comply with a schema. */
export function restrictNames(names: Schema): Schema {
  if (names.isTop) return ObjectSchema.of();
  const strings = names.alternatives.filter((i) => i instanceof StringSchema);
  if (strings.some((i) => i.hasFormats)) throw new UnsupportedKeywordError('propertyNames');
  if (strings.every((i) => i.values)) {
    return ObjectSchema.of({
      properties: new Map(strings.flatMap((i) => i.values!).map((i) => [i, TOP])),
      additionalProperties: BOT,
    });
  }
  if (strings.some((i) => !i.pattern && !i.minLength && i.maxLength === Infinity)) return ObjectSchema.of();
  const patterns = strings.flatMap((i) => i.pattern ?? []);
  const forbidden = combine(() => strings.reduce((rest, { pattern, minLength, maxLength }) => {
    const allowed = pattern?.automaton ?? Automaton.EVERYTHING;
    return rest.difference(minLength || maxLength !== Infinity
      ? allowed.intersect(Automaton.lengths(minLength, maxLength)) : allowed);
  }, Automaton.EVERYTHING), ...patterns);
  return ObjectSchema.of({ patternProperties: new Map([[Pattern.fromAutomaton(forbidden), BOT]]) });
}

export class AnyOf extends Schema {
  readonly type = 'anyOf';

  private constructor(override readonly alternatives: readonly Schema[]) {
    super();
  }

  /** The alternatives must neither be trivial nor unions. */
  static of(alternatives: readonly Schema[]): Schema {
    return intern('anyOf', alternatives.map((i) => i.id), () => new AnyOf(alternatives));
  }

  override meetWith(other: Schema): Schema {
    const isCovered = (schema: Schema, others: readonly Schema[]): boolean => {
      try {
        return others.some((i) => i.type === schema.type && schema.isSubtype(i));
      } catch (e) {
        if (e instanceof UnsupportedError) return false;
        throw e;
      }
    };

    // Avoid splitting up alternatives that are covered by a single one of the
    // other side, as the number of alternatives would explode.
    const result: Schema[] = [];
    const remaining: Schema[] = [];
    for (const i of other.alternatives) (isCovered(i, this.alternatives) ? result : remaining).push(i);
    for (const i of this.alternatives) {
      if (isCovered(i, remaining)) result.push(i);
      else result.push(...remaining.map((j) => i.meet(j)));
    }
    return anyOf(result);
  }

  protected isSubtypeOf(other: Schema): boolean {
    return this.alternatives.every((i) => i.isSubtype(other));
  }

  protected computeComplement(): Schema {
    return allOf(this.alternatives.map((i) => i.negate()));
  }

  accepts(value: unknown): boolean | null {
    const results = this.alternatives.map((i) => i.accepts(value));
    return results.includes(true) || (results.includes(null) ? null : false);
  }
}

export function anyOf(schemas: Iterable<Schema>): Schema {
  const result: Schema[] = [];
  for (const schema of schemas) {
    for (const alternative of schema.alternatives) {
      if (alternative.isTop) return TOP;
      if (alternative.isBot) continue;
      // Merge with previous ones. The result may be mergeable, too.
      let current = alternative;
      for (let i = 0; i < result.length;) {
        const merged = result[i] === current ? current : result[i].merge(current);
        if (merged) {
          result.splice(i, 1);
          current = merged;
          i = 0;
        } else {
          i++;
        }
      }
      result.push(current);
    }
  }
  if (!result.length) return BOT;
  return result.length === 1 ? result[0] : AnyOf.of(result);
}

export function allOf(schemas: readonly Schema[]): Schema {
  return schemas.reduce((a, b) => a.meet(b), TOP);
}

/** What remains of a schema without another one. Unlike the meet with the
 *  complement, this only negates what is relevant. */
export function subtract(schema: Schema, other: Schema): Schema {
  let rest = schema.isTop && !other.isBot ? allTypes() : [schema];
  for (const i of other.isTop ? allTypes() : other.alternatives) {
    rest = rest.flatMap((j) => j.alternatives)
      .map((j) => (j.meet(i).isBot ? j : j.meet(i.relax(j).negate())));
  }
  return anyOf(rest);
}

/** Unrestricted schemas for all types. The integers are part of the numbers. */
export function allTypes(except?: Type): Schema[] {
  const result: Schema[] = [];
  if (except !== 'array') result.push(ArraySchema.of());
  if (except !== 'boolean') result.push(BooleanSchema.of(true, false));
  if (except !== 'null') result.push(NullSchema.of());
  if (except !== 'number') result.push(NumericSchema.of(new NumberSet(new Interval(null, null))));
  if (except !== 'object') result.push(ObjectSchema.of());
  if (except !== 'string') result.push(StringSchema.of());
  return result;
}

export const INTEGERS = new NumberSet(new Interval(null, null), ONE);

export function isObject(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value);
}

/** Whether two JSON values are equal. */
export function isEqual(a: unknown, b: unknown): boolean {
  if (Array.isArray(a) && Array.isArray(b)) {
    return a.length === b.length && a.every((i, index) => isEqual(i, b[index]));
  }
  if (isObject(a) && isObject(b)) {
    const keys = Object.keys(a);
    return keys.length === Object.keys(b).length
      && keys.every((i) => Object.hasOwn(b, i) && isEqual(a[i], b[i]));
  }
  return a === b;
}

function all(results: readonly (boolean | null)[]): boolean | null {
  return results.includes(false) ? false : results.includes(null) ? null : true;
}
