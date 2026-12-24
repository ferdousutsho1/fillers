import { describe, expect, it } from 'vitest';
import { LAYOUT_DEFAULT, columns, holdBox, holdIn, loadLayout, resizeBox, saveLayout, zoomAt } from './layout';

const kv = () => {
  const m = new Map<string, string>();
  return { getItem: (k: string) => m.get(k) ?? null, setItem: (k: string, v: string) => void m.set(k, v) };
};

describe('layout', () => {
  const both = { video: true, panel: true };
  it('gives the panel about the video\'s width, as long as the text keeps room', () => {
    expect(columns(LAYOUT_DEFAULT, both, 2400)).toEqual({ video: 960, panel: 920 });
    expect(columns({ ...LAYOUT_DEFAULT, video: 0.34 }, both, 1900)).toEqual({ video: 646, panel: 646 });
    expect(columns({ ...LAYOUT_DEFAULT, panelW: 300 }, both, 1900)).toEqual({ video: 760, panel: 300 });
    expect(columns(LAYOUT_DEFAULT, { video: false, panel: true }, 1900)).toEqual({ video: 0, panel: 320 });
    expect(columns(LAYOUT_DEFAULT, { video: true, panel: false }, 1900)).toEqual({ video: 760, panel: 0 });
  });
  it('keeps every column usable in a small window', () => {
    for (const total of [900, 1000, 1280]) {
      const c = columns({ ...LAYOUT_DEFAULT, video: 0.9, panelW: 1500 }, both, total);
      expect(c.panel).toBeGreaterThanOrEqual(250);
      expect(total - c.video - c.panel).toBeGreaterThanOrEqual(340);
    }
  });
  it('a floating panel stays inside the window', () => {
    expect(holdBox({ x: -50, y: 900, w: 400, h: 500 }, 1200, 800)).toEqual({ x: 0, y: 300, w: 400, h: 500 });
    expect(holdBox({ x: 700, y: 10, w: 2000, h: 2000 }, 1200, 800)).toEqual({ x: 0, y: 0, w: 1200, h: 800 });
  });
  it('resizing by one side leaves the opposite side where it is', () => {
    const b = { x: 100, y: 100, w: 400, h: 400 };
    expect(resizeBox(b, 'se', 50, -30, 1200, 800)).toEqual({ x: 100, y: 100, w: 450, h: 370 });
    expect(resizeBox(b, 'nw', 40, 20, 1200, 800)).toEqual({ x: 140, y: 120, w: 360, h: 380 });
    expect(resizeBox(b, 'w', 999, 0, 1200, 800)).toEqual({ x: 240, y: 100, w: 260, h: 400 });
    expect(resizeBox(b, 'e', 9999, 0, 1200, 800)).toEqual({ x: 100, y: 100, w: 1100, h: 400 });
  });
  it('is remembered, and survives junk', () => {
    const s = kv();
    expect(loadLayout(s)).toEqual(LAYOUT_DEFAULT);
    const l = { video: 0.3, panelW: 400, float: { x: 5, y: 6, w: 400, h: 300 }, floatSize: { w: 400, h: 300 }, text: 1.2 };
    saveLayout(s, l);
    expect(loadLayout(s)).toEqual(l);
    s.setItem('fillers-layout', '{"video":"x","text":99,"panel":320,"float":{"x":1}}');
    expect(loadLayout(s)).toEqual({ ...LAYOUT_DEFAULT, text: 2.5 });
    s.setItem('fillers-layout', 'null');
    expect(loadLayout(s)).toEqual(LAYOUT_DEFAULT);
  });
});

describe('picture zoom', () => {
  it('keeps the point under the pointer still', () => {
    const a = { z: 1, x: 0, y: 0 };
    const b = zoomAt(a, 2, 50, -30, 400, 300);
    expect((50 - b.x) / b.z).toBeCloseTo((50 - a.x) / a.z);
    expect((-30 - b.y) / b.z).toBeCloseTo((-30 - a.y) / a.z);
  });
  it('comes back to the centre when zoomed out, and stays in its frame', () => {
    const out = zoomAt({ z: 2, x: 200, y: 100 }, 0.1, 0, 0, 400, 300);
    expect([out.z, Math.abs(out.x), Math.abs(out.y)]).toEqual([1, 0, 0]);
    expect(holdIn({ z: 2, x: 999, y: -999 }, 400, 300)).toEqual({ z: 2, x: 200, y: -150 });
  });
});
