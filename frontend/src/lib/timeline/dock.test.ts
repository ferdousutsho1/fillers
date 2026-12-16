import { describe, expect, it } from 'vitest';
import { DOCK_DEFAULT, DOCK_MIN, clampDock, loadDock, saveDock } from './dock';

describe('dock height', () => {
  it('clamps between the minimum and 60% of the window', () => {
    expect(clampDock(10, 1000)).toBe(DOCK_MIN);
    expect(clampDock(900, 1000)).toBe(600);
    expect(clampDock(300, 1000)).toBe(300);
  });

  it('loads the saved height, or the default', () => {
    const store = new Map<string, string>();
    const s = { getItem: (k: string) => store.get(k) ?? null, setItem: (k: string, v: string) => void store.set(k, v) };
    expect(loadDock(s, 1000)).toBe(DOCK_DEFAULT);
    saveDock(s, 333.6);
    expect(loadDock(s, 1000)).toBe(334);
    saveDock(s, 999);
    expect(loadDock(s, 800)).toBe(480); // re-clamped to a smaller window
    s.setItem('fillers-dock-h', 'junk');
    expect(loadDock(s, 1000)).toBe(DOCK_DEFAULT);
  });
});
