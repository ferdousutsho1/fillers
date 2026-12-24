/** Pure timeline geometry: the visible window, word boxes and cut markers. */
import type { CutStyle, Word } from '../types';
import type { Seg, TimeMap } from './map';

/** Visible window, in the timeline's own units (edited samples, or source samples in Original view). */
export interface View { start: number; end: number }

export function zoomAround(view: View, factor: number, anchor: number, frac: number, minSpan: number, length: number): View {
  const span = Math.max(Math.min(minSpan, length), Math.min(length, (view.end - view.start) * factor));
  let start = anchor - frac * span;
  start = Math.max(0, Math.min(length - span, start));
  return { start, end: start + span };
}

export function pan(view: View, delta: number, length: number): View {
  const span = view.end - view.start;
  const start = Math.max(0, Math.min(length - span, view.start + delta));
  return { start, end: start + span };
}

const READABLE_PX_PER_SEC = 70; // below this a short word is a sliver
const CLOSE_PX_PER_SEC = 150;

/**
 * The window that shows [a, b) properly: zoomed in when it would be a sliver, scrolled when it's out of
 * sight or against the edge, and left alone when it's already easy to see.
 */
export function revealSpan(view: View, a: number, b: number, width: number, sr: number, length: number): View {
  const now = view.end - view.start;
  let span = now;
  if ((width / now) * sr < READABLE_PX_PER_SEC) span = Math.max((width / CLOSE_PX_PER_SEC) * sr, (b - a) * 1.5);
  span = Math.min(span, now, length);
  const edge = now * 0.03;
  if (span === now && a >= view.start + (view.start > 0 ? edge : 0) && b <= view.end - (view.end < length ? edge : 0)) return view;
  const mid = (a + b) / 2;
  return pan({ start: mid - span / 2, end: mid + span / 2 }, 0, length);
}

export interface WordBox { i: number; x0: number; x1: number }

/** Only the timing of a word is needed here; pass plain objects (not reactive proxies) in hot loops. */
export type WordTime = Pick<Word, 'start' | 'end'>;

/**
 * Word boxes in pixels. With a time map (Edited view) deleted words are left out and the rest sit at
 * their edited time; without one (Original view) every word sits at its source time.
 */

export function wordBoxes(words: WordTime[], deleted: Set<number>, map: TimeMap | null, view: View,
  width: number, sr: number): WordBox[] {
  const vs = view.start, ve = view.end;
  const span = ve - vs;
  if (span <= 0) return [];
  const x = (u: number) => ((u - vs) / span) * width;
  const out: WordBox[] = [];
  for (let i = 0; i < words.length; i++) {
    const w = words[i];
    const s = Math.round(w.start * sr);
    const e = Math.max(s + 1, Math.round(w.end * sr));
    let a: number, b: number;
    if (map) {
      if (deleted.has(i)) continue;
      a = map.nearestEdited(s);
      b = Math.max(a + 1, map.nearestEdited(e - 1) + 1);
    } else {
      a = s;
      b = e;
    }
    if (b <= vs) continue;
    if (a >= ve) {
      if (!map) break; // source order: nothing later is visible
      continue;
    }
    out.push({ i, x0: x(a), x1: x(b) });
  }
  return out;
}

export interface CutMarker {
  style: CutStyle;
  start: number; // source region the cut covers (for restoring or restyling it)
  end: number;
  out: number; // edited time where it sits
  outEnd: number; // end of its muted band (= out for plain and crossfade)
}

/** One marker per cut region in an output plan covering [0, total). */
export function cutMarkers(segs: Seg[], total: number): CutMarker[] {
  const out: CutMarker[] = [];
  let prevEnd = 0; // source position after the previous region
  let t = 0; // edited time
  for (let i = 0; i < segs.length; i++) {
    const s = segs[i];
    const len = s.end - s.start;
    if (s.muted) {
      const regionEnd = i + 1 < segs.length ? segs[i + 1].start : total;
      out.push({ style: regionEnd > s.end ? 'gap' : 'silence', start: s.start, end: regionEnd, out: t, outEnd: t + len });
      prevEnd = regionEnd;
    } else {
      if (s.start > prevEnd) {
        const xf = i > 0 && segs[i - 1].fadeOut > 0;
        out.push({ style: xf ? 'crossfade' : 'plain', start: prevEnd, end: s.start, out: t, outEnd: t });
      }
      prevEnd = s.end;
    }
    t += len;
  }
  if (prevEnd < total) out.push({ style: 'plain', start: prevEnd, end: total, out: t, outEnd: t });
  return out;
}

export const MARKER_HIT_PX = 6;

/** The marker under a pointer, only in the ruler (the word strip below it belongs to the words). */
export function markerAt(markers: CutMarker[], x: number, y: number, xOf: (u: number) => number,
  rulerH: number): CutMarker | null {
  if (y >= rulerH) return null;
  let best: CutMarker | null = null, bestD = Infinity;
  for (const m of markers) {
    const a = xOf(m.out), b = xOf(m.outEnd);
    const d = x >= a && x <= b ? 0 : Math.min(Math.abs(x - a), Math.abs(x - b));
    if (d <= MARKER_HIT_PX && d < bestD) { best = m; bestD = d; }
  }
  return best;
}
