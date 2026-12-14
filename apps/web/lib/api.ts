export const API_BASE =
  process.env.NEXT_PUBLIC_API_URL?.replace(/\/$/, "") || "http://127.0.0.1:8000";

export interface Profile {
  name: string;
  niche: string;
  platforms: string[];
  language: string;
  default_duration_s: number;
}

export interface SceneAnalysis {
  description: string;
  objects: string[];
  environment: string;
  lighting: string;
  time_of_day: string;
  camera_motion: string;
  people_present: boolean;
  shot_type: string;
  aesthetic_score: number;
  usable: boolean;
  unusable_reason?: string | null;
  subject_center_x: number;
  subject_center_y: number;
}

export interface SceneRecord {
  scene_id: string;
  asset_id: string;
  start: number;
  end: number;
  frame_paths: string[];
  analysis: SceneAnalysis;
}

export interface AudioAnalysis {
  duration: number;
  bpm: number;
  beat_times: number[];
  energy_curve: number[];
  speech_present: boolean;
  loudness_lufs?: number | null;
}

export interface AssetRecord {
  asset_id: string;
  source_path: string;
  filename: string;
  kind: "video" | "photo" | "audio";
  content_hash: string;
  perceptual_hash?: string | null;
  is_duplicate?: boolean;
  search_score?: number;
  probe: {
    duration: number;
    width: number;
    height: number;
    fps: number;
    rotation: number;
    codec: string;
    is_hdr: boolean;
    has_audio: boolean;
  };
  proxy_path?: string | null;
  thumbnail_path?: string | null;
  scenes: SceneRecord[];
  audio?: AudioAnalysis | null;
}

export interface StyleBlueprint {
  id: string;
  name: string;
  source_reference_ids: string[];
  duration_s: number;
  aspect_ratio: string;
  pacing: {
    avg_shot_s: number;
    median_shot_s: number;
    cut_rate_curve: number[];
    hook_s: number;
    shot_lengths_s: number[];
  };
  audio: {
    bpm: number;
    cut_on_beat_ratio: number;
    energy_curve: number[];
  };
  color: {
    temperature: number;
    saturation: number;
    contrast: number;
    brightness: number;
    vignette: number;
    lut_id?: string | null;
  };
  transitions: {
    cut: number;
    fade: number;
    dissolve: number;
    slide: number;
    zoom: number;
  };
  text: {
    position: "top" | "center" | "bottom";
    style_id: string;
    density_per_10s: number;
    avg_on_screen_s: number;
  };
  structure: Array<{ beat: string; start_pct: number; end_pct: number }>;
  shot_mix: {
    wide: number;
    medium: number;
    close: number;
    drone: number;
    detail: number;
  };
}

export interface ReferenceRecord {
  id: string;
  name: string;
  collection: string;
  source_path: string;
  content_hash: string;
  blueprint_id: string;
  created_at: string;
}

export interface QACheckResult {
  name: string;
  passed: boolean;
  severity: "error" | "warning";
  message: string;
  details: Record<string, unknown>;
}

export interface QAReport {
  passed: boolean;
  output_path: string;
  preset: string;
  duration_s: number;
  width: number;
  height: number;
  fps: number;
  video_codec: string;
  audio_codec?: string | null;
  integrated_lufs?: number | null;
  cut_on_beat_ratio?: number | null;
  checks: QACheckResult[];
}

export interface TimelineClip {
  id: string;
  asset_id: string;
  scene_id?: string | null;
  src_in: number;
  src_out: number;
  speed: number;
  crop: string;
  motion: string;
  transition_in?: { type: string; duration: number } | null;
  keep_audio: boolean;
}

export interface Timeline {
  schema_version: number;
  concept_id: string;
  style_blueprint_id?: string | null;
  output: { width: number; height: number; fps: number; max_duration_s: number };
  clips: TimelineClip[];
  text: Array<{ text: string; start: number; end: number; position: string; style_id: string }>;
  audio: Array<{ kind: string; asset_id: string; gain_db: number }>;
}

export interface TimelineVersion {
  id: string;
  project_id: string;
  concept_id: string;
  version: number;
  parent_version_id?: string | null;
  summary: string;
  created_by: "ai" | "user";
  timeline: Timeline;
  created_at: string;
}

export interface RenderRecord {
  id: string;
  project_id: string;
  version_id: string;
  preset: "preview" | "final";
  status: "queued" | "running" | "succeeded" | "failed" | "cancelled";
  output_path?: string | null;
  qa_report?: QAReport | null;
  caption: string;
  hashtags: string[];
  cover_time_s: number;
  error?: string | null;
  created_at: string;
  project_title?: string;
  version_number?: number;
  summary?: string;
}

export interface ProjectRecord {
  id: string;
  title: string;
  brief: string;
  blueprint_id?: string | null;
  music_asset_id?: string | null;
  status: string;
  created_at: string;
  updated_at: string;
  versions_count?: number;
  renders_count?: number;
  latest_render?: RenderRecord | null;
}

export interface ProjectMessage {
  id: string;
  role: "user" | "assistant";
  content: string;
  tool_activity: string[];
  created_at: string;
}

export interface JobRecord {
  id: string;
  type: string;
  project_id?: string | null;
  status: "queued" | "running" | "succeeded" | "failed" | "cancelled";
  progress: number;
  stage: string;
  error?: string | null;
  result: Record<string, unknown>;
  cost_usd: number;
  total_tokens: number;
  created_at: string;
  updated_at: string;
}

export interface UsageSummary {
  total_cost_usd: number;
  total_tokens: number;
  total_renders: number;
  total_assets: number;
  records: Array<{
    id: string;
    kind: string;
    tokens: number;
    cost_usd: number;
    detail: string;
    created_at: string;
  }>;
}

async function apiFetch<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, {
    ...init,
    headers: {
      ...(init?.body instanceof FormData ? {} : { "Content-Type": "application/json" }),
      ...(init?.headers || {}),
    },
    cache: "no-store",
  });
  if (!res.ok) {
    let detail = `${res.status} ${res.statusText}`;
    try {
      const json = await res.json();
      if (json.detail) detail = String(json.detail);
    } catch {
      // ignore
    }
    throw new Error(detail);
  }
  return res.json() as Promise<T>;
}

export const api = {
  health: () =>
    apiFetch<{ status: string; gemini_configured: boolean; ffmpeg_bin: string }>("/api/health"),
  getMe: () => apiFetch<Profile>("/api/me"),
  updateMe: (data: Profile) =>
    apiFetch<Profile>("/api/me", { method: "PATCH", body: JSON.stringify(data) }),
  getStyleProfile: () => apiFetch<StyleBlueprint | null>("/api/me/style-profile"),
  updateStyleProfile: (bp: StyleBlueprint) =>
    apiFetch<StyleBlueprint>("/api/me/style-profile", { method: "PATCH", body: JSON.stringify(bp) }),
  getUsage: () => apiFetch<UsageSummary>("/api/usage"),

  listAssets: () => apiFetch<{ assets: AssetRecord[] }>("/api/assets"),
  searchAssets: (query: string) =>
    apiFetch<{ results: AssetRecord[] }>("/api/assets/search", {
      method: "POST",
      body: JSON.stringify({ query }),
    }),
  deleteAsset: (id: string) =>
    apiFetch<{ deleted: boolean }>(`/api/assets/${id}`, { method: "DELETE" }),
  importSamples: () => apiFetch<{ job: JobRecord }>("/api/samples/import", { method: "POST" }),

  uploadAssets: (files: File[], onUploadProgress?: (pct: number) => void) =>
    new Promise<{ job: JobRecord }>((resolve, reject) => {
      const form = new FormData();
      files.forEach((f) => form.append("files", f));
      const xhr = new XMLHttpRequest();
      xhr.open("POST", `${API_BASE}/api/assets/upload`);
      xhr.upload.onprogress = (ev) => {
        if (ev.lengthComputable && onUploadProgress) {
          onUploadProgress(Math.round((ev.loaded / ev.total) * 100));
        }
      };
      xhr.onload = () => {
        if (xhr.status >= 200 && xhr.status < 300) {
          resolve(JSON.parse(xhr.responseText));
        } else {
          try {
            const err = JSON.parse(xhr.responseText);
            reject(new Error(err.detail || xhr.statusText));
          } catch {
            reject(new Error(xhr.statusText));
          }
        }
      };
      xhr.onerror = () => reject(new Error("Network error uploading files"));
      xhr.send(form);
    }),

  listReferences: () =>
    apiFetch<{ references: ReferenceRecord[]; blueprints: StyleBlueprint[] }>("/api/references"),
  uploadReference: (file: File, collection = "Default") => {
    const form = new FormData();
    form.append("file", file);
    form.append("collection", collection);
    return apiFetch<{ job: JobRecord }>("/api/references/upload", { method: "POST", body: form });
  },
  updateBlueprint: (
    id: string,
    patch: {
      name?: string;
      avg_shot_s?: number;
      saturation?: number;
      contrast?: number;
      temperature?: number;
      lut_id?: string;
    }
  ) =>
    apiFetch<StyleBlueprint>(`/api/style-blueprints/${id}`, {
      method: "PATCH",
      body: JSON.stringify(patch),
    }),

  listProjects: () => apiFetch<{ projects: ProjectRecord[] }>("/api/projects"),
  createProject: (payload: {
    title: string;
    brief?: string;
    blueprint_id?: string | null;
    music_asset_id?: string | null;
  }) =>
    apiFetch<ProjectRecord>("/api/projects", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  getProject: (id: string) =>
    apiFetch<{
      project: ProjectRecord;
      concepts: Array<{ id: string; title: string; logline: string }>;
      versions: TimelineVersion[];
      renders: RenderRecord[];
      messages: ProjectMessage[];
    }>(`/api/projects/${id}`),
  deleteProject: (id: string) =>
    apiFetch<{ deleted: boolean }>(`/api/projects/${id}`, { method: "DELETE" }),
  sendMessage: (
    projectId: string,
    payload: {
      content: string;
      preset?: "preview" | "final";
      blueprint_id?: string | null;
      music_asset_id?: string | null;
    }
  ) =>
    apiFetch<{ job: JobRecord }>(`/api/projects/${projectId}/messages`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  restoreVersion: (versionId: string) =>
    apiFetch<{ version: TimelineVersion; job: JobRecord }>(`/api/versions/${versionId}/restore`, {
      method: "POST",
    }),

  listExports: () => apiFetch<{ exports: RenderRecord[] }>("/api/exports"),
  generateExportCopy: (renderId: string) =>
    apiFetch<RenderRecord>(`/api/exports/${renderId}/generate-copy`, { method: "POST" }),

  listJobs: () => apiFetch<{ jobs: JobRecord[] }>("/api/jobs"),
  cancelJob: (id: string) => apiFetch<JobRecord>(`/api/jobs/${id}/cancel`, { method: "POST" }),

  thumbUrl: (assetId: string) => `${API_BASE}/api/files/thumb/${assetId}`,
  assetMediaUrl: (assetId: string) => `${API_BASE}/api/files/asset/${assetId}`,
  renderVideoUrl: (renderId: string, download = false) =>
    `${API_BASE}/api/files/render/${renderId}${download ? "?download=true" : ""}`,
};

export function subscribeToJob(
  jobId: string,
  onUpdate: (job: JobRecord) => void,
  onDone?: (job: JobRecord) => void
): () => void {
  let closed = false;
  let finished = false;
  let pollTimer: ReturnType<typeof setInterval> | null = null;

  const finish = (job: JobRecord) => {
    if (finished) return;
    finished = true;
    if (pollTimer) {
      clearInterval(pollTimer);
      pollTimer = null;
    }
    onDone?.(job);
  };

  const handleJob = (job: JobRecord) => {
    if (closed) return;
    onUpdate(job);
    if (job.status === "succeeded" || job.status === "failed" || job.status === "cancelled") {
      es.close();
      finish(job);
    }
  };

  const startPollingFallback = () => {
    if (closed || finished || pollTimer) return;
    pollTimer = setInterval(async () => {
      try {
        const job = await apiFetch<JobRecord>(`/api/jobs/${jobId}`);
        handleJob(job);
      } catch {
        // retry next tick
      }
    }, 2000);
  };

  const es = new EventSource(`${API_BASE}/api/jobs/${jobId}/events`);
  es.onmessage = (event) => {
    try {
      const job = JSON.parse(event.data) as JobRecord;
      handleJob(job);
    } catch {
      // ignore malformed frame
    }
  };
  es.onerror = () => {
    es.close();
    startPollingFallback();
  };

  return () => {
    closed = true;
    es.close();
    if (pollTimer) {
      clearInterval(pollTimer);
      pollTimer = null;
    }
  };
}
