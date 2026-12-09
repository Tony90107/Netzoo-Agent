import { invoke } from "@tauri-apps/api/core";

import { isMac } from "../app/platform";

/** Explicit export action: native Downloads file in Tauri, download in a browser. */
export async function exportLog(contents: string, format: "txt" | "json" | "md", stem?: string): Promise<string> {
  if ("__TAURI_INTERNALS__" in window) return invoke<string>("export_run_log", { contents, format, stem: stem ?? null });
  const type = format === "json" ? "application/json" : format === "md" ? "text/markdown;charset=utf-8" : "text/plain;charset=utf-8";
  const blob = new Blob([contents], { type });
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = `${stem || "netzoo-run"}-${new Date().toISOString().replace(/[:.]/g, "-")}.${format}`;
  document.body.append(anchor); anchor.click(); anchor.remove();
  setTimeout(() => URL.revokeObjectURL(url), 10_000);
  return format === "md" ? "Downloaded the Markdown file." : "Downloaded the run log.";
}

/**
 * Open the print dialog, where "Save as PDF" lives. WKWebView ignores
 * window.print(), so on macOS the shell asks the webview to print.
 */
export async function printWindow(): Promise<void> {
  if ("__TAURI_INTERNALS__" in window && isMac()) {
    await invoke("print_page");
    return;
  }
  window.print();
}
