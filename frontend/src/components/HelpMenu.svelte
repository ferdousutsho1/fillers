<script lang="ts">
  /** Help: report a bug, request a feature, changelog, licences. */
  import { app } from '../lib/app.svelte';
  import { updates } from '../lib/updates.svelte';

  let open = $state(false);
  let box = $state<HTMLElement | null>(null);
  const go = (run: () => void) => { open = false; run(); };
</script>

<svelte:window
  onpointerdown={(e) => { if (open && !box?.contains(e.target as Node)) open = false; }}
  onkeydown={(e) => { if (e.key === 'Escape') open = false; }} />

<div class="help" bind:this={box}>
  <button class="btn ghost" class:on={open} onclick={() => (open = !open)} aria-expanded={open}>Help</button>
  {#if open}
    <div class="menu">
      <button onclick={() => go(() => (app.help = 'bug'))}>Report a bug</button>
      <button onclick={() => go(() => (app.help = 'feature'))}>Request a feature</button>
      <hr />
      <button onclick={() => go(() => (updates.showing = 'all'))}>Changelog</button>
      <button onclick={() => go(() => (app.help = 'licences'))}>Licences</button>
    </div>
  {/if}
</div>

<style>
  .help { position: relative; flex: none; align-self: center; margin-right: 4px; }
  .help > .btn { height: 28px; padding: 0 10px; font-size: 12.5px; color: var(--muted); }
  .help > .btn:hover, .help > .on { color: var(--text); }
  .menu {
    position: absolute; top: calc(100% + 6px); right: 0; width: 190px; padding: 5px; background: var(--surface);
    border: 1px solid var(--line-strong); border-radius: var(--r-md); box-shadow: var(--shadow);
  }
  .menu button { display: block; width: 100%; padding: 7px 10px; border: 0; border-radius: var(--r-sm); background: none; text-align: left; font-size: 13px; }
  .menu button:hover, .menu button:focus-visible { background: var(--hover); }
  hr { margin: 5px 0; border: 0; border-top: 1px solid var(--line); }
</style>
