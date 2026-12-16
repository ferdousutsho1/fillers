<script lang="ts">
  import { api } from '../lib/api';
  import { app } from '../lib/app.svelte';
  import { editor } from '../lib/editor.svelte';
  import { player } from '../lib/playback/player.svelte';
  import Icon from './Icon.svelte';

  let listOpen = $state(true);
  const cats = $derived(Object.entries(app.fillers)
    .sort(([ka, a], [kb, b]) => Number(b.default_on) - Number(a.default_on) || b.matches.length - a.matches.length || ka.localeCompare(kb)));
  const ticked = $derived(cats.filter(([k]) => editor.selectedCats.has(k)));
  const allOn = $derived(cats.length > 0 && ticked.length === cats.length);
  const summary = $derived(ticked.length === cats.length ? 'All filler words'
    : ticked.length ? ticked.map(([, g]) => g.label).join(', ') : 'Nothing selected');
  const words = $derived(app.project?.transcript?.words ?? []);
  const sr = $derived(app.sampleRate);

  function show(i: number) {
    editor.matchIndex = i;
    const m = editor.matches[i];
    if (!m) return;
    editor.scrollTo = { index: m.first };
    player.audition(Math.round(words[m.first].start * sr), Math.round(words[m.last].end * sr));
  }

  function step(d: number) {
    const n = editor.matches.length;
    if (!n) return;
    const i = editor.matchIndex < 0 ? (d > 0 ? 0 : n - 1) : (editor.matchIndex + d + n) % n;
    show(i);
  }

  async function removeCurrent() {
    const m = editor.current;
    if (!m || !app.project) return;
    const keep = editor.matchIndex;
    await app.edit(() => api.cut(app.project!.id, m.first, m.last, 'filler'));
    // stay at the same position: the next match slides into this index
    if (editor.matches.length) show(Math.min(keep, editor.matches.length - 1));
    else editor.matchIndex = -1;
  }

  async function removeAll() {
    if (!app.project || !ticked.length) return;
    const n = editor.matches.length;
    await app.edit(() => api.removeFillers(app.project!.id, ticked.map(([k]) => k)));
    editor.matchIndex = -1;
    app.toast(`Removed ${n} filler${n === 1 ? '' : 's'}. Undo with Ctrl+Z.`, 'success');
  }
</script>

<aside class="fp">
  <div class="head">
    <span class="eyebrow">Filler words</span>
    <button class="btn icon sm ghost" aria-label="Close" onclick={() => (editor.fillerOpen = false)}><Icon name="close" size={14} /></button>
  </div>

  <div class="search">
    <button class="summary" onclick={() => (listOpen = !listOpen)} aria-expanded={listOpen}>
      <span class="stext">{summary}</span>
      <Icon name={listOpen ? 'up' : 'down'} size={14} />
    </button>
    <div class="nav">
      <span class="mono count">{editor.matchIndex >= 0 ? editor.matchIndex + 1 : 0}/{editor.matches.length}</span>
      <button class="btn icon sm ghost" aria-label="Previous match" onclick={() => step(-1)}><Icon name="up" size={14} /></button>
      <button class="btn icon sm ghost" aria-label="Next match" onclick={() => step(1)}><Icon name="down" size={14} /></button>
    </div>
  </div>

  {#if listOpen}
    <ul class="cats">
      <li class="all">
        <label><input type="checkbox" checked={allOn} indeterminate={!allOn && ticked.length > 0}
          onchange={() => editor.selectAll(!allOn)} /> <span>Select all</span></label>
      </li>
      {#each cats as [key, g] (key)}
        <li>
          <label class:zero={g.matches.length === 0}>
            <input type="checkbox" checked={editor.selectedCats.has(key)} onchange={() => editor.toggleCat(key)} />
            <span class="lbl">{g.label}</span>
            <span class="n mono">{g.matches.length}</span>
          </label>
        </li>
      {/each}
    </ul>
  {/if}

  <div class="acts">
    <button class="btn" onclick={removeCurrent} disabled={!editor.current}><Icon name="scissors" size={14} />Remove</button>
    <button class="btn primary" onclick={removeAll} disabled={!editor.matches.length}>Remove all {editor.matches.length || ''}</button>
  </div>
  <p class="note">Removed fillers become ordinary cuts — you can restore any of them, and Resolve gets each one as a cut.
    Words like “so” or “like” are matched by spelling, so review them with ▲▼ before removing.</p>
  <button class="edit-list" onclick={() => app.go('settings')}>Edit filler list…</button>
</aside>

<style>
  .fp { display: flex; flex-direction: column; gap: 12px; padding: 14px 16px 18px; height: 100%; overflow-y: auto; }
  .head { display: flex; justify-content: space-between; align-items: center; }
  .search {
    display: flex; align-items: center; gap: 4px; border: 1px solid var(--line-strong); border-radius: var(--r-md);
    padding: 3px 3px 3px 10px; background: var(--surface);
  }
  .summary { flex: 1; min-width: 0; display: flex; align-items: center; gap: 6px; border: 0; background: none; padding: 4px 0; text-align: left; }
  .stext { flex: 1; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; font-weight: 500; }
  .nav { display: flex; align-items: center; gap: 2px; }
  .count { font-size: 11px; color: var(--muted); min-width: 52px; text-align: right; padding-right: 4px; }
  .cats { list-style: none; margin: 0; padding: 4px 0; border: 1px solid var(--line); border-radius: var(--r-md); }
  .cats li label { display: flex; align-items: center; gap: 10px; padding: 6px 12px; cursor: pointer; }
  .cats li label:hover { background: var(--hover); }
  .cats li.all { border-bottom: 1px solid var(--line); margin-bottom: 4px; padding-bottom: 4px; font-weight: 500; }
  .cats input { accent-color: var(--accent); width: 15px; height: 15px; margin: 0; }
  .lbl { flex: 1; }
  .n { font-size: 12px; color: var(--muted); }
  .zero { color: var(--faint); }
  .acts { display: flex; gap: 8px; }
  .acts .btn { flex: 1; justify-content: center; }
  .note { font-size: 11.5px; color: var(--muted); margin: 0; line-height: 1.5; }
  .edit-list { align-self: flex-start; border: 0; background: none; color: var(--muted); font-size: 12px; padding: 0; text-decoration: underline; text-underline-offset: 3px; }
  .edit-list:hover { color: var(--text); }
</style>
