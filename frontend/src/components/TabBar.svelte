<script lang="ts">
  /** The top row: home, the open projects as tabs, and Transcribe All. */
  import { api } from '../lib/api';
  import { app } from '../lib/app.svelte';
  import { duration } from '../lib/format';
  import type { ProjectSummary } from '../lib/types';
  import { updates } from '../lib/updates.svelte';
  import HelpMenu from './HelpMenu.svelte';
  import Icon from './Icon.svelte';
  import TranscribeAll from './TranscribeAll.svelte';

  let adding = $state(false);
  let recents = $state<ProjectSummary[]>([]);
  let menu = $state<HTMLElement | null>(null);
  let strip = $state<HTMLElement | null>(null);

  const active = $derived(app.project && app.screen === 'editor' ? app.project.id : null);
  const others = $derived(recents.filter((r) => !app.tabs.some((t) => t.id === r.id)));

  async function toggleAdd() {
    adding = !adding;
    if (adding) recents = await api.projects().catch((e) => { app.error(e); return []; });
  }
  function pick(run: () => void) {
    adding = false;
    run();
  }

  // Keep the shown tab in view when there are more than fit.
  $effect(() => {
    if (active) strip?.querySelector(`[data-id="${active}"]`)?.scrollIntoView({ block: 'nearest', inline: 'nearest' });
  });

  function status(id: string, transcribed: boolean, missing: boolean): string {
    const j = app.jobs[id];
    if (j?.state === 'running') return `${j.message || 'Working…'} (${Math.round(j.progress * 100)}%)`;
    return missing ? 'media missing' : transcribed ? 'transcribed' : 'not transcribed';
  }
</script>

<svelte:window
  onpointerdown={(e) => { if (adding && !menu?.contains(e.target as Node)) adding = false; }}
  onkeydown={(e) => { if (e.key === 'Escape') adding = false; }} />

<nav class="bar" aria-label="Open projects">
  <button class="home" class:on={app.screen === 'start'} onclick={() => app.home()} aria-label="Main menu" title="Main menu">
    <svg class="f" viewBox="240 250 790 770" aria-hidden="true"><path fill="currentColor" d="M413.6 262H1017.1L977.8 446H637.4L614.5 558H754L324.2 682.7Z"/><path fill="#fe3a0a" d="M320.5 714.5L912.2 544L870.3 741H572.4L514.2 1009H254.2Z"/></svg>
  </button>

  <div class="strip" bind:this={strip}>
    {#each app.tabs as t (t.id)}
      <div class="tab" class:on={t.id === active} data-id={t.id} title="{t.name} · {status(t.id, t.transcribed, t.missing)}">
        <div class="in">
          <button class="pick" aria-current={t.id === active ? 'page' : undefined}
            onclick={() => { if (t.id !== active) app.open(t.id); }}
            onmousedown={(e) => { if (e.button === 1) e.preventDefault(); }}
            onauxclick={(e) => { if (e.button === 1) app.closeTab(t.id); }}>
            {#if app.isBusy(t.id)}<span class="spin" aria-label="Working"></span>{/if}
            <span class="name">{t.name}</span>
          </button>
          <button class="x" onclick={() => app.closeTab(t.id)} aria-label="Close {t.name}" title="Close tab"><Icon name="close" size={12} /></button>
        </div>
      </div>
    {/each}
  </div>

  <div class="add" bind:this={menu}>
    <button class="plus" class:on={adding} onclick={toggleAdd} aria-label="Open another project" aria-expanded={adding}
      title="Open another project"><Icon name="plus" size={15} /></button>
    {#if adding}
      <div class="menu">
        <button class="item main" disabled={app.busy} onclick={() => pick(() => app.browse())}>
          <Icon name="folder" size={15} /><span>Open audio or video…<small>You can choose several files at once</small></span>
        </button>
        {#if others.length}
          <p class="mh">Recent projects</p>
          <div class="list">
            {#each others as p (p.id)}
              <button class="item" onclick={() => pick(() => app.open(p.id))}>
                <span>{p.name}<small>{duration(p.duration)} · {p.has_transcript ? 'transcribed' : 'not transcribed'}</small></span>
              </button>
            {/each}
          </div>
        {/if}
      </div>
    {/if}
  </div>

  <div class="gap"></div>
  {#if updates.info?.available}
    <button class="update" onclick={() => (updates.showing = 'update')} title="See what's new and update">
      {updates.job ? `Updating… ${Math.round(updates.job.progress * 100)}%` : `${updates.info.available.version} is available`}
    </button>
  {/if}
  <HelpMenu />
  {#if app.tabs.length}<TranscribeAll />{/if}
</nav>

<style>
  .bar { position: relative; z-index: 25; display: flex; align-items: stretch; min-width: 0; padding-right: 10px; background: var(--surface); border-bottom: 1px solid var(--line); }
  .home { flex: none; width: 48px; border: 0; border-right: 1px solid var(--line); background: none; }
  .home:hover, .home.on { background: var(--hover); }
  .f { display: block; width: 19px; height: 19px; margin: auto; }

  .update { flex: none; align-self: center; height: 26px; padding: 0 11px; margin-right: 8px; border: 1px solid var(--accent); border-radius: var(--r-md); background: none; color: var(--accent); font-weight: 500; font-size: 12.5px; white-space: nowrap; }
  .update:hover { background: var(--accent-soft); }

  .strip { flex: 0 1 auto; min-width: 0; display: flex; overflow-x: auto; scrollbar-width: none; }
  .tab { flex: 0 1 200px; width: 200px; min-width: 38px; container-type: inline-size; border-right: 1px solid var(--line); }
  .tab.on { min-width: 110px; background: var(--bg); box-shadow: inset 0 2px var(--accent), 0 1px var(--bg); }
  .in { height: 100%; display: flex; align-items: center; }
  .tab:not(.on):hover { background: var(--hover); }
  .pick { flex: 1; min-width: 0; height: 100%; display: flex; align-items: center; gap: 7px; border: 0; background: none; padding: 0 4px 0 12px; text-align: left; font-size: 12.5px; color: var(--muted); }
  .on .pick, .pick:hover { color: var(--text); }
  .pick:focus-visible, .x:focus-visible, .home:focus-visible { outline-offset: -2px; }
  .name { flex: 1; min-width: 0; overflow: hidden; white-space: nowrap; mask-image: linear-gradient(90deg, #000 calc(100% - 16px), transparent); }
  .x { flex: none; display: grid; place-items: center; width: 20px; height: 20px; margin-right: 7px; padding: 0; border: 0; border-radius: var(--r-sm); background: none; color: var(--muted); }
  .x:hover { background: var(--line-strong); color: var(--text); }
  @container (max-width: 84px) {
    .x { display: none; }
    .pick { padding: 0 4px 0 8px; }
  }
  .spin { flex: none; width: 10px; height: 10px; border-radius: 50%; border: 1.5px solid var(--line-strong); border-top-color: var(--accent); animation: spin 0.8s linear infinite; }
  @keyframes spin { to { transform: rotate(360deg); } }

  .add { position: relative; flex: none; display: flex; align-items: center; padding: 0 6px; }
  .plus { display: grid; place-items: center; width: 28px; height: 28px; padding: 0; border: 0; border-radius: var(--r-md); background: none; color: var(--muted); }
  .plus:hover, .plus.on { background: var(--hover); color: var(--text); }
  .gap { flex: 1; min-width: 8px; }

  .menu { position: absolute; top: calc(100% - 2px); left: 0; width: 290px; padding: 6px; background: var(--raised); border: 1px solid var(--line-strong); border-radius: var(--r-lg); box-shadow: var(--shadow); }
  .list { max-height: 320px; overflow-y: auto; }
  .item { width: 100%; display: flex; align-items: center; gap: 10px; padding: 7px 10px; border: 0; border-radius: var(--r-md); background: none; text-align: left; font-size: 13px; }
  .item span { min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .item:hover:not(:disabled) { background: var(--hover); }
  .main { font-weight: 500; }
  small { display: block; font-size: 11.5px; font-weight: 400; color: var(--muted); }
  .mh { margin: 6px 10px 4px; padding-top: 8px; border-top: 1px solid var(--line); font-size: 11.5px; color: var(--muted); }
</style>
