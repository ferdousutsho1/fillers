<script lang="ts">
  import Icon from './Icon.svelte';
  let { what, value, onzoom, onreset, hint }: {
    what: string; value: number; onzoom: (factor: number) => void; onreset: () => void; hint: string;
  } = $props();
</script>

<div class="zc" role="group" aria-label="{what} zoom">
  <button onclick={() => onzoom(1 / 1.15)} aria-label="{what} smaller" title="Smaller ({hint})"><span class="minus"></span></button>
  <button class="mono pct" onclick={onreset} title="Back to normal size">{Math.round(value * 100)}%</button>
  <button onclick={() => onzoom(1.15)} aria-label="{what} larger" title="Larger ({hint})"><Icon name="plus" size={12} /></button>
</div>

<style>
  .zc { display: flex; align-items: center; background: var(--raised); border: 1px solid var(--line-strong); border-radius: var(--r-md); overflow: hidden; }
  button { border: 0; background: none; height: 24px; min-width: 24px; display: grid; place-items: center; color: var(--muted); padding: 0 4px; }
  button:hover { background: var(--hover); color: var(--text); }
  .pct { font-size: 10.5px; min-width: 40px; }
  .minus { width: 10px; height: 1.6px; background: currentColor; border-radius: 1px; }
</style>
