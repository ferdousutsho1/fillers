<script lang="ts">
  import { api } from '../lib/api';
  import { app } from '../lib/app.svelte';
  import { editor } from '../lib/editor.svelte';
  import Icon from './Icon.svelte';

  let find = $state('');
  let replace = $state('');
  let input = $state<HTMLInputElement | null>(null);

  $effect(() => { if (editor.findOpen) input?.focus(); });

  const hits = $derived.by(() => {
    const words = app.project?.transcript?.words ?? [];
    const needle = find.trim().toLowerCase().split(/\s+/).filter(Boolean).map(norm);
    if (!needle.length) return [] as number[];
    const out: number[] = [];
    for (let i = 0; i <= words.length - needle.length; i++) {
      let ok = true;
      for (let k = 0; k < needle.length; k++) {
        if (norm((words[i + k].corrected ?? words[i + k].text).toLowerCase()) !== needle[k]) { ok = false; break; }
      }
      if (ok) out.push(i);
    }
    return out;
  });
  let at = $state(0);

  function norm(s: string) { return s.replace(/^[^\p{L}\p{N}]+|[^\p{L}\p{N}]+$/gu, ''); }

  function step(d: number) {
    if (!hits.length) return;
    at = (at + d + hits.length) % hits.length;
    editor.scrollTo = { index: hits[at] };
  }

  async function replaceAll() {
    if (!app.project || !find.trim()) return;
    try {
      const id = app.project.id;
      const r = await api.replaceAll(id, find.trim(), replace);
      app.applyView(r.view, id);
      app.toast(r.count ? `Replaced ${r.count}` : 'No matches', r.count ? 'success' : 'info');
    } catch (e) { app.error(e); }
  }

  function keys(e: KeyboardEvent) {
    e.stopPropagation();
    if (e.key === 'Escape') editor.findOpen = false;
    if (e.key === 'Enter') step(e.shiftKey ? -1 : 1);
  }
</script>

<div class="find" data-panel="text">
  <Icon name="search" size={14} />
  <input class="field" placeholder="Find" bind:this={input} bind:value={find} onkeydown={keys} oninput={() => (at = 0)} />
  <span class="count mono">{hits.length ? `${at + 1}/${hits.length}` : '0'}</span>
  <button class="btn icon sm ghost" aria-label="Previous" onclick={() => step(-1)}><Icon name="up" size={14} /></button>
  <button class="btn icon sm ghost" aria-label="Next" onclick={() => step(1)}><Icon name="down" size={14} /></button>
  <input class="field" placeholder="Replace with" bind:value={replace} onkeydown={keys} />
  <button class="btn sm" onclick={replaceAll} disabled={!find.trim()}>Replace all</button>
  <button class="btn icon sm ghost" aria-label="Close" onclick={() => (editor.findOpen = false)}><Icon name="close" size={14} /></button>
</div>

<style>
  .find {
    display: flex; align-items: center; gap: 6px; padding: 8px 18px; border-bottom: 1px solid var(--line);
    color: var(--muted); background: var(--surface);
  }
  .field { height: 28px; max-width: 220px; font-size: 13px; color: var(--text); }
  .count { font-size: 11px; min-width: 44px; text-align: center; }
</style>
