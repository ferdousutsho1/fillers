<script lang="ts">
  import { onDestroy } from 'svelte';
  import { api } from '../lib/api';
  import { app } from '../lib/app.svelte';
  import { editor } from '../lib/editor.svelte';
  import { timecode } from '../lib/format';
  import { player } from '../lib/playback/player.svelte';
  import { cutMarkers, pan, wordBoxes, zoomAround, type CutMarker, type View } from '../lib/timeline/view';
  import { deletedWords, wordNear } from '../lib/transcript/virtual';
  import type { Cut } from '../lib/types';
  import CutStylePopover from './CutStylePopover.svelte';
  import Icon from './Icon.svelte';

  const RULER = 16; // time ruler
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
  const deleted = $derived(deletedWords(words, app.keepRanges, sr));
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

  let view = $state<View>({ start: 0, end: 1 });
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
  let peaks: { start: number; end: number; data: [number, number][] } | null = null;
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
        if (seq === fetchSeq) { peaks = { start: a, end: b, data }; dirty(); }
      } catch { /* transient */ }
    }, 60);
  });

  // ---------- colours from the theme ----------
  let colors = { wave: '#888', cut: '#222', accent: '#f40', soft: 'rgba(255,74,28,.16)', head: '#fff', text: '#fff',
    muted: '#888', faint: '#555', line: '#222', strong: '#333', raised: '#141414', marker: 'rgba(255,196,0,.22)' };
  let font = 'sans-serif'; // read once with the colours, not every frame (getComputedStyle can force a restyle)
  $effect(() => {
    void app.theme;
    requestAnimationFrame(() => {
      const cs = getComputedStyle(document.documentElement);
      const v = (n: string) => cs.getPropertyValue(n).trim();
      colors = { wave: v('--wave'), cut: v('--wave-cut'), accent: v('--accent'), soft: v('--accent-soft'),
        head: v('--playhead'), text: v('--text'), muted: v('--muted'), faint: v('--faint'), line: v('--line'),
        strong: v('--line-strong'), raised: v('--raised'), marker: v('--marker') };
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
    vS = view.start; vE = view.end;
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
    const pxPerSec = (cssW / (view.end - view.start)) * sr;

    // ruler
    const step = NICE.find((s) => s * pxPerSec >= 90) ?? 3600;
    g.font = `10px ${font}`;
    g.textBaseline = 'top';
    g.fillStyle = colors.faint;
    const first = Math.floor(view.start / sr / step) * step;
    for (let t = first; t * sr <= view.end; t += step) {
      const x = xOf(t * sr);
      if (x < -60) continue;
      g.fillRect(x, 10, 1, 6);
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
    for (const m of markers) {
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

    // waveform
    if (peaks && peaks.data.length) {
      const n = peaks.data.length;
      const span = peaks.end - peaks.start;
      for (let i = 0; i < n; i++) {
        const u = peaks.start + (i / n) * span;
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
    const boxes = wordBoxes(wordTimes, deleted, edited ? map : null, { start: view.start, end: view.end }, cssW, sr);
    const selFirst = sel?.kind === 'words' ? sel.first : -1, selLast = sel?.kind === 'words' ? sel.last : -2;
    g.font = `11px ${font}`;
    g.textBaseline = 'middle';
    const y0 = RULER + 3, h = WORDS - 6;
    // Batched into one path per colour: zoomed out there are thousands of boxes and markers per frame.
    const del = deleted, und = editor.underlined; // plain locals, not reactive reads in the loop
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
    for (const m of markers) {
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

    // playhead
    const px = xOf(axisOf(player.current()));
    if (px >= 0 && px <= cssW) {
      g.fillStyle = colors.head;
      g.fillRect(px - 0.5, 0, 1, cssH);
    }
  }

  function keepInView(u: number, centre: boolean) {
    const span = view.end - view.start;
    if (u >= view.start && u <= view.end - span * 0.05) return;
    const start = centre ? u - span / 2 : u - span * 0.1;
    view = pan({ start, end: start + span }, 0, Math.max(1, length));
  }

  const offTick = player.onTick((sample) => {
    if (player.playing) keepInView(axisOf(sample), false);
    dirty();
  });
  $effect(() => { void player.sample; dirty(); });
  // A word clicked in the transcript: bring the playhead into view.
  let lastReveal = editor.revealPlayhead;
  $effect(() => {
    const n = editor.revealPlayhead;
    if (n === lastReveal) return;
    lastReveal = n;
    keepInView(axisOf(player.sample), true);
  });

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

  function hitMarker(x: number, y: number): CutMarker | null {
    if (y >= WAVE_TOP) return null;
    let best: CutMarker | null = null, bestD = Infinity;
    for (const m of markers) {
      const a = xOf(m.out), b = xOf(m.outEnd);
      const d = x >= a && x <= b ? 0 : Math.min(Math.abs(x - a), Math.abs(x - b));
      if (d <= HIT_PX && d < bestD) { best = m; bestD = d; }
    }
    return best;
  }

  let hover = $state<'edge' | 'marker' | null>(null);
  let hoverTime = $state<string | null>(null);
  let popover = $state<{ marker: CutMarker; x: number } | null>(null);
  let press: { x: number; y: number; lane: 'words' | 'wave'; moved: boolean } | null = null;

  function local(e: PointerEvent) {
    const r = canvas!.getBoundingClientRect();
    return { x: e.clientX - r.left, y: e.clientY - r.top };
  }

  const clampSrc = (s: number) => Math.round(Math.max(0, Math.min(total, s)));

  function onDown(e: PointerEvent) {
    if (e.button !== 0) return;
    const { x, y } = local(e);
    popover = null;
    if (edited) {
      const m = hitMarker(x, y);
      if (m) { popover = { marker: m, x }; return; }
    } else {
      const h = y >= WAVE_TOP ? hitEdge(x) : null;
      if (h) {
        canvas!.setPointerCapture(e.pointerId);
        drag = { ...h, value: h.cut[h.edge] };
        return;
      }
    }
    canvas!.setPointerCapture(e.pointerId);
    press = { x, y, lane: y < WAVE_TOP ? 'words' : 'wave', moved: false };
  }

  function wordAtX(x: number): number {
    return wordNear(words, edited ? deleted : new Set(), clampSrc(sourceOf(uOf(x))), sr);
  }

  function onMove(e: PointerEvent) {
    const { x, y } = local(e);
    hover = drag || (!edited && y >= WAVE_TOP && hitEdge(x)) ? 'edge' : edited && hitMarker(x, y) ? 'marker' : null;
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
    const d = drag;
    drag = null;
    const p = press;
    press = null;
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
    const i = wordAtX(x);
    if (i >= 0) editor.selectWords(i, i, 'timeline');
  }

  function onWheel(e: WheelEvent) {
    e.preventDefault(); // also stops Ctrl+scroll from zooming the page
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

  onDestroy(() => { offTick(); cancelAnimationFrame(raf); clearTimeout(fetchTimer); });

  const spanLabel = $derived.by(() => { const secs = (view.end - view.start) / sr; return timecode(secs, secs < 600 ? 1 : 0); });
</script>

<div class="tl">
  <div class="host" bind:this={host}>
    <canvas bind:this={canvas} style="width:{cssW}px;height:{cssH}px" class:grab={hover === 'edge'} class:point={hover === 'marker'}
      onpointerdown={onDown} onpointermove={onMove} onpointerup={onUp} onpointerleave={() => (hoverTime = null)}></canvas>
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
