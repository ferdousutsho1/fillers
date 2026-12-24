/** Timeline (dock) height: dragged from its top border or changed with Shift+scroll, remembered. */
export const DOCK_MIN = 140;
export const DOCK_DEFAULT = 190;
const KEY = 'fillers-dock-h';

interface KV { getItem(k: string): string | null; setItem(k: string, v: string): void }

export function clampDock(h: number, windowH: number): number {
  return Math.round(Math.max(DOCK_MIN, Math.min(h, windowH * 0.6)));
}

export function loadDock(store: KV, windowH: number): number {
  const v = Number(store.getItem(KEY));
  return clampDock(Number.isFinite(v) && v > 0 ? v : DOCK_DEFAULT, windowH);
}

export function saveDock(store: KV, h: number): void {
  store.setItem(KEY, String(Math.round(h)));
}
