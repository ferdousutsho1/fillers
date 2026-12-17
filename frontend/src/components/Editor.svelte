<script lang="ts">
  import { onDestroy } from 'svelte';
  import { api } from '../lib/api';
  import { app } from '../lib/app.svelte';
  import { editor } from '../lib/editor.svelte';
  import { player } from '../lib/playback/player.svelte';
  import ExportDialog from './ExportDialog.svelte';
  import FillerPanel from './FillerPanel.svelte';
  import FindBar from './FindBar.svelte';
  import Icon from './Icon.svelte';
  import ThemeToggle from './ThemeToggle.svelte';
  import TranscribePanel from './TranscribePanel.svelte';
  import Transcript from './Transcript.svelte';
  import Transport from './Transport.svelte';
  import VideoView from './VideoView.svelte';
  import Timeline from './Timeline.svelte';

  let transcriptRef = $state<ReturnType<typeof Transcript> | null>(null);
  let showExport = $state(false);
  let showTranscribe = $state(false);

  const hasTranscript = $derived(!!app.project?.transcript);
  const hasVideo = $derived(!!app.project?.media.has_video);
  const sidebar = $derived(hasVideo || editor.fillerOpen);

  // Engine follows the project and its kept ranges.
  $effect(() => { void app.project?.id; player.attach(); });
  $effect(() => { void app.segments; player.setRanges(); });
  onDestroy(() => player.detach());

  $effect(() => { void app.project?.id; editor.reset(); });

  // Timeline height: drag its top border (or Shift+scroll over it). Toasts sit above it via --dock-h.
  $effect(() => { document.documentElement.style.setProperty('--dock-h', `${editor.dockHeight}px`); });
  let resizing: { y: number; h: number } | null = null;
  function resizeDown(e: PointerEvent) {
    (e.currentTarget as HTMLElement).setPointerCapture(e.pointerId);
    resizing = { y: e.clientY, h: editor.dockHeight };
  }
  function resizeMove(e: PointerEvent) {
    if (resizing) editor.setDockHeight(resizing.h + (resizing.y - e.clientY));
  }
  function resizeKey(e: KeyboardEvent) {
    if (e.key === 'ArrowUp') { e.preventDefault(); editor.setDockHeight(editor.dockHeight + 16); }
    if (e.key === 'ArrowDown') { e.preventDefault(); editor.setDockHeight(editor.dockHeight - 16); }
  }

  function typing(e: KeyboardEvent) {
    const t = e.target as HTMLElement;
    return t.tagName === 'INPUT' || t.tagName === 'TEXTAREA' || t.isContentEditable;
  }

  async function onKey(e: KeyboardEvent) {
    if (showExport || showTranscribe) return;
    const mod = e.ctrlKey || e.metaKey;
    if (mod && e.key.toLowerCase() === 'z') { e.preventDefault(); e.shiftKey ? app.redo() : app.undo(); return; }
    if (mod && e.key.toLowerCase() === 'y') { e.preventDefault(); app.redo(); return; }
    if (mod && (e.key.toLowerCase() === 'h' || e.key.toLowerCase() === 'f')) { e.preventDefault(); editor.findOpen = true; return; }
    if (mod && e.key.toLowerCase() === 'e') { e.preventDefault(); showExport = true; return; }
    if (typing(e)) return;
    switch (e.key) {
      case ' ': e.preventDefault(); player.toggle(); break;
      case 'Delete': case 'Backspace':
        if (await transcriptRef?.deleteSelection()) e.preventDefault();
        break;
      case 'j': case 'J': case 'ArrowLeft': if (!mod) { e.preventDefault(); player.nudge(e.key === 'ArrowLeft' ? -1 : -5); } break;
      case 'l': case 'L': case 'ArrowRight': if (!mod) { e.preventDefault(); player.nudge(e.key === 'ArrowRight' ? 1 : 5); } break;
      case 'k': case 'K': player.pause(); break;
      case 'Escape': window.getSelection()?.removeAllRanges(); editor.clearSelection(); editor.matchIndex = -1; break;
    }
  }
</script>

<svelte:window onkeydown={onKey} />

<div class="editor" class:with-side={sidebar && hasTranscript}>
  <header class="top">
    <button class="btn icon ghost" onclick={() => app.close()} aria-label="Back to projects" title="Projects"><Icon name="back" /></button>
    <div class="title">
      <span class="name">{app.project?.name}</span>
      {#if app.mediaMissing}<span class="missing">media missing</span>{/if}
    </div>
    <div class="grow"></div>
    {#if hasTranscript}
      <div class="group">
        <button class="btn icon ghost" onclick={() => app.undo()} disabled={!app.canUndo} aria-label="Undo" title="Undo (Ctrl+Z)"><Icon name="undo" /></button>
        <button class="btn icon ghost" onclick={() => app.redo()} disabled={!app.canRedo} aria-label="Redo" title="Redo (Ctrl+Shift+Z)"><Icon name="redo" /></button>
      </div>
      <div class="group">
        <button class="btn ghost" class:on={editor.fillerOpen} onclick={() => (editor.fillerOpen = !editor.fillerOpen)}>
          <Icon name="scissors" />Fillers
        </button>
        <button class="btn icon ghost" class:on={editor.findOpen} onclick={() => (editor.findOpen = !editor.findOpen)} aria-label="Find and replace" title="Find & replace (Ctrl+H)"><Icon name="search" /></button>
        <button class="btn icon ghost" class:on={editor.hideDeleted} onclick={() => (editor.hideDeleted = !editor.hideDeleted)}
          aria-label="Hide deleted words" title={editor.hideDeleted ? 'Show deleted words' : 'Hide deleted words'}>
          <Icon name={editor.hideDeleted ? 'eyeoff' : 'eye'} />
        </button>
        {#if app.canSharpen}
          <button class="btn ghost" onclick={() => app.sharpen()} disabled={!!app.job}
            title="Line every word up with the audio so cuts land exactly on the words"><Icon name="wave" /><span class="hide-sm">Sharpen timings</span></button>
        {/if}
        <button class="btn ghost" onclick={() => (showTranscribe = true)} title="Transcribe again"><Icon name="mic" /><span class="hide-sm">Re-transcribe</span></button>
      </div>
    {/if}
    <div class="group">
      <button class="btn primary" onclick={() => (showExport = true)} disabled={app.mediaMissing}><Icon name="export" />Export</button>
      <button class="btn icon ghost" onclick={() => app.go('settings')} aria-label="Settings"><Icon name="settings" /></button>
      <ThemeToggle />
    </div>
  </header>

  {#if editor.findOpen && hasTranscript}<FindBar />{/if}

  <main class="body">
    <section class="text">
      {#if hasTranscript}
        <Transcript bind:this={transcriptRef} />
      {:else}
        <TranscribePanel />
      {/if}
    </section>
    {#if sidebar && hasTranscript}
      <section class="side">
        {#if hasVideo}<div class="video"><VideoView /></div>{/if}
        {#if editor.fillerOpen}<div class="fill"><FillerPanel /></div>{/if}
      </section>
    {/if}
    {#if hasVideo && !hasTranscript}
      <section class="side"><div class="video"><VideoView /></div></section>
    {/if}
  </main>

  <footer class="dock">
    <!-- A focusable separator is the WAI-ARIA window-splitter pattern (drag or arrow keys). -->
    <!-- svelte-ignore a11y_no_noninteractive_tabindex, a11y_no_noninteractive_element_interactions -->
    <div class="resize" role="separator" aria-orientation="horizontal" aria-label="Resize the timeline"
      aria-valuenow={editor.dockHeight} aria-valuemin={90} aria-valuemax={Math.round(window.innerHeight * 0.6)} tabindex="0" title="Drag to resize the timeline"
      onpointerdown={resizeDown} onpointermove={resizeMove} onpointerup={() => (resizing = null)} onkeydown={resizeKey}></div>
    <div class="wave"><Timeline /></div>
    <Transport />
  </footer>
</div>

{#if showExport}<ExportDialog onclose={() => (showExport = false)} />{/if}
{#if showTranscribe}
  <div class="modal-bg" role="presentation" onclick={(e) => { if (e.target === e.currentTarget) showTranscribe = false; }}>
    <div class="modal"><TranscribePanel onclose={() => (showTranscribe = false)} /></div>
  </div>
{/if}

<style>
  .editor { height: 100%; display: grid; grid-template-columns: minmax(0, 1fr); grid-template-rows: var(--topbar-h) auto minmax(0, 1fr) var(--dock-h); }
  .editor > :global(.find) { grid-row: 2; }
  .body { grid-row: 3; }
  .dock { grid-row: 4; }
  .top { grid-row: 1; display: flex; align-items: center; gap: 8px; padding: 0 12px; border-bottom: 1px solid var(--line); min-width: 0; }
  .title { display: flex; align-items: baseline; gap: 10px; min-width: 0; }
  .name { font: 500 17px var(--font-read); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  .missing { font-size: 11px; color: var(--accent); }
  .grow { flex: 1; }
  .group { display: flex; align-items: center; gap: 2px; padding-left: 8px; margin-left: 4px; border-left: 1px solid var(--line); }
  .group:first-of-type { border-left: 0; }
  .btn.on { background: var(--hover); border-color: var(--line-strong); }

  .body { min-height: 0; display: grid; grid-template-columns: 1fr; }
  .with-side .body { grid-template-columns: minmax(0, 1fr) var(--panel-w); }
  .text { min-height: 0; overflow: hidden; }
  .side { min-height: 0; border-left: 1px solid var(--line); display: flex; flex-direction: column; overflow: hidden; }
  .video { padding: 14px 16px 6px; }
  .fill { flex: 1; min-height: 0; }

  .dock { position: relative; display: grid; grid-template-columns: minmax(0, 1fr); grid-template-rows: 1fr auto; min-height: 0; border-top: 1px solid var(--line); }
  .resize { position: absolute; left: 0; right: 0; top: -4px; height: 8px; z-index: 5; cursor: ns-resize; }
  .resize:hover, .resize:focus-visible { background: linear-gradient(to bottom, transparent 3px, var(--accent) 3px, var(--accent) 5px, transparent 5px); outline: none; }
  .wave { min-height: 0; }

  .modal-bg { position: fixed; inset: 0; background: rgba(0,0,0,0.45); z-index: 40; display: grid; place-items: center; padding: 20px; }
  .modal { background: var(--bg); border: 1px solid var(--line-strong); border-radius: var(--r-lg); box-shadow: var(--shadow); max-height: 90vh; overflow: auto; }
  .modal :global(.panel) { padding: 28px 28px 24px; }

  @media (max-width: 1100px) {
    .hide-sm { display: none; }
    .with-side .body { grid-template-columns: minmax(0, 1fr) 272px; }
  }
  @media (max-width: 760px) {
    .with-side .body { grid-template-columns: 1fr; grid-template-rows: minmax(0, 1fr) auto; }
    .side { border-left: 0; border-top: 1px solid var(--line); max-height: 45vh; }
  }
</style>
