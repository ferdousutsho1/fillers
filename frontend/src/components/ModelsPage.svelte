<script lang="ts">
  import { onMount } from 'svelte';
  import { api, waitJob } from '../lib/api';
  import { app } from '../lib/app.svelte';
  import type { JobStatus, ModelInfo } from '../lib/types';
  import Icon from './Icon.svelte';
  import ThemeToggle from './ThemeToggle.svelte';

  let models = $state<ModelInfo[]>([]);
  let jobs = $state<Record<string, JobStatus>>({});
  let loaded = $state(false);

  // Models whose download this page is already following.
  const following = new Set<string>();

  async function refresh() {
    try { models = await api.models(); } catch (e) { app.error(e); }
    loaded = true;
    // Pick up downloads started earlier (before a reload, or from another visit to this page).
    for (const m of models) if (m.job_id) void follow(m, m.job_id);
  }
  onMount(refresh);

  const missingRuntime = $derived(models.some((m) => !m.available));

  async function download(m: ModelInfo) {
    try {
      const { job_id } = await api.downloadModel(m.id);
      await follow(m, job_id);
    } catch (e) { app.error(e); }
  }

  async function follow(m: ModelInfo, jobId: string) {
    if (following.has(m.id)) return;
    following.add(m.id);
    try {
      const s = await waitJob(jobId, (st) => (jobs = { ...jobs, [m.id]: st }), 1000);
      if (s.state === 'done') app.toast(`${m.name} is ready`, 'success');
      else if (s.state === 'failed') app.toast(s.message, 'error', undefined, 9000);
    } catch (e) { app.error(e); }
    following.delete(m.id);
    const { [m.id]: _, ...rest } = jobs;
    jobs = rest;
    await refresh();
  }

  async function remove(m: ModelInfo) {
    if (!confirm(`Delete ${m.name} from this PC? (${m.size_gb} GB) You can download it again later.`)) return;
    await api.deleteModel(m.id).catch((e) => app.error(e));
    await refresh();
  }
</script>

<div class="page">
  <header>
    <button class="btn ghost" onclick={() => app.back()}><Icon name="back" />Back</button>
    <ThemeToggle />
  </header>
  <main>
    <h1>Local models</h1>
    <p class="lede">Transcribe offline on your GPU, free. ElevenLabs Scribe is still the most accurate with fillers and
      the only option with speaker labels.</p>

    {#if loaded && missingRuntime}
      <div class="notice">
        <p><strong>Local transcription isn't fully installed.</strong> Close Fillers, run this once from the app folder, then start it again:</p>
        <code class="mono">setup_local_models.bat</code>
        <p class="muted">About 4 GB of libraries (PyTorch with CUDA, CrisperWhisper, faster-whisper). Models download separately below.</p>
      </div>
    {/if}

    <ul class="list">
      {#each models as m (m.id)}
        {@const job = jobs[m.id]}
        <li>
          <div class="info">
            <div class="name">{m.name} <span class="size mono">{m.size_gb} GB</span>
              {#if m.keeps_fillers}<span class="tag">keeps fillers</span>{/if}</div>
            <p class="notes">{m.notes}</p>
            {#if job}
              <div class="bar"><div style="transform:scaleX({Math.max(0.03, job.progress)})"></div></div>
              <p class="notes">{job.message}</p>
            {/if}
          </div>
          <div class="act">
            {#if m.installed}
              <span class="ok">Installed</span>
              <button class="btn icon sm ghost" aria-label="Delete {m.name}" onclick={() => remove(m)}><Icon name="trash" size={14} /></button>
            {:else if job}
              <span class="muted small">Downloading…</span>
            {:else}
              <button class="btn" disabled={!m.available} onclick={() => download(m)}><Icon name="download" size={14} />Download</button>
            {/if}
          </div>
        </li>
      {/each}
    </ul>
  </main>
</div>

<style>
  .page { height: 100%; overflow: auto; }
  header { display: flex; justify-content: space-between; padding: 12px 20px; border-bottom: 1px solid var(--line); }
  main { max-width: 780px; margin: 0 auto; padding: 48px 28px 80px; }
  h1 { font: 400 44px/1.05 var(--font-read); letter-spacing: -0.02em; margin: 0 0 12px; }
  .lede { font: 400 18px/1.5 var(--font-read); color: var(--muted); margin: 0 0 30px; max-width: 34em; }
  .notice { border: 1px solid var(--accent); border-radius: var(--r-lg); padding: 16px 18px; margin-bottom: 24px; }
  .notice p { margin: 0 0 10px; }
  .notice p:last-child { margin: 10px 0 0; font-size: 12.5px; }
  code { display: inline-block; padding: 6px 10px; background: var(--raised); border-radius: var(--r-sm); font-size: 13px; }
  .list { list-style: none; padding: 0; margin: 0; border-top: 1px solid var(--line); }
  li { display: flex; gap: 20px; align-items: center; padding: 18px 0; border-bottom: 1px solid var(--line); }
  .info { flex: 1; min-width: 0; }
  .name { font: 500 19px var(--font-read); display: flex; gap: 10px; align-items: baseline; flex-wrap: wrap; }
  .size { font-size: 11px; color: var(--muted); }
  .tag { font: 500 11px var(--font-ui); color: var(--accent); }
  .notes { font-size: 12.5px; color: var(--muted); margin: 4px 0 0; }
  .act { display: flex; gap: 6px; align-items: center; flex: none; }
  .ok { font-size: 12px; font-weight: 600; }
  .small { font-size: 12px; }
  .bar { height: 2px; background: var(--line); margin-top: 10px; border-radius: 2px; overflow: hidden; max-width: 360px; }
  .bar div { height: 100%; width: 100%; background: var(--accent); transform-origin: left; transition: transform 600ms var(--ease); }
</style>
