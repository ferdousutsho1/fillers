<script lang="ts">
  import { onDestroy } from 'svelte';
  import { api } from '../lib/api';
  import { app } from '../lib/app.svelte';
  import { player } from '../lib/playback/player.svelte';

  let video = $state<HTMLVideoElement | null>(null);
  const sr = $derived(app.sampleRate);

  // The muted picture follows the audio clock: jump on cuts and seeks, nudge the rate on small drift.
  const off = player.onTick((sample) => {
    const v = video;
    if (!v || v.readyState < 2) return;
    const target = sample / sr;
    const drift = v.currentTime - target;
    if (Math.abs(drift) > 0.25) v.currentTime = target;
    else if (player.playing) v.playbackRate = Math.abs(drift) > 0.04 ? (drift > 0 ? 0.97 : 1.03) : 1;
  });

  $effect(() => {
    const v = video;
    if (!v) return;
    if (player.playing) v.play().catch(() => {});
    else {
      v.pause();
      v.currentTime = player.sample / sr;
    }
  });

  onDestroy(() => { off(); });
</script>

{#if app.project}
  <div class="video">
    <!-- svelte-ignore a11y_media_has_caption -->
    <video bind:this={video} src={api.mediaUrl(app.project.id)} muted playsinline preload="auto"></video>
  </div>
{/if}

<style>
  .video {
    background: #000; border-radius: var(--r-lg); overflow: hidden; aspect-ratio: 16 / 9;
    border: 1px solid var(--line);
  }
  video { width: 100%; height: 100%; object-fit: contain; display: block; }
</style>
