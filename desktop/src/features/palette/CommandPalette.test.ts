import { expect, it } from "vitest";

import { ago, matches } from "./CommandPalette";

it("matches every typed word in any order", () => {
  expect(matches("", "Export session as PDF")).toBe(true);
  expect(matches("pdf export", "Export session as PDF")).toBe(true);
  expect(matches("export csv", "Export session as PDF")).toBe(false);
});

it("dates sessions so same-named ones can be told apart", () => {
  const now = Date.parse("2026-12-02T12:00:00Z");
  expect(ago(now / 1000 - 20, now)).toBe("just now");
  expect(ago(now / 1000 - 5 * 60, now)).toBe("5 min ago");
  expect(ago(now / 1000 - 3 * 3600, now)).toBe("3 h ago");
  expect(ago(now / 1000 - 2 * 86400, now)).toBe("2 d ago");
});
