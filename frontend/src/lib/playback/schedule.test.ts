import { describe, expect, it } from 'vitest';
import { fadeTimes, nextKept, planSchedule, sourceAt } from './schedule';
import type { Range } from '../types';

const R: Range[] = [[0, 100], [200, 300], [500, 1000]];

describe('planSchedule', () => {
  it('starting inside a cut begins at the next kept range', () => {
    const p = planSchedule(R, 150, 1000);
    expect(p[0]).toMatchObject({ srcStart: 200, srcEnd: 300, outStart: 0 });
  });

  it('starting mid-range begins at the start sample', () => {
    expect(planSchedule(R, 50, 1000)[0]).toMatchObject({ srcStart: 50, srcEnd: 100, outStart: 0 });
  });

  it('entries are back to back in output time', () => {
    const p = planSchedule(R, 0, 1000);
    for (let i = 1; i < p.length; i++) {
      expect(p[i].outStart).toBe(p[i - 1].outStart + (p[i - 1].srcEnd - p[i - 1].srcStart));
    }
    expect(p.map((e) => [e.srcStart, e.srcEnd])).toEqual([[0, 100], [200, 300], [500, 1000]]);
  });

  it('splits ranges longer than a chunk', () => {
    const p = planSchedule([[0, 250]], 0, 100);
    expect(p.map((e) => [e.srcStart, e.srcEnd])).toEqual([[0, 100], [100, 200], [200, 250]]);
  });

  it('past the end gives nothing', () => {
    expect(planSchedule(R, 1000, 100)).toEqual([]);
  });

  it('respects a stop sample', () => {
    const p = planSchedule(R, 0, 1000, 250);
    expect(p.map((e) => [e.srcStart, e.srcEnd])).toEqual([[0, 100], [200, 250]]);
  });
});

describe('sourceAt', () => {
  it('maps output position back to source sample', () => {
    const p = planSchedule(R, 50, 1000);
    expect(sourceAt(p, 0)).toBe(50);
    expect(sourceAt(p, 60)).toBe(210);
    expect(sourceAt(p, 10_000)).toBe(1000);
  });
});

describe('nextKept', () => {
  it('snaps a sample inside a cut to the next kept start', () => {
    expect(nextKept(R, 150)).toBe(200);
    expect(nextKept(R, 250)).toBe(250);
    expect(nextKept(R, 1200)).toBe(1000);
  });
});

describe('planSchedule with cut styles', () => {
  const seg = (start: number, end: number, o: Partial<{ muted: boolean; fadeIn: number; fadeOut: number }> = {}) =>
    ({ start, end, muted: false, fadeIn: 0, fadeOut: 0, ...o });

  it('a muted segment takes output time but is marked muted', () => {
    const p = planSchedule([seg(0, 100), seg(100, 150, { muted: true }), seg(150, 300)], 0, 1000);
    expect(p.map((e) => [e.srcStart, e.srcEnd, e.outStart, e.muted])).toEqual(
      [[0, 100, 0, false], [100, 150, 100, true], [150, 300, 150, false]]);
  });

  it('a crossfade gives the outgoing side a tail and the incoming side a lead-in', () => {
    const p = planSchedule([seg(0, 1000, { fadeOut: 101 }), seg(2000, 3000, { fadeIn: 101 })], 0, 10_000);
    expect(p[0]).toMatchObject({ srcStart: 0, srcEnd: 1000, outStart: 0, fadeOut: 101, tailOut: 50, leadIn: 0 });
    expect(p[1]).toMatchObject({ srcStart: 2000, srcEnd: 3000, outStart: 1000, fadeIn: 101, leadIn: 51, tailOut: 0 });
  });

  it('only the outer chunks of a segment carry its fades', () => {
    const p = planSchedule([seg(0, 100), seg(200, 1200, { fadeIn: 20, fadeOut: 20 }), seg(1300, 1400)], 0, 400);
    const mid = p.filter((e) => e.srcStart >= 200 && e.srcEnd <= 1200);
    expect(mid.map((e) => [e.fadeIn, e.fadeOut])).toEqual([[20, 0], [0, 0], [0, 20]]);
  });

  it('playback starting right at a crossfaded segment has no lead-in', () => {
    const p = planSchedule([seg(0, 100, { fadeOut: 20 }), seg(200, 300, { fadeIn: 20 })], 200, 1000);
    expect(p[0]).toMatchObject({ srcStart: 200, outStart: 0, fadeIn: 0, leadIn: 0 });
  });

  it('nextKept treats a muted segment as playable', () => {
    expect(nextKept([seg(0, 100), seg(100, 150, { muted: true }), seg(300, 400)], 120)).toBe(120);
  });
});

describe('fadeTimes', () => {
  it('a short piece between two crossfades never gets overlapping fade curves', () => {
    const sr = 48000;
    let seed = 1;
    const rnd = () => ((seed = (seed * 16807) % 2147483647) / 2147483647);
    for (let k = 0; k < 5000; k++) {
      const len = 2 + Math.floor(rnd() * 960);
      const entry = { srcStart: 0, srcEnd: len, outStart: Math.floor(rnd() * 1e7), muted: false,
        fadeIn: len, fadeOut: len, leadIn: len - Math.floor(len / 2), tailOut: Math.floor(len / 2), declickIn: 0, declickOut: 0 };
      const t0 = rnd() * 1000;
      const f = fadeTimes(entry, t0, sr);
      expect(f.out!.start).toBeGreaterThan(f.in!.start + f.in!.duration);
      expect(f.out!.duration).toBeGreaterThan(0);
    }
  });

  it('normal fades keep their exact times', () => {
    const e = { srcStart: 0, srcEnd: 48000, outStart: 48000, muted: false, fadeIn: 960, fadeOut: 960, leadIn: 480, tailOut: 480, declickIn: 0, declickOut: 0 };
    const f = fadeTimes(e, 10, 48000);
    expect(f.in!.start).toBeCloseTo(10 + (48000 - 480) / 48000, 9);
    expect(f.in!.duration).toBeCloseTo(960 / 48000, 9);
    expect(f.out!.start).toBeCloseTo(10 + (96000 - 480) / 48000, 9);
  });
});

describe('declicks at plain joins', () => {
  const seg = (start: number, end: number, o: Partial<{ muted: boolean; fadeIn: number; fadeOut: number }> = {}) =>
    ({ start, end, muted: false, fadeIn: 0, fadeOut: 0, ...o });

  it('ramps both sides of a plain cut, like the WAV export', () => {
    const p = planSchedule([seg(0, 1000), seg(2000, 3000)], 0, 10_000, Infinity, 96);
    expect(p.map((e) => [e.declickIn, e.declickOut])).toEqual([[0, 96], [96, 0]]);
  });

  it('ramps into and out of silence', () => {
    const p = planSchedule([seg(0, 1000), seg(1000, 1500, { muted: true }), seg(1500, 3000)], 0, 10_000, Infinity, 96);
    expect(p.map((e) => [e.declickIn, e.declickOut])).toEqual([[0, 96], [0, 0], [96, 0]]);
  });

  it('leaves crossfades, chunk seams and the playback start alone', () => {
    const p = planSchedule([seg(0, 1000, { fadeOut: 200 }), seg(2000, 3000, { fadeIn: 200 })], 500, 300, Infinity, 96);
    expect(p.every((e) => e.declickIn === 0 && e.declickOut === 0)).toBe(true);
  });

  it('never ramps more than half a short piece', () => {
    const p = planSchedule([seg(0, 1000), seg(2000, 2100), seg(3000, 4000)], 0, 10_000, Infinity, 96);
    expect([p[1].declickIn, p[1].declickOut]).toEqual([50, 50]);
  });
});
