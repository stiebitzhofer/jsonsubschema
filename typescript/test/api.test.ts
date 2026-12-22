import assert from 'node:assert/strict';
import { execFileSync, spawnSync } from 'node:child_process';
import { mkdtempSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { test } from 'node:test';

import {
  explainSubschema, InvalidSchemaError, isEquivalent, isSubschema, UnsupportedDraftError, UnsupportedError,
  UnsupportedKeywordError, UnsupportedNumberError, UnsupportedRecursiveRefError, UnsupportedReferenceError,
} from '../src';
import { hasFormat } from '../src/formats';

const DRAFT_4 = 'http://json-schema.org/draft-04/schema#';
const DRAFT_7 = 'http://json-schema.org/draft-07/schema#';
const DRAFT_2019 = 'https://json-schema.org/draft/2019-09/schema';

test('numbers are exact', () => {
  const multipleOf = (i: number): object => ({ type: 'number', multipleOf: i });
  assert.ok(isSubschema(multipleOf(0.3), multipleOf(0.1)));
  assert.ok(isSubschema({ enum: [0.3, 1.1, 1e-7] }, multipleOf(1e-7)));
  assert.ok(!isSubschema(multipleOf(0.1), multipleOf(0.3)));
  assert.ok(isSubschema({ enum: [-0.5] }, { type: 'number', maximum: -0.5 }));
  assert.ok(isEquivalent({ type: 'number', multipleOf: 1 }, { type: 'integer' }));
  assert.throws(() => isSubschema({ maximum: Infinity }, {}), UnsupportedNumberError);
});

test('schemas are not modified, and no results are kept', () => {
  const lhs: any = { type: 'object', properties: { a: { enum: [1, 'x'] } }, required: ['a'] };
  const rhs = { oneOf: [{ required: ['a'] }, { required: ['b'], not: { required: ['a'] } }] };
  const copy = structuredClone([lhs, rhs]);
  assert.ok(isSubschema(lhs, rhs));
  assert.deepEqual([lhs, rhs], copy);
  delete lhs.required;
  assert.ok(!isSubschema(lhs, rhs));
});

test('boolean schemas', () => {
  const [all, none] = [{ $schema: DRAFT_7 }, { $schema: DRAFT_7, not: true }];
  assert.ok(isSubschema(none, all));
  assert.ok(!isSubschema(all, none));
});

test('names of builtin properties', () => {
  const schema = (type: string): object => JSON.parse(
    `{"type":"object","properties":{"__proto__":{"type":"${type}"},"constructor":{"type":"${type}"}}}`);
  assert.ok(isSubschema(schema('integer'), schema('number')));
  assert.ok(!isSubschema(schema('number'), schema('integer')));
  assert.equal(explainSubschema(schema('number'), schema('integer')).length, 2);
  assert.ok(!isSubschema({ type: 'object' }, { type: 'object', required: ['toString'] }));
});

test('drafts', () => {
  assert.throws(() => isSubschema({ $schema: 'https://json-schema.org/draft/2020-12/schema' }, {}), UnsupportedDraftError);
  assert.throws(() => isSubschema({ type: 'text' }, {}), InvalidSchemaError);
  assert.throws(() => isSubschema({ $schema: DRAFT_4, exclusiveMinimum: 1 }, {}), InvalidSchemaError);
  assert.throws(() => isSubschema({ $schema: DRAFT_7, propertyNames: { maxLength: 1 } }, {}), UnsupportedKeywordError);
  assert.ok(isSubschema(
    { $schema: DRAFT_7, exclusiveMinimum: 1 }, { $schema: DRAFT_4, minimum: 1, exclusiveMinimum: true }));
  // Unknown keywords are ignored, but only if there is a declared draft.
  assert.ok(isSubschema({ $schema: DRAFT_4 }, { $schema: DRAFT_4, contains: { type: 'null' } }));
  assert.throws(() => isSubschema({}, { contains: { type: 'null' } }), UnsupportedKeywordError);
});

test('references', () => {
  const integer = { $schema: DRAFT_7, type: 'integer' };
  const check = (schema: object): void => {
    assert.ok(isSubschema(integer, { $schema: DRAFT_7, ...schema }));
    assert.ok(!isSubschema({ $schema: DRAFT_7, type: 'string' }, { $schema: DRAFT_7, ...schema }));
  };
  check({ $ref: '#/definitions/a~1b%20c', definitions: { 'a/b c': { type: 'number' } } });
  check({ $id: 'https://example.com/root.json', allOf: [{ $ref: 'root.json#/definitions/x' }],
    definitions: { x: { type: 'number' } } });
  check({ $id: 'https://example.com/root.json', allOf: [{ $ref: 'other.json' }],
    definitions: { x: { $id: 'other.json', $ref: '#/definitions/y' },
      z: { $id: 'other.json', allOf: [{ $ref: '#/definitions/y' }], definitions: { y: { type: 'number' } } } } });
  check({ allOf: [{ $ref: '#x' }], definitions: { x: { $id: '#x', type: 'number' } } });
  check({ $id: 'urn:example:root', allOf: [{ $ref: '#/definitions/x' }], definitions: { x: { type: 'number' } } });
  // Since Draft 2019-09, keywords next to a reference are in effect.
  const anchor = { $schema: DRAFT_2019, $ref: '#x', maximum: 5, $defs: { x: { $anchor: 'x', type: 'number' } } };
  assert.ok(isSubschema({ $schema: DRAFT_2019, type: 'integer', maximum: 5 }, anchor));
  assert.ok(!isSubschema({ $schema: DRAFT_2019, type: 'integer' }, anchor));
  // A constant is not a reference.
  assert.ok(isEquivalent({ const: { $ref: '#/none' } }, { enum: [{ $ref: '#/none' }] }));

  for (const $ref of ['#/definitions/none', 'https://example.com/none.json', '#none', '#/type']) {
    assert.throws(() => isSubschema(integer, { type: 'array', items: { $ref } }), UnsupportedReferenceError, $ref);
  }
  for (const schema of [{ properties: { a: { $ref: '#' } } }, { allOf: [{ $ref: '#' }] }, { $ref: '#' }]) {
    assert.throws(() => isSubschema(schema, {}), UnsupportedRecursiveRefError);
    assert.throws(() => isSubschema({}, schema), UnsupportedRecursiveRefError);
    assert.throws(() => explainSubschema({}, schema), UnsupportedRecursiveRefError);
  }
});

test('formats', () => {
  const email = { type: 'string', format: 'email' };
  assert.ok(isSubschema(email, { type: 'string', format: 'idn-email' }));
  assert.ok(!isSubschema({ type: 'string' }, email));
  assert.ok(isSubschema({ type: 'string' }, email, { ignoreFormat: true }));
  assert.deepEqual(explainSubschema({ type: 'string' }, email, { ignoreFormat: true }), []);
  const expected: [string, string, boolean | null][] = [
    ['date', '2032-02-29', true], ['date', '2031-02-29', false], ['date', '2100-02-29', false], ['date', '2000-02-29', true],
    ['date', '0000-01-01', null], ['date', '2031-13-01', false], ['date', '2031-01-00', false],
    ['time', '12:00:00Z', true], ['time', '12:00:60Z', null], ['date-time', '2031-01-01T12:00:00+01:00', true],
    ['date-time', '2031-01-01 12:00:00Z', null], ['date-time', '2031-01-01', false],
    ['duration', 'P1D', true], ['duration', 'P1Y1D', null], ['duration', 'P', false], ['duration', '1D', false],
    ['email', 'a@b.co', true], ['email', 'a', false], ['email', 'a b@c', null], ['hostname', 'a.b', true], ['hostname', '', false],
    ['ipv4', '1.2.3.4', true], ['ipv4', '1.2.3.256', false], ['ipv4', '1.2.3.04', null],
    ['ipv6', '::', true], ['ipv6', '::1', true], ['ipv6', '1:2:3:4:5:6:7:8', true], ['ipv6', '1:2:3:4:5:6:1.2.3.4', true],
    ['ipv6', '::ffff:1.2.3.4', true], ['ipv6', '1::2::3', false], ['ipv6', '1:2:3', false], ['ipv6', ':1:2:3:4:5:6:7', false],
    ['ipv6', '1:2:3:4:5:6:7::8:9', false], ['ipv6', '12345::', false], ['ipv6', '1.2.3.4', false], ['ipv6', ':::', false],
    ['ipv6', '::1.2.3', false], ['ipv6', '::1%eth0', null], ['uuid', '123e4567-e89b-12d3-a456-426614174000', true],
    ['uri', 'https://example.com/a?b#c', true], ['uri', '/a', false], ['uri', 'mailto:a', null],
    ['uri-reference', '/a', true], ['iri', 'https://é.com', null], ['json-pointer', '/a~1b', true], ['json-pointer', 'a', false],
    ['regex', '(', null],
  ];
  for (const [name, value, result] of expected) assert.equal(hasFormat(value, name), result, `${name} ${value}`);
});

test('reasons', () => {
  assert.deepEqual(explainSubschema(
    { type: 'object', properties: { size: { type: 'integer', minimum: 0 } } },
    { type: 'object', properties: { size: { minimum: 5 } } },
  ), [{
    field: '/size', path: '/properties/size', basePath: '/properties/size/minimum', rule: 'minimum',
    message: 'The lower limit must be at least as strict as minimum 5, but minimum is 0.',
  }]);
  const [{ causes }] = explainSubschema({ enum: ['a', 1] }, { anyOf: [{ type: 'string' }, { type: 'null' }] });
  assert.equal(causes?.[0].basePath, '/anyOf/0/type');
  // What cannot be decided is only an error if there is nothing else to report.
  const unsupported = { not: { type: 'object', additionalProperties: { type: 'string' }, properties: { a: {} } } };
  assert.equal(explainSubschema({}, { ...unsupported, type: 'string' })[0].rule, 'type');
  assert.throws(() => explainSubschema({}, unsupported), UnsupportedError);
});

test('command line', () => {
  const directory = mkdtempSync(join(tmpdir(), 'jsonsubschema-'));
  try {
    const [integer, number, broken] = ['integer', 'number', 'broken'].map((type) => {
      const path = join(directory, `${type}.json`);
      writeFileSync(path, JSON.stringify({ type }));
      return path;
    });
    const cli = join(__dirname, '..', 'src', 'cli.js');
    const run = (...args: string[]): string => execFileSync(process.execPath, [cli, ...args], { encoding: 'utf8' });
    assert.equal(run(integer, number), 'LHS <: RHS true\n');
    assert.equal(run(number, integer), 'LHS <: RHS false\n');
    assert.match(run('--explain', number, integer), /^LHS <: RHS false\n\[\n[^]*"rule": "type"/);
    const failed = spawnSync(process.execPath, [cli, integer, broken], { encoding: 'utf8' });
    assert.equal(failed.status, 1);
    assert.match(failed.stderr, /^LHS|^\/type/);
  } finally {
    rmSync(directory, { recursive: true });
  }
});
