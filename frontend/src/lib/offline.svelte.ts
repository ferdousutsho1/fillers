import { api, waitJob } from './api';
import { app } from './app.svelte';
import type { FoundModel, JobStatus, LocalInfo, LocalModel } from './types';

/** Offline transcription: the folder, the models in it and their downloads. */
class Offline {
  info = $state.raw<LocalInfo | null>(null);
  jobs = $state.raw<Record<string, JobStatus>>({}); // by model id
  moving = $state.raw<JobStatus | null>(null);
  finding = $state(false);
  /** Waiting for someone to accept the non-commercial licence, then `go` runs. */
  asking = $state.raw<{ names: string[]; go: () => void } | null>(null);
  /** A folder was picked and there are files to move. */
  moveTo = $state<string | null>(null);

  #following = new Set<string>();

  async refresh() {
    try { this.info = await api.local(); } catch (e) { app.error(e); return; }
    for (const m of this.info.models) if (m.job_id) void this.#follow(m, m.job_id);
    if (this.info.move_job) void this.#followMove(this.info.move_job);
  }

  download(m: LocalModel) {
    this.#accepted(m.commercial ? [] : [m.name], async (accept) => {
      const { job_id } = await api.downloadModel(m.id, accept);
      void this.#follow(m, job_id);
    });
  }

  cancel(m: LocalModel) {
    const j = this.jobs[m.id];
    if (j) api.cancelJob(j.id).catch((e) => app.error(e));
  }

  async remove(m: LocalModel) {
    const libs = m.libraries_gb ? ` and the libraries only it uses (${m.libraries_gb.toFixed(1)} GB)` : '';
    const ask = m.linked
      ? `Stop using ${m.name} from ${m.linked}?\nThe files stay where they are.`
      : `Delete ${m.name}${libs} from this PC?\nYou can download it again later.`;
    if (!confirm(ask)) return;
    try { await api.deleteModel(m.id); } catch (e) { app.error(e); }
    await this.refresh();
  }

  /** Pick a folder holding models from before, and use the ones Fillers knows where they are. */
  async find() {
    try {
      const { path } = await api.pickFolder();
      if (!path) return;
      this.finding = true;
      const found = await api.findModels(path);
      const usable = found.filter((f) => f.allowed && !f.installed);
      if (usable.length) {
        this.#accepted(usable.filter((f) => !f.commercial).map((f) => f.name), (accept) => this.#use(usable, accept));
      } else if (found.length) {
        const names = found.map((f) => f.name).join(', ');
        app.toast(found.some((f) => f.allowed) ? `Already set up: ${names}` : `Found ${names}, but paid work can't use it`, 'info', undefined, 7000);
      } else {
        app.toast('No model Fillers can use in that folder. It looks for CrisperWhisper 2.0 and the faster-whisper version of Whisper large-v3.', 'error', undefined, 10000);
      }
    } catch (e) { app.error(e); } finally { this.finding = false; }
  }

  async #use(found: FoundModel[], accept: boolean) {
    await api.useModels(Object.fromEntries(found.map((f) => [f.id, f.path])), accept);
    await this.refresh();
    const libs = this.info?.models.some((m) => found.some((f) => f.id === m.id) && !m.available);
    app.toast(`Found ${found.map((f) => f.name).join(', ')}.${libs ? ' Its libraries are still needed.' : ''}`, 'success', undefined, 7000);
  }

  async chooseFolder() {
    try {
      const { path } = await api.pickFolder();
      if (!path) return;
      if (this.info?.to_move) this.moveTo = path;
      else await this.setFolder(path, false);
    } catch (e) { app.error(e); }
  }

  async setFolder(path: string, move: boolean) {
    this.moveTo = null;
    try {
      const { job_id } = await api.setLocalFolder(path, move);
      if (job_id) await this.#followMove(job_id);
      else await this.refresh();
    } catch (e) { app.error(e); }
  }

  #accepted(names: string[], go: (accept: boolean) => Promise<void>) {
    const run = (accept: boolean) => { go(accept).catch((e) => app.error(e)); };
    if (!names.length || this.info?.accepted) run(false);
    else this.asking = { names, go: () => { this.asking = null; run(true); } };
  }

  async #follow(m: LocalModel, jobId: string) {
    if (this.#following.has(m.id)) return;
    this.#following.add(m.id);
    try {
      const s = await waitJob(jobId, (st) => (this.jobs = { ...this.jobs, [m.id]: st }), 700);
      if (s.state === 'done') app.toast(`${m.name} is ready`, 'success');
      else if (s.state === 'failed') app.toast(s.message, 'error', undefined, 12000);
    } catch (e) { app.error(e); }
    this.#following.delete(m.id);
    const { [m.id]: _, ...rest } = this.jobs;
    this.jobs = rest;
    await this.refresh();
  }

  async #followMove(jobId: string) {
    if (this.moving) return;
    try {
      const s = await waitJob(jobId, (st) => (this.moving = st), 500);
      if (s.state === 'done') app.toast('Your offline files were moved', 'success');
      else if (s.state === 'failed') app.toast(s.message, 'error', undefined, 12000);
    } catch (e) { app.error(e); }
    this.moving = null;
    await this.refresh();
  }
}

export const offline = new Offline();
