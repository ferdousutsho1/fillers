import { describe, expect, it } from 'vitest';
import { holdStep, hotkey, loadPanelPrefs, savePanelPrefs, type Panel } from './panels';

const all: Panel[] = ['side', 'text', 'video', 'timeline'];

describe('hotkey', () => {
  it('play and deselect work in every panel', () => {
    for (const p of all) {
      expect(hotkey(' ', p, true, 1)).toEqual({ do: 'play' });
      expect(hotkey('Escape', p, false, 1)).toEqual({ do: 'escape' });
    }
  });
  it('arrows step frames on the waveform and seconds in the text and video', () => {
    expect(hotkey('ArrowLeft', 'timeline', false, 1)).toEqual({ do: 'frames', by: -1 });
    expect(hotkey('ArrowRight', 'timeline', false, 5)).toEqual({ do: 'frames', by: 5 });
    expect(hotkey('ArrowRight', 'text', false, 5)).toEqual({ do: 'seconds', by: 1 });
    expect(hotkey('ArrowLeft', 'video', false, 5)).toEqual({ do: 'seconds', by: -1 });
  });
  it('Delete cuts only from the text and the waveform', () => {
    expect(hotkey('Delete', 'text', false, 1)).toEqual({ do: 'delete' });
    expect(hotkey('Backspace', 'timeline', false, 1)).toEqual({ do: 'delete' });
    expect(hotkey('Delete', 'video', false, 1)).toBeNull();
    expect(hotkey('Delete', 'side', false, 1)).toBeNull();
  });
  it('the Fillers panel steps through matches and never moves the playhead by itself', () => {
    expect(hotkey('ArrowDown', 'side', true, 1)).toEqual({ do: 'match', by: 1 });
    expect(hotkey('Delete', 'side', true, 1)).toEqual({ do: 'removeFiller' });
    expect(hotkey('ArrowLeft', 'side', true, 1)).toBeNull();
    expect(hotkey('L', 'side', true, 1)).toBeNull();
    expect(hotkey('ArrowDown', 'side', false, 1)).toBeNull();
  });
});

describe('preferences', () => {
  const store = (v: string | null = null) => ({ v, getItem() { return this.v; }, setItem(_: string, x: string) { this.v = x; } });
  it('start on click and one frame, and are remembered', () => {
    expect(loadPanelPrefs(store())).toEqual({ activateOn: 'click', frameStep: 1 });
    const s = store();
    savePanelPrefs(s, { activateOn: 'hover', frameStep: 7 });
    expect(loadPanelPrefs(s)).toEqual({ activateOn: 'hover', frameStep: 7 });
  });
  it('survive nonsense', () => {
    expect(loadPanelPrefs(store('{"activateOn":3,"frameStep":"x"}'))).toEqual({ activateOn: 'click', frameStep: 1 });
    expect([holdStep(0), holdStep(2.4), holdStep(999), holdStep(NaN)]).toEqual([1, 2, 30, 1]);
  });
});
