<script lang="ts">
  import { app } from '../lib/app.svelte';
  import Icon from './Icon.svelte';
</script>

<button class="btn icon ghost" onclick={() => app.toggleTheme()}
  title={app.theme === 'dark' ? 'Switch to white theme' : 'Switch to black theme'}
  aria-label="Toggle theme">
  <Icon name={app.theme === 'dark' ? 'sun' : 'moon'} />
</button>
