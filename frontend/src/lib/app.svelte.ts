import { api, ApiError, waitJob } from './api';
import { nextTheme, resolveTheme, type ThemePref } from './theme';
import { parseSegments, TimeMap, type Seg } from './timeline/map';
import type { AppConfig, CutStyle, EditView, FillerGroup, JobStatus, Project, Range } from './types';

export type Screen = 'start' | 'editor' | 'settings' | 'models';

export interface Toast {
  id: number;
  text: string;
  kind: 'info' | 'error' | 'success';
  action?: { label: string; run: () => void };
}

class AppState {
  screen = $state<Screen>('start');
  prevScreen: Screen = 'start';
  config = $state<AppConfig | null>(null);
  themePref = $state<ThemePref>((localStorage.getItem('textcut-theme') as ThemePref) || 'system');
  systemDark = $state(matchMedia('(prefers-color-scheme: dark)').matches);

  project = $state<Project | null>(null);
  keepRanges = $state<Range[]>([]);
  /** The output plan (what playback and exports produce), and its edited <-> source time map. */
  segments = $state<Seg[]>([]);
  timeMap = $derived(new TimeMap(this.segments));
  canUndo = $state(false);
  canRedo = $state(false);
  mediaMissing = $state(false);
  canSharpen = $state(false); // this project's word times can be sharpened
  private sharpenTried = new Set<string>(); // projects sharpened automatically this session
  fillers = $state<Record<string, FillerGroup>>({});
  job = $state<JobStatus | null>(null);
  toasts = $state<Toast[]>([]);
  busy = $state(false);
  /** Bumped on every edit so dependents (fillers, playback) refresh. */
  revision = $state(0);

  theme = $derived(resolveTheme(this.themePref, this.systemDark));
  sampleRate = $derived(this.project?.media.sample_rate ?? 48000);
  totalSamples = $derived(this.project?.media.total_samples ?? 0);
  editedSamples = $derived(this.timeMap.length);

  #toastId = 0;

  constructor() {
    matchMedia('(prefers-color-scheme: dark)').addEventListener('change', (e) => (this.systemDark = e.matches));
    $effect.root(() => {
      $effect(() => {
        document.documentElement.dataset.theme = this.theme;
      });
    });
  }

  async init() {
    try {
      this.config = await api.config();
      if (!localStorage.getItem('textcut-theme') && this.config.theme) this.themePref = this.config.theme;
    } catch (e) {
      this.error(e);
    }
  }

  toggleTheme() {
    this.setTheme(nextTheme(this.themePref, this.systemDark));
  }

  setTheme(pref: ThemePref) {
    this.themePref = pref;
    localStorage.setItem('textcut-theme', pref);
    api.saveConfig({ theme: pref }).then((c) => (this.config = c)).catch(() => {});
  }

  go(screen: Screen) {
    if (screen === 'settings' || screen === 'models') this.prevScreen = this.screen;
    this.screen = screen;
  }

  back() {
    this.screen = this.project ? (this.prevScreen === 'start' ? 'start' : 'editor') : 'start';
  }

  // ---------- toasts ----------
  toast(text: string, kind: Toast['kind'] = 'info', action?: Toast['action'], ms = 4200) {
    const id = ++this.#toastId;
    this.toasts = [...this.toasts, { id, text, kind, action }];
    if (ms) setTimeout(() => this.dismiss(id), ms);
  }
  dismiss(id: number) {
    this.toasts = this.toasts.filter((t) => t.id !== id);
  }
  error(e: unknown) {
    const msg = e instanceof ApiError || e instanceof Error ? e.message : String(e);
    this.toast(msg, 'error', undefined, 7000);
  }

  // ---------- project ----------
  async open(id: string) {
    try {
      const r = await api.project(id);
      this.project = r.project;
      this.mediaMissing = r.media_missing;
      this.canSharpen = !!r.can_sharpen;
      this.applyView(r.view);
      this.screen = 'editor';
      await this.refreshFillers();
      // Older projects have the speech model's rough word times: sharpen them once, automatically.
      if (this.canSharpen && !this.mediaMissing && !this.job && !this.sharpenTried.has(id)) {
        this.sharpenTried.add(id);
        void this.sharpen();
      }
    } catch (e) {
      this.error(e);
    }
  }

  async create(path: string) {
    this.busy = true;
    try {
      const r = await api.createProject(path);
      this.project = r.project;
      this.mediaMissing = false;
      this.applyView(r.view);
      this.fillers = {};
      this.screen = 'editor';
    } catch (e) {
      this.error(e);
    } finally {
      this.busy = false;
    }
  }

  close() {
    this.project = null;
    this.keepRanges = [];
    this.segments = [];
    this.fillers = {};
    this.screen = 'start';
  }

  /** Merge an EditView (returned by every edit route) into local state. */
  applyView(v: EditView) {
    const p = this.project;
    if (!p) return;
    p.edits = v.edits;
    if (p.transcript) {
      const corr = v.corrected;
      for (const w of p.transcript.words) {
        const c = corr[String(w.id)];
        w.corrected = c === undefined ? null : c;
      }
      p.transcript.speakers = v.speakers;
    }
    this.keepRanges = v.keep_ranges;
    this.segments = parseSegments(v.segments);
    this.canUndo = v.can_undo;
    this.canRedo = v.can_redo;
    this.revision++;
  }

  async edit(run: () => Promise<EditView>) {
    try {
      this.applyView(await run());
      await this.refreshFillers();
    } catch (e) {
      this.error(e);
    }
  }

  async refreshFillers() {
    if (!this.project?.transcript) {
      this.fillers = {};
      return;
    }
    try {
      this.fillers = await api.fillers(this.project.id);
    } catch (e) {
      this.error(e);
    }
  }

  undo() {
    if (this.project && this.canUndo) this.edit(() => api.undo(this.project!.id));
  }
  redo() {
    if (this.project && this.canRedo) this.edit(() => api.redo(this.project!.id));
  }

  async transcribe(engine: string, model?: string | null) {
    const p = this.project;
    if (!p) return;
    try {
      const { job_id } = await api.transcribe(p.id, engine, model);
      const final = await waitJob(job_id, (s) => (this.job = s));
      if (final.state === 'done') {
        await this.open(p.id);
        this.toast('Transcript ready', 'success');
      } else if (final.state === 'failed') {
        this.toast(final.message || 'Transcription failed', 'error', undefined, 9000);
      }
    } catch (e) {
      this.error(e);
    } finally {
      setTimeout(() => (this.job = null), 600);
    }
  }

  /** Re-time the transcript with the forced aligner; word cuts move to match. */
  async sharpen() {
    const p = this.project;
    if (!p || this.job) return;
    try {
      const { job_id } = await api.retime(p.id);
      const final = await waitJob(job_id, (s) => (this.job = s));
      if (final.state === 'done') {
        if (this.project?.id === p.id) await this.open(p.id);
        this.toast('Word timings sharpened. Cuts now land exactly on the words.', 'success');
      } else if (final.state === 'failed') {
        this.toast(final.message || "Couldn't sharpen the word timings", 'error', undefined, 9000);
      }
    } catch (e) {
      this.error(e);
    } finally {
      setTimeout(() => (this.job = null), 600);
    }
  }

  async cancelJob() {
    if (this.job) await api.cancelJob(this.job.id).catch(() => {});
  }
}

export const app = new AppState();
