<script lang="ts">
  import { api } from '../lib/api';
  import { app } from '../lib/app.svelte';
  import { timecode } from '../lib/format';
  import { onDestroy } from 'svelte';
  import type { ExportRequest } from '../lib/types';
  import Icon from './Icon.svelte';

  let { onclose }: { onclose: () => void } = $props();

  const p = app.project!;
  const cfg = app.config;
  const hasTranscript = !!p.transcript;
  const folder = p.media.path.replace(/[\\/][^\\/]*$/, '');

  let req = $state<ExportRequest>({
    video: p.media.has_video,
    wav: !p.media.has_video,
    fcpxml: false,
    fcpxml_mode: 'snapped',
    srt: hasTranscript,
    srt_timing: 'wav',
    txt: false,
    fps: p.media.fps ?? cfg?.default_fps ?? 25,
    out_dir: folder,
    words_per_caption: cfg?.words_per_caption ?? 6,
    max_chars: cfg?.max_chars_per_line ?? 42,
    speaker_names: false,
  });
  let running = $state(false);
  let closed = false; // a video keeps rendering when the dialog is closed
  onDestroy(() => (closed = true));
  let done = $state<{ files: string[]; out_dir: string } | null>(null);

  const nothing = $derived(!req.video && !req.wav && !req.fcpxml && !req.srt && !req.txt);

  async function pickFolder() {
    const r = await api.pickFolder().catch(() => null);
    if (r?.path) req.out_dir = r.path;
  }

  async function run() {
    running = true;
    const exact = req.wav || req.video; // the audio and video files keep the exact, unsnapped timing
    const body = { ...req, srt_timing: exact || !req.fcpxml ? req.srt_timing : 'timeline' } as ExportRequest;
    const r = await app.exportFiles(body);
    running = false;
    if (!r) return;
    if (closed) {
      app.toast(`Exported ${r.files.map(name).join(', ')}`, 'success',
        { label: 'Open folder', run: () => api.openFolder(r.out_dir) }, 15000);
    } else done = r;
  }

  const name = (f: string) => f.split(/[\\/]/).pop();

  function onKey(e: KeyboardEvent) {
    if (e.key === 'Escape') { e.stopPropagation(); onclose(); }
  }
</script>

<svelte:window onkeydown={onKey} />
<div class="bg" role="presentation" onclick={(e) => { if (e.target === e.currentTarget) onclose(); }}>
  <div class="dlg" role="dialog" aria-label="Export">
    <div class="head">
      <div>
        <h2>Export</h2>
        <p class="muted mono small">Edited length {timecode(app.editedSamples / app.sampleRate)} · original {timecode(p.media.duration)}</p>
      </div>
      <button class="btn icon ghost" onclick={onclose} aria-label="Close"><Icon name="close" /></button>
    </div>

    {#if done}
      <div class="done">
        <p>Exported {done.files.length} file{done.files.length === 1 ? '' : 's'}:</p>
        <ul>{#each done.files as f}<li class="mono">{name(f)}</li>{/each}</ul>
        <div class="row">
          <button class="btn" onclick={() => api.openFolder(done!.out_dir)}><Icon name="folder" />Open folder</button>
          <button class="btn primary" onclick={onclose}>Done</button>
        </div>
      </div>
    {:else}
      <div class="opts">
        {#if p.media.has_video}
          <label class="opt" class:on={req.video}>
            <input type="checkbox" bind:checked={req.video} />
            <span class="t">Cut video <span class="ext mono">.mp4</span></span>
            <span class="d">The finished video with every cut made, picture and sound together. High quality, same size and frame rate as the source.</span>
          </label>
        {/if}
        <label class="opt" class:on={req.wav}>
          <input type="checkbox" bind:checked={req.wav} />
          <span class="t">Cut audio <span class="ext mono">.wav</span></span>
          <span class="d">Sample-accurate, exactly what you hear here. Same quality as the source. The precise way into Resolve.</span>
        </label>

        <label class="opt" class:on={req.fcpxml}>
          <input type="checkbox" bind:checked={req.fcpxml} />
          <span class="t">Resolve timeline <span class="ext mono">.fcpxml</span></span>
          <span class="d">Cuts as editable clips on your original file. Resolve snaps cuts to frames, so this timeline is frame-accurate.
            File → Import → Timeline.</span>
          {#if req.fcpxml}
            <span class="sub">
              <span>Frame rate</span>
              <input class="field mono fps" type="number" step="0.001" min="1" bind:value={req.fps} />
              {#if cfg?.precise_fcpxml_supported}
                <select class="field" bind:value={req.fcpxml_mode}><option value="snapped">Frame-snapped</option><option value="precise">Precise</option></select>
              {/if}
            </span>
          {/if}
        </label>

        <label class="opt" class:on={req.srt} class:off={!hasTranscript}>
          <input type="checkbox" bind:checked={req.srt} disabled={!hasTranscript} />
          <span class="t">Subtitles <span class="ext mono">.srt</span></span>
          <span class="d">From the corrected transcript, timed to the edit. Drop onto Resolve's subtitle track.</span>
          {#if req.srt}
            <span class="sub">
              <span>Words per caption</span>
              <input class="field mono n" type="number" min="1" max="30" bind:value={req.words_per_caption} />
              <span>Max chars/line</span>
              <input class="field mono n" type="number" min="10" max="80" bind:value={req.max_chars} />
              <label class="inline"><input type="checkbox" bind:checked={req.speaker_names} /> Speaker names</label>
              {#if (req.wav || req.video) && req.fcpxml}
                <span>Timed to</span>
                <select class="field" bind:value={req.srt_timing}><option value="wav">{req.video ? 'Cut video' : 'Cut audio'}</option><option value="timeline">Timeline</option></select>
              {/if}
            </span>
          {/if}
        </label>

        <label class="opt" class:on={req.txt} class:off={!hasTranscript}>
          <input type="checkbox" bind:checked={req.txt} disabled={!hasTranscript} />
          <span class="t">Transcript <span class="ext mono">.txt</span></span>
          <span class="d">Plain text with speaker names, deleted words left out.</span>
        </label>
      </div>

      <div class="out">
        <label class="lbl" for="outdir">Save to</label>
        <div class="row">
          <input id="outdir" class="field mono" bind:value={req.out_dir} />
          <button class="btn" onclick={pickFolder}><Icon name="folder" />Browse</button>
        </div>
      </div>

      <div class="row end">
        <button class="btn ghost" onclick={onclose}>{running ? 'Close, keep exporting' : 'Cancel'}</button>
        <button class="btn accent" onclick={run} disabled={running || nothing || (req.video && !!app.job)}>
          <Icon name="export" />{running ? (app.job ? `Exporting… ${Math.round(app.job.progress * 100)}%` : 'Exporting…') : 'Export'}
        </button>
      </div>
    {/if}
  </div>
</div>

<style>
  .bg { position: fixed; inset: 0; background: rgba(0, 0, 0, 0.45); z-index: 40; display: grid; place-items: center; padding: 20px; }
  .dlg {
    width: min(620px, 100%); max-height: 92vh; overflow: auto; background: var(--bg);
    border: 1px solid var(--line-strong); border-radius: var(--r-lg); box-shadow: var(--shadow); padding: 24px 26px;
    animation: pop 220ms var(--ease);
  }
  @keyframes pop { from { opacity: 0; transform: scale(0.98) translateY(6px); } }
  .head { display: flex; justify-content: space-between; align-items: flex-start; }
  h2 { font: 400 30px/1.1 var(--font-read); margin: 8px 0 4px; letter-spacing: -0.015em; }
  .small { font-size: 11px; margin: 0; }
  .opts { display: grid; gap: 8px; margin: 20px 0; }
  .opt {
    display: grid; grid-template-columns: 22px 1fr; column-gap: 8px; row-gap: 3px; padding: 12px 14px;
    border: 1px solid var(--line-strong); border-radius: var(--r-md); cursor: pointer;
  }
  .opt.on { border-color: var(--text); }
  .opt.off { opacity: 0.45; }
  .opt > input { margin-top: 3px; accent-color: var(--accent); grid-row: span 3; align-self: start; }
  .t { font-weight: 600; }
  .ext { font-size: 11px; color: var(--muted); font-weight: 400; }
  .d { font-size: 12.5px; color: var(--muted); }
  .sub { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; margin-top: 8px; font-size: 12px; color: var(--muted); }
  .sub .field { height: 28px; width: auto; }
  .fps { width: 90px !important; }
  .n { width: 64px !important; }
  .inline { display: flex; gap: 6px; align-items: center; }
  .inline input { accent-color: var(--accent); }
  .out { margin-bottom: 18px; }
  .row { display: flex; gap: 8px; align-items: center; }
  .row .field { flex: 1; font-size: 12px; }
  .end { justify-content: flex-end; }
  .done { margin-top: 18px; }
  .done ul { padding-left: 18px; font-size: 12px; margin: 8px 0 18px; }
  .done li { margin: 4px 0; }
</style>
