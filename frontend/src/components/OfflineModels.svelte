<script lang="ts">
  /** The offline folder and the models in it. Shown on the Models page and at first start. */
  import { onMount } from 'svelte';
  import { offline } from '../lib/offline.svelte';
  import type { LocalModel } from '../lib/types';
  import Icon from './Icon.svelte';

  onMount(() => offline.refresh());

  const info = $derived(offline.info);
  const shown = $derived(info?.models.filter((m) => m.allowed) ?? []);
  const hidden = $derived((info?.models.length ?? 0) - shown.length);
  const working = $derived(!!offline.moving || Object.keys(offline.jobs).length > 0);
  const size = (gb: number) => (gb < 0.1 ? 'under 0.1 GB' : `${gb.toFixed(1)} GB`);

  function escape(e: KeyboardEvent) {
    if (e.key === 'Escape') { offline.asking = null; offline.moveTo = null; }
  }
</script>

<svelte:window onkeydown={escape} />

{#if info}
  <section class="place" aria-label="Folder for models">
    <div class="where">
      <h2 class="label">Folder for models</h2>
      <p class="path mono" title={info.root}>{info.root}</p>
      <p class="note">
        {#if info.free_gb === null}<strong>This drive isn't connected.</strong> Connect it, or choose another folder.
        {:else}{size(info.free_gb)} free. {#if info.hard_drive !== true}Choose a folder on an SSD if you can. Models load much faster from it than from a hard drive.{/if}{/if}
      </p>
    </div>
    <div class="buttons">
      <button class="btn" onclick={() => offline.chooseFolder()} disabled={working}><Icon name="folder" size={14} />Change folder</button>
      <button class="btn" onclick={() => offline.find()} disabled={working || offline.finding}>
        <Icon name="search" size={14} />{offline.finding ? 'Looking…' : 'Find models I already have'}</button>
    </div>
    {#if offline.moving}
      <div class="wide">
        <div class="bar"><div style="transform:scaleX({Math.max(0.02, offline.moving.progress)})"></div></div>
        <p class="note">{offline.moving.message || 'Moving…'}</p>
      </div>
    {/if}
  </section>

  {#if info.hard_drive && info.free_gb !== null}
    <p class="warn"><strong>This folder is on a hard drive.</strong> Models will take much longer to load. If you have an SSD with room, choose a folder there.</p>
  {/if}
  {#if !info.gpu}
    <p class="warn"><strong>No NVIDIA graphics card found.</strong> Offline transcription will run on the processor and be very slow. ElevenLabs suits this PC better.</p>
  {/if}
  {#if info.restart}
    <p class="warn">Some old files are still in use. They'll be removed the next time you open Fillers.</p>
  {/if}
  {#if !info.can_install && shown.some((m) => !m.available)}
    <p class="warn"><strong>Local transcription isn't fully installed.</strong> Close Fillers, run <code class="mono">setup_local_models.bat</code> from the app folder, then start it again.</p>
  {/if}

  <ul class="list">
    {#each shown as m (m.id)}{@render row(m)}{/each}
  </ul>
  {#if shown.some((m) => !m.available)}
    <p class="note">Download sizes include the libraries a model needs. Models that share libraries only download them once.</p>
  {/if}
  {#if hidden}
    <p class="note">{hidden} models are hidden because they can't be used for paid work. You can change that in Settings.</p>
  {/if}
{/if}

{#snippet row(m: LocalModel)}
  {@const job = offline.jobs[m.id]}
  <li>
    <div class="info">
      <div class="name">{m.name}</div>
      <div class="tags">
        <span class="tag" class:ok={m.commercial}>{m.commercial ? 'Commercial use allowed' : 'Non-commercial use only'}</span>
        {#if m.keeps_fillers}<span class="tag plain">Keeps fillers</span>{/if}
        <span class="size mono">{m.size_gb} GB</span>
      </div>
      <p class="note">{m.notes}</p>
      {#if m.lost}<p class="note bad">Not found at {m.linked}. If it's on a drive that isn't connected, connect it.</p>
      {:else if m.linked}<p class="note">Used from <span class="mono">{m.linked}</span></p>{/if}
      {#if job}
        <div class="bar"><div style="transform:scaleX({Math.max(0.02, job.progress)})"></div></div>
        <p class="note" aria-live="polite">{job.message || 'Starting…'}</p>
      {/if}
    </div>
    <div class="act">
      {#if job}
        <button class="btn" onclick={() => offline.cancel(m)}>Cancel</button>
      {:else if m.lost}
        <button class="btn" onclick={() => offline.remove(m)}>Stop using</button>
      {:else}
        {#if m.installed && m.available}
          <span class="done">Ready</span>
        {:else if m.available || info?.can_install}
          <button class="btn" onclick={() => offline.download(m)} disabled={!!offline.moving}>
            <Icon name="download" size={14} />{m.installed ? 'Get libraries' : 'Download'} · {size(m.download_gb)}</button>
        {/if}
        {#if m.installed}
          <button class="btn icon sm ghost" aria-label={m.linked ? `Stop using ${m.name}` : `Delete ${m.name}`}
            title={m.linked ? 'Stop using' : 'Delete'} onclick={() => offline.remove(m)}><Icon name={m.linked ? 'close' : 'trash'} size={14} /></button>
        {/if}
      {/if}
    </div>
  </li>
{/snippet}

{#if offline.asking}
  <div class="bg" role="presentation" onclick={(e) => { if (e.target === e.currentTarget) offline.asking = null; }}>
    <div class="dlg" role="dialog" aria-modal="true" aria-label="Non-commercial use only">
      <h2>Non-commercial use only</h2>
      <p>This covers {offline.asking.names.join(' and ')}{offline.asking.names.some((n) => n.startsWith('Crisper')) ? ', and the word timing that comes with it' : ''}.
        The maker, nyra health, doesn't allow it for paid or business work. <strong>That includes the transcripts it writes.</strong></p>
      <p>For paid work, use Whisper large-v3 or ElevenLabs. If all your work is paid, turn on “I use Fillers for paid work” in Settings and these stay hidden.</p>
      <p><a href="https://huggingface.co/nyralabs/CrisperWhisper2.0_large/blob/main/LICENSE.md" target="_blank" rel="noreferrer">Read the full licence</a></p>
      <div class="foot">
        <button class="btn ghost" onclick={() => (offline.asking = null)}>Cancel</button>
        <button class="btn accent" onclick={offline.asking.go}>I accept, non-commercial only</button>
      </div>
    </div>
  </div>
{/if}

{#if offline.moveTo}
  <div class="bg" role="presentation" onclick={(e) => { if (e.target === e.currentTarget) offline.moveTo = null; }}>
    <div class="dlg" role="dialog" aria-modal="true" aria-label="Move your models?">
      <h2>Move your models too?</h2>
      <p>New downloads will go to <span class="mono">{offline.moveTo}</span>. What you already have can move there, or stay where it is and keep working.</p>
      <div class="foot">
        <button class="btn ghost" onclick={() => (offline.moveTo = null)}>Cancel</button>
        <button class="btn" onclick={() => offline.setFolder(offline.moveTo!, false)}>Leave them</button>
        <button class="btn accent" onclick={() => offline.setFolder(offline.moveTo!, true)}>Move them</button>
      </div>
    </div>
  </div>
{/if}

<style>
  .place { display: flex; flex-wrap: wrap; gap: 16px 24px; align-items: flex-end; justify-content: space-between; border-top: 1px solid var(--line); padding: 20px 0; }
  .where { flex: 1 1 320px; min-width: 0; }
  .path { margin: 8px 0 6px; font-size: 13px; overflow-wrap: anywhere; }
  .buttons { display: flex; flex-wrap: wrap; gap: 8px; }
  .wide { flex: 1 0 100%; }
  .note { font-size: 12.5px; color: var(--muted); margin: 4px 0 0; overflow-wrap: anywhere; }
  .note .mono { font-size: 11.5px; }
  .bad { color: var(--accent); }
  .warn { font-size: 13px; margin: 0 0 14px; padding: 12px 14px; background: var(--raised); border-radius: var(--r-md); }
  .list { list-style: none; padding: 0; margin: 0 0 16px; border-top: 1px solid var(--line); }
  li { display: flex; gap: 24px; align-items: center; padding: 18px 0; border-bottom: 1px solid var(--line); }
  .info { flex: 1; min-width: 0; }
  .name { font: 500 19px var(--font-read); }
  .tags { display: flex; flex-wrap: wrap; gap: 6px 10px; align-items: center; margin: 4px 0 6px; }
  .tag { font: 500 11.5px var(--font-ui); padding: 1px 7px; border-radius: var(--r-sm); border: 1px solid var(--accent); color: var(--accent); }
  .tag.ok { border-color: var(--text); color: var(--text); }
  .tag.plain { border-color: var(--line-strong); color: var(--muted); }
  .size { font-size: 11px; color: var(--muted); }
  .act { display: flex; gap: 6px; align-items: center; flex: none; }
  .done { font-size: 12.5px; font-weight: 600; }
  .bar { height: 2px; background: var(--line); margin-top: 12px; border-radius: 2px; overflow: hidden; max-width: 420px; }
  .bar div { height: 100%; width: 100%; background: var(--accent); transform-origin: left; transition: transform 600ms var(--ease); }
  code { font-size: 12px; }
  .bg { position: fixed; inset: 0; background: rgba(0, 0, 0, 0.45); z-index: 40; display: grid; place-items: center; padding: 20px; }
  .dlg { width: min(520px, 100%); max-height: 92vh; overflow: auto; background: var(--bg); border: 1px solid var(--line-strong); border-radius: var(--r-lg); box-shadow: var(--shadow); padding: 24px 26px; }
  .dlg h2 { font: 400 26px/1.15 var(--font-read); margin: 0 0 12px; }
  .dlg p { margin: 0 0 12px; overflow-wrap: anywhere; }
  .dlg a { color: inherit; text-underline-offset: 3px; }
  .foot { display: flex; flex-wrap: wrap; gap: 8px; justify-content: flex-end; margin-top: 20px; }
  @media (max-width: 640px) { li { flex-direction: column; align-items: stretch; gap: 12px; } }
</style>
