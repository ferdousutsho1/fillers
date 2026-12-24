<script lang="ts">
  import { onDestroy } from 'svelte';
  import { api } from '../lib/api';
  import { app } from '../lib/app.svelte';
  import { editor } from '../lib/editor.svelte';
  import { columns, LAYOUT_DEFAULT, videoMax } from '../lib/layout';
  import { hotkey, type Panel } from '../lib/panels';
  import { player } from '../lib/playback/player.svelte';
  import { DOCK_DEFAULT, DOCK_MIN } from '../lib/timeline/dock';
  import ExportDialog from './ExportDialog.svelte';
  import FillerPanel from './FillerPanel.svelte';
  import FindBar from './FindBar.svelte';
  import Icon from './Icon.svelte';
  import PanelWindow from './PanelWindow.svelte';
  import Splitter from './Splitter.svelte';
  import ThemeToggle from './ThemeToggle.svelte';
  import TranscribePanel from './TranscribePanel.svelte';
  import Transcript from './Transcript.svelte';
  import Transport from './Transport.svelte';
  import VideoView from './VideoView.svelte';
  import Timeline from './Timeline.svelte';
  import VersionsPanel from './VersionsPanel.svelte';
  import ZoomControl from './ZoomControl.svelte';

  let fillersRef = $state<ReturnType<typeof FillerPanel> | null>(null);
  let timelineRef = $state<ReturnType<typeof Timeline> | null>(null);
  let transcriptRef = $state<ReturnType<typeof Transcript> | null>(null);
  let showExport = $state(false);
  let showTranscribe = $state(false);

  const hasTranscript = $derived(!!app.project?.transcript);
  const hasVideo = $derived(!!app.project?.media.has_video);

  // Engine follows the project and its kept ranges.
  $effect(() => { void app.project?.id; player.attach(); });
  $effect(() => { void app.segments; player.setRanges(); });
  onDestroy(() => player.detach());

  $effect(() => { void app.project?.id; editor.reset(); });

  // Timeline height: drag its top border (or Shift+scroll over it). Toasts sit above it via --dock-h.
  $effect(() => { document.documentElement.style.setProperty('--dock-h', `${editor.dockHeight}px`); });

  // A panel (Fillers, Versions) sits left of the text, the video right; every border drags (sizes are remembered).
  let bodyW = $state(1200);
  const panelOpen = $derived(hasTranscript && (editor.fillerOpen || editor.versionsOpen));
  const docked = $derived(panelOpen && !editor.layout.float);
  const cols = $derived(columns(editor.layout, { video: hasVideo, panel: docked }, bodyW));

  /** The key belongs to the field it was pressed in. */
  function typing(e: KeyboardEvent) {
    const t = e.target as HTMLElement;
    if (t instanceof HTMLInputElement && t.type === 'checkbox') return e.key === ' ';
    return ['INPUT', 'TEXTAREA', 'SELECT'].includes(t.tagName) || t.isContentEditable;
  }

  // ---------- the active panel ----------
  function activate(e: Event) {
    const p = (e.target as Element | null)?.closest?.<HTMLElement>('[data-panel]')?.dataset.panel;
    if (p) editor.picked = p as Panel;
  }
  function pointAt(e: PointerEvent) {
    if (editor.panels.activateOn === 'hover' && e.buttons === 0) activate(e); // a drag stays with its panel
  }

  async function onKey(e: KeyboardEvent) {
    if (showExport || showTranscribe) return;
    const mod = e.ctrlKey || e.metaKey;
    if (mod && e.key.toLowerCase() === 'z') { e.preventDefault(); e.shiftKey ? app.redo() : app.undo(); return; }
    if (mod && e.key.toLowerCase() === 'y') { e.preventDefault(); app.redo(); return; }
    if (mod && (e.key.toLowerCase() === 'h' || e.key.toLowerCase() === 'f')) { e.preventDefault(); editor.findOpen = true; return; }
    if (mod && e.key.toLowerCase() === 'e') { e.preventDefault(); showExport = true; return; }
    if (mod && e.key.toLowerCase() === 's') { // never the browser's "save page"
      e.preventDefault();
      if (!e.repeat && await app.saveVersion()) editor.versionsTick++;
      return;
    }
    if (typing(e)) return;
    if (mod || e.altKey) return;
    const a = hotkey(e.key, editor.active, editor.fillerOpen, editor.panels.frameStep);
    if (!a) return;
    if (a.do !== 'escape') e.preventDefault();
    switch (a.do) {
      case 'play': player.toggle(); break;
      case 'pause': player.pause(); break;
      case 'seconds': player.nudge(a.by); break;
      case 'frames': timelineRef?.stepFrames(a.by); break;
      case 'match': fillersRef?.step(a.by); break;
      case 'removeFiller': if (!e.repeat) fillersRef?.removeCurrent(); break;
      case 'delete': transcriptRef?.deleteSelection(); break;
      case 'escape': window.getSelection()?.removeAllRanges(); editor.clearSelection(); editor.matchIndex = -1; break;
    }
  }
</script>

<svelte:window onkeydown={onKey} onpointerdowncapture={activate} onfocusin={activate} onpointerover={pointAt} />

<div class="editor">
  <header class="top">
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
        <button class="btn ghost" class:on={editor.fillerOpen} onclick={() => editor.togglePanel('fillers')}>
          <Icon name="scissors" />Fillers
        </button>
        <button class="btn ghost" class:on={editor.versionsOpen} onclick={() => editor.togglePanel('versions')}
          title="Save this version, or go back to another (Ctrl+S saves)">
          <Icon name="versions" /><span class="hide-sm">Versions</span>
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

  <main class="body" bind:clientWidth={bodyW}>
    {#if panelOpen}
      <PanelWindow title={editor.fillerOpen ? 'Filler words' : 'Versions'} width={cols.panel}
        onclose={() => { editor.fillerOpen = false; editor.versionsOpen = false; }}>
        {#if editor.fillerOpen}<FillerPanel bind:this={fillersRef} />{:else}<VersionsPanel />{/if}
      </PanelWindow>
      {#if docked}
        <Splitter dir="x" before label="Resize the panel" value={cols.panel} min={250} max={bodyW - cols.video - 340}
          onsize={(px) => editor.setLayout({ panelW: Math.max(250, Math.min(bodyW - cols.video - 340, px)) })}
          onreset={() => editor.setLayout({ panelW: LAYOUT_DEFAULT.panelW })} />
      {/if}
    {/if}
    <section class="text" data-panel="text" class:active={editor.active === 'text'}>
      {#if hasTranscript}
        <Transcript bind:this={transcriptRef} />
        <div class="zoom"><ZoomControl what="Text" value={editor.layout.text} hint="Alt+scroll"
          onzoom={(f) => editor.zoomText(f)} onreset={() => editor.setLayout({ text: 1 })} /></div>
      {:else}
        <div class="scroll"><TranscribePanel /></div>
      {/if}
    </section>
    {#if hasVideo}
      <Splitter dir="x" label="Resize the video" value={cols.video} min={250} max={videoMax(docked, bodyW)}
        onsize={(px) => editor.setLayout({ video: Math.max(250, Math.min(videoMax(docked, bodyW), px)) / Math.max(1, bodyW) })}
        onreset={() => editor.setLayout({ video: LAYOUT_DEFAULT.video })} />
      <section class="video" data-panel="video" class:active={editor.active === 'video'} style="width:{cols.video}px"><VideoView /></section>
    {/if}
  </main>

  <footer class="dock">
    <div class="top-edge">
      <Splitter dir="y" above label="Resize the timeline" value={-editor.dockHeight} min={-window.innerHeight * 0.6} max={-DOCK_MIN}
        onsize={(px) => editor.setDockHeight(-px)} onreset={() => editor.setDockHeight(DOCK_DEFAULT)} />
    </div>
    <div class="wave" data-panel="timeline" class:active={editor.active === 'timeline'}><Timeline bind:this={timelineRef} /></div>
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
  .top { grid-row: 1; display: flex; align-items: center; gap: 8px; padding: 0 12px 0 16px; border-bottom: 1px solid var(--line); min-width: 0; }
  .title { display: flex; align-items: baseline; gap: 10px; min-width: 0; }
  .name { font: 500 17px var(--font-read); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  .missing { font-size: 11px; color: var(--accent); }
  .grow { flex: 1; }
  .group { display: flex; align-items: center; gap: 2px; padding-left: 8px; margin-left: 4px; border-left: 1px solid var(--line); }
  .group:first-of-type { border-left: 0; }
  .btn.on { background: var(--hover); border-color: var(--line-strong); }

  .body { min-height: 0; min-width: 0; display: flex; }
  .text { position: relative; flex: 1; min-width: 0; min-height: 0; overflow: hidden; }
  .scroll { height: 100%; overflow-y: auto; }
  .zoom { position: absolute; right: 18px; bottom: 12px; z-index: 4; }
  .video { position: relative; flex: none; min-height: 0; padding: 12px; overflow: hidden; }

  .dock { position: relative; display: grid; grid-template-columns: minmax(0, 1fr); grid-template-rows: 1fr auto; min-height: 0; }
  .top-edge { position: absolute; left: 0; right: 0; top: 0; z-index: 5; }
  .wave { position: relative; min-height: 0; }

  .modal-bg { position: fixed; inset: 0; background: rgba(0,0,0,0.45); z-index: 40; display: grid; place-items: center; padding: 20px; }
  .modal { background: var(--bg); border: 1px solid var(--line-strong); border-radius: var(--r-lg); box-shadow: var(--shadow); max-height: 90vh; overflow: auto; }
  .modal :global(.panel) { padding: 28px 28px 24px; }

  @media (max-width: 1100px) {
    .hide-sm { display: none; }
  }
</style>
