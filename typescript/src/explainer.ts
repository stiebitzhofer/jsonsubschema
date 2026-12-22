/**
 * Explains why a schema is not a subschema of another one.
 *
 * A schema is a conjunction of its keywords. Hence, we find the reasons by
 * checking each keyword of the right-hand side on its own, and by descending
 * into properties, items, etc. of those that are not satisfied. Every reason
 * thus relies on the actual subtype check.
 */

import {
  allTypes, anyOf, ArraySchema, BOT, isEqual, isObject, ObjectSchema, Schema, StringSchema, subtract,
} from './checkers';
import { Compiler, Unevaluated, UNEVALUATED } from './compiler';
import { DRAFT_2019, join, Keywords, Located, SchemaDocument, splitReference } from './document';
import { UnsupportedError, UnsupportedRecursiveRefError } from './errors';
import { Pattern } from './regex';

export interface Reason {
  /** JSON pointer to the affected part of a document. An asterisk stands for
   *  all items without a schema of their own. */
  field: string;
  /** JSON pointer to the closest schema on the left-hand side. */
  path: string;
  /** JSON pointer to the keyword on the right-hand side that is not satisfied. */
  basePath: string;
  /** That keyword. */
  rule: string;
  /** A description. */
  message: string;
  /** Only for anyOf and oneOf: the reasons for the alternative with the fewest
   *  ones. */
  causes?: Reason[];
}

const LOWER = ['minimum', 'exclusiveMinimum'];
const UPPER = ['maximum', 'exclusiveMaximum'];
/** Keywords that only have a meaning together with others. */
const GROUPS: Record<string, string[]> = {
  minimum: LOWER,
  maximum: UPPER,
  items: ['items', 'additionalItems'],
  additionalProperties: ['properties', 'patternProperties', 'additionalProperties'],
  if: ['if', 'then', 'else'],
  contains: ['contains', 'minContains', 'maxContains'],
};
const DEPENDENT: Record<string, string> = {
  additionalItems: 'items', then: 'if', else: 'if', minContains: 'contains', maxContains: 'contains',
};
/** What the schema false is equivalent to. It has no keyword to refer to. */
const FALSE: Keywords = { not: {} };
const IGNORED = new Set([
  '$schema', '$id', '$defs', 'definitions', '$comment', 'title', 'description', 'examples', 'default', 'allOf']);

function format(value: unknown): string {
  if (Array.isArray(value)) return `[${value.map(format).join(', ')}]`;
  if (isObject(value)) {
    return `{${Object.entries(value).map(([k, v]) => `${JSON.stringify(k)}: ${format(v)}`).join(', ')}}`;
  }
  return JSON.stringify(value);
}

function show(value: unknown): string {
  const text = format(value);
  return text.length <= 200 ? text : `${text.slice(0, 197)}...`;
}

function showAll(values: readonly unknown[]): string {
  return values.map(show).join(', ');
}

function entries(value: unknown): [string, unknown][] {
  return isObject(value) ? Object.entries(value) : [];
}

function has(node: Keywords, key: string): boolean {
  return Object.hasOwn(node, key);
}

interface Node extends Located {
  readonly schema: Keywords;
}

/** The schemas on the left-hand side that contribute to a value. */
class Location {
  /** That of the closest schema. */
  readonly pointer: string;

  constructor(readonly nodes: readonly Node[], pointer: string) {
    this.pointer = nodes.length ? nodes[0].pointer : pointer;
  }

  /** The first one of the keywords that is present. */
  find(...keywords: string[]): { keyword: string; value: unknown } | null {
    for (const keyword of keywords) {
      for (const { schema } of this.nodes) {
        if (has(schema, keyword)) return { keyword, value: schema[keyword] };
      }
    }
    return null;
  }
}

/** Resolve references, and split allOf. */
function* conjuncts(document: SchemaDocument, located: Located, active: readonly unknown[] = []): Generator<Node> {
  const { schema, pointer, base } = located;
  const { ref, siblings } = splitReference(isObject(schema) ? schema : {});
  if (!isObject(schema)) {
    if (!schema) yield { schema: FALSE, pointer, base };
  } else if (ref !== undefined) {
    const target = document.dereference(ref, base);
    if (active.includes(target.schema)) throw new UnsupportedRecursiveRefError(ref);
    yield* conjuncts(document, target, [...active, target.schema]);
    if (document.respectsSiblings && Object.keys(siblings).length) {
      yield* conjuncts(document, { schema: siblings, pointer, base }, active);
    }
  } else {
    const node = { schema, pointer, base };
    yield node;
    for (const i of ((schema.allOf ?? []) as unknown[]).keys()) {
      yield* conjuncts(document, document.child(node, 'allOf', i), active);
    }
  }
}

/** The parts of a document's root. Keywords next to a reference come first. */
function getParts({ root, respectsSiblings }: SchemaDocument): Located[] {
  const { schema } = root;
  const { ref, siblings } = splitReference(isObject(schema) ? schema : {});
  if (ref === undefined) return [root];
  const reference = { ...root, schema: { $ref: ref } };
  return respectsSiblings ? [{ ...root, schema: siblings }, reference] : [reference];
}

export class Explainer {
  private readonly prepared = new Map<unknown, Map<string, Schema>>();
  private unsupported: UnsupportedError | null = null;

  constructor(private readonly lhs: Compiler, private readonly rhs: Compiler) {}

  explain(lhs: Schema): Reason[] {
    const nodes = getParts(this.lhs.document).flatMap((i) => [...this.contributions(i)]);
    const location = new Location(nodes, '');
    const reasons = getParts(this.rhs.document).flatMap((i) => this.compare(lhs, location, i, ''));
    // Nothing may be certainly wrong, although we do not know.
    if (!reasons.length && this.unsupported) throw this.unsupported;
    return [...new Map(reasons.map((i) => [JSON.stringify(i), i])).values()];
  }

  private* contributions(located: Located): Generator<Node> {
    const { document } = this.lhs;
    for (const node of conjuncts(document, located)) {
      yield node;
      for (const key of ['anyOf', 'oneOf']) {
        for (const i of ((node.schema[key] ?? []) as unknown[]).keys()) {
          yield* this.contributions(document.child(node, key, i));
        }
      }
      for (const key of ['then', 'else']) {
        if (has(node.schema, key) && has(node.schema, 'if')) yield* this.contributions(document.child(node, key));
      }
    }
  }

  atProperty(location: Location, name: string): Location {
    return new Location(location.nodes.flatMap((node) => {
      const { properties } = node.schema;
      if (!isObject(properties) || !has(properties, name)) return [];
      return [...this.contributions(this.lhs.document.child(node, 'properties', name))];
    }), location.pointer);
  }

  atItem(location: Location, index: number): Location {
    return new Location(location.nodes.flatMap((node) => {
      const { items } = node.schema;
      let keys: (string | number)[] = ['items'];
      if (Array.isArray(items)) keys = index < items.length ? ['items', index] : ['additionalItems'];
      if (!has(node.schema, keys[0] as string)) return [];
      return [...this.contributions(this.lhs.document.child(node, ...keys))];
    }), location.pointer);
  }

  child(node: Node, ...keys: (string | number)[]): Located {
    return this.rhs.document.child(node, ...keys);
  }

  prepare({ schema, base }: Pick<Located, 'schema' | 'base'>): Schema {
    return this.rhs.compile(schema, base);
  }

  /** Whether the left-hand side is a subtype, or null if we do not know. */
  isSatisfied(lhs: Schema, schema: unknown, base: string): boolean | null {
    return this.check(lhs, () => this.prepare({ schema, base }));
  }

  private check(lhs: Schema, prepare: () => Schema): boolean | null {
    try {
      return lhs.isSubtype(prepare());
    } catch (e) {
      if (!(e instanceof UnsupportedError) || e instanceof UnsupportedRecursiveRefError) throw e;
      this.unsupported = e;
      return null;
    }
  }

  /** Likewise, but only for the unevaluated properties or items. */
  isUnevaluatedSatisfied(lhs: Schema, { schema, base }: Node, keyword: Unevaluated): boolean | null {
    return this.check(lhs, () => this.rhs.compileUnevaluated(schema, base, keyword));
  }

  /** What the subschemas next to the keyword may evaluate. */
  evaluatedBy({ schema, base }: Node, keyword: Unevaluated) {
    const { [keyword]: _, ...others } = schema;
    return this.rhs.getCases(others, base, keyword).map((i) => i.evaluated);
  }

  hasContainsLimits(): boolean {
    return this.rhs.document.supports(DRAFT_2019);
  }

  /** Like isSatisfied, but only prepares a part of a node once. */
  isGroupSatisfied(lhs: Schema, node: Node, key: string, group: Keywords): boolean | null {
    return this.check(lhs, () => {
      let known = this.prepared.get(node.schema);
      if (!known) this.prepared.set(node.schema, known = new Map());
      let schema = known.get(key);
      if (!schema) known.set(key, schema = this.prepare({ schema: group, base: node.base }));
      return schema;
    });
  }

  compare(lhs: Schema, location: Location, located: Located, field: string): Reason[] {
    if (lhs.isBot || this.isSatisfied(lhs, located.schema, located.base)) return [];
    const reasons: Reason[] = [];
    for (const node of conjuncts(this.rhs.document, located)) {
      for (const keyword of Object.keys(node.schema)) {
        if (IGNORED.has(keyword) || has(node.schema, DEPENDENT[keyword])) continue;
        if (isUnevaluated(keyword)) {
          if (this.rhs.document.supports(DRAFT_2019) && this.isUnevaluatedSatisfied(lhs, node, keyword) === false) {
            reasons.push(...new Context(this, lhs, location, node, field, keyword).explain());
          }
          continue;
        }
        const group = Object.fromEntries((GROUPS[keyword] ?? [keyword])
          .filter((i) => has(node.schema, i)).map((i) => [i, node.schema[i]]));
        if (keyword === 'additionalProperties') {
          // Only the names matter here, not the values.
          for (const i of ['properties', 'patternProperties']) group[i] = withoutValues(group[i]);
        }
        if (this.isGroupSatisfied(lhs, node, keyword, group) === false) {
          reasons.push(...new Context(this, lhs, location, node, field, keyword).explain());
        }
      }
    }
    return reasons;
  }
}

function isUnevaluated(keyword: string): keyword is Unevaluated {
  return (UNEVALUATED as readonly string[]).includes(keyword);
}

function withoutValues(value: unknown): Keywords {
  return Object.fromEntries(entries(value).map(([k]) => [k, {}]));
}

type Changes = Partial<Reason>;

/** A keyword of the right-hand side that is not satisfied. */
class Context {
  private readonly value: unknown;

  constructor(
    private readonly explainer: Explainer,
    private readonly lhs: Schema,
    private readonly location: Location,
    private readonly node: Node,
    private readonly field: string,
    private readonly rule: string,
  ) {
    this.value = node.schema[rule];
  }

  explain(): Reason[] {
    let reasons: Reason[] = [];
    try {
      reasons = this.explainRule();
    } catch (e) {
      if (!(e instanceof UnsupportedError)) throw e;
    }
    return reasons.length ? reasons : [this.reason(this.describe())];
  }

  private explainRule(): Reason[] {
    switch (this.rule) {
      case 'required': return this.explainRequired();
      case 'properties': return this.explainProperties();
      case 'additionalProperties': return this.explainAdditionalProperties();
      case 'unevaluatedProperties': return this.explainUnevaluatedProperties();
      case 'unevaluatedItems': return [this.reason(this.describeOthers('items'))];
      case 'propertyNames': return this.explainPropertyNames();
      case 'contains': return this.explainContains();
      case 'patternProperties': return this.explainPatternProperties();
      case 'dependencies':
      case 'dependentRequired':
      case 'dependentSchemas': return this.explainDependencies();
      case 'items': return this.explainItems();
      case 'anyOf': return this.explainAnyOf();
      case 'oneOf': return this.explainOneOf();
      case 'if': return this.explainIf();
      default: return [];
    }
  }

  private reason(message: string, keys: string[] = [], changes: Changes = {}): Reason {
    const isFalse = this.node.schema === FALSE;
    return {
      field: this.field,
      path: this.location.pointer,
      basePath: isFalse ? this.node.pointer : join(this.node.pointer, this.rule, ...keys),
      rule: isFalse ? 'false' : this.rule,
      message,
      ...changes,
    };
  }

  private isUnsatisfied(schema: Keywords, lhs = this.lhs): boolean {
    return this.explainer.isSatisfied(lhs, schema, this.node.base) === false;
  }

  private ofType<T extends Schema>(type: { of(): T; prototype: T }): T[] {
    if (this.lhs.isTop) return [type.of()];
    return this.lhs.alternatives.filter((i): i is T => Object.getPrototypeOf(i) === type.prototype);
  }

  private get objects(): ObjectSchema[] {
    return this.ofType(ObjectSchema);
  }

  // Simple keywords

  private describe(): string {
    const { rule, value } = this;
    if (LOWER.includes(rule) || UPPER.includes(rule)) {
      const [name, keywords] = LOWER.includes(rule) ? ['lower', LOWER] : ['upper', UPPER];
      const found = this.location.find(...keywords);
      const actual = found ? `${found.keyword} is ${show(found.value)}` : `there is no ${name} limit`;
      const isExclusive = this.node.schema[`exclusive${rule[0].toUpperCase()}${rule.slice(1)}`] === true;
      return `The ${name} limit must be at least as strict as ${rule} ${show(value)}`
        + `${isExclusive ? ' (exclusive)' : ''}, but ${actual}.`;
    }
    if (rule === 'enum' || rule === 'const') {
      const allowed = rule === 'enum' ? value as unknown[] : [value];
      const found = this.location.find('const', 'enum');
      if (found) {
        const actual = found.keyword === 'enum' ? found.value as unknown[] : [found.value];
        const wrong = actual.filter((i) => !allowed.some((j) => isEqual(i, j)));
        if (wrong.length) return `Not allowed: ${showAll(wrong)}. Allowed: ${showAll(allowed)}.`;
      }
      return `Other values than these must not be allowed: ${showAll(allowed)}.`;
    }
    const found = this.location.find(rule);
    if (rule === 'type') {
      const types = Array.isArray(value) ? value.join(' or ') : value;
      return found ? `The type must be ${types}, but is ${show(found.value)}.`
        : `The type must be ${types}, but other types are allowed.`;
    }
    if (rule === 'not' && (value === true || isEqual(value, {}))) return 'No value is allowed here.';
    if (!found) return `${rule} ${show(value)} is not guaranteed.`;
    if (isEqual(found.value, value)) return `${rule} ${show(value)} is not guaranteed in all cases.`;
    return `${rule} must be at least as strict as ${show(value)}, but is ${show(found.value)}.`;
  }

  // Objects

  private explainRequired(): Reason[] {
    return (this.value as string[]).filter((name) => this.isUnsatisfied({ required: [name] })).map((name) =>
      this.reason(`The field ${show(name)} must be required.`, [], { field: join(this.field, name) }));
  }

  private valueOf(name: string): Schema {
    return anyOf(this.objects.map((i) => i.schemaFor(name)));
  }

  private compareProperty(name: string, ...keys: string[]): Reason[] {
    return this.explainer.compare(
      this.valueOf(name), this.explainer.atProperty(this.location, name),
      this.explainer.child(this.node, this.rule, ...keys), join(this.field, name));
  }

  /** The properties that the left-hand side mentions. */
  private get knownNames(): string[] {
    const names = new Set([
      ...this.location.nodes.flatMap(({ schema }) => entries(schema.properties).map(([k]) => k)),
      ...this.objects.flatMap((i) => [...i.properties.keys()])]);
    return [...names].filter((i) => !this.valueOf(i).isBot);
  }

  private explainProperties(): Reason[] {
    const reasons: Reason[] = [];
    const unrestricted: string[] = [];
    const mentioned = new Set(this.knownNames);
    for (const [name, schema] of entries(this.value)) {
      if (!this.isUnsatisfied({ properties: { [name]: schema } })) continue;
      if (mentioned.has(name)) reasons.push(...this.compareProperty(name, name));
      else unrestricted.push(name);
    }
    // If this is about closing the object, it is reported there.
    if (unrestricted.length && this.node.schema.additionalProperties !== false) {
      reasons.push(this.reason(`These fields have to be restricted or forbidden: ${showAll(unrestricted)}.`));
    } else if (unrestricted.length && !reasons.length) {
      return new Context(
        this.explainer, this.lhs, this.location, this.node, this.field, 'additionalProperties').explain();
    }
    return reasons;
  }

  /** The names are those that the keyword applies to. */
  private explainOtherProperties(
    names: readonly string[], keys: string[], schema: unknown, group: Keywords | Unevaluated, message: string,
  ): Reason[] {
    const reasons = names.flatMap((name) => {
      if (schema !== false && !isEqual(schema, FALSE)) return this.compareProperty(name, ...keys);
      const path = this.explainer.atProperty(this.location, name).pointer;
      return [this.reason(`The field ${show(name)} is not allowed.`, keys, { field: join(this.field, name), path })];
    });
    const others = ObjectSchema.of({ properties: new Map(names.map((i) => [i, BOT])) });
    const rest = anyOf(this.objects.map((i) => i.meet(others)));
    if (typeof group === 'string' ? this.explainer.isUnevaluatedSatisfied(rest, this.node, group) === false
      : this.isUnsatisfied(group, rest)) reasons.push(this.reason(message));
    return reasons;
  }

  private explainAdditionalProperties(): Reason[] {
    const properties = withoutValues(this.node.schema.properties);
    const patternProperties = withoutValues(this.node.schema.patternProperties);
    const patterns = Object.keys(patternProperties).map((i) => Pattern.from(i));
    const names = this.knownNames.filter((i) => !has(properties, i) && !patterns.some((j) => j.test(i)));
    return this.explainOtherProperties(
      names, [], this.value, { properties, patternProperties, additionalProperties: this.value },
      this.describeOthers('fields'));
  }

  private describeOthers(name: string): string {
    return this.value === false ? `Other ${name} must not be allowed.`
      : `Other ${name} have to be restricted or forbidden.`;
  }

  private explainUnevaluatedProperties(): Reason[] {
    const keyword = 'unevaluatedProperties';
    // If only some of the cases evaluate a field, we cannot tell more.
    const evaluated = this.explainer.evaluatedBy(this.node, keyword);
    const names = this.knownNames.filter((name) => evaluated.every((i) =>
      i && !i.names.has(name) && ![...i.patterns].some((j) => Pattern.from(j).test(name))));
    return this.explainOtherProperties(names, [], this.value, keyword, this.describeOthers('fields'));
  }

  private explainPropertyNames(): Reason[] {
    const names = this.explainer.prepare(this.explainer.child(this.node, this.rule));
    return this.explainOtherProperties(
      this.knownNames.filter((i) => !StringSchema.of({ values: [i] }).isSubtype(names)), [], false,
      { propertyNames: this.value }, `Fields whose names do not comply must not be allowed: ${show(this.value)}.`);
  }

  private explainPatternProperties(): Reason[] {
    return entries(this.value).flatMap(([pattern, schema]) => this.explainOtherProperties(
      this.knownNames.filter((i) => Pattern.from(pattern).test(i)), [pattern], schema,
      { patternProperties: { [pattern]: schema } },
      `Fields whose names match these patterns have to be restricted or forbidden: ${show(pattern)}.`));
  }

  private explainDependencies(): Reason[] {
    return entries(this.value).flatMap(([name, dependency]) => {
      const lhs = this.lhs.meet(this.explainer.prepare({ schema: { required: [name] }, base: this.node.base }));
      if (!Array.isArray(dependency)) {
        return this.explainer.compare(
          lhs, this.location, this.explainer.child(this.node, this.rule, name), this.field);
      }
      return (dependency as string[]).filter((i) => this.isUnsatisfied({ required: [i] }, lhs)).map((i) => this.reason(
        `The field ${show(i)} must be required if there is ${show(name)}.`, [name], { field: join(this.field, i) }));
    });
  }

  // Arrays

  private explainItems(): Reason[] {
    const arrays = this.ofType(ArraySchema);
    const items = Array.isArray(this.value) ? this.value : [];
    const count = Math.max(items.length, ...arrays.map((i) => i.firstItems.length));
    const reasons: Reason[] = [];
    for (let index = 0; index <= count; index++) {
      const lhs = anyOf(arrays.filter((i) => i.maxItems > index).map((i) => i.itemAt(index)));
      let keys: [string, ...number[]] = ['items'];
      if (index < items.length) keys = ['items', index];
      else if (Array.isArray(this.value)) keys = ['additionalItems'];
      const located = has(this.node.schema, keys[0]) ? this.explainer.child(this.node, ...keys)
        : { schema: {}, pointer: '', base: this.node.base };
      const location = this.explainer.atItem(this.location, index);
      const field = join(this.field, index === count ? '*' : index);
      const changes = { field, rule: keys[0], basePath: join(this.node.pointer, ...keys) };
      if (located.schema === false && !lhs.isBot) {
        reasons.push(this.reason('Further items are not allowed.', [], changes));
      } else if (location.nodes.length) {
        reasons.push(...this.explainer.compare(lhs, location, located, field));
      } else if (this.explainer.isSatisfied(lhs, located.schema, located.base) === false) {
        reasons.push(this.reason(index === count ? 'Further items have to be restricted or forbidden.'
          : 'The item has to be restricted.', [], changes));
      }
    }
    return reasons;
  }

  private explainContains(): Reason[] {
    const limits: Keywords = { minContains: 1 };
    if (this.explainer.hasContainsLimits()) {
      for (const i of ['minContains', 'maxContains']) if (has(this.node.schema, i)) limits[i] = this.node.schema[i];
    }
    return Object.entries(limits)
      .filter(([rule, limit]) => this.isUnsatisfied({ contains: this.value, minContains: 0, [rule]: limit }))
      .map(([rule, limit]) => {
        const keyword = has(this.node.schema, rule) ? rule : this.rule;
        return this.reason(
          `At ${rule === 'minContains' ? 'least' : 'most'} ${show(limit)} of the items must comply with ${show(this.value)}.`,
          [], { rule: keyword, basePath: join(this.node.pointer, keyword) });
      });
  }

  // Combinations

  private get alternatives(): Located[] {
    return (this.value as unknown[]).map((_, i) => this.explainer.child(this.node, this.rule, i));
  }

  private explainAnyOf(): Reason[] {
    // Only consider the cases that are not covered.
    const cases = this.lhs.isTop ? allTypes() : this.lhs.alternatives;
    const lhs = anyOf(cases.filter((i) =>
      this.explainer.isGroupSatisfied(i, this.node, 'alternatives', { anyOf: this.value }) === false));
    if (lhs.isBot) return [];
    const causes = this.alternatives.map((i) => this.explainer.compare(lhs, this.location, i, this.field))
      .filter((i) => i.length).reduce<Reason[]>((a, b) => (a.length && a.length <= b.length ? a : b), []);
    return [this.reason('Not all values comply with one of the alternatives.', [], { causes })];
  }

  private explainOneOf(): Reason[] {
    const reasons = this.explainAnyOf();
    return reasons.length ? reasons
      : [this.reason('Some values may comply with more than one of the alternatives.')];
  }

  private explainIf(): Reason[] {
    const condition = this.explainer.prepare(this.explainer.child(this.node, this.rule));
    const cases = { then: this.lhs.meet(condition), else: subtract(this.lhs, condition) };
    return Object.entries(cases).flatMap(([keyword, lhs]) => (has(this.node.schema, keyword)
      ? this.explainer.compare(lhs, this.location, this.explainer.child(this.node, keyword), this.field) : []));
  }
}

