import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import test from 'node:test';
import { nextQuotePair, parseQuotes } from '../src/quoteRotation.ts';

test('both quote positions together visit every bundled quote', async () => {
  const quotes = parseQuotes(await readFile(new URL('../src/motivational-quotes.txt', import.meta.url), 'utf8'));
  assert.equal(quotes.length, 1000);
  const seen = new Set();
  const start = 384;
  let index = start;
  do {
    seen.add(quotes[index]);
    seen.add(quotes[(index + 1) % quotes.length]);
    index = nextQuotePair(index, quotes.length);
  } while (index !== start);
  assert.equal(seen.size, quotes.length);
});
