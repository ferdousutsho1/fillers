<script lang="ts">
  import { app } from '../lib/app.svelte';
  import { timecode } from '../lib/format';
  import { editor } from '../lib/editor.svelte';
  import { holdStep, STEP_MAX } from '../lib/panels';
  import { player } from '../lib/playback/player.svelte';
  import Icon from './Icon.svelte';

  const sr = $derived(app.sampleRate);
  const editedNow = $derived(app.timeMap.nearestEdited(player.sample) / sr);
  const editedTotal = $derived(app.editedSamples / sr);
  const step = $derived(editor.panels.frameStep);
  const setStep = (e: Event) => editor.setPanels({ frameStep: holdStep((e.currentTarget as HTMLInputElement).valueAsNumber) });
  // Done with the setting: hand the arrow keys back to the waveform.
  const release = (e: Event) => (e.currentTarget as HTMLElement).blur();
  const removed = $derived((app.totalSamples - app.editedSamples) / sr);
</script>

<div class="transport">
  <button class="play" onclick={() => player.toggle()} aria-label={player.playing ? 'Pause' : 'Play'}
    title="Play / pause (Space)">
    <Icon name={player.playing ? 'pause' : 'play'} size={18} />
  </button>
  <div class="clock mono">
    <span class="now">{timecode(editedNow)}</span>
    <span class="sep">/</span>
    <span class="total">{timecode(editedTotal)}</span>
  </div>
  <div class="src mono" title="Position in the original recording">
    source {timecode(player.sample / sr)}
  </div>
  <div class="spacer"></div>
  {#if removed > 0.05}
    <div class="saved mono" title="Total length removed by cuts">−{timecode(removed, 1)} cut</div>
  {/if}
  <div class="keys">
    <span class="kbd">Space</span> play
    {#if editor.active !== 'side'}
      <span class="kbd">J</span><span class="kbd">L</span> ±5 s
      {#if editor.active !== 'timeline'}<span class="kbd">←</span><span class="kbd">→</span> ±1 s{/if}
      {#if editor.active !== 'video'}<span class="kbd">Del</span> cut{/if}
    {:else if editor.fillerOpen}
      <span class="kbd">↑</span><span class="kbd">↓</span> match
      <span class="kbd">Del</span> remove
    {/if}
  </div>
  <div class="step" class:lit={editor.active === 'timeline'} role="group" aria-label="Arrow key step" data-panel="timeline"
    title="How far ← and → move the playhead while the waveform is active">
    <span class="kbd">←</span><span class="kbd">→</span>
    <input type="range" min="1" max={STEP_MAX} value={step} oninput={setStep} onpointerup={release} aria-label="Frames per arrow key press" />
    <input class="n mono" type="number" min="1" max={STEP_MAX} value={step} onchange={(e) => { setStep(e); e.currentTarget.value = String(step); }}
      onkeydown={(e) => { if (e.key === 'Enter' || e.key === 'Escape') { e.stopPropagation(); e.currentTarget.blur(); } }} aria-label="Frames per arrow key press" />
    <span>{step === 1 ? 'frame' : 'frames'}</span>
  </div>
</div>

<style>
  .transport {
    display: flex; align-items: center; gap: 16px; height: 48px; padding: 0 18px;
    border-top: 1px solid var(--line);
  }
  .play {
    width: 34px; height: 34px; border-radius: 50%; border: 0; display: grid; place-items: center;
    background: var(--text); color: var(--bg); transition: background 120ms, transform 120ms;
  }
  .play:hover { background: var(--accent); color: var(--accent-ink); }
  .play:active { transform: scale(0.94); }
  .clock { font-size: 15px; display: flex; gap: 6px; align-items: baseline; }
  .sep, .total { color: var(--muted); }
  .src { font-size: 11px; color: var(--faint); }
  .spacer { flex: 1; }
  .saved { font-size: 11px; color: var(--accent); }
  .keys { display: flex; gap: 5px; align-items: center; font-size: 11px; color: var(--muted); }
  .step { position: relative; display: flex; gap: 5px; align-items: center; font-size: 11px; color: var(--muted); padding-left: 16px; border-left: 1px solid var(--line); height: 24px; opacity: 0.65; transition: opacity 160ms; }
  .step.lit, .step:hover, .step:focus-within { opacity: 1; }
  .step::after { content: none; }
  .step .kbd + .kbd { margin-left: -2px; }
  .step input[type='range'] { width: 84px; height: 14px; margin: 0 2px; accent-color: var(--accent); cursor: pointer; }
  .step .n { width: 34px; height: 22px; padding: 0 2px; text-align: center; font-size: 11px; color: var(--text); background: var(--raised); border: 1px solid var(--line-strong); border-radius: var(--r-sm); appearance: textfield; }
  .step .n::-webkit-inner-spin-button { display: none; }
  .step span:last-child { width: 36px; }
  .keys .kbd + .kbd { margin-left: -2px; }
  @media (max-width: 1100px) { .keys { display: none; } }
  @media (max-width: 700px) { .src { display: none; } }
</style>
