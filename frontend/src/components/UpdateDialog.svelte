<script lang="ts">
  /** The notes before an update, after one, or for every version. */
  import { api } from '../lib/api';
  import { app } from '../lib/app.svelte';
  import { updates } from '../lib/updates.svelte';
  import type { VersionNotes } from '../lib/types';
  import Icon from './Icon.svelte';
  import ReleaseNotes from './ReleaseNotes.svelte';

  let all = $state.raw<VersionNotes[]>([]);
  let dlg = $state<HTMLElement | null>(null);

  const next = $derived(updates.info?.available ?? null);
  const job = $derived(updates.job);
  const title = $derived(updates.showing === 'update' ? `Fillers ${next?.version} is available`
    : updates.showing === 'new' ? `You're now on ${updates.info?.current}` : 'Changelog');
  const notes = $derived(updates.showing === 'update' ? next?.notes ?? []
    : updates.showing === 'new' ? updates.info?.whats_new ?? [] : all);

  $effect(() => { if (updates.showing === 'all') api.changelog().then((n) => (all = n), (e) => app.error(e)); });
  $effect(() => { if (updates.showing) dlg?.focus(); });
  const close = () => (updates.showing = null);
</script>

<svelte:window onkeydown={(e) => { if (e.key === 'Escape' && updates.showing) close(); }} />

{#if updates.showing && (updates.showing !== 'update' || next)}
  <div class="bg" role="presentation" onclick={(e) => { if (e.target === e.currentTarget) close(); }}>
    <div class="dlg" role="dialog" aria-modal="true" aria-label={title} tabindex="-1" bind:this={dlg}>
      <div class="head">
        <div>
          <h2>{title}</h2>
          {#if updates.showing === 'update' && next}
            <p class="muted">You have {updates.info?.current}. The download is {Math.round(next.size / 1e6)} MB.</p>
          {/if}
        </div>
        <button class="btn icon ghost" onclick={close} aria-label="Close"><Icon name="close" /></button>
      </div>
      <div class="notes"><ReleaseNotes versions={notes} /></div>
      <div class="foot">
        {#if updates.showing !== 'update'}
          <button class="btn accent" onclick={close}>Done</button>
        {:else if job}
          <div class="prog" aria-live="polite">
            <div class="bar"><div style="transform:scaleX({Math.max(0.02, job.progress)})"></div></div>
            <p>{job.message || 'Starting…'}</p>
          </div>
          <button class="btn" onclick={() => updates.cancel()}>Cancel</button>
        {:else if updates.info?.can_install}
          <p class="say">Fillers closes, updates and opens again. Your projects, settings and models stay.</p>
          <button class="btn ghost" onclick={close}>Later</button>
          <button class="btn accent" onclick={() => updates.install()}><Icon name="download" size={14} />Update</button>
        {:else}
          <p class="say">This copy runs from its source code, so it can't update itself.</p>
          <a class="btn" href={next?.page} target="_blank" rel="noreferrer">Open the download page</a>
        {/if}
      </div>
    </div>
  </div>
{/if}

<style>
  .bg { position: fixed; inset: 0; background: rgba(0, 0, 0, 0.45); z-index: 45; display: grid; place-items: center; padding: 20px; }
  .dlg {
    width: min(600px, 100%); max-height: min(720px, 92vh); display: flex; flex-direction: column; outline: none; background: var(--bg);
    border: 1px solid var(--line-strong); border-radius: var(--r-lg); box-shadow: var(--shadow); overflow: hidden;
  }
  .head { display: flex; justify-content: space-between; gap: 16px; padding: 24px 22px 16px 26px; }
  h2 { font: 400 30px/1.1 var(--font-read); letter-spacing: -0.01em; margin: 0; }
  .head p { margin: 6px 0 0; font-size: 13px; }
  .notes { flex: 1; overflow: auto; padding: 18px 26px 22px; border-top: 1px solid var(--line); }
  .foot { display: flex; align-items: center; justify-content: flex-end; gap: 8px; padding: 14px 22px 14px 26px; border-top: 1px solid var(--line); }
  .say { flex: 1; margin: 0; font-size: 12.5px; color: var(--muted); }
  a.btn { text-decoration: none; color: inherit; }
  .prog { flex: 1; min-width: 0; }
  .prog p { margin: 6px 0 0; font-size: 12.5px; color: var(--muted); }
  .bar { height: 2px; background: var(--line); border-radius: 2px; overflow: hidden; }
  .bar div { height: 100%; background: var(--accent); transform-origin: left; transition: transform 400ms var(--ease); }
</style>
