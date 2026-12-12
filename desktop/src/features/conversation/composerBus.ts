/**
 * Puts text into the message box from elsewhere in the window: dropped file
 * paths, "Edit" on a sent message. Only one message box is on screen at a
 * time; when none is (a turn is running), the text waits and the next box to
 * appear takes it.
 */
export type ComposerInsert = { text: string; replace?: boolean };
type Handler = (insert: ComposerInsert) => void;

let handler: Handler | null = null;
let pending: ComposerInsert[] = [];

export function insertIntoComposer(insert: ComposerInsert): void {
  if (handler) handler(insert);
  else pending = insert.replace ? [insert] : [...pending, insert];
}

/** Called by the message box when it mounts; returns the unregister function. */
export function registerComposer(next: Handler): () => void {
  handler = next;
  const waiting = pending;
  pending = [];
  waiting.forEach((insert) => next(insert));
  return () => { if (handler === next) handler = null; };
}

/** Joins dropped paths as the agent reads them: one per line, quoted when they hold spaces. */
export function pathsText(paths: string[]): string {
  return paths.map((path) => /\s/.test(path) ? `"${path}"` : path).join("\n");
}

/**
 * Messages sent from this device, newest last, for ↑ / ↓ in an empty box.
 * Kept in memory and localStorage (last 50).
 */
const HISTORY_KEY = "netzoo.composer.history";
let history: string[] | null = null;

export function sentHistory(): string[] {
  if (history) return history;
  try {
    const parsed: unknown = JSON.parse(localStorage.getItem(HISTORY_KEY) ?? "[]");
    history = Array.isArray(parsed) ? parsed.filter((item): item is string => typeof item === "string").slice(-50) : [];
  } catch { history = []; }
  return history;
}

export function rememberSent(text: string): void {
  const list = sentHistory().filter((item) => item !== text);
  list.push(text);
  history = list.slice(-50);
  try { localStorage.setItem(HISTORY_KEY, JSON.stringify(history)); } catch { /* Kept for this window. */ }
}
