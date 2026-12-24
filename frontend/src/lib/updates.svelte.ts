import { api, waitJob } from './api';
import { app } from './app.svelte';
import type { JobStatus, UpdateInfo } from './types';

/** Newer versions: what's available, what's new since last time, and installing. */
class Updates {
  info = $state.raw<UpdateInfo | null>(null);
  job = $state.raw<JobStatus | null>(null);
  checking = $state(false);
  /** Which window is open. */
  showing = $state<'update' | 'new' | 'all' | null>(null);

  async start() {
    await this.refresh();
    if (this.info?.whats_new.length) this.showing = 'new';
    api.updateSeen().catch(() => {});
    // The server looks on GitHub in the background; pick up what it finds.
    setTimeout(() => this.refresh(), 8000);
    setInterval(() => this.refresh(), 30 * 60_000);
  }

  async refresh() {
    try {
      this.info = await api.updates();
      if (this.info.job_id) void this.#follow(this.info.job_id);
    } catch { /* never in the way of work */ }
  }

  async check() {
    this.checking = true;
    try {
      this.info = await api.checkUpdates();
      if (this.info.error) app.toast(this.info.error, 'error', undefined, 7000);
      else if (this.info.available) this.showing = 'update';
      else app.toast(`You have the latest version, ${this.info.current}`, 'success');
    } catch (e) { app.error(e); }
    this.checking = false;
  }

  async install() {
    try { await this.#follow((await api.installUpdate()).job_id); } catch (e) { app.error(e); }
  }

  cancel() {
    if (this.job) api.cancelJob(this.job.id).catch((e) => app.error(e));
  }

  async #follow(id: string) {
    if (this.job) return;
    try {
      const s = await waitJob(id, (st) => (this.job = st), 400);
      if (s.state === 'failed') app.toast(s.message, 'error', undefined, 12000);
    } catch { /* the app is closing to install */ }
    this.job = null;
  }
}

export const updates = new Updates();
