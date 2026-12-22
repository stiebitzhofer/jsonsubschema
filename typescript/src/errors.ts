/** Thrown if a schema is not valid according to its draft. */
export class InvalidSchemaError extends Error {
  override name = 'InvalidSchemaError';
}

/** Thrown if we cannot decide whether there is a subschema relation. */
export class UnsupportedError extends Error {
  override name = 'UnsupportedError';
}

export class UnsupportedRecursiveRefError extends UnsupportedError {
  override name = 'UnsupportedRecursiveRefError';
  constructor(readonly ref: string) {
    super(`Recursive schemas are not supported: ${ref}`);
  }
}

export class UnsupportedReferenceError extends UnsupportedError {
  override name = 'UnsupportedReferenceError';
  constructor(readonly ref: string) {
    super(`The reference ${ref} does not point to a schema within the document.`);
  }
}

export class UnsupportedDraftError extends UnsupportedError {
  override name = 'UnsupportedDraftError';
  constructor(readonly uri: string) {
    super(`${uri} is not supported, only drafts up to 2019-09.`);
  }
}

export class UnsupportedKeywordError extends UnsupportedError {
  override name = 'UnsupportedKeywordError';
  constructor(readonly keyword: string) {
    super(`The keyword ${keyword} is not supported.`);
  }
}

export class UnsupportedNumberError extends UnsupportedError {
  override name = 'UnsupportedNumberError';
  constructor(readonly value: number) {
    super(`The number ${value} is not supported.`);
  }
}

export class UnsupportedRegexError extends UnsupportedError {
  override name = 'UnsupportedRegexError';
  constructor(readonly pattern: string) {
    super(`Reasoning about the regex ${JSON.stringify(pattern)} is not supported.`);
  }
}

export class UnsupportedNegationError extends UnsupportedError {
  override name = 'UnsupportedNegationError';
  constructor(kind: 'array' | 'object') {
    super(`Negating this ${kind} schema is not supported.`);
  }
}
