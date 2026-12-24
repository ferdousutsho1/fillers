<script lang="ts">
  import { tick } from 'svelte';
  import { api } from '../lib/api';
  import { app } from '../lib/app.svelte';
  import { editor } from '../lib/editor.svelte';
  import { relativeDate, timecode } from '../lib/format';
  import type { VersionInfo, VersionList } from '../lib/types';
  import Icon from './Icon.svelte';

  let list = $state<VersionList>({ versions: [], current: null, base: null });
  let loaded = $state(false);
  let name = $state('');
  let busy = $state(false);
  let renaming = $state<{ id: string; name: string } | null>(null);
  let deleting = $state<string | null>(null); // asked once, waiting for the second click

  // Follow the project: every edit can turn "saved" into "unsaved changes".
  let seq = 0;
  async function refresh(id: string) {
    const n = ++seq;
    try {
      const r = await api.versions(id);
      if (n === seq) { list = r; loaded = true; }
    } catch (e) { app.error(e); }
  }
  $effect(() => {
    const id = app.project?.id;
    void app.revision; void editor.versionsTick;
    if (!id) return;
    const t = setTimeout(() => refresh(id), 150);
    return () => clearTimeout(t);
  });

  const base = $derived(list.versions.find((v) => v.id === (list.current ?? list.base)) ?? null);

  async function save() {
    if (busy) return;
    busy = true;
    if (await app.saveVersion(name)) { name = ''; editor.versionsTick++; }
    busy = false;
  }

  async function go(v: VersionInfo) {
    if (busy || v.id === list.current) return;
    busy = true;
    await app.restoreVersion(v.id, v.name);
    busy = false;
  }

  function startRename(v: VersionInfo) {
    deleting = null;
    renaming = { id: v.id, name: v.name };
    tick().then(() => (document.querySelector('.vp .rename') as HTMLInputElement | null)?.select());
  }
  async function commitRename() {
    const r = renaming;
    renaming = null;
    const old = list.versions.find((v) => v.id === r?.id)?.name;
    if (!r || !app.project || !r.name.trim() || r.name.trim() === old) return;
    seq++;
    try { list = await api.renameVersion(app.project.id, r.id, r.name.trim()); } catch (e) { app.error(e); }
  }

  async function remove(v: VersionInfo) {
    if (deleting !== v.id) { deleting = v.id; return; }
    deleting = null;
    if (!app.project) return;
    seq++;
    try { list = await api.deleteVersion(app.project.id, v.id); } catch (e) { app.error(e); }
  }

  const count = (n: number, one: string) => `${n.toLocaleString()} ${one}${n === 1 ? '' : 's'}`;
</script>

<div class="vp">
  <form class="save" onsubmit={(e) => { e.preventDefault(); save(); }}>
    <input class="field" bind:value={name} maxlength="80" placeholder="Name (optional)" aria-label="Version name"
      onkeydown={(e) => e.stopPropagation()} />
    <button class="btn primary" type="submit" disabled={busy} title="Save this version (Ctrl+S)">Save version</button>
  </form>

  {#if loaded}
    <p class="state" class:dirty={!list.current}>
      <span class="dot"></span>
      {#if list.current}Saved in “{base?.name}”
      {:else if base}Unsaved changes since “{base.name}”
      {:else}Not saved as a version yet{/if}
    </p>
  {/if}

  {#if list.versions.length}
    <ul class="list">
      {#each list.versions as v (v.id)}
        <li class:on={v.id === list.current}>
          {#if renaming?.id === v.id}
            <input class="field rename" bind:value={renaming.name} maxlength="80" aria-label="New name" onblur={commitRename}
              onkeydown={(e) => { e.stopPropagation(); if (e.key === 'Enter') commitRename(); if (e.key === 'Escape') renaming = null; }} />
          {:else}
            <button class="pick" onclick={() => go(v)} disabled={busy} aria-current={v.id === list.current}
              title={v.id === list.current ? 'You are here' : 'Switch to this version'}>
              <span class="name">{v.name}</span>
              <span class="model">{v.label}{#if v.id === list.current}<b>Current</b>{/if}</span>
              <span class="meta">{count(v.words, 'word')} · <span class:has={v.fillers > 0}>{count(v.fillers, 'filler')}</span> · {count(v.cuts, 'cut')}</span>
              <span class="meta">{timecode(v.duration, 0)} long · {relativeDate(v.created)}{v.kind === 'auto' ? ' · kept automatically' : ''}</span>
            </button>
            <div class="tools" class:ask={deleting === v.id}>
              {#if deleting === v.id}
                <button class="btn sm danger" onclick={() => remove(v)}>Delete</button>
                <button class="btn sm ghost" onclick={() => (deleting = null)}>Keep</button>
              {:else}
                <button class="btn icon sm ghost" onclick={() => startRename(v)} aria-label="Rename {v.name}" title="Rename"><Icon name="pencil" size={13} /></button>
                <button class="btn icon sm ghost" onclick={() => remove(v)} aria-label="Delete {v.name}" title="Delete"><Icon name="trash" size={13} /></button>
              {/if}
            </div>
          {/if}
        </li>
      {/each}
    </ul>
  {/if}
  <p class="note">Click a version to switch to it. Anything you haven't saved is kept as its own version first.
    To compare models, use Re-transcribe: each transcript gets its own version here.</p>
</div>

<style>
  .vp { display: flex; flex-direction: column; gap: 12px; padding: 2px 16px 18px; }
  .save { display: flex; gap: 8px; }
  .save .field { flex: 1; min-width: 0; height: 32px; font-size: 13px; }
  .state { display: flex; align-items: baseline; gap: 8px; margin: 0; font-size: 12px; color: var(--muted); overflow-wrap: anywhere; }
  .dot { flex: none; width: 7px; height: 7px; border-radius: 50%; background: var(--faint); }
  .dirty .dot { background: var(--accent); }
  .list { list-style: none; margin: 0; padding: 0; border-top: 1px solid var(--line); }
  li { position: relative; border-bottom: 1px solid var(--line); }
  li.on { background: var(--accent-soft); }
  .pick { width: 100%; display: grid; gap: 2px; text-align: left; border: 0; background: none; padding: 10px 8px; cursor: pointer; }
  .on .pick { cursor: default; }
  li:not(.on) .pick:hover { background: var(--hover); }
  .name { font-weight: 600; font-size: 13px; padding-right: 58px; overflow-wrap: anywhere; }
  .model { font-size: 12px; display: flex; align-items: center; gap: 8px; }
  .model b { font: 600 10.5px var(--font-ui); color: var(--accent); }
  .meta { font-size: 11.5px; color: var(--muted); }
  .has { color: var(--text); }
  .tools { position: absolute; right: 4px; top: 6px; display: flex; gap: 2px; opacity: 0; transition: opacity 120ms; }
  li:hover .tools, li:focus-within .tools, .tools.ask { opacity: 1; }
  .tools.ask { background: var(--raised); border-radius: var(--r-md); }
  .danger { color: var(--accent); border-color: var(--accent); }
  .rename { margin: 8px; width: calc(100% - 16px); }
  .note { font-size: 11.5px; color: var(--muted); margin: 0; line-height: 1.5; }
</style>
