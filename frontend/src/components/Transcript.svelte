<script lang="ts">
  import { onDestroy, tick, untrack } from 'svelte';
  import { api } from '../lib/api';
  import { app } from '../lib/app.svelte';
  import { editor } from '../lib/editor.svelte';
  import { player } from '../lib/playback/player.svelte';
  import { domSelectionAction } from '../lib/transcript/selection';
  import { buildParagraphs, deletedWords, prefixSums, visibleParagraphs, wordAt } from '../lib/transcript/virtual';
  import type { Word } from '../lib/types';

  const words = $derived(app.project?.transcript?.words ?? []);
  const speakers = $derived(app.project?.transcript?.speakers ?? {});
  const sr = $derived(app.sampleRate);
  const paras = $derived(buildParagraphs(words));
  const paraOf = $derived.by(() => {
    const a = new Int32Array(words.length);
    paras.forEach((p, pi) => a.fill(pi, p.first, p.last + 1));
    return a;
  });
  const deleted = $derived(deletedWords(words, app.keepRanges, sr, app.project?.edits?.cuts ?? []));

  const zoom = $derived(editor.layout.text);
  let editing = $state<{ i: number; text: string; x: number; y: number; w: number } | null>(null);
  let scroller = $state<HTMLDivElement | null>(null);
  let content = $state<HTMLDivElement | null>(null);
  let scrollTop = $state(0);
  let viewport = $state(800);
  let width = $state(700);
  let heights = $state<number[]>([]);

  // Estimated heights until measured; reset when the paragraphs or the column width change.
  $effect(() => {
    const perLine = Math.max(4, Math.floor(Math.min(width, 760 * zoom) / (70 * zoom)));
    heights = paras.map((p) => 18 + (p.speakerStart ? 30 : 0) + Math.ceil((p.last - p.first + 1) / perLine) * 31 * zoom);
  });

  // Resizing or zooming the text keeps the paragraph being read at the top.
  let anchored = '';
  $effect.pre(() => {
    const key = `${zoom} ${width}`;
    if (key === anchored) return;
    const first = !anchored;
    anchored = key;
    untrack(() => {
      editing = null;
      if (first || !scroller || !scroller.scrollTop || !heights.length) return;
      const top = scroller.scrollTop;
      let pi = 0;
      while (pi < heights.length - 1 && prefix[pi + 1] <= top) pi++;
      const into = Math.min(1, (top - prefix[pi]) / Math.max(1, heights[pi]));
      const put = () => { if (scroller) scroller.scrollTop = prefix[pi] + into * heights[pi]; };
      tick().then(() => { put(); requestAnimationFrame(put); });
    });
  });

  function onWheel(e: WheelEvent) {
    if (!e.altKey && !e.ctrlKey) return;
    e.preventDefault(); // Ctrl+scroll would zoom the whole page
    editor.zoomText(Math.exp(-(e.deltaY || e.deltaX) * 0.0012));
  }
  $effect(() => {
    const el = scroller;
    if (!el) return;
    el.addEventListener('wheel', onWheel, { passive: false });
    return () => el.removeEventListener('wheel', onWheel);
  });

  const prefix = $derived(prefixSums(heights));
  const vis = $derived(visibleParagraphs(heights, scrollTop, viewport, 4, prefix));
  const shown = $derived(paras.slice(vis.first, vis.last + 1).map((p, k) => ({ p, pi: vis.first + k })));

  // Measure rendered paragraphs and correct the estimates.
  $effect(() => {
    void shown;
    tick().then(() => {
      if (!content) return;
      let changed = false;
      const next = heights.slice();
      for (const el of content.querySelectorAll<HTMLElement>('[data-p]')) {
        const pi = Number(el.dataset.p);
        const h = el.offsetHeight;
        if (Math.abs(next[pi] - h) > 0.5) { next[pi] = h; changed = true; }
      }
      if (changed) heights = next;
    });
  });

  function onScroll() {
    if (scroller) scrollTop = scroller.scrollTop;
  }

  $effect(() => {
    if (!scroller) return;
    const ro = new ResizeObserver(() => {
      viewport = scroller!.clientHeight;
      width = scroller!.clientWidth;
    });
    ro.observe(scroller);
    return () => ro.disconnect();
  });

  function scrollToWord(i: number, mode: 'center' | 'nearest' = 'center') {
    if (!scroller || i < 0 || i >= words.length) return;
    const top = prefix[paraOf[i]];
    const h = heights[paraOf[i]] ?? 40;
    if (mode === 'nearest' && top >= scroller.scrollTop + 40 && top + h <= scroller.scrollTop + viewport - 40) return;
    scroller.scrollTo({ top: Math.max(0, top - viewport / 3), behavior: mode === 'center' ? 'smooth' : 'auto' });
  }

  $effect(() => {
    const r = editor.scrollTo;
    if (r) scrollToWord(r.index);
  });

  // Another version or transcript of the same recording: stay at the moment being listened to.
  let lastTranscript: { id: string | undefined; words: Word[] } | null = null;
  $effect(() => {
    const now = { id: app.project?.id, words };
    const before = lastTranscript;
    lastTranscript = now;
    if (!before || before.id !== now.id || before.words === now.words) return;
    editing = null;
    tick().then(() => {
      curIndex = -1;
      player.refresh();
      if (curIndex >= 0) scrollToWord(curIndex);
    });
  });

  // ---------- current word (direct DOM updates: no re-render at 60 fps) ----------
  let curIndex = -1;
  const offTick = player.onTick((sample) => {
    const i = wordAt(words, sample, sr);
    if (i === curIndex) return;
    content?.querySelector('.w.now')?.classList.remove('now');
    curIndex = i;
    content?.querySelector(`.w[data-i="${i}"]`)?.classList.add('now');
    if ((player.playing || editor.scrubbing) && editor.follow && i >= 0) scrollToWord(i, 'nearest');
  });
  onDestroy(() => { offTick(); });
  $effect(() => {
    void shown;
    tick().then(() => content?.querySelector(`.w[data-i="${curIndex}"]`)?.classList.add('now'));
  });

  // ---------- selection, cut, restore ----------
  function selectedWords(): [number, number] | null {
    const sel = window.getSelection();
    if (!sel || sel.isCollapsed || !sel.rangeCount || !content) return null;
    const range = sel.getRangeAt(0);
    let lo = Infinity, hi = -Infinity;
    for (const el of content.querySelectorAll<HTMLElement>('.w')) {
      if (range.intersectsNode(el)) {
        const i = Number(el.dataset.i);
        // ignore a word only touched at its very edge by the selection
        if (el.firstChild && range.endContainer === el.firstChild && range.endOffset === 0) continue;
        if (el.firstChild && range.startContainer === el.firstChild && range.startOffset === el.textContent!.length) continue;
        lo = Math.min(lo, i); hi = Math.max(hi, i);
      }
    }
    return lo <= hi ? [lo, hi] : null;
  }

  // ---------- selection shared with the timeline ----------
  let settingDom = false; // ignore our own selectionchange while mirroring a timeline selection

  function onSelectionChange() {
    if (settingDom || !content) return;
    const sel = window.getSelection();
    const action = domSelectionAction({
      hasRange: !!sel && sel.rangeCount > 0, collapsed: !sel || sel.isCollapsed, inside: !!sel && content.contains(sel.anchorNode),
      onSelected: !!sel?.anchorNode?.parentElement?.closest('.w.sel'),
    }, editor.selection);
    if (action === 'select') {
      const r = selectedWords();
      if (r) editor.selectWords(r[0], r[1], 'transcript');
    } else if (action === 'clear') {
      editor.clearSelection();
    }
  }
  $effect(() => {
    document.addEventListener('selectionchange', onSelectionChange);
    return () => document.removeEventListener('selectionchange', onSelectionChange);
  });

  // Mirror a word selection made on the timeline as a real text selection here.
  $effect(() => {
    const sel = editor.selection;
    if (editor.selectionSource !== 'timeline') return;
    if (sel?.kind !== 'words') {
      if (sel?.kind === 'range') {
        settingDom = true;
        window.getSelection()?.removeAllRanges();
        requestAnimationFrame(() => (settingDom = false));
      }
      return;
    }
    scrollToWord(sel.first, 'nearest');
    tick().then(() => requestAnimationFrame(() => {
      if (!content || editor.selection !== sel) return; // deselected or replaced meanwhile
      const spans = [...content.querySelectorAll<HTMLElement>('.w')].filter((el) => {
        const i = Number(el.dataset.i);
        return i >= sel.first && i <= sel.last;
      });
      if (!spans.length) return;
      settingDom = true;
      const r = document.createRange();
      r.setStartBefore(spans[0]);
      r.setEndAfter(spans[spans.length - 1]);
      const ws = window.getSelection();
      ws?.removeAllRanges();
      ws?.addRange(r);
      requestAnimationFrame(() => (settingDom = false));
    }));
  });

  /** Delete (or restore) the shared selection: words from either view, or an exact range from the timeline. */
  export async function deleteSelection() {
    const sel = editor.selection;
    if (!app.project) return false;
    if (sel?.kind === 'range') {
      const id = app.project.id;
      editor.clearSelection();
      await app.edit(() => api.cutRange(id, Math.round(sel.start), Math.round(sel.end)));
      return true;
    }
    const r: [number, number] | null = sel?.kind === 'words' ? [sel.first, sel.last] : selectedWords();
    if (!r) return false;
    const [a, b] = r;
    editor.clearSelection();
    let allDeleted = true;
    for (let i = a; i <= b; i++) if (!deleted.has(i)) { allDeleted = false; break; }
    window.getSelection()?.removeAllRanges();
    const id = app.project.id;
    if (allDeleted) {
      await app.edit(() => api.restore(id, Math.round(words[a].start * sr), Math.round(words[b].end * sr)));
    } else {
      await app.edit(() => api.cut(id, a, b));
    }
    return true;
  }

  function onClick(e: MouseEvent) {
    const sel = window.getSelection();
    if (sel && !sel.isCollapsed) return;
    const el = (e.target as HTMLElement).closest<HTMLElement>('.w');
    if (!el) { editor.clearSelection(); return; }
    const i = Number(el.dataset.i);
    pickWord(i);
    player.seek(Math.round(words[i].start * sr));
  }

  /** Select one word here and on the timeline, and bring it into view there. */
  function pickWord(i: number) {
    editor.selectWords(i, i, 'transcript');
    editor.revealWord++;
  }

  // ---------- text correction ----------

  function onDblClick(e: MouseEvent) {
    const el = (e.target as HTMLElement).closest<HTMLElement>('.w');
    if (!el || !scroller) return;
    const i = Number(el.dataset.i);
    pickWord(i); // stays highlighted here and on the timeline while it's corrected
    if (words[i].kind !== 'word') { window.getSelection()?.removeAllRanges(); return; }
    const r = el.getBoundingClientRect();
    const host = scroller.getBoundingClientRect();
    window.getSelection()?.removeAllRanges();
    editing = { i, text: display(words[i]), x: r.left - host.left, y: r.top - host.top + scroller.scrollTop, w: r.width };
    tick().then(() => (document.querySelector('.word-editor input') as HTMLInputElement | null)?.select());
  }

  async function commitEdit() {
    const ed = editing;
    editing = null;
    if (!ed || !app.project) return;
    const w = words[ed.i];
    const text = ed.text.trim();
    if (text === display(w)) return;
    const id = app.project.id;
    try {
      const r = await api.correct(id, ed.i, text);
      app.applyView(r, id);
      if (r.other_occurrences > 0) {
        const n = r.other_occurrences;
        app.toast(`Changed “${r.original}” → “${text}”. ${n} more in the project.`, 'info', {
          label: `Replace all ${n}`,
          run: async () => {
            const res = await api.replaceAll(id, r.original, text);
            app.applyView(res.view, id);
            app.toast(`Replaced ${res.count} more`, 'success');
          },
        }, 9000);
      }
    } catch (e) { app.error(e); }
  }

  function editKey(e: KeyboardEvent) {
    e.stopPropagation();
    if (e.key === 'Enter') { e.preventDefault(); commitEdit(); }
    if (e.key === 'Escape') editing = null;
  }

  // ---------- speakers ----------
  let renaming = $state<{ id: string; name: string } | null>(null);
  async function commitRename() {
    const r = renaming;
    renaming = null;
    if (!r || !app.project || !r.name.trim()) return;
    await app.edit(() => api.renameSpeaker(app.project!.id, r.id, r.name.trim()));
  }

  const selFirst = $derived(editor.selection?.kind === 'words' ? editor.selection.first : 0);
  const selLast = $derived(editor.selection?.kind === 'words' ? editor.selection.last : -1);
  const display = (w: Word) => (w.corrected ?? w.text);
</script>

<div class="scroller" style="--zoom:{zoom}" class:hide-deleted={editor.hideDeleted} bind:this={scroller} onscroll={onScroll}>
  <div class="spacer" style="height:{vis.total}px">
    <!-- svelte-ignore a11y_click_events_have_key_events, a11y_no_static_element_interactions -->
    <div class="content" bind:this={content} style="transform:translateY({vis.offsetTop}px)"
      onclick={onClick} ondblclick={onDblClick}>
      {#each shown as { p, pi } (pi)}
        <div class="para" data-p={pi}>
          {#if p.speakerStart && p.speaker}
            {#if renaming && renaming.id === p.speaker}
              <input class="spk-edit" bind:value={renaming.name} onblur={commitRename}
                onkeydown={(e) => { e.stopPropagation(); if (e.key === 'Enter') commitRename(); if (e.key === 'Escape') renaming = null; }} />
            {:else}
              <button class="spk" onclick={(e) => { e.stopPropagation(); renaming = { id: p.speaker!, name: speakers[p.speaker!] ?? p.speaker! }; }}
                title="Rename speaker">{speakers[p.speaker] ?? p.speaker}</button>
            {/if}
          {/if}
          <p>{#each { length: p.last - p.first + 1 } as _, k}{@const i = p.first + k}{@const w = words[i]}<span
              class="w" data-i={i} class:del={deleted.has(i)} class:ev={w.kind === 'event'}
              class:fil={editor.highlighted.has(i)} class:u={editor.underlined.has(i)}
              class:rsel={editor.rangeWords.has(i)} class:sel={i >= selFirst && i <= selLast}
              class:match={editor.current !== null && i >= editor.current.first && i <= editor.current.last}
              class:fixed={w.corrected !== null}>{display(w)}</span>{' '}{/each}</p>
        </div>
      {/each}
    </div>
  </div>

  {#if editing}
    <div class="word-editor" style="left:{editing.x - 8}px; top:{editing.y - 6}px; min-width:{editing.w + 40}px">
      <input class="field" bind:value={editing.text} onkeydown={editKey} onblur={commitEdit} />
      <span class="hint">Enter to save · Esc to cancel · changes text only</span>
    </div>
  {/if}
</div>

<style>
  .scroller { position: relative; height: 100%; overflow-y: auto; overflow-x: hidden; }
  .spacer { position: relative; max-width: calc(760px * var(--zoom)); margin: 0 auto; padding: 0 40px; }
  .content { will-change: transform; padding-top: 28px; }
  .para { padding: 0 0 18px; }
  p { margin: 0; font: 400 calc(21px * var(--zoom))/1.48 var(--font-read); letter-spacing: 0.002em; }

  .spk {
    display: block; border: 0; background: none; padding: 6px 0 4px;
    font: 600 11px var(--font-ui); letter-spacing: 0.14em; text-transform: uppercase; color: var(--muted);
  }
  .spk:hover { color: var(--accent); }
  .spk-edit { font: 600 12px var(--font-ui); padding: 4px 6px; margin: 2px 0 4px; border: 1px solid var(--accent);
    background: var(--surface); border-radius: var(--r-sm); }

  .w { cursor: text; border-radius: 3px; transition: color 100ms, background 80ms, box-shadow 80ms; }
  .w:hover { background: var(--word-hover); box-shadow: 0 0 0 2px var(--word-hover); }
  .w.ev { color: var(--muted); font-style: italic; font-size: 0.86em; }
  .w.fixed { text-decoration: underline dotted var(--faint); text-underline-offset: 5px; }
  .w.del {
    color: var(--faint);
    text-decoration: line-through; text-decoration-color: var(--accent); text-decoration-thickness: 1.5px;
  }
  .hide-deleted .w.del { display: none; }
  .w.u {
    text-decoration: underline; text-decoration-color: var(--accent); text-decoration-thickness: 1.5px;
    text-underline-offset: 4px;
  }
  .w.rsel { background: var(--accent-soft); }
  .w.sel { background: var(--word-sel); box-shadow: 0 0 0 2px var(--word-sel); }
  .w.sel::selection { background: transparent; }
  .w.fil { background: var(--marker); box-shadow: 0 0 0 1px var(--marker); }
  .w.match { background: var(--marker-strong); box-shadow: 0 0 0 2px var(--marker-strong); }
  :global(.w.now) { color: var(--accent); }
  :global(.w.del.now) { color: var(--faint); }
  :global(.w.sel.now) { color: var(--text); }

  .word-editor {
    position: absolute; z-index: 5; display: flex; flex-direction: column; gap: 4px;
    background: var(--raised); padding: 6px; border-radius: var(--r-md); border: 1px solid var(--line-strong);
    box-shadow: var(--shadow);
  }
  .word-editor .field { font: 400 18px var(--font-read); height: 36px; border-color: var(--accent); }
  .word-editor .hint { font-size: 10.5px; color: var(--muted); padding: 0 2px; }

  @media (max-width: 700px) {
    .spacer { padding: 0 18px; }
  }
</style>
