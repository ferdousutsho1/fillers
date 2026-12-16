<script lang="ts">
  import { app } from '../lib/app.svelte';
</script>

<div style="padding:40px">
  <button class="btn" onclick={() => app.close()}>Back</button>
  <h2>{app.project?.name}</h2>
</div>
