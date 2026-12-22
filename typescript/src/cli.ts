#!/usr/bin/env node
import { readFileSync } from 'node:fs';
import { parseArgs } from 'node:util';

import { explainSubschema, isSubschema } from './index';

const USAGE = `Usage: jsonsubschema [--explain] [--ignore-format] LHS RHS

Checks whether the JSON schema in the file LHS is a subschema of the one in RHS.

  --explain        Print the reasons if it is not
  --ignore-format  Treat format as an annotation that does not restrict strings
  --help           Show this message`;

function main(): void {
  const { values, positionals } = parseArgs({
    allowPositionals: true,
    options: {
      explain: { type: 'boolean' },
      'ignore-format': { type: 'boolean' },
      help: { type: 'boolean' },
    },
  });
  if (values.help) {
    console.log(USAGE);
    return;
  }
  if (positionals.length !== 2) throw new Error(USAGE);
  const [lhs, rhs] = positionals.map((i) => JSON.parse(readFileSync(i, 'utf8')));
  const options = { ignoreFormat: values['ignore-format'] };
  if (values.explain) {
    const reasons = explainSubschema(lhs, rhs, options);
    console.log(`LHS <: RHS ${!reasons.length}`);
    if (reasons.length) console.log(JSON.stringify(reasons, null, 2));
  } else {
    console.log(`LHS <: RHS ${isSubschema(lhs, rhs, options)}`);
  }
}

try {
  main();
} catch (e) {
  console.error(e instanceof Error ? e.message : e);
  process.exitCode = 1;
}
