# jsonsubschema for TypeScript

Checks whether every JSON document that complies with one schema also complies with another one. This is a port of the
Python implementation in this repository, and both have to give the same answers for the [shared test data](../conformance).

## Usage

It requires Node.js 20 or higher. The package is not published yet, so build it first:
```bash
npm ci
npm run build
```

```ts
import { explainSubschema, isEquivalent, isSubschema, UnsupportedError } from 'jsonsubschema';

isSubschema({ type: 'integer' }, { type: ['integer', 'string'] }); // true
isEquivalent({ type: 'integer' }, { type: 'number', multipleOf: 1 }); // true

explainSubschema(
  { type: 'object', properties: { size: { type: 'number', minimum: 0 } } },
  { type: 'object', properties: { size: { type: 'number', minimum: 5 } } });
// [{ field: '/size', path: '/properties/size', basePath: '/properties/size/minimum', rule: 'minimum',
//    message: 'The lower limit must be at least as strict as minimum 5, but minimum is 0.' }]
```

All functions are synchronous and accept `{ ignoreFormat: true }` as last argument, which treats `format` as an annotation.
See the [main README](../README.md) for the meaning of the reasons and the supported schemas.

On the command line:
```bash
node dist/src/cli.js [--explain] [--ignore-format] lhs.json rhs.json
```

## Results

* `true` means that there is a proof. `false` usually means that there is a counterexample, but may also mean that no proof
  was found.
* An `UnsupportedError` is thrown if a schema contains something that we cannot reason about. Its subclasses tell what.
* An `InvalidSchemaError` is thrown if a schema is not valid according to its draft.

## Differences from the Python version

* There is neither `meetSchemas` nor `joinSchemas`.
* References are only resolved within the document, taking `$id` and `$anchor` into account. Nothing is ever loaded from
  elsewhere.
* Numbers are what `JSON.parse` returns. So integers beyond 2<sup>53</sup> may already have been rounded.
* As in Python, `.` in a pattern matches line breaks when patterns are compared, and `\s` only refers to ASCII characters.

## Development

`npm test` compiles everything and runs the tests, including the shared test data.
