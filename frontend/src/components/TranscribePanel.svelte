<script lang="ts">
  import { onMount } from 'svelte';
  import { api } from '../lib/api';
  import { app } from '../lib/app.svelte';
  import { money, scribeCost } from '../lib/batch';
  import { duration } from '../lib/format';
  import type { ModelInfo } from '../lib/types';
  import Icon from './Icon.svelte';

  let { onclose }: { onclose?: () => void } = $props();

  let models = $state<ModelInfo[]>([]);
  let engine = $state('elevenlabs');
  const hasTranscript = $derived(!!app.project?.transcript);
  const cost = $derived(money(scribeCost(app.project?.media.duration ?? 0)));

  onMount(async () => {
    models = (await api.models().catch(() => [])).filter((m) => m.installed && m.available);
  });

  async function go() {
    onclose?.();
    if (engine === 'elevenlabs') await app.transcribe('elevenlabs');
    else await app.transcribe(models.find((m) => m.id === engine)!.engine, engine);
  }
</script>

<div class="panel">
  <h2>{hasTranscript ? 'Transcribe again' : 'Transcribe this recording'}</h2>
  <p class="muted">{app.project?.name} · {duration(app.project?.media.duration ?? 0)}</p>

  <div class="engines">
    <label class="engine" class:on={engine === 'elevenlabs'}>
      <input type="radio" bind:group={engine} value="elevenlabs" />
      <span class="ename">ElevenLabs Scribe v3</span>
      <span class="edesc">Best filler accuracy, speaker labels, sound tags. ≈ {cost} for this file.</span>
      {#if !app.config?.has_api_key}
        <span class="warn">No API key yet — <button class="link" onclick={() => app.go('settings')}>add it in Settings</button></span>
      {/if}
    </label>
    {#each models as m (m.id)}
      <label class="engine" class:on={engine === m.id}>
        <input type="radio" bind:group={engine} value={m.id} />
        <span class="ename">{m.name} <span class="tag">local</span>{#if !m.commercial} <span class="tag">non-commercial use only</span>{/if}</span>
        <span class="edesc">{m.notes} {m.keeps_fillers ? '' : 'Tends to drop fillers.'} No speaker labels.</span>
      </label>
    {/each}
    <button class="more" onclick={() => app.go('models')}><Icon name="chip" size={14} />Manage local models</button>
  </div>

  {#if hasTranscript}<p class="keep">Your current transcript and edits are kept. Switch between them any time in Versions.</p>{/if}
  <div class="actions">
    {#if onclose}<button class="btn ghost" onclick={onclose}>Cancel</button>{/if}
    <button class="btn accent" onclick={go} disabled={!!app.job || (engine === 'elevenlabs' && !app.config?.has_api_key)}>
      <Icon name="mic" />Transcribe
    </button>
  </div>
</div>

<style>
  .panel { max-width: 520px; margin: 0 auto; padding: 12vh 24px 40px; }
  h2 { font: 400 38px/1.1 var(--font-read); letter-spacing: -0.02em; margin: 10px 0 6px; }
  .engines { display: grid; gap: 8px; margin: 28px 0 22px; }
  .engine {
    display: grid; grid-template-columns: 22px 1fr; column-gap: 8px; row-gap: 3px; cursor: pointer;
    padding: 14px 16px; border: 1px solid var(--line-strong); border-radius: var(--r-lg);
    transition: border-color 120ms, background 120ms;
  }
  .engine:hover { background: var(--surface); }
  .engine.on { border-color: var(--text); }
  .engine input { grid-row: span 3; margin-top: 3px; accent-color: var(--accent); }
  .ename { font-weight: 600; }
  .edesc { font-size: 12.5px; color: var(--muted); }
  .warn { font-size: 12px; color: var(--accent); }
  .tag { font: 500 10px var(--font-mono); padding: 1px 5px; border: 1px solid var(--line-strong); border-radius: 4px; color: var(--muted); margin-left: 4px; }
  .link { border: 0; background: none; color: inherit; text-decoration: underline; padding: 0; }
  .more { justify-self: start; border: 0; background: none; color: var(--muted); font-size: 12px; display: flex; gap: 6px; align-items: center; padding: 4px 2px; }
  .more:hover { color: var(--text); }
  .keep { font-size: 12.5px; color: var(--muted); margin: 0 0 16px; }
  .actions { display: flex; gap: 8px; justify-content: flex-end; }
</style>
