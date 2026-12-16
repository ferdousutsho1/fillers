import { describe, expect, it } from 'vitest';
import { nextKept, planSchedule, sourceAt } from './schedule';
import type { Range } from '../types';

const R: Range[] = [[0, 100], [200, 300], [500, 1000]];

describe('planSchedule', () => {
  it('starting inside a cut begins at the next kept range', () => {
    const p = planSchedule(R, 150, 1000);
    expect(p[0]).toEqual({ srcStart: 200, srcEnd: 300, outStart: 0 });
  });

  it('starting mid-range begins at the start sample', () => {
    expect(planSchedule(R, 50, 1000)[0]).toEqual({ srcStart: 50, srcEnd: 100, outStart: 0 });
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
