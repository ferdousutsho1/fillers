<script lang="ts">
  /** "Transcribe All Projects" and, beside it, its settings: the model, which projects, and the price. */
  import { api } from '../lib/api';
  import { app } from '../lib/app.svelte';
  import { batchPlan, money, scribeCost } from '../lib/batch';
  import { duration } from '../lib/format';
  import type { ModelInfo } from '../lib/types';
  import Icon from './Icon.svelte';

  const KEY = 'fillers-transcribe-all';
  let models = $state<ModelInfo[]>([]);
  let loaded = $state(false);
  let engine = $state(localStorage.getItem(KEY) ?? '');
  let picked = $state<Record<string, boolean>>({}); // ticked or unticked by hand
  let open = $state(false);
  let el = $state<HTMLElement | null>(null);

  async function load() {
    try { models = (await api.models()).filter((m) => m.installed && m.available); loaded = true; } catch (e) { app.error(e); }
  }
  $effect(() => { void app.screen; void load(); }); // models come and go on the Models page

  const cloud = $derived(engine === 'elevenlabs');
  const ready = $derived(cloud ? !!app.config?.has_api_key : models.some((m) => m.id === engine));
  const plan = $derived(batchPlan(app.tabs, picked, app.isBusy));
  const done = $derived(app.tabs.filter((t) => t.transcribed && !t.missing && !app.isBusy(t.id)));
  const again = $derived(done.filter((t) => picked[t.id]).length);
  const working = $derived(Object.values(app.jobs).some((j) => j.kind === 'transcribe' && j.state === 'running'));
  const price = $derived(cloud && plan.run.length ? money(plan.cost) : '');
  const count = $derived(`${plan.run.length} project${plan.run.length === 1 ? '' : 's'}`);

  function choose(id: string) {
    engine = id;
    localStorage.setItem(KEY, id);
  }

  function start() {
    open = false;
    const ids = plan.run.map((t) => t.id);
    picked = {};
    if (cloud) void app.transcribeAll(ids, 'elevenlabs');
    else void app.transcribeAll(ids, models.find((m) => m.id === engine)!.engine, engine);
  }

  /** Runs right away once a model is chosen and there's something to do; otherwise shows what's needed. */
  function main() {
    if (!app.batch && ready && plan.run.length) start();
    else open = !open;
  }

  const hint = $derived(app.batch ? 'Show progress'
    : !ready ? 'Choose a model first'
    : plan.run.length ? `Transcribe ${count}${price ? ` for about ${price}` : ''}${done.length > again ? `. ${done.length - again} already transcribed, skipped.` : ''}`
    : 'Every open project is transcribed. Choose which to transcribe again.');
</script>

<svelte:window
  onpointerdown={(e) => { if (open && !el?.contains(e.target as Node)) open = false; }}
  onkeydown={(e) => { if (e.key === 'Escape') open = false; }} />

<div class="ta" bind:this={el}>
  <div class="split">
    <button class="go" onclick={main} title={hint}>
      {#if app.batch}<span class="spin"></span>Transcribing {Math.min(app.batch.done + 1, app.batch.total)} of {app.batch.total}
      {:else}<Icon name="mic" size={14} />Transcribe All Projects{#if ready && price}<span class="price mono">{price}</span>{/if}{/if}
    </button>
    <button class="gear" class:on={open} onclick={() => (open = !open)} aria-expanded={open}
      aria-label="Transcribe All settings" title="Model, projects and price"><Icon name="settings" size={14} /></button>
  </div>

  {#if open}
    <div class="pop" role="dialog" aria-label="Transcribe All settings">
      <h2 class="label">Model</h2>
      <div class="models">
        <label class:on={cloud}>
          <input type="radio" name="ta-model" checked={cloud} onchange={() => choose('elevenlabs')} />
          <span>ElevenLabs Scribe v3<small>Paid, $0.20 per hour of audio. Files upload at the same time.</small></span>
        </label>
        {#each models as m (m.id)}
          <label class:on={engine === m.id}>
            <input type="radio" name="ta-model" checked={engine === m.id} onchange={() => choose(m.id)} />
            <span>{m.name}<small>Free, on this PC. One project at a time.{m.commercial ? '' : ' Non-commercial use only.'}</small></span>
          </label>
        {/each}
      </div>
      {#if cloud && app.config && !app.config.has_api_key}
        <p class="warn">No API key yet. <button class="link" onclick={() => { open = false; app.go('settings'); }}>Add it in Settings</button></p>
      {:else if loaded && !models.length}
        <p class="note">No local model yet. <button class="link" onclick={() => { open = false; app.go('models'); }}>Get one</button></p>
      {/if}

      <div class="ph">
        <h2 class="label">Projects</h2>
        {#if done.length}
          <label class="all"><input type="checkbox" checked={again === done.length} indeterminate={again > 0 && again < done.length}
            onchange={(e) => { const on = e.currentTarget.checked; picked = { ...picked, ...Object.fromEntries(done.map((t) => [t.id, on])) }; }} />
            Re-transcribe finished ones</label>
        {/if}
      </div>
      <ul>
        {#each app.tabs as t (t.id)}
          {@const job = app.isBusy(t.id) ? app.jobs[t.id] : null}
          <li>
            <label class:off={t.missing || job}>
              <input type="checkbox" disabled={t.missing || !!job} checked={plan.run.some((r) => r.id === t.id)}
                onchange={(e) => (picked = { ...picked, [t.id]: e.currentTarget.checked })} />
              <span class="n">{t.name}<small>
                {#if job}{job.message || 'Working…'} {Math.round(job.progress * 100)}%
                {:else if t.missing}Media file missing
                {:else}{duration(t.duration)}{t.transcribed ? (picked[t.id] ? ' · transcribe again' : ' · already transcribed') : ''}{/if}
              </small></span>
              {#if cloud && !t.missing && !job}<span class="mono cost">{money(scribeCost(t.duration))}</span>{/if}
            </label>
          </li>
        {/each}
      </ul>
      {#if again}<p class="note">Current transcripts and edits are kept in each project's Versions.</p>{/if}

      <div class="total">
        <span>{count} · {duration(plan.seconds)}</span>
        <strong class="mono">{cloud ? money(plan.cost) : engine ? 'Free' : ''}</strong>
      </div>
      <div class="acts">
        {#if working}<button class="btn" onclick={() => app.stopAll()}>Stop all</button>{/if}
        <button class="btn accent" onclick={start} disabled={!ready || !plan.run.length || !!app.batch}>
          <Icon name="mic" size={14} />Transcribe {count}
        </button>
      </div>
    </div>
  {/if}
</div>

<style>
  .ta { position: relative; flex: none; display: flex; align-items: center; }
  .split { display: flex; height: 28px; border: 1px solid var(--line-strong); border-radius: var(--r-md); overflow: hidden; }
  .split button { border: 0; background: none; font-size: 12.5px; font-weight: 500; }
  .split button:hover, .gear.on { background: var(--hover); }
  .split button:focus-visible { outline-offset: -2px; }
  .go { display: flex; align-items: center; gap: 7px; padding: 0 11px; white-space: nowrap; }
  .gear { width: 30px; display: grid; place-items: center; padding: 0; border-left: 1px solid var(--line-strong) !important; }
  .price { font-size: 11.5px; color: var(--accent); }
  .spin { width: 11px; height: 11px; border-radius: 50%; border: 1.5px solid var(--line-strong); border-top-color: var(--accent); animation: spin 0.8s linear infinite; }
  @keyframes spin { to { transform: rotate(360deg); } }

  .pop {
    position: absolute; top: calc(100% + 2px); right: 0; width: 370px; max-height: calc(100vh - 70px); overflow-y: auto; padding: 14px;
    background: var(--raised); border: 1px solid var(--line-strong); border-radius: var(--r-lg); box-shadow: var(--shadow);
  }
  small { display: block; font-size: 11.5px; font-weight: 400; color: var(--muted); }
  input { accent-color: var(--accent); width: 15px; height: 15px; margin: 2px 0 0; flex: none; }
  .models { display: grid; gap: 2px; margin: 8px 0; }
  .models label { display: flex; gap: 10px; padding: 7px 10px; border: 1px solid transparent; border-radius: var(--r-md); font-weight: 500; font-size: 13px; cursor: pointer; }
  .models label:hover { background: var(--hover); }
  .models label.on { border-color: var(--line-strong); background: var(--hover); }
  .ph { display: flex; justify-content: space-between; align-items: center; margin-top: 14px; padding-top: 12px; border-top: 1px solid var(--line); }
  .all { display: flex; gap: 7px; font-size: 12px; color: var(--muted); cursor: pointer; }
  .all input { width: 13px; height: 13px; }
  ul { list-style: none; margin: 6px 0 0; padding: 0; max-height: 240px; overflow-y: auto; }
  li label { display: flex; gap: 10px; padding: 6px 10px; border-radius: var(--r-md); font-size: 13px; cursor: pointer; }
  li label:hover { background: var(--hover); }
  li label.off { cursor: default; }
  .n { flex: 1; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .n small { overflow: hidden; text-overflow: ellipsis; }
  .cost { font-size: 11.5px; color: var(--muted); }
  .total { display: flex; justify-content: space-between; align-items: baseline; margin-top: 10px; padding: 12px 10px; border-top: 1px solid var(--line); font-size: 13px; }
  .total strong { font-size: 15px; font-weight: 500; }
  .acts { display: flex; gap: 8px; }
  .acts .btn { flex: 1; justify-content: center; }
  .note, .warn { font-size: 12px; color: var(--muted); margin: 6px 10px 0; }
  .warn { color: var(--accent); }
  .link { border: 0; background: none; color: inherit; text-decoration: underline; padding: 0; }
</style>
