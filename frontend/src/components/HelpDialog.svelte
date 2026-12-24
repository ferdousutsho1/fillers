<script lang="ts">
  /** The feedback forms and the licences. Nothing is sent from here: GitHub opens in the browser to look over and submit. */
  import { api } from '../lib/api';
  import { app } from '../lib/app.svelte';
  import { issueLink, REPO, systemText } from '../lib/feedback';
  import type { About, Licences } from '../lib/types';
  import Icon from './Icon.svelte';

  let about = $state.raw<About | null>(null);
  let licences = $state.raw<Licences | null>(null);
  let title = $state('');
  let details = $state('');
  let dlg = $state<HTMLElement | null>(null);

  const kind = $derived(app.help);
  const heading = $derived(kind === 'bug' ? 'Report a bug' : kind === 'feature' ? 'Request a feature' : 'Licences');
  const engine = $derived(app.project?.transcript?.engine ?? null);
  const system = $derived(about ? systemText(about, engine) : '');
  const ready = $derived(!!title.trim() && !!details.trim() && (kind !== 'bug' || !!about));

  $effect(() => {
    if (kind === 'bug') api.about().then((a) => (about = a), (e) => app.error(e));
    if (kind === 'licences') api.licences().then((l) => (licences = l), (e) => app.error(e));
    if (kind) (dlg?.querySelector<HTMLElement>('input') ?? dlg)?.focus();
  });

  const close = () => (app.help = null);

  async function send(e: SubmitEvent) {
    e.preventDefault();
    if (!ready || (kind !== 'bug' && kind !== 'feature')) return;
    const { url, copy } = issueLink({ kind, title, details, system });
    if (copy) {
      try { await navigator.clipboard.writeText(copy); } catch { app.toast('Copy your description first, then paste it on GitHub', 'error'); return; }
      app.toast('Your description is copied. Paste it into the page that opens.', 'success', undefined, 9000);
    }
    window.open(url, '_blank', 'noopener');
    title = details = '';
    close();
  }
</script>

<svelte:window onkeydown={(e) => { if (e.key === 'Escape' && kind) close(); }} />

{#if kind}
  <div class="bg" role="presentation">
    <div class="dlg" role="dialog" aria-modal="true" aria-label={heading} tabindex="-1" bind:this={dlg}>
      <div class="head">
        <h2>{heading}</h2>
        <button class="btn icon ghost" onclick={close} aria-label="Close"><Icon name="close" /></button>
      </div>
      {#if kind === 'licences'}
        <div class="body">
          <p>Fillers is free to use, change and share, for paid editing work too. Selling it, or a product or service built mainly
            on it, needs permission. <a href="{REPO}/issues/new?template=licence.yml" target="_blank" rel="noreferrer">Ask for a commercial licence</a></p>
          <details><summary>Fillers<span>MIT with Commons Clause</span></summary><pre>{licences?.licence}</pre></details>
          <h3>Made with</h3>
          {#each licences?.parts ?? [] as p (p.name)}
            <details><summary>{p.name} {p.version}<span>{p.licence}</span></summary>
              <pre>{p.url}{'\n\n'}{p.text || 'The licence text is on that page.'}</pre></details>
          {:else}<p class="muted">This list is made when the installer is built.</p>{/each}
          <h3>Downloaded only for offline transcription</h3>
          <p>Whisper large-v3 is MIT. CrisperWhisper 2.0 and the word timing model are for non-commercial use only. The libraries
            they need come from their own makers, and each keeps its licence in your offline models folder.</p>
        </div>
      {:else}
        <form onsubmit={send}>
          <div class="body">
            <label>{kind === 'bug' ? 'What went wrong, in a few words' : 'Your idea, in a few words'}
              <input class="field" bind:value={title} maxlength="120" /></label>
            <label>{kind === 'bug' ? 'What were you doing, and what happened?' : 'What would it do, and what would it help you with?'}
              <textarea class="field" rows="7" bind:value={details}></textarea></label>
            {#if kind === 'bug'}
              <div class="sys"><p>Added to the report</p><pre>{system || '…'}</pre></div>
              {#if about?.logs}
                <p class="muted">If Fillers crashed, the log can help. Drag it into the GitHub page. It can contain file names.
                  <button type="button" class="link" onclick={() => api.openLogs().catch((e) => app.error(e))}>Open log folder</button></p>
              {/if}
            {/if}
          </div>
          <div class="foot">
            <p>Opens a filled-in page on GitHub, where you check it and submit. It needs a free account and is public, so
              leave out client names.</p>
            <button class="btn accent" disabled={!ready}>Continue on GitHub</button>
          </div>
        </form>
      {/if}
    </div>
  </div>
{/if}

<style>
  .bg { position: fixed; inset: 0; background: rgba(0, 0, 0, 0.45); z-index: 45; display: grid; place-items: center; padding: 20px; }
  .dlg {
    width: min(600px, 100%); max-height: min(760px, 92vh); display: flex; flex-direction: column; outline: none; background: var(--bg);
    border: 1px solid var(--line-strong); border-radius: var(--r-lg); box-shadow: var(--shadow); overflow: hidden;
  }
  form { display: flex; flex-direction: column; min-height: 0; }
  .head { display: flex; justify-content: space-between; align-items: start; padding: 24px 22px 12px 26px; }
  h2 { font: 400 30px/1.1 var(--font-read); letter-spacing: -0.01em; margin: 0; }
  h3 { font: 600 13px var(--font-ui); margin: 22px 0 6px; }
  .body { overflow: auto; padding: 6px 26px 22px; }
  .body p { margin: 0 0 14px; max-width: 65ch; }
  label { display: block; margin-bottom: 14px; font-size: 13px; font-weight: 500; }
  label .field { display: block; width: 100%; margin-top: 6px; font-weight: 400; }
  textarea.field { height: auto; padding: 9px 11px; line-height: 1.5; resize: vertical; }
  .sys { margin-bottom: 12px; padding: 10px 12px; border: 1px solid var(--line); border-radius: var(--r-md); }
  .sys p { margin: 0 0 4px; font-size: 12.5px; color: var(--muted); }
  pre { margin: 0; white-space: pre-wrap; overflow-wrap: anywhere; font: 12px/1.55 var(--font-mono); }
  .link { padding: 0; border: 0; background: none; color: inherit; text-decoration: underline; text-underline-offset: 3px; }
  a { color: inherit; text-underline-offset: 3px; }
  .foot { display: flex; align-items: center; gap: 18px; padding: 14px 22px 14px 26px; border-top: 1px solid var(--line); }
  .foot p { flex: 1; margin: 0; font-size: 12.5px; color: var(--muted); }
  details { border-bottom: 1px solid var(--line); }
  summary { display: flex; justify-content: space-between; gap: 16px; padding: 8px 0; font-size: 13px; cursor: pointer; }
  summary span { color: var(--muted); text-align: right; }
  details pre { max-height: 260px; overflow: auto; margin-bottom: 12px; color: var(--muted); }
</style>
