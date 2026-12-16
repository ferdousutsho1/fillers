import type { Range } from '../types';

export interface Entry {
  srcStart: number; // source samples
  srcEnd: number;
  outStart: number; // samples from the moment playback started
}

/** Kept audio from `from` (to `stop`), split into chunks, laid back to back in output time. */
export function planSchedule(ranges: Range[], from: number, chunk: number, stop = Infinity): Entry[] {
  const out: Entry[] = [];
  let t = 0;
  for (const [rs, re] of ranges) {
    const s = Math.max(rs, from);
    const e = Math.min(re, stop);
    if (e <= s) continue;
    for (let a = s; a < e; a += chunk) {
      const b = Math.min(a + chunk, e);
      out.push({ srcStart: a, srcEnd: b, outStart: t });
      t += b - a;
    }
  }
  return out;
}

/** Source sample at an output offset (clamped to the end of the plan). */
export function sourceAt(plan: Entry[], outPos: number): number {
  if (!plan.length) return 0;
  let lo = 0, hi = plan.length - 1;
  while (lo < hi) {
    const mid = (lo + hi + 1) >> 1;
    if (plan[mid].outStart <= outPos) lo = mid; else hi = mid - 1;
  }
  const e = plan[lo];
  return Math.min(e.srcStart + Math.max(0, outPos - e.outStart), e.srcEnd);
}

/** If `sample` is inside a cut, the start of the next kept range (or the end of the last one). */
export function nextKept(ranges: Range[], sample: number): number {
  for (const [s, e] of ranges) {
    if (sample < s) return s;
    if (sample < e) return sample;
  }
  return ranges.length ? ranges[ranges.length - 1][1] : 0;
}

/** Edited-timeline position of a source sample (samples), for the transport clock. */
export function editedPosition(ranges: Range[], sample: number): number {
  let acc = 0;
  for (const [s, e] of ranges) {
    if (sample < s) return acc;
    if (sample < e) return acc + (sample - s);
    acc += e - s;
  }
  return acc;
}
