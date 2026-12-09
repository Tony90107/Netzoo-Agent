/**
 * Keyboard conventions per platform. macOS uses ⌘ and shows symbols; Windows
 * and Linux use Ctrl and spell it out, so a tooltip never asks a Windows user
 * for a key their keyboard does not have.
 */
const platformName = (): string => {
  if (typeof navigator === "undefined") return "";
  const hinted = (navigator as Navigator & { userAgentData?: { platform?: string } }).userAgentData?.platform;
  return hinted || navigator.platform || navigator.userAgent || "";
};

export const isMac = (): boolean => /Mac|iPhone|iPad/i.test(platformName());

/** How a shortcut is written on this platform: "⌘K" on macOS, "Ctrl+K" elsewhere. */
export function shortcut(key: string): string {
  const shown = key.length === 1 ? key.toUpperCase() : key;
  return isMac() ? `⌘${shown}` : `Ctrl+${shown}`;
}

/**
 * True when the platform's command key is held (⌘ on macOS, Ctrl elsewhere)
 * with no Alt or Shift. On macOS Ctrl is left alone: in a text box Ctrl-N and
 * Ctrl-F move the caret.
 */
export function commandKey(event: KeyboardEvent | { metaKey: boolean; ctrlKey: boolean; altKey: boolean; shiftKey: boolean }): boolean {
  if (event.altKey || event.shiftKey) return false;
  return isMac() ? event.metaKey && !event.ctrlKey : event.ctrlKey && !event.metaKey;
}
