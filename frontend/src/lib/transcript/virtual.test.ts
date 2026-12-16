import { describe, expect, it } from 'vitest';
import { buildParagraphs, deletedWords, visibleParagraphs, wordAt } from './virtual';
import type { Range, Word } from '../types';

const w = (id: number, start: number, end: number, speaker = 's0'): Word =>
  ({ id, text: `w${id}`, start, end, speaker, kind: 'word', corrected: null });

describe('visibleParagraphs', () => {
  const heights = Array(5000).fill(40);
  it('returns the window around the scroll position with overscan', () => {
    const v = visibleParagraphs(heights, 4000, 400, 5);
    expect(v.first).toBe(95);
    expect(v.last).toBe(115);
    expect(v.offsetTop).toBe(95 * 40);
    expect(v.total).toBe(5000 * 40);
  });
  it('clamps at the start and end', () => {
    expect(visibleParagraphs(heights, 0, 400, 5).first).toBe(0);
    expect(visibleParagraphs(heights, 10_000_000, 400, 5).last).toBe(4999);
  });
  it('handles an empty list', () => {
    expect(visibleParagraphs([], 0, 400)).toEqual({ first: 0, last: -1, offsetTop: 0, total: 0 });
  });
});

describe('buildParagraphs', () => {
  it('splits on speaker change, long pauses and size', () => {
    const words = [w(0, 0, 1), w(1, 1, 2), w(2, 2, 3, 's1'), w(3, 6, 7, 's1'), w(4, 7, 8, 's1')];
    const p = buildParagraphs(words, 2.5, 100);
    expect(p.map((x) => [x.first, x.last])).toEqual([[0, 1], [2, 2], [3, 4]]);
    expect(p[0].speakerStart).toBe(true);
    expect(p[2].speakerStart).toBe(false);
    expect(buildParagraphs(words.slice(0, 2), 99, 1).length).toBe(2);
  });
});

describe('deletedWords', () => {
  it('marks words with no kept audio', () => {
    const words = [w(0, 0, 1), w(1, 1.2, 1.8), w(2, 2, 3)];
    const ranges: Range[] = [[0, 48000], [96000, 144000]];
    expect([...deletedWords(words, ranges, 48000)]).toEqual([1]);
  });
});

describe('wordAt', () => {
  it('finds the word playing at a sample', () => {
    const words = [w(0, 0, 1), w(1, 2, 3)];
    expect(wordAt(words, 0.5 * 48000, 48000)).toBe(0);
    expect(wordAt(words, 1.5 * 48000, 48000)).toBe(0);
    expect(wordAt(words, 2.2 * 48000, 48000)).toBe(1);
  });
});
