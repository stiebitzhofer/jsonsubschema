/**
 * Translates the keywords of all supported drafts to canonical schemas.
 * Keywords that cannot be translated are rejected, as ignoring them would lead
 * to wrong results.
 */

import {
  allOf, allTypes, anyOf, ArraySchema, BooleanSchema, BOT, INTEGERS, isEqual, isObject, NullSchema, NumericSchema,
  ObjectSchema, restrictNames, Schema, StringSchema, subtract, TOP,
} from './checkers';
import {
  DRAFT_2019, DRAFT_6, DRAFT_7, Keywords, Located, REFERENCE, SchemaDocument, splitReference,
} from './document';
import { UnsupportedKeywordError, UnsupportedRecursiveRefError } from './errors';
import { Fraction, Interval, NumberSet } from './numbers';
import { Pattern } from './regex';

export const UNEVALUATED = ['unevaluatedItems', 'unevaluatedProperties'] as const;
export type Unevaluated = typeof UNEVALUATED[number];
/** Give up on unevaluated properties or items if there are more combinations of
 *  subschemas that may apply. */
const MAX_COMBINATIONS = 64;
/** Keywords of later drafts. They are unknown to the supported ones, but if
 *  there is no declared draft, they are probably used on purpose. */
const LATER = new Set(['prefixItems', '$dynamicRef']);

const TYPES = ['array', 'boolean', 'null', 'number', 'object', 'string'];
/** Keywords that only apply to values of a certain type. */
const TYPE_KEYWORDS = new Set([
  'minLength', 'maxLength', 'pattern', 'format',
  'minimum', 'maximum', 'exclusiveMinimum', 'exclusiveMaximum', 'multipleOf',
  'minItems', 'maxItems', 'uniqueItems', 'items', 'additionalItems',
  'minProperties', 'maxProperties', 'required', 'properties', 'patternProperties', 'additionalProperties',
  'dependencies', 'dependentRequired', 'dependentSchemas', 'contains', 'propertyNames',
]);

/** What subschemas evaluate. Null stands for everything. */
type Evaluated = { items: number; names: ReadonlySet<string>; patterns: ReadonlySet<string> } | null;
const NOTHING: Evaluated = { items: 0, names: new Set(), patterns: new Set() };

/** A combination of subschemas that may apply. */
export interface Case {
  /** The conditions for it. Equal ones have the same key. */
  conditions: ReadonlyMap<string, () => Schema>;
  evaluated: Evaluated;
}

function joinEvaluated(a: Evaluated, b: Evaluated): Evaluated {
  return a && b && {
    items: Math.max(a.items, b.items),
    names: new Set([...a.names, ...b.names]),
    patterns: new Set([...a.patterns, ...b.patterns]),
  };
}

function isIncluded(a: Evaluated, b: Evaluated): boolean {
  if (!a || !b) return !b;
  return a.items <= b.items && [...a.names].every((i) => b.names.has(i))
    && [...a.patterns].every((i) => b.patterns.has(i));
}

/** Drop cases that are covered by a more general one. */
function simplifyCases(cases: readonly Case[], keyword: Unevaluated): Case[] {
  const result = cases.filter((a, i) => !cases.some((b, j) => {
    if (i === j || ![...b.conditions.keys()].every((key) => a.conditions.has(key))) return false;
    if (!isIncluded(a.evaluated, b.evaluated)) return false;
    // Keep the first one of equal cases.
    return b.conditions.size < a.conditions.size || j < i || !isIncluded(b.evaluated, a.evaluated);
  }));
  if (result.length > MAX_COMBINATIONS) throw new UnsupportedKeywordError(keyword);
  return result;
}

function combineCases(first: readonly Case[], second: readonly Case[], keyword: Unevaluated): Case[] {
  return simplifyCases(first.flatMap((a) => second.map((b) => ({
    conditions: new Map([...a.conditions, ...b.conditions]),
    evaluated: joinEvaluated(a.evaluated, b.evaluated),
  }))), keyword);
}

export interface Options {
  /** Treat format as an annotation that does not restrict strings. */
  ignoreFormat?: boolean;
}

export class Compiler {
  private readonly known = new Map<unknown, Map<string, Schema>>();
  private readonly active = new Set<unknown>();

  constructor(readonly document: SchemaDocument, private readonly options: Options) {}

  /** The canonical form of a schema. References are relative to the base, which
   *  already takes its own $id into account. */
  compile(schema: unknown, base: string): Schema {
    if (schema === true) return TOP;
    if (schema === false) return BOT;
    let results = this.known.get(schema);
    if (!results) this.known.set(schema, results = new Map());
    let result = results.get(base);
    if (!result) results.set(base, result = this.compileKeywords(schema as Keywords, base));
    return result;
  }

  /** Likewise, but for a schema within another one that has the given base. */
  private compileWithin(schema: unknown, base: string): Schema {
    return this.compile(schema, this.document.baseOf(schema, base));
  }

  private compileKeywords(schema: Keywords, base: string): Schema {
    const { ref, siblings } = splitReference(schema);
    if (ref !== undefined) {
      const target = this.compileReference(ref, base);
      return this.document.respectsSiblings ? target.meet(this.compileKeywords(siblings, base)) : target;
    }
    for (const key of Object.keys(schema)) this.checkSupport(key);

    const compile = (i: unknown): Schema => this.compileWithin(i, base);
    let result = this.compileValues(schema, this.compileTypes(schema, base));
    if (schema.allOf) result = result.meet(allOf((schema.allOf as unknown[]).map(compile)));
    if (schema.anyOf) result = result.meet(anyOf((schema.anyOf as unknown[]).map(compile)));
    if (schema.oneOf) {
      const alternatives = (schema.oneOf as unknown[]).map(compile);
      result = result.meet(anyOf(alternatives.map((i, index) =>
        alternatives.reduce((rest, j, other) => (index === other ? rest : subtract(rest, j)), i))));
    }
    if (schema.not !== undefined) result = result.meet(this.compileNegation(schema.not, base));
    if (schema.if !== undefined && this.document.supports(DRAFT_7)) {
      if (schema.then !== undefined) {
        result = result.meet(anyOf([this.compileNegation(schema.if, base), compile(schema.then)]));
      }
      if (schema.else !== undefined) result = result.meet(anyOf([compile(schema.if), compile(schema.else)]));
    }
    for (const keyword of UNEVALUATED) {
      if (schema[keyword] !== undefined && this.document.supports(DRAFT_2019)) {
        result = result.meet(this.compileUnevaluated(schema, base, keyword));
      }
    }
    return result;
  }

  /** The restriction of what no applicable subschema evaluates. It is only
   *  correct in conjunction with the rest of the schema. */
  compileUnevaluated(schema: Keywords, base: string, keyword: Unevaluated): Schema {
    const value = this.compileWithin(schema[keyword], base);
    if (value.isTop) return TOP;
    const { [keyword]: _, ...others } = schema;
    return anyOf(this.getCases(others, base, keyword).map(({ conditions, evaluated }) => {
      let closed = TOP;
      if (evaluated && keyword === 'unevaluatedItems') {
        closed = anyOf([...allTypes('array'), ArraySchema.of({
          firstItems: Array<Schema>(evaluated.items).fill(TOP), otherItems: value,
        })]);
      } else if (evaluated) {
        closed = anyOf([...allTypes('object'), ObjectSchema.of({
          properties: new Map([...evaluated.names].map((i) => [i, TOP])),
          patternProperties: new Map([...evaluated.patterns].map((i) => [Pattern.from(i), TOP])),
          additionalProperties: value,
        })]);
      }
      return allOf([...[...conditions.values()].map((i) => i()), closed]);
    }));
  }

  /**
   * What the subschemas that may apply evaluate.
   *
   * Whatever is valid if only some of the applicable subschemas are considered
   * is also valid if all of them are. So there is no need for a condition that
   * further ones do not apply.
   */
  getCases(schema: unknown, base: string, keyword: Unevaluated): Case[] {
    const nothing: Case = { conditions: new Map(), evaluated: NOTHING };
    if (!isObject(schema)) return [nothing];
    const { ref, siblings } = splitReference(schema);
    if (ref !== undefined) {
      return this.document.respectsSiblings ? this.getCases(siblings, base, keyword)
        : this.follow(ref, base, (target) => this.getCases(target.schema, target.base, keyword));
    }

    const cases = (i: unknown): Case[] => this.getCases(i, this.document.baseOf(i, base), keyword);
    const combine = (a: readonly Case[], b: readonly Case[]): Case[] => combineCases(a, b, keyword);
    const under = (condition: unknown, isNegated: boolean, all: readonly Case[]): Case[] => {
      const key = JSON.stringify([isNegated, base, condition]);
      const create = (): Schema => (isNegated
        ? this.compileNegation(condition, base) : this.compileWithin(condition, base));
      return all.map((i) => ({ ...i, conditions: new Map([[key, create], ...i.conditions]) }));
    };

    let result: Case[] = [{ ...nothing, evaluated: this.getEvaluated(schema, keyword) }];
    for (const i of (schema.allOf ?? []) as unknown[]) result = combine(result, cases(i));
    const reference = (schema as Keywords)[REFERENCE];
    if (reference !== undefined) {
      result = combine(result, this.follow(
        reference, base, (target) => this.getCases(target.schema, target.base, keyword)));
    }
    for (const key of ['anyOf', 'oneOf']) {
      if (!schema[key]) continue;
      let alternatives = [nothing];
      for (const i of schema[key] as unknown[]) {
        const branch = under(i, false, cases(i));
        // Several alternatives of anyOf may apply.
        alternatives = simplifyCases(
          [...alternatives, ...(key === 'anyOf' ? combine(alternatives, branch) : branch)], keyword);
      }
      result = combine(result, alternatives);
    }
    if (schema.if !== undefined && this.document.supports(DRAFT_7)) {
      const positive = combine(cases(schema.if), cases(schema.then));
      result = combine(result, simplifyCases([
        nothing, ...under(schema.if, false, positive), ...under(schema.if, true, cases(schema.else))], keyword));
    }
    // Usually, dependencies are only known to older drafts.
    for (const key of ['dependentSchemas', ...(this.document.draft === null ? ['dependencies'] : [])]) {
      for (const [name, i] of Object.entries((schema[key] ?? {}) as Keywords)) {
        if (Array.isArray(i)) continue;
        result = combine(result, simplifyCases(
          [nothing, ...under({ type: 'object', required: [name] }, false, cases(i))], keyword));
      }
    }
    return result;
  }

  /** What the keywords themselves evaluate, regardless of subschemas. */
  private getEvaluated(schema: Keywords, keyword: Unevaluated): Evaluated {
    if (schema[keyword] !== undefined) return null;
    if (keyword === 'unevaluatedProperties') {
      return schema.additionalProperties === undefined ? {
        items: 0, names: new Set(Object.keys(schema.properties ?? {})),
        patterns: new Set(Object.keys(schema.patternProperties ?? {})),
      } : null;
    }
    // According to the specification, contains does not evaluate items. But it
    // does according to common validators.
    if (schema.contains !== undefined) throw new UnsupportedKeywordError(`${keyword} together with contains`);
    if (Array.isArray(schema.items)) {
      return schema.additionalItems === undefined ? { ...NOTHING!, items: schema.items.length } : null;
    }
    return schema.items === undefined ? NOTHING : null;
  }

  private checkSupport(key: string): void {
    if ((key === '$recursiveRef' && this.document.supports(DRAFT_2019))
      || (LATER.has(key) && this.document.draft === null)) throw new UnsupportedKeywordError(key);
  }

  private compileReference(ref: string, base: string): Schema {
    return this.follow(ref, base, (target) => this.compile(target.schema, target.base));
  }

  private follow<T>(ref: string, base: string, operation: (target: Located) => T): T {
    const target = this.document.dereference(ref, base);
    if (this.active.has(target.schema)) throw new UnsupportedRecursiveRefError(ref);
    this.active.add(target.schema);
    try {
      return operation(target);
    } finally {
      this.active.delete(target.schema);
    }
  }

  private compileNegation(schema: unknown, base: string): Schema {
    // Not everything can be negated, so avoid doing it twice.
    if (isObject(schema) && Object.keys(schema).length === 1 && schema.not !== undefined) {
      return this.compileWithin(schema.not, base);
    }
    return this.compileWithin(schema, base).negate();
  }

  /** The values of enum and const that comply with the given schema. */
  private compileValues(schema: Keywords, rest: Schema): Schema {
    let values: unknown[];
    if (schema.const !== undefined) {
      values = [schema.const];
      if (schema.enum) values = values.filter((i) => (schema.enum as unknown[]).some((j) => isEqual(i, j)));
    } else if (schema.enum) {
      values = schema.enum as unknown[];
    } else {
      return rest;
    }
    values = values.filter((i) => rest.accepts(i) !== false);
    const strings = values.filter((i) => typeof i === 'string');
    return anyOf([
      ...values.filter((i) => typeof i !== 'string').map(literal),
      ...(strings.length ? [StringSchema.of({ values: [...new Set(strings)] })] : []),
    ]).meet(rest);
  }

  /** All keywords that only apply to values of a certain type. */
  private compileTypes(schema: Keywords, base: string): Schema {
    const types = Array.isArray(schema.type) ? schema.type as string[]
      : schema.type === undefined ? TYPES : [schema.type as string];
    const isRestricted = Object.keys(schema).some((i) => TYPE_KEYWORDS.has(i));
    if (!isRestricted && TYPES.every((i) => types.includes(i))) return TOP;
    return anyOf(types.map((i) => this.compileType(i, schema, base)));
  }

  private compileType(type: string, schema: Keywords, base: string): Schema {
    switch (type) {
      case 'array': return this.compileArray(schema, base);
      case 'boolean': return BooleanSchema.of(true, false);
      case 'integer': return compileNumeric(schema, INTEGERS);
      case 'null': return NullSchema.of();
      case 'number': return compileNumeric(schema, new NumberSet(new Interval(null, null)));
      case 'object': return this.compileObject(schema, base);
      default: return this.compileString(schema);
    }
  }

  private compileString(schema: Keywords): Schema {
    return StringSchema.of({
      minLength: schema.minLength as number | undefined,
      maxLength: schema.maxLength as number | undefined,
      pattern: schema.pattern === undefined ? null : Pattern.from(schema.pattern as string),
      required: typeof schema.format === 'string' && !this.options.ignoreFormat ? [schema.format] : [],
    });
  }

  private compileArray(schema: Keywords, base: string): Schema {
    const { items, additionalItems } = schema;
    const hasList = Array.isArray(items);
    const others = hasList ? additionalItems : items;
    const hasLimits = this.document.supports(DRAFT_2019);
    return ArraySchema.of({
      minItems: schema.minItems as number | undefined,
      maxItems: schema.maxItems as number | undefined,
      uniqueItems: schema.uniqueItems as boolean | undefined,
      firstItems: hasList ? items.map((i) => this.compileWithin(i, base)) : [],
      otherItems: others === undefined ? TOP : this.compileWithin(others, base),
      contains: schema.contains === undefined || !this.document.supports(DRAFT_6) ? [] : [[
        this.compileWithin(schema.contains, base),
        hasLimits && typeof schema.minContains === 'number' ? schema.minContains : 1,
        hasLimits && typeof schema.maxContains === 'number' ? schema.maxContains : Infinity,
      ]],
    });
  }

  private compileObject(schema: Keywords, base: string): Schema {
    const compileAll = (value: unknown): [string, Schema][] =>
      Object.entries((value ?? {}) as Keywords).map(([k, v]) => [k, this.compileWithin(v, base)]);
    const dependencies = new Map<string, Schema>();
    // Draft 2019-09 split dependencies into the other two.
    const keywords = [
      ...(this.document.respectsSiblings ? [] : ['dependencies']),
      ...(this.document.supports(DRAFT_2019) ? ['dependentRequired', 'dependentSchemas'] : [])];
    for (const keyword of keywords) {
      for (const [key, value] of Object.entries((schema[keyword] ?? {}) as Keywords)) {
        const dependency = Array.isArray(value)
          ? this.compileWithin({ required: value }, base) : this.compileWithin(value, base);
        dependencies.set(key, dependencies.get(key)?.meet(dependency) ?? dependency);
      }
    }
    const result = ObjectSchema.of({
      properties: new Map(compileAll(schema.properties)),
      patternProperties: new Map(compileAll(schema.patternProperties).map(([k, v]) => [Pattern.from(k), v])),
      additionalProperties: schema.additionalProperties === undefined
        ? TOP : this.compileWithin(schema.additionalProperties, base),
      required: schema.required as string[] | undefined,
      minProperties: schema.minProperties as number | undefined,
      maxProperties: schema.maxProperties as number | undefined,
      dependencies: new Map([...dependencies].filter(([, i]) => !i.isTop)),
    });
    return schema.propertyNames === undefined || !this.document.supports(DRAFT_6) ? result
      : result.meet(restrictNames(this.compileWithin(schema.propertyNames, base)));
  }
}

function compileNumeric(schema: Keywords, numbers: NumberSet): Schema {
  let { interval } = numbers;
  const restrict = (lower: unknown, upper: unknown, isOpen: boolean): void => {
    interval = interval.intersect(new Interval(
      typeof lower === 'number' ? Fraction.from(lower) : null,
      typeof upper === 'number' ? Fraction.from(upper) : null,
      isOpen || undefined, isOpen || undefined));
  };
  // Until Draft 4, the exclusive ones are flags.
  restrict(schema.minimum, null, schema.exclusiveMinimum === true);
  restrict(null, schema.maximum, schema.exclusiveMaximum === true);
  restrict(schema.exclusiveMinimum, schema.exclusiveMaximum, true);
  const factor = typeof schema.multipleOf === 'number' ? Fraction.from(schema.multipleOf) : null;
  return NumericSchema.of(numbers.meet(new NumberSet(interval, factor)));
}

/** A schema that only accepts the given value. */
function literal(value: unknown): Schema {
  if (typeof value === 'string') return StringSchema.of({ values: [value] });
  if (typeof value === 'boolean') return BooleanSchema.of(value);
  if (typeof value === 'number') {
    const number = Fraction.from(value);
    return NumericSchema.of(new NumberSet(
      new Interval(number, number), number.isInteger ? INTEGERS.factor : null));
  }
  if (Array.isArray(value)) {
    return ArraySchema.of({ minItems: value.length, maxItems: value.length, firstItems: value.map(literal) });
  }
  if (isObject(value)) {
    return ObjectSchema.of({
      properties: new Map(Object.entries(value).map(([k, v]) => [k, literal(v)])),
      additionalProperties: BOT,
      required: Object.keys(value),
    });
  }
  return NullSchema.of();
}
