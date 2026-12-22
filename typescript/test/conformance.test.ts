import assert from 'node:assert/strict';
import { readdirSync, readFileSync } from 'node:fs';
import { join } from 'node:path';
import { test } from 'node:test';

import Ajv2019 from 'ajv/dist/2019';

import { explainSubschema, isEquivalent, isSubschema, JsonSchema, Reason, UnsupportedError } from '../src';

const CONFORMANCE = join(__dirname, '..', '..', '..', 'conformance');
const COFFEE = join(CONFORMANCE, 'coffee');

function load(...path: string[]): any {
  return JSON.parse(readFileSync(join(...path), 'utf8'));
}

const chain = load(COFFEE, 'chain.json');
const schemas = new Map<string, JsonSchema>(
  readdirSync(join(COFFEE, 'schemas')).map((i) => [i, load(COFFEE, 'schemas', i)]));

test('coffee: assertions', () => {
  for (const { lhs, rhs, isSubschema: expected, reason } of chain.assertions) {
    assert.equal(isSubschema(schemas.get(lhs)!, schemas.get(rhs)!), expected, `${lhs} <: ${rhs}: ${reason}`);
  }
});

test('coffee: reasons', () => {
  for (const { lhs, rhs, isSubschema: expected, reasons } of chain.assertions) {
    const actual = explainSubschema(schemas.get(lhs)!, schemas.get(rhs)!);
    assert.equal(actual.length === 0, expected);
    if (reasons) {
      assert.deepEqual(
        actual.map(({ field, path, basePath, rule }: Reason) => ({ field, path, basePath, rule })), reasons);
    }
  }
});

test('coffee: every schema is equivalent to itself', () => {
  for (const [name, schema] of schemas) assert.ok(isEquivalent(schema, structuredClone(schema)), name);
});

test('coffee: documents agree with all pairs', () => {
  const ajv = new Ajv2019({
    strict: false, formats: { date: /^\d{4}-\d\d-\d\d$/ }, logger: false,
  });
  const validators = [...schemas].map(([name, schema]) => ({ name, schema, isValid: ajv.compile(schema) }));
  const documents = readdirSync(join(COFFEE, 'documents')).map((i) => load(COFFEE, 'documents', i));
  let count = 0;
  for (const lhs of validators) {
    for (const rhs of validators) {
      if (documents.some((i) => lhs.isValid(i) && !rhs.isValid(i))) {
        count++;
        assert.equal(isSubschema(lhs.schema, rhs.schema), false, `${lhs.name} <: ${rhs.name}`);
      }
    }
  }
  assert.ok(count > 0);
});

test('pairs', () => {
  for (const { lhs, rhs, isSubschema: expected } of load(CONFORMANCE, 'pairs.json')) {
    const message = `${JSON.stringify(lhs)} <: ${JSON.stringify(rhs)}`;
    if (expected === 'unsupported') {
      assert.throws(() => isSubschema(lhs, rhs), UnsupportedError, message);
    } else {
      assert.equal(isSubschema(lhs, rhs), expected, message);
    }
  }
});
