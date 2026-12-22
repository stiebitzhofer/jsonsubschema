/**
 * Translates the keywords of all supported drafts to canonical schemas.
 * Keywords that cannot be translated are rejected, as ignoring them would lead
 * to wrong results.
 */

import {
  allOf, anyOf, ArraySchema, BooleanSchema, BOT, INTEGERS, isEqual, isObject, NullSchema, NumericSchema,
  ObjectSchema, Schema, StringSchema, subtract, TOP,
} from './checkers';
import { DRAFT_2019, DRAFT_6, DRAFT_7, Keywords, SchemaDocument } from './document';
import { UnsupportedKeywordError, UnsupportedRecursiveRefError } from './errors';
import { Fraction, Interval, NumberSet } from './numbers';
import { Pattern } from './regex';

/** The drafts that introduced keywords we do not support. */
const UNSUPPORTED = new Map([
  ['contains', DRAFT_6],
  ['propertyNames', DRAFT_6],
  ['unevaluatedItems', DRAFT_2019],
  ['unevaluatedProperties', DRAFT_2019],
  ['$recursiveRef', DRAFT_2019],
]);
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
  'dependencies', 'dependentRequired', 'dependentSchemas',
]);

export interface Options {
  /** Treat format as an annotation that does not restrict strings. */
  ignoreFormat?: boolean;
}

export class Compiler {
  private readonly known = new Map<unknown, Map<string, Schema>>();
  private readonly active = new Set<unknown>();

  constructor(readonly document: SchemaDocument, private readonly options: Options) {}

  /** The canonical form of a schema. References are relative to the base. */
  compile(schema: unknown, base: string): Schema {
    if (schema === true) return TOP;
    if (schema === false) return BOT;
    let results = this.known.get(schema);
    if (!results) this.known.set(schema, results = new Map());
    let result = results.get(base);
    if (!result) results.set(base, result = this.compileKeywords(schema as Keywords, base));
    return result;
  }

  private compileKeywords(schema: Keywords, base: string): Schema {
    if (typeof schema.$ref === 'string') {
      const target = this.compileReference(schema.$ref, base);
      if (!this.document.respectsSiblings) return target;
      const { $ref: _, ...siblings } = schema;
      return target.meet(this.compileKeywords(siblings, base));
    }
    for (const [key, value] of Object.entries(schema)) this.checkSupport(key, value);

    const compile = (i: unknown): Schema => this.compile(i, base);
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
    return result;
  }

  private checkSupport(key: string, value: unknown): void {
    const since = UNSUPPORTED.get(key);
    if (since !== undefined && this.document.supports(since)) {
      // contains requires an item, even if anything matches.
      const isTrivial = key !== 'contains' && (value === true || isEqual(value, {}));
      if (!isTrivial) throw new UnsupportedKeywordError(key);
    }
    if (LATER.has(key) && this.document.draft === null) throw new UnsupportedKeywordError(key);
  }

  private compileReference(ref: string, base: string): Schema {
    const target = this.document.dereference(ref, base);
    if (this.active.has(target.schema)) throw new UnsupportedRecursiveRefError(ref);
    this.active.add(target.schema);
    try {
      return this.compile(target.schema, target.base);
    } finally {
      this.active.delete(target.schema);
    }
  }

  private compileNegation(schema: unknown, base: string): Schema {
    // Not everything can be negated, so avoid doing it twice.
    if (isObject(schema) && Object.keys(schema).length === 1 && schema.not !== undefined) {
      return this.compile(schema.not, base);
    }
    return this.compile(schema, base).negate();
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
    return ArraySchema.of({
      minItems: schema.minItems as number | undefined,
      maxItems: schema.maxItems as number | undefined,
      uniqueItems: schema.uniqueItems as boolean | undefined,
      firstItems: hasList ? items.map((i) => this.compile(i, base)) : [],
      otherItems: others === undefined ? TOP : this.compile(others, base),
    });
  }

  private compileObject(schema: Keywords, base: string): Schema {
    const compileAll = (value: unknown): [string, Schema][] =>
      Object.entries((value ?? {}) as Keywords).map(([k, v]) => [k, this.compile(v, base)]);
    const dependencies = new Map<string, Schema>();
    // Draft 2019-09 split dependencies into the other two.
    const keywords = [
      ...(this.document.respectsSiblings ? [] : ['dependencies']),
      ...(this.document.supports(DRAFT_2019) ? ['dependentRequired', 'dependentSchemas'] : [])];
    for (const keyword of keywords) {
      for (const [key, value] of Object.entries((schema[keyword] ?? {}) as Keywords)) {
        const dependency = Array.isArray(value)
          ? this.compile({ required: value }, base) : this.compile(value, base);
        dependencies.set(key, dependencies.get(key)?.meet(dependency) ?? dependency);
      }
    }
    return ObjectSchema.of({
      properties: new Map(compileAll(schema.properties)),
      patternProperties: new Map(compileAll(schema.patternProperties).map(([k, v]) => [Pattern.from(k), v])),
      additionalProperties: schema.additionalProperties === undefined
        ? TOP : this.compile(schema.additionalProperties, base),
      required: schema.required as string[] | undefined,
      minProperties: schema.minProperties as number | undefined,
      maxProperties: schema.maxProperties as number | undefined,
      dependencies: new Map([...dependencies].filter(([, i]) => !i.isTop)),
    });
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
