import type { Range } from '../types';
import { nextKept, planSchedule, sourceAt, type Entry } from './schedule';

const CHUNK_SECONDS = 10;
const LOOKAHEAD_SECONDS = 25; // keep this much decoded audio ahead; older buffers are released

type Fetcher = (start: number, end: number) => Promise<ArrayBuffer>;

/**
 * Gapless playback of kept ranges. Short PCM chunks are fetched from the backend, decoded at the source
 * sample rate and scheduled back to back on the AudioContext clock, so cuts are seamless and memory stays
 * bounded on 90-minute files. The audio clock is the master clock for the UI and video.
 */
export class PlaybackEngine {
  private ctx: AudioContext | null = null;
  private gain: GainNode | null = null;
  private ranges: Range[] = [];
  private plan: Entry[] = [];
  private next = 0; // next plan index to schedule
  private t0 = 0; // ctx time at which outStart 0 plays
  private sources: AudioBufferSourceNode[] = [];
  private pending = new Map<number, Promise<AudioBuffer | null>>();
  private timer: number | null = null;
  private generation = 0;
  private position = 0; // source sample while paused
  private stopAt = Infinity;
  private loading = false; // true until the first chunk of a new plan is scheduled (clock not started)
  playing = false;
  volume = 1;

  onState: (playing: boolean) => void = () => {};
  onEnded: () => void = () => {};
  onError: (message: string) => void = () => {};

  constructor(private sampleRate: number, private totalSamples: number, private fetchChunk: Fetcher) {}

  setRanges(ranges: Range[]) {
    this.ranges = ranges;
    if (this.playing) this.play(this.currentSample, this.stopAt);
  }

  get currentSample(): number {
    // While the first chunk of a (re)started plan loads, t0 still belongs to the previous plan.
    if (!this.playing || !this.ctx || this.loading) return this.position;
    const out = Math.max(0, (this.ctx.currentTime - this.t0) * this.sampleRate);
    return sourceAt(this.plan, Math.floor(out));
  }

  seek(sample: number) {
    sample = Math.max(0, Math.min(sample, this.totalSamples));
    if (this.playing) this.play(sample, this.stopAt);
    else this.position = sample;
  }

  async play(from = this.position, stopAt = Infinity) {
    this.halt();
    const gen = ++this.generation;
    this.stopAt = stopAt;
    from = nextKept(this.ranges, from);
    if (from >= this.totalSamples || (this.ranges.length && from >= this.ranges[this.ranges.length - 1][1])) {
      from = nextKept(this.ranges, 0); // at the end: start over
    }
    this.position = from;
    if (!this.ctx) {
      this.ctx = new AudioContext({ sampleRate: this.sampleRate, latencyHint: 'playback' });
      this.gain = this.ctx.createGain();
      this.gain.connect(this.ctx.destination);
    }
    this.loading = true;
    if (this.ctx.state === 'suspended') await this.ctx.resume();
    if (gen !== this.generation) return; // a newer play/seek/pause happened while resuming
    this.gain!.gain.value = this.volume;
    this.plan = planSchedule(this.ranges, from, CHUNK_SECONDS * this.sampleRate, stopAt);
    this.next = 0;
    if (!this.plan.length) { this.loading = false; return; }
    this.playing = true;
    this.onState(true);
    // Wait for the first chunk so the clock starts exactly when audio does.
    const first = await this.load(0);
    if (gen !== this.generation) return;
    if (!first) return this.fail();
    this.t0 = this.ctx.currentTime + 0.04;
    this.loading = false;
    this.start(0, first);
    this.next = 1;
    this.pump();
    this.timer = globalThis.setInterval(() => this.pump(), 200) as unknown as number;
  }

  /** Audio couldn't be loaded (e.g. the media file moved): stop instead of "playing" silence. */
  private fail() {
    this.halt();
    this.onState(false);
    this.onError("Couldn't load audio for playback. If the media file moved, relink it from the start screen.");
  }

  pause() {
    if (!this.playing && !this.loading) return;
    this.position = this.currentSample;
    this.halt();
    this.onState(false);
  }

  toggle() {
    if (this.playing) this.pause(); else this.play(this.position);
  }

  setVolume(v: number) {
    this.volume = v;
    if (this.gain) this.gain.gain.value = v;
  }

  dispose() {
    this.halt();
    this.ctx?.close();
    this.ctx = null;
  }

  // ---------- internals ----------
  private halt() {
    this.generation++;
    this.loading = false;
    if (this.timer !== null) clearInterval(this.timer);
    this.timer = null;
    for (const s of this.sources) {
      s.onended = null;
      try { s.stop(); } catch { /* already stopped */ }
      s.disconnect();
    }
    this.sources = [];
    this.pending.clear();
    this.playing = false;
  }

  private load(i: number): Promise<AudioBuffer | null> {
    let p = this.pending.get(i);
    if (!p) {
      const e = this.plan[i];
      const ctx = this.ctx!;
      p = this.fetchChunk(e.srcStart, e.srcEnd)
        .then((buf) => ctx.decodeAudioData(buf))
        .catch(() => null);
      this.pending.set(i, p);
    }
    return p;
  }

  private start(i: number, buffer: AudioBuffer) {
    const ctx = this.ctx!;
    const src = ctx.createBufferSource();
    src.buffer = buffer;
    src.connect(this.gain!);
    const when = this.t0 + this.plan[i].outStart / this.sampleRate;
    src.start(Math.max(when, ctx.currentTime));
    const isLast = i === this.plan.length - 1;
    src.onended = () => {
      this.sources = this.sources.filter((s) => s !== src);
      src.disconnect();
      if (isLast && this.playing) {
        this.position = this.plan[i].srcEnd;
        this.halt();
        this.onState(false);
        this.onEnded();
      }
    };
    this.sources.push(src);
  }

  private pump() {
    if (!this.playing || !this.ctx) return;
    const gen = this.generation;
    const now = (this.ctx.currentTime - this.t0) * this.sampleRate;
    const horizon = now + LOOKAHEAD_SECONDS * this.sampleRate;
    // Prefetch the next two chunks, schedule those that are ready, in order.
    for (let k = this.next; k < Math.min(this.plan.length, this.next + 2); k++) {
      if (this.plan[k].outStart < horizon) this.load(k);
    }
    const i = this.next;
    if (i >= this.plan.length || this.plan[i].outStart >= horizon) return;
    this.next++;
    this.load(i).then((buf) => {
      this.pending.delete(i);
      if (gen !== this.generation) return;
      if (!buf) return this.fail();
      this.start(i, buf);
      this.pump();
    });
  }
}

export async function fetchPcm(url: string): Promise<ArrayBuffer> {
  const r = await fetch(url);
  if (!r.ok) throw new Error(`audio ${r.status}`);
  return r.arrayBuffer();
}
