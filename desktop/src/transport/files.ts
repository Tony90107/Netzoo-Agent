/**
 * Reading the outputs tree through the daemon.
 *
 * The window never touches the filesystem itself. Everything goes through the
 * daemon, which is the side that holds the containment rule, and paths on the
 * wire are project-relative — the one spelling both sides agree on. A host
 * path comes back alongside, for display only, so someone can find the file
 * in Finder.
 */
import { invoke } from "@tauri-apps/api/core";

import { DaemonConfig } from "./daemon";

export type FileEntry = {
  name: string;
  path: string;
  kind: "directory" | "file";
  size_bytes: number;
  modified_at: number;
};

export type Listing = {
  path: string;
  host_path: string;
  entries: FileEntry[];
  total: number;
  offset: number;
  limit: number;
  has_more: boolean;
};

export type Preview = {
  path: string;
  host_path: string;
  kind: "table" | "text" | "arrays" | "binary";
  size_bytes: number;
  truncated: boolean;
  columns: string[];
  rows: string[][];
  text: string;
  arrays: { name: string; shape: number[]; dtype: string }[];
  note: string;
  offset: number;
  next_offset: number | null;
  version: string;
  total_columns: number;
};

export async function get<T>(config: DaemonConfig, path: string, signal?: AbortSignal): Promise<T> {
  const response = await fetch(`${config.baseUrl}${path}`, {
    headers: { Authorization: `Bearer ${config.token}` },
    signal,
  });
  if (!response.ok) {
    const detail = await response.json().catch(() => ({}));
    throw new Error(detail.detail ?? `request failed (${response.status})`);
  }
  return (await response.json()) as T;
}

export function listDirectory(
  config: DaemonConfig,
  path = "",
  offset = 0,
  limit = 100,
): Promise<Listing> {
  const query = new URLSearchParams({ path, offset: String(offset), limit: String(limit) });
  return get<Listing>(config, `/v1/files?${query.toString()}`);
}

export function previewFile(config: DaemonConfig, path: string, offset = 0, version = ""): Promise<Preview> {
  const query = new URLSearchParams({ path, offset: String(offset), version });
  return get<Preview>(config, `/v1/files/preview?${query.toString()}`);
}

export function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  const units = ["KB", "MB", "GB"];
  let value = bytes / 1024;
  let unit = 0;
  while (value >= 1024 && unit < units.length - 1) {
    value /= 1024;
    unit += 1;
  }
  return `${value.toFixed(value >= 10 ? 0 : 1)} ${units[unit]}`;
}

export type SessionSummary = {
  session_id: string;
  profile_id: string;
  updated_at: number;
  auto_generated: boolean;
  workflow: string;
  status: string;
  resumable: boolean;
  title: string;
  /** What the person named the session; `title` stays their first request. */
  name?: string;
  /** The first line of the session's notes, if it has any. */
  notes_preview?: string;
  /** A few words NetZoo wrote from the first request; shown when the person gave no name. */
  auto_title?: string;
  total_tokens: number;
  /** Absent from a daemon older than session tags. */
  tags?: string[];
  models?: Record<string, string>;
  outputs?: string[];
  output_count?: number;
  output_dir?: string;
};

export type EffectiveSettings = {
  /** Every behaviour switch's value the daemon runs with (scripts/netzoo_agent_core/switches.py). */
  switches?: Record<string, string>;
  models: Record<string, string>;
  allowlists: Record<string, string>;
  limits: Record<string, number>;
  paths: Record<string, string>;
  retention_days: Record<string, number>;
  storage: {
    sessions: { files: number; bytes: number };
    traces: { files: number; bytes: number; runs: number; unsealed_runs: number };
  };
  api_key_present: boolean;
  /** Daemons from before 2026-11-14 leave these out. */
  provider?: ProviderView;
  model_choices?: string[];
};

export type ProviderName = "openrouter" | "openai" | "custom";
/** The saved provider; its key never comes back, only whether one is saved. */
export type ProviderView = {
  provider: ProviderName;
  base_url: string;
  models: string[];
  key_saved: boolean;
  key_hint: string;
  key_source: "saved" | "env" | "none";
  presets: Record<ProviderName, string>;
  model_choices: string[];
  /** The models NetZoo was checked on; daemons from before 2026-11-18 leave it out. */
  recommended_models?: string[];
  free_models: string[];
};
export type ProviderUpdate = {
  provider: ProviderName; base_url?: string; api_key?: string; clear_key?: boolean; models?: string[];
};
export function readProvider(config: DaemonConfig): Promise<ProviderView> {
  return get(config, "/v1/provider");
}
export function saveProvider(config: DaemonConfig, update: ProviderUpdate): Promise<ProviderView> {
  return post(config, "/v1/provider", update);
}

/** One model the provider serves; null means the provider does not say. */
export type CatalogModel = {
  id: string;
  name: string;
  context_length: number | null;
  prompt_per_million: number | null;
  completion_per_million: number | null;
  free: boolean;
  tools: boolean | null;
  created: number | null;
};
export type ModelCatalog = {
  provider: ProviderName;
  models: CatalogModel[];
  recommended: string[];
  added: string[];
  max_added: number;
};
export function readCatalog(config: DaemonConfig, refresh = false): Promise<ModelCatalog> {
  return get(config, `/v1/provider/catalog${refresh ? "?refresh=true" : ""}`);
}
/** Add a model picked from the catalog to the provider's list, or remove an added one. */
export function changeProviderModel(config: DaemonConfig, model: string, remove = false): Promise<ProviderView> {
  return post(config, "/v1/provider/models", { model, remove });
}

export type SessionPage = { sessions: SessionSummary[]; offset: number; has_more: boolean; next_offset: number | null };
export type SessionFilter = "all" | "needs_input" | "needs_confirmation" | "completed" | "failed" | "dry_run";
export function listSessions(config: DaemonConfig, options: { query?: string; status?: SessionFilter; offset?: number; tag?: string } = {}, signal?: AbortSignal): Promise<SessionPage> {
  const params = new URLSearchParams({ query: options.query ?? "", status: options.status ?? "all", offset: String(options.offset ?? 0) });
  if (options.tag) params.set("tag", options.tag);
  return get<SessionPage>(config, `/v1/history?${params}`, signal);
}

export async function post<T>(config: DaemonConfig, path: string, body: unknown): Promise<T> {
  const response = await fetch(`${config.baseUrl}${path}`, {
    method: "POST",
    headers: { Authorization: `Bearer ${config.token}`, "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  if (!response.ok) {
    const detail = await response.json().catch(() => ({}));
    throw new Error(detail.detail ?? `request failed (${response.status})`);
  }
  return (await response.json()) as T;
}

export function saveTags(config: DaemonConfig, sessionId: string, tags: string[]): Promise<{ tags: string[] }> {
  return post(config, `/v1/history/${encodeURIComponent(sessionId)}/tags`, { tags });
}

export function readOutputTags(config: DaemonConfig, path: string, signal?: AbortSignal): Promise<OutputTags & { path: string }> {
  return get(config, `/v1/outputs/tags?path=${encodeURIComponent(path)}`, signal);
}
/** Replace a file's user tags; the daemon refuses a reserved key (method:, result:, scale:, mode:) with the reason. */
export function saveOutputTags(config: DaemonConfig, path: string, tags: string[]): Promise<OutputTags & { path: string }> {
  return post(config, "/v1/outputs/tags", { path, tags });
}

export type SessionDetails = {
  session_id: string; name: string; notes: string; tags: string[]; models: Record<string, string>;
  /** After a mid-conversation switch: what the session runs under now. */
  current_models?: Record<string, string>;
  model_switches?: { at: number; models: Record<string, string>; provider: string }[];
};
/** What the person attached to a session: works before its first checkpoint too. */
export function readDetails(config: DaemonConfig, sessionId: string, signal?: AbortSignal): Promise<SessionDetails> {
  return get(config, `/v1/history/${encodeURIComponent(sessionId)}/details`, signal);
}
/** Rename or annotate a session; a field left out is kept, "" clears it. */
export function saveDetails(config: DaemonConfig, sessionId: string, details: { name?: string; notes?: string }): Promise<{ name: string; notes: string }> {
  return post(config, `/v1/history/${encodeURIComponent(sessionId)}/details`, details);
}

export type TagCount = { tag: string; count: number };
export function listTags(config: DaemonConfig, signal?: AbortSignal): Promise<{ tags: TagCount[] }> {
  return get(config, "/v1/tags", signal);
}

export type SessionOutputFile = {
  name: string; path: string; size_bytes: number; modified_at: number; result: boolean;
  /** "report" is a run's execution record, "manifest" its manifest; absent from an older daemon. */
  role?: "result" | "report" | "manifest" | "file";
  /** Auto tags come from the run that wrote the file; user tags are a person's own. Absent from an older daemon. */
  tags?: OutputTags;
};
export type OutputTags = { auto: string[]; user: string[] };
/** One session's files: its folder under outputs/sessions/ and what its runs recorded. */
export type SessionOutputs = {
  session_id: string; name: string; title: string; workflow: string; status: string;
  /** False when the session's checkpoint has expired but its folder remains. */
  saved: boolean;
  /** When its newest file was written, epoch seconds; entries arrive newest first. */
  added_at: number;
  folder: string;
  /** Results first, then each run's manifest and execution record. */
  files: SessionOutputFile[];
};
export type OutputsIndex = { sessions: SessionOutputs[]; other_files: number };
export function listSessionOutputs(config: DaemonConfig, signal?: AbortSignal): Promise<OutputsIndex> {
  return get(config, "/v1/outputs/sessions", signal);
}

export type OutputOwner = {
  session_id: string; title: string; name?: string; workflow: string; status: string; updated_at: number; tags: string[];
  owns_folder: boolean;
};
export function outputProvenance(config: DaemonConfig, path: string, signal?: AbortSignal): Promise<{ sessions: OutputOwner[] }> {
  return get(config, `/v1/outputs/provenance?${new URLSearchParams({ path })}`, signal);
}

export type ComparedSession = {
  session_id: string; title: string; name?: string; notes?: string; status: string; workflow: string; updated_at: number;
  total_tokens: number; tags: string[]; models: Record<string, string>; inputs: Record<string, string>; outputs: string[];
  output_dir: string;
};
export function compareSessions(config: DaemonConfig, ids: string[], signal?: AbortSignal): Promise<{ sessions: ComparedSession[] }> {
  return get(config, `/v1/compare?${new URLSearchParams({ ids: ids.join(",") })}`, signal);
}

export function readSettings(config: DaemonConfig): Promise<EffectiveSettings> {
  return get<EffectiveSettings>(config, "/v1/settings");
}

export type Transcript = {
  session_id: string;
  status: string;
  workflow: string;
  resumable: boolean;
  messages: { role: string; content: string; card?: import("./protocol").ReplyCard }[];
  truncated: boolean;
  title?: string;
  name?: string;
  notes?: string;
  tags?: string[];
  models?: Record<string, string>;
  outputs?: string[];
  output_dir?: string;
};

export function readTranscript(
  config: DaemonConfig,
  sessionId: string,
): Promise<Transcript> {
  return get<Transcript>(config, `/v1/history/${encodeURIComponent(sessionId)}`);
}

/** What the agent remembers between sessions (desktop Memory view). */
export type MemorySnapshot = {
  profile_id: string;
  preferences: { key: string; label: string; value: unknown; source: string }[];
  episodes: {
    episode_id: string; created_at: number; workflow: string; status: string; task_summary: string;
    inputs: Record<string, string>; artifacts: string[]; fingerprinted: string[];
  }[];
  episode_count: number;
  retention_days: { completed: number; failed: number; dry_run: number };
  max_episodes: number;
};
export type EpisodeCheck = {
  episode_id: string;
  inputs: Record<string, { path: string; state: string; detail: string }>;
};
export function readMemory(config: DaemonConfig): Promise<MemorySnapshot> {
  return get(config, "/v1/memory");
}
export function checkEpisode(config: DaemonConfig, episodeId: string): Promise<EpisodeCheck> {
  return get(config, `/v1/memory/episodes/${encodeURIComponent(episodeId)}/check`);
}
async function remove(config: DaemonConfig, path: string): Promise<void> {
  const response = await fetch(`${config.baseUrl}${path}`, {
    method: "DELETE",
    headers: { Authorization: `Bearer ${config.token}` },
  });
  if (!response.ok) {
    const detail = await response.json().catch(() => ({}));
    throw new Error(detail.detail ?? `request failed (${response.status})`);
  }
}
export function forgetEpisode(config: DaemonConfig, episodeId: string): Promise<void> {
  return remove(config, `/v1/memory/episodes/${encodeURIComponent(episodeId)}`);
}
export function forgetPreference(config: DaemonConfig, key: string): Promise<void> {
  return remove(config, `/v1/memory/preferences/${encodeURIComponent(key)}`);
}

/** Whether this window runs in the desktop shell, which can hand a file to another app. */
export function canOpenExternally(): boolean {
  return typeof window !== "undefined" && "__TAURI_INTERNALS__" in window;
}

/**
 * Open an output in the app the system uses for its type, or (with `reveal`)
 * show it in Finder. The shell refuses any path outside `outputs/`.
 */
export async function openOutputExternally(path: string, reveal = false): Promise<void> {
  await invoke("open_output_file", { path, reveal });
}

/** Raster images the daemon serves for inline previews (SVG is not served: it can carry script). */
export function isImagePath(path: string): boolean {
  return /\.(png|jpe?g|gif|webp)$/i.test(path);
}

/**
 * An output image as a data: URL. The request needs the bearer token, so an
 * <img src> cannot fetch it directly; a data: URL also stays inside the
 * window's content security policy.
 */
export async function fetchImage(config: DaemonConfig, path: string, signal?: AbortSignal): Promise<string> {
  const response = await fetch(`${config.baseUrl}/v1/files/image?${new URLSearchParams({ path })}`, {
    headers: { Authorization: `Bearer ${config.token}` },
    signal,
  });
  if (!response.ok) {
    const detail = await response.json().catch(() => ({}));
    throw new Error(detail.detail ?? `request failed (${response.status})`);
  }
  const type = (response.headers.get("content-type") ?? "image/png").split(";")[0];
  const bytes = new Uint8Array(await response.arrayBuffer());
  let binary = "";
  for (let start = 0; start < bytes.length; start += 0x8000) {
    binary += String.fromCharCode(...bytes.subarray(start, start + 0x8000));
  }
  return `data:${type};base64,${btoa(binary)}`;
}
