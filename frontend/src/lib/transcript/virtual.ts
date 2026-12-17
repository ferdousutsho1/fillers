import type { Range, Word } from '../types';

export interface Paragraph {
  first: number; // word indices, inclusive
  last: number;
  speaker: string | null;
  speakerStart: boolean; // first paragraph of a speaker turn (shows the name)
}

/** Group words into paragraphs: new speaker, a pause longer than `pause` s, or `maxWords` reached. */
export function buildParagraphs(words: Word[], pause = 2.5, maxWords = 80): Paragraph[] {
  const out: Paragraph[] = [];
  let cur: Paragraph | null = null;
  for (let i = 0; i < words.length; i++) {
    const w = words[i];
    const prev = words[i - 1];
    const newSpeaker = !prev || w.speaker !== prev.speaker;
    if (!cur || newSpeaker || w.start - prev.end > pause || i - cur.first >= maxWords) {
      cur = { first: i, last: i, speaker: w.speaker, speakerStart: newSpeaker };
      out.push(cur);
    } else {
      cur.last = i;
    }
  }
  return out;
}

function indexAt(prefix: number[], y: number): number {
  // prefix[i] = top of item i; prefix has n+1 entries
  let lo = 0, hi = prefix.length - 2;
  while (lo < hi) {
    const mid = (lo + hi + 1) >> 1;
    if (prefix[mid] <= y) lo = mid; else hi = mid - 1;
  }
  return lo;
}

export function prefixSums(heights: number[]): number[] {
  const p = new Array(heights.length + 1);
  p[0] = 0;
  for (let i = 0; i < heights.length; i++) p[i + 1] = p[i] + heights[i];
  return p;
}

export function visibleParagraphs(heights: number[], scrollTop: number, viewport: number, overscan = 5,
  prefix: number[] = prefixSums(heights)) {
  const n = heights.length;
  if (!n) return { first: 0, last: -1, offsetTop: 0, total: 0 };
  const total = prefix[n];
  const a = indexAt(prefix, Math.max(0, Math.min(scrollTop, total)));
  const b = indexAt(prefix, Math.max(0, Math.min(scrollTop + viewport, total)));
  const first = Math.max(0, a - overscan);
  const last = Math.min(n - 1, b + overscan);
  return { first, last, offsetTop: prefix[first], total };
}

/**
 * Indices of deleted words: those with no kept audio (fully inside cuts), and those a cut was made for
 * that still touches them (a cut edge sits in the quietest spot, which may be a few ms inside the word's
 * timed edge). One sweep over sorted words and ranges.
 */
export function deletedWords(words: Word[], ranges: Range[], sr: number,
  cuts: { start: number; end: number; word_ids: number[] }[] = []): Set<number> {
  const out = new Set<number>();
  const byId = new Map<number, number>();
  if (cuts.length) words.forEach((w, i) => byId.set(w.id, i));
  for (const c of cuts) {
    for (const id of c.word_ids) {
      const i = byId.get(id);
      if (i === undefined) continue;
      const s = Math.round(words[i].start * sr);
      const e = Math.max(Math.round(words[i].end * sr), s + 1);
      if (c.start < e && c.end > s) out.add(i);
    }
  }
  let r = 0;
  for (let i = 0; i < words.length; i++) {
    const s = Math.round(words[i].start * sr);
    const e = Math.max(Math.round(words[i].end * sr), s + 1);
    while (r < ranges.length && ranges[r][1] <= s) r++;
    // overlaps any kept range starting at r?
    let kept = false;
    for (let k = r; k < ranges.length && ranges[k][0] < e; k++) {
      if (ranges[k][1] > s) { kept = true; break; }
    }
    if (!kept) out.add(i);
  }
  return out;
}

/** Index of the last word starting at or before `sample` (-1 before the first word). */
export function wordAt(words: Word[], sample: number, sr: number): number {
  const t = sample / sr;
  let lo = 0, hi = words.length - 1, ans = -1;
  while (lo <= hi) {
    const mid = (lo + hi) >> 1;
    if (words[mid].start <= t) { ans = mid; lo = mid + 1; } else hi = mid - 1;
  }
  return ans;
}

/**
 * Nearest word to a source sample that isn't deleted: the word containing it, else the closest edge. -1 if
 * none. `toAxis` maps source samples to the timeline's axis (edited time), so "nearest" means nearest on
 * screen: a long cut between two words doesn't make the word after it look far away.
 */
export function wordNear(words: Word[], deleted: Set<number>, sample: number, sr: number,
  toAxis: (src: number) => number = (x) => x): number {
  if (!words.length) return -1;
  const u = toAxis(sample);
  const i = Math.max(0, wordAt(words, sample, sr));
  const dist = (k: number) => {
    const a = toAxis(Math.round(words[k].start * sr)), b = toAxis(Math.round(words[k].end * sr));
    return u < a ? a - u : u > b ? u - b : 0;
  };
  let left = i;
  while (left >= 0 && deleted.has(left)) left--;
  let right = i + 1;
  while (right < words.length && deleted.has(right)) right++;
  if (left < 0 && right >= words.length) return -1;
  if (left < 0) return right;
  if (right >= words.length) return left;
  return dist(right) < dist(left) ? right : left;
}
