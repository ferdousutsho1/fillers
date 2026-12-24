/** Sizes of the editor's sections, dragged by their borders and remembered between sessions. */
export interface Layout {
  video: number; // width of the video column (right), as a share of the window
  panelW: number | null; // width of the docked panel (left: Fillers, Versions) in px; null: about as wide as the video
  float: Box | null; // where the panel floats, when it's been dragged out of its dock
  floatSize: { w: number; h: number }; // its size the next time it's dragged out
  text: number; // transcript zoom
}
export interface Box { x: number; y: number; w: number; h: number }

export const LAYOUT_DEFAULT: Layout = { video: 0.4, panelW: null, float: null, floatSize: { w: 380, h: 520 }, text: 1 };
export const TEXT_ZOOM = { min: 0.6, max: 2.5 };
const KEY = 'fillers-layout';
const SIDE_MIN = 250;
const TEXT_MIN = 340;
const TEXT_ROOM = 520; // what the text keeps when the panel picks its own width
const BOX_MIN = { w: 260, h: 200 };

interface KV { getItem(k: string): string | null; setItem(k: string, v: string): void }

export const clamp = (v: number, lo: number, hi: number) => Math.max(lo, Math.min(hi, v));

/** Column widths in px: every column always stays usable, whatever was saved on a bigger window. */
export function columns(l: Layout, show: { video: boolean; panel: boolean }, total: number): { video: number; panel: number } {
  const video = show.video ? Math.round(clamp(l.video * total, SIDE_MIN, videoMax(show.panel, total))) : 0;
  const auto = show.video ? Math.min(video, total - video - TEXT_ROOM) : 320;
  const panel = show.panel ? Math.round(clamp(l.panelW ?? auto, SIDE_MIN, Math.max(SIDE_MIN, total - video - TEXT_MIN))) : 0;
  return { video, panel };
}
/** The widest the video column can get beside the text (and a docked panel). */
export const videoMax = (panel: boolean, total: number) => Math.max(SIDE_MIN, total - TEXT_MIN - (panel ? SIDE_MIN : 0));

/** Keep a floating panel whole and inside the window. */
export function holdBox(b: Box, W: number, H: number): Box {
  const w = clamp(b.w, Math.min(BOX_MIN.w, W), W), h = clamp(b.h, Math.min(BOX_MIN.h, H), H);
  return { x: clamp(b.x, 0, W - w), y: clamp(b.y, 0, H - h), w, h };
}

/** Drag an edge or corner ("n", "se", ...) by (dx, dy): the opposite side stays put. */
export function resizeBox(b: Box, edge: string, dx: number, dy: number, W: number, H: number): Box {
  let { x, y, w, h } = b;
  if (edge.includes('e')) w = clamp(w + dx, BOX_MIN.w, W - x);
  if (edge.includes('s')) h = clamp(h + dy, BOX_MIN.h, H - y);
  if (edge.includes('w')) { const r = x + w; x = clamp(x + dx, 0, r - BOX_MIN.w); w = r - x; }
  if (edge.includes('n')) { const bt = y + h; y = clamp(y + dy, 0, bt - BOX_MIN.h); h = bt - y; }
  return { x, y, w, h };
}

export function loadLayout(store: KV): Layout {
  let raw: Partial<Layout> = {};
  try { raw = JSON.parse(store.getItem(KEY) ?? '{}') ?? {}; } catch { /* start fresh */ }
  const num = (v: unknown, d: number, lo: number, hi: number) =>
    typeof v === 'number' && Number.isFinite(v) ? clamp(v, lo, hi) : d;
  const box = raw.float;
  const size = raw.floatSize;
  const D = LAYOUT_DEFAULT;
  return {
    video: num(raw.video, D.video, 0.1, 0.9),
    panelW: typeof raw.panelW === 'number' ? num(raw.panelW, 320, SIDE_MIN, 2000) : null,
    float: box && [box.x, box.y, box.w, box.h].every(Number.isFinite) ? { x: box.x, y: box.y, w: box.w, h: box.h } : null,
    floatSize: { w: num(size?.w, D.floatSize.w, BOX_MIN.w, 4000), h: num(size?.h, D.floatSize.h, BOX_MIN.h, 4000) },
    text: num(raw.text, D.text, TEXT_ZOOM.min, TEXT_ZOOM.max),
  };
}

export function saveLayout(store: KV, l: Layout): void {
  store.setItem(KEY, JSON.stringify(l));
}

/** Picture zoom inside its frame; x and y move its centre, in px. */
export interface Zoom { z: number; x: number; y: number }

/** Zoom by `factor`, keeping what's under (px, py) (measured from the frame's centre) where it is. */
export function zoomAt(v: Zoom, factor: number, px: number, py: number, w: number, h: number): Zoom {
  const z = clamp(v.z * factor, 1, 8);
  const k = z / v.z;
  return holdIn({ z, x: px - (px - v.x) * k, y: py - (py - v.y) * k }, w, h);
}

/** Never let the picture be dragged out of its frame. */
export function holdIn(v: Zoom, w: number, h: number): Zoom {
  const mx = ((v.z - 1) * w) / 2, my = ((v.z - 1) * h) / 2;
  return { z: v.z, x: clamp(v.x, -mx, mx), y: clamp(v.y, -my, my) };
}
