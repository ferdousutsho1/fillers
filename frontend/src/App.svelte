<script lang="ts">
  import { onMount } from 'svelte';
  import { app } from './lib/app.svelte';
  import StartScreen from './components/StartScreen.svelte';
  import Editor from './components/Editor.svelte';
  import SettingsPage from './components/SettingsPage.svelte';
  import ModelsPage from './components/ModelsPage.svelte';
  import Toasts from './components/Toasts.svelte';

  onMount(() => app.init());

  // A file dropped where nothing handles it must not make the browser leave the app to show it.
  const holdFiles = (e: DragEvent) => {
    if (e.dataTransfer?.types.includes('Files')) e.preventDefault();
  };
</script>

<svelte:window ondragover={holdFiles} ondrop={holdFiles} />

{#if app.screen === 'editor' && app.project}
  <Editor />
{:else if app.screen === 'settings'}
  <SettingsPage />
{:else if app.screen === 'models'}
  <ModelsPage />
{:else}
  <StartScreen />
{/if}
<Toasts />
