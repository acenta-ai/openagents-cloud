import { expect, it } from 'vitest';
import { depthReached, fileKind } from './jam-page-signals';

it('names a file by one of a few kinds, never by its name', () => {
  expect(fileKind('budget-dashboard.html')).toBe('page');
  expect(fileKind('cover.PNG')).toBe('image');
  expect(fileKind('clip', 'video/mp4')).toBe('video');
  expect(fileKind('notes.md')).toBe('document');
  expect(fileKind('rows.csv')).toBe('data');
  expect(fileKind('main.py')).toBe('code');
  expect(fileKind('archive.zip')).toBe('other');
});

it('reports how far the notes were read in quarters', () => {
  expect(depthReached(0, 500, 5000)).toBeNull();          // the first screen of a long page
  expect(depthReached(800, 500, 5000)).toBe(25);
  expect(depthReached(3300, 500, 5000)).toBe(75);
  expect(depthReached(4500, 500, 5000)).toBe(100);
  expect(depthReached(0, 500, 500)).toBe(100);            // a page that fits is read
  expect(depthReached(0, 0, 0)).toBeNull();
});
