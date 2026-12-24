import { api } from '../api';
import { app } from '../app.svelte';
import { PlaybackEngine, fetchPcm } from './engine';

/** Reactive wrapper around the engine for the current project; a rAF loop publishes the position. */
class Player {
  playing = $state(false);
  sample = $state(0);
  private engine: PlaybackEngine | null = null;
  private projectId: string | null = null;
  private raf = 0;
  private places = new Map<string, number>(); // where each project's playhead was left
  private listeners = new Set<(sample: number) => void>();

  attach() {
    const p = app.project;
    if (!p) return this.detach();
    if (this.projectId === p.id && this.engine) return;
    this.detach();
    this.projectId = p.id;
    const id = p.id;
    this.engine = new PlaybackEngine(p.media.sample_rate, p.media.total_samples,
      (s, e) => fetchPcm(api.audioUrl(id, s, e)));
    this.engine.onState = (on) => {
      this.playing = on;
      if (on) this.loop(); else this.sample = this.engine?.currentSample ?? 0;
    };
    this.engine.onError = (msg) => app.toast(msg, 'error', undefined, 8000);
    this.engine.setSegments(app.segments);
    this.sample = 0;
    const left = this.places.get(id);
    if (left) this.seek(Math.min(left, p.media.total_samples));
  }

  detach() {
    cancelAnimationFrame(this.raf);
    if (this.projectId) this.places.set(this.projectId, this.current());
    this.engine?.dispose();
    this.engine = null;
    this.projectId = null;
    this.playing = false;
  }

  setRanges() {
    this.engine?.setSegments(app.segments);
  }

  toggle() { this.engine?.toggle(); }
  play(from?: number, stopAt?: number) { this.engine?.play(from ?? this.sample, stopAt); }
  pause() { this.engine?.pause(); }

  seek(sample: number) {
    this.engine?.seek(sample);
    this.sample = sample;
    this.emit();
  }

  /** Audition a source span with context, e.g. a filler match: from `start - pre` to `end + post`. */
  audition(start: number, end: number, pre = 1, post = 1) {
    const sr = app.sampleRate;
    this.engine?.play(Math.max(0, start - pre * sr), end + post * sr);
  }

  nudge(seconds: number) {
    this.seek(Math.max(0, Math.min(app.totalSamples, this.current() + seconds * app.sampleRate)));
  }

  current(): number {
    return this.engine?.currentSample ?? this.sample;
  }

  onTick(fn: (sample: number) => void) {
    this.listeners.add(fn);
    return () => this.listeners.delete(fn);
  }

  /** Tell listeners the position again (the words under it changed). */
  refresh() {
    this.sample = this.current();
    this.emit();
  }

  private emit() {
    for (const fn of this.listeners) fn(this.sample);
  }

  private loop = () => {
    if (!this.engine || !this.playing) return;
    this.sample = this.engine.currentSample;
    this.emit();
    this.raf = requestAnimationFrame(this.loop);
  };
}

export const player = new Player();
