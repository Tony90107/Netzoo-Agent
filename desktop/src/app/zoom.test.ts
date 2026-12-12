import { afterEach, describe, expect, it, vi } from "vitest";

import { stepZoom, zoomKey, ZOOM_STEPS } from "./zoom";

const mac = (on: boolean) => vi.spyOn(navigator, "platform", "get").mockReturnValue(on ? "MacIntel" : "Win32");
const press = (key: string, mods: Partial<{ metaKey: boolean; ctrlKey: boolean; altKey: boolean }> = {}) =>
  ({ key, metaKey: false, ctrlKey: false, altKey: false, ...mods });

afterEach(() => vi.restoreAllMocks());

describe("zoom", () => {
  it("steps up and down and holds at the ends", () => {
    expect(stepZoom(1, 1)).toBe(1.1);
    expect(stepZoom(1, -1)).toBe(0.9);
    expect(stepZoom(1.2, 1)).toBe(1.5);
    expect(stepZoom(ZOOM_STEPS[0], -1)).toBe(ZOOM_STEPS[0]);
    expect(stepZoom(2, 1)).toBe(2);
  });

  it("reads Cmd on macOS, with or without Shift for +", () => {
    mac(true);
    expect(zoomKey(press("=", { metaKey: true }))).toBe("in");
    expect(zoomKey(press("+", { metaKey: true }))).toBe("in");
    expect(zoomKey(press("-", { metaKey: true }))).toBe("out");
    expect(zoomKey(press("0", { metaKey: true }))).toBe("reset");
    expect(zoomKey(press("=", { ctrlKey: true }))).toBeNull();
    expect(zoomKey(press("=", { metaKey: true, altKey: true }))).toBeNull();
    expect(zoomKey(press("=", {}))).toBeNull();
  });

  it("reads Ctrl on Windows", () => {
    mac(false);
    expect(zoomKey(press("=", { ctrlKey: true }))).toBe("in");
    expect(zoomKey(press("-", { ctrlKey: true }))).toBe("out");
    expect(zoomKey(press("=", { metaKey: true }))).toBeNull();
  });
});
