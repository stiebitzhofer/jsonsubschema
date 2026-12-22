/**
 * Relations between the formats of strings, and checks of single values.
 *
 * Unknown formats are supported, but only known to be equivalent to themselves.
 */

/** All formats that include the given one. They are transitive. */
const INCLUDED_BY = new Map([
  ['email', ['idn-email']],
  ['hostname', ['idn-hostname']],
  ['uri', ['uri-reference', 'iri', 'iri-reference']],
  ['uri-reference', ['iri-reference']],
  ['iri', ['iri-reference']],
]);

/** No string has more than one of these formats. */
const DISJOINT = new Set(['date', 'time', 'date-time', 'duration', 'email', 'idn-email', 'ipv4', 'ipv6', 'uuid']);

/** Whether all strings of the narrow format have the wide one, too. */
export function includes(wide: string, narrow: string): boolean {
  return wide === narrow || (INCLUDED_BY.get(narrow)?.includes(wide) ?? false);
}

export function areDisjoint(a: string, b: string): boolean {
  return DISJOINT.has(a) && DISJOINT.has(b) && !includes(a, b) && !includes(b, a);
}

/** Whether there may be strings that have all of the required formats, but none
 *  of the excluded ones. */
export function isConsistent(required: readonly string[], excluded: readonly string[]): boolean {
  return !excluded.some((i) => required.some((j) => includes(i, j)))
    && !required.some((i) => required.some((j) => areDisjoint(i, j)));
}

/** Drop formats that are implied by other ones. */
export function simplify(
  required: readonly string[], excluded: readonly string[],
): { required: string[]; excluded: string[] } {
  return {
    required: [...new Set(required)].filter((i) =>
      !required.some((j) => i !== j && includes(i, j))).sort(),
    excluded: [...new Set(excluded)].filter((i) =>
      !excluded.some((j) => i !== j && includes(j, i))
      && !required.some((j) => areDisjoint(i, j))).sort(),
  };
}

/** Whether a string has a format, or null if we do not know, or if validators
 *  are likely to disagree. */
export function hasFormat(value: string, name: string): boolean | null {
  return CHECKS.get(name)?.(value) ?? null;
}

type Check = (value: string) => boolean | null;

function full(...parts: string[]): RegExp {
  return new RegExp(`^(?:${parts.join('')})$`);
}

const HOST_LABEL = '[A-Za-z0-9]([A-Za-z0-9-]{0,61}[A-Za-z0-9])?';
const HOST = `${HOST_LABEL}(\\.${HOST_LABEL})*`;
const ATOM = '[A-Za-z0-9_+-]+';
const CHARS = "([A-Za-z0-9._~!$&'()*+,;=@/-]|%[0-9A-Fa-f]{2})*";
const TAIL = `(\\?${CHARS})?(#${CHARS})?`;
const SCHEME = '[A-Za-z][A-Za-z0-9+.-]*:';

const DATE = full('([0-9]{4})-([0-9]{2})-([0-9]{2})');
const TIME = full('([01][0-9]|2[0-3]):[0-5][0-9]:[0-5][0-9](\\.[0-9]+)?', '(Z|[+-]([01][0-9]|2[0-3]):[0-5][0-9])');
// Including leap seconds, and variants whose support differs.
const LENIENT_TIME = full('[0-9]{2}:[0-9]{2}(:[0-9]{2}([.,][0-9]+)?)?', '([Zz]|[+-][0-9]{2}(:?[0-9]{2})?)?');
const DURATION = full('P(?=.)([0-9]+Y)?([0-9]+M)?([0-9]+D)?(T(?=.)([0-9]+H)?([0-9]+M)?([0-9]+S)?)?');
const EMAIL = full(`${ATOM}(\\.${ATOM})*@${HOST}`);
const HOSTNAME = full(HOST);
const URI = full(`${SCHEME}//${HOST}(:[0-9]{1,4})?(/${CHARS})?${TAIL}`);
const URI_REFERENCE = full(`(/(?!/)|[A-Za-z0-9._~-]+(?![^/?#]))${CHARS}${TAIL}|${TAIL}`);
const ABSOLUTE = new RegExp(`^${SCHEME}`);
const NOT_IN_IRI = /[\s<>"{}|\\^`]/;
// eslint-disable-next-line no-control-regex
const ASCII = /^[\0-\x7f]*$/;

const isDate: Check = (value) => {
  const match = DATE.exec(value);
  if (!match) return false;
  const [year, month, day] = match.slice(1).map(Number);
  if (year === 0) return null;
  const isLeapYear = year % 4 === 0 && (year % 100 !== 0 || year % 400 === 0);
  const days = [31, isLeapYear ? 29 : 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31];
  return month >= 1 && month <= 12 && day >= 1 && day <= days[month - 1];
};

const isTime: Check = (value) => TIME.test(value) || (LENIENT_TIME.test(value) ? null : false);

const isDateTime: Check = (value) => {
  const results = [isDate(value.slice(0, 10)), isTime(value.slice(11))];
  const separator = value.slice(10, 11);
  if (results.includes(false) || !['T', 't', ' '].includes(separator)) return false;
  return (results[0] && results[1] && separator === 'T') || null;
};

const isDuration: Check = (value) => {
  // Units must not be skipped, but not all validators care.
  if (DURATION.test(value)) return /Y[0-9]+D|H[0-9]+S/.test(value) ? null : true;
  if (/^P[0-9]+W$/.test(value)) return true;
  return /^[+-]?P[0-9A-Z.,]+$/.test(value) ? null : false;
};

const isEmail: Check = (value) => {
  if (EMAIL.test(value)) return value.length <= 64 || null;
  return value.includes('@') ? null : false;
};

const isHostname: Check = (value) => {
  if (HOSTNAME.test(value) && value.length <= 253 && !value.includes('--') && /[A-Za-z]/.test(value)) return true;
  return !value || /\s/.test(value) ? false : null;
};

const isIPv4: Check = (value) => {
  if (!/^[0-9]{1,3}(\.[0-9]{1,3}){3}$/.test(value)) return false;
  if (value.split('.').some((i) => Number(i) > 255)) return false;
  return /(^|\.)0[0-9]/.test(value) ? null : true;
};

const isIPv6: Check = (value) => {
  if (value.includes('%') || /(:|\.)0[0-9]+\.|\.0[0-9]/.test(value)) return null;
  // An embedded IPv4 address replaces the last two groups.
  const embedded = /^(.*:)([0-9.]*\.[0-9.]*)$/.exec(value);
  if (embedded && !isIPv4(embedded[2])) return false;
  const text = embedded ? `${embedded[1]}0:0` : value;
  const parts = text.split('::');
  if (parts.length > 2) return false;
  const groups = parts.flatMap((i) => (i ? i.split(':') : []));
  return groups.every((i) => /^[0-9A-Fa-f]{1,4}$/.test(i))
    && (parts.length === 2 ? groups.length <= 7 : groups.length === 8);
};

const isUri: Check = (value) => URI.test(value) || (ASCII.test(value) && isIri(value) === null ? null : false);
const isUriReference: Check = (value) => isUri(value) || URI_REFERENCE.test(value)
  || (ASCII.test(value) && isIriReference(value) === null ? null : false);
const isIri: Check = (value) => (!ABSOLUTE.test(value) || NOT_IN_IRI.test(value) ? false : null);
const isIriReference: Check = (value) => (NOT_IN_IRI.test(value) ? false : null);

const CHECKS = new Map<string, Check>([
  ['date', isDate],
  ['time', isTime],
  ['date-time', isDateTime],
  ['duration', isDuration],
  ['email', isEmail],
  ['idn-email', isEmail],
  ['hostname', isHostname],
  ['idn-hostname', isHostname],
  ['ipv4', isIPv4],
  ['ipv6', isIPv6],
  ['uuid', (value) => /^[0-9A-Fa-f]{8}(-[0-9A-Fa-f]{4}){3}-[0-9A-Fa-f]{12}$/.test(value)],
  ['json-pointer', (value) => /^(\/([^~/]|~[01])*)*$/.test(value)],
  ['uri', isUri],
  ['uri-reference', isUriReference],
  ['iri', (value) => isUri(value) || isIri(value)],
  ['iri-reference', (value) => isUriReference(value) || isIriReference(value)],
]);
