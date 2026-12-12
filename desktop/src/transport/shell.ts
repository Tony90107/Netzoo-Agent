/** Desktop-shell commands for dropped files, the About panel and diagnostics. */
import { invoke } from "@tauri-apps/api/core";

export const inShell = (): boolean => typeof window !== "undefined" && "__TAURI_INTERNALS__" in window;

export type DroppedPath = {
  path: string;
  name: string;
  /** Project-relative path the agent can read, or null when the file lies outside the project. */
  relative: string | null;
  isDir: boolean;
  exists: boolean;
};

export const locateDropped = (paths: string[]) => invoke<DroppedPath[]>("locate_dropped", { paths });

/** Copies a file or folder into data/imported/ and returns its project-relative path. */
export const importIntoProject = (path: string) => invoke<string>("import_into_project", { path });

export type AppInfo = {
  name: string;
  version: string;
  tauriVersion: string;
  os: string;
  arch: string;
  projectRoot: string | null;
};

export const appInfo = () => invoke<AppInfo>("app_info");

/** Writes the diagnostics file to Downloads and returns its path. */
export const exportDiagnostics = (report: string) => invoke<string>("export_diagnostics", { report });
