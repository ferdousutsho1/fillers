import type { Seg } from '../timeline/map';
import type { Range } from '../types';

export interface Entry {
  srcStart: number; // source samples
  srcEnd: number;
  outStart: number; // samples from the moment playback started
  muted: boolean; // silence or gap: the clock passes, nothing is fetched or played
  fadeIn: number; // crossfade length N at this entry's start (0 = none)
  fadeOut: number; // crossfade length N at this entry's end
  leadIn: number; // samples borrowed before srcStart (N - N // 2), played that much early
  tailOut: number; // samples borrowed after srcEnd (N // 2)
  declickIn: number; // a short linear ramp up at a plain join (samples), as the WAV export does
  declickOut: number; // a short linear ramp down before a plain join
}

/** Plain kept ranges become an all-plain plan, so callers may pass either. */
export function toSegs(plan: (Seg | Range)[]): Seg[] {
  return plan.map((x) => (Array.isArray(x) ? { start: x[0], end: x[1], muted: false, fadeIn: 0, fadeOut: 0 } : x));
}

/**
 * The output plan from `from` (to `stop`), split into chunks, laid back to back in output time.
 * Crossfades use the same split as the WAV export: the outgoing side runs N // 2 past its end, the
 * incoming side starts N - N // 2 before its start, so output timing is unchanged.
 */
export function planSchedule(plan: (Seg | Range)[], from: number, chunk: number, stop = Infinity,
  declick = 0): Entry[] {
  const out: Entry[] = [];
  const segs = toSegs(plan);
  let t = 0;
  for (let k = 0; k < segs.length; k++) {
    const seg = segs[k];
    const prev = segs[k - 1];
    const next = segs[k + 1];
    // A plain join: the audio jumps (a cut) or meets silence. Ramp a couple of ms so it can't click.
    const dc = seg.muted ? 0 : Math.min(declick, Math.floor((seg.end - seg.start) / 2));
    const joinBefore = !!prev && (prev.muted || prev.end !== seg.start) && !seg.fadeIn;
    const joinAfter = !!next && (next.muted || next.start !== seg.end) && !seg.fadeOut;
    const s = Math.max(seg.start, from);
    const e = Math.min(seg.end, stop);
    if (e <= s) continue;
    for (let a = s; a < e; a += chunk) {
      const b = Math.min(a + chunk, e);
      // No lead-in on the very first entry: there's nothing earlier to overlap with.
      const fadeIn = a === seg.start && seg.fadeIn && t > 0 ? seg.fadeIn : 0;
      const fadeOut = b === seg.end && seg.fadeOut && !seg.muted ? seg.fadeOut : 0;
      out.push({
        srcStart: a, srcEnd: b, outStart: t, muted: seg.muted,
        fadeIn, fadeOut, leadIn: fadeIn - Math.floor(fadeIn / 2), tailOut: Math.floor(fadeOut / 2),
        declickIn: a === seg.start && t > 0 && joinBefore ? dc : 0,
        declickOut: b === seg.end && b < stop && joinAfter ? dc : 0,
      });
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

/** If `sample` is inside a cut, the start of the next playable segment (or the end of the last one). */
export function nextKept(plan: (Seg | Range)[], sample: number): number {
  const segs = toSegs(plan);
  for (const { start, end } of segs) {
    if (sample < start) return start;
    if (sample < end) return sample;
  }
  return segs.length ? segs[segs.length - 1].end : 0;
}

/** Edited-timeline position of a source sample (samples), for the transport clock. */
export function editedPosition(plan: (Seg | Range)[], sample: number): number {
  let acc = 0;
  for (const { start, end } of toSegs(plan)) {
    if (sample < start) return acc;
    if (sample < end) return acc + (sample - start);
    acc += end - start;
  }
  return acc;
}

export interface FadeTimes {
  in?: { start: number; duration: number }; // AudioContext seconds
  out?: { start: number; duration: number };
}

/**
 * When an entry's crossfade curves run on the AudioContext clock (t0 = when outStart 0 plays).
 * A short piece between two crossfades can have its fade-in end exactly where its fade-out starts;
 * Web Audio rejects curves that touch or overlap, so the fade-out then starts a hair later (keeping
 * its end), which is inaudible.
 */
export function fadeTimes(e: Entry, t0: number, sr: number): FadeTimes {
  const f: FadeTimes = {};
  if (e.fadeIn) f.in = { start: t0 + (e.outStart - e.leadIn) / sr, duration: e.fadeIn / sr };
  if (e.fadeOut) {
    const join = t0 + (e.outStart + e.srcEnd - e.srcStart) / sr;
    let start = join - (e.fadeOut - Math.floor(e.fadeOut / 2)) / sr;
    const end = start + e.fadeOut / sr;
    if (f.in) start = Math.max(start, f.in.start + f.in.duration + 1e-6);
    f.out = { start, duration: Math.max(1e-6, end - start) };
  }
  return f;
}
