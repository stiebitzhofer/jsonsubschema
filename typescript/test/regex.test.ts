import assert from 'node:assert/strict';
import { test } from 'node:test';

import { Automaton } from '../src/automaton';
import { UnsupportedRegexError } from '../src';
import { Pattern } from '../src/regex';

const PATTERNS = [
  '', '^$', 'a', '^a', 'a$', '^a$', '^a|b$', '^(a|b)$', '^(?:a|^b)c', '(a$|b)', '^a*$', '^a+b?$', '^a{2}$', '^a{2,}$',
  '^a{1,3}$', '^(ab){2}$', '^[a-c]+$', '^[^a-c]+$', '^[-a]$', '^[\\w-]+$', '^\\d+$', '^\\D\\S\\W$', '^\\u0061\\x62$',
  '^\\ud83d\\ude00$', '^😀{2}$', '^.$', '^(?<name>a)b*?$', 'a.b', '^\\.\\$$', '^(a|)b$', '(a+|b)+c', '^a{0}b$',
];
const STRINGS = [
  '', 'a', 'b', 'c', 'ab', 'ba', 'aa', 'aaa', 'aaaa', 'abab', 'abc', 'xay', 'b*', '-', 'a-1', '12', '1 2', 'x_.',
  '😀', '😀😀', '.$', 'aXb', 'cba', 'aabbc',
];

test('automata agree with the built-in regular expressions', () => {
  for (const source of PATTERNS) {
    const { automaton } = Pattern.from(source);
    const complement = automaton.complement();
    const regex = new RegExp(source, 'u');
    for (const string of STRINGS) {
      const expected = regex.test(string);
      assert.equal(automaton.accepts(string), expected, `${source} on ${string}`);
      assert.equal(complement.accepts(string), !expected);
      if (expected) assert.ok(automaton.acceptsLength([...string].length, [...string].length));
    }
  }
});

test('combinations of automata', () => {
  for (const i of PATTERNS) {
    for (const j of PATTERNS) {
      const [a, b] = [Pattern.from(i).automaton, Pattern.from(j).automaton];
      const [both, either, difference] = [a.intersect(b), a.union(b), a.difference(b)];
      for (const string of STRINGS) {
        const [x, y] = [a.accepts(string), b.accepts(string)];
        assert.equal(both.accepts(string), x && y);
        assert.equal(either.accepts(string), x || y);
        assert.equal(difference.accepts(string), x && !y);
      }
    }
  }
});

test('automata of equal languages have the same key', () => {
  for (const [a, b] of [['^(a|b)$', '^[ab]$'], ['^aa*$', '^a+$'], ['', '^.*$'], ['^(a|ab)(c|bcd)$', '^a(c|bcd|bc|bbcd)$']]) {
    assert.equal(Pattern.from(a).automaton.key, Pattern.from(b).automaton.key);
  }
  assert.equal(Automaton.literals(['b', 'a', 'ab']).key, Pattern.from('^(a|ab|b)$').automaton.key);
  assert.ok(Automaton.literals([]).isEmpty);
});

test('lengths of accepted strings', () => {
  const { automaton } = Pattern.from('^(aaa)+$');
  assert.ok(automaton.acceptsLength(4, 6));
  assert.ok(!automaton.acceptsLength(4, 5));
  assert.ok(automaton.acceptsLength(1e9, 1e9 + 2));
  assert.ok(!automaton.acceptsLength(1e9 + 3, 1e9 + 4)); // 1e9 + 2 is a multiple of 3
  assert.ok(automaton.acceptsLength(7, Infinity));
});

test('only the given strings are accepted', () => {
  const { automaton } = Pattern.from('^[ab]c?$');
  assert.ok(automaton.acceptsOnly(['a', 'b', 'ac', 'bc', 'd']));
  assert.ok(!automaton.acceptsOnly(['a', 'b', 'ac']));
  assert.ok(!Pattern.from('^a*$').automaton.acceptsOnly(['', 'a']));
});

test('unsupported patterns', () => {
  for (const source of ['(?=a)', '\\bfoo', '(a)\\1', '\\p{L}', '[]a]', 'a**', '(', '[b-a]', 'a{2,1}', '^(a$)+b']) {
    assert.throws(() => Pattern.from(source).automaton, UnsupportedRegexError, source);
  }
  // Values can still be tested.
  assert.ok(Pattern.from('^(?=a)').matches('ab'));
  assert.throws(() => Pattern.from('^(a{1,1000}){1,1000}$').automaton, UnsupportedRegexError);
});
