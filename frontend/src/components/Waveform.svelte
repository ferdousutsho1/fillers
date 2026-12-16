<script lang="ts">
  import { onDestroy } from 'svelte';
  import { api } from '../lib/api';
  import { app } from '../lib/app.svelte';
  import { timecode } from '../lib/format';
  import { player } from '../lib/playback/player.svelte';
  import type { Cut } from '../lib/types';
  import Icon from './Icon.svelte';

  const HANDLE_PX = 6;
  const MIN_SECONDS_PER_PX = 0.0005; // 0.5 ms per pixel at full zoom

  let host = $state<HTMLDivElement | null>(null);
  let canvas = $state<HTMLCanvasElement | null>(null);
  let cssW = $state(800);
  let cssH = $state(96);
  const sr = $derived(app.sampleRate);
  const total = $derived(app.totalSamples);

  let view = $state({ start: 0, end: 1 });
  let lastProject = '';
  $effect(() => {
    if (app.project && app.project.id !== lastProject) {
      lastProject = app.project.id;
      view = { start: 0, end: Math.max(1, total) };
    }
  });

  // ---------- peaks for the visible window ----------
  let peaks: { start: number; end: number; data: [number, number][] } | null = null;
  let fetchTimer = 0;
  let fetchSeq = 0;
  $effect(() => {
    const v = view, w = cssW, pid = app.project?.id;
    if (!pid || total <= 0) return;
    clearTimeout(fetchTimer);
    fetchTimer = window.setTimeout(async () => {
      const seq = ++fetchSeq;
      const buckets = Math.max(1, Math.round(w));
      try {
        const data = await api.peaks(pid, Math.floor(v.start), Math.ceil(v.end), buckets);
        if (seq === fetchSeq) { peaks = { start: v.start, end: v.end, data }; dirty(); }
      } catch { /* transient */ }
    }, 60);
  });

  // ---------- colours from the theme ----------
  let colors = { wave: '#888', cut: '#222', accent: '#f40', head: '#fff', text: '#fff', faint: '#555', bg: '#000', line: '#222' };
  $effect(() => {
    void app.theme;
    requestAnimationFrame(() => {
      const cs = getComputedStyle(document.documentElement);
      const v = (n: string) => cs.getPropertyValue(n).trim();
      colors = { wave: v('--wave'), cut: v('--wave-cut'), accent: v('--accent'), head: v('--playhead'),
        text: v('--text'), faint: v('--faint'), bg: v('--surface'), line: v('--line') };
      dirty();
    });
  });

  // ---------- drawing ----------
  let raf = 0;
  function dirty() {
    if (!raf) raf = requestAnimationFrame(draw);
  }
  $effect(() => { void app.revision; void view; void cssW; dirty(); });

  const xOf = (s: number) => ((s - view.start) / (view.end - view.start)) * cssW;
  const sOf = (x: number) => view.start + (x / cssW) * (view.end - view.start);

  let drag: { cut: Cut; edge: 'start' | 'end'; value: number } | null = null;

  function cutsLive(): Cut[] {
    const cuts = app.project?.edits.cuts ?? [];
    if (!drag) return cuts;
    return cuts.map((c) => (c.id === drag!.cut.id ? { ...c, [drag!.edge]: drag!.value } : c));
  }

  function draw() {
    raf = 0;
    const c = canvas;
    if (!c) return;
    const dpr = window.devicePixelRatio || 1;
    if (c.width !== Math.round(cssW * dpr) || c.height !== Math.round(cssH * dpr)) {
      c.width = Math.round(cssW * dpr); c.height = Math.round(cssH * dpr);
    }
    const g = c.getContext('2d')!;
    g.setTransform(dpr, 0, 0, dpr, 0, 0);
    g.clearRect(0, 0, cssW, cssH);
    const mid = cssH / 2 + 8;
    const amp = cssH / 2 - 14;
    const cuts = cutsLive();

    // cut regions
    for (const k of cuts) {
      const a = xOf(k.start), b = xOf(k.end);
      if (b < 0 || a > cssW) continue;
      g.fillStyle = colors.cut;
      g.fillRect(a, 16, Math.max(1, b - a), cssH - 16);
    }

    // waveform
    if (peaks && peaks.data.length) {
      const n = peaks.data.length;
      const span = peaks.end - peaks.start;
      for (let i = 0; i < n; i++) {
        const s = peaks.start + (i / n) * span;
        const x = xOf(s);
        const w = Math.max(1, xOf(s + span / n) - x);
        if (x + w < 0 || x > cssW) continue;
        const [lo, hi] = peaks.data[i];
        const inCut = cuts.some((k) => s >= k.start && s < k.end);
        g.fillStyle = inCut ? colors.faint : colors.wave;
        const top = mid - Math.max(0.5, hi * amp * 1.6);
        const bot = mid - Math.min(-0.5, lo * amp * 1.6);
        g.fillRect(x, Math.max(16, top), Math.max(1, w - (w > 3 ? 1 : 0)), Math.min(cssH, bot) - Math.max(16, top));
      }
    }

    // word labels when zoomed in
    const secs = (view.end - view.start) / sr;
    const words = app.project?.transcript?.words;
    if (words && secs < 40) {
      g.font = `11px ${getComputedStyle(document.body).getPropertyValue('--font-ui') || 'sans-serif'}`;
      g.textBaseline = 'top';
      let lastX = -Infinity;
      for (const w of words) {
        const x = xOf(w.start * sr);
        if (x > cssW) break;
        if (x < -80 || x < lastX + 4) continue;
        const inCut = cuts.some((k) => w.start * sr >= k.start && w.end * sr <= k.end);
        g.fillStyle = inCut ? colors.faint : colors.text;
        const t = w.corrected ?? w.text;
        g.fillText(t, x + 2, 2);
        lastX = x + g.measureText(t).width;
      }
    }

    // cut edges (draggable)
    g.fillStyle = colors.accent;
    for (const k of cuts) {
      for (const s of [k.start, k.end]) {
        const x = xOf(s);
        if (x < -2 || x > cssW + 2) continue;
        g.fillRect(x - 0.75, 16, 1.5, cssH - 16);
        g.fillRect(x - 3, cssH - 9, 6, 9);
      }
    }

    // playhead
    const px = xOf(player.current());
    if (px >= 0 && px <= cssW) {
      g.fillStyle = colors.head;
      g.fillRect(px - 0.5, 0, 1, cssH);
    }
  }

  const offTick = player.onTick((sample) => {
    // keep the playhead in view while playing
    const span = view.end - view.start;
    if (player.playing && (sample > view.end - span * 0.05 || sample < view.start)) {
      const start = Math.max(0, Math.min(total - span, sample - span * 0.1));
      view = { start, end: start + span };
    }
    dirty();
  });
  $effect(() => { void player.sample; dirty(); });

  // ---------- interaction ----------
  function hit(x: number): { cut: Cut; edge: 'start' | 'end' } | null {
    let best: { cut: Cut; edge: 'start' | 'end'; d: number } | null = null;
    for (const cut of app.project?.edits.cuts ?? []) {
      for (const edge of ['start', 'end'] as const) {
        const d = Math.abs(xOf(cut[edge]) - x);
        if (d <= HANDLE_PX && (!best || d < best.d)) best = { cut, edge, d };
      }
    }
    return best;
  }

  let hover = $state(false);
  let hoverTime = $state<string | null>(null);

  function local(e: PointerEvent) {
    const r = canvas!.getBoundingClientRect();
    return e.clientX - r.left;
  }

  function onDown(e: PointerEvent) {
    const x = local(e);
    const h = hit(x);
    canvas!.setPointerCapture(e.pointerId);
    if (h) {
      drag = { ...h, value: h.cut[h.edge] };
    } else {
      player.seek(Math.round(Math.max(0, Math.min(total, sOf(x)))));
    }
  }

  function onMove(e: PointerEvent) {
    const x = local(e);
    hover = !!hit(x) || !!drag;
    const s = Math.round(Math.max(0, Math.min(total, sOf(x))));
    hoverTime = timecode(s / sr, 3);
    if (drag) {
      const other = drag.edge === 'start' ? drag.cut.end : drag.cut.start;
      drag.value = drag.edge === 'start' ? Math.min(s, other - 1) : Math.max(s, other + 1);
      dirty();
    }
  }

  async function onUp() {
    const d = drag;
    drag = null;
    if (!d || !app.project) return;
    if (d.value === d.cut[d.edge]) return dirty();
    const start = d.edge === 'start' ? d.value : d.cut.start;
    const end = d.edge === 'end' ? d.value : d.cut.end;
    await app.edit(() => api.trim(app.project!.id, d.cut.id, start, end));
    player.audition(d.value, d.value, 0.6, 0.6);
  }

  function onWheel(e: WheelEvent) {
    e.preventDefault();
    const span = view.end - view.start;
    if (e.ctrlKey || e.metaKey || Math.abs(e.deltaY) > Math.abs(e.deltaX) && !e.shiftKey) {
      // zoom around the pointer
      const x = e.clientX - canvas!.getBoundingClientRect().left;
      const anchor = sOf(x);
      const factor = Math.exp(e.deltaY * 0.0022);
      zoomTo(span * factor, anchor, x / cssW);
    } else {
      const shift = (e.deltaX || e.deltaY) / cssW * span;
      pan(shift);
    }
  }

  function zoomTo(newSpan: number, anchor: number, frac: number) {
    const minSpan = cssW * MIN_SECONDS_PER_PX * sr;
    newSpan = Math.max(minSpan, Math.min(total, newSpan));
    let start = anchor - frac * newSpan;
    start = Math.max(0, Math.min(total - newSpan, start));
    view = { start, end: start + newSpan };
  }

  function pan(delta: number) {
    const span = view.end - view.start;
    const start = Math.max(0, Math.min(total - span, view.start + delta));
    view = { start, end: start + span };
  }

  function zoomButton(f: number) {
    const span = view.end - view.start;
    const p = player.current();
    const anchor = p >= view.start && p <= view.end ? p : (view.start + view.end) / 2;
    zoomTo(span * f, anchor, (anchor - view.start) / span);
  }

  $effect(() => {
    if (!host) return;
    const ro = new ResizeObserver(() => { cssW = host!.clientWidth; cssH = host!.clientHeight; dirty(); });
    ro.observe(host);
    return () => ro.disconnect();
  });

  onDestroy(() => { offTick(); cancelAnimationFrame(raf); clearTimeout(fetchTimer); });

  const spanLabel = $derived(timecode((view.end - view.start) / sr, 1));
</script>

<div class="wave">
  <div class="host" bind:this={host}>
    <canvas bind:this={canvas} style="width:{cssW}px;height:{cssH}px" class:grab={hover}
      onpointerdown={onDown} onpointermove={onMove} onpointerup={onUp} onpointerleave={() => (hoverTime = null)}
      onwheel={onWheel}></canvas>
  </div>
  <div class="zoom">
    <button class="btn icon sm ghost" onclick={() => zoomButton(0.5)} aria-label="Zoom in" title="Zoom in (or scroll on the waveform)"><Icon name="plus" size={13} /></button>
    <button class="btn icon sm ghost" onclick={() => zoomButton(2)} aria-label="Zoom out" title="Zoom out"><span class="minus"></span></button>
    <button class="btn sm ghost mono fit" onclick={() => (view = { start: 0, end: total })} title="Show whole file">{spanLabel}</button>
    {#if hoverTime}<span class="mono hover">{hoverTime}</span>{/if}
  </div>
</div>

<style>
  .wave { position: relative; display: flex; height: 100%; border-top: 1px solid var(--line); background: var(--surface); }
  .host { flex: 1; min-width: 0; position: relative; }
  canvas { display: block; touch-action: none; cursor: crosshair; }
  canvas.grab { cursor: ew-resize; }
  .zoom { display: flex; flex-direction: column; align-items: center; gap: 2px; padding: 6px 6px; border-left: 1px solid var(--line); width: 74px; }
  .minus { width: 11px; height: 1.7px; background: currentColor; border-radius: 1px; }
  .fit { font-size: 10px; padding: 0 4px; }
  .hover { font-size: 10px; color: var(--muted); }
</style>
