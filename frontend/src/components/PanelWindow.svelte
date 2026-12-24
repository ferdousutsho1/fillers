<script lang="ts">
  /** The Fillers / Versions panel: docked left of the text, or a window of its own once dragged out by its title bar. */
  import type { Snippet } from 'svelte';
  import { editor } from '../lib/editor.svelte';
  import { holdBox, resizeBox, type Box } from '../lib/layout';
  import Icon from './Icon.svelte';

  let { title, width, onclose, children }: { title: string; width: number; onclose: () => void; children: Snippet } = $props();

  const DOCK_ZONE = 32; // let go this close to the left edge: docked again
  const EDGES = ['n', 's', 'e', 'w', 'ne', 'nw', 'se', 'sw'];

  let el = $state<HTMLElement | null>(null);
  let W = $state(window.innerWidth);
  let H = $state(window.innerHeight);
  const box = $derived(editor.layout.float ? holdBox(editor.layout.float, W, H) : null);

  let drag: { x: number; y: number; dx: number; dy: number; moved: boolean } | null = null;
  let size: { x: number; y: number; edge: string; from: Box } | null = null;
  let willDock = $state(false);

  function place(b: Box) {
    const f = holdBox(b, W, H);
    editor.setLayout({ float: f, floatSize: { w: f.w, h: f.h } });
  }

  function down(e: PointerEvent) {
    if (e.button !== 0 || !el || (e.target as HTMLElement).closest('button')) return;
    (e.currentTarget as HTMLElement).setPointerCapture(e.pointerId);
    const r = el.getBoundingClientRect();
    drag = { x: e.clientX, y: e.clientY, dx: e.clientX - r.left, dy: e.clientY - r.top, moved: false };
  }
  function move(e: PointerEvent) {
    if (!drag) return;
    if (!drag.moved) {
      if (Math.hypot(e.clientX - drag.x, e.clientY - drag.y) < 5) return;
      drag.moved = true;
      // Coming out of the dock it can get narrower: keep the title bar under the pointer.
      if (!box) drag.dx = Math.min(drag.dx, editor.layout.floatSize.w - 90);
    }
    const { w, h } = box ?? editor.layout.floatSize;
    place({ x: e.clientX - drag.dx, y: e.clientY - drag.dy, w, h });
    willDock = e.clientX < DOCK_ZONE;
  }
  function up() {
    if (drag?.moved && willDock) editor.setLayout({ float: null });
    drag = null;
    willDock = false;
  }

  function toggle() {
    if (box) { editor.setLayout({ float: null }); return; }
    const r = el?.getBoundingClientRect();
    place({ x: (r?.left ?? 0) + 40, y: (r?.top ?? 0) + 24, ...editor.layout.floatSize });
  }

  function sizeDown(e: PointerEvent, edge: string) {
    if (e.button !== 0 || !box) return;
    e.preventDefault();
    (e.currentTarget as HTMLElement).setPointerCapture(e.pointerId);
    size = { x: e.clientX, y: e.clientY, edge, from: box };
  }
  function sizeMove(e: PointerEvent) {
    if (size) place(resizeBox(size.from, size.edge, e.clientX - size.x, e.clientY - size.y, W, H));
  }
</script>

<svelte:window bind:innerWidth={W} bind:innerHeight={H} />

{#if willDock}<div class="zone"></div>{/if}
<aside class="pw" data-panel="side" class:active={editor.active === 'side'} class:float={box} bind:this={el} aria-label={title}
  style={box ? `left:${box.x}px;top:${box.y}px;width:${box.w}px;height:${box.h}px` : `width:${width}px`}>
  <!-- svelte-ignore a11y_no_static_element_interactions -->
  <div class="head" title={box ? 'Drag to move · to the left edge to dock' : 'Drag out to float'}
    onpointerdown={down} onpointermove={move} onpointerup={up} onpointercancel={up}
    ondblclick={(e) => { if (!(e.target as HTMLElement).closest('button')) toggle(); }}>
    <h2 class="label">{title}</h2>
    <button class="btn icon sm ghost" aria-label={box ? 'Dock left of the text' : 'Float as a window'}
      title={box ? 'Dock left of the text' : 'Float as a window'} onclick={toggle}><Icon name={box ? 'dock' : 'float'} size={14} /></button>
    <button class="btn icon sm ghost" aria-label="Close" title="Close" onclick={onclose}><Icon name="close" size={14} /></button>
  </div>
  <div class="content">{@render children()}</div>
  {#if box}
    {#each EDGES as edge (edge)}
      <!-- svelte-ignore a11y_no_static_element_interactions -->
      <div class="grip {edge}" onpointerdown={(e) => sizeDown(e, edge)} onpointermove={sizeMove}
        onpointerup={() => (size = null)} onpointercancel={() => (size = null)}></div>
    {/each}
  {/if}
</aside>

<style>
  .pw { position: relative; flex: none; min-height: 0; display: flex; flex-direction: column; background: var(--bg); }
  .float {
    position: fixed; z-index: 20; border: 1px solid var(--line-strong); border-radius: var(--r-lg); box-shadow: var(--shadow);
  }
  .head { flex: none; display: flex; align-items: center; gap: 2px; padding: 10px 12px 8px 16px; cursor: grab; touch-action: none; user-select: none; }
  .head:active { cursor: grabbing; }
  .head h2 { flex: 1; min-width: 0; }
  .content { flex: 1; min-height: 0; overflow-y: auto; }
  .zone { position: fixed; left: 0; top: calc(var(--tabs-h) + var(--topbar-h)); bottom: var(--dock-h); width: 4px; background: var(--accent); z-index: 21; }

  .grip { position: absolute; touch-action: none; }
  .n, .s { left: 10px; right: 10px; height: 8px; cursor: ns-resize; }
  .e, .w { top: 10px; bottom: 10px; width: 8px; cursor: ew-resize; }
  .n { top: -4px; } .s { bottom: -4px; } .e { right: -4px; } .w { left: -4px; }
  .ne, .nw, .se, .sw { width: 14px; height: 14px; }
  .ne { top: -4px; right: -4px; cursor: nesw-resize; } .sw { bottom: -4px; left: -4px; cursor: nesw-resize; }
  .nw { top: -4px; left: -4px; cursor: nwse-resize; } .se { bottom: -4px; right: -4px; cursor: nwse-resize; }
</style>
