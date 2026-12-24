<script lang="ts">
  import { onMount } from 'svelte';
  import { app } from './lib/app.svelte';
  import StartScreen from './components/StartScreen.svelte';
  import Editor from './components/Editor.svelte';
  import SettingsPage from './components/SettingsPage.svelte';
  import ModelsPage from './components/ModelsPage.svelte';
  import Setup from './components/Setup.svelte';
  import TabBar from './components/TabBar.svelte';
  import HelpDialog from './components/HelpDialog.svelte';
  import UpdateDialog from './components/UpdateDialog.svelte';
  import { updates } from './lib/updates.svelte';
  import Toasts from './components/Toasts.svelte';

  onMount(() => { void app.init(); void updates.start(); });
</script>

{#if app.config && !app.config.setup_done}
  <Setup />
{:else}
<div class="app">
  <TabBar />
  <div class="screen">
    {#if app.screen === 'editor' && app.project}
      {#key app.project.id}<Editor />{/key}
    {:else if app.screen === 'settings'}
      <SettingsPage />
    {:else if app.screen === 'models'}
      <ModelsPage />
    {:else}
      <StartScreen />
    {/if}
  </div>
</div>
<UpdateDialog />
<HelpDialog />
{/if}
<Toasts />

<style>
  .app { height: 100%; display: grid; grid-template: var(--tabs-h) minmax(0, 1fr) / minmax(0, 1fr); }
  .screen { min-height: 0; }
</style>
