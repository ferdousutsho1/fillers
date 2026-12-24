import type {
  AppConfig, CutStyle, EditView, ExportRequest, ExportResult, FillerGroup, FoundModel, JobStatus, LocalInfo, ModelInfo, UpdateInfo, VersionNotes, About, Licences, ProjectResponse,
  ProjectSummary, VersionList,
} from './types';

export class ApiError extends Error {}

async function req<T>(method: string, url: string, body?: unknown): Promise<T> {
  const res = await fetch(url, {
    method,
    // X-TextCut proves the request comes from this app (the server rejects changes without it).
    headers: body === undefined ? { 'X-TextCut': '1' } : { 'Content-Type': 'application/json', 'X-TextCut': '1' },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  if (!res.ok) {
    let msg = `${res.status} ${res.statusText}`;
    try {
      const j = await res.json();
      if (j?.detail) msg = typeof j.detail === 'string' ? j.detail : JSON.stringify(j.detail);
    } catch { /* not json */ }
    throw new ApiError(msg);
  }
  return res.json() as Promise<T>;
}

const P = (id: string) => `/api/projects/${encodeURIComponent(id)}`;

export const api = {
  config: () => req<AppConfig>('GET', '/api/config'),
  saveConfig: (patch: Partial<AppConfig> & { elevenlabs_api_key?: string }) =>
    req<AppConfig>('PUT', '/api/config', patch),

  projects: () => req<ProjectSummary[]>('GET', '/api/projects'),
  createProject: (media_path: string) => req<ProjectResponse>('POST', '/api/projects', { media_path }),
  project: (id: string) => req<ProjectResponse>('GET', P(id)),
  deleteProject: (id: string) => req<{ ok: boolean }>('DELETE', P(id)),
  relink: (id: string, media_path: string) => req<ProjectResponse>('POST', `${P(id)}/relink`, { media_path }),

  transcribe: (id: string, engine: string, model?: string | null) =>
    req<{ job_id: string }>('POST', `${P(id)}/transcribe`, { engine, model: model ?? null }),
  retime: (id: string) => req<{ job_id: string }>('POST', `${P(id)}/retime`),
  /** Everything running now, whoever started it. */
  jobs: () => req<JobStatus[]>('GET', '/api/jobs'),
  job: (jid: string) => req<JobStatus>('GET', `/api/jobs/${jid}`),
  cancelJob: (jid: string) => req<{ ok: boolean }>('POST', `/api/jobs/${jid}/cancel`),

  cut: (id: string, first_word: number, last_word: number, origin: 'text' | 'filler' = 'text',
    style: CutStyle = 'plain', ms: number | null = null) =>
    req<EditView>('POST', `${P(id)}/cut`, { first_word, last_word, origin, style, ms }),
  /** Set the style of the cut(s) overlapping [start, end) in source samples. */
  cutStyle: (id: string, start: number, end: number, style: CutStyle, ms: number | null = null) =>
    req<EditView>('POST', `${P(id)}/cut-style`, { start, end, style, ms }),
  /** Cut an exact source range (from a waveform selection). */
  cutRange: (id: string, start: number, end: number) => req<EditView>('POST', `${P(id)}/cut-range`, { start, end }),
  restore: (id: string, start: number, end: number) => req<EditView>('POST', `${P(id)}/restore`, { start, end }),
  /** Bring back exactly this source range, leaving the rest of its cut. */
  expose: (id: string, start: number, end: number) => req<EditView>('POST', `${P(id)}/expose`, { start, end }),
  trim: (id: string, cut_id: string, start: number, end: number) =>
    req<EditView>('POST', `${P(id)}/trim`, { cut_id, start, end }),
  undo: (id: string) => req<EditView>('POST', `${P(id)}/undo`),
  redo: (id: string) => req<EditView>('POST', `${P(id)}/redo`),

  versions: (id: string) => req<VersionList>('GET', `${P(id)}/versions`),
  saveVersion: (id: string, name: string) => req<VersionList & { saved: string }>('POST', `${P(id)}/versions`, { name }),
  restoreVersion: (id: string, vid: string) =>
    req<ProjectResponse & { kept: string | null }>('POST', `${P(id)}/versions/${vid}/restore`),
  renameVersion: (id: string, vid: string, name: string) => req<VersionList>('PATCH', `${P(id)}/versions/${vid}`, { name }),
  deleteVersion: (id: string, vid: string) => req<VersionList>('DELETE', `${P(id)}/versions/${vid}`),

  fillers: (id: string) => req<Record<string, FillerGroup>>('GET', `${P(id)}/fillers`),
  removeFillers: (id: string, categories: string[], style: CutStyle = 'plain', ms: number | null = null) =>
    req<EditView>('POST', `${P(id)}/fillers/remove`, { categories, style, ms }),

  correct: (id: string, word_id: number, text: string) =>
    req<EditView & { original: string; other_occurrences: number }>('POST', `${P(id)}/correct`, { word_id, text }),
  replaceAll: (id: string, find: string, replace: string) =>
    req<{ count: number; view: EditView }>('POST', `${P(id)}/replace-all`, { find, replace }),
  renameSpeaker: (id: string, speakerId: string, name: string) =>
    req<EditView>('POST', `${P(id)}/speakers`, { id: speakerId, name }),

  audioUrl: (id: string, start: number, end: number) => `${P(id)}/audio?start=${start}&end=${end}`,
  mediaUrl: (id: string) => `${P(id)}/media`,
  /** Waveform min/max over edited time (cut audio skipped, muted parts flat). */
  peaksEdited: (id: string, outStart: number, outEnd: number, buckets: number) =>
    req<[number, number][]>('GET', `${P(id)}/peaks-edited?out_start=${outStart}&out_end=${outEnd}&buckets=${buckets}`),
  peaks: (id: string, start: number, end: number, buckets: number) =>
    req<[number, number][]>('GET', `${P(id)}/peaks?start=${start}&end=${end}&buckets=${buckets}`),

  export: (id: string, body: ExportRequest) =>
    req<ExportResult>('POST', `${P(id)}/export`, body),

  pickFile: () => req<{ path: string | null }>('POST', '/api/pick-file'),
  pickFiles: () => req<{ paths: string[] }>('POST', '/api/pick-files'),
  pickFolder: () => req<{ path: string | null }>('POST', '/api/pick-folder'),
  openFolder: (path: string) => req<{ ok: boolean }>('POST', '/api/open-folder', { media_path: path }),

  models: () => req<ModelInfo[]>('GET', '/api/models'),
  downloadModel: (mid: string, accept = false) =>
    req<{ job_id: string }>('POST', `/api/models/${mid}/download?accept=${accept}`),
  about: () => req<About>('GET', '/api/about'),
  openLogs: () => req<{ ok: boolean }>('POST', '/api/about/logs'),
  licences: () => req<Licences>('GET', '/api/licences'),

  updates: () => req<UpdateInfo>('GET', '/api/updates'),
  checkUpdates: () => req<UpdateInfo>('POST', '/api/updates/check'),
  installUpdate: () => req<{ job_id: string }>('POST', '/api/updates/install'),
  updateSeen: () => req<{ ok: boolean }>('POST', '/api/updates/seen'),
  changelog: () => req<VersionNotes[]>('GET', '/api/changelog'),

  local: () => req<LocalInfo>('GET', '/api/local'),
  setLocalFolder: (path: string, move: boolean) =>
    req<{ root: string; job_id: string | null }>('POST', '/api/local/folder', { path, move }),
  findModels: (path: string) => req<FoundModel[]>('POST', '/api/local/find', { path }),
  useModels: (models: Record<string, string>, accept: boolean) =>
    req<{ ok: boolean }>('POST', '/api/local/use', { models, accept }),
  deleteModel: (mid: string) => req<{ ok: boolean }>('DELETE', `/api/models/${mid}`),
};

/** Poll a job until it leaves "running". */
export async function waitJob(jid: string, onUpdate: (s: JobStatus) => void, everyMs = 500): Promise<JobStatus> {
  for (;;) {
    const s = await api.job(jid);
    onUpdate(s);
    if (s.state !== 'running') return s;
    await new Promise((r) => setTimeout(r, everyMs));
  }
}
