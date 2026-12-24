<script lang="ts">
  import { parseNotes, type Span } from '../lib/changelog';
  import type { VersionNotes } from '../lib/types';

  let { versions }: { versions: VersionNotes[] } = $props();
  const day = (d: string) => {
    const t = new Date(d + 'T12:00:00');
    return isNaN(+t) ? d : t.toLocaleDateString(undefined, { day: 'numeric', month: 'long', year: 'numeric' });
  };
</script>

{#snippet line(spans: Span[])}{#each spans as s}{#if s.kind === 'bold'}<strong>{s.text}</strong>{:else if s.kind === 'code'}<code class="mono">{s.text}</code>{:else}{s.text}{/if}{/each}{/snippet}

{#each versions as v (v.version)}
  <article>
    <h3>{v.version} {#if v.date}<span>{day(v.date)}</span>{/if}</h3>
    {#each parseNotes(v.notes) as b}
      {#if b.kind === 'list'}<ul>{#each b.items as i}<li>{@render line(i)}</li>{/each}</ul>
      {:else if b.kind === 'heading'}<h4>{@render line(b.spans)}</h4>
      {:else}<p>{@render line(b.spans)}</p>{/if}
    {:else}<p>No notes for this version.</p>{/each}
  </article>
{/each}

<style>
  article + article { margin-top: 24px; padding-top: 20px; border-top: 1px solid var(--line); }
  h3 { font: 500 20px var(--font-read); margin: 0 0 10px; }
  h3 span { font: 400 12.5px var(--font-ui); color: var(--muted); margin-left: 6px; }
  h4 { font: 600 13px var(--font-ui); margin: 14px 0 6px; }
  p { margin: 0 0 8px; max-width: 65ch; }
  ul { margin: 0 0 8px; padding-left: 18px; max-width: 65ch; }
  li { margin: 5px 0; }
  li::marker { color: var(--accent); }
  code { font-size: 0.9em; }
</style>
