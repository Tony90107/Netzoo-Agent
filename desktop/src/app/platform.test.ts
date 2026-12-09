import { afterEach, expect, it, vi } from "vitest";

import { commandKey, shortcut } from "./platform";

const keys = (over: Partial<{ metaKey: boolean; ctrlKey: boolean; altKey: boolean; shiftKey: boolean }>) =>
  ({ metaKey: false, ctrlKey: false, altKey: false, shiftKey: false, ...over });

afterEach(() => vi.unstubAllGlobals());

it("writes and reads shortcuts with Ctrl on Windows", () => {
  vi.stubGlobal("navigator", { platform: "Win32", userAgent: "Windows" });
  expect(shortcut("k")).toBe("Ctrl+K");
  expect(shortcut("\\")).toBe("Ctrl+\\");
  expect(commandKey(keys({ ctrlKey: true }))).toBe(true);
  expect(commandKey(keys({ metaKey: true }))).toBe(false);
  expect(commandKey(keys({ ctrlKey: true, shiftKey: true }))).toBe(false);
});

it("writes and reads shortcuts with ⌘ on macOS, leaving Ctrl to text editing", () => {
  vi.stubGlobal("navigator", { platform: "MacIntel", userAgent: "Macintosh" });
  expect(shortcut("k")).toBe("⌘K");
  expect(commandKey(keys({ metaKey: true }))).toBe(true);
  expect(commandKey(keys({ ctrlKey: true }))).toBe(false);
});
