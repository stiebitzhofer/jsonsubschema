/**
 * Schema documents: their draft, and the references within them.
 */

import Ajv, { type ErrorObject } from 'ajv';
import Ajv2019 from 'ajv/dist/2019';
import draft6 from 'ajv/dist/refs/json-schema-draft-06.json';
import AjvDraft4 from 'ajv-draft-04';

import { isObject } from './checkers';
import { InvalidSchemaError, UnsupportedDraftError, UnsupportedReferenceError } from './errors';

export const DRAFT_4 = 4;
export const DRAFT_6 = 6;
export const DRAFT_7 = 7;
export const DRAFT_2019 = 2019;

/** Keeps a reference in the schema with its siblings, as these may refer to
 *  what its target evaluates. */
export const REFERENCE = Symbol('reference');

/** A JSON object with keywords. */
export type Keywords = Record<string, unknown> & { [REFERENCE]?: string };

/** A schema within a document. */
export interface Located {
  readonly schema: unknown;
  /** The JSON pointer to it. */
  readonly pointer: string;
  /** The URI that references are relative to. */
  readonly base: string;
}

const ROOT = 'https://root.invalid/';
/** Their values are not schemas, so they do not contain references. */
const NOT_SCHEMAS = new Set(['enum', 'const', 'default', 'examples']);
/** Within these, all keys are names instead of keywords. */
const HAS_NAMES = /\/(properties|patternProperties|definitions|\$defs|dependencies|dependentSchemas)$/;

/** Split a schema into a reference, if any, and the keywords next to it. */
export function splitReference(schema: Keywords): { ref?: string; siblings: Keywords } {
  if (typeof schema.$ref !== 'string') return { siblings: schema };
  const { $ref, ...siblings } = schema;
  return { ref: $ref, siblings: { ...siblings, [REFERENCE]: $ref } };
}

export function join(pointer: string, ...keys: (string | number)[]): string {
  return pointer + keys.map((i) => `/${String(i).replace(/~/g, '~0').replace(/\//g, '~1')}`).join('');
}

function resolve(uri: string, base: string): string | null {
  try {
    return new URL(uri, base).href;
  } catch {
    return null;
  }
}

/** The draft according to $schema, or null if there is none. */
function getDeclaredDraft(schema: unknown): number | null {
  const uri = isObject(schema) ? schema.$schema : undefined;
  const match = typeof uri === 'string' && /^https?:\/\/json-schema\.org\/draft(?:-0|\/)(\d+)/.exec(uri);
  return match ? Number(match[1]) : null;
}

const validators = new Map<number, (schema: unknown) => ErrorObject[]>();

function validate(schema: unknown, draft: number): void {
  let validator = validators.get(draft);
  if (!validator) {
    const options = { strict: false, validateFormats: false, logger: false } as const;
    const [ajv, uri] = {
      [DRAFT_4]: () => [new AjvDraft4(options), 'http://json-schema.org/draft-04/schema'] as const,
      [DRAFT_6]: () => [new Ajv(options).addMetaSchema(draft6), 'http://json-schema.org/draft-06/schema'] as const,
      [DRAFT_7]: () => [new Ajv(options), 'http://json-schema.org/draft-07/schema'] as const,
      [DRAFT_2019]: () => [new Ajv2019(options), 'https://json-schema.org/draft/2019-09/schema'] as const,
    }[draft]!();
    const check = ajv.getSchema(uri)!;
    validators.set(draft, validator = (i) => (check(i) ? [] : [...check.errors ?? []]));
  }
  const errors = validator(schema);
  if (errors.length) {
    throw new InvalidSchemaError(errors.map((i) => `${i.instancePath || 'The schema'} ${i.message}`).join(', '));
  }
}

export class SchemaDocument {
  readonly draft: number | null;
  readonly root: Located;
  private readonly targets = new Map<string, Located>();

  constructor(schema: unknown) {
    this.draft = getDeclaredDraft(schema);
    if (this.draft !== null && this.draft > DRAFT_2019) {
      throw new UnsupportedDraftError((schema as Keywords).$schema as string);
    }
    // Without a declared draft, newer keywords are respected, but the schema
    // has to be valid for Draft 4. This is also the case for older drafts.
    validate(schema, this.draft !== null && this.draft > DRAFT_4 ? this.draft : DRAFT_4);
    this.root = { schema, pointer: '', base: this.baseOf(schema, ROOT) };
    this.targets.set(ROOT, this.root);
    this.index(schema, '', ROOT);
  }

  /** Whether keywords next to a reference are in effect. */
  get respectsSiblings(): boolean {
    return this.draft !== null && this.draft >= DRAFT_2019;
  }

  /** Whether keywords of the given draft are in effect. Without a declared
   *  draft, this is assumed, since they are used on purpose. */
  supports(draft: number): boolean {
    return this.draft === null || this.draft >= draft;
  }

  child(parent: Located, ...keys: (string | number)[]): Located {
    let { schema } = parent;
    for (const key of keys) schema = (schema as Keywords)[key];
    return { schema, pointer: join(parent.pointer, ...keys), base: this.baseOf(schema, parent.base) };
  }

  private idOf(schema: unknown): string | null {
    if (!isObject(schema)) return null;
    // A reference makes its siblings ineffective.
    if (typeof schema.$ref === 'string' && !this.respectsSiblings) return null;
    if (this.supports(DRAFT_6) && typeof schema.$id === 'string') return schema.$id;
    return (this.draft === null || this.draft < DRAFT_6) && typeof schema.id === 'string' ? schema.id : null;
  }

  /** The URI that references within a schema are relative to. */
  baseOf(schema: unknown, base: string): string {
    const id = this.idOf(schema);
    return id === null || id.startsWith('#') ? base : (resolve(id, base) ?? base).replace(/#.*$/, '');
  }

  /** Find everything that references can refer to by a name. */
  private index(schema: unknown, pointer: string, base: string): void {
    if (Array.isArray(schema)) {
      schema.forEach((i, index) => this.index(i, join(pointer, index), base));
    } else if (isObject(schema)) {
      const id = this.idOf(schema);
      const own = this.baseOf(schema, base);
      const located = { schema, pointer, base: own };
      if (own !== base) this.targets.set(own, located);
      const names = [id?.startsWith('#') && id.length > 1 ? id.slice(1) : null,
        this.respectsSiblings && typeof schema.$anchor === 'string' ? schema.$anchor : null];
      for (const name of names) if (name) this.targets.set(`${own}#${name}`, located);
      for (const [key, value] of Object.entries(schema)) {
        if (!NOT_SCHEMAS.has(key) || HAS_NAMES.test(pointer)) this.index(value, join(pointer, key), own);
      }
    }
  }

  /** The target of a reference. Nothing is loaded from elsewhere. */
  dereference(ref: string, base: string): Located {
    const position = ref.indexOf('#');
    const uri = position < 0 ? ref : ref.slice(0, position);
    const document = uri ? resolve(uri, base) : base;
    const name = position < 0 ? '' : decode(ref.slice(position + 1));
    const named = this.targets.get(name && !name.startsWith('/') ? `${document}#${name}` : `${document}`);
    if (!named) throw new UnsupportedReferenceError(ref);
    let target = named;
    if (name.startsWith('/')) {
      for (const part of name.slice(1).split('/')) {
        const key = part.replace(/~1/g, '/').replace(/~0/g, '~');
        const { schema } = target;
        if (typeof schema !== 'object' || schema === null || !Object.hasOwn(schema, key)) {
          throw new UnsupportedReferenceError(ref);
        }
        target = this.child(target, key);
      }
    }
    if (!isObject(target.schema) && typeof target.schema !== 'boolean') throw new UnsupportedReferenceError(ref);
    return target;
  }
}

function decode(fragment: string): string {
  try {
    return decodeURIComponent(fragment);
  } catch {
    return fragment;
  }
}
