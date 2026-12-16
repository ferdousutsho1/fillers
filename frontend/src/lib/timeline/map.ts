/** The output plan from the backend: source ranges laid end to end in edited time. */

export interface Seg {
  start: number; // source samples
  end: number;
  muted: boolean; // silence or gap: takes time, makes no sound
  fadeIn: number; // crossfade length (samples) at the start / end; 0 = plain join
  fadeOut: number;
}

export type RawSeg = [number, number, number, number, number];

export function parseSegments(raw: RawSeg[]): Seg[] {
  return raw.map(([start, end, muted, fadeIn, fadeOut]) => ({ start, end, muted: !!muted, fadeIn, fadeOut }));
}

/** Maps between source samples and edited (output) samples in O(log n). */
export class TimeMap {
  readonly offsets: number[]; // edited start of each segment
  readonly length: number;
  readonly segs: Seg[];

  constructor(segs: Seg[]) {
    // Plain copies: lookups run thousands of times per frame and must not go through reactive proxies.
    this.segs = segs.map((s) => ({ start: s.start, end: s.end, muted: s.muted, fadeIn: s.fadeIn, fadeOut: s.fadeOut }));
    let acc = 0;
    this.offsets = this.segs.map((s) => {
      const o = acc;
      acc += s.end - s.start;
      return o;
    });
    this.length = acc;
  }

  /** Index of the segment containing a source sample, or -(insertion point) - 1 if it falls in a cut. */
  private srcIndex(src: number): number {
    let lo = 0, hi = this.segs.length - 1;
    while (lo <= hi) {
      const mid = (lo + hi) >> 1;
      const s = this.segs[mid];
      if (src < s.start) hi = mid - 1;
      else if (src >= s.end) lo = mid + 1;
      else return mid;
    }
    return -lo - 1;
  }

  /** Edited time of a source sample; null if it was cut out. */
  toEdited(src: number): number | null {
    const i = this.srcIndex(src);
    return i < 0 ? null : this.offsets[i] + (src - this.segs[i].start);
  }

  /** Like toEdited, but a sample inside a cut maps to where the edit resumes. */
  nearestEdited(src: number): number {
    const i = this.srcIndex(src);
    if (i >= 0) return this.offsets[i] + (src - this.segs[i].start);
    const next = -i - 1;
    return next < this.segs.length ? this.offsets[next] : this.length;
  }

  /** Segment index at an edited time (a boundary belongs to the segment that starts there). */
  segAt(out: number): number {
    if (!this.segs.length) return -1;
    let lo = 0, hi = this.segs.length - 1;
    while (lo < hi) {
      const mid = (lo + hi + 1) >> 1;
      if (this.offsets[mid] <= out) lo = mid; else hi = mid - 1;
    }
    return lo;
  }

  /** Source sample at an edited time (clamped to the plan). */
  toSource(out: number): number {
    const i = this.segAt(out);
    if (i < 0) return 0;
    const s = this.segs[i];
    return Math.min(s.end, s.start + Math.max(0, out - this.offsets[i]));
  }
}
