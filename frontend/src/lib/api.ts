import type {
  AppConfig, EditView, ExportRequest, FillerGroup, JobStatus, ModelInfo, ProjectResponse, ProjectSummary,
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

/** Copy a file into the app (fallback for drops it can't find). XHR, because fetch can't report upload progress. */
function upload(f: File, onProgress: (fraction: number) => void): Promise<ProjectResponse> {
  return new Promise((resolve, reject) => {
    const x = new XMLHttpRequest();
    x.open('POST', `/api/import?name=${encodeURIComponent(f.name)}`);
    x.setRequestHeader('X-TextCut', '1');
    x.upload.onprogress = (e) => { if (e.lengthComputable) onProgress(e.loaded / e.total); };
    x.onload = () => {
      let j: { detail?: string } | ProjectResponse | null = null;
      try { j = JSON.parse(x.responseText); } catch { /* not json */ }
      if (x.status >= 200 && x.status < 300 && j) resolve(j as ProjectResponse);
      else reject(new ApiError((j as { detail?: string })?.detail ?? `${x.status} ${x.statusText}`));
    };
    x.onerror = () => reject(new ApiError('Copying the file failed.'));
    x.send(f);
  });
}

const P = (id: string) => `/api/projects/${encodeURIComponent(id)}`;

export const api = {
  config: () => req<AppConfig>('GET', '/api/config'),
  saveConfig: (patch: Partial<AppConfig> & { elevenlabs_api_key?: string }) =>
    req<AppConfig>('PUT', '/api/config', patch),

  projects: () => req<ProjectSummary[]>('GET', '/api/projects'),
  createProject: (media_path: string) => req<ProjectResponse>('POST', '/api/projects', { media_path }),
  /** Find a dropped file on this PC (browsers hide its path) by name, size and modified time. */
  locate: (f: File) =>
    req<{ path: string | null }>('POST', '/api/locate', { name: f.name, size: f.size, modified_ms: f.lastModified }),
  importFile: (f: File, onProgress: (fraction: number) => void) => upload(f, onProgress),
  project: (id: string) => req<ProjectResponse>('GET', P(id)),
  deleteProject: (id: string) => req<{ ok: boolean }>('DELETE', P(id)),
  relink: (id: string, media_path: string) => req<ProjectResponse>('POST', `${P(id)}/relink`, { media_path }),

  transcribe: (id: string, engine: string, model?: string | null) =>
    req<{ job_id: string }>('POST', `${P(id)}/transcribe`, { engine, model: model ?? null }),
  job: (jid: string) => req<JobStatus>('GET', `/api/jobs/${jid}`),
  cancelJob: (jid: string) => req<{ ok: boolean }>('POST', `/api/jobs/${jid}/cancel`),

  cut: (id: string, first_word: number, last_word: number, origin: 'text' | 'filler' = 'text') =>
    req<EditView>('POST', `${P(id)}/cut`, { first_word, last_word, origin }),
  restore: (id: string, start: number, end: number) => req<EditView>('POST', `${P(id)}/restore`, { start, end }),
  trim: (id: string, cut_id: string, start: number, end: number) =>
    req<EditView>('POST', `${P(id)}/trim`, { cut_id, start, end }),
  undo: (id: string) => req<EditView>('POST', `${P(id)}/undo`),
  redo: (id: string) => req<EditView>('POST', `${P(id)}/redo`),

  fillers: (id: string) => req<Record<string, FillerGroup>>('GET', `${P(id)}/fillers`),
  removeFillers: (id: string, categories: string[]) =>
    req<EditView>('POST', `${P(id)}/fillers/remove`, { categories }),

  correct: (id: string, word_id: number, text: string) =>
    req<EditView & { original: string; other_occurrences: number }>('POST', `${P(id)}/correct`, { word_id, text }),
  replaceAll: (id: string, find: string, replace: string) =>
    req<{ count: number; view: EditView }>('POST', `${P(id)}/replace-all`, { find, replace }),
  renameSpeaker: (id: string, speakerId: string, name: string) =>
    req<EditView>('POST', `${P(id)}/speakers`, { id: speakerId, name }),

  audioUrl: (id: string, start: number, end: number) => `${P(id)}/audio?start=${start}&end=${end}`,
  mediaUrl: (id: string) => `${P(id)}/media`,
  peaks: (id: string, start: number, end: number, buckets: number) =>
    req<[number, number][]>('GET', `${P(id)}/peaks?start=${start}&end=${end}&buckets=${buckets}`),

  export: (id: string, body: ExportRequest) =>
    req<{ files: string[]; out_dir: string; duration: number }>('POST', `${P(id)}/export`, body),

  pickFile: () => req<{ path: string | null }>('POST', '/api/pick-file'),
  pickFolder: () => req<{ path: string | null }>('POST', '/api/pick-folder'),
  openFolder: (path: string) => req<{ ok: boolean }>('POST', '/api/open-folder', { media_path: path }),

  models: () => req<ModelInfo[]>('GET', '/api/models'),
  downloadModel: (mid: string) => req<{ job_id: string }>('POST', `/api/models/${mid}/download`),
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
