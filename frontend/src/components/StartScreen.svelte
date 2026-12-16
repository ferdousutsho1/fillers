<script lang="ts">
  import { onMount } from 'svelte';
  import { api } from '../lib/api';
  import { app } from '../lib/app.svelte';
  import { duration, relativeDate } from '../lib/format';
  import type { ProjectSummary } from '../lib/types';
  import Icon from './Icon.svelte';
  import ThemeToggle from './ThemeToggle.svelte';

  let recents = $state<ProjectSummary[]>([]);
  let pathInput = $state('');
  let loading = $state(true);

  onMount(async () => {
    try { recents = await api.projects(); } catch (e) { app.error(e); }
    loading = false;
  });

  async function browse() {
    const r = await api.pickFile().catch((e) => { app.error(e); return null; });
    if (r?.path) await app.create(r.path);
  }

  async function openPath(e: SubmitEvent) {
    e.preventDefault();
    if (pathInput.trim()) await app.create(pathInput.trim());
  }

  async function relink(p: ProjectSummary) {
    const r = await api.pickFile();
    if (!r.path) return;
    try {
      await api.relink(p.id, r.path);
      app.toast('Media relinked', 'success');
      await app.open(p.id);
    } catch (e) { app.error(e); }
  }

  async function remove(p: ProjectSummary) {
    if (!confirm(`Remove "${p.name}" from Fillers?\nYour media file is not touched.`)) return;
    await api.deleteProject(p.id).catch((e) => app.error(e));
    recents = recents.filter((r) => r.id !== p.id);
  }
</script>

<div class="start">
  <header>
    <div class="mark" role="img" aria-label="Fillers"><span class="f" aria-hidden="true">F</span><span aria-hidden="true">Fillers</span></div>
    <div class="tools">
      <button class="btn ghost" onclick={() => app.go('models')}><Icon name="chip" />Models</button>
      <button class="btn icon ghost" onclick={() => app.go('settings')} aria-label="Settings"><Icon name="settings" /></button>
      <ThemeToggle />
    </div>
  </header>

  <main>
    <section class="hero">
      <p class="eyebrow">Transcript-based rough cuts</p>
      <h1>Cut the <span class="struck">um</span> talk,<br />keep the story.</h1>
      <p class="lede">Open a recording, transcribe it, strike out what you don't want, then hand Resolve a clean cut.</p>

      <div class="open">
        <button class="btn accent big" onclick={browse} disabled={app.busy}>
          <Icon name="plus" />{app.busy ? 'Opening…' : 'Open audio or video'}
        </button>
        <form onsubmit={openPath}>
          <input class="field mono" placeholder="…or paste a file path and press Enter" bind:value={pathInput} />
        </form>
      </div>
    </section>

    <section class="recents">
      <div class="rh"><h2 class="label">Recent projects</h2></div>
      {#if loading}
        <p class="muted empty">Loading…</p>
      {:else if recents.length === 0}
        <p class="muted empty">Nothing yet. Your projects will appear here.</p>
      {:else}
        <ul>
          {#each recents as p, i (p.id)}
            <li style="animation-delay:{i * 40}ms">
              <button class="proj" onclick={() => app.open(p.id)}>
                <span class="name">{p.name}</span>
                <span class="meta mono">
                  {duration(p.duration)} · {p.has_transcript ? 'transcribed' : 'not transcribed'} · {relativeDate(p.modified)}
                </span>
                <span class="path mono">{p.media_path}</span>
              </button>
              <div class="actions">
                {#if p.media_missing}
                  <button class="btn sm" onclick={() => relink(p)} title="The media file has moved"><Icon name="link" size={14} />Media missing — relink</button>
                {/if}
                <button class="btn icon sm ghost" aria-label="Remove project" onclick={() => remove(p)}><Icon name="trash" size={14} /></button>
              </div>
            </li>
          {/each}
        </ul>
      {/if}
    </section>
  </main>
</div>

<style>
  .start { height: 100%; display: flex; flex-direction: column; overflow: auto; }
  header {
    display: flex; justify-content: space-between; align-items: center;
    padding: 14px 28px; border-bottom: 1px solid var(--line);
  }
  .mark { display: flex; align-items: center; gap: 10px; font: 600 15px var(--font-ui); letter-spacing: -0.01em; }
  .f { position: relative; font: 500 17px var(--font-mono); line-height: 1; }
  .f::after { content: ''; position: absolute; left: -3px; right: -3px; top: 64%; height: 2px; background: var(--accent); border-radius: 1px; }
  .tools { display: flex; gap: 4px; align-items: center; }
  main {
    flex: 1; display: grid; grid-template-columns: minmax(0, 1.1fr) minmax(0, 1fr); gap: 64px;
    padding: 9vh 7vw 48px; max-width: 1500px; width: 100%; margin: 0 auto;
  }
  h1 {
    font: 400 clamp(40px, 5.2vw, 76px)/1.02 var(--font-read); letter-spacing: -0.025em;
    margin: 18px 0 22px;
  }
  .struck { position: relative; color: var(--muted); font-style: italic; }
  .struck::after {
    content: ''; position: absolute; left: -4%; right: -4%; top: 54%; height: 0.07em;
    background: var(--accent); transform: rotate(-4deg); transform-origin: left;
    animation: slash 700ms 300ms var(--ease) both;
  }
  @keyframes slash { from { transform: rotate(-4deg) scaleX(0); } }
  .lede { font: 400 19px/1.5 var(--font-read); color: var(--muted); max-width: 30em; margin: 0 0 36px; }
  .open { display: flex; flex-direction: column; gap: 12px; max-width: 460px; }
  .big { height: 46px; padding: 0 20px; font-size: 15px; border-radius: var(--r-lg); align-self: flex-start; }
  .open .field { height: 40px; font-size: 12px; }

  .recents { border-left: 1px solid var(--line); padding-left: 40px; min-width: 0; }
  .rh { padding-bottom: 14px; border-bottom: 1px solid var(--line); }
  .empty { padding: 20px 0; }
  ul { list-style: none; margin: 0; padding: 0; }
  li {
    display: flex; align-items: center; gap: 8px; border-bottom: 1px solid var(--line);
    animation: fade 380ms var(--ease) both;
  }
  @keyframes fade { from { opacity: 0; transform: translateY(4px); } }
  .proj {
    flex: 1; min-width: 0; text-align: left; background: none; border: 0; padding: 16px 4px;
    display: grid; gap: 3px;
  }
  .proj:hover .name { color: var(--accent); }
  .name { font: 500 19px var(--font-read); transition: color 120ms; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .meta { font-size: 11px; color: var(--muted); }
  .path { font-size: 10.5px; color: var(--muted); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .actions { display: flex; gap: 4px; flex: none; }

  @media (max-width: 900px) {
    main { grid-template-columns: 1fr; gap: 40px; padding: 6vh 24px 40px; }
    .recents { border-left: 0; padding-left: 0; }
  }
</style>
