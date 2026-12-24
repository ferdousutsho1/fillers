<script lang="ts">
  import { app } from '../lib/app.svelte';
  import Icon from './Icon.svelte';
  import OfflineModels from './OfflineModels.svelte';
  import ThemeToggle from './ThemeToggle.svelte';
</script>

<div class="page">
  <header>
    <button class="btn ghost" onclick={() => app.back()}><Icon name="back" />Back</button>
    <ThemeToggle />
  </header>
  <main>
    <h1>Local models</h1>
    <p class="lede">Transcribe offline on your own graphics card, free. ElevenLabs Scribe is still the most accurate with
      fillers and the only option with speaker labels.</p>
    <OfflineModels />
  </main>
</div>

<style>
  .page { height: 100%; overflow: auto; }
  header { display: flex; justify-content: space-between; padding: 12px 20px; border-bottom: 1px solid var(--line); }
  main { max-width: 780px; margin: 0 auto; padding: 48px 28px 80px; }
  h1 { font: 400 44px/1.05 var(--font-read); letter-spacing: -0.02em; margin: 0 0 12px; }
  .lede { font: 400 18px/1.5 var(--font-read); color: var(--muted); margin: 0 0 30px; max-width: 34em; }
</style>
