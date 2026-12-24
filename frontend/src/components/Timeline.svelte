<script lang="ts">
  import { onDestroy, untrack } from 'svelte';
  import { api } from '../lib/api';
  import { app } from '../lib/app.svelte';
  import { editor } from '../lib/editor.svelte';
  import { timecode } from '../lib/format';
  import { player } from '../lib/playback/player.svelte';
  import { cutMarkers, markerAt, pan, revealSpan, wordBoxes, zoomAround, type CutMarker, type View } from '../lib/timeline/view';
  import { grabAt, pullAmount, pullSegs, snapPoints, snapTo, type Grip, type Side } from '../lib/timeline/pull';
  import { TimeMap, type Seg } from '../lib/timeline/map';
  import { deletedWords, wordNear } from '../lib/transcript/virtual';
  import type { Cut } from '../lib/types';
  import CutStylePopover from './CutStylePopover.svelte';
  import Icon from './Icon.svelte';

  const RULER = 24; // time ruler: drag anywhere in it to move the playhead
  const WORDS = 24; // word strip below it
  const WAVE_TOP = RULER + WORDS + 1; // 1 px divider, then the waveform
  const HIT_PX = 6;
  const MIN_SECONDS_PER_PX = 0.0005; // 0.5 ms per pixel at full zoom

  let host = $state<HTMLDivElement | null>(null);
  let canvas = $state<HTMLCanvasElement | null>(null);
  let cssW = $state(800);
  let cssH = $state(110);
  const sr = $derived(app.sampleRate);
  const total = $derived(app.totalSamples);
  const words = $derived(app.project?.transcript?.words ?? []);
  const deleted = $derived(deletedWords(words, app.keepRanges, sr, app.project?.edits?.cuts ?? []));
  // Plain word times for the draw loop (reading the reactive transcript 8,000 times a frame is slow).
  const wordTimes = $derived(words.map((w) => ({ start: w.start, end: w.end })));

  /** Edited: the final edit laid end to end (default). Original: the whole recording, cuts shaded. */
  let mode = $state<'edited' | 'original'>('edited');
  const edited = $derived(mode === 'edited');
  const map = $derived(app.timeMap);
  const length = $derived(edited ? map.length : total);
  const markers = $derived(edited ? cutMarkers(app.segments, total) : []);

  const axisOf = (src: number) => (edited ? map.nearestEdited(src) : src);
  const sourceOf = (u: number) => (edited ? map.toSource(u) : u);

  let view = $state.raw<View>({ start: 0, end: 1 });
  let lastProject = '';
  $effect(() => {
    if (app.project && app.project.id !== lastProject) {
      lastProject = app.project.id;
      view = { start: 0, end: Math.max(1, length) };
    }
  });
  // Keep the window inside the timeline when edits change its length.
  $effect(() => {
    const len = Math.max(1, length);
    if (view.end > len) view = pan({ start: view.start, end: Math.min(view.end, view.start + len) }, 0, len);
  });

  function setMode(m: 'edited' | 'original') {
    if (m === mode) return;
    const span = view.end - view.start;
    const centreSrc = sourceOf((view.start + view.end) / 2);
    mode = m;
    const len = Math.max(1, m === 'edited' ? map.length : total);
    const s = Math.min(span, len);
    const c = m === 'edited' ? map.nearestEdited(centreSrc) : centreSrc;
    view = pan({ start: c - s / 2, end: c + s / 2 }, 0, len);
  }

  // ---------- peaks for the visible window ----------
  /** `pulled`: a cut opened by hand since these were fetched, so they can be shown in its place until the new ones arrive. */
  let peaks: { start: number; end: number; data: [number, number][]; pulled?: Pulled } | null = null;
  let fetchTimer = 0;
  let fetchSeq = 0;
  $effect(() => {
    const v = view, w = cssW, pid = app.project?.id, ed = edited;
    void app.revision;
    if (!pid || length <= 0) return;
    clearTimeout(fetchTimer);
    fetchTimer = window.setTimeout(async () => {
      const seq = ++fetchSeq;
      const buckets = Math.max(1, Math.round(w));
      const a = Math.floor(v.start), b = Math.ceil(v.end);
      try {
        const data = ed ? await api.peaksEdited(pid, a, b, buckets) : await api.peaks(pid, a, b, buckets);
        if (seq === fetchSeq && !pull) { peaks = { start: a, end: b, data }; dirty(); }
      } catch { /* transient */ }
    }, 60);
  });

  // ---------- colours from the theme ----------
  let colors = { wave: '#888', cut: '#222', accent: '#f40', soft: 'rgba(255,74,28,.16)', head: '#fff', text: '#fff',
    muted: '#888', faint: '#555', line: '#222', strong: '#333', raised: '#141414', marker: 'rgba(255,196,0,.22)', ink: '#000' };
  let font = 'sans-serif'; // read once with the colours, not every frame (getComputedStyle can force a restyle)
  $effect(() => {
    void app.theme;
    requestAnimationFrame(() => {
      const cs = getComputedStyle(document.documentElement);
      const v = (n: string) => cs.getPropertyValue(n).trim();
      colors = { wave: v('--wave'), cut: v('--wave-cut'), accent: v('--accent'), soft: v('--accent-soft'),
        head: v('--playhead'), text: v('--text'), muted: v('--muted'), faint: v('--faint'), line: v('--line'),
        strong: v('--line-strong'), raised: v('--raised'), marker: v('--marker'), ink: v('--accent-ink') };
      font = v('--font-ui') || 'sans-serif';
      dirty();
    });
  });

  // ---------- drawing ----------
  let raf = 0;
  function dirty() {
    if (!raf) raf = requestAnimationFrame(draw);
  }
  $effect(() => {
    void app.revision; void view; void cssW; void cssH; void editor.selection; void editor.underlined; void mode;
    dirty();
  });

  // Plain copies of the window during a frame (set at the top of draw), so hot loops don't read reactive state.
  let vS = 0, vE = 1;
  const xOf = (u: number) => ((u - vS) / (vE - vS)) * cssW;
  const uOf = (x: number) => view.start + (x / cssW) * (view.end - view.start);

  let drag: { cut: Cut; edge: 'start' | 'end'; value: number } | null = null; // Original view edge drag

  // ---------- pulling a cut open (Edited view) ----------
  type Fill = { start: number; end: number; data: [number, number][] };
  /** Where the old waveform moves to, and the part brought back: `d` samples from `src`, drawn at edited `at`. */
  interface Pulled { out: number; outEnd: number; delta: number; at: number; src: number; d: number; fill: Fill | null }
  interface Pull {
    marker: CutMarker; grip: Grip; x: number; from: number; saving: boolean;
    segs: Seg[]; deleted: Set<number>; snaps: Record<Side, number[]>; fill: Fill | null; // as they were when grabbed
    side: Side; d: number; map: TimeMap; markers: CutMarker[]; gone: Set<number>; view: View; pulled: Pulled; // the preview
  }
  let pull: Pull | null = null;
  const SNAP_PX = 9;

  function pullStart(marker: CutMarker, grip: Grip, x: number) {
    player.pause();
    deselect();
    cancelAnimationFrame(glide);
    editor.scrubbing = true;
    const { start, end } = marker;
    const mine = pull = {
      marker, grip, x, from: player.current(), saving: false, segs: map.segs, deleted,
      snaps: snapPoints(wordTimes, start, end, sr), fill: null, side: 'left', d: -1,
      map, markers, gone: deleted, view, pulled: null as unknown as Pulled,
    } as Pull;
    pullTo(x);
    const id = app.project!.id;
    const buckets = Math.round(Math.max(50, Math.min(4000, ((end - start) / (view.end - view.start)) * cssW)));
    api.peaks(id, start, end, buckets).then((data) => {
      mine.fill = mine.pulled.fill = { start, end, data };
      dirty();
    }).catch(() => { /* the words still show; the real waveform follows on release */ });
  }

  function pullTo(x: number) {
    const p = pull;
    if (!p || p.saving) return;
    const perPx = (view.end - view.start) / cssW;
    const { side, d: raw } = pullAmount(p.marker, p.grip, (x - p.x) * perPx, total);
    const d = raw > 0 ? snapTo(raw, p.snaps[side], SNAP_PX * perPx) : 0;
    if (side === p.side && d === p.d) return;
    p.side = side; p.d = d;
    const m = p.marker;
    p.map = new TimeMap(pullSegs(p.segs, m, side, d));
    p.markers = cutMarkers(p.map.segs, total);
    const oldLen = p.segs.reduce((n, s) => n + s.end - s.start, 0);
    const delta = p.map.length - oldLen;
    const src = side === 'left' ? m.start : m.end - d;
    p.gone = new Set(p.deleted);
    wordTimes.forEach((w, i) => { const mid = ((w.start + w.end) / 2) * sr; if (mid >= src && mid < src + d) p.gone.delete(i); });
    p.pulled = { out: m.out, outEnd: m.outEnd, delta, at: side === 'left' ? m.out : m.outEnd + delta - d, src, d, fill: p.fill };
    // The edge stays under the pointer: pulled left, it's what comes before the cut that moves over.
    const over = side === 'right' ? m.start > 0 : m.end >= total;
    p.view = pan({ start: view.start + (over ? delta : 0), end: view.end + (over ? delta : 0) }, 0, Math.max(1, p.map.length));
    player.seek(clampSrc(side === 'left' ? m.start + d : m.end - d)); // the picture shows the frame at the edge
    dirty();
  }

  async function pullEnd(keep: boolean) {
    const p = pull;
    if (!p || p.saving) return;
    editor.scrubbing = false;
    const id = app.project?.id;
    const { src, d } = p.pulled;
    const rev = app.revision;
    if (keep && d > 0 && id) {
      p.saving = true;
      await app.edit(() => api.expose(id, src, src + d));
      if (app.project?.id !== id) { pull = null; return; }
    }
    pull = null;
    if (app.revision !== rev) {
      if (peaks) peaks = { ...peaks, pulled: p.pulled };
      view = { ...p.view };
      const edge = p.side === 'left' ? src + d : src;
      player.audition(edge, edge, 0.6, 0.6); // hear how it joins now
    } else {
      view = { ...view };
      player.seek(p.from);
    }
    dirty();
  }

  function cutsLive(): Cut[] {
    const cuts = app.project?.edits.cuts ?? [];
    if (!drag) return cuts;
    return cuts.map((c) => (c.id === drag!.cut.id ? { ...c, [drag!.edge]: drag!.value } : c));
  }

  const NICE = [0.05, 0.1, 0.2, 0.5, 1, 2, 5, 10, 15, 30, 60, 120, 300, 600, 900, 1800, 3600];

  function draw() {
    raf = 0;
    const c = canvas;
    if (!c) return;
    // While a cut is being pulled open, everything is drawn as it will be.
    const p = pull;
    const { start, end } = p ? p.view : view;
    vS = start; vE = end;
    const map_ = p ? p.map : map, marks = p ? p.markers : markers, gone = p ? p.gone : deleted;
    const axis = (src: number) => (edited ? map_.nearestEdited(src) : src);
    const dpr = window.devicePixelRatio || 1;
    if (c.width !== Math.round(cssW * dpr) || c.height !== Math.round(cssH * dpr)) {
      c.width = Math.round(cssW * dpr); c.height = Math.round(cssH * dpr);
    }
    const g = c.getContext('2d')!;
    g.setTransform(dpr, 0, 0, dpr, 0, 0);
    g.clearRect(0, 0, cssW, cssH);
    const waveH = cssH - WAVE_TOP;
    const mid = WAVE_TOP + waveH / 2;
    const amp = waveH / 2 - 3;
    const pxPerSec = (cssW / (vE - vS)) * sr;

    // ruler
    const step = NICE.find((s) => s * pxPerSec >= 90) ?? 3600;
    g.font = `10px ${font}`;
    g.textBaseline = 'top';
    g.fillStyle = colors.faint;
    const first = Math.floor(vS / sr / step) * step;
    for (let t = first; t * sr <= vE; t += step) {
      const x = xOf(t * sr);
      if (x < -60) continue;
      g.fillRect(x, RULER - 6, 1, 6);
      g.fillText(timecode(t, step < 1 ? 1 : 0), x + 3, 2);
    }

    // shaded cut regions (Original view)
    const cuts = cutsLive();
    if (!edited) {
      g.fillStyle = colors.cut;
      for (const k of cuts) {
        const a = xOf(k.start), b = xOf(k.end);
        if (b < 0 || a > cssW) continue;
        g.fillRect(a, WAVE_TOP, Math.max(1, b - a), waveH);
      }
    }

    // muted bands (Edited view): silence and gaps keep their time but make no sound
    for (const m of marks) {
      if (m.outEnd <= m.out) continue;
      const a = xOf(m.out), b = xOf(m.outEnd);
      if (b < 0 || a > cssW) continue;
      g.fillStyle = colors.cut;
      g.fillRect(a, WAVE_TOP, Math.max(1, b - a), waveH);
    }

    // selection band behind the waveform
    const sel = editor.selection;
    let selA: number | null = null, selB: number | null = null;
    if (sel?.kind === 'range') { selA = axisOf(sel.start); selB = axisOf(sel.end); }
    else if (sel?.kind === 'words' && words[sel.first] && words[sel.last]) {
      selA = axisOf(Math.round(words[sel.first].start * sr));
      selB = axisOf(Math.round(words[sel.last].end * sr));
    }
    if (selA !== null && selB !== null && selB > selA) {
      g.fillStyle = colors.soft;
      g.fillRect(xOf(selA), WAVE_TOP, Math.max(1, xOf(selB) - xOf(selA)), waveH);
    }

    // the part being brought back
    if (p && p.d > 0) {
      const a = xOf(p.pulled.at);
      g.fillStyle = colors.soft;
      g.fillRect(a, WAVE_TOP, Math.max(1, xOf(p.pulled.at + p.d) - a), waveH);
    }

    // waveform
    const pulled = p ? p.pulled : peaks?.pulled;
    if (pulled?.fill && pulled.d > 0) {
      const { start: fs, end: fe, data } = pulled.fill;
      const each = (fe - fs) / data.length;
      g.fillStyle = colors.wave;
      for (let i = 0; i < data.length; i++) {
        const s = fs + i * each;
        if (s + each <= pulled.src || s >= pulled.src + pulled.d) continue;
        const x = xOf(pulled.at + Math.max(0, s - pulled.src));
        if (x > cssW || x < -20) continue;
        const w = Math.max(1, (each / (vE - vS)) * cssW);
        const top = Math.max(WAVE_TOP, mid - Math.max(0.5, data[i][1] * amp));
        g.fillRect(x, top, Math.max(1, w - (w > 3 ? 1 : 0)), Math.min(cssH, mid - Math.min(-0.5, data[i][0] * amp)) - top);
      }
    }
    if (peaks && peaks.data.length) {
      const n = peaks.data.length;
      const span = peaks.end - peaks.start;
      for (let i = 0; i < n; i++) {
        let u = peaks.start + (i / n) * span;
        if (pulled && u >= pulled.out) {
          if (u < pulled.outEnd) continue; // a muted band: nothing to see
          u += pulled.delta;
        }
        const x = xOf(u);
        const w = Math.max(1, xOf(u + span / n) - x);
        if (x + w < 0 || x > cssW) continue;
        const [lo, hi] = peaks.data[i];
        const inCut = !edited && cuts.some((k) => u >= k.start && u < k.end);
        g.fillStyle = inCut ? colors.faint : colors.wave;
        const top = mid - Math.max(0.5, hi * amp);
        const bot = mid - Math.min(-0.5, lo * amp);
        g.fillRect(x, Math.max(WAVE_TOP, top), Math.max(1, w - (w > 3 ? 1 : 0)), Math.min(cssH, bot) - Math.max(WAVE_TOP, top));
      }
    }

    // divider between the words and the waveform
    g.fillStyle = colors.strong;
    g.fillRect(0, WAVE_TOP - 1, cssW, 1);

    // word strip: every word as a box with its edges, text where it fits
    const boxes = wordBoxes(wordTimes, gone, edited ? map_ : null, { start: vS, end: vE }, cssW, sr);
    const selFirst = sel?.kind === 'words' ? sel.first : -1, selLast = sel?.kind === 'words' ? sel.last : -2;
    g.font = `11px ${font}`;
    g.textBaseline = 'middle';
    const y0 = RULER + 3, h = WORDS - 6;
    // Batched into one path per colour: zoomed out there are thousands of boxes and markers per frame.
    const del = gone, und = editor.underlined; // plain locals, not reactive reads in the loop
    const boxP = new Path2D(), selBoxP = new Path2D(), edgeP = new Path2D(), selEdgeP = new Path2D(), lineP = new Path2D();
    const texts: { t: string; x: number; w: number; style: string }[] = [];
    let lastX = -Infinity;
    for (const b of boxes) {
      const x0 = Math.max(-2, b.x0), x1 = Math.min(cssW + 2, b.x1);
      const w = Math.max(1, x1 - x0);
      const isSel = b.i >= selFirst && b.i <= selLast;
      // Zoomed far out many words share a pixel: draw one box per pixel column (selected words always).
      if (w < 2 && x0 < lastX + 1 && !isSel) continue;
      lastX = x0;
      (isSel ? selBoxP : boxP).rect(x0, y0, w, h);
      const ep = isSel ? selEdgeP : edgeP; // word edges
      ep.rect(x0, y0, 1, h);
      ep.rect(x0 + w - 1, y0, 1, h);
      if (und.has(b.i)) lineP.rect(x0 + 2, y0 + h - 2, Math.max(1, w - 4), 1.5);
      if (w > 16) {
        const word = words[b.i];
        texts.push({ t: word.corrected ?? word.text, x: x0, w, style: del.has(b.i) ? colors.faint : isSel ? colors.text : colors.muted });
      }
    }
    g.fillStyle = colors.raised; g.fill(boxP);
    g.fillStyle = colors.soft; g.fill(selBoxP);
    g.fillStyle = colors.strong; g.fill(edgeP);
    g.fillStyle = colors.accent; g.fill(selEdgeP); g.fill(lineP);
    for (const tx of texts) {
      g.save();
      g.beginPath(); g.rect(tx.x + 3, y0, tx.w - 6, h); g.clip();
      g.fillStyle = tx.style;
      g.fillText(tx.t, tx.x + 4, y0 + h / 2 + 0.5);
      g.restore();
    }

    // cut markers (Edited view), batched too
    const markP = new Path2D(), xfP = new Path2D();
    const labels: { t: string; x: number }[] = [];
    let lastM = -Infinity;
    for (const m of marks) {
      const x = xOf(m.out);
      if (x < -10 || x > cssW + 10) continue;
      if (m.outEnd > m.out) {
        const b = xOf(m.outEnd);
        markP.rect(x, RULER - 3, Math.max(2, b - x), 3); // bracket over the muted band
        markP.rect(x, RULER - 3, 1, cssH - RULER + 3);
        markP.rect(b - 1, RULER - 3, 1, cssH - RULER + 3);
        if (b - x > 34) labels.push({ t: m.style === 'gap' ? 'gap' : 'silence', x: x + 4 });
      } else {
        if (x < lastM + 1) continue; // several joins in one pixel column: one is enough
        lastM = x;
        markP.rect(x - 0.75, RULER, 1.5, cssH - RULER);
        markP.moveTo(x - 5, 0); markP.lineTo(x + 5, 0); markP.lineTo(x, 8); markP.closePath(); // handle in the ruler
        if (m.style === 'crossfade') {
          xfP.moveTo(x - 5, WAVE_TOP + 3); xfP.lineTo(x + 5, WAVE_TOP + 13);
          xfP.moveTo(x + 5, WAVE_TOP + 3); xfP.lineTo(x - 5, WAVE_TOP + 13);
        }
      }
    }
    g.fillStyle = colors.accent; g.fill(markP);
    g.strokeStyle = colors.accent; g.lineWidth = 1.5; g.stroke(xfP);
    if (labels.length) {
      g.font = `10px ${font}`; g.textBaseline = 'top'; g.fillStyle = colors.muted;
      for (const l of labels) g.fillText(l.t, l.x, WAVE_TOP + 3);
    }

    // a cut that can be pulled open: its grip, and while pulling, how much is back
    const grip = p ? { marker: p.marker, grip: p.grip } : edited && !scrub ? hoverGrab : null;
    if (grip) {
      const x = p ? xOf(p.side === 'left' ? p.pulled.at + p.d : p.pulled.at) : xOf(grip.grip === 'end' ? grip.marker.outEnd : grip.marker.out);
      g.fillStyle = colors.accent;
      g.fillRect(x - 1.5, WAVE_TOP, 3, waveH);
      g.beginPath(); g.roundRect(x - 11, mid - 9, 22, 18, 5); g.fill();
      g.strokeStyle = colors.ink; g.lineWidth = 1.5;
      g.beginPath();
      if (grip.grip !== 'start') { g.moveTo(x - 4, mid - 4); g.lineTo(x - 7, mid); g.lineTo(x - 4, mid + 4); }
      if (grip.grip !== 'end') { g.moveTo(x + 4, mid - 4); g.lineTo(x + 7, mid); g.lineTo(x + 4, mid + 4); }
      g.stroke();
      if (p) {
        const all = p.d >= p.marker.end - p.marker.start;
        const label = all ? `+${(p.d / sr).toFixed(2)}s · all of it` : `+${(p.d / sr).toFixed(2)}s`;
        g.font = `600 10px ${font}`; g.textBaseline = 'middle';
        const lw = g.measureText(label).width + 10;
        const lx = Math.max(2, Math.min(cssW - lw - 2, p.side === 'left' ? x + 14 : x - lw - 14));
        g.fillStyle = colors.accent;
        g.beginPath(); g.roundRect(lx, WAVE_TOP + 4, lw, 15, 3); g.fill();
        g.fillStyle = colors.ink;
        g.fillText(label, lx + 5, WAVE_TOP + 12);
      }
    }

    // cut edges (Original view, draggable)
    if (!edited) {
      g.fillStyle = colors.accent;
      for (const k of cuts) {
        for (const s of [k.start, k.end]) {
          const x = xOf(s);
          if (x < -2 || x > cssW + 2) continue;
          g.fillRect(x - 0.75, WAVE_TOP, 1.5, waveH);
          g.fillRect(x - 3, cssH - 9, 6, 9);
        }
      }
    }

    // the selection, framed from its words down through the waveform, with its length
    if (selA !== null && selB !== null && selB > selA) {
      const a = xOf(selA), b = Math.max(a + 2, xOf(selB));
      if (b >= 0 && a <= cssW) {
        const top = sel?.kind === 'words' ? y0 : WAVE_TOP;
        g.strokeStyle = colors.accent; g.lineWidth = 1.5;
        g.beginPath(); g.roundRect(a, top, b - a, cssH - top - 1, 3); g.stroke();
        const label = `${((selB - selA) / sr).toFixed(3)}s`;
        g.font = `600 10px ${font}`; g.textBaseline = 'middle';
        const lw = g.measureText(label).width + 8;
        // Inside when it fits, else beside it, on whichever side has room.
        const lx = b - a >= lw + 4 ? Math.max(a, 0) + 2 : b + lw + 4 <= cssW ? b + 3 : a - lw - 3;
        g.fillStyle = colors.accent;
        g.beginPath(); g.roundRect(lx, cssH - 17, lw, 14, 3); g.fill();
        g.fillStyle = colors.ink;
        g.fillText(label, lx + 4, cssH - 9.5);
      }
    }

    // playhead
    const px = xOf(axis(player.current()));
    if (px >= 0 && px <= cssW) {
      g.fillStyle = colors.head;
      g.fillRect(px - 0.75, 0, 1.5, cssH);
      g.beginPath(); // its handle, in the ruler
      g.moveTo(px - 6, 0); g.lineTo(px + 6, 0); g.lineTo(px + 6, 9); g.lineTo(px, 15); g.lineTo(px - 6, 9); g.closePath();
      g.fill();
    }
  }

  function keepInView(u: number) {
    const span = view.end - view.start;
    if (u >= view.start && u <= view.end - span * 0.05) return;
    const start = u - span * 0.1;
    view = pan({ start, end: start + span }, 0, Math.max(1, length));
  }

  const offTick = player.onTick((sample) => {
    if (player.playing) keepInView(axisOf(sample));
    dirty();
  });
  $effect(() => { void player.sample; dirty(); });
  // A word clicked in the transcript: glide to it, close enough to see it.
  let lastReveal = editor.revealWord;
  let glide = 0;
  $effect(() => {
    const n = editor.revealWord;
    if (n === lastReveal) return;
    lastReveal = n;
    untrack(() => {
      const sel = editor.selection;
      if (sel?.kind !== 'words' || !words[sel.first]) return;
      const a = axisOf(Math.round(words[sel.first].start * sr)), b = axisOf(Math.round(words[sel.last].end * sr));
      glideTo(revealSpan(view, a, b, cssW, sr, Math.max(1, length)));
    });
  });

  function glideTo(to: View) {
    cancelAnimationFrame(glide);
    const from = view;
    if (to === from) return;
    if (matchMedia('(prefers-reduced-motion: reduce)').matches || document.hidden) { view = to; return; }
    const t0 = performance.now();
    let last = from;
    const step = (t: number) => {
      if (view !== last) return; // scrolled or zoomed by hand meanwhile: that wins
      const k = Math.min(1, Math.max(0, (t - t0) / 220));
      const e = 1 - (1 - k) ** 3;
      view = k === 1 ? to : { start: from.start + (to.start - from.start) * e, end: from.end + (to.end - from.end) * e };
      last = view;
      if (k < 1) glide = requestAnimationFrame(step);
    };
    glide = requestAnimationFrame(step);
  }

  // ---------- interaction ----------
  function hitEdge(x: number): { cut: Cut; edge: 'start' | 'end' } | null {
    let best: { cut: Cut; edge: 'start' | 'end'; d: number } | null = null;
    for (const cut of app.project?.edits.cuts ?? []) {
      for (const edge of ['start', 'end'] as const) {
        const d = Math.abs(xOf(cut[edge]) - x);
        if (d <= HIT_PX && (!best || d < best.d)) best = { cut, edge, d };
      }
    }
    return best;
  }

  // Markers are grabbed in the ruler only; the word strip and waveform belong to words and ranges.
  const hitMarker = (x: number, y: number): CutMarker | null => markerAt(markers, x, y, xOf, RULER);

  // ---------- dragging the playhead ----------
  const HEAD_PX = 4; // how close to its line counts as grabbing it
  /** The ruler, and the word strip wherever it's empty: dragging there moves the playhead. */
  function aboveWave(x: number, y: number): boolean {
    if (y < RULER) return true;
    if (y >= WAVE_TOP) return false;
    const a = x - 1, b = x + 1;
    return !wordBoxes(wordTimes, deleted, edited ? map : null, { start: view.start, end: view.end }, cssW, sr)
      .some((w) => w.x1 >= a && w.x0 <= b);
  }
  function deselect() {
    editor.clearSelection();
    window.getSelection()?.removeAllRanges();
  }
  const onHead = (x: number) => Math.abs(xOf(axisOf(player.current())) - x) <= HEAD_PX;
  let scrub: { x: number; resume: boolean; raf: number } | null = null;

  function scrubStart(x: number) {
    scrub = { x, resume: player.playing, raf: 0 };
    player.pause();
    editor.scrubbing = true;
    cancelAnimationFrame(glide);
    scrubTo(x);
  }
  function scrubTo(x: number) {
    if (!scrub) return;
    scrub.x = x;
    const u = Math.max(0, Math.min(length, uOf(Math.max(0, Math.min(cssW, x)))));
    player.seek(clampSrc(sourceOf(u)));
    if ((x < 0 || x > cssW) && !scrub.raf) scrub.raf = requestAnimationFrame(scrubEdge);
  }
  /** Held past an end of the timeline: keep moving through time that way. */
  function scrubEdge() {
    if (!scrub) return;
    scrub.raf = 0;
    const past = scrub.x < 0 ? scrub.x : scrub.x > cssW ? scrub.x - cssW : 0;
    if (!past) return;
    const step = Math.max(-1, Math.min(1, past / 120)) * 0.02 * (view.end - view.start);
    view = pan(view, step, Math.max(1, length));
    scrubTo(scrub.x);
  }
  function scrubEnd() {
    if (!scrub) return;
    cancelAnimationFrame(scrub.raf);
    const { resume } = scrub;
    scrub = null;
    editor.scrubbing = false;
    if (resume) player.play();
  }

  type Grab = { marker: CutMarker; grip: Grip } | null;
  let hoverGrab: Grab = null;
  function hoverCut(h: Grab) {
    if (h?.marker === hoverGrab?.marker && h?.grip === hoverGrab?.grip) return;
    hoverGrab = h;
    dirty();
  }
  let hover = $state<'edge' | 'marker' | 'head' | null>(null);
  let hoverTime = $state<string | null>(null);
  let popover = $state<{ marker: CutMarker; x: number } | null>(null);
  let press: { x: number; y: number; lane: 'ruler' | 'head' | 'words' | 'wave'; moved: boolean; marker?: CutMarker | null; grab?: Grab } | null = null;

  function local(e: PointerEvent) {
    const r = canvas!.getBoundingClientRect();
    return { x: e.clientX - r.left, y: e.clientY - r.top };
  }

  const clampSrc = (s: number) => Math.round(Math.max(0, Math.min(total, s)));

  function onDown(e: PointerEvent) {
    if (e.button !== 0 || pull) return;
    const { x, y } = local(e);
    popover = null;
    if (aboveWave(x, y)) { // a drag moves the playhead; a click on a cut's marker opens its options instead
      canvas!.setPointerCapture(e.pointerId);
      const marker = edited ? hitMarker(x, y) : null;
      press = { x, y, lane: 'ruler', moved: false, marker };
      if (!marker) scrubStart(x);
      return;
    }
    if (!edited) {
      const h = y >= WAVE_TOP ? hitEdge(x) : null;
      if (h) {
        canvas!.setPointerCapture(e.pointerId);
        drag = { ...h, value: h.cut[h.edge] };
        return;
      }
    }
    canvas!.setPointerCapture(e.pointerId);
    press = { x, y, lane: onHead(x) ? 'head' : y < WAVE_TOP ? 'words' : 'wave', moved: false,
      grab: edited && y >= WAVE_TOP ? grabAt(markers, x, xOf) : null };
  }

  function wordAtX(x: number): number {
    return wordNear(words, edited ? deleted : new Set(), clampSrc(sourceOf(uOf(x))), sr, axisOf);
  }

  function onMove(e: PointerEvent) {
    const { x, y } = local(e);
    if (pull) { pullTo(x); return; }
    if (scrub && press && !press.moved) { // a click with a slightly unsteady hand is still a click
      if (Math.abs(x - press.x) < 4) return;
      press.moved = true;
    }
    if (scrub) { hover = 'head'; hoverTime = timecode(axisOf(player.current()) / sr, 3); scrubTo(x); return; }
    const grab = edited && !press && y >= WAVE_TOP ? grabAt(markers, x, xOf) : null;
    if (!press) hoverCut(grab);
    hover = drag || grab || press?.grab || (!edited && y >= WAVE_TOP && hitEdge(x)) ? 'edge' : edited && hitMarker(x, y) ? 'marker' : aboveWave(x, y) || onHead(x) ? 'head' : null;
    hoverTime = timecode(Math.max(0, uOf(x)) / sr, 3);
    if (drag) {
      const s = clampSrc(uOf(x));
      const other = drag.edge === 'start' ? drag.cut.end : drag.cut.start;
      drag.value = drag.edge === 'start' ? Math.min(s, other - 1) : Math.max(s, other + 1);
      dirty();
      return;
    }
    if (!press) return;
    if (!press.moved && Math.abs(x - press.x) < 4) return;
    press.moved = true;
    if (press.grab) { hoverCut(null); pullStart(press.grab.marker, press.grab.grip, press.x); pullTo(x); return; }
    if (press.lane === 'ruler' || press.lane === 'head') { scrubStart(x); return; }
    if (press.lane === 'words' || !edited) {
      const a = wordAtX(press.x), b = wordAtX(x);
      if (a >= 0 && b >= 0) editor.selectWords(a, b, 'timeline');
    } else {
      // An exact range, kept inside the piece of the edit where the drag started.
      const ua = uOf(press.x);
      const k = map.segAt(ua);
      const lo = map.offsets[k] ?? 0, hi = lo + ((map.segs[k]?.end ?? 0) - (map.segs[k]?.start ?? 0));
      const ub = Math.max(lo, Math.min(hi, uOf(x)));
      editor.selectRange(clampSrc(map.toSource(Math.min(ua, ub))), clampSrc(map.toSource(Math.max(ua, ub))));
    }
  }

  async function onUp(e: PointerEvent) {
    if (pull) { press = null; void pullEnd(true); return; }
    const d = drag;
    drag = null;
    const p = press;
    press = null;
    const scrubbed = !!scrub;
    scrubEnd();
    if (scrubbed) {
      if (!p?.moved) deselect(); // a plain click there
      return;
    }
    if (p?.marker && !p.moved) { popover = { marker: p.marker, x: p.x }; return; }
    if (d && app.project) {
      if (d.value === d.cut[d.edge]) return dirty();
      const start = d.edge === 'start' ? d.value : d.cut.start;
      const end = d.edge === 'end' ? d.value : d.cut.end;
      await app.edit(() => api.trim(app.project!.id, d.cut.id, start, end));
      player.audition(d.value, d.value, 0.6, 0.6);
      return;
    }
    if (!p || p.moved) return;
    // A click: move the playhead and select the word there (the nearest word in a pause).
    const { x } = local(e);
    const src = clampSrc(sourceOf(uOf(x)));
    player.seek(src);
    const i = p.lane === 'head' ? -1 : wordAtX(x);
    const sel = editor.selection;
    // With a stretch selected, or on the word that's selected already, a click lets it go.
    if (i < 0 || sel?.kind === 'range' || (sel?.kind === 'words' && i >= sel.first && i <= sel.last)) deselect();
    else editor.selectWords(i, i, 'timeline');
  }

  function onWheel(e: WheelEvent) {
    e.preventDefault(); // also stops Ctrl+scroll from zooming the page
    if (pull) return;
    hoverCut(null);
    const delta = e.deltaY || e.deltaX; // Shift+wheel arrives as deltaX in Chromium
    const span = view.end - view.start;
    const len = Math.max(1, length);
    if (e.shiftKey) {
      editor.setDockHeight(editor.dockHeight - delta * 0.25);
    } else if (e.altKey) {
      const x = e.clientX - canvas!.getBoundingClientRect().left;
      const minSpan = cssW * MIN_SECONDS_PER_PX * sr;
      view = zoomAround(view, Math.exp(delta * 0.0022), uOf(x), x / cssW, minSpan, len);
    } else {
      view = pan(view, (delta / cssW) * span, len); // Ctrl+scroll and plain scroll move through time
    }
  }
  $effect(() => {
    const c = canvas;
    if (!c) return;
    c.addEventListener('wheel', onWheel, { passive: false });
    return () => c.removeEventListener('wheel', onWheel);
  });

  /** Move the playhead by whole frames along what's shown: over the cuts in the edit, through them in the original. */
  export function stepFrames(n: number) {
    if (pull || scrub) return;
    player.pause();
    cancelAnimationFrame(glide);
    const fps = app.project?.media.fps || app.config?.default_fps || 25;
    const u = Math.max(0, Math.min(length, axisOf(player.current()) + (n * sr) / fps));
    player.seek(clampSrc(sourceOf(u)));
    keepInView(u);
  }

  function zoomButton(f: number) {
    const span = view.end - view.start;
    const p = axisOf(player.current());
    const anchor = p >= view.start && p <= view.end ? p : (view.start + view.end) / 2;
    view = zoomAround(view, f, anchor, (anchor - view.start) / span, cssW * MIN_SECONDS_PER_PX * sr, Math.max(1, length));
  }

  $effect(() => {
    if (!host) return;
    const ro = new ResizeObserver(() => { cssW = host!.clientWidth; cssH = host!.clientHeight; dirty(); });
    ro.observe(host);
    return () => ro.disconnect();
  });

  onDestroy(() => { if (pull) { pull = null; editor.scrubbing = false; } if (scrub) { scrub.resume = false; scrubEnd(); } offTick(); cancelAnimationFrame(raf); cancelAnimationFrame(glide); clearTimeout(fetchTimer); });

  const spanLabel = $derived.by(() => { const secs = (view.end - view.start) / sr; return timecode(secs, secs < 600 ? 1 : 0); });
</script>

<svelte:window onkeydowncapture={(e) => { if (pull && e.key === 'Escape') { e.stopPropagation(); press = null; void pullEnd(false); } }} />

<div class="tl">
  <div class="host" bind:this={host}>
    <canvas bind:this={canvas} style="width:{cssW}px;height:{cssH}px" class:grab={hover === 'edge' || hover === 'head'} class:point={hover === 'marker'}
      onpointerdown={onDown} onpointermove={onMove} onpointerup={onUp} onpointercancel={() => { void pullEnd(false); drag = null; press = null; scrubEnd(); }} onpointerleave={() => { hoverTime = null; hoverCut(null); }}></canvas>
    {#if popover}
      <CutStylePopover marker={popover.marker} x={popover.x} onclose={() => (popover = null)} />
    {/if}
  </div>
  <div class="side">
    <div class="modes" role="group" aria-label="Timeline view">
      <button class:on={edited} onclick={() => setMode('edited')} title="The final edit, cuts removed">Edited</button>
      <button class:on={!edited} onclick={() => setMode('original')} title="The whole recording; drag cut edges here">Original</button>
    </div>
    <div class="zoom">
      <button class="btn icon sm ghost" onclick={() => zoomButton(0.5)} aria-label="Zoom in" title="Zoom in (Alt+scroll)"><Icon name="plus" size={13} /></button>
      <button class="btn icon sm ghost" onclick={() => zoomButton(2)} aria-label="Zoom out" title="Zoom out (Alt+scroll)"><span class="minus"></span></button>
      <button class="btn sm ghost mono fit" onclick={() => (view = { start: 0, end: Math.max(1, length) })} title="Show everything">{spanLabel}</button>
    </div>
    {#if hoverTime}<span class="mono hover">{hoverTime}</span>{/if}
  </div>
</div>

<style>
  .tl { position: relative; display: flex; height: 100%; background: var(--surface); }
  .host { flex: 1; min-width: 0; position: relative; }
  canvas { display: block; touch-action: none; cursor: crosshair; }
  canvas.grab { cursor: ew-resize; }
  canvas.point { cursor: pointer; }
  .side { display: flex; flex-direction: column; align-items: stretch; gap: 4px; padding: 6px; border-left: 1px solid var(--line); width: 128px; }
  .modes { display: grid; grid-template-columns: 1fr 1fr; border: 1px solid var(--line); border-radius: var(--r-sm); overflow: hidden; }
  .modes button { border: 0; background: none; padding: 3px 0; font: 500 10.5px var(--font-ui); color: var(--muted); }
  .modes button + button { border-left: 1px solid var(--line); }
  .modes button.on { background: var(--hover); color: var(--text); }
  .zoom { display: flex; align-items: center; justify-content: space-between; gap: 2px; }
  .minus { width: 11px; height: 1.7px; background: currentColor; border-radius: 1px; }
  .fit { font-size: 10px; padding: 0 4px; flex: 1; min-width: 0; overflow: hidden; text-overflow: ellipsis; justify-content: center; }
  .hover { font-size: 10px; color: var(--muted); text-align: center; }
</style>
