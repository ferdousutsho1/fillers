import { describe, expect, it } from 'vitest';
import { buildParagraphs, deletedWords, visibleParagraphs, wordAt, wordNear } from './virtual';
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

describe('wordNear', () => {
  const W = (i: number, start: number, end: number) => ({ id: i, text: `w${i}`, start, end, speaker: null, kind: 'word', corrected: null, display: `w${i}` }) as Word;
  const ws = [W(0, 0, 1), W(1, 2, 3), W(2, 5, 6), W(3, 8, 9)];
  const sr = 10;

  it('picks the word containing the sample', () => {
    expect(wordNear(ws, new Set(), 25, sr)).toBe(1);
  });

  it('in a pause, picks the nearest word edge', () => {
    expect(wordNear(ws, new Set(), 36, sr)).toBe(1); // 0.6 s after w1 ends, 1.4 s before w2
    expect(wordNear(ws, new Set(), 44, sr)).toBe(2);
  });

  it('skips deleted words', () => {
    expect(wordNear(ws, new Set([1]), 25, sr)).toBe(0);
    expect(wordNear(ws, new Set([0, 1, 2, 3]), 25, sr)).toBe(-1);
  });

  it('before the first or after the last word', () => {
    expect(wordNear(ws, new Set(), 0, sr)).toBe(0);
    expect(wordNear(ws, new Set(), 999, sr)).toBe(3);
  });
});

describe('wordNear in edited time', () => {
  const W = (i: number, start: number, end: number) => ({ id: i, text: `w${i}`, start, end, speaker: null, kind: 'word', corrected: null }) as Word;
  // sr 1000: B 0-1 s, a kept 0.8 s pause, a cut [1.8 s, 3.8 s), then C at 3.83 s.
  const ws = [W(0, 0, 1), W(1, 3.83, 4.2)];
  const toEdited = (src: number) => (src < 1800 ? src : src >= 3800 ? src - 2000 : 1800);

  it('measures the pause as the timeline shows it, not as the source has it', () => {
    // 5 ms before the cut marker: on screen C is 35 ms away, B is 795 ms away
    expect(wordNear(ws, new Set(), 1795, 1000, toEdited)).toBe(1);
    expect(wordNear(ws, new Set(), 1795, 1000)).toBe(0); // in source time B is nearer
  });
});

describe('deletedWords with cuts', () => {
  it('a word a cut was made for is deleted even if a sliver of it is kept', () => {
    const words = [w(0, 0, 1), w(1, 1.2, 1.8), w(2, 2, 3)];
    // the cut for word 1 stops 20 ms short of its timed end
    const ranges: Range[] = [[0, 57600], [85440, 144000]];
    const cuts = [{ start: 57600, end: 85440, word_ids: [1] }];
    expect([...deletedWords(words, ranges, 48000)]).toEqual([]);
    expect([...deletedWords(words, ranges, 48000, cuts)]).toEqual([1]);
  });
});
