import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { PlaybackEngine } from './engine';

const SR = 48000;

class FakeSource {
  buffer: unknown = null;
  onended: (() => void) | null = null;
  started: number | null = null;
  connect() {}
  disconnect() {}
  start(when: number) { this.started = when; }
  stop() {}
}

class FakeCtx {
  static last: FakeCtx;
  currentTime = 0;
  state = 'running';
  destination = {};
  sources: FakeSource[] = [];
  constructor() { FakeCtx.last = this; }
  async resume() {}
  close() {}
  gains: { curves: [Float32Array, number, number][] }[] = [];
  createGain() {
    const g = { gain: { value: 1, curves: [] as [Float32Array, number, number][], setValueCurveAtTime(c: Float32Array, t: number, d: number) { g.gain.curves.push([c, t, d]); }, ramps: [] as [number, number][], setValueAtTime(v: number, t: number) { g.gain.ramps.push([v, t]); }, linearRampToValueAtTime(v: number, t: number) { g.gain.ramps.push([v, t]); } }, connect() {} };
    this.gains.push(g.gain);
    return g;
  }
  createBufferSource() { const s = new FakeSource(); this.sources.push(s); return s; }
  async decodeAudioData(buf: ArrayBuffer) { return { length: buf.byteLength }; }
}

/** A fetcher whose chunks resolve (or fail) only when the test says so. */
function controlledFetch() {
  const pending: { start: number; resolve: (b: ArrayBuffer) => void; reject: (e: Error) => void }[] = [];
  const fetch = (start: number, end: number) =>
    new Promise<ArrayBuffer>((resolve, reject) => pending.push({ start, resolve, reject: () => reject(new Error('x')) }));
  return { fetch, pending };
}

const flush = () => new Promise((r) => setTimeout(r, 0));

beforeEach(() => {
  vi.stubGlobal('AudioContext', FakeCtx);
});
afterEach(() => vi.unstubAllGlobals());

describe('PlaybackEngine', () => {
  it('keeps the clock at the restart position while the first chunk loads', async () => {
    const f = controlledFetch();
    const e = new PlaybackEngine(SR, 600 * SR, f.fetch);
    e.setRanges([[0, 600 * SR]]);
    e.play(0);
    await flush();
    f.pending[0].resolve(new ArrayBuffer(8));
    await flush(); await flush();
    FakeCtx.last.currentTime = 60;
    const at = e.currentSample;
    expect(Math.abs(at - 60 * SR)).toBeLessThan(SR);

    e.setRanges([[0, 10 * SR], [20 * SR, 600 * SR]]); // an edit while playing restarts playback
    await flush();
    // first chunk of the new plan has not arrived yet
    expect(Math.abs(e.currentSample - at)).toBeLessThan(SR);
    e.dispose();
  });

  it('stops and reports when audio cannot be loaded', async () => {
    const f = controlledFetch();
    const e = new PlaybackEngine(SR, 10 * SR, f.fetch);
    const states: boolean[] = [];
    const errors: string[] = [];
    e.onState = (p) => states.push(p);
    e.onError = (m) => errors.push(m);
    e.setRanges([[0, 10 * SR]]);
    e.play(0);
    await flush();
    f.pending[0].reject(new Error('404'));
    await flush(); await flush();
    expect(e.playing).toBe(false);
    expect(states[states.length - 1]).toBe(false);
    expect(errors.length).toBe(1);
    e.dispose();
  });
});

describe('PlaybackEngine with cut styles', () => {
  const seg = (start: number, end: number, o: Partial<{ muted: boolean; fadeIn: number; fadeOut: number }> = {}) =>
    ({ start, end, muted: false, fadeIn: 0, fadeOut: 0, ...o });

  it('never fetches muted audio', async () => {
    const f = controlledFetch();
    const e = new PlaybackEngine(SR, 3 * SR, f.fetch);
    e.setSegments([seg(0, SR), seg(SR, 2 * SR, { muted: true }), seg(2 * SR, 3 * SR)]);
    e.play(0);
    await flush();
    f.pending[0].resolve(new ArrayBuffer(8));
    for (let k = 0; k < 6; k++) await flush();
    expect(f.pending.map((p) => p.start)).toEqual([0, 2 * SR]);
  });

  it('a crossfaded entry fetches its lead-in and starts that much early with a fade curve', async () => {
    const f = controlledFetch();
    const e = new PlaybackEngine(SR, 3 * SR, f.fetch);
    e.setSegments([seg(0, SR, { fadeOut: 100 }), seg(2 * SR, 3 * SR, { fadeIn: 100 })]);
    e.play(0);
    await flush();
    f.pending[0].resolve(new ArrayBuffer(8));
    for (let k = 0; k < 6; k++) await flush();
    expect(f.pending[1].start).toBe(2 * SR - 50);
    f.pending[1].resolve(new ArrayBuffer(8));
    for (let k = 0; k < 6; k++) await flush();
    const ctx = FakeCtx.last;
    const t0 = ctx.sources[0].started!;
    expect(ctx.sources[1].started! - t0).toBeCloseTo((SR - 50) / SR, 6);
    const curves = ctx.gains.flatMap((g) => g.curves);
    expect(curves.length).toBe(2); // fade out on the first, fade in on the second
    expect(curves.every(([, , d]) => Math.abs(d - 100 / SR) < 1e-9)).toBe(true);
  });

  it('starting inside a muted segment runs the clock from there', async () => {
    const f = controlledFetch();
    const e = new PlaybackEngine(SR, 3 * SR, f.fetch);
    e.setSegments([seg(0, SR), seg(SR, 2 * SR, { muted: true }), seg(2 * SR, 3 * SR)]);
    e.seek(1.5 * SR);
    e.play();
    for (let k = 0; k < 4; k++) await flush();
    expect(e.playing).toBe(true);
    FakeCtx.last.currentTime += 0.24; // t0 is currentTime + 0.04
    expect(Math.abs(e.currentSample - 1.7 * SR)).toBeLessThan(SR / 100);
  });
});
