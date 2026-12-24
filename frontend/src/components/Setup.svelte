<script lang="ts">
  /** The questions asked once, the first time Fillers opens. Every one can be skipped and changed later. */
  import { api } from '../lib/api';
  import { app } from '../lib/app.svelte';
  import Icon from './Icon.svelte';
  import OfflineModels from './OfflineModels.svelte';

  let step = $state<'work' | 'transcribe'>('work');
  let paid = $state<boolean | null>(app.config?.paid_work ? true : null);
  let key = $state('');
  let offline = $state(false);
  let saving = $state(false);

  async function save(patch: Record<string, unknown>): Promise<boolean> {
    saving = true;
    try { app.config = await api.saveConfig(patch as never); return true; }
    catch (e) { app.error(e); return false; }
    finally { saving = false; }
  }

  async function next() {
    if (await save({ paid_work: paid === true })) step = 'transcribe';
  }
  const finish = () => save({ setup_done: true, ...(key.trim() ? { elevenlabs_api_key: key.trim() } : {}) });
</script>

<div class="page">
  <main>
    {#if step === 'work'}
      <h1>What will you use Fillers for?</h1>
      <p class="lede">Some transcription models can't be used for paid work. Fillers will only offer the ones you can use.</p>
      <div class="choices">
        <label class:on={paid === false}>
          <input type="radio" name="work" checked={paid === false} onchange={() => (paid = false)} />
          <span><strong>Personal projects, learning or research</strong><small>Every model is available. The non-commercial ones are labelled.</small></span>
        </label>
        <label class:on={paid === true}>
          <input type="radio" name="work" checked={paid === true} onchange={() => (paid = true)} />
          <span><strong>Paid or business work, even some of the time</strong><small>Leaves out CrisperWhisper and sharper word timing. Cuts will be a little less exact.</small></span>
        </label>
      </div>
      <div class="foot">
        <button class="btn ghost" onclick={finish} disabled={saving}>Skip setup</button>
        <button class="btn accent" onclick={next} disabled={paid === null || saving}>Continue</button>
      </div>
    {:else}
      <h1>How should Fillers transcribe?</h1>
      <p class="lede">Use either one, or both. You can also decide later.</p>

      <section>
        <h2>Online, with ElevenLabs</h2>
        <p class="muted">The most accurate with fillers, and it labels speakers. It needs your own ElevenLabs account and costs about $0.20 per hour of audio.</p>
        {#if app.config?.has_api_key}
          <p><strong>Your API key is saved.</strong></p>
        {:else}
          <label class="lbl" for="setup-key">API key</label>
          <input id="setup-key" class="field mono" type="password" autocomplete="off" placeholder="Paste your API key" bind:value={key} />
          <p class="hint">Stored only on this PC and sent only to ElevenLabs.</p>
        {/if}
      </section>

      <section>
        <h2>Offline, on this PC</h2>
        <p class="muted">Free, and recordings never leave your PC. Models are large, and need an NVIDIA graphics card to be quick.</p>
        {#if offline}<OfflineModels />
        {:else}<button class="btn" onclick={() => (offline = true)}><Icon name="chip" size={14} />Show offline models</button>{/if}
      </section>

      <div class="foot">
        <button class="btn ghost" onclick={() => (step = 'work')}>Back</button>
        <button class="btn accent" onclick={finish} disabled={saving}>Start using Fillers</button>
      </div>
      <p class="hint end">Downloads carry on in the background. Everything here is also in Settings and Models.</p>
    {/if}
  </main>
</div>

<style>
  .page { height: 100%; overflow: auto; }
  main { max-width: 780px; margin: 0 auto; padding: max(48px, 11vh) 28px 48px; }
  h1 { font: 400 clamp(34px, 4.6vw, 48px)/1.06 var(--font-read); letter-spacing: -0.02em; margin: 0 0 12px; text-wrap: balance; }
  .lede { font: 400 18px/1.5 var(--font-read); color: var(--muted); margin: 0 0 30px; max-width: 34em; }
  .choices { display: grid; gap: 10px; }
  .choices label { display: flex; gap: 14px; padding: 18px; border: 1px solid var(--line-strong); border-radius: var(--r-lg); cursor: pointer; transition: border-color 120ms, background 120ms; }
  .choices label:hover { background: var(--surface); }
  .choices label.on { border-color: var(--text); }
  .choices input { accent-color: var(--accent); margin-top: 3px; }
  .choices strong { font-weight: 600; }
  small { display: block; font-size: 13px; color: var(--muted); margin-top: 3px; }
  section { border-top: 1px solid var(--line); padding: 24px 0; }
  h2 { font: 600 16px var(--font-ui); margin: 0 0 4px; }
  section > .muted { margin: 0 0 16px; max-width: 56ch; }
  .field { max-width: 460px; }
  .hint { font-size: 12.5px; color: var(--muted); margin: 6px 0 0; }
  .foot { display: flex; justify-content: flex-end; gap: 8px; margin-top: 24px; }
  .end { text-align: right; }
</style>
