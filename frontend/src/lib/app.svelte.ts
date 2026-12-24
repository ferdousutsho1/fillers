import { api, ApiError, waitJob } from './api';
import { afterClose, parseTabs, type Tab } from './batch';
import { nextTheme, resolveTheme, type ThemePref } from './theme';
import { parseSegments, TimeMap, type Seg } from './timeline/map';
import type {
  AppConfig, EditView, ExportRequest, ExportResult, FillerGroup, JobStatus, Project, ProjectResponse, Range,
} from './types';

export type Screen = 'start' | 'editor' | 'settings' | 'models';

export interface Toast {
  id: number;
  text: string;
  kind: 'info' | 'error' | 'success';
  action?: { label: string; run: () => void };
}

class AppState {
  screen = $state<Screen>('start');
  /** The Help window that's open. */
  help = $state<'bug' | 'feature' | 'licences' | null>(null);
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
  /** What each project is busy with (transcribing, sharpening, exporting), by project id. */
  jobs = $state.raw<Record<string, JobStatus>>({});
  job = $derived(this.project ? this.jobs[this.project.id] ?? null : null);
  /** The open projects, in tab order. */
  tabs = $state.raw<Tab[]>(parseTabs(localStorage.getItem('fillers-tabs')));
  /** "Transcribe All" while it runs. */
  batch = $state<{ total: number; done: number } | null>(null);
  /** Bumped when a project somewhere changed, so lists of projects refresh. */
  projectsTick = $state(0);
  #opening = 0; // the last tab asked for wins, however long each takes to load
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
      $effect(() => localStorage.setItem('fillers-tabs', JSON.stringify(this.tabs)));
    });
  }

  async init() {
    try {
      this.config = await api.config();
      if (!localStorage.getItem('textcut-theme') && this.config.theme) this.themePref = this.config.theme;
    } catch (e) {
      this.error(e);
    }
    await this.restoreTabs();
  }

  /** Tabs from last time, minus deleted projects; after a page refresh also the open one and running work. */
  private async restoreTabs() {
    const resume = sessionStorage.getItem('fillers-active');
    try {
      const listed = new Map((await api.projects()).map((p) => [p.id, p]));
      const fresh = await Promise.all(this.tabs.map(async (t) => {
        const p = listed.get(t.id);
        if (p) return { id: p.id, name: p.name, duration: p.duration, transcribed: p.has_transcript, missing: p.media_missing };
        return api.project(t.id).then(() => t, () => null); // the list only holds the latest projects
      }));
      const known = new Map(fresh.filter((t) => !!t).map((t) => [t.id, t]));
      this.tabs = this.tabs.filter((t) => known.has(t.id)).map((t) => known.get(t.id)!);
      if (resume && known.has(resume) && !this.project && this.screen === 'start') await this.open(resume);
      for (const j of await api.jobs()) {
        if (j.project && j.kind !== 'export' && !this.jobs[j.project]) void this.finishTranscript(j.project, j);
      }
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
  /** Show a project, in its tab (a new one if it isn't open yet). */
  async open(id: string) {
    const n = ++this.#opening;
    try {
      const r = await api.project(id);
      if (n !== this.#opening) return; // another tab was clicked meanwhile
      this.show(r);
      this.screen = 'editor';
      await this.afterShow(id);
    } catch (e) {
      if (n === this.#opening) this.error(e);
    }
  }

  /** The project on screen changed on the server: load it again, without moving to another tab or page. */
  private async reload(id: string) {
    if (this.project?.id !== id) return;
    const r = await api.project(id);
    if (this.project?.id !== id) return;
    this.show(r);
    await this.afterShow(id);
  }

  private async afterShow(id: string) {
    await this.refreshFillers();
    // Older projects have the speech model's rough word times: sharpen them once, automatically.
    if (this.project?.id === id && this.canSharpen && !this.mediaMissing && !this.job && !this.sharpenTried.has(id)) {
      this.sharpenTried.add(id);
      void this.sharpen();
    }
  }

  /** Go to the main menu. Open projects stay in their tabs. */
  home() {
    this.#opening++;
    this.project = null;
    this.keepRanges = [];
    this.segments = [];
    this.fillers = {};
    this.screen = 'start';
    sessionStorage.removeItem('fillers-active');
  }

  closeTab(id: string) {
    const next = afterClose(this.tabs, id);
    this.tabs = this.tabs.filter((t) => t.id !== id);
    if (this.project?.id !== id) return;
    if (next && this.screen === 'editor') void this.open(next);
    else if (this.screen === 'editor') this.home();
    else this.project = null; // Settings or Models stays on screen
  }

  private setTab(t: Tab) {
    this.tabs = this.tabs.some((x) => x.id === t.id) ? this.tabs.map((x) => (x.id === t.id ? t : x)) : [...this.tabs, t];
  }

  isBusy = (id: string) => this.jobs[id]?.state === 'running';

  private show(r: ProjectResponse) {
    const p = r.project;
    if (this.project?.id !== p.id) this.fillers = {}; // never another project's words
    this.project = p;
    this.setTab({ id: p.id, name: p.name, duration: p.media.duration, transcribed: !!p.transcript, missing: r.media_missing });
    sessionStorage.setItem('fillers-active', p.id);
    this.mediaMissing = r.media_missing;
    this.canSharpen = !!r.can_sharpen;
    this.applyView(r.view);
  }

  // ---------- versions ----------
  async saveVersion(name = ''): Promise<boolean> {
    if (!this.project?.transcript) return false;
    try {
      const r = await api.saveVersion(this.project.id, name);
      this.toast(`Saved “${r.saved}”`, 'success');
      return true;
    } catch (e) {
      this.error(e);
      return false;
    }
  }

  async restoreVersion(vid: string, name: string) {
    const id = this.project?.id;
    if (!id) return;
    try {
      const r = await api.restoreVersion(id, vid);
      if (this.project?.id !== id) return;
      this.show(r);
      await this.refreshFillers();
      this.toast(r.kept ? `Switched to “${name}”. Your unsaved work was kept as its own version.` : `Switched to “${name}”`,
        'success');
    } catch (e) {
      this.error(e);
    }
  }

  // ---------- export ----------
  /** Runs an export; a video renders as a job with progress. Null when it was cancelled or failed. */
  async exportFiles(body: ExportRequest): Promise<ExportResult | null> {
    const p = this.project;
    if (!p) return null;
    try {
      const r = await api.export(p.id, body);
      if (!r.job_id) return r;
      const final = await this.follow(p.id, r.job_id, 'export');
      if (final.state === 'done') return final.result as ExportResult;
      if (final.state === 'failed') this.toast(final.message || 'The export failed', 'error', undefined, 9000);
    } catch (e) {
      this.error(e);
    }
    return null;
  }

  /** Watch a project's job, publishing its progress, until it ends. */
  private async follow(pid: string, jobId: string, kind: string): Promise<JobStatus> {
    const set = (s: JobStatus) => (this.jobs = { ...this.jobs, [pid]: s });
    set({ id: jobId, kind, project: pid, state: 'running', progress: 0, message: 'Starting…', result: null });
    try {
      return await waitJob(jobId, set);
    } finally {
      const { [pid]: _, ...rest } = this.jobs;
      this.jobs = rest;
    }
  }

  /** Open media files, each as a new project in its own tab, and show the first. */
  async create(paths: string[]) {
    if (!paths.length) return;
    this.busy = true;
    const n = ++this.#opening;
    let shown = false;
    for (const path of paths) {
      try {
        const r = await api.createProject(path);
        const p = r.project;
        if (!shown && n === this.#opening) {
          this.show(r);
          this.screen = 'editor';
        } else {
          this.setTab({ id: p.id, name: p.name, duration: p.media.duration, transcribed: false, missing: false });
        }
        shown = true;
      } catch (e) {
        const name = path.split(/[\\/]/).pop();
        this.error(paths.length > 1 && e instanceof Error ? new Error(`${name}: ${e.message}`) : e);
      }
    }
    this.busy = false;
  }

  /** Let the user choose files and open them. */
  async browse() {
    const r = await api.pickFiles().catch((e) => { this.error(e); return null; });
    if (r?.paths.length) await this.create(r.paths);
  }

  /** Merge an EditView (returned by every edit route) into local state, unless `id` isn't on screen any more. */
  applyView(v: EditView, id?: string) {
    const p = this.project;
    if (!p || (id && id !== p.id)) return;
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
    const id = this.project?.id;
    try {
      this.applyView(await run(), id);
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
    const id = this.project.id;
    try {
      const f = await api.fillers(id);
      if (this.project?.id === id) this.fillers = f;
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
    const id = this.project?.id;
    if (id && !this.isBusy(id)) await this.runTranscription(id, engine, model);
  }

  private async runTranscription(id: string, engine: string, model?: string | null, quiet = false): Promise<boolean> {
    try {
      const { job_id } = await api.transcribe(id, engine, model);
      return await this.finishTranscript(id, job_id, quiet);
    } catch (e) {
      this.error(e);
      return false;
    }
  }

  private nameOf(id: string): string {
    return this.tabs.find((t) => t.id === id)?.name ?? (this.project?.id === id ? this.project.name : 'A project');
  }

  /** Wait for a transcription (or a re-timing) and show its result if the project is on screen. */
  private async finishTranscript(id: string, job: string | JobStatus, quiet = false): Promise<boolean> {
    const name = this.nameOf(id);
    const here = () => this.project?.id === id;
    const retime = typeof job !== 'string' && job.kind === 'retime';
    try {
      const final = await this.follow(id, typeof job === 'string' ? job : job.id, retime ? 'retime' : 'transcribe');
      if (final.state === 'failed') {
        const msg = final.message || (retime ? "Couldn't sharpen the word timings" : 'Transcription failed');
        this.toast(here() ? msg : `${name}: ${msg}`, 'error', undefined, 9000);
      }
      if (final.state !== 'done') return false;
      this.tabs = this.tabs.map((t) => (t.id === id ? { ...t, transcribed: true } : t));
      this.projectsTick++;
      await this.reload(id);
      if (retime) {
        if (here()) this.toast('Word timings sharpened. Cuts now land exactly on the words.', 'success');
      } else if (!quiet) this.toast(here() ? 'Transcript ready' : `${name}: transcript ready`, 'success');
      return true;
    } catch (e) {
      this.error(e);
      return false;
    }
  }

  /** Transcribe several open projects. The server queues local work one by one; uploads run together. */
  async transcribeAll(ids: string[], engine: string, model?: string | null) {
    if (this.batch || !ids.length) return;
    this.batch = { total: ids.length, done: 0 };
    const running: Promise<boolean>[] = [];
    for (const id of ids) { // started in tab order, so they also run in it
      try {
        const { job_id } = await api.transcribe(id, engine, model);
        running.push(this.finishTranscript(id, job_id, true).then((ok) => {
          if (this.batch) this.batch.done++;
          return ok;
        }));
      } catch (e) {
        this.batch.done++;
        this.toast(`${this.nameOf(id)}: ${e instanceof Error ? e.message : e}`, 'error', undefined, 9000);
      }
    }
    const ready = (await Promise.all(running)).filter(Boolean).length;
    this.batch = null;
    if (ready) this.toast(`${ready} transcript${ready === 1 ? '' : 's'} ready`, 'success');
  }

  /** Stop every transcription that is running or waiting. */
  async stopAll() {
    await Promise.all(Object.values(this.jobs).filter((j) => j.kind === 'transcribe' && j.state === 'running')
      .map((j) => api.cancelJob(j.id).catch(() => {})));
  }

  /** Re-time the transcript with the forced aligner; word cuts move to match. */
  async sharpen() {
    const p = this.project;
    if (!p || this.job) return;
    try {
      const { job_id } = await api.retime(p.id);
      await this.finishTranscript(p.id, { id: job_id, kind: 'retime' } as JobStatus);
    } catch (e) {
      this.error(e);
    }
  }

  async cancelJob() {
    if (this.job) await api.cancelJob(this.job.id).catch(() => {});
  }
}

export const app = new AppState();
