import { describe, expect, it } from 'vitest';
import { arrivalFrom } from './jam-arrival';

describe('arrivalFrom', () => {
  it('names the linking site and the campaign tags, never a path', () => {
    expect(arrivalFrom('https://www.youtube.com/watch?v=abc', '?utm_source=Sripathi&utm_medium=social&x=1', 'jam.openagents.org'))
      .toBe('ref=www.youtube.com;src=sripathi;med=social');
    expect(arrivalFrom('https://openagents.org/jam/explore', '', 'jam.openagents.org')).toBe('ref=openagents.org');
  });
  it('says nothing for a move inside the product, a direct visit, or junk', () => {
    expect(arrivalFrom('https://workspace.openagents.org/jam/abc', '', 'jam.openagents.org')).toBe('');
    expect(arrivalFrom('https://jam.openagents.org/a/b', '', 'jam.openagents.org')).toBe('');
    expect(arrivalFrom('', '', 'jam.openagents.org')).toBe('');
    expect(arrivalFrom('not an address', '?utm_source=<script>', 'jam.openagents.org')).toBe('');
  });
});
