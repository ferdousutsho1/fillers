<script lang="ts">
  import { api } from '../lib/api';
  import { app } from '../lib/app.svelte';
  import type { CutMarker } from '../lib/timeline/view';
  import type { CutStyle } from '../lib/types';

  let { marker, x, onclose }: { marker: CutMarker; x: number; onclose: () => void } = $props();

  // The cut(s) this marker stands for, to pre-fill the lengths with what's set now.
  const current = $derived((app.project?.edits.cuts ?? []).find((c) => c.start < marker.end && c.end > marker.start));
  let gapMs = $state(0);
  let xfadeMs = $state(0);
  $effect.pre(() => {
    const c = current;
    gapMs = c?.style === 'gap' && c.style_ms ? c.style_ms : app.config?.gap_ms ?? 250;
    xfadeMs = c?.style === 'crossfade' && c.style_ms ? c.style_ms : app.config?.crossfade_ms ?? 20;
  });

  const choices: { style: CutStyle; label: string; hint: string }[] = [
    { style: 'plain', label: 'Plain cut', hint: 'Removed completely' },
    { style: 'silence', label: 'Silence', hint: 'Same length, muted' },
    { style: 'gap', label: 'Gap', hint: 'A shorter muted pause' },
    { style: 'crossfade', label: 'Crossfade', hint: 'Both sides fade into each other' },
  ];

  async function choose(style: CutStyle) {
    const id = app.project?.id;
    if (!id) return;
    const ms = style === 'gap' ? Math.max(1, Math.round(gapMs)) : style === 'crossfade' ? Math.max(5, Math.min(100, Math.round(xfadeMs))) : null;
    const { start, end } = marker; // read before closing: a closed popover's props are gone
    onclose();
    await app.edit(() => api.cutStyle(id, start, end, style, ms));
  }

  async function restore() {
    const id = app.project?.id;
    if (!id) return;
    const { start, end } = marker;
    onclose();
    await app.edit(() => api.restore(id, start, end));
  }

  function key(e: KeyboardEvent) {
    if (e.key === 'Escape') { e.stopPropagation(); onclose(); }
  }
</script>

<svelte:window onkeydown={key} />

<div class="pop" style="left:{Math.max(8, x - 110)}px" role="dialog" aria-label="Cut style">
  <div class="head">
    <span class="label">Cut</span>
    <span class="mono len">{((marker.end - marker.start) / app.sampleRate * 1000).toFixed(0)} ms removed</span>
  </div>
  {#each choices as ch (ch.style)}
    <div class="row" class:on={marker.style === ch.style}>
      <button class="pick" onclick={() => choose(ch.style)}>
        <span class="name">{ch.label}</span><span class="hint">{ch.hint}</span>
      </button>
      {#if ch.style === 'gap'}
        <label class="ms"><input class="field mono" type="number" min="1" bind:value={gapMs} aria-label="Gap length in ms" />ms</label>
      {:else if ch.style === 'crossfade'}
        <label class="ms"><input class="field mono" type="number" min="5" max="100" bind:value={xfadeMs} aria-label="Crossfade length in ms" />ms</label>
      {/if}
    </div>
  {/each}
  <button class="btn sm ghost restore" onclick={restore}>Restore the cut audio</button>
</div>

<style>
  .pop {
    position: absolute; bottom: calc(100% - 18px); z-index: 30; width: 236px; padding: 8px;
    background: var(--raised); border: 1px solid var(--line-strong); border-radius: var(--r-md); box-shadow: var(--shadow);
    display: flex; flex-direction: column; gap: 2px;
  }
  .head { display: flex; justify-content: space-between; align-items: baseline; padding: 2px 4px 6px; }
  .len { font-size: 10.5px; color: var(--muted); }
  .row { display: flex; align-items: center; gap: 6px; border-radius: var(--r-sm); }
  .row.on { background: var(--accent-soft); }
  .pick { flex: 1; display: grid; text-align: left; border: 0; background: none; padding: 5px 6px; border-radius: var(--r-sm); }
  .pick:hover { background: var(--hover); }
  .name { font: 500 12.5px var(--font-ui); }
  .row.on .name { color: var(--accent); }
  .hint { font-size: 10.5px; color: var(--muted); }
  .ms { display: flex; align-items: center; gap: 3px; font-size: 10.5px; color: var(--muted); padding-right: 4px; }
  .ms .field { width: 52px; height: 24px; font-size: 11px; padding: 0 4px; }
  .restore { margin-top: 4px; justify-content: center; }
</style>
