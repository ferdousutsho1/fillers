/** Which section of the editor is active, and what the keys do there. */
import { clamp } from './layout';

export type Panel = 'side' | 'text' | 'video' | 'timeline';
/** How a panel becomes the active one: by clicking in it, or just by pointing at it. */
export type ActivateOn = 'click' | 'hover';

export type Action =
  | { do: 'play' | 'pause' | 'delete' | 'escape' | 'removeFiller' }
  | { do: 'seconds' | 'frames' | 'match'; by: number };

/** A key pressed without Ctrl. Playing and deselecting work everywhere; the rest only where it makes sense. */
export function hotkey(key: string, panel: Panel, fillers: boolean, frames: number): Action | null {
  const k = key.length === 1 ? key.toLowerCase() : key;
  if (k === ' ') return { do: 'play' };
  if (k === 'Escape') return { do: 'escape' };
  if (panel === 'side') {
    if (!fillers) return null;
    if (k === 'ArrowUp' || k === 'ArrowDown') return { do: 'match', by: k === 'ArrowUp' ? -1 : 1 };
    return k === 'Delete' || k === 'Backspace' ? { do: 'removeFiller' } : null;
  }
  if (k === 'k') return { do: 'pause' };
  if (k === 'j' || k === 'l') return { do: 'seconds', by: k === 'j' ? -5 : 5 };
  if (k === 'ArrowLeft' || k === 'ArrowRight') {
    const sign = k === 'ArrowLeft' ? -1 : 1;
    return panel === 'timeline' ? { do: 'frames', by: sign * frames } : { do: 'seconds', by: sign };
  }
  if ((k === 'Delete' || k === 'Backspace') && panel !== 'video') return { do: 'delete' };
  return null;
}

export const STEP_MAX = 30;
export const holdStep = (n: number) => (Number.isFinite(n) ? clamp(Math.round(n), 1, STEP_MAX) : 1);

export interface PanelPrefs { activateOn: ActivateOn; frameStep: number }
const KEY = 'fillers-panels';
interface KV { getItem(k: string): string | null; setItem(k: string, v: string): void }

export function loadPanelPrefs(store: KV): PanelPrefs {
  let raw: Partial<PanelPrefs> = {};
  try { raw = JSON.parse(store.getItem(KEY) ?? '{}') ?? {}; } catch { /* start fresh */ }
  return { activateOn: raw.activateOn === 'hover' ? 'hover' : 'click', frameStep: holdStep(Number(raw.frameStep ?? 1)) };
}
export const savePanelPrefs = (store: KV, p: PanelPrefs) => store.setItem(KEY, JSON.stringify(p));
