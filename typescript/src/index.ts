import { Schema, withMemo } from './checkers';
import { Compiler, Options } from './compiler';
import { SchemaDocument } from './document';
import { Explainer, Reason } from './explainer';

export * from './errors';
export type { Options, Reason };

/** A schema of any draft up to 2019-09 as parsed from JSON. */
export type JsonSchema = boolean | object;

function prepare(schema: JsonSchema, options: Options): { compiler: Compiler; canonical: Schema } {
  const document = new SchemaDocument(schema);
  const compiler = new Compiler(document, options);
  return { compiler, canonical: compiler.compile(schema, document.root.base) };
}

/**
 * Whether each document that complies with the first schema also complies with
 * the second one. If we cannot decide this, the result is false, or an
 * UnsupportedError is thrown.
 */
export function isSubschema(lhs: JsonSchema, rhs: JsonSchema, options: Options = {}): boolean {
  return withMemo(() => prepare(lhs, options).canonical.isSubtype(prepare(rhs, options).canonical));
}

/** Whether both schemas accept the same documents. */
export function isEquivalent(lhs: JsonSchema, rhs: JsonSchema, options: Options = {}): boolean {
  return withMemo(() => {
    const [{ canonical: a }, { canonical: b }] = [prepare(lhs, options), prepare(rhs, options)];
    return a.isSubtype(b) && b.isSubtype(a);
  });
}

/**
 * The reasons why the first schema is not a subschema of the second one, or an
 * empty list if it is one.
 */
export function explainSubschema(lhs: JsonSchema, rhs: JsonSchema, options: Options = {}): Reason[] {
  return withMemo(() => {
    const { compiler, canonical } = prepare(lhs, options);
    return new Explainer(compiler, new Compiler(new SchemaDocument(rhs), options)).explain(canonical);
  });
}
