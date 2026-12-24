<script lang="ts">
  import { onDestroy, untrack } from 'svelte';
  import { api } from '../lib/api';
  import { app } from '../lib/app.svelte';
  import { holdIn, zoomAt, type Zoom } from '../lib/layout';
  import { follow } from '../lib/playback/follow';
  import { player } from '../lib/playback/player.svelte';
  import ZoomControl from './ZoomControl.svelte';

  let video = $state<HTMLVideoElement | null>(null);
  const sr = $derived(app.sampleRate);

  // The muted picture follows the audio clock (see lib/playback/follow.ts).
  let seekCost = 0.06; // learned from this file
  let seekAt = -Infinity;
  function jump(v: HTMLVideoElement, seconds: number) {
    seekAt = performance.now();
    v.currentTime = seconds;
  }
  // Dragging the playhead asks for many positions a second: show one, then go straight to the newest.
  let wanted: number | null = null;
  function show(v: HTMLVideoElement, seconds: number) {
    seconds += 0.001; // exactly on a frame's first instant, the browser may round down to the frame before
    if (v.seeking) wanted = seconds; else jump(v, seconds);
  }
  function onSeeked() {
    if (wanted !== null && video && !player.playing) { const s = wanted; wanted = null; jump(video, s); return; }
    wanted = null;
    const took = (performance.now() - seekAt) / 1000;
    if (player.playing && took < 2) seekCost += (Math.min(took, 0.5) - seekCost) * 0.3;
  }

  const off = player.onTick((sample) => {
    const v = video;
    if (!v || v.readyState < 1) return;
    const sound = sample / sr;
    if (!player.playing) { show(v, sound); return; }
    if (v.seeking) return;
    const f = follow(v.currentTime, sound, seekCost, (performance.now() - seekAt) / 1000);
    if (f.seekTo !== null) jump(v, f.seekTo);
    if (v.playbackRate !== f.rate) v.playbackRate = f.rate;
  });

  $effect(() => {
    const v = video;
    if (!v) return;
    if (player.playing) v.play().catch(() => {});
    else {
      v.pause();
      untrack(() => show(v, player.sample / sr));
    }
  });

  // ---------- zoom: scroll over the picture, drag to move it, double-click to fit ----------
  let frame = $state<HTMLDivElement | null>(null);
  let w = $state(1);
  let h = $state(1);
  let view = $state.raw<Zoom>({ z: 1, x: 0, y: 0 });
  const shown = $derived(holdIn(view, w, h)); // the frame may have been resized since
  let grab = $state.raw<{ x: number; y: number; from: Zoom } | null>(null);

  function onWheel(e: WheelEvent) {
    e.preventDefault();
    const r = frame!.getBoundingClientRect();
    view = zoomAt(shown, Math.exp(-(e.deltaY || e.deltaX) * 0.0015), e.clientX - r.left - r.width / 2, e.clientY - r.top - r.height / 2, w, h);
  }
  $effect(() => {
    const el = frame;
    if (!el) return;
    el.addEventListener('wheel', onWheel, { passive: false });
    return () => el.removeEventListener('wheel', onWheel);
  });
  const fit = () => (view = { z: 1, x: 0, y: 0 });
  function down(e: PointerEvent) {
    if (e.button !== 0 || shown.z === 1) return;
    frame!.setPointerCapture(e.pointerId);
    grab = { x: e.clientX, y: e.clientY, from: shown };
  }
  function move(e: PointerEvent) {
    if (grab) view = holdIn({ z: grab.from.z, x: grab.from.x + e.clientX - grab.x, y: grab.from.y + e.clientY - grab.y }, w, h);
  }

  onDestroy(() => { off(); });
</script>

{#if app.project}
  <div class="wrap">
  <!-- svelte-ignore a11y_no_static_element_interactions -->
  <div class="video" class:zoomed={shown.z > 1} class:grab bind:this={frame} bind:clientWidth={w} bind:clientHeight={h}
    onpointerdown={down} onpointermove={move} onpointerup={() => (grab = null)} onpointercancel={() => (grab = null)} ondblclick={fit}>
    <!-- svelte-ignore a11y_media_has_caption -->
    <video style="transform:translate({shown.x}px,{shown.y}px) scale({shown.z})" bind:this={video} onseeked={onSeeked} src={api.mediaUrl(app.project.id)} muted playsinline preload="auto"></video>
  </div>
  <div class="zoom"><ZoomControl what="Video" value={shown.z} hint="scroll" onzoom={(f) => (view = zoomAt(shown, f, 0, 0, w, h))} onreset={fit} /></div>
  </div>
{/if}

<style>
  .video {
    height: 100%; background: #000; border-radius: var(--r-md); overflow: hidden; touch-action: none;
  }
  .wrap { position: relative; height: 100%; }
  .zoom { position: absolute; right: 8px; bottom: 8px; opacity: 0; transition: opacity 120ms; }
  .wrap:hover .zoom, .wrap:focus-within .zoom { opacity: 1; }
  .zoomed { cursor: grab; }
  .zoomed.grab { cursor: grabbing; }
  video { width: 100%; height: 100%; object-fit: contain; display: block; }
</style>
