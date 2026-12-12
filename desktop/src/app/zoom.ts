/**
 * Page zoom for the desktop shell: ⌘+ / ⌘− / ⌘0 on macOS, Ctrl on Windows and
 * Linux, the same keys and steps a browser uses. The whole page scales (text,
 * buttons, figures) and the layout reflows, so nothing is clipped. The level is
 * kept per device.
 *
 * In a browser tab the browser already zooms on these keys, so the page leaves
 * them alone there and the setting is not shown.
 */
import { useSyncExternalStore } from "react";

import { isMac } from "./platform";

export const ZOOM_STEPS = [0.5, 0.67, 0.75, 0.8, 0.9, 1, 1.1, 1.25, 1.5, 1.75, 2] as const;
const KEY = "netzoo.display.zoom";
const CHANGE = "netzoo-zoom-change";
let memory: number | null = null;

export const inShell = (): boolean => typeof window !== "undefined" && "__TAURI_INTERNALS__" in window;

const nearestStep = (level: number): number =>
  ZOOM_STEPS.reduce((best, step) => Math.abs(step - level) < Math.abs(best - level) ? step : best, 1);

/** The saved level, snapped to a step; 1 when nothing (or nonsense) is saved. */
export function zoomLevel(): number {
  if (memory !== null) return memory;
  let saved: string | null = null;
  try { saved = localStorage.getItem(KEY); } catch { /* No device storage: 100%. */ }
  const value = saved === null ? NaN : Number(saved);
  memory = Number.isFinite(value) && value > 0 ? nearestStep(value) : 1;
  return memory;
}

/** The next step up or down from a level, held at the ends. */
export function stepZoom(level: number, direction: 1 | -1): number {
  const index = ZOOM_STEPS.indexOf(nearestStep(level) as (typeof ZOOM_STEPS)[number]);
  return ZOOM_STEPS[Math.min(ZOOM_STEPS.length - 1, Math.max(0, index + direction))];
}

/** Scales the window's webview. Outside the desktop shell this does nothing. */
export async function applyZoom(level: number): Promise<void> {
  if (!inShell()) return;
  const { getCurrentWebview } = await import("@tauri-apps/api/webview");
  await getCurrentWebview().setZoom(level);
}

/** Saves and applies a level; false when it could be applied but not saved. */
export function setZoom(level: number): boolean {
  memory = nearestStep(level);
  let saved = true;
  try { localStorage.setItem(KEY, String(memory)); } catch { saved = false; }
  void applyZoom(memory).catch(() => undefined);
  window.dispatchEvent(new Event(CHANGE));
  return saved;
}

/**
 * What a key press asks of the zoom, if anything. "=" and "+" both zoom in, so
 * ⌘= works without Shift and ⌘⇧= (⌘+) works too; Alt is left for the system.
 */
export function zoomKey(event: Pick<KeyboardEvent, "key" | "metaKey" | "ctrlKey" | "altKey">): "in" | "out" | "reset" | null {
  if (event.altKey) return null;
  const command = isMac() ? event.metaKey && !event.ctrlKey : event.ctrlKey && !event.metaKey;
  if (!command) return null;
  if (event.key === "=" || event.key === "+") return "in";
  if (event.key === "-" || event.key === "_") return "out";
  if (event.key === "0") return "reset";
  return null;
}

const subscribe = (notify: () => void) => {
  window.addEventListener(CHANGE, notify);
  return () => window.removeEventListener(CHANGE, notify);
};

export function useZoom(): number {
  return useSyncExternalStore(subscribe, zoomLevel, () => 1);
}

export const zoomPercent = (level: number): string => `${Math.round(level * 100)}%`;
