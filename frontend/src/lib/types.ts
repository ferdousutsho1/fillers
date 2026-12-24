// Mirrors backend/textcut/models.py and api.py responses.
export type Range = [number, number];

export interface Word {
  id: number;
  text: string;
  start: number;
  end: number;
  speaker: string | null;
  kind: 'word' | 'event';
  corrected: string | null;
}

export interface Transcript {
  language: string;
  engine: string;
  model: string;
  words: Word[];
  speakers: Record<string, string>;
  timing?: 'model' | 'aligned'; // 'aligned': word times from the forced aligner
}

export interface Cut {
  id: string;
  start: number;
  end: number;
  origin: 'text' | 'filler' | 'trim' | 'range';
  word_ids: number[];
  style: CutStyle;
  style_ms: number | null;
  style_rev: number;
}

export type CutStyle = 'plain' | 'silence' | 'gap' | 'crossfade';

export interface MediaInfo {
  path: string;
  duration: number;
  sample_rate: number;
  channels: number;
  has_video: boolean;
  fps: number | null;
  video_codec: string | null;
  width: number | null;
  height: number | null;
  audio_codec: string;
  total_samples: number;
}

export interface Project {
  id: string;
  name: string;
  media: MediaInfo;
  transcript: Transcript | null;
  edits: { cuts: Cut[] };
  created: string;
  modified: string;
}

export interface EditView {
  edits: { cuts: Cut[] };
  /** What is heard (unmuted parts of the output plan). */
  keep_ranges: Range[];
  /** The output plan: [start, end, muted 0|1, fadeIn, fadeOut] in source samples. */
  segments: [number, number, number, number, number][];
  corrected: Record<string, string | null>;
  speakers: Record<string, string>;
  can_undo: boolean;
  can_redo: boolean;
}

export interface ProjectResponse {
  project: Project;
  view: EditView;
  media_missing: boolean;
  can_sharpen?: boolean; // word times can be sharpened by the forced aligner
}

export interface ProjectSummary {
  id: string;
  name: string;
  media_path: string;
  duration: number;
  has_transcript: boolean;
  media_missing: boolean;
  modified: string;
}

export interface FillerCategory {
  label: string;
  patterns: string[];
  default_on: boolean;
}

export interface AppConfig {
  has_api_key: boolean;
  elevenlabs_model_id: string;
  port: number;
  padding_ms: number;
  gap_ms: number;
  crossfade_ms: number;
  default_fps: number;
  words_per_caption: number;
  max_chars_per_line: number;
  theme: 'system' | 'dark' | 'light';
  startup_animation: boolean;
  check_updates: boolean;
  paid_work: boolean;
  setup_done: boolean;
  filler_categories: Record<string, FillerCategory>;
  precise_fcpxml_supported: boolean;
}

export interface FillerGroup {
  label: string;
  default_on: boolean;
  matches: { first: number; last: number }[];
}

export interface JobStatus {
  id: string;
  kind: string;
  project: string | null; // the project it works on
  state: 'running' | 'done' | 'failed' | 'cancelled';
  progress: number;
  message: string;
  result: unknown;
}

export interface ModelInfo {
  id: string;
  name: string;
  size_gb: number;
  engine: string;
  notes: string;
  keeps_fillers: boolean;
  commercial: boolean; // whether paid work may use it
  installed: boolean;
  available: boolean;
  /** Set while this model is downloading, so a page opened later can follow it. */
  job_id: string | null;
}

export interface About { version: string; windows: string; graphics: string; logs: boolean }

export interface Licences {
  licence: string;
  parts: { name: string; version: string; licence: string; url: string; text: string }[];
}

export interface VersionNotes {
  version: string;
  date: string; // YYYY-MM-DD, or empty
  notes: string; // Markdown
}

export interface UpdateInfo {
  current: string;
  can_install: boolean; // false when running from source
  checked: number | null; // seconds since 1970
  error: string | null;
  available: { version: string; size: number; page: string; notes: VersionNotes[] } | null;
  job_id: string | null;
  whats_new: VersionNotes[]; // since the version last seen
}

/** A row on the Models page. */
export interface LocalModel extends ModelInfo {
  allowed: boolean; // false when paid work rules it out
  linked: string | null; // used from here, outside the models folder
  lost: boolean; // linked, but no longer there
  download_gb: number; // still to download, libraries included
  libraries_gb: number; // libraries that go along when it's deleted
}

export interface LocalInfo {
  root: string;
  is_default: boolean;
  free_gb: number | null; // null when the drive isn't connected
  hard_drive: boolean | null; // null when Windows doesn't say
  gpu: string | null;
  can_install: boolean;
  accepted: boolean;
  to_move: boolean;
  restart: boolean;
  move_job: string | null;
  models: LocalModel[];
}

export interface FoundModel {
  id: string;
  name: string;
  path: string;
  commercial: boolean;
  allowed: boolean;
  installed: boolean;
}

export interface VersionInfo {
  id: string;
  name: string;
  created: string;
  kind: 'manual' | 'auto';
  engine: string;
  model: string;
  label: string; // the model's display name
  words: number;
  fillers: number;
  cuts: number;
  duration: number; // edited length, seconds
}

export interface VersionList {
  versions: VersionInfo[]; // newest first
  current: string | null; // identical to the project as it is now
  base: string | null; // what the project was last saved to or restored from
}

export interface ExportResult {
  files: string[];
  out_dir: string;
  duration: number;
  job_id: string | null; // set while a video is still rendering
}

export interface ExportRequest {
  video: boolean;
  wav: boolean;
  fcpxml: boolean;
  fcpxml_mode: 'precise' | 'snapped';
  srt: boolean;
  srt_timing: 'wav' | 'timeline';
  txt: boolean;
  fps: number | null;
  out_dir: string | null;
  words_per_caption: number | null;
  max_chars: number | null;
  speaker_names: boolean;
}
