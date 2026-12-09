import { expect, it } from "vitest";
import { dateGroup } from "./SessionsPane";

it("buckets sessions by calendar day, like Notes", () => {
  const now = new Date(2026, 11, 2, 9, 0);
  const at = (y: number, m: number, d: number, h = 12) => new Date(y, m, d, h).getTime() / 1000;
  expect(dateGroup(at(2026, 11, 2, 1), now)).toBe("Today");
  expect(dateGroup(at(2026, 11, 1, 23), now)).toBe("Yesterday");
  expect(dateGroup(at(2026, 10, 28), now)).toBe("Previous 7 days");
  expect(dateGroup(at(2026, 10, 10), now)).toBe("Previous 30 days");
  expect(dateGroup(at(2026, 8, 1), now)).toBe("Older");
});
