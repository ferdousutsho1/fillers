<script lang="ts">
  import { app } from '../lib/app.svelte';
  import Icon from './Icon.svelte';
</script>

<div class="toasts" aria-live="polite">
  {#if app.job && app.job.state === 'running'}
    <div class="toast job">
      <div class="row">
        <span class="spinner"></span>
        <span>{app.job.message || 'Working…'}</span>
        <button class="btn sm ghost" onclick={() => app.cancelJob()}>Cancel</button>
      </div>
      <div class="bar"><div style="transform:scaleX({app.job.progress})"></div></div>
    </div>
  {/if}
  {#each app.toasts as t (t.id)}
    <div class="toast {t.kind}">
      <div class="row">
        <span class="dot"></span>
        <span class="text">{t.text}</span>
        {#if t.action}
          <button class="btn sm" onclick={() => { t.action!.run(); app.dismiss(t.id); }}>{t.action.label}</button>
        {/if}
        <button class="btn icon sm ghost" aria-label="Dismiss" onclick={() => app.dismiss(t.id)}><Icon name="close" size={14} /></button>
      </div>
    </div>
  {/each}
</div>

<style>
  .toasts {
    position: fixed; left: 50%; transform: translateX(-50%); bottom: calc(var(--dock-h) + 16px); z-index: 50;
    display: flex; flex-direction: column; gap: 8px; align-items: center; pointer-events: none;
    width: max-content; max-width: calc(100vw - 32px);
  }
  .toast {
    pointer-events: auto; min-width: 260px; max-width: 440px;
    background: var(--raised); border: 1px solid var(--line-strong); border-radius: var(--r-lg);
    box-shadow: var(--shadow); padding: 10px 10px 10px 14px; font-size: 13px;
    animation: rise 260ms var(--ease);
  }
  .row { display: flex; align-items: center; gap: 10px; }
  .text { flex: 1; min-width: 0; overflow-wrap: anywhere; }
  .dot { width: 7px; height: 7px; border-radius: 50%; background: var(--muted); flex: none; }
  .error .dot { background: var(--accent); }
  .success .dot { background: var(--text); }
  .job .row span:nth-child(2) { flex: 1; }
  .bar { height: 2px; background: var(--line); margin-top: 9px; border-radius: 2px; overflow: hidden; }
  .bar div { height: 100%; width: 100%; background: var(--accent); transform-origin: left; transition: transform 400ms var(--ease); }
  .spinner {
    width: 12px; height: 12px; border-radius: 50%; flex: none;
    border: 1.5px solid var(--line-strong); border-top-color: var(--accent); animation: spin 0.8s linear infinite;
  }
  @keyframes spin { to { transform: rotate(360deg); } }
  @keyframes rise { from { opacity: 0; transform: translateY(8px); } }
</style>
