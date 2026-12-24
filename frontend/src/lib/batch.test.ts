import { describe, expect, it } from 'vitest';
import { afterClose, batchPlan, money, parseTabs, scribeCost, type Tab } from './batch';

const tab = (id: string, o: Partial<Tab> = {}): Tab => ({ id, name: id, duration: 1800, transcribed: false, missing: false, ...o });
const idle = () => false;
const ids = (p: { run: Tab[] }) => p.run.map((t) => t.id);

describe('Transcribe All', () => {
  const tabs = [tab('a'), tab('b', { transcribed: true }), tab('c'), tab('gone', { missing: true })];
  it('skips transcribed projects and ones without their file', () => {
    const p = batchPlan(tabs, {}, idle);
    expect(ids(p)).toEqual(['a', 'c']);
    expect(p.seconds).toBe(3600);
    expect(p.cost).toBeCloseTo(0.2);
  });
  it('runs what is ticked by hand and leaves out what is unticked', () => {
    expect(ids(batchPlan(tabs, { b: true, c: false, gone: true }, idle))).toEqual(['a', 'b']);
  });
  it('never starts a project that is already working', () => {
    expect(ids(batchPlan(tabs, {}, (id) => id === 'a'))).toEqual(['c']);
  });
});

describe('price', () => {
  it('is per second of audio and never shows a charge as free', () => {
    expect(money(scribeCost(72.384))).toBe('$0.004');
    expect(money(scribeCost(3600))).toBe('$0.20');
    expect(money(scribeCost(3600 * 7.5))).toBe('$1.50');
    expect(money(scribeCost(2))).toBe('under $0.001');
    expect(money(0)).toBe('$0.00');
  });
});

describe('tabs', () => {
  const tabs = [tab('a'), tab('b'), tab('c')];
  it('closing shows the next tab, or the last, or none', () => {
    expect(afterClose(tabs, 'a')).toBe('b');
    expect(afterClose(tabs, 'c')).toBe('b');
    expect(afterClose([tab('a')], 'a')).toBe(null);
  });
  it('are remembered, and survive junk', () => {
    expect(parseTabs(JSON.stringify(tabs))).toEqual(tabs);
    expect(parseTabs(JSON.stringify([tabs[0], tabs[0], { id: 3 }, null]))).toEqual([tabs[0]]);
    expect(parseTabs('{')).toEqual([]);
    expect(parseTabs(null)).toEqual([]);
  });
});
