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
  createGain() { return { gain: { value: 1 }, connect() {} }; }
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
