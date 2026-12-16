<script lang="ts">
  import { app } from '../lib/app.svelte';
  import { timecode } from '../lib/format';
  import { player } from '../lib/playback/player.svelte';
  import { editedPosition } from '../lib/playback/schedule';
  import Icon from './Icon.svelte';

  const sr = $derived(app.sampleRate);
  const editedNow = $derived(editedPosition(app.keepRanges, player.sample) / sr);
  const editedTotal = $derived(app.editedSamples / sr);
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
    <span class="kbd">J</span><span class="kbd">L</span> ±5 s
    <span class="kbd">Del</span> cut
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
  .keys .kbd + .kbd { margin-left: -2px; }
  @media (max-width: 1100px) { .keys { display: none; } }
  @media (max-width: 700px) { .src { display: none; } }
</style>
