<script lang="ts">
  /** A border between two sections: drag it, use the arrow keys, or double-click for the default size. */
  let { dir, label, value, min, max, onsize, onreset, above = false, before = false }: {
    dir: 'x' | 'y'; // the direction it moves
    label: string;
    value: number; // size in px of the section before (y) or after (x) it
    min: number;
    max: number;
    onsize: (px: number) => void;
    onreset?: () => void;
    before?: boolean; // for x: it sizes the section before it instead
    above?: boolean; // grab it only from above (what's right below it is clickable)
  } = $props();

  const sign = $derived(dir === 'x' && !before ? -1 : 1);
  let drag = $state<{ at: number; size: number } | null>(null);
  const pos = (e: PointerEvent) => (dir === 'x' ? e.clientX : e.clientY);

  function down(e: PointerEvent) {
    if (e.button !== 0) return;
    e.preventDefault(); // no text selection while dragging
    (e.currentTarget as HTMLElement).setPointerCapture(e.pointerId);
    drag = { at: pos(e), size: value };
  }
  function move(e: PointerEvent) {
    if (drag) onsize(drag.size + sign * (pos(e) - drag.at));
  }
  function key(e: KeyboardEvent) {
    const d = { ArrowLeft: ['x', -1], ArrowRight: ['x', 1], ArrowUp: ['y', -1], ArrowDown: ['y', 1] }[e.key] as [string, number] | undefined;
    if (!d || d[0] !== dir) return;
    e.preventDefault();
    e.stopPropagation(); // the arrows otherwise move the playhead
    onsize(value + sign * d[1] * 24);
  }
</script>

<!-- A focusable separator is the WAI-ARIA window-splitter pattern (drag or arrow keys). -->
<!-- svelte-ignore a11y_no_noninteractive_tabindex, a11y_no_noninteractive_element_interactions -->
<div class="split {dir}" class:on={drag} class:above role="separator" aria-orientation={dir === 'x' ? 'vertical' : 'horizontal'} aria-label={label}
  aria-valuenow={Math.round(Math.abs(value))} aria-valuemin={Math.round(Math.min(Math.abs(min), Math.abs(max)))}
  aria-valuemax={Math.round(Math.max(Math.abs(min), Math.abs(max)))} tabindex="0"
  title="Drag to resize · double-click to reset"
  onpointerdown={down} onpointermove={move} onpointerup={() => (drag = null)} onpointercancel={() => (drag = null)}
  ondblclick={() => onreset?.()} onkeydown={key}></div>

<style>
  .split { position: relative; z-index: 5; flex: none; touch-action: none; background: var(--line); }
  .split::after { content: ''; position: absolute; }
  .x { width: 1px; cursor: ew-resize; }
  .x::after { inset: 0 -5px; }
  .y { height: 1px; cursor: ns-resize; }
  .y::after { inset: -5px 0; }
  .above::after { inset: -9px 0 0; }
  .split:hover, .split.on, .split:focus-visible { background: var(--accent); outline: 1px solid var(--accent); outline-offset: 0; }
</style>
