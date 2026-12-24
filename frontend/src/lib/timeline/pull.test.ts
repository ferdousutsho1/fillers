import { describe, expect, it } from 'vitest';
import { TimeMap, type Seg } from './map';
import { grabAt, pullAmount, pullSegs, snapPoints, snapTo } from './pull';
import { cutMarkers } from './view';

const seg = (start: number, end: number, muted = false): Seg => ({ start, end, muted, fadeIn: 0, fadeOut: 0 });
const len = (s: Seg[]) => new TimeMap(s).length;

describe('pullSegs', () => {
  const segs = [seg(0, 100), seg(300, 1000)];
  const [m] = cutMarkers(segs, 1000);

  it('extends the piece before or after the cut', () => {
    expect(pullSegs(segs, m, 'left', 50)).toEqual([seg(0, 150), seg(300, 1000)]);
    expect(pullSegs(segs, m, 'right', 50)).toEqual([seg(0, 100), seg(250, 1000)]);
  });

  it('never repeats anything: a full pull is the original recording', () => {
    for (const side of ['left', 'right'] as const) expect(len(pullSegs(segs, m, side, 9999))).toBe(1000);
    expect(cutMarkers(pullSegs(segs, m, 'left', 9999), 1000)).toEqual([]);
  });

  it('silence keeps its total length, a gap stays until less than it is left', () => {
    const sil = [seg(0, 100), seg(100, 300, true), seg(300, 1000)];
    const ms = cutMarkers(sil, 1000)[0];
    expect(pullSegs(sil, ms, 'left', 50)).toEqual([seg(0, 150), seg(150, 300, true), seg(300, 1000)]);
    expect(pullSegs(sil, ms, 'right', 50)).toEqual([seg(0, 100), seg(100, 250, true), seg(250, 1000)]);
    const gap = [seg(0, 100), seg(100, 140, true), seg(300, 1000)];
    const mg = cutMarkers(gap, 1000)[0];
    expect(len(pullSegs(gap, mg, 'left', 50))).toBe(len(gap) + 50);
    expect(pullSegs(gap, mg, 'left', 180)).toEqual([seg(0, 280), seg(280, 300, true), seg(300, 1000)]);
  });

  it('works at the very start and end', () => {
    const e = [seg(100, 900)];
    const [a, b] = cutMarkers(e, 1000);
    expect(pullSegs(e, a, 'right', 40)).toEqual([seg(60, 900)]);
    expect(pullSegs(e, b, 'left', 40)).toEqual([seg(100, 940)]);
  });
});

describe('pullAmount', () => {
  const [m] = cutMarkers([seg(0, 100), seg(300, 1000)], 1000);
  it('direction picks the side, and it stops at what was cut', () => {
    expect(pullAmount(m, 'join', 30, 1000)).toEqual({ side: 'left', d: 30 });
    expect(pullAmount(m, 'join', -30, 1000)).toEqual({ side: 'right', d: 30 });
    expect(pullAmount(m, 'join', 5000, 1000).d).toBe(200);
  });
  it('a band edge only opens into the band', () => {
    expect(pullAmount(m, 'start', -30, 1000).d).toBe(0);
    expect(pullAmount(m, 'end', -30, 1000)).toEqual({ side: 'right', d: 30 });
  });
  it('at either end of the recording both directions work', () => {
    const [a, b] = cutMarkers([seg(100, 900)], 1000);
    expect(pullAmount(a, 'join', 30, 1000)).toEqual({ side: 'right', d: 30 });
    expect(pullAmount(b, 'join', -30, 1000)).toEqual({ side: 'left', d: 30 });
  });
});

describe('snapping', () => {
  // sr 100: the cut [100, 400) holds two words, 1.2-1.8 s and 2.0-3.0 s; the next word starts at 4 s.
  const words = [{ start: 0, end: 1 }, { start: 1.2, end: 1.8 }, { start: 2, end: 3 }, { start: 4, end: 5 }];
  it('stops just outside each cut word, from both sides, and at everything', () => {
    const p = snapPoints(words, 100, 400, 100);
    expect(p.left).toEqual([88, 208, 300]);
    expect(p.right).toEqual([208, 288, 300]);
  });
  it('snaps only when close', () => {
    expect(snapTo(85, [88, 208], 5)).toBe(88);
    expect(snapTo(70, [88, 208], 5)).toBe(70);
  });
});

describe('grabAt', () => {
  const segs = [seg(0, 100), seg(300, 400), seg(400, 500, true), seg(500, 1000)];
  const ms = cutMarkers(segs, 1000);
  const x = (u: number) => u;
  it('finds a join line and both edges of a muted band', () => {
    expect(grabAt(ms, 103, x)).toMatchObject({ grip: 'join' });
    expect(grabAt(ms, 198, x)).toMatchObject({ grip: 'start' });
    expect(grabAt(ms, 302, x)).toMatchObject({ grip: 'end' });
    expect(grabAt(ms, 150, x)).toBeNull();
  });
  it('leaves room to select when cuts are packed together', () => {
    expect(grabAt(ms, 12, (u) => u / 10)).toBeNull();
  });
});
