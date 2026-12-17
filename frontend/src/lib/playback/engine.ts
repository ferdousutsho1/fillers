import type { Seg } from '../timeline/map';
import type { Range } from '../types';
import { fadeTimes, nextKept, planSchedule, sourceAt, toSegs, type Entry } from './schedule';

const CHUNK_SECONDS = 10;
const DECLICK_SECONDS = 0.002; // matches the WAV export's inner fades at plain joins
const LOOKAHEAD_SECONDS = 25; // keep this much decoded audio ahead; older buffers are released

type Fetcher = (start: number, end: number) => Promise<ArrayBuffer>;

/**
 * Gapless playback of the output plan (kept audio, muted parts, crossfades). Short PCM chunks are fetched from the backend, decoded at the source
 * sample rate and scheduled back to back on the AudioContext clock, so cuts are seamless and memory stays
 * bounded on 90-minute files. The audio clock is the master clock for the UI and video.
 */
export class PlaybackEngine {
  private ctx: AudioContext | null = null;
  private gain: GainNode | null = null;
  private segs: Seg[] = [];
  private endTimer: number | null = null; // ends playback when the plan finishes on a muted part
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

  setSegments(segs: Seg[]) {
    this.segs = segs;
    if (this.playing) this.play(this.currentSample, this.stopAt);
  }

  /** Plain kept ranges (an all-plain plan). */
  setRanges(ranges: Range[]) {
    this.setSegments(toSegs(ranges));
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
    from = nextKept(this.segs, from);
    if (from >= this.totalSamples || (this.segs.length && from >= this.segs[this.segs.length - 1].end)) {
      from = nextKept(this.segs, 0); // at the end: start over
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
    this.plan = planSchedule(this.segs, from, CHUNK_SECONDS * this.sampleRate, stopAt,
      Math.round(DECLICK_SECONDS * this.sampleRate));
    this.next = 0;
    if (!this.plan.length) { this.loading = false; return; }
    this.playing = true;
    this.onState(true);
    // Wait for the first chunk so the clock starts exactly when audio does (a muted start needs none).
    const first = this.plan[0].muted ? null : await this.load(0);
    if (gen !== this.generation) return;
    if (!first && !this.plan[0].muted) return this.fail();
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
    if (this.endTimer !== null) clearTimeout(this.endTimer);
    this.endTimer = null;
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
      p = this.fetchChunk(e.srcStart - e.leadIn, e.srcEnd + e.tailOut)
        .then((buf) => ctx.decodeAudioData(buf))
        .catch(() => null);
      this.pending.set(i, p);
    }
    return p;
  }

  private start(i: number, buffer: AudioBuffer | null) {
    const ctx = this.ctx!;
    const e = this.plan[i];
    const sr = this.sampleRate;
    const isLast = i === this.plan.length - 1;
    const finish = () => {
      if (isLast && this.playing) {
        this.position = e.srcEnd;
        this.halt();
        this.onState(false);
        this.onEnded();
      }
    };
    if (e.muted || !buffer) {
      // Silence: nothing to play; the clock simply runs. Finish the plan on time if this is the end.
      if (isLast) {
        const endAt = this.t0 + (e.outStart + e.srcEnd - e.srcStart) / sr;
        this.endTimer = globalThis.setTimeout(finish, Math.max(0, (endAt - ctx.currentTime) * 1000)) as unknown as number;
      }
      return;
    }
    const src = ctx.createBufferSource();
    src.buffer = buffer;
    let out: AudioNode = this.gain!;
    const when = this.t0 + (e.outStart - e.leadIn) / sr;
    if (e.fadeIn || e.fadeOut) {
      // Equal-power crossfade, centred on the join, matching the WAV export.
      const g = ctx.createGain();
      g.connect(this.gain!);
      out = g;
      const f = fadeTimes(e, this.t0, sr);
      if (f.in) g.gain.setValueCurveAtTime(fadeCurve(e.fadeIn, true), f.in.start, f.in.duration);
      if (f.out) g.gain.setValueCurveAtTime(fadeCurve(e.fadeOut, false), f.out.start, f.out.duration);
    } else if (e.declickIn || e.declickOut) {
      // A plain join: a 2 ms ramp either side, the same as the WAV export, so a cut never clicks.
      const g = ctx.createGain();
      g.connect(this.gain!);
      out = g;
      const begin = this.t0 + e.outStart / sr;
      const end = begin + (e.srcEnd - e.srcStart) / sr;
      if (e.declickIn) {
        g.gain.setValueAtTime(0, begin);
        g.gain.linearRampToValueAtTime(1, begin + e.declickIn / sr);
      }
      if (e.declickOut) {
        g.gain.setValueAtTime(1, end - e.declickOut / sr);
        g.gain.linearRampToValueAtTime(0, end);
      }
    }
    src.connect(out);
    src.start(Math.max(when, ctx.currentTime));
    src.onended = () => {
      this.sources = this.sources.filter((s) => s !== src);
      src.disconnect();
      if (out !== this.gain) out.disconnect();
      finish();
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
      if (this.plan[k].outStart < horizon && !this.plan[k].muted) this.load(k);
    }
    const i = this.next;
    if (i >= this.plan.length || this.plan[i].outStart >= horizon) return;
    this.next++;
    if (this.plan[i].muted) {
      this.start(i, null);
      this.pump();
      return;
    }
    this.load(i).then((buf) => {
      this.pending.delete(i);
      if (gen !== this.generation) return;
      if (!buf) return this.fail();
      this.start(i, buf);
      this.pump();
    });
  }
}

/** Equal-power fade curve over n samples (in: sin, out: cos), sampled densely enough for Web Audio. */
function fadeCurve(n: number, fadeIn: boolean): Float32Array {
  const len = Math.max(2, Math.min(n, 512));
  const c = new Float32Array(len);
  for (let k = 0; k < len; k++) {
    const t = (k + 0.5) / len;
    c[k] = fadeIn ? Math.sin((t * Math.PI) / 2) : Math.cos((t * Math.PI) / 2);
  }
  return c;
}

export async function fetchPcm(url: string): Promise<ArrayBuffer> {
  const r = await fetch(url);
  if (!r.ok) throw new Error(`audio ${r.status}`);
  return r.arrayBuffer();
}
