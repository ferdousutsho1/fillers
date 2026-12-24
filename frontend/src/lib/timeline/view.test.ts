import { describe, expect, it } from 'vitest';
import type { Word } from '../types';
import { TimeMap, type Seg } from './map';
import { cutMarkers, markerAt, pan, wordBoxes, zoomAround, revealSpan } from './view';

const seg = (start: number, end: number, o: Partial<Seg> = {}): Seg => ({ start, end, muted: false, fadeIn: 0, fadeOut: 0, ...o });
const W = (id: number, start: number, end: number): Word =>
  ({ id, text: `w${id}`, start, end, speaker: null, kind: 'word', corrected: null }) as Word;

describe('zoomAround and pan', () => {
  it('keeps the anchor under the pointer', () => {
    const v = zoomAround({ start: 0, end: 1000 }, 0.5, 400, 0.4, 10, 5000);
    expect(v.end - v.start).toBe(500);
    expect(v.start + 0.4 * (v.end - v.start)).toBeCloseTo(400);
  });

  it('clamps to the length and the minimum span', () => {
    expect(zoomAround({ start: 0, end: 1000 }, 100, 500, 0.5, 10, 5000)).toEqual({ start: 0, end: 5000 });
    const tiny = zoomAround({ start: 0, end: 1000 }, 0.0001, 500, 0.5, 10, 5000);
    expect(tiny.end - tiny.start).toBe(10);
  });

  it('pan stays inside the timeline', () => {
    expect(pan({ start: 100, end: 600 }, -1000, 5000)).toEqual({ start: 0, end: 500 });
    expect(pan({ start: 100, end: 600 }, 99999, 5000)).toEqual({ start: 4500, end: 5000 });
  });
});

describe('wordBoxes', () => {
  // sr 10: words at 0-1 s, 2-3 s (cut), 5-6 s. Plan: [0,20) kept, cut [20,40), [40,100) kept.
  const words = [W(0, 0, 1), W(1, 2, 3), W(2, 5, 6)];
  const map = new TimeMap([seg(0, 20), seg(40, 100)]);

  it('edited view: drops deleted words and places later words at edited time', () => {
    const boxes = wordBoxes(words, new Set([1]), map, { start: 0, end: 80 }, 800, 10);
    expect(boxes.map((b) => b.i)).toEqual([0, 2]);
    expect(boxes[1].x0).toBeCloseTo(((50 - 20) / 80) * 800);
    expect(boxes[1].x1).toBeCloseTo(((60 - 20) / 80) * 800);
  });

  it('original view: every word at source time', () => {
    const boxes = wordBoxes(words, new Set([1]), null, { start: 0, end: 100 }, 1000, 10);
    expect(boxes.map((b) => [b.i, b.x0, b.x1])).toEqual([[0, 0, 100], [1, 200, 300], [2, 500, 600]]);
  });

  it('skips words outside the view', () => {
    expect(wordBoxes(words, new Set(), null, { start: 45, end: 70 }, 250, 10).map((b) => b.i)).toEqual([2]);
  });
});

describe('cutMarkers', () => {
  it('one marker per cut region, with its style and source region', () => {
    const segs = [
      seg(0, 100, { fadeOut: 5 }), seg(200, 300, { fadeIn: 5 }), // crossfade over [100,200)
      seg(300, 350, { muted: true }), // silence [300,350)
      seg(350, 400), seg(400, 420, { muted: true }), // gap: muted [400,420) of the cut [400,500)
      seg(500, 600), // then a plain cut [600,700) to the end
    ];
    const m = cutMarkers(segs, 700);
    expect(m.map((x) => [x.style, x.start, x.end, x.out, x.outEnd])).toEqual([
      ['crossfade', 100, 200, 100, 100],
      ['silence', 300, 350, 200, 250],
      ['gap', 400, 500, 300, 320],
      ['plain', 600, 700, 420, 420],
    ]);
  });

  it('a cut at the very start gets a marker at 0', () => {
    expect(cutMarkers([seg(50, 100)], 100).map((x) => [x.style, x.start, x.end, x.out])).toEqual([['plain', 0, 50, 0]]);
  });
});

describe('markerAt', () => {
  const ms = cutMarkers([seg(0, 100), seg(200, 300), seg(300, 350, { muted: true }), seg(350, 400)], 400);
  const xOf = (u: number) => u; // 1 px per sample for the test

  it('hits a marker only in the ruler, within the hit distance', () => {
    expect(markerAt(ms, 103, 5, xOf, 16)?.start).toBe(100);
    expect(markerAt(ms, 103, 25, xOf, 16)).toBeNull(); // the word strip belongs to words
    expect(markerAt(ms, 120, 5, xOf, 16)).toBeNull();
  });

  it('a muted band is hit anywhere across it in the ruler', () => {
    expect(markerAt(ms, 225, 5, xOf, 16)?.style).toBe('silence');
  });
});

describe('revealSpan', () => {
  const sr = 48000, len = 1400 * sr, w = 1200;
  it('zooms in on a word that would be a sliver, and centres it', () => {
    const v = revealSpan({ start: 0, end: len }, 700 * sr, 700.2 * sr, w, sr, len);
    expect((v.end - v.start) / sr).toBeCloseTo(8, 5);
    expect((v.start + v.end) / 2 / sr).toBeCloseTo(700.1, 5);
  });
  it('leaves a readable view with the word in sight alone', () => {
    const v = { start: 10 * sr, end: 20 * sr };
    expect(revealSpan(v, 14 * sr, 14.3 * sr, w, sr, len)).toBe(v);
  });
  it('scrolls without changing the zoom when the word is out of sight', () => {
    const v = revealSpan({ start: 10 * sr, end: 20 * sr }, 90 * sr, 90.4 * sr, w, sr, len);
    expect(v.end - v.start).toBeCloseTo(10 * sr, 3);
    expect(v.start).toBeLessThan(90 * sr);
    expect(v.end).toBeGreaterThan(90.4 * sr);
  });
  it('stays inside the timeline at its ends, and never zooms out', () => {
    expect(revealSpan({ start: 0, end: len }, 0, 0.2 * sr, w, sr, len).start).toBe(0);
    const short = 2 * sr;
    expect(revealSpan({ start: 0, end: short }, 0, 0.2 * sr, w, sr, short)).toEqual({ start: 0, end: short });
  });
});
