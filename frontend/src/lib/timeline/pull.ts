/** Pulling a cut open: dragging from a cut point brings back what was removed there, never more. */
import type { Seg } from './map';
import { MARKER_HIT_PX, type CutMarker, type WordTime } from './view';

/** Which piece grows: the one before the cut ('left') or the one after it ('right'). */
export type Side = 'left' | 'right';
/** What was grabbed: a cut's line, or an edge of its muted band (silence and gap). */
export type Grip = 'join' | 'start' | 'end';

const PAD_S = 0.08; // how far outside a word a snap stops, when there's a pause there

/** The output plan with `d` samples of this cut given back to one side. */
export function pullSegs(segs: Seg[], m: CutMarker, side: Side, d: number): Seg[] {
  d = Math.max(0, Math.min(m.end - m.start, d));
  const rest = m.end - m.start - d;
  const out: Seg[] = [];
  const piece = (start: number, end: number): Seg => ({ start, end, muted: false, fadeIn: 0, fadeOut: 0 });
  const before = segs.filter((s) => s.end <= m.start).map((s) => ({ ...s }));
  const after = segs.filter((s) => s.start >= m.end).map((s) => ({ ...s }));
  const band = segs.find((s) => s.muted && s.start === m.start);
  out.push(...before);
  if (side === 'left' && d > 0) {
    const p = before[before.length - 1];
    if (p && !p.muted && p.end === m.start) p.end += d;
    else out.push(piece(m.start, m.start + d));
  }
  if (band && rest > 0) {
    const s = side === 'left' ? m.start + d : m.start;
    out.push({ ...band, start: s, end: s + Math.min(band.end - band.start, rest) });
  }
  if (side === 'right' && d > 0) {
    const n = after[0];
    if (n && !n.muted && n.start === m.end) n.start -= d;
    else out.push(piece(m.end - d, m.end));
  }
  out.push(...after);
  return out;
}

/** What a drag of `dx` samples from a grip means. It can't bring back more than was cut. */
export function pullAmount(m: CutMarker, grip: Grip, dx: number, total: number): { side: Side; d: number } {
  const max = m.end - m.start;
  const cap = (v: number) => Math.max(0, Math.min(max, Math.round(v)));
  if (grip === 'start') return { side: 'left', d: cap(dx) };
  if (grip === 'end') return { side: 'right', d: cap(-dx) };
  // The first and last cut have a piece on one side only, at the edge of the window: any direction opens them.
  if (m.start <= 0) return { side: 'right', d: cap(Math.abs(dx)) };
  if (m.end >= total) return { side: 'left', d: cap(Math.abs(dx)) };
  return { side: dx >= 0 ? 'left' : 'right', d: cap(Math.abs(dx)) };
}

/** Amounts that bring back whole words from a cut [start, end), for each side, plus all of it. */
export function snapPoints(words: WordTime[], start: number, end: number, sr: number): Record<Side, number[]> {
  const left = new Set<number>([end - start]), right = new Set<number>([end - start]);
  for (let i = 0; i < words.length; i++) {
    const a = words[i].start * sr, b = words[i].end * sr;
    if (b <= start || a >= end) continue;
    const gapAfter = Math.max(0, (words[i + 1]?.start ?? Infinity) * sr - b);
    const gapBefore = Math.max(0, a - (words[i - 1]?.end ?? -Infinity) * sr);
    const l = Math.round(b + Math.min(PAD_S * sr, gapAfter / 2)) - start;
    const r = end - Math.round(a - Math.min(PAD_S * sr, gapBefore / 2));
    if (l > 0 && l < end - start) left.add(l);
    if (r > 0 && r < end - start) right.add(r);
  }
  const sort = (s: Set<number>) => [...s].sort((p, q) => p - q);
  return { left: sort(left), right: sort(right) };
}

export function snapTo(d: number, points: number[], within: number): number {
  let best = d, bestD = within;
  for (const p of points) if (Math.abs(p - d) <= bestD) { best = p; bestD = Math.abs(p - d); }
  return best;
}

/** The cut line or band edge at a pixel of the waveform. Where cuts are packed the reach shrinks, so ranges can still be selected. */
export function grabAt(markers: CutMarker[], x: number, xOf: (u: number) => number): { marker: CutMarker; grip: Grip } | null {
  const near: { marker: CutMarker; grip: Grip; at: number }[] = [];
  const reach = MARKER_HIT_PX * 6;
  for (const marker of markers) {
    const a = xOf(marker.out), b = xOf(marker.outEnd);
    if (marker.outEnd <= marker.out) { if (Math.abs(a - x) <= reach * 2) near.push({ marker, grip: 'join', at: a }); continue; }
    if (Math.abs(a - x) <= reach * 2) near.push({ marker, grip: 'start', at: a });
    if (Math.abs(b - x) <= reach * 2) near.push({ marker, grip: 'end', at: b });
  }
  near.sort((p, q) => Math.abs(p.at - x) - Math.abs(q.at - x));
  const hit = near[0];
  if (!hit) return null;
  let room = Infinity;
  for (let i = 1; i < near.length; i++) room = Math.min(room, Math.abs(near[i].at - hit.at));
  return Math.abs(hit.at - x) <= Math.min(MARKER_HIT_PX, room / 6) ? { marker: hit.marker, grip: hit.grip } : null;
}
