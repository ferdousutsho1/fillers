import { describe, expect, it } from 'vitest';
import { TimeMap, parseSegments } from './map';

// source: [0,100) kept, [100,150) plain cut, [150,200) muted (silence), [200,300) kept
const segs = parseSegments([[0, 100, 0, 0, 0], [150, 200, 1, 0, 0], [200, 300, 0, 0, 0]]);
const map = new TimeMap(segs);

describe('TimeMap', () => {
  it('measures the output, muted parts included', () => {
    expect(map.length).toBe(250);
  });

  it('maps source to edited time and back', () => {
    for (const src of [0, 50, 99, 150, 199, 200, 299]) {
      const out = map.toEdited(src);
      expect(out).not.toBeNull();
      expect(map.toSource(out!)).toBe(src);
    }
    expect(map.toEdited(150)).toBe(100);
    expect(map.toEdited(200)).toBe(150);
  });

  it('gives null inside a plain cut, and nearestEdited snaps forward', () => {
    expect(map.toEdited(120)).toBeNull();
    expect(map.nearestEdited(120)).toBe(100);
    expect(map.nearestEdited(10_000)).toBe(250);
  });

  it('finds the segment at an edited time, boundaries going right', () => {
    expect(map.segAt(0)).toBe(0);
    expect(map.segAt(99)).toBe(0);
    expect(map.segAt(100)).toBe(1);
    expect(map.segAt(249)).toBe(2);
    expect(map.segAt(250)).toBe(2);
  });

  it('parses muted flags and fades', () => {
    expect(parseSegments([[0, 10, 1, 3, 4]])[0]).toEqual({ start: 0, end: 10, muted: true, fadeIn: 3, fadeOut: 4 });
  });

  it('handles an empty plan', () => {
    const m = new TimeMap([]);
    expect(m.length).toBe(0);
    expect(m.toSource(0)).toBe(0);
    expect(m.nearestEdited(5)).toBe(0);
  });
});
